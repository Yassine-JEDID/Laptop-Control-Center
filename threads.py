"""
threads.py
----------
Background threads for effects and screen sampling.
"""

import math
import time
import threading
from typing import Callable


class EffectThread:
    def __init__(self, effect: str, base_color: tuple, speed: float, callback: Callable):
        self.effect     = effect
        self.base_color = base_color
        self.speed      = speed   # 0.1 = slow, 1.0 = normal, 3.0 = fast
        self.callback   = callback
        self._running   = False
        self._thread    = None

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
            self._thread = None

    def _run(self):
        t = 0
        while self._running:
            r, g, b = self.base_color
            s = self.speed  # read live so slider updates take effect
            if self.effect == "breathing":
                f = (math.sin(t * 0.05 * s) + 1) / 2
                r2, g2, b2 = int(r*f), int(g*f), int(b*f)
            elif self.effect == "wave_rgb":
                r2 = int((math.sin(t * 0.04 * s) + 1) / 2 * 255)
                g2 = int((math.sin(t * 0.04 * s + 2.094) + 1) / 2 * 255)
                b2 = int((math.sin(t * 0.04 * s + 4.189) + 1) / 2 * 255)
            elif self.effect == "fire":
                r2 = min(255, int(200 + 55 * math.sin(t * 0.1 * s)))
                g2 = max(0,   int(60  + 40 * math.sin(t * 0.13 * s)))
                b2 = 0
            elif self.effect == "ocean":
                r2 = 0
                g2 = max(80,  int(120 + 80 * math.sin(t * 0.07 * s)))
                b2 = min(255, int(180 + 75 * math.sin(t * 0.05 * s + 1)))
            else:
                r2, g2, b2 = r, g, b
            try:
                self.callback(r2, g2, b2)
            except Exception:
                pass
            t += 1
            time.sleep(0.03)


class ScreenSamplerThread:
    """
    Captures the center 50% of the screen, finds the most dominant
    vivid color (ignoring black/white/grey), and smoothly transitions
    to it using exponential lerp — same technique as Razer/Corsair ambient.

    Tunable constants:
        CROP    - fraction of screen to sample (0.5 = center 50%)
        LERP    - smoothing factor (0.0=frozen, 1.0=instant)
        THRESHOLD - min total RGB delta to actually send to keyboard
    """

    CROP      = 0.50   # sample center 50% of screen
    LERP      = 0.20   # smoothing — lower = smoother, higher = snappier
    THRESHOLD = 5      # ignore changes smaller than this

    def __init__(self, callback: Callable):
        self.callback = callback
        self._running = False
        self._thread  = None

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
            self._thread = None

    def _run(self):
        try:
            import mss
            import numpy as np
        except ImportError as e:
            print(f"[WARN] Missing package: {e}. Run: pip install mss numpy")
            return

        smooth_r = smooth_g = smooth_b = -1.0
        last_r   = last_g   = last_b   = -1

        with mss.mss() as sct:
            monitor = sct.monitors[1]
            W = monitor["width"]
            H = monitor["height"]

            # Pre-compute center crop region (stays constant)
            margin_x = int(W * (1 - self.CROP) / 2)
            margin_y = int(H * (1 - self.CROP) / 2)
            crop_mon = {
                "left":   monitor["left"] + margin_x,
                "top":    monitor["top"]  + margin_y,
                "width":  W - 2 * margin_x,
                "height": H - 2 * margin_y,
            }

            while self._running:
                try:
                    # 1. Grab center crop only (faster than full screen)
                    shot = sct.grab(crop_mon)
                    img  = np.frombuffer(shot.raw, dtype=np.uint8)
                    img  = img.reshape((shot.height, shot.width, 4))

                    # 2. Subsample every 3rd pixel
                    img = img[::3, ::3, :3]          # shape: (h, w, BGR)
                    r = img[:, :, 2].astype(np.int16)
                    g = img[:, :, 1].astype(np.int16)
                    b = img[:, :, 0].astype(np.int16)

                    # 3. Filter black / white / grey
                    cmin   = np.minimum(np.minimum(r, g), b)
                    cmax   = np.maximum(np.maximum(r, g), b)
                    spread = cmax - cmin
                    mask   = (cmax > 40) & (cmin < 215) & (spread > 30)

                    r_f = r[mask]; g_f = g[mask]; b_f = b[mask]
                    if r_f.size == 0:                # fallback: just average everything
                        r_f, g_f, b_f = r.ravel(), g.ravel(), b.ravel()

                    # 4. Quantize to 4-bit, pack, find dominant
                    r4 = (r_f >> 4).astype(np.uint32)
                    g4 = (g_f >> 4).astype(np.uint32)
                    b4 = (b_f >> 4).astype(np.uint32)
                    keys           = (r4 << 8) | (g4 << 4) | b4
                    unique, counts = np.unique(keys, return_counts=True)
                    dom            = unique[np.argmax(counts)]

                    dr = (dom >> 8) & 0xF
                    dg = (dom >> 4) & 0xF
                    db =  dom       & 0xF
                    target_r = (dr << 4) | dr
                    target_g = (dg << 4) | dg
                    target_b = (db << 4) | db

                    # 5. Exponential moving average (lerp)
                    if smooth_r < 0:   # first frame — seed directly
                        smooth_r, smooth_g, smooth_b = float(target_r), float(target_g), float(target_b)
                    else:
                        smooth_r += (target_r - smooth_r) * self.LERP
                        smooth_g += (target_g - smooth_g) * self.LERP
                        smooth_b += (target_b - smooth_b) * self.LERP

                    out_r, out_g, out_b = int(smooth_r), int(smooth_g), int(smooth_b)

                    # 6. Threshold gate — only send if color changed enough
                    delta = abs(out_r - last_r) + abs(out_g - last_g) + abs(out_b - last_b)
                    if delta >= self.THRESHOLD:
                        last_r, last_g, last_b = out_r, out_g, out_b
                        self.callback(out_r, out_g, out_b)

                except Exception as e:
                    print(f"Screen error: {e}")

                time.sleep(0.1)