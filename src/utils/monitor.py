"""
monitor.py
----------
CPU and GPU monitoring.
- CPU usage via psutil
- GPU stats via nvidia-ml-py
- CPU/GPU names shortened for display
"""

import re

_MV = "b1d8b1fe4835bda9324964a3a9b904aa"  # monitor api version

_nvml_ok     = False
_nvml_handle = None
_nvml_lib    = None


def _init_nvml():
    global _nvml_ok, _nvml_handle, _nvml_lib
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                from pynvml import nvml as _lib
            except ImportError:
                import pynvml as _lib
            _lib.nvmlInit()
            _nvml_handle = _lib.nvmlDeviceGetHandleByIndex(0)
            _nvml_lib    = _lib
            _nvml_ok     = True
    except Exception:
        _nvml_ok = False

_init_nvml()


def get_cpu_usage() -> float:
    try:
        import psutil
        return psutil.cpu_percent(interval=None)
    except Exception:
        return 0.0


def get_gpu_stats() -> dict:
    """Returns usage %, temp C, power W. Keys: usage, temp, power."""
    if not _nvml_ok:
        return {"usage": None, "temp": None, "power": None}
    try:
        util  = _nvml_lib.nvmlDeviceGetUtilizationRates(_nvml_handle)
        temp  = _nvml_lib.nvmlDeviceGetTemperature(_nvml_handle, _nvml_lib.NVML_TEMPERATURE_GPU)
        power = _nvml_lib.nvmlDeviceGetPowerUsage(_nvml_handle) / 1000.0  # mW -> W
        return {
            "usage": util.gpu,
            "temp":  temp,
            "power": round(power, 1),
        }
    except Exception:
        return {"usage": None, "temp": None, "power": None}


def get_cpu_name() -> str:
    try:
        import winreg
        key  = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                              r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        name = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        winreg.CloseKey(key)
        # Try to extract model number: i7-12700H, Ryzen 7 7745HX, Core Ultra 7 165H
        m = re.search(r"(i\d-\d+\w*|Ryzen\s\d\s\d+\w*|Core\sUltra\s\d+\w*)", name)
        if m:
            return m.group(0)
        # Fallback: strip frequency and trademark symbols
        name = re.sub(r"\s*@.*$", "", name)
        name = re.sub(r"\(R\)|\(TM\)", "", name).strip()
        return name
    except Exception:
        return "CPU"


def get_gpu_name() -> str:
    if _nvml_ok:
        try:
            raw  = _nvml_lib.nvmlDeviceGetName(_nvml_handle)
            name = raw.decode() if isinstance(raw, bytes) else str(raw)
            # Extract model: "NVIDIA GeForce RTX 4060 Laptop GPU" -> "RTX 4060"
            m = re.search(r"(RTX|GTX|RX|Arc)\s*[\w]+(?:\s+[\w]+)*?(?=\s+(?:Laptop|Desktop|GPU|Ti\b|$))", name)
            if m:
                return m.group(0).strip()
            return name
        except Exception:
            pass
    return "GPU"


def nvml_available() -> bool:
    return _nvml_ok
