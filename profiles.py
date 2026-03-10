"""
profiles.py
-----------
Save/load named color profiles to ~/.keyboard_rgb_profiles.json
"""

import json
from pathlib import Path

PROFILES_PATH = Path.home() / ".keyboard_rgb_profiles.json"


def load_profiles() -> dict:
    if PROFILES_PATH.exists():
        try:
            return json.loads(PROFILES_PATH.read_text())
        except Exception:
            pass
    return {}


def save_profiles(profiles: dict):
    PROFILES_PATH.write_text(json.dumps(profiles, indent=2))