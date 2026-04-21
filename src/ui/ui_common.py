"""
ui/ui_common.py
---------------
Shared constants, helpers, and BasePage for all UI page modules.
No DLL imports — all hardware calls go through cc_pipe.PipeClient.
"""

import tkinter as tk
import math
import os
import sys

# ── Palette ───────────────────────────────────────────────────────────────────

BG        = "#0f0f12"
BG_PANEL  = "#13131a"
BG_CARD   = "#1a1a24"
BG_HOVER  = "#202030"
ACCENT    = "#00ccff"
ACCENT2   = "#f472b6"
ACCENT3   = "#76B900"
TEXT      = "#f1f0f5"
TEXT_DIM  = "#6b6880"
BORDER    = "#262636"
SIDEBAR_W = 250
WIN_W     = 900
WIN_H     = 660

# ── Helpers ───────────────────────────────────────────────────────────────────

def hex_color(r, g, b):  return f"#{r:02x}{g:02x}{b:02x}"
def clamp(v, lo, hi):    return max(lo, min(hi, v))

def hsv_to_rgb(h, s, v):
    h = h % 360
    c = v * s; x = c * (1 - abs((h / 60) % 2 - 1)); m = v - c
    if   h < 60:  r,g,b = c,x,0
    elif h < 120: r,g,b = x,c,0
    elif h < 180: r,g,b = 0,c,x
    elif h < 240: r,g,b = 0,x,c
    elif h < 300: r,g,b = x,0,c
    else:         r,g,b = c,0,x
    return int((r+m)*255), int((g+m)*255), int((b+m)*255)

def rgb_to_hsv(r, g, b):
    r,g,b = r/255, g/255, b/255
    cmax = max(r,g,b); cmin = min(r,g,b); diff = cmax - cmin
    if diff == 0: h = 0
    elif cmax == r: h = (60*((g-b)/diff))%360
    elif cmax == g: h = 60*((b-r)/diff)+120
    else:           h = 60*((r-g)/diff)+240
    s = 0 if cmax == 0 else diff/cmax
    return h, s, cmax

def ui_folder():
    if getattr(sys, "frozen", False) or hasattr(sys, "__compiled__"):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "ui")

def load_icon(key, size=52):
    try:
        from PIL import Image, ImageTk
        path = os.path.join(ui_folder(), f"{key}.png")
        if not os.path.exists(path):
            return None
        img = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None

# ── Card / header helpers ─────────────────────────────────────────────────────

def make_card(parent, **kw):
    return tk.Frame(parent, bg=BG_CARD, highlightthickness=1,
                    highlightbackground=BORDER, **kw)

def make_header(parent, title, subtitle=None):
    hdr = tk.Frame(parent, bg=BG)
    hdr.pack(fill="x", padx=32, pady=(28, 0))
    tk.Label(hdr, text=title, font=("Segoe UI", 18, "bold"),
             fg=TEXT, bg=BG).pack(anchor="w")
    if subtitle:
        tk.Label(hdr, text=subtitle, font=("Segoe UI", 9),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(2,0))
    tk.Frame(parent, bg=BORDER, height=1).pack(fill="x", padx=32, pady=(14,0))

def scrollable_body(parent):
    """Returns (canvas, inner_frame) with mousewheel scroll on hover."""
    host = tk.Frame(parent, bg=BG)
    host.pack(fill="both", expand=True)
    canvas = tk.Canvas(host, bg=BG, highlightthickness=0)
    vsb    = tk.Scrollbar(host, orient="vertical", command=canvas.yview)
    inner  = tk.Frame(canvas, bg=BG)
    inner.bind("<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0,0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=vsb.set)
    canvas.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")

    def _on_wheel(e):
        x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if x <= e.x_root <= x+w and y <= e.y_root <= y+h:
            canvas.yview_scroll(-1*(e.delta//120), "units")

    # Store ref on canvas so caller can bind to root
    canvas._wheel_handler = _on_wheel
    return canvas, inner


# ── BasePage ──────────────────────────────────────────────────────────────────

class BasePage:
    """
    Base class for all page modules.
    Subclasses implement build(parent) -> tk.Frame.
    hw(cmd) sends a command through the pipe client.
    """

    def __init__(self, root: tk.Tk, pipe_client, shared_state: dict):
        self.root    = root
        self._pipe   = pipe_client
        self._state  = shared_state   # shared dict across pages
        self._frame  = None

    def hw(self, cmd: dict) -> dict | None:
        """Send hardware command. Non-blocking — submits to executor."""
        import concurrent.futures
        executor = getattr(self, "_hw_executor", None)
        if executor is None:
            self._hw_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._hw_executor.submit(self._pipe.send_with_retry, cmd)
        return None

    def hw_sync(self, cmd: dict) -> dict | None:
        """Send hardware command synchronously. Use sparingly."""
        return self._pipe.send_with_retry(cmd)

    def build(self, parent: tk.Frame) -> tk.Frame:
        """Build and return the page frame. Override in subclass."""
        raise NotImplementedError

    def on_show(self):
        """Called when this page becomes visible."""
        pass

    def on_hide(self):
        """Called when this page is hidden."""
        pass

    def on_telemetry(self, data: dict):
        """Called when telemetry arrives from the service. Override if needed."""
        pass

    def on_ac_change(self, on_ac: bool):
        """Called when AC state changes."""
        pass

    def on_battery(self, pct: int):
        """Called when battery % changes."""
        pass
