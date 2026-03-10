"""
hotkeys.py
----------
Global Ctrl+Shift keyboard shortcuts for KeyLight.
Runs in a background thread via pynput.

Shortcuts:
  Ctrl+Shift+S  → Screen Sync
  Ctrl+Shift+B  → Breathing
  Ctrl+Shift+W  → RGB Wave
  Ctrl+Shift+F  → Fire
  Ctrl+Shift+O  → Ocean
  Ctrl+Shift+X  → Static
  Ctrl+Shift+U  → Brightness +20
  Ctrl+Shift+D  → Brightness -20

Usage:
  from hotkeys import HotkeyManager
  hk = HotkeyManager(on_effect=..., on_brightness=...)
  hk.start()
  ...
  hk.stop()
"""

from typing import Callable, Optional


# Virtual key codes (platform-independent, works on Windows regardless of modifiers)
COMBOS = {
    83: "screen_sync",   # S
    66: "breathing",     # B
    87: "wave_rgb",      # W
    70: "fire",          # F
    79: "ocean",         # O
    88: "static",        # X
    85: "brightness+",   # U
    68: "brightness-",   # D
}


class HotkeyManager:
    """
    Listens for global Ctrl+Shift+key combos and calls the provided callbacks.

    Args:
        on_effect:     called with effect name (str) e.g. "breathing"
        on_brightness: called with delta (int) e.g. +20 or -20
    """

    def __init__(self,
                 on_effect:     Callable[[str], None],
                 on_brightness: Callable[[int], None]):
        self._on_effect     = on_effect
        self._on_brightness = on_brightness
        self._listener      = None

    def start(self):
        try:
            from pynput import keyboard as kb

            pressed = set()

            def _ctrl():
                return (kb.Key.ctrl   in pressed or
                        kb.Key.ctrl_l in pressed or
                        kb.Key.ctrl_r in pressed)

            def _shift():
                return (kb.Key.shift   in pressed or
                        kb.Key.shift_l in pressed or
                        kb.Key.shift_r in pressed)

            def on_press(key):
                pressed.add(key)
                if not (_ctrl() and _shift()):
                    return
                vk = getattr(key, "vk", None)
                if vk is None:
                    return
                action = COMBOS.get(vk)
                if action == "brightness+":
                    self._on_brightness(+20)
                elif action == "brightness-":
                    self._on_brightness(-20)
                elif action:
                    self._on_effect(action)

            def on_release(key):
                pressed.discard(key)

            self._listener = kb.Listener(on_press=on_press, on_release=on_release)
            self._listener.daemon = True
            self._listener.start()
            print("[OK] Global hotkeys active (Ctrl+Shift+key)")

        except ImportError:
            print("[WARN] pynput not installed — hotkeys disabled. Run: pip install pynput")

    def stop(self):
        if self._listener:
            self._listener.stop()
            self._listener = None