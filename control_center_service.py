"""
Windows service entry point for Control Center.

Build this as a separate executable so Windows can register and manage the
background service independently from the tray/UI application.
"""

import os
import sys

os.environ.setdefault("PYTHON_JIT", "0")

import src.core.cc_service as cc_service
from src.core.hardware_worker import HardwareWorker


def main():
    if "--worker" in sys.argv:
        HardwareWorker().start()
        return

    if cc_service.HAS_WIN32 and len(sys.argv) > 1 and sys.argv[1] in (
        "install",
        "remove",
        "start",
        "stop",
        "restart",
        "debug",
        "update",
    ):
        import win32serviceutil

        win32serviceutil.HandleCommandLine(cc_service.ControlCenterService)
        return

    cc_service.run_standalone()


if __name__ == "__main__":
    main()
