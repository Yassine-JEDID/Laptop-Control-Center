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
    # Number of frames per full cycle at speed=1.0
    # At 100ms per frame this gives smooth enough animation
    CYCLE_LEN = 120

    def __init__(self, effect: str, base_color: tuple, speed: float, callback: Callable):
        self.effect     = effect
        self.base_color = base_color
        self.speed      = speed
        self.callback   = callback
        self._running   = False
        self._thread    = None
        self._frames    = []
        self._build_frames()

    def _build_frames(self):
        """Precompute all frames for one full cycle."""
        r, g, b = self.base_color
        n = self.CYCLE_LEN
        frames = []

        if self.effect == "breathing":
            for t in range(n):
                f = (math.sin(t / n * 2 * math.pi) + 1) / 2
                frames.append((int(r*f), int(g*f), int(b*f)))

        elif self.effect == "wave_rgb":
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    int((math.sin(a)           + 1) / 2 * 255),
                    int((math.sin(a + 2.094)   + 1) / 2 * 255),
                    int((math.sin(a + 4.189)   + 1) / 2 * 255),
                ))

        elif self.effect == "fire":
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    min(255, int(200 + 55 * math.sin(a))),
                    max(0,   int(60  + 40 * math.sin(a * 1.3))),
                    0,
                ))

        elif self.effect == "ocean":
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    0,
                    max(80,  int(120 + 80 * math.sin(a * 0.7))),
                    min(255, int(180 + 75 * math.sin(a * 0.5 + 1))),
                ))

        else:
            frames = [(r, g, b)]

        self._frames = frames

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
        frames   = self._frames
        n        = len(frames)
        idx      = 0
        last_spd = self.speed

        while self._running:
            # If speed changed, rebuild frames with same cycle length
            # (speed just changes how fast we step through the array)
            spd = self.speed
            try:
                self.callback(*frames[idx])
            except Exception:
                pass

            # Advance by speed — fractional steps via accumulator
            idx = (idx + max(1, round(spd))) % n
            time.sleep(0.1 / max(0.1, spd))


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
        self._active  = False
        self._thread  = None

    def start(self):
        self._running = True
        self._active  = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._active  = False
        if self._thread:
            self._thread.join(timeout=1)
            self._thread = None

    def _log_error(self, msg):
        import os, sys, traceback
        print(f"[ERR] {msg}")
        try:
            base = os.path.dirname(os.path.abspath(sys.executable))
            with open(os.path.join(base, "screensync_error.log"), "a") as f:
                f.write(msg + "\n")
                traceback.print_exc(file=f)
        except Exception:
            pass

    def _run(self):
        try:
            import mss
            import numpy as np
        except ImportError as e:
            self._log_error(f"Missing package: {e}")
            return

        smooth_r = smooth_g = smooth_b = -1.0
        last_r   = last_g   = last_b   = -1

        try:
            with mss.mss() as sct:
                monitor  = sct.monitors[1]
                W        = monitor["width"]
                H        = monitor["height"]
                mx = int(W * 0.25); my = int(H * 0.25)
                crop = {"left": monitor["left"] + mx, "top": monitor["top"] + my,
                        "width": W - 2*mx, "height": H - 2*my}

                while self._running:
                    try:
                        shot = sct.grab(crop)
                        img  = np.frombuffer(shot.raw, dtype=np.uint8)
                        img  = img.reshape((shot.height, shot.width, 4))
                        img  = img[::3, ::3]
                        r = img[:, :, 2].astype(np.int16)
                        g = img[:, :, 1].astype(np.int16)
                        b = img[:, :, 0].astype(np.int16)

                        cmin   = np.minimum(np.minimum(r, g), b)
                        cmax   = np.maximum(np.maximum(r, g), b)
                        spread = cmax - cmin
                        mask   = (cmax > 40) & (cmin < 215) & (spread > 30)

                        r_f = r[mask]; g_f = g[mask]; b_f = b[mask]
                        if r_f.size == 0:
                            r_f = r.ravel(); g_f = g.ravel(); b_f = b.ravel()
                            sat_w = np.ones(r_f.shape, dtype=np.float32)
                        else:
                            # Weight by saturation so vivid colors dominate
                            sat_w = (spread[mask]).astype(np.float32) + 1.0

                        total    = sat_w.sum()
                        target_r = int(np.dot(r_f.astype(np.float32), sat_w) / total)
                        target_g = int(np.dot(g_f.astype(np.float32), sat_w) / total)
                        target_b = int(np.dot(b_f.astype(np.float32), sat_w) / total)

                        if smooth_r < 0:
                            smooth_r, smooth_g, smooth_b = float(target_r), float(target_g), float(target_b)
                        else:
                            smooth_r += (target_r - smooth_r) * self.LERP
                            smooth_g += (target_g - smooth_g) * self.LERP
                            smooth_b += (target_b - smooth_b) * self.LERP

                        out_r, out_g, out_b = int(smooth_r), int(smooth_g), int(smooth_b)
                        delta = abs(out_r - last_r) + abs(out_g - last_g) + abs(out_b - last_b)
                        if delta >= self.THRESHOLD and self._active:
                            last_r, last_g, last_b = out_r, out_g, out_b
                            self.callback(out_r, out_g, out_b)

                    except Exception as e:
                        self._log_error(f"Frame error: {e}")

                    time.sleep(0.1)

        except Exception as e:
            self._log_error(f"Screen sync crashed: {e}")