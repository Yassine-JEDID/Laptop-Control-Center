"""
fan_curve.py
------------
Interactive fan-curve editor widget for Control Center.

FanCurveEditor  — tkinter Canvas with 3 draggable control points.
                  Emits on_change(points) where points = [(T,D), (T,D), (T,D)]
                  T in °C  (30-100),  D in % duty (0-100).

Helper functions:
  load_fan_curves()  → {"cpu": [(T,D)×3], "gpu": [(T,D)×3]}
  save_fan_curves(d) → persists to settings.json
"""

import tkinter as tk
import math

# ── palette (matches main_window) ────────────────────────────────────────────
BG       = "#0f0f12"
BG_CARD  = "#1a1a24"
BG_PANEL = "#13131a"
TEXT     = "#f1f0f5"
TEXT_DIM = "#6b6880"
BORDER   = "#262636"
ACCENT   = "#00ccff"
ACCENT2  = "#f472b6"
ACCENT3  = "#76B900"

# Default curves  [(T°C, duty%)]
DEFAULT_CPU_CURVE = [(50, 20), (70, 55), (85, 85)]
DEFAULT_GPU_CURVE = [(55, 25), (72, 60), (88, 90)]

# ── persistence ───────────────────────────────────────────────────────────────

def _settings_path():
    from pathlib import Path
    return Path.home() / "Documents" / "ControlCenter" / "settings.json"


def load_fan_curves() -> dict:
    import json
    path = _settings_path()
    try:
        if path.exists():
            data = json.loads(path.read_text())
            cpu = data.get("custom_fan_cpu")
            gpu = data.get("custom_fan_gpu")
            if cpu and gpu:
                return {
                    "cpu": [(int(p[0]), int(p[1])) for p in cpu],
                    "gpu": [(int(p[0]), int(p[1])) for p in gpu],
                }
    except Exception:
        pass
    return {
        "cpu": list(DEFAULT_CPU_CURVE),
        "gpu": list(DEFAULT_GPU_CURVE),
    }


def save_fan_curves(curves: dict):
    import json
    path = _settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text())
            except Exception:
                pass
        data["custom_fan_cpu"] = curves["cpu"]
        data["custom_fan_gpu"] = curves["gpu"]
        path.write_text(json.dumps(data, indent=2))
    except Exception as e:
        print(f"[FAN_CURVE] save failed: {e}")


# ── widget ────────────────────────────────────────────────────────────────────

class FanCurveEditor(tk.Canvas):
    """
    Interactive canvas fan-curve editor.

    Parameters
    ----------
    parent      : tk parent widget
    color       : accent color for this fan's line/points
    points      : initial [(T,D), (T,D), (T,D)] — temp 30-100, duty 0-100
    on_change   : callback(points) fired on every drag update
    live_temp   : optional current temperature to show as a vertical guide
    """

    W = 320
    H = 200
    PAD_L = 40   # left padding for Y-axis labels
    PAD_B = 28   # bottom padding for X-axis labels
    PAD_T = 12
    PAD_R = 14
    PT_R  = 7    # point radius

    T_MIN, T_MAX = 30, 100
    D_MIN, D_MAX = 0, 100

    def __init__(self, parent, color=ACCENT, points=None, on_change=None,
                 live_temp=None, **kw):
        super().__init__(
            parent,
            width=self.W, height=self.H,
            bg=BG_CARD, highlightthickness=1,
            highlightbackground=BORDER,
            **kw
        )
        self._color     = color
        self._on_change = on_change
        self._live_temp = live_temp
        self._drag_idx  = None   # which point is being dragged

        # points list — always sorted by temperature
        if points:
            self._pts = [list(p) for p in points]
        else:
            self._pts = [list(p) for p in DEFAULT_CPU_CURVE]

        self._clamp_sort()
        self._draw()

        self.bind("<ButtonPress-1>",   self._on_press)
        self.bind("<B1-Motion>",       self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Motion>",          self._on_hover)

    # ── coordinate helpers ────────────────────────────────────────────────────

    def _gx(self):
        """Graph area x-range."""
        return self.PAD_L, self.W - self.PAD_R

    def _gy(self):
        return self.PAD_T, self.H - self.PAD_B

    def _t_to_x(self, t):
        x0, x1 = self._gx()
        return x0 + (t - self.T_MIN) / (self.T_MAX - self.T_MIN) * (x1 - x0)

    def _d_to_y(self, d):
        y0, y1 = self._gy()
        # d=100 → top (y0),  d=0 → bottom (y1)
        return y1 - (d - self.D_MIN) / (self.D_MAX - self.D_MIN) * (y1 - y0)

    def _x_to_t(self, x):
        x0, x1 = self._gx()
        t = (x - x0) / max(x1 - x0, 1) * (self.T_MAX - self.T_MIN) + self.T_MIN
        return max(self.T_MIN, min(self.T_MAX, round(t)))

    def _y_to_d(self, y):
        y0, y1 = self._gy()
        d = (y1 - y) / max(y1 - y0, 1) * (self.D_MAX - self.D_MIN) + self.D_MIN
        return max(self.D_MIN, min(self.D_MAX, round(d)))

    # ── drawing ───────────────────────────────────────────────────────────────

    def _draw(self):
        self.delete("all")
        x0, x1 = self._gx()
        y0, y1 = self._gy()

        # grid lines
        for d in range(0, 101, 25):
            y = self._d_to_y(d)
            self.create_line(x0, y, x1, y, fill="#1e1e2e", width=1, dash=(3, 4))
            self.create_text(x0 - 4, y, text=f"{d}%",
                             font=("Consolas", 6), fill=TEXT_DIM, anchor="e")

        for t in range(30, 101, 10):
            x = self._t_to_x(t)
            self.create_line(x, y0, x, y1, fill="#1e1e2e", width=1, dash=(3, 4))
            self.create_text(x, y1 + 4, text=f"{t}°",
                             font=("Consolas", 6), fill=TEXT_DIM, anchor="n")

        # axes
        self.create_line(x0, y0, x0, y1, fill=BORDER, width=1)
        self.create_line(x0, y1, x1, y1, fill=BORDER, width=1)

        # live-temp guide line
        if self._live_temp is not None:
            lx = self._t_to_x(self._live_temp)
            self.create_line(lx, y0, lx, y1, fill="#555555",
                             width=1, dash=(2, 3), tags="live")

        # curve — extend with implicit (T_MIN,0) at left and (T_MAX,100) at right
        all_pts = (
            [(self.T_MIN, 0)]
            + self._pts
            + [(self.T_MAX, 100)]
        )
        coords = []
        for t, d in all_pts:
            coords += [self._t_to_x(t), self._d_to_y(d)]
        if len(coords) >= 4:
            self.create_line(*coords, fill=self._color, width=2,
                             smooth=True, tags="curve")

        # filled area under curve
        fill_coords = list(coords) + [x1, y1, x0, y1]
        self.create_polygon(*fill_coords,
                            fill=self._color, stipple="gray25",
                            outline="", tags="fill")

        # control points
        for i, (t, d) in enumerate(self._pts):
            cx = self._t_to_x(t)
            cy = self._d_to_y(d)
            r  = self.PT_R
            self.create_oval(cx-r, cy-r, cx+r, cy+r,
                             fill=BG_CARD, outline=self._color, width=2,
                             tags=f"pt{i}")
            # label
            self.create_text(cx, cy - r - 6,
                             text=f"{t}°/{d}%",
                             font=("Consolas", 6, "bold"),
                             fill=self._color, tags=f"lbl{i}")

    # ── interaction ───────────────────────────────────────────────────────────

    def _hit(self, x, y):
        """Return index of point within click radius, or None."""
        for i, (t, d) in enumerate(self._pts):
            cx = self._t_to_x(t)
            cy = self._d_to_y(d)
            if math.hypot(x - cx, y - cy) <= self.PT_R + 4:
                return i
        return None

    def _on_press(self, e):
        self._drag_idx = self._hit(e.x, e.y)

    def _on_drag(self, e):
        if self._drag_idx is None:
            return
        t = self._x_to_t(e.x)
        d = self._y_to_d(e.y)

        # Enforce ordering: each point must stay between its neighbors
        i = self._drag_idx
        lo_t = self.T_MIN + 5 if i == 0 else self._pts[i-1][0] + 3
        hi_t = self.T_MAX - 5 if i == len(self._pts)-1 else self._pts[i+1][0] - 3
        t = max(lo_t, min(hi_t, t))

        self._pts[i] = [t, d]
        self._draw()
        if self._on_change:
            self._on_change(self.get_points())

    def _on_release(self, e):
        self._drag_idx = None

    def _on_hover(self, e):
        idx = self._hit(e.x, e.y)
        self.config(cursor="hand2" if idx is not None else "")

    # ── public API ────────────────────────────────────────────────────────────

    def get_points(self):
        """Return [(T, D), ...] sorted by temperature."""
        return [tuple(p) for p in self._pts]

    def set_points(self, points):
        self._pts = [list(p) for p in points]
        self._clamp_sort()
        self._draw()

    def set_live_temp(self, temp):
        """Update the live-temperature guide line."""
        self._live_temp = temp
        self._draw()

    def _clamp_sort(self):
        for p in self._pts:
            p[0] = max(self.T_MIN, min(self.T_MAX, p[0]))
            p[1] = max(self.D_MIN, min(self.D_MAX, p[1]))
        self._pts.sort(key=lambda p: p[0])
