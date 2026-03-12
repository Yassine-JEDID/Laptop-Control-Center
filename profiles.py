"""
profiles.py
-----------
Save/load named color profiles to Documents/GigabyteControlCenter/
Also persists the last used color/effect so it restores on startup.
"""

import json
from pathlib import Path

# Folder in Documents
_FOLDER       = Path.home() / "Documents" / "GigabyteControlCenter"
PROFILES_PATH = _FOLDER / "profiles.json"
LAST_STATE_PATH = _FOLDER / "last_state.json"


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