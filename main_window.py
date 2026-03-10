"""
main_window.py
--------------
Full tkinter UI for KeyLight keyboard RGB controller.
- HSV color wheel palette (no OS dialog)
- Alt+key global shortcuts
- Screen Sync as an effect
"""

import tkinter as tk
from tkinter import ttk
import math

from dll_bridge import keyboard
from threads    import EffectThread, ScreenSamplerThread
from profiles   import load_profiles, save_profiles

# ── Colors ────────────────────────────────────────────────────────────────────

BG        = "#0d0812"
BG_PANEL  = "#100c1a"
BG_CARD   = "#140e20"
ACCENT    = "#ff4488"
ACCENT2   = "#b050ff"
TEXT      = "#e0d0e8"
TEXT_DIM  = "#7a6a8a"
BORDER    = "#1e1630"

# ── State ─────────────────────────────────────────────────────────────────────

_state = {
    "color":         (255, 60, 120),
    "brightness":    200,
    "effect_thread": None,
    "screen_thread": None,
    "active_effect": None,
}

_widgets = {}


def _hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"


def _hsv_to_rgb(h, s, v):
    """h: 0-360, s: 0-1, v: 0-1 → r,g,b: 0-255"""
    h = h % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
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
    elif cmax == r: h = (60 * ((g-b)/diff) % 360)
    elif cmax == g: h = (60 * ((b-r)/diff) + 120)
    else:           h = (60 * ((r-g)/diff) + 240)
    s = 0 if cmax == 0 else diff/cmax
    return h, s, cmax


def _stop_effects():
    t = _state["effect_thread"]
    if t: t.stop()
    _state["effect_thread"] = None


def _stop_screen():
    t = _state["screen_thread"]
    if t: t.stop()
    _state["screen_thread"] = None


def _stop_all():
    _stop_effects()
    _stop_screen()
    _state["active_effect"] = None


# ── HSV Color Wheel Widget ────────────────────────────────────────────────────

class ColorWheel(tk.Canvas):
    """
    Draws a circular HSV hue/saturation wheel + a vertical value (brightness) bar.
    Calls on_color(r, g, b) whenever the user picks a color.
    """
    SIZE   = 200   # wheel diameter
    BAR_W  = 22    # value bar width
    PAD    = 8     # gap between wheel and bar

    def __init__(self, parent, on_color, **kw):
        total_w = self.SIZE + self.PAD + self.BAR_W + 4
        super().__init__(parent, width=total_w, height=self.SIZE,
                         bg=BG_PANEL, highlightthickness=0, **kw)
        self.on_color  = on_color
        self._hue      = 0.0
        self._sat      = 1.0
        self._val      = 1.0
        self._img      = None
        self._bar_img  = None
        self._cx       = self.SIZE // 2
        self._cy       = self.SIZE // 2
        self._r        = self.SIZE // 2 - 2

        self._draw_wheel()
        self._draw_bar()
        self._draw_cursors()

        self.bind("<ButtonPress-1>",   self._on_press)
        self.bind("<B1-Motion>",       self._on_drag)

    def _draw_wheel(self):
        import tkinter as tk
        size = self.SIZE
        img  = tk.PhotoImage(width=size, height=size)
        cx = cy = size // 2
        r  = size // 2 - 2
        # Build pixel data row by row
        rows = []
        for y in range(size):
            row = []
            for x in range(size):
                dx = x - cx; dy = y - cy
                dist = math.hypot(dx, dy)
                if dist <= r:
                    hue = (math.degrees(math.atan2(-dy, dx)) + 360) % 360
                    sat = dist / r
                    rv, gv, bv = _hsv_to_rgb(hue, sat, self._val)
                    row.append(f"#{rv:02x}{gv:02x}{bv:02x}")
                else:
                    row.append(BG_PANEL)
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        self._img = img
        self.create_image(0, 0, anchor="nw", image=img, tags="wheel")

    def _draw_bar(self):
        size  = self.SIZE
        bx    = self.SIZE + self.PAD
        bw    = self.BAR_W
        img   = tk.PhotoImage(width=bw, height=size)
        rows  = []
        for y in range(size):
            v   = 1.0 - y / (size - 1)
            rv, gv, bv = _hsv_to_rgb(self._hue, self._sat, v)
            row = [f"#{rv:02x}{gv:02x}{bv:02x}"] * bw
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        self._bar_img = img
        self.create_image(bx, 0, anchor="nw", image=img, tags="bar")

    def _draw_cursors(self):
        self.delete("cursor")
        # Wheel cursor
        angle = math.radians(self._hue)
        dist  = self._sat * self._r
        cx    = self._cx + dist * math.cos(angle)
        cy    = self._cy - dist * math.sin(angle)
        self.create_oval(cx-6, cy-6, cx+6, cy+6,
                         outline="white", width=2, tags="cursor")
        # Bar cursor
        bx  = self.SIZE + self.PAD
        by  = int((1 - self._val) * (self.SIZE - 1))
        self.create_rectangle(bx-2, by-4, bx+self.BAR_W+2, by+4,
                              outline="white", width=2, tags="cursor")

    def _on_press(self, e):
        self._pick(e.x, e.y)

    def _on_drag(self, e):
        self._pick(e.x, e.y)

    def _pick(self, x, y):
        bx = self.SIZE + self.PAD
        if x >= bx:
            # Value bar
            self._val = max(0.0, min(1.0, 1.0 - y / (self.SIZE - 1)))
            self._draw_wheel()
            self._draw_bar()
        else:
            # Wheel
            dx = x - self._cx; dy = y - self._cy
            dist = math.hypot(dx, dy)
            if dist <= self._r + 8:
                self._hue = (math.degrees(math.atan2(-dy, dx)) + 360) % 360
                self._sat = min(1.0, dist / self._r)
                self._draw_bar()
        self._draw_cursors()
        r, g, b = _hsv_to_rgb(self._hue, self._sat, self._val)
        self.on_color(r, g, b)

    def set_color(self, r, g, b):
        h, s, v = _rgb_to_hsv(r, g, b)
        self._hue = h; self._sat = s; self._val = v
        self._draw_wheel()
        self._draw_bar()
        self._draw_cursors()


# ── Main Window ───────────────────────────────────────────────────────────────

class MainWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        _state["profiles"] = load_profiles()

        root.title("KeyLight — Keyboard RGB")
        root.geometry("720x580")
        root.minsize(700, 520)
        root.configure(bg=BG)

        self._build_ui()
        self._bind_shortcuts()
        self._apply_color_full(*_state["color"])

    # ── Shortcuts ─────────────────────────────────────────────────────────────

    def _bind_shortcuts(self):
        from hotkeys import HotkeyManager
        self._hotkeys = HotkeyManager(
            on_effect=     lambda e: self.root.after(0, lambda e=e: self._activate_effect(e)),
            on_brightness= lambda d: self.root.after(0, lambda d=d: self._brightness_delta(d)),
        )
        self._hotkeys.start()

    def _brightness_delta(self, delta):
        cur = _widgets["bri_var"].get() if "bri_var" in _widgets else _state["brightness"]
        new = max(0, min(255, cur + delta))
        _state["brightness"] = new
        if "bri_var" in _widgets:
            _widgets["bri_var"].set(new)
            if "bri_label" in _widgets:
                _widgets["bri_label"].config(text=str(new))
        keyboard.set_brightness(new)

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook",     background=BG,      borderwidth=0)
        style.configure("TNotebook.Tab", background=BG_CARD, foreground=TEXT_DIM,
                        padding=[16, 8], font=("Segoe UI", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", ACCENT)],
                  foreground=[("selected", "white")])

        # Header
        header = tk.Frame(self.root, bg=BG, pady=12)
        header.pack(fill="x", padx=20)
        tk.Label(header, text="KEY",   font=("Segoe UI", 22, "bold"), fg=ACCENT,  bg=BG).pack(side="left")
        tk.Label(header, text="LIGHT", font=("Segoe UI", 22, "bold"), fg=ACCENT2, bg=BG).pack(side="left")
        tk.Label(header, text="  Keyboard RGB Controller",
                 font=("Segoe UI", 11), fg=TEXT_DIM, bg=BG).pack(side="left")
        if not keyboard.available:
            tk.Label(header, text="  [DEMO MODE]",
                     font=("Segoe UI", 10), fg="#ff8800", bg=BG).pack(side="left")

        # Shortcut hint
        hint = tk.Label(self.root,
            text="Ctrl+Shift+S=ScreenSync  B=Breathing  W=Wave  F=Fire  O=Ocean  X=Static  U/D=Brightness",
            font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG)
        hint.pack(fill="x", padx=20, pady=(0,2))

        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True)

        color_tab    = tk.Frame(nb, bg=BG_PANEL)
        effects_tab  = tk.Frame(nb, bg=BG_PANEL)
        profiles_tab = tk.Frame(nb, bg=BG_PANEL)

        nb.add(color_tab,    text="  Color  ")
        nb.add(effects_tab,  text="  Effects  ")
        nb.add(profiles_tab, text="  Profiles  ")

        self._build_color_tab(color_tab)
        self._build_effects_tab(effects_tab)
        self._build_profiles_tab(profiles_tab)

    # ── Color Tab ─────────────────────────────────────────────────────────────

    def _build_color_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=16)

        left = tk.Frame(outer, bg=BG_PANEL)
        left.pack(side="left", fill="both", expand=True)

        right = tk.Frame(outer, bg=BG_PANEL)
        right.pack(side="left", padx=(20,0), anchor="n")

        # ── Color Wheel ──
        tk.Label(left, text="Color Palette", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0,6))

        self._wheel = ColorWheel(left, on_color=self._on_wheel_color)
        self._wheel.pack(anchor="w")

        # ── Swatch ──
        tk.Label(left, text="Current", font=("Segoe UI", 9),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(10,2))
        swatch = tk.Frame(left, bg=_hex(*_state["color"]), height=28, cursor="hand2")
        swatch.pack(fill="x", pady=(0,10))
        swatch.pack_propagate(False)
        _widgets["swatch"] = swatch

        # ── RGB readout ──
        rgb_row = tk.Frame(left, bg=BG_PANEL)
        rgb_row.pack(fill="x", pady=(0,8))
        for label, key, col in [("R", "r", "#ff4466"), ("G", "g", "#44ff88"), ("B", "b", "#4488ff")]:
            f = tk.Frame(rgb_row, bg=BG_PANEL)
            f.pack(side="left", expand=True)
            tk.Label(f, text=label, fg=col, bg=BG_PANEL,
                     font=("Segoe UI", 9, "bold")).pack()
            lbl = tk.Label(f, text="255", fg=TEXT, bg=BG_PANEL, font=("Segoe UI", 10))
            lbl.pack()
            _widgets[f"{key}_label"] = lbl

        # ── Brightness (right panel) ──
        tk.Label(right, text="Brightness", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0,4))
        bri_var = tk.IntVar(value=_state["brightness"])
        _widgets["bri_var"] = bri_var
        bri_lbl = tk.Label(right, text=str(_state["brightness"]),
                           font=("Segoe UI", 10), fg=TEXT, bg=BG_PANEL)
        bri_lbl.pack()
        _widgets["bri_label"] = bri_lbl
        tk.Scale(right, variable=bri_var, from_=255, to=0,
                 orient="vertical", length=160,
                 bg=BG_PANEL, fg=TEXT, highlightthickness=0,
                 troughcolor=BG_CARD, activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=lambda v: [
                     keyboard.set_brightness(int(float(v))),
                     bri_lbl.config(text=str(int(float(v)))),
                 ]).pack()

        # ── Quick Colors ──
        tk.Frame(right, bg=BORDER, height=1).pack(fill="x", pady=10)
        tk.Label(right, text="Quick", font=("Segoe UI", 9),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(pady=(0,4))

        QUICK = [
            "#ff2244","#ff8800","#ffee00",
            "#00ff88","#0088ff","#cc44ff",
            "#ffffff","#ff44cc","#00ffff",
        ]
        for i, hx in enumerate(QUICK):
            r = int(hx[1:3],16); g = int(hx[3:5],16); b = int(hx[5:7],16)
            btn = tk.Frame(right, bg=hx, width=28, height=28, cursor="hand2")
            btn.pack(pady=2)
            btn.pack_propagate(False)
            btn.bind("<Button-1>", lambda e,r=r,g=g,b=b: self._apply_color_full(r,g,b))

    def _on_wheel_color(self, r, g, b):
        _stop_all()
        self._deactivate_all_cards()
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        hex_col = _hex(r, g, b)
        if "swatch" in _widgets:
            _widgets["swatch"].config(bg=hex_col)
        if "r_label" in _widgets:
            _widgets["r_label"].config(text=str(r))
            _widgets["g_label"].config(text=str(g))
            _widgets["b_label"].config(text=str(b))

    def _apply_color_full(self, r, g, b):
        _stop_all()
        self._deactivate_all_cards()
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        hex_col = _hex(r, g, b)
        if "swatch"  in _widgets: _widgets["swatch"].config(bg=hex_col)
        if "r_label" in _widgets:
            _widgets["r_label"].config(text=str(r))
            _widgets["g_label"].config(text=str(g))
            _widgets["b_label"].config(text=str(b))
        if hasattr(self, "_wheel"):
            self._wheel.set_color(r, g, b)

    # ── Effects Tab ───────────────────────────────────────────────────────────

    def _build_effects_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        tk.Label(outer, text="Effects", font=("Segoe UI", 16, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0,16))

        EFFECTS = [
            ("Screen Sync", "screen_sync", "Dominant color from center of screen  [Ctrl+Shift+S]", True),
            ("Breathing",   "breathing",   "Pulses with your chosen color  [Ctrl+Shift+B]",         False),
            ("RGB Wave",    "wave_rgb",    "Full spectrum cycle  [Ctrl+Shift+W]",                    False),
            ("Fire",        "fire",        "Warm flickering flame  [Ctrl+Shift+F]",                  False),
            ("Ocean",       "ocean",       "Cool shifting tides  [Ctrl+Shift+O]",                    False),
            ("Static",      "static",      "Solid color, no animation  [Ctrl+Shift+X]",              False),
        ]

        self._effect_btns = {}

        # Speed slider (only shown for effects that need it)
        speed_frame = tk.Frame(outer, bg=BG_PANEL)
        speed_frame.pack(fill="x", pady=(0, 12))
        tk.Label(speed_frame, text="Effect Speed", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(side="left", padx=(0, 10))
        self._speed_var = tk.DoubleVar(value=1.0)
        tk.Scale(speed_frame, variable=self._speed_var,
                 from_=0.1, to=3.0, resolution=0.05,
                 orient="horizontal", length=200,
                 bg=BG_PANEL, fg=TEXT, highlightthickness=0,
                 troughcolor=BG_CARD, activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=self._on_speed_change).pack(side="left")
        self._speed_label = tk.Label(speed_frame, text="1.0x",
                                      font=("Segoe UI", 9), fg=TEXT, bg=BG_PANEL, width=5)
        self._speed_label.pack(side="left", padx=(6, 0))
        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))

        for name, key, desc, is_sync in EFFECTS:
            card = tk.Frame(outer, bg=BG_CARD, cursor="hand2",
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=4)

            inner = tk.Frame(card, bg=BG_CARD, pady=10, padx=14)
            inner.pack(fill="x")

            tk.Label(inner, text=name, font=("Segoe UI", 12, "bold"),
                     fg=TEXT, bg=BG_CARD).pack(side="left")
            tk.Label(inner, text=f"  {desc}", font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD).pack(side="left")

            dot = tk.Label(inner, text="●", fg=ACCENT, bg=BG_CARD, font=("Segoe UI", 14))
            dot.pack(side="right")
            dot.pack_forget()

            if is_sync:
                preview = tk.Frame(card, bg=BG_CARD, height=6)
                preview.pack(fill="x", padx=14, pady=(0,8))
                _widgets["screen_preview_bar"]   = preview
                _widgets["screen_preview_label"] = tk.Label(
                    inner, text="", font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG_CARD)
                _widgets["screen_preview_label"].pack(side="right", padx=(0,8))

            for w in [card, inner] + list(inner.winfo_children()):
                w.bind("<Button-1>", lambda e, k=key: self._activate_effect(k))

            self._effect_btns[key] = (card, inner, dot)

    def _deactivate_all_cards(self):
        if not hasattr(self, "_effect_btns"): return
        for k, (card, inner, dot) in self._effect_btns.items():
            card.config(highlightbackground=BORDER)
            inner.config(bg=BG_CARD)
            for w in inner.winfo_children():
                try: w.config(bg=BG_CARD)
                except: pass
            dot.pack_forget()
            if k == "screen_sync" and "screen_preview_bar" in _widgets:
                _widgets["screen_preview_bar"].config(bg=BG_CARD)

    def _on_speed_change(self, val):
        speed = float(val)
        self._speed_label.config(text=f"{speed:.1f}x")
        # Live-update running effect speed
        t = _state.get("effect_thread")
        if t:
            t.speed = speed

    def _activate_effect(self, key):
        _stop_all()
        self._deactivate_all_cards()
        _state["active_effect"] = key

        if key == "static":
            return

        card, inner, dot = self._effect_btns[key]
        card.config(highlightbackground=ACCENT)
        inner.config(bg="#1e0e18")
        for w in inner.winfo_children():
            try: w.config(bg="#1e0e18")
            except: pass
        dot.config(bg="#1e0e18")
        dot.pack(side="right")

        if key == "screen_sync":
            t = ScreenSamplerThread(
                lambda r,g,b: self.root.after(0, lambda r=r,g=g,b=b: self._on_screen_color(r,g,b)))
            t.start()
            _state["screen_thread"] = t
        else:
            speed = self._speed_var.get() if hasattr(self, "_speed_var") else 1.0
            t = EffectThread(
                key, _state["color"], speed,
                lambda r,g,b: self.root.after(0, lambda r=r,g=g,b=b: self._effect_callback(r,g,b)))
            t.start()
            _state["effect_thread"] = t

    def _on_screen_color(self, r, g, b):
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        hex_col = _hex(r, g, b)
        if "swatch"              in _widgets: _widgets["swatch"].config(bg=hex_col)
        if "screen_preview_bar"  in _widgets: _widgets["screen_preview_bar"].config(bg=hex_col)
        if "screen_preview_label"in _widgets: _widgets["screen_preview_label"].config(text=f"rgb({r},{g},{b})")
        if "r_label"             in _widgets:
            _widgets["r_label"].config(text=str(r))
            _widgets["g_label"].config(text=str(g))
            _widgets["b_label"].config(text=str(b))

    def _effect_callback(self, r, g, b):
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        if "swatch" in _widgets: _widgets["swatch"].config(bg=_hex(r,g,b))

    # ── Profiles Tab ──────────────────────────────────────────────────────────

    def _build_profiles_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        tk.Label(outer, text="Profiles", font=("Segoe UI", 16, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0,16))

        save_row = tk.Frame(outer, bg=BG_PANEL)
        save_row.pack(fill="x", pady=(0,12))
        self._profile_name = tk.Entry(save_row, bg=BG_CARD, fg=TEXT,
                                       insertbackground=TEXT, font=("Segoe UI", 10),
                                       bd=0, highlightthickness=1,
                                       highlightbackground=BORDER,
                                       highlightcolor=ACCENT, width=24)
        self._profile_name.pack(side="left", ipady=6, padx=(0,10))
        self._profile_name.insert(0, "Profile name...")
        self._profile_name.bind("<FocusIn>",
            lambda e: self._profile_name.delete(0,"end")
            if self._profile_name.get() == "Profile name..." else None)

        tk.Button(save_row, text="+ Save",
                  font=("Segoe UI", 10, "bold"), bg="#880044", fg="white",
                  activebackground=ACCENT, bd=0, padx=14, pady=6, cursor="hand2",
                  command=self._save_profile).pack(side="left")

        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(0,12))

        canvas = tk.Canvas(outer, bg=BG_PANEL, highlightthickness=0)
        scrollbar = tk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        self._profile_list = tk.Frame(canvas, bg=BG_PANEL)
        self._profile_list.bind("<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=self._profile_list, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._refresh_profiles()

    def _save_profile(self):
        name = self._profile_name.get().strip()
        if not name or name == "Profile name...": return
        r, g, b = _state["color"]
        _state["profiles"][name] = {
            "color":      [r, g, b],
            "brightness": _widgets["bri_var"].get() if "bri_var" in _widgets else 200,
            "effect":     _state.get("active_effect"),
        }
        save_profiles(_state["profiles"])
        self._profile_name.delete(0,"end")
        self._refresh_profiles()

    def _refresh_profiles(self):
        for w in self._profile_list.winfo_children(): w.destroy()
        if not _state["profiles"]:
            tk.Label(self._profile_list, text="No profiles saved yet.",
                     font=("Segoe UI", 10), fg=TEXT_DIM, bg=BG_PANEL).pack(pady=10)
            return
        for name, data in _state["profiles"].items():
            r, g, b = data.get("color", [255,255,255])
            card = tk.Frame(self._profile_list, bg=BG_CARD,
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=4)
            row = tk.Frame(card, bg=BG_CARD, pady=8, padx=10)
            row.pack(fill="x")
            tk.Frame(row, bg=_hex(r,g,b), width=24, height=24).pack(side="left", padx=(0,10))
            tk.Label(row, text=name, font=("Segoe UI", 11), fg=TEXT, bg=BG_CARD).pack(side="left")
            tk.Button(row, text="X", font=("Segoe UI", 9), bg="#2a0a0a", fg="#ff4444",
                      bd=0, padx=8, pady=3, cursor="hand2",
                      command=lambda n=name: self._delete_profile(n)).pack(side="right", padx=(4,0))
            tk.Button(row, text="Load", font=("Segoe UI", 9), bg=BG_PANEL, fg=TEXT,
                      bd=0, padx=10, pady=3, cursor="hand2",
                      command=lambda d=data: self._load_profile(d)).pack(side="right")

    def _load_profile(self, data):
        r, g, b = data.get("color", [255,255,255])
        bri     = data.get("brightness", 200)
        effect  = data.get("effect")
        if "bri_var" in _widgets: _widgets["bri_var"].set(bri)
        keyboard.set_brightness(bri)
        if effect and effect not in ("static", None):
            self._activate_effect(effect)
        else:
            self._apply_color_full(r, g, b)

    def _delete_profile(self, name):
        del _state["profiles"][name]
        save_profiles(_state["profiles"])
        self._refresh_profiles()

    def on_close(self):
        _stop_all()
        if hasattr(self, "_hotkeys"):
            self._hotkeys.stop()
        self.root.destroy()
