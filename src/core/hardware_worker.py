"""
hardware_worker.py
------------------
Isolated process that owns InsydeDCHU.dll exclusively.

Architecture:
  - Spawned by cc_service.py as a child process
  - Listens on \\.\pipe\ControlCenter_HW
  - Executes all EC/DLL commands from the service
  - Pushes telemetry to the service every 750ms
  - On startup: re-applies last known state from ec_state.json
  - On crash: Windows SCM restarts the service which re-spawns this process
  - SetUnhandledExceptionFilter logs native crashes before death

Run as: python hardware_worker.py
Never import this from the UI process.
"""

import sys
import os
import time
import threading
import ctypes
import traceback
import json
import concurrent.futures

# ── Native crash handler ──────────────────────────────────────────────────────
# Catches access violations and other SEH exceptions that bypass Python's
# try/except, writes to crash.log, then lets the process die cleanly.

def _install_crash_handler():
    try:
        EXCEPTION_HANDLER = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p)

        def _handler(exc_info_ptr):
            try:
                base = os.path.dirname(os.path.abspath(sys.executable))
                with open(os.path.join(base, "hw_crash.log"), "a") as f:
                    f.write(f"[HW_WORKER] Native crash at {time.time()}\n")
                    f.write(traceback.format_exc())
            except Exception:
                pass
            return 0   # EXCEPTION_CONTINUE_SEARCH — let Windows handle it

        handler = EXCEPTION_HANDLER(_handler)
        ctypes.windll.kernel32.SetUnhandledExceptionFilter(handler)
        # keep reference so GC doesn't collect
        _install_crash_handler._handler_ref = handler
    except Exception:
        pass

_install_crash_handler()

# ── Add project root to path ──────────────────────────────────────────────────
_BASE = os.path.dirname(os.path.abspath(__file__))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)

# ── Imports (after path setup) ────────────────────────────────────────────────
from .cc_pipe  import PipeServer, PIPE_HW
from .ec_state import load as ec_load, save as ec_save, update as ec_update
from ..utils.monitor  import get_cpu_usage, get_gpu_stats
from ..utils.profiles import save_battery_charge_settings

try:
    ctypes.windll.ole32.CoInitializeEx(None, 0)
except Exception:
    pass

# ── DLL probe: retry if handle not yet released ───────────────────────────────

def _probe_dll(keyboard, retries=3, wait=0.5) -> bool:
    """
    Try GetDCHU_Data_Integer(0) to verify the DLL has a working EC handle.
    Retries up to `retries` times waiting `wait` seconds between attempts.
    """
    for i in range(retries):
        try:
            val = ctypes.c_int(0)
            ret = keyboard.dll.GetDCHU_Data_Integer(0, ctypes.byref(val))
            if ret >= 0:
                return True
        except Exception:
            pass
        print(f"[HW_WORKER] DLL probe attempt {i+1}/{retries} failed, waiting...")
        time.sleep(wait)
    return False


def _kill_zombie_workers():
    """Kill any other hardware_worker.py processes to release the EC handle."""
    try:
        import subprocess
        my_pid = os.getpid()
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq python.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=5)
        # Can't reliably identify by script name from tasklist alone,
        # so we use a lock file approach instead.
    except Exception:
        pass

    # Lock file approach: write our PID, check for stale lock
    lock_path = os.path.join(_BASE, ".hw_worker.lock")
    try:
        if os.path.exists(lock_path):
            with open(lock_path) as f:
                old_pid = int(f.read().strip())
            # try to terminate the old process
            PROCESS_TERMINATE = 0x0001
            h = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, old_pid)
            if h:
                ctypes.windll.kernel32.TerminateProcess(h, 0)
                ctypes.windll.kernel32.CloseHandle(h)
                time.sleep(0.5)   # wait for EC handle release
    except Exception:
        pass

    # Write our own PID
    try:
        with open(lock_path, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def _remove_lock():
    try:
        lock_path = os.path.join(_BASE, ".hw_worker.lock")
        if os.path.exists(lock_path):
            os.remove(lock_path)
    except Exception:
        pass


# ── Worker ────────────────────────────────────────────────────────────────────

class HardwareWorker:
    TELEMETRY_INTERVAL = 0.75   # seconds

    def __init__(self):
        self._keyboard    = None
        self._pipe        = None
        self._running     = False
        self._telemetry_t = None
        self._executor    = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._sys_result  = None   # latest sys-fetch result

    def start(self):
        _kill_zombie_workers()

        # Load DLL
        from src.core.dll_bridge import KeyboardDLL
        self._keyboard = KeyboardDLL()

        if self._keyboard.available:
            if not _probe_dll(self._keyboard):
                print("[HW_WORKER] DLL probe failed — EC handle may be stuck")
            # re-apply last known state
            self._restore_state()
        else:
            print("[HW_WORKER] DLL not available — running in demo mode")

        # Start pipe server
        self._pipe = PipeServer(
            PIPE_HW,
            on_message   = self._handle_cmd,
            on_connect   = lambda: print("[HW_WORKER] Service connected"),
            on_disconnect= lambda: print("[HW_WORKER] Service disconnected"),
        )
        self._pipe.start()
        print("[HW_WORKER] Listening on", PIPE_HW)

        # Start telemetry pusher
        self._running     = True
        self._telemetry_t = threading.Thread(target=self._telemetry_loop, daemon=True)
        self._telemetry_t.start()

        # Block main thread
        try:
            while self._running:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self._running = False
            _remove_lock()
            print("[HW_WORKER] Exiting")

    def _restore_state(self):
        """Re-apply last EC state from ec_state.json after restart."""
        state = ec_load()
        print(f"[HW_WORKER] Restoring state: {state}")
        kb = self._keyboard
        try:
            if state.get("rgb_on", True):
                kb.turn_on()
                kb.set_brightness(state.get("brightness", 200))
                kb.set_colour(state["rgb_r"], state["rgb_g"], state["rgb_b"])
            else:
                kb.turn_off()
            kb.fan_set_mode(state.get("fan_mode", 0))
            kb.set_power_mode(state.get("power_mode", 2))
            if state.get("battery_charge_enabled"):
                kb.set_battery_charge_limit(
                    state.get("battery_charge_lower", 50),
                    state.get("battery_charge_upper", 70),
                )
            else:
                self._discover_battery_charge_state()
            kb.turn_sleep_timer_off()
        except Exception as e:
            print(f"[HW_WORKER] Restore failed: {e}")

    def _discover_battery_charge_state(self):
        """Seed JSON from the OEM/DLL battery limiter when app state is empty."""
        kb = self._keyboard
        if not kb or not kb.available:
            return

        try:
            state = kb.get_battery_charge_limit()
        except Exception as e:
            print(f"[HW_WORKER] Battery limiter discovery failed: {e}")
            return

        if not state or not state.get("enabled"):
            print("[HW_WORKER] Battery limiter discovery found no enabled OEM state")
            return

        lower = int(state["lower"])
        upper = int(state["upper"])
        mode = str(state.get("mode", "custom"))
        print(
            "[HW_WORKER] Discovered battery limiter from "
            f"{state.get('source', 'dll')}: {lower}-{upper} ({mode})"
        )
        ec_update(
            battery_charge_enabled=True,
            battery_charge_lower=lower,
            battery_charge_upper=upper,
            battery_charge_mode=mode,
        )
        settings = {
            "battery_charge_enabled": True,
            "battery_charge_lower": lower,
            "battery_charge_upper": upper,
            "battery_charge_mode": mode,
        }
        if mode == "custom":
            settings["battery_charge_custom_lower"] = lower
            settings["battery_charge_custom_upper"] = upper
        save_battery_charge_settings(settings)

    def _handle_cmd(self, msg: dict) -> dict:
        cmd = msg.get("cmd", "")
        kb  = self._keyboard

        try:
            if cmd == "PING":
                return {"ok": True, "data": {"pong": True}}

            elif cmd == "GET_STATUS":
                return {"ok": True, "data": {
                    "available": kb.available if kb else False,
                    "state":     ec_load(),
                }}

            elif cmd == "SET_RGB":
                r, g, b = int(msg["r"]), int(msg["g"]), int(msg["b"])
                if kb and kb.available:
                    kb._set_colour_main(r, g, b)
                ec_update(rgb_r=r, rgb_g=g, rgb_b=b, rgb_on=True)
                return {"ok": True}

            elif cmd == "SET_BRIGHTNESS":
                val = int(msg["value"])
                if kb and kb.available:
                    kb._set_brightness_main(val)
                ec_update(brightness=val)
                return {"ok": True}

            elif cmd == "SET_FAN":
                mode = int(msg["mode"])
                if kb and kb.available:
                    kb.fan_set_mode(mode)
                ec_update(fan_mode=mode)
                return {"ok": True}

            elif cmd == "SET_FAN_OFFSET":
                offset = int(msg["offset"])
                if kb and kb.available:
                    kb.fan_set_offset(offset)
                ec_update(fan_offset=offset)
                return {"ok": True}

            elif cmd == "FAN_ANTIDUST":
                if kb and kb.available:
                    kb.fan_antidust()
                return {"ok": True}

            elif cmd == "SET_FAN_CUSTOM":
                points = msg.get("points") or []
                if len(points) != 3:
                    return {"ok": False, "error": "Expected 3 fan-curve points"}
                flat = []
                for point in points:
                    if not isinstance(point, (list, tuple)) or len(point) != 2:
                        return {"ok": False, "error": "Invalid fan-curve point"}
                    flat.extend((int(point[0]), int(point[1])))
                if kb and kb.available:
                    kb.fan_set_custom(*flat)
                ec_update(fan_mode=kb.FAN_CUSTOM if kb else 6)
                return {"ok": True}

            elif cmd == "SET_POWER":
                mode = int(msg["mode"])
                if kb and kb.available:
                    kb.set_power_mode(mode)
                ec_update(power_mode=mode)
                return {"ok": True}

            elif cmd == "SET_BATTERY_CHARGE_LIMIT":
                lower = int(msg["lower"])
                upper = int(msg["upper"])
                if not kb or not kb.available:
                    return {"ok": False, "error": "Battery limiter unavailable"}

                result = kb.set_battery_charge_limit(lower, upper)
                ec_update(
                    battery_charge_enabled=True,
                    battery_charge_lower=int(result["lower"]),
                    battery_charge_upper=int(result["upper"]),
                    battery_charge_mode=result["mode"],
                )
                return {"ok": True, "data": result}

            elif cmd == "GET_BATTERY_CHARGE_LIMIT":
                state = ec_load()
                if state.get("battery_charge_enabled"):
                    return {"ok": True, "data": {
                        "enabled": True,
                        "lower": int(state.get("battery_charge_lower", 70)),
                        "upper": int(state.get("battery_charge_upper", 80)),
                        "mode": state.get("battery_charge_mode", "custom"),
                        "source": "ec_state",
                    }}
                if kb and kb.available:
                    discovered = kb.get_battery_charge_limit()
                    if discovered:
                        return {"ok": True, "data": discovered}
                return {"ok": True, "data": None}

            elif cmd == "RGB_ON":
                if kb and kb.available: kb.turn_on()
                ec_update(rgb_on=True)
                return {"ok": True}

            elif cmd == "RGB_OFF":
                if kb and kb.available: kb.turn_off()
                ec_update(rgb_on=False)
                return {"ok": True}

            elif cmd == "SET_SLEEP_TIMER":
                secs = int(msg.get("seconds", 0))
                if kb and kb.available:
                    if secs == 0: kb.turn_sleep_timer_off()
                    else:         kb.set_sleep_timer(secs)
                return {"ok": True}

            elif cmd == "OVERRIDE_BOOT_EFFECT":
                suppress = bool(msg.get("suppress", True))
                if kb and kb.available:
                    kb.override_boot_effect(suppress)
                return {"ok": True}

            elif cmd == "SET_HW_MODE":
                mode = int(msg["mode"])
                if kb and kb.available:
                    kb.set_hw_mode(mode)
                return {"ok": True}

            elif cmd == "GET_FAN_STATUS":
                if kb and kb.available:
                    return {"ok": True, "data": kb.fan_get_status()}
                return {"ok": True, "data": {}}

            elif cmd == "GET_POWER_MODE":
                if kb and kb.available:
                    return {"ok": True, "data": {"mode": kb.get_power_mode()}}
                return {"ok": True, "data": {"mode": 2}}

            elif cmd == "GET_CAPABILITIES":
                if kb and kb.available:
                    return {"ok": True, "data": kb.get_capabilities()}
                return {"ok": True, "data": {}}

            else:
                return {"ok": False, "error": f"Unknown command: {cmd}"}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _telemetry_loop(self):
        """Push telemetry to the service every TELEMETRY_INTERVAL seconds."""
        while self._running:
            time.sleep(self.TELEMETRY_INTERVAL)
            try:
                data = {"type": "telemetry"}
                kb = self._keyboard

                # DLL data (synchronous, safe — we're in the worker process)
                if kb and kb.available:
                    try:
                        s = kb.fan_get_status()
                        data.update({
                            "cpu_rpm":  s.get("CPU_FAN_rpm", 0),
                            "gpu_rpm":  s.get("GPU_FAN_rpm", 0),
                            "cpu_temp": s.get("cpu_temp", 0),
                            "gpu_temp": s.get("gpu_temp", 0),
                        })
                    except Exception:
                        pass

                # System data (psutil/nvml)
                try:
                    data["cpu_usage"] = get_cpu_usage()
                except Exception:
                    pass
                try:
                    g = get_gpu_stats()
                    data["gpu_usage"] = g.get("usage")
                    data["gpu_power"] = g.get("power")
                    if not data.get("gpu_temp"):
                        data["gpu_temp"] = g.get("temp")
                except Exception:
                    pass

                if self._pipe:
                    self._pipe.push(data)

            except Exception:
                pass


if __name__ == "__main__":
    worker = HardwareWorker()
    worker.start()
