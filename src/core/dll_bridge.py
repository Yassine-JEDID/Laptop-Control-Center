"""
dll_bridge.py
-------------
ctypes wrapper for InsydeDCHU.dll
Exposes a singleton 'keyboard' used throughout the app.

Reverse-engineered from keyboardled_reverse C# source.

IMPORTANT: InsydeDCHU.dll must be called from the main thread only.
set_colour() and set_brightness() are safe to call from any thread -
they post to tkinter's main loop if called from a background thread.
"""

import ctypes
import ctypes.wintypes
import os
import sys
import threading

# Initialize COM on the main thread (STA) before loading the DLL.
# InsydeDCHU.dll likely uses COM/WMI internally and requires this.
try:
    ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_APARTMENTTHREADED = 0
except Exception:
    pass

_BV = "afc286bff4914dd32f123df5ebebde87"  # build variant tag

_main_thread_id = threading.main_thread().ident
_tk_root = None   # set by main_window after tk.Tk() is created
_dll_lock = threading.Lock()  # serialise ALL DLL calls, reads and writes


def set_tk_root(root):
    global _tk_root
    _tk_root = root


def _ptr(arr):
    return ctypes.cast(arr, ctypes.POINTER(ctypes.c_ubyte))


def _candidate_paths():
    seen = set()
    frozen = getattr(sys, "frozen", False) or hasattr(sys, "__compiled__")
    bases = []
    if hasattr(sys, "_MEIPASS"):
        bases.append(sys._MEIPASS)
    bases.append(os.path.dirname(os.path.abspath(sys.executable)))
    if not frozen:
        bases.append(os.path.dirname(os.path.abspath(__file__)))
    bases.append(os.getcwd())
    for base in bases:
        path = os.path.join(base, "InsydeDCHU.dll")
        norm = os.path.normcase(os.path.abspath(path))
        if norm not in seen:
            seen.add(norm)
            yield path


def _resolve_dll_path():
    for path in _candidate_paths():
        if os.path.exists(path):
            return path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "InsydeDCHU.dll")


class KeyboardDLL:
    def __init__(self):
        self.dll = None
        self.available = False
        self._pending = None
        self._load()

    def _load(self):
        try:
            dll_path = _resolve_dll_path()
            self.dll = ctypes.WinDLL(dll_path)
            self.dll.SetDCHU_Data.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int]
            self.dll.SetDCHU_Data.restype = ctypes.c_int
            self.dll.SetDCHU_DataEx.argtypes = [
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_ubyte),
                ctypes.c_int,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            self.dll.SetDCHU_DataEx.restype = ctypes.c_int
            self.dll.GetDCHU_Data_Buffer.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            self.dll.GetDCHU_Data_Buffer.restype = ctypes.c_int
            self.dll.GetDCHU_Data_Integer.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
            self.dll.GetDCHU_Data_Integer.restype = ctypes.c_int
            self.dll.WriteAppSettings.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            self.dll.WriteAppSettings.restype = ctypes.c_int
            self.dll.ReadAppSettings.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            self.dll.ReadAppSettings.restype = ctypes.c_int
            self.available = True
            print(f"[OK] InsydeDCHU.dll loaded from {dll_path}")
        except Exception as e:
            print(f"[DEMO] DLL not loaded: {e}")
            print(f"[DEMO] Candidate DLL paths: {list(_candidate_paths())}")

    def _on_main_thread(self):
        return threading.current_thread().ident == _main_thread_id

    def _dispatch(self, fn, *args):
        if self._on_main_thread() or _tk_root is None:
            fn(*args)
        else:
            _tk_root.after(0, lambda: fn(*args))

    def _set(self, cmd, *values):
        if not self.available:
            return
        with _dll_lock:
            buf = (ctypes.c_ubyte * len(values))(*values)
            self.dll.SetDCHU_Data(cmd, _ptr(buf), len(values))

    def _write(self, page, offset, *values):
        if not self.available:
            return
        with _dll_lock:
            buf = (ctypes.c_ubyte * len(values))(*values)
            self.dll.WriteAppSettings(page, offset, len(values), _ptr(buf))

    def _read(self, page, offset, length):
        buf = (ctypes.c_ubyte * length)()
        if self.available:
            with _dll_lock:
                self.dll.ReadAppSettings(page, offset, length, _ptr(buf))
        return list(buf)

    def _get_buf(self, cmd, length=256):
        buf = (ctypes.c_ubyte * length)()
        if self.available:
            with _dll_lock:
                self.dll.GetDCHU_Data_Buffer(cmd, _ptr(buf))
        return list(buf)

    def _get_int(self, cmd):
        val = ctypes.c_int(0)
        if self.available:
            with _dll_lock:
                self.dll.GetDCHU_Data_Integer(cmd, ctypes.byref(val))
        return val.value

    # Keyboard backlight
    def set_colour(self, r: int, g: int, b: int):
        self._pending = (r, g, b)
        self._dispatch(self._flush_colour)

    def _flush_colour(self):
        if self._pending is None:
            return
        r, g, b = self._pending
        self._pending = None
        self._set_colour_main(r, g, b)

    @staticmethod
    def _normalize_battery_charge_result(lower_limit: int, upper_limit: int, mode=None) -> dict:
        lower_limit = max(0, min(100, int(lower_limit)))
        upper_limit = max(0, min(100, int(upper_limit)))

        if lower_limit > upper_limit:
            lower_limit, upper_limit = upper_limit, lower_limit
        if lower_limit == upper_limit:
            if upper_limit < 100:
                upper_limit += 1
            elif lower_limit > 0:
                lower_limit -= 1

        if mode is None:
            if lower_limit == 95 and upper_limit == 100:
                mode = "max"
            elif lower_limit == 70 and upper_limit == 80:
                mode = "recommended"
            else:
                mode = "custom"

        return {
            "lower": lower_limit,
            "upper": upper_limit,
            "mode": mode,
        }

    @classmethod
    def _decode_battery_charge_payload(cls, data) -> dict | None:
        values = [int(v) for v in data]

        def decode_at(idx):
            if idx < 0 or idx + 3 >= len(values):
                return None
            marker, flag, lower, upper = values[idx], values[idx + 1], values[idx + 2], values[idx + 3]
            if marker != 0x1F or flag not in (0x00, 0x01):
                return None
            if flag == 0x00:
                return cls._normalize_battery_charge_result(95, 100, "max")
            if 0 <= lower < upper <= 100:
                return cls._normalize_battery_charge_result(lower, upper)
            return None

        # SetDCHU_DataEx uses 1F flag lower upper. Some firmware mirrors the
        # same shape in GetDCHU_Data_Buffer(4), so prefer an exact decode.
        decoded = decode_at(0)
        if decoded:
            return decoded
        for idx, value in enumerate(values[:-3]):
            if value == 0x1F:
                decoded = decode_at(idx)
                if decoded:
                    return decoded

        return None

    def get_battery_charge_limit(self) -> dict | None:
        """Read the current OEM battery charge limiter without changing it."""
        if not self.available:
            return None

        payload = self._decode_battery_charge_payload(self._get_buf(4, 256))
        if payload:
            payload["enabled"] = True
            payload["source"] = "buffer"
            return payload

        settings = self._read(1, 46, 64)
        if not settings:
            return None

        mode_flag = settings[0]
        if mode_flag == 0x00 and len(settings) >= 3 and settings[1] == 95 and settings[2] == 100:
            payload = self._normalize_battery_charge_result(95, 100, "max")
            payload["enabled"] = True
            payload["source"] = "app_settings"
            return payload

        if mode_flag == 0x01:
            candidates = []
            if len(settings) >= 3:
                candidates.append((settings[1], settings[2]))
            for idx in range(1, len(settings) - 1):
                candidates.append((settings[idx], settings[idx + 1]))
            for lower, upper in candidates:
                if 0 <= int(lower) < int(upper) <= 100:
                    payload = self._normalize_battery_charge_result(lower, upper)
                    payload["enabled"] = True
                    payload["source"] = "app_settings"
                    return payload

        return None


    def set_battery_charge_limit(self, lower_limit: int, upper_limit: int) -> dict:
        """
        Configure the battery hold range through SetDCHU_DataEx(command=4).

        Observed payloads:
          - Custom/recommended: 1F 01 lower upper
          - Max charge mode:    1F 00 5F 64
        """
        normalized = self._normalize_battery_charge_result(lower_limit, upper_limit)
        lower_limit = normalized["lower"]
        upper_limit = normalized["upper"]

        is_max_mode = lower_limit == 95 and upper_limit == 100
        mode_flag = 0x00 if is_max_mode else 0x01

        buf = (ctypes.c_ubyte * 256)()
        buf[0] = 0x1F
        buf[1] = mode_flag
        buf[2] = lower_limit
        buf[3] = upper_limit

        result = -1
        if self.available:
            with _dll_lock:
                out_a = (ctypes.c_ubyte * 256)()
                out_b = (ctypes.c_ubyte * 256)()
                out_len = ctypes.c_int(0)
                out_status = ctypes.c_int(0)
                result = self.dll.SetDCHU_DataEx(
                    4,
                    _ptr(buf),
                    256,
                    ctypes.byref(out_a),
                    ctypes.byref(out_b),
                    256,
                    ctypes.byref(out_len),
                    ctypes.byref(out_status),
                )
                if result >= 0 and not is_max_mode:
                    mode = ctypes.c_ubyte(0x01)
                    self.dll.WriteAppSettings(1, 46, 1, ctypes.byref(mode))

        return {
            "result": int(result),
            "lower": lower_limit,
            "upper": upper_limit,
            "mode": "max" if is_max_mode else "custom",
        }

    def _set_colour_main(self, r: int, g: int, b: int):
        self._set(103, g, r, b, 240)
        self._write(2, 81, r, g, b)
        self._write(2, 32, 8)

    def set_brightness(self, value: int):
        self._dispatch(self._set_brightness_main, value)

    def get_colour(self):
        data = self._read(2, 81, 3)
        return {"r": data[0], "g": data[1], "b": data[2]}

    def get_brightness(self):
        return self._read(2, 35, 1)[0]

    def get_rgb_enabled(self):
        return self._read(2, 34, 1)[0] == 0

    def _set_brightness_main(self, value: int):
        self._set(103, value, 0, 0, 244)
        self._write(2, 35, value)

    def turn_on(self):
        self._set(103, 0, 0, 0, 243)
        self._write(2, 34, 0)

    def turn_off(self):
        self._set(103, 1, 0, 0, 243)
        self._write(2, 34, 1)

    def set_sleep_timer(self, seconds: int):
        lo = seconds & 0xFF
        hi = (seconds >> 8) & 0xFF
        self._set(103, lo, hi, 0, 246)
        self._write(2, 36, lo, hi)

    def turn_sleep_timer_off(self):
        self.set_sleep_timer(0)

    def override_boot_effect(self, suppress: bool):
        val = 1 if suppress else 0
        self._set(103, val, 0, 0, 247)
        self._write(2, 37, val)

    HW_MODE_BREATH = 1
    HW_MODE_CYCLE = 2
    HW_MODE_RANDOM = 3
    HW_MODE_DANCE = 4
    HW_MODE_TEMPO = 5
    HW_MODE_FLASH = 6
    HW_MODE_WAVE = 7

    def set_hw_mode(self, mode: int):
        self._set(103, mode, 0, 0, 0xF1)
        self._write(2, 33, mode)

    POWER_QUIET = 0
    POWER_SAVING = 1
    POWER_PERFORMANCE = 2
    POWER_ENTERTAINMENT = 3

    def set_power_mode(self, mode: int):
        self._set(121, mode, 0, 0, 25)
        self._write(1, 1, mode)

    def get_power_mode(self) -> int:
        return self._read(1, 1, 1)[0]

    FAN_AUTO = 0
    FAN_MAX = 1
    FAN_MAXQ = 5
    FAN_CUSTOM = 6

    def fan_set_mode(self, mode: int):
        self._set(121, mode, 0, 0, 1)
        self._write(4, 5, mode)

    def fan_set_offset(self, offset: int):
        self._set(121, offset, 0, 0, 14)
        self._write(4, 7, offset)

    def fan_antidust(self):
        self._set(121, 1, 0, 0, 41)

    def fan_set_custom(self, T1, D1, T2, D2, T3, D3):
        self.fan_set_mode(self.FAN_CUSTOM)
        buf = (ctypes.c_ubyte * 256)()
        buf[2] = T2
        buf[3] = round(D2 / 100.0 * 255)
        buf[4] = T3
        buf[5] = round(D3 / 100.0 * 255)

        def slope(dD, dT):
            return round(dD / dT * 2.55 * 16) if dT else 0

        R12 = slope(D2 - D1, T2 - T1)
        R23 = slope(D3 - D2, T3 - T2)
        R34 = slope(100 - D3, 100 - T3)
        buf[14] = (R12 >> 8) & 0xFF
        buf[15] = R12 & 0xFF
        buf[16] = (R23 >> 8) & 0xFF
        buf[17] = R23 & 0xFF
        buf[18] = (R34 >> 8) & 0xFF
        buf[19] = R34 & 0xFF
        if self.available:
            self.dll.SetDCHU_Data(14, _ptr(buf), 256)

    def fan_get_status(self) -> dict:
        data = self._get_buf(12, 256)

        def decode_rpm(hi, lo):
            raw = lo + (hi << 8)
            return round(60.0 / (5.56521739130435e-05 * raw) * 2.0) if raw else 0

        def norm_temp(*values):
            for value in values:
                try:
                    iv = int(value)
                except Exception:
                    continue
                if 1 <= iv <= 110:
                    return iv
            return None

        return {
            "CPU_FAN_rpm": decode_rpm(data[2], data[3]),
            "GPU_FAN_rpm": decode_rpm(data[4], data[5]),
            "fan1_duty": round(data[16] / 255.0 * 100),
            "fan2_duty": round(data[17] / 255.0 * 100),
            "cpu_temp": norm_temp(data[18]),
            "gpu_temp": norm_temp(data[19], data[20]),
        }

    def fan_get_mode(self) -> int:
        return self._read(4, 5, 1)[0]

    def fan_get_offset(self) -> int:
        return self._read(4, 7, 1)[0]

    def get_capabilities(self) -> dict:
        wmi16 = self._get_int(16)
        wmi122 = self._get_int(122)
        return {
            "SupportPowerMode": bool(wmi16 & 1),
            "SupportFanSpeedSetting": bool(wmi16 & 128),
            "SupportEnergySave": bool(wmi16 & 256),
            "FanSpeedSupport": bool(wmi122 & 1),
            "CustomFanSupport": bool(wmi122 & 16),
            "SupportAntiDust": bool(wmi122 & 128),
            "SupportFanOffset": not bool(wmi122 & 1024),
        }
