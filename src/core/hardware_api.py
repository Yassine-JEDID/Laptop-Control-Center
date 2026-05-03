"""
hardware_api.py
---------------
Hardware API for the UI.

The UI should import ``keyboard`` from this module instead of talking to the
DLL wrapper directly. For now we run in direct-DLL mode by default and only
use the named-pipe service when explicitly requested through the environment.
"""

from __future__ import annotations

import concurrent.futures
import os
import sys
import threading
from typing import Any

from src.core.cc_pipe import PIPE_UI, PipeClient
from src.core.dll_bridge import KeyboardDLL


class ServiceBackedKeyboard:
    POWER_QUIET = KeyboardDLL.POWER_QUIET
    POWER_SAVING = KeyboardDLL.POWER_SAVING
    POWER_PERFORMANCE = KeyboardDLL.POWER_PERFORMANCE
    POWER_ENTERTAINMENT = KeyboardDLL.POWER_ENTERTAINMENT

    FAN_AUTO = KeyboardDLL.FAN_AUTO
    FAN_MAX = KeyboardDLL.FAN_MAX
    FAN_MAXQ = KeyboardDLL.FAN_MAXQ
    FAN_CUSTOM = KeyboardDLL.FAN_CUSTOM

    HW_MODE_BREATH = KeyboardDLL.HW_MODE_BREATH
    HW_MODE_CYCLE = KeyboardDLL.HW_MODE_CYCLE
    HW_MODE_RANDOM = KeyboardDLL.HW_MODE_RANDOM
    HW_MODE_DANCE = KeyboardDLL.HW_MODE_DANCE
    HW_MODE_TEMPO = KeyboardDLL.HW_MODE_TEMPO
    HW_MODE_FLASH = KeyboardDLL.HW_MODE_FLASH
    HW_MODE_WAVE = KeyboardDLL.HW_MODE_WAVE

    def __init__(self):
        self._local: KeyboardDLL | None = None
        self._pipe = PipeClient(PIPE_UI)
        self._mode_lock = threading.Lock()
        self._mode: str | None = None
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._allow_local_fallback = True
        self._use_service = os.environ.get("CC_USE_SERVICE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    @property
    def available(self) -> bool:
        if self._backend_name() == "service":
            return True
        return self._get_local().available

    def _get_local(self) -> KeyboardDLL:
        if self._local is None:
            self._local = KeyboardDLL()
        return self._local

    def _backend_name(self) -> str:
        with self._mode_lock:
            if self._mode is not None:
                return self._mode

        if self._use_service and self._pipe.connect():
            mode = "service"
        else:
            mode = "local"
        with self._mode_lock:
            self._mode = mode
        return mode

    def _service_only_unavailable(self, action: str):
        raise RuntimeError(f"{action} requires the background service to be installed and running")

    def _send_sync(self, cmd: dict[str, Any]) -> dict[str, Any] | None:
        if self._backend_name() != "service":
            return None
        return self._pipe.send_with_retry(cmd)

    def _send_async(self, cmd: dict[str, Any]) -> None:
        if self._backend_name() == "service":
            self._executor.submit(self._pipe.send_with_retry, cmd)

    @staticmethod
    def _unwrap(resp: dict[str, Any] | None, default=None):
        if not isinstance(resp, dict) or not resp.get("ok"):
            return default
        return resp.get("data", default)

    def set_colour(self, r: int, g: int, b: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_RGB", "r": int(r), "g": int(g), "b": int(b)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("RGB control")
        self._get_local().set_colour(r, g, b)

    def set_brightness(self, value: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_BRIGHTNESS", "value": int(value)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Brightness control")
        self._get_local().set_brightness(value)

    def turn_on(self):
        if self._backend_name() == "service":
            self._send_async({"cmd": "RGB_ON"})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("RGB control")
        self._get_local().turn_on()

    def turn_off(self):
        if self._backend_name() == "service":
            self._send_async({"cmd": "RGB_OFF"})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("RGB control")
        self._get_local().turn_off()

    def set_sleep_timer(self, seconds: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_SLEEP_TIMER", "seconds": int(seconds)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Sleep timer")
        self._get_local().set_sleep_timer(seconds)

    def turn_sleep_timer_off(self):
        self.set_sleep_timer(0)

    def override_boot_effect(self, suppress: bool):
        if self._backend_name() == "service":
            self._send_async({"cmd": "OVERRIDE_BOOT_EFFECT", "suppress": bool(suppress)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Boot effect control")
        self._get_local().override_boot_effect(suppress)

    def set_hw_mode(self, mode: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_HW_MODE", "mode": int(mode)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Hardware lighting mode")
        self._get_local().set_hw_mode(mode)

    def set_power_mode(self, mode: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_POWER", "mode": int(mode)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Power mode")
        self._get_local().set_power_mode(mode)

    def set_battery_charge_limit(self, lower: int, upper: int):
        if self._backend_name() == "service":
            resp = self._send_sync({
                "cmd": "SET_BATTERY_CHARGE_LIMIT",
                "lower": int(lower),
                "upper": int(upper),
            })
            if not isinstance(resp, dict) or not resp.get("ok"):
                raise RuntimeError((resp or {}).get("error", "Battery limiter unavailable"))
            data = resp.get("data", {})
            if isinstance(data, dict):
                return data
            return {"lower": int(lower), "upper": int(upper), "mode": "custom"}
        if not self._allow_local_fallback:
            self._service_only_unavailable("Battery charge limit")
        return self._get_local().set_battery_charge_limit(lower, upper)

    def get_battery_charge_limit(self):
        if self._backend_name() == "service":
            data = self._unwrap(self._send_sync({"cmd": "GET_BATTERY_CHARGE_LIMIT"}), None)
            if isinstance(data, dict):
                return data
            return None
        if not self._allow_local_fallback:
            return None
        return self._get_local().get_battery_charge_limit()

    def get_power_mode(self) -> int:
        if self._backend_name() == "service":
            data = self._unwrap(self._send_sync({"cmd": "GET_POWER_MODE"}), {})
            if isinstance(data, dict) and "mode" in data:
                return int(data["mode"])
        if not self._allow_local_fallback:
            return self.POWER_PERFORMANCE
        return self._get_local().get_power_mode()

    def fan_set_mode(self, mode: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_FAN", "mode": int(mode)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Fan mode")
        self._get_local().fan_set_mode(mode)

    def fan_set_offset(self, offset: int):
        if self._backend_name() == "service":
            self._send_async({"cmd": "SET_FAN_OFFSET", "offset": int(offset)})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Fan offset")
        self._get_local().fan_set_offset(offset)

    def fan_antidust(self):
        if self._backend_name() == "service":
            self._send_async({"cmd": "FAN_ANTIDUST"})
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Anti-dust fan mode")
        self._get_local().fan_antidust()

    def fan_set_custom(self, t1: int, d1: int, t2: int, d2: int, t3: int, d3: int):
        if self._backend_name() == "service":
            self._send_sync({
                "cmd": "SET_FAN_CUSTOM",
                "points": [
                    [int(t1), int(d1)],
                    [int(t2), int(d2)],
                    [int(t3), int(d3)],
                ],
            })
            return
        if not self._allow_local_fallback:
            self._service_only_unavailable("Custom fan curve")
        self._get_local().fan_set_custom(t1, d1, t2, d2, t3, d3)

    def fan_get_status(self) -> dict[str, Any]:
        if self._backend_name() == "service":
            data = self._unwrap(self._send_sync({"cmd": "GET_FAN_STATUS"}), {})
            if isinstance(data, dict):
                return data
        if not self._allow_local_fallback:
            return {}
        return self._get_local().fan_get_status()

    def fan_get_mode(self) -> int:
        if self._backend_name() == "service":
            data = self._unwrap(self._send_sync({"cmd": "GET_STATUS"}), {})
            if isinstance(data, dict):
                state = data.get("state", {})
                if isinstance(state, dict) and "fan_mode" in state:
                    return int(state["fan_mode"])
        if not self._allow_local_fallback:
            return self.FAN_AUTO
        return self._get_local().fan_get_mode()

    def fan_get_offset(self) -> int:
        if self._backend_name() == "service":
            data = self._unwrap(self._send_sync({"cmd": "GET_STATUS"}), {})
            if isinstance(data, dict):
                state = data.get("state", {})
                if isinstance(state, dict) and "fan_offset" in state:
                    return int(state["fan_offset"])
        if not self._allow_local_fallback:
            return 0
        return self._get_local().fan_get_offset()

    def get_capabilities(self) -> dict[str, Any]:
        if self._backend_name() == "service":
            data = self._unwrap(self._send_sync({"cmd": "GET_CAPABILITIES"}), {})
            if isinstance(data, dict):
                return data
        if not self._allow_local_fallback:
            return {}
        return self._get_local().get_capabilities()


keyboard = ServiceBackedKeyboard()
