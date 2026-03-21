"""
control_center.py
-----------------
Entry point. Run as Administrator for DLL access.
Closing the window minimizes to system tray.
Tray menu includes quick effect switching.
"""

# Disable Python 3.13 experimental JIT — it has a known bug that causes
# fatal crashes ("_PyEval_EvalFrameDefault: Executing a cache") when
# time.sleep is called inside threads that also use numpy.
import os
os.environ.setdefault("PYTHON_JIT", "0")

import ctypes
# Single instance check — if already running, bring window to front and exit.
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "GigabyteControlCenter_SingleInstance")
if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
    # Find the existing window and bring it to front
    import ctypes.wintypes
    hwnd = ctypes.windll.user32.FindWindowW(None, "KeyLight — Keyboard RGB")
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 9)   # SW_RESTORE
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    import sys
    sys.exit(0)

# Initialize COM STA on the main thread before anything else.
# InsydeDCHU.dll uses WMI/COM internally and crashes without this.
try:
    ctypes.windll.ole32.CoInitializeEx(None, 0)
except Exception:
    pass

import tkinter as tk
import threading
import sys
import os
import traceback
import pystray
from PIL import Image, ImageDraw
from main_window import MainWindow, _state


def _crash_log(exc_type, exc_value, exc_tb):
    try:
        base = os.path.dirname(os.path.abspath(sys.executable))
        with open(os.path.join(base, "crash.log"), "a") as f:
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _crash_log

# Also catch exceptions in threads
def _thread_excepthook(args):
    _crash_log(args.exc_type, args.exc_value, args.exc_traceback)

threading.excepthook = _thread_excepthook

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


def _tray_effect(effect):
    def fn(icon=None, item=None):
        _root.after(0, lambda: _app._activate_effect(effect))
    return fn


def _check_updates_tray(icon=None, item=None):
    try:
        from updater import check_for_updates, prompt_and_update
        check_for_updates(
            on_update_available=lambda v: prompt_and_update(_root, v),
            force=True
        )
    except Exception as e:
        print(f"[UPDATE] Tray check failed: {e}")


def _build_tray_menu():
    return pystray.Menu(
        pystray.MenuItem("Show", _show_window, default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Effects", pystray.Menu(
            pystray.MenuItem("Screen Sync", _tray_effect("screen_sync")),
            pystray.MenuItem("Breathing",   _tray_effect("breathing")),
            pystray.MenuItem("RGB Wave",    _tray_effect("wave_rgb")),
            pystray.MenuItem("Fire",        _tray_effect("fire")),
            pystray.MenuItem("Ocean",       _tray_effect("ocean")),
            pystray.MenuItem("Static",      _tray_effect("static")),
        )),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Check for Updates", _check_updates_tray),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", _quit_app),
    )


def _resource_path(filename):
    """Works both in dev and PyInstaller onedir."""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, filename)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)


def _set_taskbar_icon(root):
    """
    Tell Windows to use our .ico for the taskbar thumbnail preview.
    1. Set AppUserModelID so Windows treats the app as its own group.
    2. Load the .ico via tkinter iconbitmap (gets 32x32 from ico).
    3. Load the full .ico via ctypes SendMessage for the 48x48 taskbar preview.
    """
    try:
        # Step 1 — own AppUserModelID (prevents inheriting python.exe icon)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "YassineJEDID.GigabyteControlCenter.1.0"
        )
    except Exception:
        pass

    ico_path = _resource_path("rgboff.ico")
    if not os.path.exists(ico_path):
        return

    try:
        # Step 2 — tkinter window icon (title bar + taskbar button)
        root.iconbitmap(ico_path)
    except Exception:
        pass

    try:
        # Step 3 — set both ICON_BIG (48px) and ICON_SMALL (16px) via WM_SETICON
        # so the taskbar thumbnail preview shows the correct icon
        WM_SETICON   = 0x0080
        ICON_SMALL   = 0
        ICON_BIG     = 1
        IMAGE_ICON   = 1
        LR_LOADFROMFILE  = 0x00000010
        LR_DEFAULTSIZE   = 0x00000040

        hicon_big = ctypes.windll.user32.LoadImageW(
            None, ico_path, IMAGE_ICON,
            48, 48, LR_LOADFROMFILE)
        hicon_small = ctypes.windll.user32.LoadImageW(
            None, ico_path, IMAGE_ICON,
            16, 16, LR_LOADFROMFILE)

        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if hwnd == 0:
            hwnd = root.winfo_id()

        ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG,   hicon_big)
        ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
    except Exception:
        pass


def main():
    global _root, _app, _icon

    import sys
    start_in_tray = "--tray" in sys.argv

    _root = tk.Tk()
    _set_taskbar_icon(_root)
    _app  = MainWindow(_root)
    _root.protocol("WM_DELETE_WINDOW", _on_close)

    _icon = pystray.Icon(
        "KeyLight",
        _create_tray_icon(),
        "KeyLight — Keyboard RGB",
        menu=_build_tray_menu(),
    )

    threading.Thread(target=_icon.run, daemon=True).start()

    if start_in_tray:
        _root.withdraw()

    # Check for updates in background — prompts user if new version found
    try:
        from updater import check_for_updates, prompt_and_update
        check_for_updates(
            on_update_available=lambda v: prompt_and_update(_root, v)
        )
    except Exception as e:
        print(f"[UPDATE] Failed to start update check: {e}")

    _root.mainloop()


if __name__ == "__main__":
    main()