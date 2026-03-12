"""
monitor.py
----------
CPU and GPU monitoring.
- CPU usage via psutil
- GPU usage + temp + power via nvidia-ml-py (pip install nvidia-ml-py)
- CPU temp from EC chip via dll_bridge
"""

_nvml_ok     = False
_nvml_handle = None

def _init_nvml():
    global _nvml_ok, _nvml_handle
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # suppress any deprecation noise
            try:
                from pynvml import nvml as _nv   # nvidia-ml-py style
                _lib = _nv
            except ImportError:
                import pynvml as _lib             # fallback old pynvml
            _lib.nvmlInit()
            _nvml_handle = _lib.nvmlDeviceGetHandleByIndex(0)
            _nvml_ok = True
            _init_nvml._lib = _lib
    except Exception:
        _nvml_ok = False

_init_nvml()


def get_cpu_usage() -> float:
    """CPU usage % (0-100), non-blocking."""
    try:
        import psutil
        return psutil.cpu_percent(interval=None)
    except Exception:
        return 0.0


def get_gpu_stats() -> dict:
    """
    Returns dict with gpu_usage, gpu_temp, gpu_power_w.
    Falls back to None values if nvidia-ml-py not available.
    """
    if not _nvml_ok:
        return {"gpu_usage": None, "gpu_temp": None, "gpu_power_w": None}
    try:
        _lib = _init_nvml._lib
        util  = _lib.nvmlDeviceGetUtilizationRates(_nvml_handle)
        temp  = _lib.nvmlDeviceGetTemperature(_nvml_handle, _lib.NVML_TEMPERATURE_GPU)
        power = _lib.nvmlDeviceGetPowerUsage(_nvml_handle) / 1000.0  # mW → W
        return {
            "gpu_usage":   util.gpu,
            "gpu_temp":    temp,
            "gpu_power_w": round(power, 1),
        }
    except Exception:
        return {"gpu_usage": None, "gpu_temp": None, "gpu_power_w": None}


def get_cpu_name() -> str:
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        winreg.CloseKey(key)
        return name.strip()
    except Exception:
        return "CPU"


def get_gpu_name() -> str:
    if _nvml_ok:
        try:
            name = _init_nvml._lib.nvmlDeviceGetName(_nvml_handle)
            return name if isinstance(name, str) else name.decode()
        except Exception:
            pass
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"SYSTEM\CurrentControlSet\Control\Video")
        # Just return generic if registry walk is complex
    except Exception:
        pass
    return "GPU"


def nvml_available() -> bool:
    return _nvml_ok
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        name = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        winreg.CloseKey(key)
        # Shorten e.g. "12th Gen Intel(R) Core(TM) i5-12500H @ 2.50GHz" → "i5-12500H"
        import re
        m = re.search(r"(i\d-\d+\w*|Ryzen \d \d+\w*|Core \w+)", name)
        return m.group(0) if m else name.split("@")[0].strip()
    except Exception:
        return "CPU"


def get_gpu_name() -> str:
    if not _nvml_ok:
        return "GPU"
    try:
        _lib = _init_nvml._lib
        raw = _lib.nvmlDeviceGetName(_nvml_handle)
        name = raw.decode() if isinstance(raw, bytes) else str(raw)
        # Shorten "NVIDIA GeForce RTX 4060 Laptop GPU" → "RTX 4060"
        import re
        m = re.search(r"(RTX|GTX|RX|Arc)\s*\w+", name)
        return m.group(0) if m else name
    except Exception:
        return "GPU"