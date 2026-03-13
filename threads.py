"""
threads.py
----------
Background threads for effects and screen sampling.
"""

import math
import concurrent.futures
from typing import Callable


class EffectThread:
    """
    Drives lighting effects using root.after() — no background thread,
    no time.sleep(). Avoids the Python 3.13 Windows Store daemon-thread
    + time.sleep crash entirely. Same pattern as ScreenSampler.
    """
    CYCLE_LEN = 120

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
                frames.append((int(r*f), int(g*f), int(b*f)))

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

    def start(self, root=None):
        # Accept root passed directly, or fall back to dll_bridge's _tk_root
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
        spd = max(0.1, self.speed)
        self._idx = (self._idx + max(1, round(spd))) % len(self._frames)
        interval  = max(16, int(50 / spd))   # ms, min 16ms (~60fps cap)
        self._after_id = self._root.after(interval, self._tick)


class ScreenSampler:
    """
    Screen color sampler using root.after() only.
    Pixel processing runs in an executor, but ALL tkinter interaction
    (including root.after) happens exclusively on the main thread.
    Result is passed back via a simple list (thread-safe read).
    """
    LERP      = 0.20
    THRESHOLD = 5
    INTERVAL  = 120   # ms between ticks

    def __init__(self, root, callback):
        self._root     = root
        self._callback = callback
        self._running  = False
        self._after_id = None
        self._smooth   = None
        self._last     = (-1, -1, -1)
        self._pending  = False
        self._result   = None   # [r,g,b] written by executor, read by main thread
        self._executor = None
        self._sct      = None
        self._crop     = None

    def start(self):
        import concurrent.futures, mss
        self._running  = True
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._sct      = mss.mss()
        mon = self._sct.monitors[1]
        W, H = mon["width"], mon["height"]
        mx, my = int(W * 0.25), int(H * 0.25)
        self._crop = {"left": mon["left"]+mx, "top": mon["top"]+my,
                      "width": W-2*mx, "height": H-2*my}
        self._schedule()

    def stop(self):
        self._running = False
        if self._after_id:
            try: self._root.after_cancel(self._after_id)
            except: pass
            self._after_id = None
        if self._executor:
            self._executor.shutdown(wait=False)
            self._executor = None
        if self._sct:
            try: self._sct.close()
            except: pass
            self._sct = None

    def _schedule(self):
        if self._running:
            self._after_id = self._root.after(self.INTERVAL, self._tick)

    def _tick(self):
        """Runs on main thread only."""
        if not self._running:
            return

        # Apply result from previous executor job (if ready)
        if self._result is not None:
            tr, tg, tb = self._result
            self._result  = None
            self._pending = False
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
            if abs(or_-lr) + abs(og-lg) + abs(ob-lb) >= self.THRESHOLD:
                self._last = (or_, og, ob)
                try: self._callback(or_, og, ob)
                except: pass

        # Submit new job only if no job is in flight
        if not self._pending:
            try:
                shot = self._sct.grab(self._crop)
                raw  = bytes(shot.raw)   # copy before mss reuses buffer
                w, h = shot.width, shot.height
                self._pending = True
                self._executor.submit(self._process, raw, w, h)
            except Exception:
                self._pending = False

        self._schedule()

    def _process(self, raw, w, h):
        """Runs in executor. Writes result to self._result — no tkinter calls."""
        try:
            import numpy as np
            img    = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
            img    = img[::3, ::3]
            r      = img[:,:,2].astype(np.int16)
            g      = img[:,:,1].astype(np.int16)
            b      = img[:,:,0].astype(np.int16)
            cmin   = np.minimum(np.minimum(r,g),b)
            cmax   = np.maximum(np.maximum(r,g),b)
            spread = cmax - cmin
            mask   = (cmax > 40) & (cmin < 215) & (spread > 30)
            r_f = r[mask]; g_f = g[mask]; b_f = b[mask]
            if r_f.size == 0:
                r_f, g_f, b_f = r.ravel(), g.ravel(), b.ravel()
                sat_w = np.ones(r_f.shape, dtype=np.float32)
            else:
                sat_w = spread[mask].astype(np.float32) + 1.0
            total = sat_w.sum()
            tr = int(np.dot(r_f.astype(np.float32), sat_w) / total)
            tg = int(np.dot(g_f.astype(np.float32), sat_w) / total)
            tb = int(np.dot(b_f.astype(np.float32), sat_w) / total)
            # If all channels are dark, boost with left shift
            if max(tr, tg, tb) < 125:
                tr = min(255, tr << 1)
                tg = min(255, tg << 1)
                tb = min(255, tb << 1)
            self._result = (tr, tg, tb)
        except Exception:
            self._pending = False  # allow retry next tick