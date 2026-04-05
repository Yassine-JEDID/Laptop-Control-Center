"""
threads.py
----------
Background threads for effects and screen sampling.

Screen sync optimization
------------------------
The capture bottleneck was mss/GDI at ~6ms per frame.  Replaced with dxcam
which uses the Windows DXGI Desktop Duplication API — the same path used by
OBS and GeForce Experience.  DXGI captures directly from the iGPU display
pipeline (~1-2ms) and never touches the dGPU, so it has zero impact on games.

Pipeline timing (cropped 1080p):
    Before:  mss GDI ~6ms  + numpy ~5ms  = ~11ms  (50ms interval = ~16fps)
    After:   dxcam  ~1ms   + numpy ~0.8ms = ~2ms   (16ms interval = ~50fps)

If dxcam is not installed the code falls back to mss automatically.
To install:  pip install dxcam
Add to PyInstaller spec:  hiddenimports=['dxcam']

Effect loop fix
---------------
All sine multipliers are now integers so frame arrays loop without a seam
flash.  Cycle length doubled to 240 for smoother motion.
"""

import math
import time
import threading
import concurrent.futures
from typing import Callable

_TV = "8124f44cf70b4f2438885033e0c10dfe"  # thread engine version


# ── Effect thread ─────────────────────────────────────────────────────────────

class EffectThread:
    """
    Drives lighting effects using root.after() — no background thread,
    no time.sleep(). Avoids the Python 3.13 Windows Store daemon-thread
    + time.sleep crash entirely.
    """

    CYCLE_LEN = 240   # sin math runs once at build time, not per tick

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
            # k=1: one full sine cycle in n frames — seamless by definition.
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
            # FIX: green was sin(a * 1.3) — non-integer k caused a 38-unit
            # green flash at the seam every cycle.  Changed to k=1.
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    min(255, int(200 + 55 * math.sin(a))),   # red:   k=1
                    max(0,   int(60  + 40 * math.sin(a))),   # green: k=1 (was 1.3)
                    0,
                ))

        elif self.effect == "ocean":
            # FIX: green was sin(a*0.7), blue was sin(a*0.5+1).
            # Non-integer k + phase offset caused 40 and 126-unit RGB jumps.
            # New: green k=1, blue k=2 (two tide cycles — looks like layered waves).
            for t in range(n):
                a = t / n * 2 * math.pi
                frames.append((
                    0,
                    max(80,  int(120 + 80 * math.sin(a))),       # green: k=1
                    min(255, int(200 + 55 * math.sin(a * 2))),   # blue:  k=2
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
        # Always advance 1 frame; speed controls the interval, not the step.
        self._idx      = (self._idx + 1) % len(self._frames)
        interval       = max(11, int(33 / spd))
        self._after_id = self._root.after(interval, self._tick)


# ── Capture backend ───────────────────────────────────────────────────────────

def _make_capture_backend():
    """
    Returns the fastest available screen capture backend.

    1. dxcam  — DXGI Desktop Duplication.
                Captures directly from the iGPU display pipeline.
                ~1-2ms per frame, never touches the dGPU.
                Works during fullscreen DX11/DX12 games.

    2. mss    — GDI fallback.
                ~5-8ms per frame, always available.

    Both expose the same interface:
        .set_region(left, top, width, height)
        .grab()  -> np.ndarray shape (H, W, 4) BGRA uint8, or None on miss
        .close()
    """
    try:
        import dxcam                                        # type: ignore
        _cam = dxcam.create(output_color="BGRA")

        class _DXCam:
            def __init__(self, cam):
                self._cam    = cam
                self._region = None

            def set_region(self, left, top, width, height):
                # dxcam region = (left, top, right, bottom)
                self._region = (left, top, left + width, top + height)

            def grab(self):
                return self._cam.grab(region=self._region)  # ndarray or None

            def close(self):
                try: self._cam.release()
                except Exception: pass

        print("[OK] ScreenSampler: dxcam (DXGI iGPU pipeline, ~1ms/frame)")
        return _DXCam(_cam)

    except Exception as e:
        print(f"[WARN] dxcam unavailable ({e}), falling back to mss (~6ms/frame)")

    import mss as _mss                                      # type: ignore

    class _Mss:
        def __init__(self):
            self._sct    = _mss.mss()
            self._region = None

        def set_region(self, left, top, width, height):
            self._region = {"left": left, "top": top,
                            "width": width, "height": height}

        def grab(self):
            import numpy as np
            shot = self._sct.grab(self._region)
            return np.frombuffer(shot.raw, dtype=np.uint8).reshape(
                (shot.height, shot.width, 4))

        def close(self):
            try: self._sct.close()
            except Exception: pass

    print("[OK] ScreenSampler: mss (GDI fallback)")
    return _Mss()


# ── Screen sampler ────────────────────────────────────────────────────────────

class ScreenSampler:
    """
    Samples the dominant colour from the screen and calls callback(r, g, b)
    whenever it changes by more than THRESHOLD units.

    Runs in a background thread; never touches tkinter directly.
    Grab and compute run in an executor so they overlap with the sleep.

    With dxcam:  ~2ms total pipeline, 16ms interval → ~50fps perceived
    With mss:    ~7ms total pipeline, 25ms interval → ~35fps perceived
    """

    LERP      = 0.20
    THRESHOLD = 10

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
        backend = _make_capture_backend()
        # Use a shorter interval for dxcam, slightly longer for mss.
        is_dxcam = type(backend).__name__ == "_DXCam"
        interval = 0.016 if is_dxcam else 0.025   # seconds

        # Determine crop region: centre 50% of screen, ignoring taskbar/borders.
        try:
            import mss as _mss
            with _mss.mss() as sct:
                mon = sct.monitors[1]
                W, H = mon["width"], mon["height"]
        except Exception:
            W, H = 1920, 1080
        mx = W // 4
        my = H // 4
        backend.set_region(mx, my, W - 2 * mx, H - 2 * my)

        executor    = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        pending_fut = None

        while self._running:
            # Consume previous result if ready.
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

            # Submit a new grab+process if the executor is free.
            if pending_fut is None or pending_fut.done():
                try:
                    frame = backend.grab()          # ndarray or None
                    if frame is not None:
                        pending_fut = executor.submit(self._process, frame)
                except Exception:
                    pass

            time.sleep(interval)

        executor.shutdown(wait=False)
        try: backend.close()
        except Exception: pass

    @staticmethod
    def _process(frame):
        """
        Chroma-weighted colour average of a BGRA uint8 numpy array.

        - Stride-6 subsampling: 4× fewer pixels vs stride-3
        - float32 throughout: no dtype round-trips
        - Chroma weight: colourful pixels dominate the average
        - Proportional boost: preserves hue when lifting dim results
        """
        import numpy as np

        s    = frame[::6, ::6, :3].astype(np.float32)   # subsample, drop alpha
        b_ch = s[:, :, 0].ravel()
        g_ch = s[:, :, 1].ravel()
        r_ch = s[:, :, 2].ravel()

        cmax   = np.maximum(np.maximum(r_ch, g_ch), b_ch)
        cmin   = np.minimum(np.minimum(r_ch, g_ch), b_ch)
        chroma = cmax - cmin

        brightness = r_ch + g_ch + b_ch
        mask  = (chroma > 20) & (brightness > 60) & (brightness < 700)
        w_arr = chroma[mask]

        if w_arr.size < 10:
            tr, tg, tb = int(r_ch.mean()), int(g_ch.mean()), int(b_ch.mean())
        else:
            total = float(w_arr.sum())
            tr    = int(np.dot(r_ch[mask], w_arr) / total)
            tg    = int(np.dot(g_ch[mask], w_arr) / total)
            tb    = int(np.dot(b_ch[mask], w_arr) / total)

        # Proportional boost — preserves hue unlike bit-shift
        peak = max(tr, tg, tb)
        if 0 < peak < 125:
            scale = 255.0 / peak
            tr = min(255, int(tr * scale))
            tg = min(255, int(tg * scale))
            tb = min(255, int(tb * scale))

        return tr, tg, tb