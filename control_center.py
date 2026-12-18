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
import socket
import struct
import json
import threading
import time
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


def _application_dir():
    if hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    if getattr(sys, "frozen", False) or hasattr(sys, "__compiled__"):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _find_csharp_ui():
    script_dir = _application_dir()
    candidates = [
        os.path.join(script_dir, "ControlCenter.App", "ControlCenter.App.exe"),
        os.path.join(script_dir, "ControlCenter.App", "bin", "Release", "net10.0-windows", "ControlCenter.App.exe"),
        os.path.join(script_dir, "ControlCenter.App", "bin", "Debug", "net10.0-windows", "ControlCenter.App.exe"),
        os.path.join(script_dir, "ControlCenter.App.exe"),
        os.path.join(os.path.dirname(sys.executable), "ControlCenter.App.exe"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def _ensure_standalone_service():
    try:
        with socket.create_connection(("127.0.0.1", 51234), timeout=0.25) as connection:
            payload = json.dumps({"cmd": "PING"}).encode("utf-8")
            connection.sendall(struct.pack("<I", len(payload)) + payload)
            header = connection.recv(4)
            if len(header) == 4:
                length = struct.unpack("<I", header)[0]
                response = connection.recv(length)
                if b'"ok":true' in response.lower():
                    return True
    except Exception:
        pass

    _startup_log("starting standalone TCP service")
    try:
        from src.core.cc_service import ServiceCore
        global _service_core
        _service_core = ServiceCore()
        threading.Thread(target=_service_core.start, daemon=True).start()
    except Exception as exc:
        _startup_log(f"failed to start in-process service: {exc}")

    import time
    for _ in range(25):
        time.sleep(0.2)
        try:
            with socket.create_connection(("127.0.0.1", 51234), timeout=0.25) as connection:
                payload = json.dumps({"cmd": "PING"}).encode("utf-8")
                connection.sendall(struct.pack("<I", len(payload)) + payload)
                header = connection.recv(4)
                if len(header) == 4:
                    length = struct.unpack("<I", header)[0]
                    response = connection.recv(length)
                    if b'"ok"' in response.lower():
                        return True
        except Exception:
            pass
    return False


def _launch_csharp_ui():
    def launch(command, cwd):
        try:
            process = subprocess.Popen(command, cwd=cwd)
            time.sleep(0.5)
            if process.poll() is not None:
                _startup_log(f"C# UI exited immediately with code {process.returncode}")
                return process.returncode == 0
            return True
        except Exception as exc:
            _startup_log(f"C# UI launch exception: {exc}")
            return False

    script_dir = _application_dir()
    project_file = os.path.join(script_dir, "ControlCenter.App", "ControlCenter.App.csproj")
    if not getattr(sys, "frozen", False) and os.path.isfile(project_file):
        debug_dll = os.path.join(script_dir, "ControlCenter.App", "bin", "Debug", "net10.0-windows", "ControlCenter.App.dll")
        if os.path.isfile(debug_dll):
            _startup_log(f"launch current source C# DLL via dotnet exec: {debug_dll}")
            return launch(["dotnet", "exec", debug_dll], os.path.dirname(debug_dll))
        _startup_log(f"launch current source C# UI via dotnet: {project_file}")
        return launch(["dotnet", "run", "--project", project_file, "--no-launch-profile"], os.path.dirname(project_file))

    published_exe = os.path.join(script_dir, "ControlCenter.App", "ControlCenter.App.exe")
    if os.path.isfile(published_exe):
        _startup_log(f"launch published C# UI: {published_exe}")
        return launch([published_exe], os.path.dirname(published_exe))

    for configuration in ("Release", "Debug"):
        csharp_dll = os.path.join(script_dir, "ControlCenter.App", "bin", configuration, "net10.0-windows", "ControlCenter.App.dll")
        if os.path.isfile(csharp_dll):
            _startup_log(f"launch C# UI via dotnet DLL: {csharp_dll}")
            return launch(["dotnet", csharp_dll], os.path.dirname(csharp_dll))

    csharp_exe = _find_csharp_ui()
    if csharp_exe:
        _startup_log(f"launch C# UI: {csharp_exe}")
        return launch([csharp_exe], os.path.dirname(csharp_exe))

    if os.path.isfile(project_file):
        _startup_log(f"launch C# UI via dotnet: {project_file}")
        return launch(["dotnet", "run", "--project", project_file], os.path.dirname(project_file))

    _startup_log("C# UI executable/project not found")
    return False


def _should_run_service_mode(argv: list[str]) -> bool:
    return "--worker" in argv or "--service" in argv or "--standalone" in argv or any(arg in SERVICE_COMMANDS for arg in argv[1:])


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

    if "--standalone" in argv:
        _startup_log("fallback requested standalone service mode")
        cc_service.run_standalone()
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

if _launch_csharp_ui():
    sys.exit(0)

_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "ControlCenter_SingleInstance")
if ctypes.windll.kernel32.GetLastError() == 183:
    hwnd = ctypes.windll.user32.FindWindowW(None, "Control Center")
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 9)
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    sys.exit(0)

_startup_log("C# UI launch failed; falling back to the legacy Tk UI")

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
    return os.path.join(_application_dir(), filename)


def _set_taskbar_icon(root):
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "YassineJEDID.ControlCenter.1.0"
        )
    except Exception:
        pass

    ico_path = _resource_path(os.path.join("assets", "rgboff.ico"))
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

    try:
        _root.mainloop()
    except Exception as e:
        _startup_log(f"UI mainloop exception: {type(e).__name__}: {e}")
        raise
    finally:
        _startup_log("UI mainloop ended")
        if _icon:
            try:
                _icon.stop()
            except Exception:
                pass


if __name__ == "__main__":
    main()
