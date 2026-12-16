"""
power_monitor.py
----------------
Two systems:

1. PowerMonitor  — detects AC/battery state changes.
   Uses a real hidden top-level window (not HWND_MESSAGE) to receive
   WM_POWERBROADCAST, which is a broadcast message excluded from
   message-only windows.  Falls back to 5s polling if window creation fails.

2. IdleMonitor   — polls GetLastInputInfo every 5 s to detect user idle.
   Drives three RGB states:
     ACTIVE  — user was active within idle_t1 seconds
     IDLE    — no input for idle_t1 s  → dim breathing effect
     SLEEP   — no input for idle_t2 s  → RGB off
"""

import ctypes
import ctypes.wintypes
import threading
import time

# ── Windows constants ─────────────────────────────────────────────────────────

WM_POWERBROADCAST        = 0x0218
WM_TIMER                 = 0x0113
WM_QUIT                  = 0x0012
PBT_APMPOWERSTATUSCHANGE = 0x000A
PBT_APMRESUMEAUTOMATIC   = 0x0012
PBT_APMSUSPEND           = 0x0004

CS_VREDRAW   = 0x0001
CS_HREDRAW   = 0x0002
WS_OVERLAPPED = 0x00000000

BATTERY_TIMER_ID = 1
BATTERY_INTERVAL = 30_000   # ms


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus",        ctypes.c_byte),
        ("BatteryFlag",         ctypes.c_byte),
        ("BatteryLifePercent",  ctypes.c_byte),
        ("SystemStatusFlag",    ctypes.c_byte),
        ("BatteryLifeTime",     ctypes.wintypes.DWORD),
        ("BatteryFullLifeTime", ctypes.wintypes.DWORD),
    ]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def _get_power_status():
    sps = SYSTEM_POWER_STATUS()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps))
    on_ac = sps.ACLineStatus == 1
    pct   = int(sps.BatteryLifePercent) if sps.BatteryLifePercent != 255 else None
    return on_ac, pct


def _get_idle_ms():
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
    now = ctypes.windll.kernel32.GetTickCount()
    return now - lii.dwTime


# ── RGB state constants ───────────────────────────────────────────────────────

RGB_ACTIVE = "active"
RGB_IDLE   = "idle"
RGB_SLEEP  = "sleep"


# ── PowerMonitor ──────────────────────────────────────────────────────────────

class PowerMonitor:
    """
    Monitors AC/battery state.

    Strategy: try to create a real hidden top-level window and pump
    WM_POWERBROADCAST (broadcast messages don't reach HWND_MESSAGE windows).
    If window creation fails for any reason, fall back to polling every 5 s.
    Battery % is always polled (no interrupt available).
    """

    def __init__(self, root, on_ac_change=None, on_battery_change=None):
        self._root              = root
        self._on_ac_change      = on_ac_change
        self._on_battery_change = on_battery_change
        self._thread            = None
        self._on_ac             = None
        self._battery_pct       = None
        self._stop_evt          = threading.Event()
        self._hwnd              = None

    def start(self):
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_evt.set()
        hwnd = self._hwnd
        if hwnd:
            try:
                ctypes.windll.user32.PostMessageW(hwnd, WM_QUIT, 0, 0)
            except Exception:
                pass

    def _dispatch(self, fn, *args):
        if self._root:
            try: self._root.after(0, lambda: fn(*args))
            except Exception: pass

    def _run(self):
        try:
            ctypes.windll.ole32.CoInitializeEx(None, 0)
        except Exception:
            pass

        # Read initial state immediately
        self._check_power(force=True)

        # Try interrupt-driven path first
        if not self._try_message_loop():
            # Fall back to polling every 5 s
            print("[PowerMonitor] Using polling fallback (5s)")
            self._polling_loop()

    def _try_message_loop(self) -> bool:
        """
        Create a real hidden top-level window and run a GetMessage loop.
        Returns False if window creation fails.
        """
        user32   = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.wintypes.HWND,
            ctypes.c_uint,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
        )

        def _wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_POWERBROADCAST:
                if wparam in (PBT_APMPOWERSTATUSCHANGE,
                              PBT_APMRESUMEAUTOMATIC,
                              PBT_APMSUSPEND):
                    self._check_power(force=False)
            elif msg == WM_TIMER and wparam == BATTERY_TIMER_ID:
                self._check_battery()
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_proc_ptr = WNDPROC(_wnd_proc)

        class WNDCLASSEX(ctypes.Structure):
            _fields_ = [
                ("cbSize",        ctypes.c_uint),
                ("style",         ctypes.c_uint),
                ("lpfnWndProc",   WNDPROC),
                ("cbClsExtra",    ctypes.c_int),
                ("cbWndExtra",    ctypes.c_int),
                ("hInstance",     ctypes.wintypes.HANDLE),
                ("hIcon",         ctypes.wintypes.HANDLE),
                ("hCursor",       ctypes.wintypes.HANDLE),
                ("hbrBackground", ctypes.wintypes.HANDLE),
                ("lpszMenuName",  ctypes.wintypes.LPCWSTR),
                ("lpszClassName", ctypes.wintypes.LPCWSTR),
                ("hIconSm",       ctypes.wintypes.HANDLE),
            ]

        cls_name = "CC_PowerMonitorWnd"
        wc = WNDCLASSEX()
        wc.cbSize        = ctypes.sizeof(WNDCLASSEX)
        wc.style         = CS_VREDRAW | CS_HREDRAW
        wc.lpfnWndProc   = wnd_proc_ptr
        wc.hInstance     = kernel32.GetModuleHandleW(None)
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        # Real hidden window — NOT HWND_MESSAGE so broadcasts are received
        user32.CreateWindowExW.argtypes = [
            ctypes.wintypes.DWORD,
            ctypes.wintypes.LPCWSTR,
            ctypes.wintypes.LPCWSTR,
            ctypes.wintypes.DWORD,
            ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p,        # hWndParent — NULL for top-level
            ctypes.wintypes.HMENU,
            ctypes.wintypes.HINSTANCE,
            ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = ctypes.wintypes.HWND

        hwnd = user32.CreateWindowExW(
            0, cls_name, "CC_PowerMonitor",
            WS_OVERLAPPED, 0, 0, 0, 0,
            None,   # NULL parent — real top-level hidden window
            None, wc.hInstance, None)

        if not hwnd:
            print(f"[PowerMonitor] CreateWindowExW failed: {ctypes.GetLastError()}")
            return False

        self._hwnd = hwnd
        user32.SetTimer(hwnd, BATTERY_TIMER_ID, BATTERY_INTERVAL, None)
        print("[OK] PowerMonitor: WM_POWERBROADCAST interrupt active")

        class MSG(ctypes.Structure):
            _fields_ = [
                ("hwnd",    ctypes.wintypes.HWND),
                ("message", ctypes.c_uint),
                ("wParam",  ctypes.wintypes.WPARAM),
                ("lParam",  ctypes.wintypes.LPARAM),
                ("time",    ctypes.wintypes.DWORD),
                ("pt",      ctypes.wintypes.POINT),
            ]

        msg = MSG()
        while not self._stop_evt.is_set():
            result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result in (0, -1):
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        self._hwnd = None
        return True

    def _polling_loop(self):
        """Fallback: poll every 5 s."""
        while not self._stop_evt.wait(5):
            self._check_power(force=False)

    def _check_power(self, force: bool):
        on_ac, pct = _get_power_status()
        if force or on_ac != self._on_ac:
            self._on_ac = on_ac
            if self._on_ac_change:
                self._dispatch(self._on_ac_change, on_ac)
        if force or pct != self._battery_pct:
            self._battery_pct = pct
            if self._on_battery_change:
                self._dispatch(self._on_battery_change, pct)

    def _check_battery(self):
        _, pct = _get_power_status()
        if pct != self._battery_pct:
            self._battery_pct = pct
            if self._on_battery_change:
                self._dispatch(self._on_battery_change, pct)

    @property
    def on_ac(self): return self._on_ac

    @property
    def battery_pct(self): return self._battery_pct


# ── IdleMonitor ───────────────────────────────────────────────────────────────

class IdleMonitor:
    """
    Polls GetLastInputInfo every POLL_INTERVAL seconds.
    Drives RGB_ACTIVE / RGB_IDLE / RGB_SLEEP state machine.
    """

    POLL_INTERVAL = 5

    def __init__(self, root, idle_t1=60, idle_t2=300,
                 on_state_change=None, enabled=True):
        self._root            = root
        self.idle_t1          = idle_t1
        self.idle_t2          = idle_t2
        self._on_state_change = on_state_change
        self.enabled          = enabled
        self._state           = RGB_ACTIVE
        self._stop_evt        = threading.Event()

    def start(self):
        self._stop_evt.clear()
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop_evt.set()

    def _dispatch(self, fn, *args):
        if self._root:
            try: self._root.after(0, lambda: fn(*args))
            except Exception: pass

    def _run(self):
        while not self._stop_evt.wait(self.POLL_INTERVAL):
            if not self.enabled:
                if self._state != RGB_ACTIVE:
                    self._set_state(RGB_ACTIVE)
                continue
            idle_s = _get_idle_ms() / 1000.0
            if idle_s >= self.idle_t2:
                new = RGB_SLEEP
            elif idle_s >= self.idle_t1:
                new = RGB_IDLE
            else:
                new = RGB_ACTIVE
            self._set_state(new)

    def _set_state(self, new):
        if new != self._state:
            self._state = new
            if self._on_state_change:
                self._dispatch(self._on_state_change, new)

    @property
    def state(self): return self._state