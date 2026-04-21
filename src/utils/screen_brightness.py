"""
screen_brightness.py
--------------------
Internal display brightness via WMI (root/wmi namespace).
Works on laptops with a WMI-capable brightness driver (most modern laptops).

All public functions are safe to call from any thread — COM is initialized
per-call where needed.

get_brightness() -> int | None   (0-100, None if not supported)
set_brightness(level: int)       (0-100, snapped to nearest supported step)
get_supported_levels() -> list[int]
"""

import threading

_lock    = threading.Lock()
_wmi_obj = None   # cached WMI connection (COM apartment-threaded)
_levels  = None   # cached supported brightness steps


def _get_wmi():
    """Return a WMI connection initialised for the calling thread."""
    import ctypes
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0)
    except Exception:
        pass
    import wmi
    return wmi.WMI(namespace="root/wmi")


def get_supported_levels() -> list:
    """Returns list of supported brightness steps, e.g. [0,10,20,...,100]."""
    global _levels
    if _levels is not None:
        return _levels
    try:
        c = _get_wmi()
        b = c.WmiMonitorBrightness()
        if not b:
            return list(range(0, 101, 10))
        raw = list(b[0].Level)
        _levels = sorted(set(int(v) for v in raw))
        return _levels
    except Exception:
        _levels = list(range(0, 101, 10))
        return _levels


def get_brightness() -> int | None:
    """Read current screen brightness (0-100). Returns None if unavailable."""
    try:
        c = _get_wmi()
        b = c.WmiMonitorBrightness()
        if not b:
            return None
        return int(b[0].CurrentBrightness)
    except Exception:
        return None


def set_brightness(level: int):
    """
    Set screen brightness.  level is clamped to 0-100 then snapped to the
    nearest supported step.
    """
    level = max(0, min(100, int(level)))
    levels = get_supported_levels()
    if levels:
        # snap to nearest supported step
        level = min(levels, key=lambda x: abs(x - level))
    try:
        c = _get_wmi()
        methods = c.WmiMonitorBrightnessMethods()
        if methods:
            methods[0].WmiSetBrightness(Brightness=level, Timeout=0)
    except Exception as e:
        print(f"[BRIGHTNESS] set failed: {e}")
