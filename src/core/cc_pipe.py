"""
cc_pipe.py
----------
Named-pipe IPC between the three processes:

  UI (control_center.py)
      ↕  \\.\pipe\ControlCenter_UI
  Service (cc_service.py)
      ↕  \\.\pipe\ControlCenter_HW
  HardwareWorker (hardware_worker.py)

Protocol: length-prefixed JSON over named pipes.
  [4 bytes little-endian uint32 = payload length][UTF-8 JSON payload]

Commands (UI → Service → Worker):
  {"cmd": "SET_RGB",    "r": int, "g": int, "b": int}
  {"cmd": "SET_BRIGHTNESS", "value": int}
  {"cmd": "SET_EFFECT", "effect": str, "color": [r,g,b], "speed": float}
  {"cmd": "SET_POWER",  "mode": int}
  {"cmd": "SET_FAN",    "mode": int}
  {"cmd": "GET_STATUS"}
  {"cmd": "PING"}

Responses:
  {"ok": true,  "data": {...}}
  {"ok": false, "error": "message"}

Telemetry pushed from worker to service to UI every ~750ms:
  {"type": "telemetry",
   "cpu_rpm": int, "gpu_rpm": int,
   "cpu_temp": int, "gpu_temp": int,
   "cpu_usage": float, "gpu_usage": float,
   "gpu_power": float}
"""

import json
import struct
import threading
import time
import ctypes
import ctypes.wintypes

# ── Pipe names ────────────────────────────────────────────────────────────────

PIPE_UI  = r"\\.\pipe\ControlCenter_UI"   # service listens, UI connects
PIPE_HW  = r"\\.\pipe\ControlCenter_HW"   # worker listens, service connects

# ── Windows pipe constants ────────────────────────────────────────────────────

PIPE_ACCESS_DUPLEX       = 0x00000003
PIPE_TYPE_BYTE           = 0x00000000
PIPE_READMODE_BYTE       = 0x00000000
PIPE_WAIT                = 0x00000000
PIPE_UNLIMITED_INSTANCES = 255
NMPWAIT_USE_DEFAULT_WAIT = 0x00000000
FILE_FLAG_OVERLAPPED     = 0x40000000
INVALID_HANDLE_VALUE     = ctypes.wintypes.HANDLE(-1).value
GENERIC_READ             = 0x80000000
GENERIC_WRITE            = 0x40000000
OPEN_EXISTING            = 3
ERROR_PIPE_BUSY          = 231
ERROR_NO_DATA            = 232

kernel32 = ctypes.windll.kernel32
advapi32 = ctypes.windll.advapi32


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", ctypes.wintypes.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", ctypes.wintypes.BOOL),
    ]


def _pipe_security_attributes():
    """Allow authenticated users, administrators, and SYSTEM to use the pipe."""
    descriptor = ctypes.c_void_p()
    sddl = "D:(A;;GA;;;WD)(A;;GA;;;SY)(A;;GA;;;BA)"
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        sddl,
        1,
        ctypes.byref(descriptor),
        None,
    ):
        return None, None

    attrs = SECURITY_ATTRIBUTES()
    attrs.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
    attrs.lpSecurityDescriptor = descriptor.value
    attrs.bInheritHandle = False
    return attrs, descriptor


# ── Low-level read/write ──────────────────────────────────────────────────────

def _write_msg(handle, obj: dict) -> bool:
    """Write a length-prefixed JSON message to a pipe handle."""
    try:
        payload = json.dumps(obj).encode("utf-8")
        header  = struct.pack("<I", len(payload))
        data    = header + payload
        written = ctypes.wintypes.DWORD(0)
        ok = kernel32.WriteFile(handle, data, len(data),
                                ctypes.byref(written), None)
        return bool(ok) and written.value == len(data)
    except Exception:
        return False


def _read_msg(handle) -> dict | None:
    """Read a length-prefixed JSON message from a pipe handle. Returns None on error."""
    try:
        # read 4-byte header
        header_buf = ctypes.create_string_buffer(4)
        read = ctypes.wintypes.DWORD(0)
        ok = kernel32.ReadFile(handle, header_buf, 4, ctypes.byref(read), None)
        if not ok or read.value != 4:
            return None
        length = struct.unpack("<I", header_buf.raw)[0]
        if length == 0 or length > 1_048_576:   # max 1 MB
            return None
        # read payload
        payload_buf = ctypes.create_string_buffer(length)
        ok = kernel32.ReadFile(handle, payload_buf, length, ctypes.byref(read), None)
        if not ok or read.value != length:
            return None
        return json.loads(payload_buf.raw.decode("utf-8"))
    except Exception:
        return None


# ── PipeServer ────────────────────────────────────────────────────────────────

class PipeServer:
    """
    Single-client named pipe server.
    Calls on_message(msg: dict) -> dict | None on every received message.
    If on_message returns a dict, it is sent back as the response.
    Calls on_connect() / on_disconnect() on client connect/disconnect.
    Runs in a daemon thread.
    """

    def __init__(self, pipe_name: str, on_message, on_connect=None, on_disconnect=None):
        self._pipe_name      = pipe_name
        self._on_message     = on_message
        self._on_connect     = on_connect
        self._on_disconnect  = on_disconnect
        self._thread         = None
        self._running        = False
        self._client_handle  = None
        self._lock           = threading.Lock()

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def push(self, msg: dict) -> bool:
        """Push a message to the connected client (for telemetry etc.)."""
        with self._lock:
            h = self._client_handle
        if h is None:
            return False
        return _write_msg(h, msg)

    def _run(self):
        while self._running:
            security, descriptor = _pipe_security_attributes()
            handle = kernel32.CreateNamedPipeW(
                self._pipe_name,
                PIPE_ACCESS_DUPLEX,
                PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT,
                PIPE_UNLIMITED_INSTANCES,
                65536, 65536,
                NMPWAIT_USE_DEFAULT_WAIT,
                ctypes.byref(security) if security is not None else None,
            )
            if handle == INVALID_HANDLE_VALUE:
                time.sleep(1)
                continue

            # Block until a client connects
            connected = kernel32.ConnectNamedPipe(handle, None)
            err = kernel32.GetLastError()
            if not connected and err != 535:   # 535 = already connected
                kernel32.CloseHandle(handle)
                time.sleep(0.1)
                continue

            with self._lock:
                self._client_handle = handle

            if self._on_connect:
                try: self._on_connect()
                except Exception: pass

            try:
                while self._running:
                    msg = _read_msg(handle)
                    if msg is None:
                        break
                    try:
                        resp = self._on_message(msg)
                    except Exception as e:
                        resp = {"ok": False, "error": str(e)}
                    if resp is not None:
                        _write_msg(handle, resp)
            finally:
                with self._lock:
                    self._client_handle = None
                kernel32.DisconnectNamedPipe(handle)
                kernel32.CloseHandle(handle)
                if self._on_disconnect:
                    try: self._on_disconnect()
                    except Exception: pass


# ── PipeClient ────────────────────────────────────────────────────────────────

class PipeClient:
    """
    Named pipe client with auto-reconnect.
    send(cmd: dict) -> dict | None   — synchronous, thread-safe.
    listen(on_push)                  — background thread for pushed messages.
    """

    RECONNECT_INTERVAL = 2.0   # seconds

    def __init__(self, pipe_name: str):
        self._pipe_name = pipe_name
        self._handle    = None
        self._lock      = threading.Lock()
        self._listener  = None

    def connect(self) -> bool:
        with self._lock:
            if self._handle is not None:
                return True
            handle = kernel32.CreateFileW(
                self._pipe_name,
                GENERIC_READ | GENERIC_WRITE,
                0, None, OPEN_EXISTING, 0, None,
            )
            if handle == INVALID_HANDLE_VALUE:
                err = kernel32.GetLastError()
                if err == ERROR_PIPE_BUSY:
                    kernel32.WaitNamedPipeW(self._pipe_name, 2000)
                return False
            self._handle = handle
            return True

    def disconnect(self):
        with self._lock:
            if self._handle:
                kernel32.CloseHandle(self._handle)
                self._handle = None

    def send(self, cmd: dict, timeout: float = 3.0) -> dict | None:
        """Send a command and wait for response. Reconnects if needed."""
        with self._lock:
            if self._handle is None:
                return None
            ok = _write_msg(self._handle, cmd)
            if not ok:
                kernel32.CloseHandle(self._handle)
                self._handle = None
                return None
            resp = _read_msg(self._handle)
            if resp is None:
                kernel32.CloseHandle(self._handle)
                self._handle = None
            return resp

    def listen(self, on_push):
        """Start background thread that calls on_push(msg) for server-pushed messages."""
        def _loop():
            while True:
                if not self.connect():
                    time.sleep(self.RECONNECT_INTERVAL)
                    continue
                msg = _read_msg(self._handle)
                if msg is None:
                    self.disconnect()
                    time.sleep(self.RECONNECT_INTERVAL)
                    continue
                try:
                    on_push(msg)
                except Exception:
                    pass
        t = threading.Thread(target=_loop, daemon=True)
        t.start()
        self._listener = t

    def send_with_retry(self, cmd: dict, retries: int = 3) -> dict | None:
        for _ in range(retries):
            if not self.connect():
                time.sleep(0.5)
                continue
            resp = self.send(cmd)
            if resp is not None:
                return resp
            time.sleep(0.2)
        return None
