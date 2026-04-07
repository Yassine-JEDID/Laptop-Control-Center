"""
threads.py
----------
Background threads for effects and screen sampling.

Effects: breathing, wave_rgb, fire, ocean, random_flash, static
ScreenSampler: hue histogram, normalize before average, peak=255 guaranteed.
"""

import math
import time
import random
import threading
import concurrent.futures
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
            from dll_bridge import _tk_root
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

    def __init__(self, root_or_callback=None, callback=None):
        if callback is None:
            self._callback = root_or_callback
        else:
            self._callback = callback
        self._running = False
        self._thread  = None
        self._smooth  = None
        self._last    = (-1, -1, -1)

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
        mx, my = W // 4, H // 4
        region = {
            "left":   mon["left"] + mx,
            "top":    mon["top"]  + my,
            "width":  W - 2 * mx,
            "height": H - 2 * my,
        }

        executor    = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        pending_fut = None

        while self._running:
            if pending_fut is not None and pending_fut.done():
                try:
                    result = pending_fut.result()
                    pending_fut = None
                    if result is not None:
                        tr, tg, tb = result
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
                        if abs(or_ - lr) + abs(og - lg) + abs(ob - lb) >= self.THRESHOLD:
                            self._last = (or_, og, ob)
                            try:
                                self._callback(or_, og, ob)
                            except Exception:
                                pass
                except Exception:
                    pass

            if pending_fut is None or pending_fut.done():
                try:
                    shot        = sct.grab(region)
                    raw         = bytes(shot.raw)
                    w, h        = shot.width, shot.height
                    pending_fut = executor.submit(self._process, raw, w, h)
                except Exception:
                    pass

            time.sleep(self.INTERVAL)

        executor.shutdown(wait=False)
        try: sct.close()
        except Exception: pass

    @staticmethod
    def _process(raw, w, h):
        import numpy as np

        img  = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
        s    = img[::6, ::6, :3].astype(np.float32)
        b_ch = s[:, :, 0].ravel()
        g_ch = s[:, :, 1].ravel()
        r_ch = s[:, :, 2].ravel()

        cmax = np.maximum(np.maximum(r_ch, g_ch), b_ch)
        cmax = np.where(cmax == 0, 1.0, cmax)
        r_n  = r_ch / cmax * 255.0
        g_n  = g_ch / cmax * 255.0
        b_n  = b_ch / cmax * 255.0

        cmin   = np.minimum(np.minimum(r_n, g_n), b_n)
        chroma = 255.0 - cmin
        mask   = chroma > 30
        r_n, g_n, b_n = r_n[mask], g_n[mask], b_n[mask]
        chroma = chroma[mask]

        if r_n.size < 10:
            return 255, 255, 255

        cmax2 = np.maximum(np.maximum(r_n, g_n), b_n)
        cmin2 = np.minimum(np.minimum(r_n, g_n), b_n)
        diff  = np.where(cmax2 - cmin2 == 0, 1.0, cmax2 - cmin2)
        hue   = np.where(
            cmax2 == r_n, ((g_n - b_n) / diff) % 6,
            np.where(
                cmax2 == g_n, (b_n - r_n) / diff + 2,
                              (r_n - g_n) / diff + 4
            )
        ) * 60.0

        BINS = 36
        weights, _ = np.histogram(hue, bins=BINS, range=(0.0, 360.0),
                                  weights=chroma)
        best_bin = int(np.argmax(weights))
        best_hue = (best_bin + 0.5) * (360.0 / BINS)

        h6 = best_hue / 60.0
        x  = int(255 * (1.0 - abs(h6 % 2 - 1)))
        if   h6 < 1: return 255,   x,   0
        elif h6 < 2: return   x, 255,   0
        elif h6 < 3: return   0, 255,   x
        elif h6 < 4: return   0,   x, 255
        elif h6 < 5: return   x,   0, 255
        else:        return 255,   0,   x