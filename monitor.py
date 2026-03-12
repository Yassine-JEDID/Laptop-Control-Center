"""
monitor.py
----------
CPU and GPU monitoring.
- CPU usage + temp via psutil + EC chip (already available via dll_bridge)
- GPU usage + temp + power via pynvml (NVIDIA) with graceful fallback
"""

_nvml_ok   = False
_nvml_handle = None

def _init_nvml():
    global _nvml_ok, _nvml_handle
    try:
        import pynvml
        pynvml.nvmlInit()
        _nvml_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        _nvml_ok = True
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
    Falls back to None values if pynvml not available.
    """
    if not _nvml_ok:
        return {"gpu_usage": None, "gpu_temp": None, "gpu_power_w": None}
    try:
        import pynvml
        util  = pynvml.nvmlDeviceGetUtilizationRates(_nvml_handle)
        temp  = pynvml.nvmlDeviceGetTemperature(_nvml_handle, pynvml.NVML_TEMPERATURE_GPU)
        power = pynvml.nvmlDeviceGetPowerUsage(_nvml_handle) / 1000.0  # mW → W
        return {
            "gpu_usage":   util.gpu,
            "gpu_temp":    temp,
            "gpu_power_w": round(power, 1),
        }
    except Exception:
        return {"gpu_usage": None, "gpu_temp": None, "gpu_power_w": None}


def nvml_available() -> bool:
    return _nvml_ok