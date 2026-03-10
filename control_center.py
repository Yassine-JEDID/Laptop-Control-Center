"""
control_center.py
-----------------
Entry point. Run as Administrator for DLL access.

    python control_center.py

Closing the window minimizes to system tray.
Right-click tray icon -> Show to restore, Quit to exit.

Requires: pip install pystray pillow
"""

import tkinter as tk
import threading
import pystray
from PIL import Image, ImageDraw
from main_window import MainWindow

_root = None
_app  = None
_icon = None


def _create_tray_icon():
    img  = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4,  4,  60, 60], fill="#ff4488")
    draw.ellipse([18, 18, 46, 46], fill="#b050ff")
    return img


def _show_window(icon=None, item=None):
    _root.after(0, lambda: (_root.deiconify(), _root.lift(), _root.focus_force()))


def _quit_app(icon=None, item=None):
    if _icon:
        _icon.stop()
    _root.after(0, _do_quit)


def _do_quit():
    _app.on_close()


def _on_close():
    _root.withdraw()


def main():
    global _root, _app, _icon

    _root = tk.Tk()
    _app  = MainWindow(_root)
    _root.protocol("WM_DELETE_WINDOW", _on_close)

    _icon = pystray.Icon(
        "KeyLight",
        _create_tray_icon(),
        "KeyLight — Keyboard RGB",
        menu=pystray.Menu(
            pystray.MenuItem("Show", _show_window, default=True),
            pystray.MenuItem("Quit", _quit_app),
        )
    )

    threading.Thread(target=_icon.run, daemon=True).start()
    _root.mainloop()


if __name__ == "__main__":
    main()
