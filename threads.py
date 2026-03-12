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
        self._stop_event = threading.Event()
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if hasattr(self, "_stop_event"):
            self._stop_event.set()   # wake the sleeping thread immediately
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self):
        frames = self._frames
        n      = len(frames)
        idx    = 0

        while self._running:
            spd = max(0.1, self.speed)
            try:
                self.callback(*frames[idx])
            except Exception:
                pass
            idx = (idx + max(1, round(spd))) % n
            # Use plain time.sleep — threading.Event.wait triggers a
            # Python 3.13 JIT cache bug when mixed with numpy in a loop
            interval = min(0.5, 0.1 / spd)
            time.sleep(interval)
            if not self._running:
                break


class ScreenSampler:
    """
    Screen color sampler using root.after() — runs entirely on the main thread,
    no background thread, no time.sleep(). Avoids the Python 3.13 Windows Store
    daemon-thread + time.sleep crash entirely.

    The heavy numpy work is dispatched to a ThreadPoolExecutor so the UI
    doesn't block, but the scheduling itself is root.after().
    """
    CROP      = 0.50
    LERP      = 0.20
    THRESHOLD = 5
    INTERVAL  = 120   # ms between frames

    def __init__(self, root, callback):
        self._root     = root
        self._callback = callback
        self._running  = False
        self._after_id = None
        self._smooth   = None   # (r,g,b) floats
        self._last     = (-1,-1,-1)
        self._pending  = False  # numpy job in flight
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
            self._root.after_cancel(self._after_id)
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
        if not self._running or self._pending:
            self._schedule()
            return
        self._pending = True
        # Grab screenshot on main thread (fast), process pixels in executor
        try:
            shot  = self._sct.grab(self._crop)
            raw   = bytes(shot.raw)   # copy NOW before mss reuses buffer
            w, h  = shot.width, shot.height
        except Exception:
            self._pending = False
            self._schedule()
            return
        fut = self._executor.submit(self._process, raw, w, h)
        fut.add_done_callback(self._on_done)
        self._schedule()

    def _process(self, raw, w, h):
        """Runs in executor thread — pure computation, no sleep."""
        import numpy as np
        img = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
        img = img[::3, ::3]
        r = img[:,:,2].astype(np.int16)
        g = img[:,:,1].astype(np.int16)
        b = img[:,:,0].astype(np.int16)
        cmin   = np.minimum(np.minimum(r,g),b)
        cmax   = np.maximum(np.maximum(r,g),b)
        spread = cmax - cmin
        mask   = (cmax > 40) & (cmin < 215) & (spread > 30)
        r_f = r[mask]; g_f = g[mask]; b_f = b[mask]
        if r_f.size == 0:
            r_f,g_f,b_f = r.ravel(),g.ravel(),b.ravel()
            sat_w = np.ones(r_f.shape, dtype=np.float32)
        else:
            sat_w = spread[mask].astype(np.float32) + 1.0
        total = sat_w.sum()
        return (int(np.dot(r_f.astype(np.float32), sat_w) / total),
                int(np.dot(g_f.astype(np.float32), sat_w) / total),
                int(np.dot(b_f.astype(np.float32), sat_w) / total))

    def _on_done(self, fut):
        self._pending = False
        if not self._running:
            return
        try:
            tr, tg, tb = fut.result()
        except Exception:
            return
        if self._smooth is None:
            self._smooth = (float(tr), float(tg), float(tb))
        else:
            sr, sg, sb = self._smooth
            sr += (tr - sr) * self.LERP
            sg += (tg - sg) * self.LERP
            sb += (tb - sb) * self.LERP
            self._smooth = (sr, sg, sb)
        or_, og, ob = int(self._smooth[0]), int(self._smooth[1]), int(self._smooth[2])
        lr, lg, lb = self._last
        if abs(or_-lr)+abs(og-lg)+abs(ob-lb) >= self.THRESHOLD:
            self._last = (or_, og, ob)
            self._root.after(0, lambda: self._callback(or_, og, ob))