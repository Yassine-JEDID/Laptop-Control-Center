"""
main_window.py
--------------
Control Center UI — sidebar navigation, no ttk notebook.
"""

import tkinter as tk
import ctypes
import math
import traceback

from dll_bridge    import keyboard
import dll_bridge as _dll_bridge
from threads       import EffectThread, ScreenSampler
from profiles      import load_profiles, save_profiles, load_last_state, save_last_state, load_limits, save_limits
from keyboard_view import KeyboardView
from monitor       import get_cpu_usage, get_gpu_stats, nvml_available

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

# ── State ─────────────────────────────────────────────────────────────────────

_state = {
    "color":         (255, 60, 180),
    "brightness":    200,
    "effect_thread": None,
    "screen_thread": None,
    "active_effect": "static",
}
_widgets = {}


def _hex(r, g, b):    return f"#{r:02x}{g:02x}{b:02x}"
def _clamp(v,lo,hi):  return max(lo, min(hi, v))

def _hsv_to_rgb(h, s, v):
    h = h % 360
    c = v * s; x = c * (1 - abs((h / 60) % 2 - 1)); m = v - c
    if   h < 60:  r,g,b = c,x,0
    elif h < 120: r,g,b = x,c,0
    elif h < 180: r,g,b = 0,c,x
    elif h < 240: r,g,b = 0,x,c
    elif h < 300: r,g,b = x,0,c
    else:         r,g,b = c,0,x
    return int((r+m)*255), int((g+m)*255), int((b+m)*255)

def _rgb_to_hsv(r, g, b):
    r,g,b = r/255, g/255, b/255
    cmax = max(r,g,b); cmin = min(r,g,b); diff = cmax - cmin
    if diff == 0: h = 0
    elif cmax == r: h = (60*((g-b)/diff))%360
    elif cmax == g: h = 60*((b-r)/diff)+120
    else:           h = 60*((r-g)/diff)+240
    s = 0 if cmax == 0 else diff/cmax
    return h, s, cmax

def _stop_all():
    t = _state["effect_thread"]
    if t: t.stop()
    _state["effect_thread"] = None
    t = _state["screen_thread"]
    if t: t.stop()
    _state["screen_thread"] = None
    _state["active_effect"] = None


# ── HSV Color Wheel ───────────────────────────────────────────────────────────

class ColorWheel(tk.Canvas):
    SIZE = 200; BAR_W = 22; PAD = 8

    def __init__(self, parent, on_color, **kw):
        total_w = self.SIZE + self.PAD + self.BAR_W + 4
        super().__init__(parent, width=total_w, height=self.SIZE,
                         bg=BG_PANEL, highlightthickness=0, **kw)
        self.on_color = on_color
        self._hue = 0.0; self._sat = 1.0; self._val = 1.0
        self._img = None; self._bar_img = None; self._wheel_val = None
        self._cx = self._cy = self.SIZE // 2
        self._r  = self.SIZE // 2 - 2
        self._draw_wheel(); self._draw_bar(); self._draw_cursors()
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>",     self._on_drag)

    def _draw_wheel(self):
        if self._wheel_val == self._val and self._img: return
        self._wheel_val = self._val
        size = self.SIZE; img = tk.PhotoImage(width=size, height=size)
        cx = cy = size//2; r = size//2 - 2; rows = []
        for y in range(size):
            row = []
            for x in range(size):
                dx=x-cx; dy=y-cy; dist=math.hypot(dx,dy)
                if dist<=r:
                    hue=(math.degrees(math.atan2(-dy,dx))+360)%360
                    rv,gv,bv=_hsv_to_rgb(hue,dist/r,self._val)
                    row.append(f"#{rv:02x}{gv:02x}{bv:02x}")
                else: row.append(BG_PANEL)
            rows.append("{"+' '.join(row)+"}")
        img.put(' '.join(rows)); self._img=img
        self.create_image(0,0,anchor="nw",image=img,tags="wheel")

    def _draw_bar(self):
        size=self.SIZE; bx=self.SIZE+self.PAD; bw=self.BAR_W
        img=tk.PhotoImage(width=bw,height=size); rows=[]
        for y in range(size):
            v=1.0-y/(size-1); rv,gv,bv=_hsv_to_rgb(self._hue,self._sat,v)
            rows.append("{"+' '.join([f"#{rv:02x}{gv:02x}{bv:02x}"]*bw)+"}")
        img.put(' '.join(rows)); self._bar_img=img
        self.create_image(bx,0,anchor="nw",image=img,tags="bar")

    def _draw_cursors(self):
        self.delete("cursor")
        angle=math.radians(self._hue); dist=self._sat*self._r
        cx=self._cx+dist*math.cos(angle); cy=self._cy-dist*math.sin(angle)
        self.create_oval(cx-6,cy-6,cx+6,cy+6,outline="white",width=2,tags="cursor")
        bx=self.SIZE+self.PAD; by=int((1-self._val)*(self.SIZE-1))
        self.create_rectangle(bx-2,by-4,bx+self.BAR_W+2,by+4,outline="white",width=2,tags="cursor")

    def _on_press(self,e): self._pick(e.x,e.y)
    def _on_drag(self,e):  self._pick(e.x,e.y)

    def _pick(self,x,y):
        bx=self.SIZE+self.PAD
        if x>=bx:
            self._val=_clamp(1.0-y/(self.SIZE-1),0,1)
            self._draw_wheel(); self._draw_bar()
        else:
            dx=x-self._cx; dy=y-self._cy; dist=math.hypot(dx,dy)
            if dist<=self._r+8:
                self._hue=(math.degrees(math.atan2(-dy,dx))+360)%360
                self._sat=min(1.0,dist/self._r)
                self._draw_bar()
        self._draw_cursors()
        r,g,b=_hsv_to_rgb(self._hue,self._sat,self._val)
        self.on_color(r,g,b)

    def set_color(self,r,g,b):
        h,s,v=_rgb_to_hsv(r,g,b)
        self._hue=h; self._sat=s; self._val=v
        self._draw_wheel(); self._draw_bar(); self._draw_cursors()


# ── Main Window ───────────────────────────────────────────────────────────────

class MainWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        _dll_bridge._tk_root = root
        _state["profiles"] = load_profiles()
        self._save_timer   = None
        self._active_page  = None
        self._page_frames  = {}
        self._nav_btns     = {}
        self._power_poll   = None
        self._fan_poll     = None

        # FIX: route Tkinter callback exceptions through the crash logger so
        # full tracebacks appear in crash.log and in the terminal instead of
        # being cut off after the single "Exception in Tkinter callback" line.
        root.report_callback_exception = self._report_tk_exception

        root.title("Control Center")
        root.geometry(f"{WIN_W}x{WIN_H}")
        root.minsize(WIN_W, WIN_H)
        root.configure(bg=BG)
        root.resizable(True, True)

        last = load_last_state()
        if last is None:
            last = {"r": 255, "g": 60, "b": 180, "brightness": 200, "effect": "static"}
        _state["color"]      = (int(last["r"]), int(last["g"]), int(last["b"]))
        _state["brightness"] = int(last["brightness"])

        # Start at brightness 0 so there is no colour flash on startup.
        keyboard.set_colour(*_state["color"])
        keyboard.set_brightness(0)

        self._build_ui()
        self._bind_shortcuts()
        self._show_page("color")

        if last.get("effect") and last["effect"] not in (None, "static"):
            self.root.after(200, lambda: self._activate_effect(last["effect"]))

        # Fade up to the saved brightness after the effect thread has started.
        self.root.after(400, self._restore_brightness)

    @staticmethod
    def _report_tk_exception(exc_type, exc_value, exc_tb):
        """Full traceback to terminal and crash.log instead of just the header line."""
        import os, sys
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        print(msg, end="")
        try:
            base = os.path.dirname(os.path.abspath(sys.executable))
            with open(os.path.join(base, "crash.log"), "a") as f:
                f.write(msg)
        except Exception:
            pass

    def _restore_brightness(self):
        target = _state["brightness"]
        step   = max(1, target // 20)

        def _step(current):
            nxt = min(current + step, target)
            keyboard.set_brightness(nxt)
            if "bri_var"   in _widgets: _widgets["bri_var"].set(nxt)
            if "bri_label" in _widgets: _widgets["bri_label"].config(text=str(nxt))
            if nxt < target:
                self.root.after(20, lambda: _step(nxt))

        _step(0)

    # ── Layout ────────────────────────────────────────────────────────────────

    def _build_ui(self):
        self._sidebar = tk.Frame(self.root, bg=BG_PANEL, width=SIDEBAR_W)
        self._sidebar.pack(side="left", fill="y")
        self._sidebar.pack_propagate(False)

        logo = tk.Frame(self._sidebar, bg=BG_PANEL, pady=20)
        logo.pack(fill="x")
        tk.Label(logo, text="Control", font=("Segoe Script", 18, "bold"),
                 fg=ACCENT, bg=BG_PANEL).pack(side="left", padx=(20,0))
        tk.Label(logo, text="Center", font=("Segoe Script", 18, "bold"),
                 fg=ACCENT2, bg=BG_PANEL).pack(side="left")

        if not keyboard.available:
            tk.Label(self._sidebar, text="DEMO MODE",
                     font=("Consolas", 7), fg="#ff8800", bg=BG_PANEL).pack()

        tk.Frame(self._sidebar, bg=BORDER, height=1).pack(fill="x", padx=16, pady=(0,12))

        NAV = [
            ("color",    "🎨  Color"),
            ("effects",  "✨  Effects"),
            ("profiles", "📁  Profiles"),
            ("power",    "⚡  Power"),
            ("fan",      "🌡  Fan"),
            ("settings", "⚙  Settings"),
        ]
        for key, label in NAV:
            btn = tk.Label(self._sidebar, text=label,
                           font=("Segoe UI", 10), fg=TEXT_DIM, bg=BG_PANEL,
                           anchor="w", padx=20, pady=10, cursor="hand2")
            btn.pack(fill="x")
            btn.bind("<Button-1>", lambda e, k=key: self._show_page(k))
            btn.bind("<Enter>",    lambda e, b=btn: b.config(bg=BG_HOVER) if b != self._nav_btns.get(self._active_page) else None)
            btn.bind("<Leave>",    lambda e, b=btn, k=key: b.config(bg=BG_CARD if k==self._active_page else BG_PANEL))
            self._nav_btns[key] = btn

        tk.Frame(self._sidebar, bg=BG_PANEL).pack(fill="both", expand=True)
        tk.Label(self._sidebar,
                 text=" Alt + (*) (/)  cycle \n Alt + (+)/(-)  bright \n Build By Yassine Jedid \n To suggest a new feature:\n jdidyassine@gmail.com",
                 font=("Consolas", 7), fg=TEXT_DIM, bg=BG_PANEL,
                 justify="left").pack(padx=16, pady=12, anchor="w")

        tk.Frame(self.root, bg=BORDER, width=1).pack(side="left", fill="y")

        self._content = tk.Frame(self.root, bg=BG)
        self._content.pack(side="left", fill="both", expand=True)

        for key, builder in [
            ("color",    self._build_color_page),
            ("effects",  self._build_effects_page),
            ("profiles", self._build_profiles_page),
            ("power",    self._build_power_page),
            ("fan",      self._build_fan_page),
            ("settings", self._build_settings_page),
        ]:
            frame = tk.Frame(self._content, bg=BG)
            builder(frame)
            self._page_frames[key] = frame

    def _show_page(self, key):
        if self._active_page == "power" and self._power_poll:
            self.root.after_cancel(self._power_poll)
            self._power_poll = None
        if self._active_page == "fan" and self._fan_poll:
            self.root.after_cancel(self._fan_poll)
            self._fan_poll = None

        for k, btn in self._nav_btns.items():
            btn.config(bg=BG_CARD if k == key else BG_PANEL,
                       fg=TEXT    if k == key else TEXT_DIM)

        for k, f in self._page_frames.items():
            f.pack_forget()
        self._page_frames[key].pack(fill="both", expand=True)
        self._active_page = key

        if key == "power": self._poll_power_mode()
        if key == "fan":   self._poll_fan_status()

    def _page_header(self, parent, title, subtitle=None):
        hdr = tk.Frame(parent, bg=BG)
        hdr.pack(fill="x", padx=32, pady=(28, 0))
        tk.Label(hdr, text=title, font=("Segoe UI", 18, "bold"),
                 fg=TEXT, bg=BG).pack(anchor="w")
        if subtitle:
            tk.Label(hdr, text=subtitle, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(2,0))
        tk.Frame(parent, bg=BORDER, height=1).pack(fill="x", padx=32, pady=(14, 0))

    def _card(self, parent, **kw):
        return tk.Frame(parent, bg=BG_CARD, highlightthickness=1,
                        highlightbackground=BORDER, **kw)

    # ── Color Page ────────────────────────────────────────────────────────────

    def _build_color_page(self, parent):
        self._page_header(parent, "Color", "Pick a color for your keyboard")

        scroll_host = tk.Frame(parent, bg=BG)
        scroll_host.pack(fill="both", expand=True)
        canvas_s = tk.Canvas(scroll_host, bg=BG, highlightthickness=0)
        vsb = tk.Scrollbar(scroll_host, orient="vertical", command=canvas_s.yview)
        inner = tk.Frame(canvas_s, bg=BG)
        inner.bind("<Configure>",
            lambda e: canvas_s.configure(scrollregion=canvas_s.bbox("all")))
        canvas_s.create_window((0, 0), window=inner, anchor="nw")
        canvas_s.configure(yscrollcommand=vsb.set)
        canvas_s.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        canvas_s.bind("<MouseWheel>",
            lambda e: canvas_s.yview_scroll(-1*(e.delta//120), "units"))

        body = tk.Frame(inner, bg=BG, padx=32, pady=20)
        body.pack(fill="both", expand=True)

        top_row = tk.Frame(body, bg=BG)
        top_row.pack(fill="x")

        left = tk.Frame(top_row, bg=BG)
        left.pack(side="left", anchor="n")

        self._wheel = ColorWheel(left, on_color=self._on_wheel_color)
        self._wheel.pack()

        rgb_row = tk.Frame(left, bg=BG)
        rgb_row.pack(fill="x", pady=(12,0))
        for label, key, col in [("R","r","#f87171"),("G","g","#4ade80"),("B","b","#60a5fa")]:
            f = tk.Frame(rgb_row, bg=BG_CARD, padx=14, pady=6)
            f.pack(side="left", expand=True, fill="x", padx=(0,6))
            tk.Label(f, text=label, fg=col, bg=BG_CARD,
                     font=("Consolas", 9, "bold")).pack()
            lbl = tk.Label(f, text="255", fg=TEXT, bg=BG_CARD,
                           font=("Consolas", 13, "bold"))
            lbl.pack()
            _widgets[f"{key}_label"] = lbl

        right = tk.Frame(top_row, bg=BG)
        right.pack(side="left", padx=(24, 0), anchor="n", fill="both", expand=True)

        tk.Label(right, text="PREVIEW", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w")
        swatch = tk.Frame(right, bg=_hex(*_state["color"]), height=56, cursor="hand2")
        swatch.pack(fill="x", pady=(4, 16))
        swatch.pack_propagate(False)
        _widgets["swatch"] = swatch

        tk.Label(right, text="BRIGHTNESS", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w")
        bri_card = tk.Frame(right, bg=BG_CARD, padx=14, pady=12,
                            highlightthickness=1, highlightbackground=BORDER)
        bri_card.pack(fill="x", pady=(4, 16))

        bri_top = tk.Frame(bri_card, bg=BG_CARD)
        bri_top.pack(fill="x")
        bri_var = tk.IntVar(value=_state["brightness"])
        bri_lbl = tk.Label(bri_top, text=str(_state["brightness"]),
                           font=("Consolas", 20, "bold"), fg=ACCENT, bg=BG_CARD)
        bri_lbl.pack(side="left")
        tk.Label(bri_top, text=" / 255", font=("Segoe UI", 9),
                 fg=TEXT_DIM, bg=BG_CARD).pack(side="left", anchor="s", pady=(0,4))
        _widgets["bri_var"]   = bri_var
        _widgets["bri_label"] = bri_lbl

        tk.Scale(bri_card, variable=bri_var, from_=0, to=255,
                 orient="horizontal", length=200,
                 bg=BG_CARD, fg=TEXT, highlightthickness=0,
                 troughcolor="#2a2a3a", activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=lambda v: [
                     keyboard.set_brightness(int(float(v))),
                     bri_lbl.config(text=str(int(float(v)))),
                     _state.update({"brightness": int(float(v))}),
                 ]).pack(fill="x")

        tk.Label(right, text="QUICK COLORS", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w")
        grid = tk.Frame(right, bg=BG)
        grid.pack(anchor="w", pady=(4,0))

        QUICK = [
            "#ff2244","#ff8800","#ffee00","#00ff88",
            "#0088ff","#cc44ff","#ffffff","#ff44cc",
            "#00ffff","#ff6600","#44ffaa","#ff0088",
        ]
        for i, hx in enumerate(QUICK):
            r=int(hx[1:3],16); g=int(hx[3:5],16); b=int(hx[5:7],16)
            btn = tk.Frame(grid, bg=hx, width=30, height=30, cursor="hand2")
            btn.grid(row=i//4, column=i%4, padx=3, pady=3)
            btn.pack_propagate(False)
            btn.bind("<Button-1>", lambda e,r=r,g=g,b=b: self._apply_color(r,g,b))

        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(16, 0))
        kb_bar = tk.Frame(body, bg=BG, pady=16)
        kb_bar.pack(fill="x")
        tk.Label(kb_bar, text="", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0,8))
        self._kb_view = KeyboardView(kb_bar, scale=0.55)
        self._kb_view.pack(anchor="w")

    def _update_kb(self, r, g, b):
        if not hasattr(self, "_kb_view"): return
        last = getattr(self, "_kb_last_color", None)
        if last and abs(r-last[0])+abs(g-last[1])+abs(b-last[2]) < 8: return
        self._kb_last_color = (r,g,b)
        self._kb_view.set_color(r,g,b)

    def _on_wheel_color(self, r, g, b):
        _stop_all(); self._deactivate_all_effect_cards()
        _state["color"] = (r,g,b)
        keyboard.set_colour(r,g,b)
        self._sync_color_widgets(r,g,b)
        self._schedule_save()

    def _apply_color(self, r, g, b):
        _stop_all(); self._deactivate_all_effect_cards()
        _state["color"] = (r,g,b)
        keyboard.set_colour(r,g,b)
        self._sync_color_widgets(r,g,b)
        if hasattr(self,"_wheel"): self._wheel.set_color(r,g,b)
        self._schedule_save()

    def _sync_color_widgets(self, r, g, b):
        hx = _hex(r,g,b)
        if "swatch"  in _widgets: _widgets["swatch"].config(bg=hx)
        if "r_label" in _widgets:
            _widgets["r_label"].config(text=str(r))
            _widgets["g_label"].config(text=str(g))
            _widgets["b_label"].config(text=str(b))
        self._update_kb(r,g,b)

    # ── Effects Page ──────────────────────────────────────────────────────────

    def _build_effects_page(self, parent):
        self._page_header(parent, "Effects", "Animated lighting modes")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=32, pady=20)

        speed_row = tk.Frame(body, bg=BG)
        speed_row.pack(fill="x", pady=(0, 16))
        tk.Label(speed_row, text="SPEED", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(side="left", padx=(0,12))
        self._speed_var = tk.DoubleVar(value=2.0)
        self._speed_lbl = tk.Label(speed_row, text="2.0×",
                                    font=("Consolas", 10, "bold"),
                                    fg=ACCENT, bg=BG, width=5)
        self._speed_lbl.pack(side="right")
        tk.Scale(speed_row, variable=self._speed_var,
                 from_=0.1, to=3.0, resolution=0.05,
                 orient="horizontal",
                 bg=BG, fg=TEXT, highlightthickness=0,
                 troughcolor=BG_CARD, activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=self._on_speed_change).pack(side="left", fill="x", expand=True)

        self._effect_cards = {}

        EFFECTS = [
            ("screen_sync",    "Screen Sync",   "Samples dominant color from your screen",       "▶", "#34d399"),
            ("wave_rgb",       "RGB Wave",      "Full spectrum HSV cycle",                       "▶", ACCENT2),
            ("breathing",      "Breathing",     "Pulses in and out with your color",             "▶", "#a78bfa"),
            ("fire",           "Fire",          "Warm flickering flame effect",                  "▶", "#fb923c"),
            ("ocean",          "Ocean",         "Cool shifting blue and green tides",            "▶", ACCENT3),
            ("random_flash",   "Random Flash",  "Random vivid colors, fade in 2s, off 1s",      "▶", "#f9a8d4"),
            ("static",         "Static",        "Solid color, no animation",                    "▶", ACCENT),
        ]

        for key, name, desc, icon, color in EFFECTS:
            card = self._card(body)
            card.pack(fill="x", pady=4)
            inner = tk.Frame(card, bg=BG_CARD, padx=18, pady=12)
            inner.pack(fill="x")

            tk.Frame(inner, bg=color, width=3).pack(side="left", fill="y", padx=(0,14))

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=name, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")

            dot = tk.Label(inner, text=icon, font=("Segoe UI", 14),
                           fg=color, bg=BG_CARD)
            dot.pack(side="right")
            if key != (_state.get("active_effect") or "static"):
                dot.pack_forget()

            if key == "screen_sync":
                bar = tk.Frame(card, bg=BG_CARD, height=4)
                bar.pack(fill="x", padx=18, pady=(0,8))
                _widgets["screen_preview_bar"] = bar

            def _bind_card(widget, k, card):
                widget.bind("<Button-1>", lambda e, k=k: self._activate_effect(k))
                widget.bind("<Enter>", lambda e, c=card: c.config(highlightbackground=TEXT_DIM))
                widget.bind("<Leave>", lambda e, c=card, k=k: c.config(
                    highlightbackground=ACCENT if k==_state.get("active_effect") else BORDER))
                for child in widget.winfo_children():
                    _bind_card(child, k, card)

            _bind_card(card, key, card)
            self._effect_cards[key] = (card, inner, dot, color)

    def _deactivate_all_effect_cards(self):
        if not hasattr(self, "_effect_cards"): return
        for k, (card, inner, dot, color) in self._effect_cards.items():
            card.config(bg=BG_CARD, highlightbackground=BORDER)
            inner.config(bg=BG_CARD)
            dot.pack_forget()
            for w in inner.winfo_children():
                try: w.config(bg=BG_CARD)
                except: pass

    def _on_speed_change(self, val):
        speed = float(val)
        self._speed_lbl.config(text=f"{speed:.1f}×")
        t = _state.get("effect_thread")
        if t: t.speed = speed

    def _activate_effect(self, key):
        _stop_all()
        self._deactivate_all_effect_cards()
        _state["active_effect"] = key
        if hasattr(self, "_hotkeys"):
            self._hotkeys.set_effect_index(key)

        if hasattr(self, "_effect_cards") and key in self._effect_cards:
            card, inner, dot, color = self._effect_cards[key]
            card.config(bg=BG_CARD, highlightbackground=color)
            inner.config(bg=BG_CARD)
            dot.pack(side="right")

        if key == "static":
            keyboard.set_colour(*_state["color"])
            self._schedule_save()
            return

        if key == "screen_sync":
            t = ScreenSampler(self.root, self._on_screen_color)
            t.start()
            _state["screen_thread"] = t
        else:
            speed = self._speed_var.get() if hasattr(self,"_speed_var") else 2.0
            t = EffectThread(
                key, _state["color"], speed,
                lambda r,g,b: self._effect_callback(r,g,b))
            t.start(self.root)
            _state["effect_thread"] = t
        self._schedule_save()

    def _on_screen_color(self, r, g, b):
        _state["color"] = (r,g,b)
        r, g, b = self._apply_brightness(r, g, b)
        keyboard.set_colour(r,g,b)
        if "screen_preview_bar" in _widgets:
            _widgets["screen_preview_bar"].config(bg=_hex(*_state["color"]))
        self._sync_color_widgets(*_state["color"])

    def _effect_callback(self, r, g, b):
        _state["color"] = (r,g,b)
        r, g, b = self._apply_brightness(r, g, b)
        keyboard.set_colour(r,g,b)
        if "swatch" in _widgets: _widgets["swatch"].config(bg=_hex(*_state["color"]))
        self._update_kb(*_state["color"])

    def _apply_brightness(self, r, g, b):
        bri = _state.get("brightness", 255)
        f   = bri / 255.0
        return int(r * f), int(g * f), int(b * f)

    # ── Profiles Page ─────────────────────────────────────────────────────────

    def _build_profiles_page(self, parent):
        self._page_header(parent, "Profiles", "Save and load color configurations")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=32, pady=20)

        save_row = tk.Frame(body, bg=BG)
        save_row.pack(fill="x", pady=(0,16))

        self._profile_name = tk.Entry(
            save_row, bg=BG_CARD, fg=TEXT, insertbackground=TEXT,
            font=("Segoe UI", 10), bd=0, highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=ACCENT, width=22)
        self._profile_name.pack(side="left", ipady=8, padx=(0,10))
        self._profile_name.insert(0, "Profile name…")
        self._profile_name.bind("<FocusIn>",
            lambda e: self._profile_name.delete(0,"end")
            if self._profile_name.get()=="Profile name…" else None)

        save_btn = tk.Label(save_row, text="  Save  ",
                            font=("Segoe UI", 10, "bold"),
                            bg=ACCENT, fg="white", cursor="hand2",
                            padx=4, pady=8)
        save_btn.pack(side="left")
        save_btn.bind("<Button-1>", lambda e: self._save_profile())

        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(0,12))

        canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(body, orient="vertical", command=canvas.yview)
        self._profile_list = tk.Frame(canvas, bg=BG)
        self._profile_list.bind("<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=self._profile_list, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._refresh_profiles()

    def _save_profile(self):
        name = self._profile_name.get().strip()
        if not name or name == "Profile name…": return
        r,g,b = _state["color"]
        _state["profiles"][name] = {
            "color":      [r,g,b],
            "brightness": _widgets["bri_var"].get() if "bri_var" in _widgets else 200,
            "effect":     _state.get("active_effect"),
        }
        save_profiles(_state["profiles"])
        self._profile_name.delete(0,"end")
        self._refresh_profiles()

    def _refresh_profiles(self):
        for w in self._profile_list.winfo_children(): w.destroy()
        if not _state["profiles"]:
            tk.Label(self._profile_list, text="No profiles yet.",
                     font=("Segoe UI", 10), fg=TEXT_DIM, bg=BG).pack(pady=20)
            return
        for name, data in _state["profiles"].items():
            r,g,b = data.get("color",[255,255,255])
            card  = self._card(self._profile_list)
            card.pack(fill="x", pady=4)
            row = tk.Frame(card, bg=BG_CARD, padx=14, pady=10)
            row.pack(fill="x")
            tk.Frame(row, bg=_hex(r,g,b), width=28, height=28).pack(side="left",padx=(0,12))
            tk.Label(row, text=name, font=("Segoe UI", 11),
                     fg=TEXT, bg=BG_CARD).pack(side="left")
            del_btn = tk.Label(row, text="✕", font=("Segoe UI",10),
                               fg="#f87171", bg=BG_CARD, cursor="hand2", padx=8)
            del_btn.pack(side="right")
            del_btn.bind("<Button-1>", lambda e,n=name: self._delete_profile(n))
            load_btn = tk.Label(row, text="Load", font=("Segoe UI",9,"bold"),
                                fg=ACCENT, bg=BG_CARD, cursor="hand2", padx=10)
            load_btn.pack(side="right")
            load_btn.bind("<Button-1>", lambda e,d=data: self._load_profile(d))

    def _load_profile(self, data):
        r,g,b = data.get("color",[255,255,255])
        bri   = data.get("brightness", 200)
        effect= data.get("effect")
        if "bri_var" in _widgets: _widgets["bri_var"].set(bri)
        keyboard.set_brightness(bri)
        if effect and effect not in ("static",None):
            self._activate_effect(effect)
        else:
            self._apply_color(r,g,b)

    def _delete_profile(self, name):
        del _state["profiles"][name]
        save_profiles(_state["profiles"])
        self._refresh_profiles()

    # ── Power Page ────────────────────────────────────────────────────────────

    def _build_power_page(self, parent):
        self._page_header(parent, "Power Mode", "Controls Laptop performance")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=32, pady=20)

        MODES = [
            (keyboard.POWER_PERFORMANCE,   "Performance",  "Full CPU/GPU power",                  "#ffbc00"),
            (keyboard.POWER_ENTERTAINMENT, "Entertainment","Balanced for media and light gaming",  ACCENT),
            (keyboard.POWER_QUIET,         "Quiet",        "Low noise, reduced performance",       "#50f000"),
            (keyboard.POWER_SAVING,        "Power Saving", "Maximum battery life, minimal TDP",   "#d59674"),
        ]

        self._power_cards = {}
        for mode_id, label, desc, color in MODES:
            card = self._card(body)
            card.pack(fill="x", pady=5)
            inner = tk.Frame(card, bg=BG_CARD, padx=18, pady=14)
            inner.pack(fill="x")

            tk.Frame(inner, bg=color, width=4).pack(side="left", fill="y", padx=(0,16))

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 12, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")

            dot = tk.Label(inner, text="●", font=("Segoe UI", 16),
                           fg=color, bg=BG_CARD)
            dot.pack(side="right", padx=8)
            dot.pack_forget()

            self._power_cards[mode_id] = (card, dot, color)

            def _bind_power(widget, m, card):
                widget.bind("<Button-1>", lambda e, m=m: self._set_power_mode(m))
                for child in widget.winfo_children():
                    _bind_power(child, m, card)
            _bind_power(card, mode_id, card)

        try: self._set_power_mode(keyboard.get_power_mode(), write=False)
        except: pass

    def _set_power_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._power_cards.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(side="right", padx=8)
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()
        if write: keyboard.set_power_mode(mode_id)

    def _poll_power_mode(self):
        try:
            cur = keyboard.get_power_mode()
            self._set_power_mode(cur, write=False)
        except: pass
        self._power_poll = self.root.after(3000, self._poll_power_mode)

    # ── Fan Page ──────────────────────────────────────────────────────────────

    def _make_speedometer(self, parent, label, color, max_rpm):
        S = 180; CX = S//2; CY = S//2 + 10
        R_OUT = 78; R_IN = 55; R_NDL = 68; TICKS = 7
        START_ANG = 225; SWEEP = 270

        c = tk.Canvas(parent, width=S, height=S, bg=BG_CARD, highlightthickness=0)

        c.create_arc(CX-R_OUT, CY-R_OUT, CX+R_OUT, CY+R_OUT,
                     start=-45, extent=-SWEEP, outline=BORDER, width=2, style="arc")
        c.create_arc(CX-R_IN, CY-R_IN, CX+R_IN, CY+R_IN,
                     start=-45, extent=-SWEEP, outline="#1e1e2e", width=10, style="arc")

        for i in range(TICKS):
            frac  = i / (TICKS - 1)
            angle = math.radians(START_ANG - frac * SWEEP)
            r1, r2 = R_OUT - 2, R_OUT - 10
            x1 = CX + r1 * math.cos(angle); y1 = CY - r1 * math.sin(angle)
            x2 = CX + r2 * math.cos(angle); y2 = CY - r2 * math.sin(angle)
            c.create_line(x1, y1, x2, y2, fill=TEXT_DIM, width=1)
            if i % 2 == 0:
                lx = CX + (R_OUT-20) * math.cos(angle)
                ly = CY - (R_OUT-20) * math.sin(angle)
                c.create_text(lx, ly, text=f"{int(max_rpm*frac/1000)}k",
                              font=("Consolas", 6), fill=TEXT_DIM)

        HUB = 7
        c.create_oval(CX-HUB, CY-HUB, CX+HUB, CY+HUB,
                      fill="#2a2a3a", outline=color, width=2, tags="hub")
        c.create_text(CX, CY+R_OUT-4, text=label,
                      font=("Consolas", 8, "bold"), fill=TEXT_DIM)
        c.create_text(CX, CY+22, text="— RPM",
                      font=("Consolas", 11, "bold"), fill=TEXT, tags="rpm_text")

        def update(rpm):
            if rpm is None:
                c.itemconfig("rpm_text", text="— RPM")
                c.delete("arc_fill"); c.delete("needle")
                c.tag_raise("hub"); return

            rpm = max(0, rpm)
            nonlocal max_rpm
            if rpm > max_rpm:
                max_rpm = int(rpm * 1.2)
            frac  = rpm / max_rpm
            sweep = frac * SWEEP

            tip_color = "#4ade80" if frac < 0.5 else "#fb923c" if frac < 0.75 else "#f87171"

            c.delete("arc_fill")
            if sweep > 1:
                SEGMENTS = max(1, int(sweep))
                for i in range(SEGMENTS):
                    sf = i / SEGMENTS
                    seg_start = START_ANG - sf * sweep
                    seg_ext   = -(sweep / SEGMENTS + 0.5)
                    if sf < 0.5:
                        t = sf / 0.5
                        sr = int(74  + (251-74)*t)
                        sg = int(222 + (146-222)*t)
                        sb = int(128 + (0-128)*t)
                    else:
                        t = (sf-0.5) / 0.5
                        sr = int(251 + (248-251)*t)
                        sg = int(146 + (113-146)*t)
                        sb = int(0   + (113-0)*t)
                    c.create_arc(CX-R_IN, CY-R_IN, CX+R_IN, CY+R_IN,
                                 start=seg_start, extent=seg_ext,
                                 outline=f"#{sr:02x}{sg:02x}{sb:02x}",
                                 width=10, style="arc", tags="arc_fill")

            needle_angle = math.radians(START_ANG - frac * SWEEP)
            nx = CX + R_NDL * math.cos(needle_angle)
            ny = CY - R_NDL * math.sin(needle_angle)
            c.delete("needle")
            c.create_line(CX, CY, nx, ny, fill=tip_color, width=2, tags="needle")
            c.tag_raise("hub")
            c.itemconfig("rpm_text", text=f"{int(rpm)} RPM", fill=tip_color)

        c._update = update
        return c, update

    def _build_fan_page(self, parent):
        self._page_header(parent, "Fan & Thermals", "Power and Fans management")

        scroll_host = tk.Frame(parent, bg=BG)
        scroll_host.pack(fill="both", expand=True)
        canvas_s = tk.Canvas(scroll_host, bg=BG, highlightthickness=0)
        vsb = tk.Scrollbar(scroll_host, orient="vertical", command=canvas_s.yview)
        inner_scroll = tk.Frame(canvas_s, bg=BG)
        inner_scroll.bind("<Configure>",
            lambda e: canvas_s.configure(scrollregion=canvas_s.bbox("all")))
        canvas_s.create_window((0,0), window=inner_scroll, anchor="nw")
        canvas_s.configure(yscrollcommand=vsb.set)
        canvas_s.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        canvas_s.bind("<MouseWheel>",
            lambda e: canvas_s.yview_scroll(-1*(e.delta//120), "units"))

        body = tk.Frame(inner_scroll, bg=BG, padx=32, pady=20)
        body.pack(fill="both", expand=True)

        from monitor import get_cpu_name, get_gpu_name
        self._limits = load_limits()
        self._gauges = {}

        speedo_row = tk.Frame(body, bg=BG)
        speedo_row.pack(fill="x", pady=(0, 16))

        cpu_max_rpm = self._limits.get("CPU_FAN_rpm", 8000)
        gpu_max_rpm = self._limits.get("GPU_FAN_rpm", 8000)

        cpu_side = tk.Frame(speedo_row, bg=BG_CARD, padx=12, pady=12,
                            highlightthickness=1, highlightbackground=BORDER)
        cpu_side.pack(side="left", fill="both", expand=True, padx=(0, 8))
        tk.Label(cpu_side, text="CPU FAN", font=("Consolas", 8, "bold"),
                 fg="#fb923c", bg=BG_CARD).pack()
        cpu_speedo, _cpu_update = self._make_speedometer(
            cpu_side, get_cpu_name(), "#fb923c", cpu_max_rpm)
        cpu_speedo.pack(pady=4)

        gpu_side = tk.Frame(speedo_row, bg=BG_CARD, padx=12, pady=12,
                            highlightthickness=1, highlightbackground=BORDER)
        gpu_side.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tk.Label(gpu_side, text="GPU FAN", font=("Consolas", 8, "bold"),
                 fg=ACCENT3, bg=BG_CARD).pack()
        gpu_speedo, _gpu_update = self._make_speedometer(
            gpu_side, get_gpu_name(), ACCENT3, gpu_max_rpm)
        gpu_speedo.pack(pady=4)

        # FIX: keep the update callback on the canvas widget itself, not on
        # self._cpu_fan_update / self._gpu_fan_update.  Storing them on self
        # meant a second visit to the fan page would overwrite them while the
        # previous poll timer was still running and calling the old (now stale)
        # references pointing at destroyed canvas items.
        self._fan_canvas_cpu = cpu_speedo   # canvas carries ._update closure
        self._fan_canvas_gpu = gpu_speedo

        gauges_row = tk.Frame(body, bg=BG)
        gauges_row.pack(fill="x", pady=(0, 16))

        BAR_W = 160

        def gauge(parent, title, color, unit, max_val):
            row = tk.Frame(parent, bg=BG_CARD, pady=5)
            row.pack(fill="x")
            tk.Label(row, text=title, font=("Consolas", 8),
                     fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="w").pack(side="left", padx=(0,6))
            cv = tk.Canvas(row, width=BAR_W, height=8, bg="#1e1e2e", highlightthickness=0)
            cv.pack(side="left", padx=(0,8))
            bar = cv.create_rectangle(0, 0, 0, 8, fill=color, width=0)
            val = tk.Label(row, text="—", font=("Consolas", 9),
                           fg=TEXT_DIM, bg=BG_CARD, width=9, anchor="w")
            val.pack(side="left")
            return cv, bar, val, max_val, color, unit

        cpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12,
                           highlightthickness=1, highlightbackground=BORDER)
        cpu_col.pack(side="left", fill="both", expand=True, padx=(0, 8))
        tk.Label(cpu_col, text="CPU", font=("Segoe UI", 10, "bold"),
                 fg="#0071C5", bg=BG_CARD).pack(anchor="w", pady=(0, 4))
        self._gauges["cpu_usage"] = gauge(cpu_col, "Usage",  "#ffffff", "%",  100)
        self._gauges["cpu_temp"]  = gauge(cpu_col, "Temp",   "#f87171", "°C", self._limits.get("cpu_temp",  95))
        self._gauges["cpu_power"] = gauge(cpu_col, "Power",  "#ffffff", "W",  self._limits.get("cpu_power", 65))

        gpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12,
                           highlightthickness=1, highlightbackground=BORDER)
        gpu_col.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tk.Label(gpu_col, text="GPU", font=("Segoe UI", 10, "bold"),
                 fg=ACCENT3, bg=BG_CARD).pack(anchor="w", pady=(0, 4))
        self._gauges["gpu_usage"] = gauge(gpu_col, "Usage",  "#ffffff",  "%",  100)
        self._gauges["gpu_temp"]  = gauge(gpu_col, "Temp",   "#76B900",  "°C", self._limits.get("gpu_temp",  95))
        self._gauges["gpu_power"] = gauge(gpu_col, "Power",  "#ffffff",  "W",  self._limits.get("gpu_power", 100))

        tk.Label(body, text="FAN MODE", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0, 6))

        FAN_MODES = [
            (keyboard.FAN_AUTO, "Auto", "Automatic Fans Speed", "#247AFD"),
            (keyboard.FAN_MAX,  "Max",  "Maximum Fans Speed",   "#ff0f0f"),
        ]
        self._fan_cards = {}

        for mode_id, label, desc, color in FAN_MODES:
            card = self._card(body)
            card.pack(fill="x", pady=4)
            inner = tk.Frame(card, bg=BG_CARD, padx=18, pady=12)
            inner.pack(fill="x")
            tk.Frame(inner, bg=color, width=4).pack(side="left", fill="y", padx=(0, 14))
            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")
            dot = tk.Label(inner, text="●", font=("Segoe UI", 16),
                           fg=color, bg=BG_CARD)
            dot.pack(side="right", padx=8)
            dot.pack_forget()
            self._fan_cards[mode_id] = (card, dot, color)
            def _bind_fan(widget, m):
                widget.bind("<Button-1>", lambda e, m=m: self._set_fan_mode(m))
                for child in widget.winfo_children():
                    _bind_fan(child, m)
            _bind_fan(card, mode_id)

        try: self._set_fan_mode(keyboard.fan_get_mode(), write=False)
        except: self._set_fan_mode(keyboard.FAN_AUTO, write=False)

    def _set_fan_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._fan_cards.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(side="right", padx=8)
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()
        if write: keyboard.fan_set_mode(mode_id)

    def _update_gauge(self, key, value):
        BAR_W = 160
        if key not in self._gauges: return
        c, bar, val_lbl, max_val, color, unit = self._gauges[key]
        if value is None:
            val_lbl.config(text="—", fg=TEXT_DIM); c.coords(bar, 0, 0, 0, 8); return
        pct   = _clamp(value / max_val, 0, 1)
        bar_w = int(pct * BAR_W)
        fill  = "#f87171" if pct > 0.85 else "#fb923c" if pct > 0.6 else color
        c.coords(bar, 0, 0, bar_w, 8)
        c.itemconfig(bar, fill=fill)
        val_lbl.config(text=f"{int(value)}{unit}", fg=TEXT_DIM)

    def _poll_fan_status(self):
        # FIX: bail out immediately if the user has already navigated away.
        # The old code let the poll keep firing after _fan_poll was cancelled
        # in _show_page, because after_cancel only stops the *next* scheduled
        # call — a callback already mid-execution still completes and
        # reschedules itself, keeping the poll alive indefinitely and calling
        # _apply_poll against canvas objects that may have been destroyed.
        if self._active_page != "fan":
            return

        if not hasattr(self, "_fan_executor"):
            import concurrent.futures
            self._fan_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            self._fan_sys_result = None

        r = {}

        try:
            s = keyboard.fan_get_status()
            r["CPU_FAN_rpm"] = s.get("CPU_FAN_rpm")
            r["GPU_FAN_rpm"] = s.get("GPU_FAN_rpm")
            r["cpu_temp"]    = s.get("cpu_temp")
            r["gpu_temp"]    = s.get("gpu_temp")
        except Exception:
            pass

        # Snapshot + clear in two steps is fine under the GIL for a plain
        # attribute — no lock needed, but we snapshot first so the thread
        # can immediately write a fresh result without being blocked.
        sys_r = self._fan_sys_result
        self._fan_sys_result = None
        if sys_r is not None:
            r.update(sys_r)
            if r.get("gpu_temp") in (None, 0) and sys_r.get("gpu_temp"):
                r["gpu_temp"] = sys_r["gpu_temp"]

        self._apply_poll(r)

        def _sys_fetch():
            out = {}
            try: out["cpu_usage"] = get_cpu_usage()
            except: pass
            try:
                g = get_gpu_stats()
                out["gpu_usage"] = g.get("usage")
                out["gpu_power"] = g.get("power")
                out["gpu_temp"]  = g.get("temp")
            except: pass
            self._fan_sys_result = out

        self._fan_executor.submit(_sys_fetch)
        self._fan_poll = self.root.after(750, self._poll_fan_status)

    def _apply_poll(self, r):
        # FIX: call the update closure via the canvas stored on self, and
        # wrap every call individually so one dead widget can't abort the rest.
        try:
            if hasattr(self, "_fan_canvas_cpu"):
                self._fan_canvas_cpu._update(r.get("CPU_FAN_rpm"))
        except Exception:
            pass
        try:
            if hasattr(self, "_fan_canvas_gpu"):
                self._fan_canvas_gpu._update(r.get("GPU_FAN_rpm"))
        except Exception:
            pass
        for k in ("cpu_temp", "cpu_usage", "gpu_usage", "gpu_temp", "gpu_power"):
            try:
                self._update_gauge(k, r.get(k))
            except Exception:
                pass
        try:
            self._update_gauge("cpu_power", None)
        except Exception:
            pass

    # ── Settings Page ─────────────────────────────────────────────────────────

    def _build_settings_page(self, parent):
        self._page_header(parent, "Settings", "")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=32, pady=20)

        def toggle_row(label, desc, initial, on_toggle):
            card = self._card(body)
            card.pack(fill="x", pady=5)
            inner = tk.Frame(card, bg=BG_CARD, padx=18, pady=12)
            inner.pack(fill="x")
            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")
            var = tk.BooleanVar(value=initial)
            def _upd():
                btn.config(text=" ON " if var.get() else " OFF",
                           bg=ACCENT if var.get() else BG_PANEL,
                           fg="white" if var.get() else TEXT_DIM)
            def _tog():
                var.set(not var.get()); _upd(); on_toggle(var.get())
            btn = tk.Label(inner, font=("Consolas", 9, "bold"),
                           padx=6, pady=4, cursor="hand2")
            btn.pack(side="right")
            _upd()
            btn.bind("<Button-1>", lambda e: _tog())
            return var

        tk.Label(body, text="KEYBOARD", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0,6))

        toggle_row("Boot Effect", "Show RGB animation on laptop startup",
                   True, lambda on: keyboard.override_boot_effect(not on))

        timer_card = self._card(body)
        timer_card.pack(fill="x", pady=5)
        timer_inner = tk.Frame(timer_card, bg=BG_CARD, padx=18, pady=12)
        timer_inner.pack(fill="x")
        txt = tk.Frame(timer_inner, bg=BG_CARD)
        txt.pack(side="left", fill="both", expand=True)
        tk.Label(txt, text="Sleep Timer", font=("Segoe UI",11,"bold"),
                 fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
        tk.Label(txt, text="0 = never",
                 font=("Segoe UI",9), fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")
        timer_right = tk.Frame(timer_inner, bg=BG_CARD)
        timer_right.pack(side="right")
        self._timer_var = tk.IntVar(value=0)
        self._timer_lbl = tk.Label(timer_right, text="Off",
                                    font=("Consolas",11,"bold"), fg=TEXT_DIM, bg=BG_CARD, width=6)
        self._timer_lbl.pack()
        def _on_timer(val):
            v = int(float(val))
            if v == 0:
                self._timer_lbl.config(text="Off", fg=TEXT_DIM)
                keyboard.turn_sleep_timer_off()
            else:
                self._timer_lbl.config(text=f"{v}s", fg=ACCENT)
                keyboard.set_sleep_timer(v)
        tk.Scale(timer_right, variable=self._timer_var, from_=0, to=600, resolution=10,
                 orient="horizontal", length=160, bg=BG_CARD, fg=TEXT,
                 highlightthickness=0, troughcolor=BG_PANEL, activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False, command=_on_timer).pack()
        tk.Label(timer_right, text="0              10min",
                 font=("Consolas",7), fg=TEXT_DIM, bg=BG_CARD).pack()

        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(14,10))
        tk.Label(body, text="UPDATES", font=("Consolas",8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0,6))

        update_card = self._card(body)
        update_card.pack(fill="x", pady=5)
        update_inner = tk.Frame(update_card, bg=BG_CARD, padx=18, pady=12)
        update_inner.pack(fill="x")
        update_txt = tk.Frame(update_inner, bg=BG_CARD)
        update_txt.pack(side="left", fill="both", expand=True)
        tk.Label(update_txt, text="Check for Updates", font=("Segoe UI",11,"bold"),
                 fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
        self._update_status_lbl = tk.Label(update_txt, text=self._get_update_status(),
                 font=("Segoe UI",9), fg=TEXT_DIM, bg=BG_CARD, anchor="w")
        self._update_status_lbl.pack(fill="x")
        check_btn = tk.Label(update_inner, text="  Check  ",
                             font=("Consolas", 9, "bold"),
                             bg=ACCENT, fg="white", cursor="hand2", padx=4, pady=4)
        check_btn.pack(side="right")
        check_btn.bind("<Button-1>", lambda e: self._manual_update_check())

        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(14,10))
        tk.Label(body, text="INPUT", font=("Consolas",8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0,6))

        toggle_row("Touchpad", "Toggle touchpad on/off",
                   True, self._toggle_touchpad)

    def _toggle_touchpad(self, enable):
        try:
            u32 = ctypes.WinDLL("user32.dll")
            for vk in (17,91,135): u32.keybd_event(vk, 0, 0, 0)
            for vk in (17,91,135): u32.keybd_event(vk, 0, 2, 0)
        except Exception as e:
            print(f"[ERR] Touchpad: {e}")

    # ── Hotkeys & Save ────────────────────────────────────────────────────────

    def _bind_shortcuts(self):
        from hotkeys import HotkeyManager
        self._hotkeys = HotkeyManager(
            on_effect=      lambda e: self.root.after(0, lambda e=e: self._activate_effect(e)),
            on_brightness=  lambda d: self.root.after(0, lambda d=d: self._brightness_delta(d)),
            on_tray_toggle= lambda:   self.root.after(0, self._toggle_window),
        )
        self._hotkeys.start()

    def _get_update_status(self) -> str:
        try:
            from updater import get_last_check, LOCAL_VERSION
            last = get_last_check()
            if last is None:
                return f"v{LOCAL_VERSION} — never checked"
            return f"v{LOCAL_VERSION} — last checked {last.strftime('%Y-%m-%d')}"
        except Exception:
            return "Update info unavailable"

    def _manual_update_check(self):
        if hasattr(self, "_update_status_lbl"):
            self._update_status_lbl.config(text="Checking…")
        try:
            from updater import check_for_updates, prompt_and_update
            check_for_updates(
                on_update_available=lambda v: prompt_and_update(self.root, v),
                force=True
            )
            self.root.after(3000, lambda: self._update_status_lbl.config(
                text=self._get_update_status()) if hasattr(self, "_update_status_lbl") else None)
        except Exception as e:
            print(f"[UPDATE] Manual check failed: {e}")
            if hasattr(self, "_update_status_lbl"):
                self._update_status_lbl.config(text=f"Error: {e}")

    def _toggle_window(self):
        if self.root.winfo_viewable():
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()

    def _brightness_delta(self, delta):
        cur = _widgets["bri_var"].get() if "bri_var" in _widgets else _state["brightness"]
        new = _clamp(cur+delta, 0, 255)
        _state["brightness"] = new
        if "bri_var"   in _widgets: _widgets["bri_var"].set(new)
        if "bri_label" in _widgets: _widgets["bri_label"].config(text=str(new))
        keyboard.set_brightness(new)

    def _schedule_save(self):
        if self._save_timer: self.root.after_cancel(self._save_timer)
        self._save_timer = self.root.after(3000, self._do_save)

    def _do_save(self):
        r,g,b = _state["color"]
        bri   = _widgets["bri_var"].get() if "bri_var" in _widgets else _state["brightness"]
        save_last_state(r, g, b, bri, _state.get("active_effect","static"))

    def on_close(self):
        _stop_all()
        if hasattr(self, "_hotkeys"): self._hotkeys.stop()
        self.root.destroy()