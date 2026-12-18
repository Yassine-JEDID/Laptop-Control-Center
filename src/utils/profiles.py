"""
profiles.py
-----------
Save/load named color profiles to Documents/ControlCenter/
Also persists last used color/effect, monitor gauge limits, quick colors,
idle RGB settings, and power-on-battery setting.
"""

import json
from pathlib import Path

_PV = "443210c766606681dab98678c72b83ed"

_FOLDER         = Path.home() / "Documents" / "ControlCenter"
PROFILES_PATH   = _FOLDER / "profiles.json"
LAST_STATE_PATH = _FOLDER / "last_state.json"
SETTINGS_PATH   = _FOLDER / "settings.json"

_DEFAULT_LIMITS = {
    "cpu_power":   65,
    "cpu_temp":   100,
    "gpu_power":   80,
    "gpu_temp":   100,
    "CPU_FAN_rpm": 6000,
    "GPU_FAN_rpm": 6000,
}

_DEFAULT_IDLE = {
    "idle_rgb_enabled":  True,
    "idle_t1":           60,    # seconds → dim breathing
    "idle_t2":           300,   # seconds → RGB off
    "battery_powersave": True,  # auto power-save when on battery
}

_DEFAULT_BATTERY = {
    "battery_charge_enabled": False,
    "battery_charge_lower":   70,
    "battery_charge_upper":   80,
    "battery_charge_mode":    "recommended",
    "battery_charge_custom_lower": 70,
    "battery_charge_custom_upper": 80,
}


def _ensure_folder():
    _FOLDER.mkdir(parents=True, exist_ok=True)


def _read_settings() -> dict:
    if SETTINGS_PATH.exists():
        try:
            return json.loads(SETTINGS_PATH.read_text())
        except Exception:
            pass
    return {}


def _write_settings(data: dict):
    _ensure_folder()
    SETTINGS_PATH.write_text(json.dumps(data, indent=2))


def load_profiles() -> dict:
    if PROFILES_PATH.exists():
        try:
            return json.loads(PROFILES_PATH.read_text())
        except Exception:
            pass
    return {}


def save_profiles(profiles: dict):
    _ensure_folder()
    PROFILES_PATH.write_text(json.dumps(profiles, indent=2))


def load_last_state() -> dict:
    settings = _read_settings()
    if all(key in settings for key in ("r", "g", "b", "brightness", "effect")):
        return settings
    if LAST_STATE_PATH.exists():
        try:
            return json.loads(LAST_STATE_PATH.read_text())
        except Exception:
            pass
    return None


def save_last_state(r: int, g: int, b: int, brightness: int, effect, speed: float = 2.0, effect_speeds=None):
    _ensure_folder()
    data = _read_settings()
    data.update({
        "r": r, "g": g, "b": b,
        "brightness": brightness,
        "effect": effect,
        "speed": float(speed),
    })
    if effect_speeds is not None:
        data["effect_speeds"] = effect_speeds
    _write_settings(data)


def load_limits() -> dict:
    limits = dict(_DEFAULT_LIMITS)
    saved = _read_settings()
    for k in _DEFAULT_LIMITS:
        if k in saved and isinstance(saved[k], (int, float)) and saved[k] > 0:
            limits[k] = saved[k]
    return limits


def save_limits(limits: dict):
    data = _read_settings()
    data.update({k: limits[k] for k in _DEFAULT_LIMITS if k in limits})
    _write_settings(data)


def load_quick_colors() -> list:
    data = _read_settings()
    colors = data.get("quick_colors", [])
    result = []
    for c in colors:
        if isinstance(c, (list, tuple)) and len(c) == 3:
            try:
                r, g, b = int(c[0]), int(c[1]), int(c[2])
                if all(0 <= v <= 255 for v in (r, g, b)):
                    result.append([r, g, b])
            except Exception:
                pass
    return result


def save_quick_colors(colors: list):
    data = _read_settings()
    data["quick_colors"] = [[int(r), int(g), int(b)] for r, g, b in colors]
    _write_settings(data)


def load_power_mode() -> int:
    """Returns saved power mode id, default POWER_PERFORMANCE=2."""
    data = _read_settings()
    return int(data.get("power_mode", 2))


def save_power_mode(mode_id: int):
    data = _read_settings()
    data["power_mode"] = mode_id
    _write_settings(data)


def load_idle_settings() -> dict:
    """Returns idle RGB + battery power settings with defaults."""
    out  = dict(_DEFAULT_IDLE)
    data = _read_settings()
    for k, default in _DEFAULT_IDLE.items():
        if k in data:
            val = data[k]
            if isinstance(default, bool) and isinstance(val, bool):
                out[k] = val
            elif isinstance(default, int) and isinstance(val, int) and val > 0:
                out[k] = val
    return out


def load_app_setting(key: str, default=None):
    return _read_settings().get(key, default)


def save_app_setting(key: str, value):
    data = _read_settings()
    data[key] = value
    _write_settings(data)


def save_idle_settings(settings: dict):
    data = _read_settings()
    for k in _DEFAULT_IDLE:
        if k in settings:
            data[k] = settings[k]
    _write_settings(data)


def load_battery_charge_settings() -> dict:
    out = dict(_DEFAULT_BATTERY)
    data = _read_settings()

    enabled = data.get("battery_charge_enabled")
    lower = data.get("battery_charge_lower")
    upper = data.get("battery_charge_upper")
    mode = data.get("battery_charge_mode")
    custom_lower = data.get("battery_charge_custom_lower")
    custom_upper = data.get("battery_charge_custom_upper")

    if isinstance(enabled, bool):
        out["battery_charge_enabled"] = enabled
    if isinstance(lower, int) and 0 <= lower <= 100:
        out["battery_charge_lower"] = lower
    if isinstance(upper, int) and 0 <= upper <= 100:
        out["battery_charge_upper"] = upper
    if isinstance(mode, str) and mode in {"max", "recommended", "custom"}:
        out["battery_charge_mode"] = mode
    if isinstance(custom_lower, int) and 0 <= custom_lower <= 100:
        out["battery_charge_custom_lower"] = custom_lower
    if isinstance(custom_upper, int) and 0 <= custom_upper <= 100:
        out["battery_charge_custom_upper"] = custom_upper

    if out["battery_charge_upper"] <= out["battery_charge_lower"]:
        out["battery_charge_upper"] = min(100, out["battery_charge_lower"] + 10)
    if out["battery_charge_custom_upper"] <= out["battery_charge_custom_lower"]:
        out["battery_charge_custom_upper"] = min(100, out["battery_charge_custom_lower"] + 10)

    return out


def save_battery_charge_settings(settings: dict):
    data = _read_settings()
    for k in _DEFAULT_BATTERY:
        if k in settings:
            data[k] = settings[k]
    _write_settings(data)
