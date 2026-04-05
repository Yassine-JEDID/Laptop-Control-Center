"""
threads.py
----------
Background threads for effects and screen sampling.

ScreenSampler _process pipeline:
  1. subsample every 6th pixel
  2. normalize every pixel to full brightness -> hue only, no brightness info
  3. filter grey pixels (chroma < 30)
  4. build chroma-weighted hue histogram (36 bins x 10 degrees)
  5. find dominant hue bin
  6. convert dominant hue back to RGB at full saturation, peak=255

Effect loop: integer sine multipliers, cycle 240, no seam flash.
"""

import math
import time
import threading
import concurrent.futures
from typing import Callable

_TV = "8124f44cf70b4f2438885033e0c10dfe"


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

        else:
            frames = [(r, g, b)]

        self._frames = frames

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
        spd            = max(0.1, self.speed)
        self._idx      = (self._idx + 1) % len(self._frames)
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

        # step 1: subsample every 6th pixel, drop alpha
        img  = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
        s    = img[::6, ::6, :3].astype(np.float32)
        b_ch = s[:, :, 0].ravel()
        g_ch = s[:, :, 1].ravel()
        r_ch = s[:, :, 2].ravel()

        # step 2: normalize every pixel to full brightness
        # (100,15,15) and (255,38,38) become identical — same hue, same vote
        cmax = np.maximum(np.maximum(r_ch, g_ch), b_ch)
        cmax = np.where(cmax == 0, 1.0, cmax)
        r_n  = r_ch / cmax * 255.0
        g_n  = g_ch / cmax * 255.0
        b_n  = b_ch / cmax * 255.0

        # step 3: filter grey pixels by chroma on normalized values
        cmin   = np.minimum(np.minimum(r_n, g_n), b_n)
        chroma = 255.0 - cmin          # 0=grey, 255=fully saturated
        mask   = chroma > 30
        r_n, g_n, b_n = r_n[mask], g_n[mask], b_n[mask]
        chroma = chroma[mask]

        if r_n.size < 10:
            return 255, 255, 255       # screen is all grey/white

        # step 4: compute hue angle (0-360) for each pixel
        cmax2 = np.maximum(np.maximum(r_n, g_n), b_n)
        cmin2 = np.minimum(np.minimum(r_n, g_n), b_n)
        diff  = np.where(cmax2 - cmin2 == 0, 1.0, cmax2 - cmin2)

        hue = np.where(
            cmax2 == r_n, ((g_n - b_n) / diff) % 6,
            np.where(
                cmax2 == g_n, (b_n - r_n) / diff + 2,
                              (r_n - g_n) / diff + 4
            )
        ) * 60.0                       # 0-360 degrees

        # step 5: chroma-weighted histogram — 36 bins of 10 degrees each
        BINS    = 36
        weights, _ = np.histogram(hue, bins=BINS, range=(0.0, 360.0),
                                  weights=chroma)
        best_bin   = int(np.argmax(weights))
        best_hue   = (best_bin + 0.5) * (360.0 / BINS)   # centre of winning bin

        # step 6: convert dominant hue to RGB at full saturation, peak=255
        h6 = best_hue / 60.0
        x  = int(255 * (1.0 - abs(h6 % 2 - 1)))
        if   h6 < 1: tr, tg, tb = 255,   x,   0
        elif h6 < 2: tr, tg, tb =   x, 255,   0
        elif h6 < 3: tr, tg, tb =   0, 255,   x
        elif h6 < 4: tr, tg, tb =   0,   x, 255
        elif h6 < 5: tr, tg, tb =   x,   0, 255
        else:        tr, tg, tb = 255,   0,   x

        return tr, tg, tb