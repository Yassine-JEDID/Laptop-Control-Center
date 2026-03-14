"""
hotkeys.py
----------
Global keyboard shortcuts for Control Center.

  Alt + Numpad *  → next effect
  Alt + Numpad /  → previous effect
  Alt + Numpad +  → brightness +20
  Alt + Numpad -  → brightness -20
"""

from typing import Callable

EFFECTS = [
    "screen_sync",
    "wave_rgb",
    "breathing",
    "fire",
    "ocean",
    "static",
]


class HotkeyManager:
    def __init__(self,
                 on_effect:     Callable[[str], None],
                 on_brightness: Callable[[int], None]):
        self._on_effect     = on_effect
        self._on_brightness = on_brightness
        self._listener      = None
        self._effect_idx    = 0

    def set_effect_index(self, effect: str):
        try:
            self._effect_idx = EFFECTS.index(effect)
        except ValueError:
            pass

    def start(self):
        try:
            from pynput import keyboard as kb

            pressed = set()

            def _alt():
                return kb.Key.alt_l in pressed or kb.Key.alt in pressed

            def on_press(key):
                pressed.add(key)
                if not _alt():
                    return
                vk = getattr(key, "vk", None)
                if vk == 106:        # Numpad *
                    self._effect_idx = (self._effect_idx + 1) % len(EFFECTS)
                    self._on_effect(EFFECTS[self._effect_idx])
                elif vk == 111:      # Numpad /
                    self._effect_idx = (self._effect_idx - 1) % len(EFFECTS)
                    self._on_effect(EFFECTS[self._effect_idx])
                elif vk == 107:      # Numpad +
                    self._on_brightness(+20)
                elif vk == 109:      # Numpad -
                    self._on_brightness(-20)

            def on_release(key):
                pressed.discard(key)

            self._listener = kb.Listener(on_press=on_press, on_release=on_release)
            self._listener.daemon = True
            self._listener.start()
            print("[OK] Global hotkeys — Alt+Numpad */: cycle | Alt+Numpad +-: brightness")

        except ImportError:
            print("[WARN] pynput not installed — hotkeys disabled.")

    def stop(self):
        if self._listener:
            self._listener.stop()
            self._listener = None