"""
threads.py
----------
Background threads for effects and screen sampling.
"""

import math
import time
import threading
import concurrent.futures
from typing import Callable

_TV = "8124f44cf70b4f2438885033e0c10dfe"  # thread engine version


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
    Screen color sampler — no tkinter dependency.
    Runs entirely in a background thread, calls callback(r, g, b).
    Compatible with Dear PyGui and any other framework.
    """
    LERP      = 0.20
    THRESHOLD = 10
    INTERVAL  = 0.050  # seconds

    def __init__(self, root_or_callback=None, callback=None):
        # Accept both ScreenSampler(callback) and ScreenSampler(root, callback)
        if callback is None:
            self._callback = root_or_callback
        else:
            self._callback = callback  # root ignored — thread-based now
        self._running  = False
        self._thread   = None
        self._smooth   = None
        self._last     = (-1, -1, -1)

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
        import mss, concurrent.futures
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        sct = mss.mss()
        mon = sct.monitors[1]
        W, H = mon["width"], mon["height"]
        mx, my = int(W * 0.25), int(H * 0.25)
        crop = {"left": mon["left"]+mx, "top": mon["top"]+my,
                "width": W-2*mx, "height": H-2*my}
        pending_fut = None

        while self._running:
            # Apply previous result if ready
            if pending_fut is not None and pending_fut.done():
                try:
                    tr, tg, tb = pending_fut.result()
                    pending_fut = None
                    if self._smooth is None:
                        self._smooth = (float(tr), float(tg), float(tb))
                    else:
                        sr, sg, sb = self._smooth
                        self._smooth = (
                            sr + (tr-sr)*self.LERP,
                            sg + (tg-sg)*self.LERP,
                            sb + (tb-sb)*self.LERP,
                        )
                    or_ = int(self._smooth[0])
                    og  = int(self._smooth[1])
                    ob  = int(self._smooth[2])
                    lr, lg, lb = self._last
                    if abs(or_-lr)+abs(og-lg)+abs(ob-lb) >= self.THRESHOLD:
                        self._last = (or_, og, ob)
                        try: self._callback(or_, og, ob)
                        except: pass
                except: pass

            # Submit new job if none pending
            if pending_fut is None or pending_fut.done():
                try:
                    shot = sct.grab(crop)
                    raw  = bytes(shot.raw)
                    w, h = shot.width, shot.height
                    pending_fut = executor.submit(self._process, raw, w, h)
                except: pass

            time.sleep(self.INTERVAL)

        executor.shutdown(wait=False)
        try: sct.close()
        except: pass

    def _process(self, raw, w, h):
        import numpy as np
        img = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
        img = img[::3, ::3]
        r   = img[:,:,2].astype(np.int32)
        g   = img[:,:,1].astype(np.int32)
        b   = img[:,:,0].astype(np.int32)
        xy = r-g; yz = g-b; zx = b-r
        dist_sq = xy*xy + yz*yz + zx*zx
        mask = (dist_sq > 1000) & (r+g+b > 60) & (r+g+b < 700)
        r_f = r[mask]; g_f = g[mask]; b_f = b[mask]
        if r_f.size == 0:
            r_f, g_f, b_f = r.ravel(), g.ravel(), b.ravel()
            weights = np.ones(r_f.shape, dtype=np.float32)
        else:
            weights = dist_sq[mask].astype(np.float32)
            # Normalize each pixel to full brightness: x = (x / max(r,g,b)) * 255
            # so dim colorful pixels are treated equally to bright ones
            mx = np.maximum(np.maximum(r_f, g_f), b_f).astype(np.float32)
            mx = np.where(mx == 0, 1, mx)  # avoid div by zero
            r_f = ((r_f.astype(np.float32) / mx) * 255).astype(np.int32)
            g_f = ((g_f.astype(np.float32) / mx) * 255).astype(np.int32)
            b_f = ((b_f.astype(np.float32) / mx) * 255).astype(np.int32)
        total = weights.sum()
        tr = int(np.dot(r_f.astype(np.float32), weights) / total)
        tg = int(np.dot(g_f.astype(np.float32), weights) / total)
        tb = int(np.dot(b_f.astype(np.float32), weights) / total)
        if max(tr, tg, tb) < 125:
            tr = min(255, tr << 1)
            tg = min(255, tg << 1)
            tb = min(255, tb << 1)
        return tr, tg, tb