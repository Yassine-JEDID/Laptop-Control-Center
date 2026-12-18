"""
cc_service.py
-------------
Windows Service that:
  1. Spawns hardware_worker.py as a child process
  2. Watchdogs the worker — restarts it within 2s on death
  3. Bridges the UI pipe (\\.\pipe\ControlCenter_UI) to the HW pipe
  4. Pushes telemetry from worker → UI client
  5. Handles AC/battery power broadcast for power-save logic
  6. Manages idle RGB state machine (GetLastInputInfo polling)

Install:
  python cc_service.py install
  python cc_service.py start
  python cc_service.py stop
  python cc_service.py remove

Auto-restart on failure is configured by the installer (NSIS) via:
  sc failure ControlCenter reset=86400 actions=restart/5000/restart/5000/restart/10000

Requires: pip install pywin32
"""

import sys
import os
import time
import threading
import subprocess
import json
import traceback
import socket
import struct

_BASE = os.path.dirname(os.path.abspath(__file__))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)

# ── pywin32 service boilerplate ───────────────────────────────────────────────

try:
    import win32serviceutil
    import win32service
    import win32event
    import servicemanager
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False
    print("[SERVICE] pywin32 not installed — running in standalone mode")

from src.core.cc_pipe    import PipeServer, PipeClient, PIPE_UI, PIPE_HW
from src.core.ec_state   import load as ec_load, update as ec_update
from src.utils.power_monitor import PowerMonitor, IdleMonitor, RGB_ACTIVE, RGB_IDLE, RGB_SLEEP
from src.utils.profiles   import load_idle_settings, load_battery_charge_settings, save_battery_charge_settings

# ── Service constants ─────────────────────────────────────────────────────────

SERVICE_NAME    = "ControlCenter"
SERVICE_DISPLAY = "Gigabyte Control Center"
SERVICE_DESC    = "RGB keyboard, fan, and power management for Gigabyte laptops"
WORKER_SCRIPT   = os.path.join(_BASE, "hardware_worker.py")
WORKER_RESTART_DELAY = 2.0   # seconds before restarting dead worker
HEARTBEAT_INTERVAL   = 5.0   # seconds between pings to worker
HEARTBEAT_TIMEOUT    = 3     # missed pings before declaring worker dead
TCP_UI_HOST          = "127.0.0.1"
TCP_UI_PORT          = 51234


class TcpBridgeServer:
    def __init__(self, on_message):
        self._on_message = on_message
        self._server = None
        self._running = False
        self._thread = None

    def start(self):
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind((TCP_UI_HOST, TCP_UI_PORT))
        self._server.listen(5)
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        print(f"[SERVICE] TCP UI listening on {TCP_UI_HOST}:{TCP_UI_PORT}")

    def stop(self):
        self._running = False
        if self._server:
            try:
                self._server.close()
            except Exception:
                pass

    def _read_exact(self, connection, length):
        chunks = bytearray()
        while len(chunks) < length:
            chunk = connection.recv(length - len(chunks))
            if not chunk:
                return None
            chunks.extend(chunk)
        return bytes(chunks)

    def _run(self):
        while self._running:
            try:
                connection, _ = self._server.accept()
            except OSError:
                break
            threading.Thread(target=self._serve_client, args=(connection,), daemon=True).start()

    def _serve_client(self, connection):
        print("[TCP] UI client connected")
        with connection:
            while self._running:
                try:
                    header = self._read_exact(connection, 4)
                    if header is None:
                        break
                    length = struct.unpack("<I", header)[0]
                    if length <= 0 or length > 1048576:
                        break
                    payload = self._read_exact(connection, length)
                    if payload is None:
                        break
                    message = json.loads(payload.decode("utf-8"))
                    print(f"[TCP] command {message.get('cmd', '')}")
                    response = self._on_message(message)
                    if response is not None:
                        encoded = json.dumps(response).encode("utf-8")
                        connection.sendall(struct.pack("<I", len(encoded)) + encoded)
                except Exception as exc:
                    try:
                        encoded = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                        connection.sendall(struct.pack("<I", len(encoded)) + encoded)
                    except Exception:
                        pass
                    break


def build_worker_command() -> list[str]:
    if getattr(sys, "frozen", False) or hasattr(sys, "__compiled__"):
        return [sys.executable, "--worker"]
    return [sys.executable, "-m", "src.core.hardware_worker"]


# ── ServiceCore ───────────────────────────────────────────────────────────────

class ServiceCore:
    """
    Core logic shared between the Windows Service and standalone mode.
    """

    def __init__(self):
        self._worker_proc    = None
        self._hw_client      = None   # PipeClient to hardware_worker
        self._ui_server      = None   # PipeServer for UI clients
        self._running        = False
        self._watchdog_t     = None
        self._missed_pings   = 0
        self._ui_push_lock   = threading.Lock()
        self._tcp_server     = None
        self._local_keyboard = None

        # idle/power state
        idle_cfg = load_idle_settings()
        self._idle_cfg         = idle_cfg
        self._rgb_idle_state   = RGB_ACTIVE
        self._pre_idle_effect  = "static"
        self._on_ac            = None
        self._power_monitor    = None
        self._idle_monitor     = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self):
        self._running = True

        # Start UI pipe server (UI connects to this)
        self._ui_server = PipeServer(
            PIPE_UI,
            on_message    = self._handle_ui_cmd,
            on_connect    = lambda: print("[SERVICE] UI connected"),
            on_disconnect = lambda: print("[SERVICE] UI disconnected"),
        )
        self._ui_server.start()
        print(f"[SERVICE] UI pipe listening on {PIPE_UI}")

        self._tcp_server = TcpBridgeServer(self._handle_ui_cmd)
        self._tcp_server.start()

        # Start hardware worker
        self._spawn_worker()

        # Watchdog thread
        self._watchdog_t = threading.Thread(
            target=self._watchdog_loop, daemon=True)
        self._watchdog_t.start()

        # Power monitor (WM_POWERBROADCAST interrupt)
        self._power_monitor = PowerMonitor(
            root=None,
            on_ac_change      = self._on_ac_changed,
            on_battery_change = self._on_battery_changed,
        )
        self._power_monitor.start()

        # Idle monitor
        self._idle_monitor = IdleMonitor(
            root=None,
            idle_t1         = self._idle_cfg.get("idle_t1", 60),
            idle_t2         = self._idle_cfg.get("idle_t2", 300),
            on_state_change = self._on_idle_state,
            enabled         = self._idle_cfg.get("idle_rgb_enabled", True),
        )
        self._idle_monitor.start()

        print("[SERVICE] Started")

    def stop(self):
        self._running = False
        if self._idle_monitor:
            self._idle_monitor.stop()
        if self._tcp_server:
            self._tcp_server.stop()
        if self._ui_server:
            self._ui_server.stop()
        if self._hw_client:
            self._hw_client.disconnect()
        if self._worker_proc:
            try:
                self._worker_proc.terminate()
                self._worker_proc.wait(timeout=3)
            except Exception:
                pass
        print("[SERVICE] Stopped")

    # ── Worker management ──────────────────────────────────────────────────────

    def _spawn_worker(self):
        """Spawn hardware_worker.py as a child process."""
        try:
            self._worker_proc = subprocess.Popen(
                build_worker_command(),
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            print(f"[SERVICE] Worker spawned (pid={self._worker_proc.pid})")
            time.sleep(1.0)   # give worker time to open DLL and pipe

            self._hw_client = PipeClient(PIPE_HW)
            # start listening for telemetry pushed from worker
            self._hw_client.listen(self._on_hw_push)

        except Exception as e:
            print(f"[SERVICE] Failed to spawn worker: {e}")

    def _watchdog_loop(self):
        """Ping worker every HEARTBEAT_INTERVAL; restart if it stops responding."""
        while self._running:
            time.sleep(HEARTBEAT_INTERVAL)
            if not self._running:
                break

            # check if process is alive
            if self._worker_proc and self._worker_proc.poll() is not None:
                print(f"[SERVICE] Worker died (rc={self._worker_proc.returncode}), restarting...")
                self._restart_worker()
                continue

            # ping
            resp = self._hw_send({"cmd": "PING"})
            if resp is None:
                self._missed_pings += 1
                print(f"[SERVICE] Worker ping missed ({self._missed_pings}/{HEARTBEAT_TIMEOUT})")
                if self._missed_pings >= HEARTBEAT_TIMEOUT:
                    print("[SERVICE] Worker unresponsive, killing and restarting...")
                    self._restart_worker()
            else:
                self._missed_pings = 0

    def _restart_worker(self):
        self._missed_pings = 0
        try:
            if self._worker_proc:
                self._worker_proc.kill()
                self._worker_proc.wait(timeout=3)
        except Exception:
            pass
        if self._hw_client:
            self._hw_client.disconnect()
        time.sleep(WORKER_RESTART_DELAY)
        self._spawn_worker()

    # ── Command routing ───────────────────────────────────────────────────────

    def _get_local_keyboard(self):
        if self._local_keyboard is None:
            from src.core.dll_bridge import KeyboardDLL
            self._local_keyboard = KeyboardDLL()
        return self._local_keyboard

    def _handle_local_command(self, msg: dict) -> dict:
        cmd = msg.get("cmd", "")
        kb = self._get_local_keyboard()
        try:
            if cmd == "PING":
                return {"ok": True, "data": {"pong": True}}
            if cmd == "GET_STATUS":
                state = ec_load()
                if kb.available:
                    try:
                        state.update({
                            "rgb_r": int(kb.get_colour()["r"]),
                            "rgb_g": int(kb.get_colour()["g"]),
                            "rgb_b": int(kb.get_colour()["b"]),
                            "brightness": int(kb.get_brightness()),
                            "rgb_on": bool(kb.get_rgb_enabled()),
                            "fan_mode": int(kb.fan_get_mode()),
                            "fan_offset": int(kb.fan_get_offset()),
                            "power_mode": int(kb.get_power_mode()),
                        })
                    except Exception:
                        pass
                return {"ok": True, "data": {"available": bool(kb.available), "state": state}}
            if cmd == "GET_RGB":
                if kb.available:
                    return {"ok": True, "data": kb.get_colour()}
                state = ec_load()
                return {"ok": True, "data": {"r": state["rgb_r"], "g": state["rgb_g"], "b": state["rgb_b"]}}
            if cmd == "SET_RGB":
                r, g, b = int(msg["r"]), int(msg["g"]), int(msg["b"])
                if kb.available:
                    kb.set_colour(r, g, b)
                ec_update(rgb_r=r, rgb_g=g, rgb_b=b, rgb_on=True)
                return {"ok": True}
            if cmd == "SET_BRIGHTNESS":
                value = int(msg["value"])
                if kb.available:
                    kb.set_brightness(value)
                ec_update(brightness=value)
                return {"ok": True}
            if cmd == "SET_FAN":
                mode = int(msg["mode"])
                if kb.available:
                    kb.fan_set_mode(mode)
                ec_update(fan_mode=mode)
                return {"ok": True}
            if cmd == "SET_FAN_OFFSET":
                offset = int(msg["offset"])
                if kb.available:
                    kb.fan_set_offset(offset)
                ec_update(fan_offset=offset)
                return {"ok": True}
            if cmd == "SET_FAN_CUSTOM":
                points = msg.get("points") or []
                if len(points) != 3:
                    return {"ok": False, "error": "Expected 3 fan-curve points"}
                flat = []
                for point in points:
                    flat.extend((int(point[0]), int(point[1])))
                if kb.available:
                    kb.fan_set_custom(*flat)
                ec_update(fan_mode=6)
                return {"ok": True}
            if cmd == "FAN_ANTIDUST":
                if kb.available:
                    kb.fan_antidust()
                return {"ok": True}
            if cmd == "SET_POWER":
                mode = int(msg["mode"])
                if kb.available:
                    kb.set_power_mode(mode)
                ec_update(power_mode=mode)
                return {"ok": True}
            if cmd == "SET_BATTERY_CHARGE_LIMIT":
                lower = int(msg["lower"])
                upper = int(msg["upper"])
                if not kb.available:
                    return {"ok": False, "error": "Battery limiter unavailable"}
                result = kb.set_battery_charge_limit(lower, upper)
                settings = {
                    "battery_charge_enabled": True,
                    "battery_charge_lower": int(result.get("lower", lower)),
                    "battery_charge_upper": int(result.get("upper", upper)),
                    "battery_charge_mode": result.get("mode", "custom"),
                }
                if settings["battery_charge_mode"] == "custom":
                    settings["battery_charge_custom_lower"] = settings["battery_charge_lower"]
                    settings["battery_charge_custom_upper"] = settings["battery_charge_upper"]
                save_battery_charge_settings(settings)
                ec_update(**settings)
                return {"ok": True, "data": result}
            if cmd == "GET_BATTERY_CHARGE_LIMIT":
                if kb.available:
                    result = kb.get_battery_charge_limit()
                    if result:
                        return {"ok": True, "data": result}
                saved = load_battery_charge_settings()
                if saved.get("battery_charge_enabled"):
                    return {"ok": True, "data": {
                        "enabled": True,
                        "lower": saved["battery_charge_lower"],
                        "upper": saved["battery_charge_upper"],
                        "mode": saved["battery_charge_mode"],
                        "source": "settings",
                    }}
                return {"ok": True, "data": None}
            if cmd == "RGB_ON":
                if kb.available:
                    kb.turn_on()
                ec_update(rgb_on=True)
                return {"ok": True}
            if cmd == "RGB_OFF":
                if kb.available:
                    kb.turn_off()
                ec_update(rgb_on=False)
                return {"ok": True}
            if cmd == "SET_SLEEP_TIMER":
                seconds = int(msg.get("seconds", 0))
                if kb.available:
                    if seconds == 0:
                        kb.turn_sleep_timer_off()
                    else:
                        kb.set_sleep_timer(seconds)
                return {"ok": True}
            if cmd == "OVERRIDE_BOOT_EFFECT":
                if kb.available:
                    kb.override_boot_effect(bool(msg.get("suppress", True)))
                return {"ok": True}
            if cmd == "SET_HW_MODE":
                if kb.available:
                    kb.set_hw_mode(int(msg["mode"]))
                return {"ok": True}
            if cmd == "GET_FAN_STATUS":
                if kb.available:
                    return {"ok": True, "data": kb.fan_get_status()}
                return {"ok": True, "data": {}}
            if cmd == "GET_POWER_MODE":
                if kb.available:
                    return {"ok": True, "data": {"mode": kb.get_power_mode()}}
                return {"ok": True, "data": {"mode": ec_load().get("power_mode", 2)}}
            return {"ok": False, "error": f"Unknown command: {cmd}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _hw_send(self, cmd: dict) -> dict | None:
        """Use the direct DLL bridge; the worker named pipe is unavailable in this runtime."""
        return self._handle_local_command(cmd)

    def _handle_ui_cmd(self, msg: dict) -> dict:
        """Handle commands from the UI process."""
        cmd = msg.get("cmd", "")

        # Commands that update idle/power config in the service
        if cmd == "UPDATE_IDLE_CFG":
            self._idle_cfg.update(msg.get("cfg", {}))
            if hasattr(self, "_idle_monitor"):
                cfg = self._idle_cfg
                self._idle_monitor.idle_t1 = cfg.get("idle_t1", 60)
                self._idle_monitor.idle_t2 = cfg.get("idle_t2", 300)
                self._idle_monitor.enabled = cfg.get("idle_rgb_enabled", True)
            return {"ok": True}

        # Everything else: forward to hardware worker
        resp = self._hw_send(msg)
        if resp is None:
            return {"ok": False, "error": "Worker unavailable"}
        return resp

    def _on_hw_push(self, msg: dict):
        """Forward telemetry from worker to the UI client."""
        if self._ui_server:
            self._ui_server.push(msg)

    # ── Power / idle logic ────────────────────────────────────────────────────

    def _on_ac_changed(self, on_ac: bool):
        self._on_ac = on_ac
        from src.utils.profiles import load_idle_settings, load_power_mode
        cfg = load_idle_settings()
        if cfg.get("battery_powersave", True):
            if on_ac:
                mode = load_power_mode()
                self._hw_send({"cmd": "SET_POWER", "mode": mode})
            else:
                self._hw_send({"cmd": "SET_POWER", "mode": 1})  # POWER_SAVING
        # push battery event to UI
        if self._ui_server:
            self._ui_server.push({"type": "ac_change", "on_ac": on_ac})

    def _on_battery_changed(self, pct):
        if self._ui_server:
            self._ui_server.push({"type": "battery", "pct": pct})

    def _on_idle_state(self, new_state: str):
        if new_state == self._rgb_idle_state:
            return
        prev = self._rgb_idle_state
        self._rgb_idle_state = new_state

        state = ec_load()

        if new_state == RGB_ACTIVE:
            self._hw_send({"cmd": "RGB_ON"})
            self._hw_send({"cmd": "SET_BRIGHTNESS",
                           "value": state.get("brightness", 200)})
            self._hw_send({"cmd": "SET_RGB",
                           "r": state["rgb_r"],
                           "g": state["rgb_g"],
                           "b": state["rgb_b"]})

        elif new_state == RGB_IDLE:
            if prev == RGB_ACTIVE:
                self._pre_idle_effect = state.get("effect", "static")
            # dim to 30% breathing — worker handles colour, service dims
            r, g, b = state["rgb_r"], state["rgb_g"], state["rgb_b"]
            self._hw_send({"cmd": "SET_RGB",
                           "r": int(r*0.3), "g": int(g*0.3), "b": int(b*0.3)})

        elif new_state == RGB_SLEEP:
            if prev == RGB_ACTIVE:
                self._pre_idle_effect = state.get("effect", "static")
            self._hw_send({"cmd": "SET_BRIGHTNESS", "value": 0})
            self._hw_send({"cmd": "RGB_OFF"})

        # notify UI
        if self._ui_server:
            self._ui_server.push({"type": "idle_state", "state": new_state})


# ── Windows Service wrapper ───────────────────────────────────────────────────

if HAS_WIN32:
    class ControlCenterService(win32serviceutil.ServiceFramework):
        _svc_name_         = SERVICE_NAME
        _svc_display_name_ = SERVICE_DISPLAY
        _svc_description_  = SERVICE_DESC

        def __init__(self, args):
            win32serviceutil.ServiceFramework.__init__(self, args)
            self._stop_event = win32event.CreateEvent(None, 0, 0, None)
            self._core       = ServiceCore()

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self._stop_event)
            self._core.stop()

        def SvcDoRun(self):
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_INFORMATION_TYPE,
                servicemanager.PYS_SERVICE_STARTED,
                (self._svc_name_, ""))
            self._core.start()
            # Block until stop signal
            win32event.WaitForSingleObject(self._stop_event, win32event.INFINITE)


# ── Standalone mode (no pywin32) ──────────────────────────────────────────────

def run_standalone():
    """Run as a normal process instead of a Windows Service."""
    print("[SERVICE] Running in standalone mode (no pywin32)")
    core = ServiceCore()
    core.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        core.stop()


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if HAS_WIN32 and len(sys.argv) > 1 and sys.argv[1] in (
            "install", "remove", "start", "stop", "restart", "debug"):
        win32serviceutil.HandleCommandLine(ControlCenterService)
    else:
        run_standalone()
