"""
threads.py
----------
Background threads for effects and screen sampling.

Effects: breathing, wave_rgb, fire, ocean, random_flash, static
ScreenSampler: hue histogram, normalize before average, peak=255 guaranteed.
"""

import math
import os
import time
import random
import threading
from typing import Callable

_TV = "8124f44cf70b4f2438885033e0c10dfe"


# ── Prebuilt vivid colours used by random_flash ───────────────────────────────
# Full-saturation HSV sweep at value=1, 24 evenly spaced hues.
# Pre-generated so no runtime math needed — just pick from the list.
_FLASH_PALETTE = [
    (255,   0,   0),   # red
    (255,  64,   0),   # orange-red
    (255, 128,   0),   # orange
    (255, 191,   0),   # amber
    (255, 255,   0),   # yellow
    (191, 255,   0),   # yellow-green
    (128, 255,   0),   # lime
    ( 64, 255,   0),   # green-lime
    (  0, 255,   0),   # green
    (  0, 255,  64),   # green-cyan
    (  0, 255, 128),   # spring
    (  0, 255, 191),   # cyan-green
    (  0, 255, 255),   # cyan
    (  0, 191, 255),   # sky
    (  0, 128, 255),   # azure
    (  0,  64, 255),   # blue-azure
    (  0,   0, 255),   # blue
    ( 64,   0, 255),   # blue-violet
    (128,   0, 255),   # violet
    (191,   0, 255),   # purple
    (255,   0, 255),   # magenta
    (255,   0, 191),   # pink-magenta
    (255,   0, 128),   # hot pink
    (255,   0,  64),   # rose
]


def _build_fade(r1, g1, b1, r2, g2, b2, steps):
    """Linear fade from colour1 to colour2 in `steps` frames."""
    frames = []
    for i in range(steps):
        t = i / max(steps - 1, 1)
        frames.append((
            int(r1 + (r2 - r1) * t),
            int(g1 + (g2 - g1) * t),
            int(b1 + (b2 - b1) * t),
        ))
    return frames


class EffectThread:
    CYCLE_LEN = 240

    def __init__(self, effect: str, base_color: tuple, speed: float, callback: Callable):
        self.effect     = effect
        self.base_color = base_color
        self.speed      = speed
        self.callback   = callback
        self._running   = False
        self._after_id  = None
        self._root      = None
        self._frames    = []
        self._idx       = 0
        self._build_frames()

    def _build_frames(self):
        r, g, b = self.base_color
        n = self.CYCLE_LEN
        frames = []

        if self.effect == "breathing":
            for t in range(n):
                f = (math.sin(t / n * 2 * math.pi) + 1) / 2
                frames.append((int(r * f), int(g * f), int(b * f)))

        elif self.effect == "wave_rgb":
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    int((math.sin(a)         + 1) / 2 * 255),
                    int((math.sin(a + 2.094) + 1) / 2 * 255),
                    int((math.sin(a + 4.189) + 1) / 2 * 255),
                ))

        elif self.effect == "fire":
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    min(255, int(200 + 55 * math.sin(a))),
                    max(0,   int(60  + 40 * math.sin(a))),
                    0,
                ))

        elif self.effect == "ocean":
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    0,
                    max(80,  int(120 + 80 * math.sin(a))),
                    min(255, int(200 + 55 * math.sin(a * 2))),
                ))

        elif self.effect == "random_flash":
            # Pre-build the full sequence:
            #   fade-in  (0 → colour)  : 20 frames ~0.3s
            #   hold on                : 60 frames ~2s
            #   fade-out (colour → 0)  : 20 frames ~0.3s
            #   hold off (black)       : 30 frames ~1s
            # Total per colour: 130 frames.
            # We pre-generate 8 random colours from the palette (no repeats),
            # each with the full fade-in/hold/fade-out/off sequence.
            # The _tick loop replays these frames; when the sequence ends it
            # rebuilds with a new random selection so the pattern keeps changing.
            self._frames = self._build_random_flash_frames()
            return   # skip appending to `frames` below

        else:
            frames = [(r, g, b)]

        self._frames = frames

    @staticmethod
    def _build_random_flash_frames():
        """
        Pick 8 non-repeating colours from _FLASH_PALETTE and build the full
        fade-in / hold / fade-out / off frame sequence for each one.
        """
        FADE_IN  = 20   # frames  (~0.3s at 33ms/frame)
        HOLD_ON  = 60   # frames  (~2s)
        FADE_OUT = 20   # frames  (~0.3s)
        HOLD_OFF = 30   # frames  (~1s)

        colours = random.sample(_FLASH_PALETTE, 8)
        frames  = []

        for (r, g, b) in colours:
            # fade in from black
            frames += _build_fade(0, 0, 0, r, g, b, FADE_IN)
            # hold at full colour
            frames += [(r, g, b)] * HOLD_ON
            # fade out to black
            frames += _build_fade(r, g, b, 0, 0, 0, FADE_OUT)
            # hold black
            frames += [(0, 0, 0)] * HOLD_OFF

        return frames

    def start(self, root=None):
        if root is not None:
            self._root = root
        else:
            from src.core.dll_bridge import _tk_root
            self._root = _tk_root
        if self._root is None:
            return
        self._running = True
        self._idx     = 0
        self._tick()

    def stop(self):
        self._running = False
        if self._after_id and self._root:
            try: self._root.after_cancel(self._after_id)
            except: pass
        self._after_id = None

    def _tick(self):
        if not self._running:
            return
        try:
            self.callback(*self._frames[self._idx])
        except Exception:
            pass

        self._idx += 1

        # When the random_flash sequence ends, rebuild with new random colours
        # so it never repeats the same pattern twice.
        if self._idx >= len(self._frames):
            if self.effect == "random_flash":
                self._frames = self._build_random_flash_frames()
            self._idx = 0

        spd            = max(0.1, self.speed)
        interval       = max(11, int(33 / spd))
        self._after_id = self._root.after(interval, self._tick)


class ScreenSampler:
    LERP      = 0.20
    THRESHOLD = 10
    INTERVAL  = 0.025
    SWEEP_APERTURE_HEIGHT_RATIO = 0.80
    SWEEP_APERTURE_WIDTH_RATIO = 0.125
    SWEEP_GRID_WIDTH = 16
    SWEEP_GRID_HEIGHT = 16
    SWEEP_GRID_SHIFT = 8
    SAMPLE_STEP_SYNC = 12
    SAMPLE_STEP_SWEEP = 16
    SWEEP_INTERVAL = 0.050
    ENABLE_DXCAM_SWEEP = os.environ.get("LCC_ENABLE_DXCAM_SWEEP", "").strip() == "1"

    def __init__(self, root_or_callback=None, callback=None, mode="screen_sync", speed=2.0):
        self._root = root_or_callback if callback is not None else None
        if callback is None:
            self._callback = root_or_callback
        else:
            self._callback = callback
        self.mode = mode
        self.speed = speed
        self._running = False
        self._thread  = None
        self._smooth  = None
        self._last    = (-1, -1, -1)
        self._sweep_region_width = None
        self._sweep_region_height = None
        self._last_sweep_left = None
        self._last_sweep_color = None
        self._dxcam = None

    def _sweep_period(self):
        return 2.0 / max(0.1, float(self.speed))

    @staticmethod
    def _nearest_power_of_two(value, minimum=32, maximum=None):
        value = max(int(value), int(minimum))
        if maximum is not None:
            value = min(value, int(maximum))

        lower = 1
        while (lower << 1) <= value:
            lower <<= 1
        upper = lower << 1

        if maximum is not None:
            upper = min(upper, int(maximum))
        if upper < minimum:
            upper = int(minimum)

        if abs(value - lower) <= abs(upper - value):
            return max(lower, int(minimum))
        return max(upper, int(minimum))

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self):
        import mss

        sct = mss.mss()
        mon = sct.monitors[1]
        W, H = mon["width"], mon["height"]
        self._sweep_region_width = self._nearest_power_of_two(
            int(W * self.SWEEP_APERTURE_WIDTH_RATIO),
            minimum=32,
            maximum=W,
        )
        self._sweep_region_height = min(max(64, int(H * self.SWEEP_APERTURE_HEIGHT_RATIO)), H)
        self._dxcam = self._init_dxcam() if (self.mode == "screen_sweep" and self.ENABLE_DXCAM_SWEEP) else None

        while self._running:
            try:
                region = self._build_region(mon, W, H, time.perf_counter())
                if self.mode == "screen_sweep" and self._can_reuse_sweep(region):
                    result = self._last_sweep_color
                else:
                    if self.mode == "screen_sweep" and self._dxcam is not None:
                        frame = self._dxcam.grab(region=(
                            region["left"],
                            region["top"],
                            region["left"] + region["width"],
                            region["top"] + region["height"],
                        ))
                        result = self._process_sweep_frame(frame)
                    else:
                        shot = sct.grab(region)
                        result = self._process(bytes(shot.raw), shot.width, shot.height, self.mode)
                    if self.mode == "screen_sweep" and result is not None:
                        self._last_sweep_left = region["left"]
                        self._last_sweep_color = result
                if result is not None:
                    self._publish(result)
            except Exception:
                pass

            time.sleep(self.SWEEP_INTERVAL if self.mode == "screen_sweep" else self.INTERVAL)

        try: sct.close()
        except Exception: pass

    @staticmethod
    def _init_dxcam():
        try:
            import dxcam
            return dxcam.create(output_color="RGB")
        except Exception:
            return None

    def _can_reuse_sweep(self, region):
        if self._last_sweep_color is None or self._last_sweep_left is None:
            return False
        column_width = max(1, region["width"] // self.SWEEP_GRID_WIDTH)
        reuse_distance = max(8, column_width * 2)
        return abs(region["left"] - self._last_sweep_left) < reuse_distance

    @classmethod
    def _process_sweep_frame(cls, frame):
        if frame is None:
            return None

        import numpy as np

        h, w = frame.shape[:2]
        y_step = max(1, h // cls.SWEEP_GRID_HEIGHT)
        x_step = max(1, w // cls.SWEEP_GRID_WIDTH)
        s = frame[::y_step, ::x_step, :3][:cls.SWEEP_GRID_HEIGHT, :cls.SWEEP_GRID_WIDTH]
        r = int(np.sum(s[:, :, 0], dtype=np.int32)) >> cls.SWEEP_GRID_SHIFT
        g = int(np.sum(s[:, :, 1], dtype=np.int32)) >> cls.SWEEP_GRID_SHIFT
        b = int(np.sum(s[:, :, 2], dtype=np.int32)) >> cls.SWEEP_GRID_SHIFT
        peak = max(r, g, b)
        if peak <= 0:
            return 255, 255, 255

        scale = 255.0 / peak
        return (
            min(255, int(r * scale)),
            min(255, int(g * scale)),
            min(255, int(b * scale)),
        )

    def _publish(self, color):
        tr, tg, tb = color
        if self._smooth is None:
            self._smooth = (float(tr), float(tg), float(tb))
        else:
            sr, sg, sb = self._smooth
            self._smooth = (
                sr + (tr - sr) * self.LERP,
                sg + (tg - sg) * self.LERP,
                sb + (tb - sb) * self.LERP,
            )

        or_ = int(self._smooth[0])
        og  = int(self._smooth[1])
        ob  = int(self._smooth[2])
        lr, lg, lb = self._last
        if abs(or_ - lr) + abs(og - lg) + abs(ob - lb) < self.THRESHOLD:
            return

        self._last = (or_, og, ob)
        try:
            if self._root is not None:
                self._root.after(0, lambda: self._callback(or_, og, ob))
            else:
                self._callback(or_, og, ob)
        except Exception:
            pass

    def _build_region(self, mon, width, height, now):
        if self.mode != "screen_sweep":
            mx, my = width // 4, height // 4
            return {
                "left":   mon["left"] + mx,
                "top":    mon["top"]  + my,
                "width":  width - 2 * mx,
                "height": height - 2 * my,
            }

        region_w = self._sweep_region_width or min(max(32, int(width * self.SWEEP_APERTURE_WIDTH_RATIO)), width)
        region_h = self._sweep_region_height or min(max(64, int(height * self.SWEEP_APERTURE_HEIGHT_RATIO)), height)
        travel = max(0, width - region_w)
        phase = (now / self._sweep_period()) % 2.0
        sweep = phase if phase <= 1.0 else 2.0 - phase
        return {
            "left":   mon["left"] + int(travel * sweep),
            "top":    mon["top"] + max(0, (height - region_h) // 2),
            "width":  region_w,
            "height": region_h,
        }

    @classmethod
    def _process(cls, raw, w, h, mode):
        import numpy as np

        if mode == "screen_sweep":
            img = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
            y_step = max(1, h // cls.SWEEP_GRID_HEIGHT)
            x_step = max(1, w // cls.SWEEP_GRID_WIDTH)
            s = img[::y_step, ::x_step, :3][:cls.SWEEP_GRID_HEIGHT, :cls.SWEEP_GRID_WIDTH]
            b = int(np.sum(s[:, :, 0], dtype=np.int32)) >> cls.SWEEP_GRID_SHIFT
            g = int(np.sum(s[:, :, 1], dtype=np.int32)) >> cls.SWEEP_GRID_SHIFT
            r = int(np.sum(s[:, :, 2], dtype=np.int32)) >> cls.SWEEP_GRID_SHIFT
            peak = max(r, g, b)
            if peak <= 0:
                return 255, 255, 255

            scale = 255.0 / peak
            return (
                min(255, int(r * scale)),
                min(255, int(g * scale)),
                min(255, int(b * scale)),
            )

        step = cls.SAMPLE_STEP_SWEEP if mode == "screen_sweep" else cls.SAMPLE_STEP_SYNC
        img  = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
        s    = img[::step, ::step, :3]
        b_ch = s[:, :, 0].ravel()
        g_ch = s[:, :, 1].ravel()
        r_ch = s[:, :, 2].ravel()

        cmax = np.maximum(np.maximum(r_ch, g_ch), b_ch).astype(np.int16)
        cmin = np.minimum(np.minimum(r_ch, g_ch), b_ch).astype(np.int16)
        chroma = cmax - cmin

        mask = chroma > 30

        if np.count_nonzero(mask) < 10:
            return 255, 255, 255

        r4 = (r_ch[mask] >> 4).astype(np.int32)
        g4 = (g_ch[mask] >> 4).astype(np.int32)
        b4 = (b_ch[mask] >> 4).astype(np.int32)
        weights = chroma[mask].astype(np.int32)

        # Dominant-color path kept for easy restore:
        # bins = (r4 << 8) | (g4 << 4) | b4
        # hist = np.bincount(bins, weights=weights, minlength=4096)
        # best = int(np.argmax(hist))
        # r = ((best >> 8) & 0xF) * 17
        # g = ((best >> 4) & 0xF) * 17
        # b = (best & 0xF) * 17

        r = int(np.average(r4, weights=weights) * 17)
        g = int(np.average(g4, weights=weights) * 17)
        b = int(np.average(b4, weights=weights) * 17)
        peak = max(r, g, b)
        if peak <= 0:
            return 255, 255, 255

        scale = 255.0 / peak
        return (
            min(255, int(r * scale)),
            min(255, int(g * scale)),
            min(255, int(b * scale)),
        )
