"""
control_center.py
-----------------
Entry point. Run as Administrator for DLL access.
Closing the window minimizes to system tray.
"""

import os
os.environ.setdefault("PYTHON_JIT", "0")

import ctypes
import subprocess
import sys
from datetime import datetime

SERVICE_COMMANDS = {
    "install",
    "remove",
    "start",
    "stop",
    "restart",
    "debug",
    "update",
}

def _startup_log(message: str):
    try:
        base = os.path.dirname(os.path.abspath(sys.executable))
        with open(os.path.join(base, "startup.log"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat()} {message}\n")
    except Exception:
        pass


def _should_run_service_mode(argv: list[str]) -> bool:
    return "--worker" in argv or "--service" in argv or any(arg in SERVICE_COMMANDS for arg in argv[1:])


def _run_service_mode(argv: list[str]):
    import src.core.cc_service as cc_service
    from src.core.hardware_worker import HardwareWorker

    _startup_log(f"service-mode argv={argv!r} has_win32={cc_service.HAS_WIN32}")
    filtered_argv = [arg for arg in argv if arg != "--service"]

    if "--worker" in filtered_argv:
        _startup_log("enter worker mode")
        HardwareWorker().start()
        return

    if cc_service.HAS_WIN32 and any(arg in SERVICE_COMMANDS for arg in filtered_argv[1:]):
        import win32serviceutil

        _startup_log(f"handle service command argv={filtered_argv!r}")
        old_argv = sys.argv[:]
        try:
            sys.argv = filtered_argv
            win32serviceutil.HandleCommandLine(cc_service.ControlCenterService)
        finally:
            sys.argv = old_argv

        if "install" in filtered_argv[1:] and "--service" in argv:
            _startup_log("post-install sc config binPath")
            subprocess.run(
                [
                    "sc",
                    "config",
                    cc_service.SERVICE_NAME,
                    f'binPath= "{sys.executable} --service"',
                ],
                check=False,
            )
        return

    if cc_service.HAS_WIN32 and "--service" in argv:
        import servicemanager
        import pywintypes

        _startup_log("host single service dispatcher")
        try:
            servicemanager.Initialize()
            servicemanager.PrepareToHostSingle(cc_service.ControlCenterService)
            servicemanager.StartServiceCtrlDispatcher()
            return
        except pywintypes.error as e:
            if getattr(e, "winerror", None) == 1063 or (len(e.args) > 0 and e.args[0] == 1063):
                _startup_log("service dispatcher unavailable; falling back to standalone service mode")
                cc_service.run_standalone()
                return
            raise

    _startup_log("fallback standalone service mode")
    cc_service.run_standalone()


if _should_run_service_mode(sys.argv):
    _run_service_mode(sys.argv)
    sys.exit(0)

_startup_log(f"ui-mode argv={sys.argv!r}")

_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "ControlCenter_SingleInstance")
if ctypes.windll.kernel32.GetLastError() == 183:
    hwnd = ctypes.windll.user32.FindWindowW(None, "Control Center")
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 9)
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    sys.exit(0)

try:
    ctypes.windll.ole32.CoInitializeEx(None, 0)
except Exception:
    pass

import tkinter as tk
import threading
import traceback
import pystray
from PIL import Image, ImageDraw
from src.ui.main_window import MainWindow, _state


def _crash_log(exc_type, exc_value, exc_tb):
    msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    print(msg)
    try:
        base = os.path.dirname(os.path.abspath(sys.executable))
        with open(os.path.join(base, "crash.log"), "a") as f:
            f.write(msg)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _crash_log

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
    if _icon: _icon.stop()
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
        from  src.utils.updater import check_for_updates, prompt_and_update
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
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, filename)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)


def _set_taskbar_icon(root):
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "YassineJEDID.ControlCenter.1.0"
        )
    except Exception:
        pass

    ico_path = _resource_path("rgboff.ico")
    if not os.path.exists(ico_path):
        return

    try:
        root.iconbitmap(ico_path)
    except Exception:
        pass

    try:
        WM_SETICON = 0x0080; ICON_SMALL = 0; ICON_BIG = 1
        IMAGE_ICON = 1; LR_LOADFROMFILE = 0x00000010

        hicon_big   = ctypes.windll.user32.LoadImageW(None, ico_path, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        hicon_small = ctypes.windll.user32.LoadImageW(None, ico_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)

        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if hwnd == 0: hwnd = root.winfo_id()

        ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG,   hicon_big)
        ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
    except Exception:
        pass


def main():
    global _root, _app, _icon

    start_in_tray = "--tray" in sys.argv

    _root = tk.Tk()
    _set_taskbar_icon(_root)
    _app  = MainWindow(_root)
    _root.protocol("WM_DELETE_WINDOW", _on_close)

    _icon = pystray.Icon(
        "Control Center",
        _create_tray_icon(),
        "Control Center",
        menu=_build_tray_menu(),
    )

    threading.Thread(target=_icon.run, daemon=True).start()

    if start_in_tray:
        _root.withdraw()

    try:
        from src.utils.updater import check_for_updates, prompt_and_update
        check_for_updates(
            on_update_available=lambda v: prompt_and_update(_root, v)
        )
    except Exception as e:
        print(f"[UPDATE] Failed to start update check: {e}")

    _root.mainloop()


if __name__ == "__main__":
    main()
