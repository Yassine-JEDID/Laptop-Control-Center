"""
profiles.py
-----------
Save/load named color profiles to Documents/ControlCenter/
Also persists last used color/effect, monitor gauge limits, quick colors.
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
    if LAST_STATE_PATH.exists():
        try:
            return json.loads(LAST_STATE_PATH.read_text())
        except Exception:
            pass
    return None


def save_last_state(r: int, g: int, b: int, brightness: int, effect):
    _ensure_folder()
    LAST_STATE_PATH.write_text(json.dumps({
        "r": r, "g": g, "b": b,
        "brightness": brightness,
        "effect": effect,
    }, indent=2))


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
    """Returns list of [r, g, b] user-added quick colors."""
    data = _read_settings()
    colors = data.get("quick_colors", [])
    # validate — each entry must be a list/tuple of 3 ints 0-255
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
    """Saves list of [r, g, b] to settings.json under quick_colors."""
    data = _read_settings()
    data["quick_colors"] = [[int(r), int(g), int(b)] for r, g, b in colors]
    _write_settings(data)