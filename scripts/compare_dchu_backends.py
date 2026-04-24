"""
Read-only comparison between the direct DCHU transport and the vendor DLL.

This script never performs writes. It compares a few known-safe reads:
  - power mode from app settings
  - fan mode / fan offset from app settings
  - capability integers
  - live fan status buffer

Usage:
    python scripts/compare_dchu_backends.py

Optional:
    set LCC_DCHU_INTERFACE_GUID={guid}
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.core.dll_bridge import DLLBackend, DirectBackend


def _fan_status_from_buffer(data: list[int]) -> dict[str, int | None]:
    def decode_rpm(hi: int, lo: int) -> int:
        raw = lo + (hi << 8)
        return round(60.0 / (5.56521739130435e-05 * raw) * 2.0) if raw else 0

    def norm_temp(*values: int) -> int | None:
        for value in values:
            try:
                iv = int(value)
            except Exception:
                continue
            if 1 <= iv <= 125:
                return iv
        return None

    return {
        "CPU_FAN_rpm": decode_rpm(data[2], data[3]),
        "GPU_FAN_rpm": decode_rpm(data[4], data[5]),
        "fan1_duty": round(data[16] / 255.0 * 100),
        "fan2_duty": round(data[17] / 255.0 * 100),
        "cpu_temp": norm_temp(data[18]),
        "gpu_temp": norm_temp(data[19], data[20]),
    }


def _collect_reads(backend) -> dict:
    fan_buf = backend.get_data_buffer(12, 256)
    return {
        "backend": backend.name,
        "available": bool(backend.available),
        "settings": {
            "power_mode": backend.read_settings(1, 1, 1),
            "fan_mode": backend.read_settings(4, 5, 1),
            "fan_offset": backend.read_settings(4, 7, 1),
        },
        "integers": {
            "16": backend.get_data_integer(16),
            "122": backend.get_data_integer(122),
        },
        "buffers": {
            "12_head32": fan_buf[:32],
        },
        "decoded": {
            "fan_status": _fan_status_from_buffer(fan_buf),
        },
    }


def main() -> int:
    dll = DLLBackend()
    direct = DirectBackend()

    report = {
        "dll": _collect_reads(dll) if dll.available else {"backend": "dll", "available": False},
        "direct": _collect_reads(direct) if direct.available else {"backend": "direct", "available": False},
    }

    if report["dll"].get("available") and report["direct"].get("available"):
        report["match"] = {
            "power_mode": report["dll"]["settings"]["power_mode"] == report["direct"]["settings"]["power_mode"],
            "fan_mode": report["dll"]["settings"]["fan_mode"] == report["direct"]["settings"]["fan_mode"],
            "fan_offset": report["dll"]["settings"]["fan_offset"] == report["direct"]["settings"]["fan_offset"],
            "int_16": report["dll"]["integers"]["16"] == report["direct"]["integers"]["16"],
            "int_122": report["dll"]["integers"]["122"] == report["direct"]["integers"]["122"],
            "buf12_head32": report["dll"]["buffers"]["12_head32"] == report["direct"]["buffers"]["12_head32"],
        }

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
