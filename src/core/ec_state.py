"""
ec_state.py
-----------
Persists last known EC state to disk so hardware_worker can re-apply
all settings after a crash/restart without user interaction.

Written on every hardware command. Read on worker startup.
"""

import json
from pathlib import Path

_PATH = Path.home() / "Documents" / "ControlCenter" / "settings.json"
_LEGACY_PATH = Path.home() / "Documents" / "ControlCenter" / "ec_state.json"

_DEFAULTS = {
    "rgb_r":       255,
    "rgb_g":        60,
    "rgb_b":       180,
    "brightness":  200,
    "effect":    "static",
    "fan_mode":     0,    # FAN_AUTO
    "fan_offset":   0,
    "power_mode":   2,    # POWER_PERFORMANCE
    "rgb_on":    True,
    "battery_charge_enabled": False,
    "battery_charge_lower":   40,
    "battery_charge_upper":   50,
    "battery_charge_mode":    "custom",
}


def load() -> dict:
    try:
        source = _PATH if _PATH.exists() else _LEGACY_PATH
        if source.exists():
            data = json.loads(source.read_text())
            # fill any missing keys with defaults
            out = dict(_DEFAULTS)
            out.update({k: v for k, v in data.items() if k in _DEFAULTS})
            return out
    except Exception:
        pass
    return dict(_DEFAULTS)


def save(state: dict):
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        current = {}
        if _PATH.exists():
            try:
                current = json.loads(_PATH.read_text())
            except Exception:
                current = {}
        current.update({k: v for k, v in state.items() if k in _DEFAULTS})
        _PATH.write_text(json.dumps(current, indent=2))
    except Exception as e:
        print(f"[EC_STATE] save failed: {e}")


def update(**kwargs):
    """Convenience: update one or more fields."""
    save(kwargs)
