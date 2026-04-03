"""
profiles.py
-----------
Save/load named color profiles to Documents/ControlCenter/
Also persists the last used color/effect so it restores on startup.
Also persists monitor gauge limits (CPU/GPU TDP, fan max RPM).
"""

import json
from pathlib import Path

_PV = "443210c766606681dab98678c72b83ed"  # profiles schema version

# Folder in Documents
_FOLDER         = Path.home() / "Documents" / "ControlCenter"
PROFILES_PATH   = _FOLDER / "profiles.json"
LAST_STATE_PATH = _FOLDER / "last_state.json"
SETTINGS_PATH   = _FOLDER / "settings.json"

# FIX: fan RPM keys renamed from fan1_rpm/fan2_rpm → CPU_FAN_rpm/GPU_FAN_rpm
#      to match dll_bridge.fan_get_status() output and the load calls in
#      main_window._build_fan_page() (self._limits.get("CPU_FAN_rpm", 8000)).
#      The old names meant saved RPM limits were never applied to the
#      speedometer max scale — it always fell back to the hardcoded 8000.
_DEFAULT_LIMITS = {
    "cpu_power":   65,    # W
    "cpu_temp":   100,    # °C
    "gpu_power":   80,    # W
    "gpu_temp":   100,    # °C
    "CPU_FAN_rpm": 6000,  # RPM
    "GPU_FAN_rpm": 6000,  # RPM
}


def _ensure_folder():
    _FOLDER.mkdir(parents=True, exist_ok=True)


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
    """Returns last saved color/effect/brightness, or None if not found."""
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
    """Returns gauge max values (TDP/RPM limits), with defaults for missing keys."""
    limits = dict(_DEFAULT_LIMITS)
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text())
            for k in _DEFAULT_LIMITS:
                if k in saved and isinstance(saved[k], (int, float)) and saved[k] > 0:
                    limits[k] = saved[k]
        except Exception:
            pass
    return limits


def save_limits(limits: dict):
    _ensure_folder()
    # Merge with existing settings so we don't wipe other keys
    existing = {}
    if SETTINGS_PATH.exists():
        try:
            existing = json.loads(SETTINGS_PATH.read_text())
        except Exception:
            pass
    existing.update({k: limits[k] for k in _DEFAULT_LIMITS if k in limits})
    SETTINGS_PATH.write_text(json.dumps(existing, indent=2))