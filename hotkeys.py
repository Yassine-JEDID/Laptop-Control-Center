"""
hotkeys.py
----------
Global AltGr+key keyboard shortcuts for KeyLight.
Runs in a background thread via pynput.

On Windows, AltGr is reported as alt_r + ctrl_r simultaneously.

Shortcuts:
  AltGr+S  → Screen Sync
  AltGr+B  → Breathing
  AltGr+W  → RGB Wave
  AltGr+F  → Fire
  AltGr+O  → Ocean
  AltGr+X  → Static
  AltGr+U  → Brightness +20
  AltGr+D  → Brightness -20

Usage:
  from hotkeys import HotkeyManager
  hk = HotkeyManager(on_effect=..., on_brightness=...)
  hk.start()
  ...
  hk.stop()
"""

from typing import Callable


# Virtual key codes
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

            def _altgr():
                # Windows sends AltGr as right-Alt + right-Ctrl simultaneously
                has_alt_r  = kb.Key.alt_r  in pressed
                has_ctrl_r = kb.Key.ctrl_r in pressed
                return has_alt_r and has_ctrl_r

            def on_press(key):
                pressed.add(key)
                if not _altgr():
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
            print("[OK] Global hotkeys active (AltGr+key)")

        except ImportError:
            print("[WARN] pynput not installed — hotkeys disabled. Run: pip install pynput")

    def stop(self):
        if self._listener:
            self._listener.stop()
            self._listener = None