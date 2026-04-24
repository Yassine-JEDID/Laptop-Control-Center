"""
Standalone GPU/APU-style screen sweep probe using dxcam.

This script is intentionally separate from the app runtime.
It samples a tall moving aperture from the screen, reduces it to a coarse
16x16 grid, computes an average color, boosts the peak channel to 255, and
prints timing / color information.

Run this with the Python environment where dxcam and numpy are installed.
Example:
    py -3.13 scripts/gpu_screen_sweep_probe.py
"""

from __future__ import annotations

import time
from statistics import mean

import dxcam
import numpy as np


SWEEP_APERTURE_HEIGHT_RATIO = 0.80
SWEEP_APERTURE_WIDTH_RATIO = 0.125
SWEEP_GRID_WIDTH = 16
SWEEP_GRID_HEIGHT = 16
SWEEP_PERIOD = 2.0
INTERVAL = 0.025
RUN_SECONDS = 10.0


def nearest_power_of_two(value: int, minimum: int = 32, maximum: int | None = None) -> int:
    value = max(int(value), minimum)
    if maximum is not None:
        value = min(value, maximum)

    lower = 1
    while (lower << 1) <= value:
        lower <<= 1
    upper = lower << 1
    if maximum is not None:
        upper = min(upper, maximum)
    if abs(value - lower) <= abs(upper - value):
        return max(lower, minimum)
    return max(upper, minimum)


def build_region(width: int, height: int, now: float, left: int, top: int):
    region_w = nearest_power_of_two(int(width * SWEEP_APERTURE_WIDTH_RATIO), minimum=32, maximum=width)
    region_h = min(max(64, int(height * SWEEP_APERTURE_HEIGHT_RATIO)), height)
    travel = max(0, width - region_w)
    phase = (now / SWEEP_PERIOD) % 2.0
    sweep = phase if phase <= 1.0 else 2.0 - phase
    return (
        left + int(travel * sweep),
        top + max(0, (height - region_h) // 2),
        left + int(travel * sweep) + region_w,
        top + max(0, (height - region_h) // 2) + region_h,
    )


def sample_color(frame: np.ndarray) -> tuple[int, int, int]:
    h, w = frame.shape[:2]
    ys = np.linspace(0, h - 1, SWEEP_GRID_HEIGHT, dtype=np.int32)
    xs = np.linspace(0, w - 1, SWEEP_GRID_WIDTH, dtype=np.int32)
    s = frame[np.ix_(ys, xs)][:, :, :3]
    # dxcam returns RGB
    r = int(np.sum(s[:, :, 0], dtype=np.int32)) >> 8
    g = int(np.sum(s[:, :, 1], dtype=np.int32)) >> 8
    b = int(np.sum(s[:, :, 2], dtype=np.int32)) >> 8
    peak = max(r, g, b)
    if peak <= 0:
        return 255, 255, 255
    scale = 255.0 / peak
    return (
        min(255, int(r * scale)),
        min(255, int(g * scale)),
        min(255, int(b * scale)),
    )


def main():
    camera = dxcam.create(output_color="RGB")
    if camera is None:
        raise RuntimeError("dxcam could not create a capture device")

    full = camera.grab()
    if full is None:
        raise RuntimeError("Initial dxcam grab failed")

    height, width = full.shape[:2]
    left = 0
    top = 0

    capture_ms = []
    process_ms = []
    colors = []

    print(f"Screen: {width}x{height}")
    print("Running GPU screen sweep probe...")

    start = time.perf_counter()
    while time.perf_counter() - start < RUN_SECONDS:
        now = time.perf_counter()
        region = build_region(width, height, now, left, top)

        t0 = time.perf_counter()
        frame = camera.grab(region=region)
        t1 = time.perf_counter()
        if frame is None:
            time.sleep(INTERVAL)
            continue

        color = sample_color(frame)
        t2 = time.perf_counter()

        capture_ms.append((t1 - t0) * 1000.0)
        process_ms.append((t2 - t1) * 1000.0)
        colors.append(color)

        print(f"region={region} color={color} capture_ms={capture_ms[-1]:.2f} process_ms={process_ms[-1]:.2f}")
        time.sleep(INTERVAL)

    if capture_ms:
        print()
        print("Summary")
        print(f"frames={len(capture_ms)}")
        print(f"avg_capture_ms={mean(capture_ms):.2f}")
        print(f"avg_process_ms={mean(process_ms):.2f}")
        print(f"last_color={colors[-1]}")


if __name__ == "__main__":
    main()
