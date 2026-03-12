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
import ctypes
import math

from dll_bridge    import keyboard
import dll_bridge as _dll_bridge
from threads       import EffectThread, ScreenSampler
from profiles      import load_profiles, save_profiles, load_last_state, save_last_state, load_limits, save_limits
from keyboard_view import KeyboardView
from monitor       import get_cpu_usage, get_gpu_stats, nvml_available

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
    The wheel image is cached per brightness-value so dragging hue/sat
    only moves the cursor — no pixel recomputation.
    """
    SIZE   = 200
    BAR_W  = 22
    PAD    = 8

    def __init__(self, parent, on_color, **kw):
        total_w = self.SIZE + self.PAD + self.BAR_W + 4
        super().__init__(parent, width=total_w, height=self.SIZE,
                         bg=BG_PANEL, highlightthickness=0, **kw)
        self.on_color   = on_color
        self._hue       = 0.0
        self._sat       = 1.0
        self._val       = 1.0
        self._img       = None
        self._bar_img   = None
        self._wheel_val = None   # val used for cached wheel image
        self._cx        = self.SIZE // 2
        self._cy        = self.SIZE // 2
        self._r         = self.SIZE // 2 - 2

        self._draw_wheel()
        self._draw_bar()
        self._draw_cursors()

        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>",     self._on_drag)

    def _draw_wheel(self):
        # Only recompute if brightness value changed
        if self._wheel_val == self._val and self._img is not None:
            return
        self._wheel_val = self._val
        size = self.SIZE
        img  = tk.PhotoImage(width=size, height=size)
        cx = cy = size // 2
        r  = size // 2 - 2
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
        size = self.SIZE
        bx   = self.SIZE + self.PAD
        bw   = self.BAR_W
        img  = tk.PhotoImage(width=bw, height=size)
        rows = []
        for y in range(size):
            v = 1.0 - y / (size - 1)
            rv, gv, bv = _hsv_to_rgb(self._hue, self._sat, v)
            row = [f"#{rv:02x}{gv:02x}{bv:02x}"] * bw
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        self._bar_img = img
        self.create_image(bx, 0, anchor="nw", image=img, tags="bar")

    def _draw_cursors(self):
        self.delete("cursor")
        angle = math.radians(self._hue)
        dist  = self._sat * self._r
        cx    = self._cx + dist * math.cos(angle)
        cy    = self._cy - dist * math.sin(angle)
        self.create_oval(cx-6, cy-6, cx+6, cy+6,
                         outline="white", width=2, tags="cursor")
        bx = self.SIZE + self.PAD
        by = int((1 - self._val) * (self.SIZE - 1))
        self.create_rectangle(bx-2, by-4, bx+self.BAR_W+2, by+4,
                              outline="white", width=2, tags="cursor")

    def _on_press(self, e): self._pick(e.x, e.y)
    def _on_drag(self, e):  self._pick(e.x, e.y)

    def _pick(self, x, y):
        bx = self.SIZE + self.PAD
        if x >= bx:
            self._val = max(0.0, min(1.0, 1.0 - y / (self.SIZE - 1)))
            self._draw_wheel()   # cached — only redraws when val changes
            self._draw_bar()
        else:
            dx = x - self._cx; dy = y - self._cy
            dist = math.hypot(dx, dy)
            if dist <= self._r + 8:
                self._hue = (math.degrees(math.atan2(-dy, dx)) + 360) % 360
                self._sat = min(1.0, dist / self._r)
                self._draw_bar()
            # No wheel redraw needed — cursor moves, image stays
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
        _dll_bridge._tk_root = root
        _state["profiles"] = load_profiles()
        self._save_timer   = None   # pending after() handle for auto-save

        root.title("KeyLight — Keyboard RGB")
        root.geometry("820x680")
        root.minsize(820, 620)
        root.configure(bg=BG)

        self._build_ui()
        self._bind_shortcuts()

        # Restore last state, fall back to default color
        last = load_last_state()
        if last:
            r, g, b = last.get("r", 255), last.get("g", 60), last.get("b", 120)
            bri     = last.get("brightness", 200)
            effect  = last.get("effect")
            _state["brightness"] = bri
            if "bri_var" in _widgets:
                _widgets["bri_var"].set(bri)
            keyboard.set_brightness(bri)
            if effect and effect not in ("static", None):
                self._activate_effect(effect)
            else:
                self._apply_color_full(r, g, b)
        else:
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
            text="Alt + Numpad */: cycle effect   Alt + Numpad +-: brightness",
            font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG)
        hint.pack(fill="x", padx=20, pady=(0,2))

        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True)

        color_tab    = tk.Frame(nb, bg=BG_PANEL)
        effects_tab  = tk.Frame(nb, bg=BG_PANEL)
        profiles_tab = tk.Frame(nb, bg=BG_PANEL)
        power_tab    = tk.Frame(nb, bg=BG_PANEL)
        fan_tab      = tk.Frame(nb, bg=BG_PANEL)
        settings_tab = tk.Frame(nb, bg=BG_PANEL)

        nb.add(color_tab,    text="  Color  ")
        nb.add(effects_tab,  text="  Effects  ")
        nb.add(profiles_tab, text="  Profiles  ")
        nb.add(power_tab,    text="  Power  ")
        nb.add(fan_tab,      text="  Fan  ")
        nb.add(settings_tab, text="  Settings  ")

        self._build_color_tab(color_tab)
        self._build_effects_tab(effects_tab)
        self._build_profiles_tab(profiles_tab)
        self._build_power_tab(power_tab)
        self._build_fan_tab(self._make_scrollable(fan_tab))
        self._build_settings_tab(settings_tab)

        self._nb         = nb
        self._power_tab  = power_tab
        self._fan_tab    = fan_tab
        self._power_poll = None
        self._fan_poll   = None
        nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _schedule_save(self):
        """Cancel any pending save and schedule a new one 3s from now."""
        if self._save_timer:
            self.root.after_cancel(self._save_timer)
        self._save_timer = self.root.after(3000, self._do_save_state)

    def _do_save_state(self):
        self._save_timer = None
        r, g, b   = _state["color"]
        bri       = _widgets["bri_var"].get() if "bri_var" in _widgets else _state["brightness"]
        effect    = _state.get("active_effect")
        save_last_state(r, g, b, bri, effect)

    def _on_tab_changed(self, event):
        tab = self._nb.nametowidget(self._nb.select())
        # Cancel any running polls
        if self._power_poll:
            self.root.after_cancel(self._power_poll)
            self._power_poll = None
        if self._fan_poll:
            self.root.after_cancel(self._fan_poll)
            self._fan_poll = None
        # Start poll only for the active tab
        if tab is self._power_tab:
            self._poll_power_mode()
        elif tab is self._fan_tab:
            self._poll_fan_status()

    def _make_scrollable(self, parent):
        """
        Wraps a tab frame in a Canvas+Scrollbar so content can scroll.
        Returns the inner frame to pack widgets into.
        """
        canvas = tk.Canvas(parent, bg=BG_PANEL, highlightthickness=0)
        sb     = tk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)

        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        inner = tk.Frame(canvas, bg=BG_PANEL)
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_resize(e):
            canvas.itemconfig(win_id, width=e.width)
        canvas.bind("<Configure>", _on_resize)

        def _on_content_change(e):
            canvas.configure(scrollregion=canvas.bbox("all"))
        inner.bind("<Configure>", _on_content_change)

        # Mouse wheel — bind on canvas and inner frame
        def _on_wheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        canvas.bind("<MouseWheel>", _on_wheel)
        inner.bind("<MouseWheel>", _on_wheel)

        # Also bind on all children as they're created
        def _bind_wheel(widget):
            widget.bind("<MouseWheel>", _on_wheel)
            for child in widget.winfo_children():
                _bind_wheel(child)
        inner.bind("<Map>", lambda e: _bind_wheel(inner))

        return inner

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

        # ── Keyboard Preview ──
        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(10, 8))
        tk.Label(outer, text="Preview", font=("Segoe UI", 9),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0, 4))
        self._kb_view = KeyboardView(outer, scale=0.55)
        self._kb_view.pack(anchor="w")

    def _update_kb(self, r, g, b):
        if not hasattr(self, "_kb_view"):
            return
        # Skip update if color barely changed — saves canvas redraws
        last = getattr(self, "_kb_last_color", None)
        if last and abs(r-last[0]) + abs(g-last[1]) + abs(b-last[2]) < 8:
            return
        self._kb_last_color = (r, g, b)
        self._kb_view.set_color(r, g, b)

    def _on_wheel_color(self, r, g, b):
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
        self._update_kb(r, g, b)
        self._schedule_save()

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
        self._update_kb(r, g, b)
        self._schedule_save()

    # ── Effects Tab ───────────────────────────────────────────────────────────

    def _build_effects_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        tk.Label(outer, text="Effects", font=("Segoe UI", 16, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0,16))

        EFFECTS = [
            ("Screen Sync", "screen_sync", "Dominant color from center of screen", True),
            ("Breathing",   "breathing",   "Pulses with your chosen color",         False),
            ("RGB Wave",    "wave_rgb",    "Full spectrum cycle",                    False),
            ("Fire",        "fire",        "Warm flickering flame",                  False),
            ("Ocean",       "ocean",       "Cool shifting tides",                    False),
            ("Static",      "static",      "Solid color, no animation",              False),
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

        # Keep hotkey cycle index in sync
        if hasattr(self, "_hotkeys"):
            self._hotkeys.set_effect_index(key)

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
            t = ScreenSampler(self.root, self._on_screen_color)
            t.start()
            _state["screen_thread"] = t
        else:
            speed = self._speed_var.get() if hasattr(self, "_speed_var") else 1.0
            t = EffectThread(
                key, _state["color"], speed,
                lambda r,g,b: self.root.after(0, lambda r=r,g=g,b=b: self._effect_callback(r,g,b)))
            t.start()
            _state["effect_thread"] = t
        self._schedule_save()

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
        self._update_kb(r, g, b)

    def _effect_callback(self, r, g, b):
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        if "swatch" in _widgets: _widgets["swatch"].config(bg=_hex(r,g,b))
        self._update_kb(r, g, b)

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

    # ── Power Tab ─────────────────────────────────────────────────────────────

    def _build_power_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=16)

        tk.Label(outer, text="Power Mode", font=("Segoe UI", 13, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0, 4))
        tk.Label(outer, text="Controls CPU/GPU performance profile via the EC chip.",
                 font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0, 14))

        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(0, 16))

        MODES = [
            (keyboard.POWER_QUIET,         "Quiet",         "Low noise, reduced performance",          "#4488ff"),
            (keyboard.POWER_SAVING,         "Power Saving",  "Maximum battery life, minimal TDP",       "#44cc88"),
            (keyboard.POWER_PERFORMANCE,    "Performance",   "Full CPU/GPU power unlocked",             "#ff8844"),
            (keyboard.POWER_ENTERTAINMENT,  "Entertainment", "Balanced for media and light gaming",     "#cc44ff"),
        ]

        self._power_btns = {}
        current = keyboard.get_power_mode()

        for mode_id, label, desc, color in MODES:
            card = tk.Frame(outer, bg=BG_CARD, cursor="hand2",
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=5)
            inner = tk.Frame(card, bg=BG_CARD, pady=10, padx=14)
            inner.pack(fill="x")

            indicator = tk.Frame(inner, bg=color, width=6)
            indicator.pack(side="left", fill="y", padx=(0, 12))

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")

            active_dot = tk.Label(inner, text="●", font=("Segoe UI", 14),
                                   fg=color, bg=BG_CARD)
            active_dot.pack(side="right", padx=8)
            active_dot.pack_forget()  # hidden by default

            self._power_btns[mode_id] = (card, active_dot, color)

            for w in (card, inner, txt):
                w.bind("<Button-1>", lambda e, m=mode_id: self._set_power_mode(m))
            for lbl_w in txt.winfo_children():
                lbl_w.bind("<Button-1>", lambda e, m=mode_id: self._set_power_mode(m))

        self._set_power_mode(current, write=False)

    def _poll_power_mode(self):
        try:
            current = keyboard.get_power_mode()
            for mid, (card, dot, color) in self._power_btns.items():
                if mid == current:
                    card.config(highlightbackground=color)
                    dot.pack(side="right", padx=8)
                else:
                    card.config(highlightbackground=BORDER)
                    dot.pack_forget()
        except Exception:
            pass
        self._power_poll = self.root.after(3000, self._poll_power_mode)

    def _set_power_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._power_btns.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(side="right", padx=8)
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()
        if write:
            keyboard.set_power_mode(mode_id)

    # ── Fan Tab ───────────────────────────────────────────────────────────────

    def _build_fan_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=16)

        tk.Label(outer, text="Fan & Thermals", font=("Segoe UI", 13, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0, 4))
        tk.Label(outer, text="Live monitoring + fan mode control via EC chip.",
                 font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0, 14))

        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))

        # ── Monitoring panel ──────────────────────────────────────────────────
        from monitor import get_cpu_name, get_gpu_name
        cpu_name = get_cpu_name()
        gpu_name = get_gpu_name()

        self._limits = load_limits()

        mon = tk.Frame(outer, bg=BG_CARD, pady=10, padx=14)
        mon.pack(fill="x", pady=(0, 16))

        BAR_W = 200
        BAR_H = 10

        def _gauge_row(parent, title, color, unit="", max_val=100):
            row = tk.Frame(parent, bg=BG_CARD, pady=3)
            row.pack(fill="x")
            tk.Label(row, text=title, font=("Segoe UI", 8), fg=TEXT_DIM,
                     bg=BG_CARD, width=14, anchor="w").pack(side="left")
            c = tk.Canvas(row, width=BAR_W, height=BAR_H,
                          bg="#1a1228", highlightthickness=0)
            c.pack(side="left", padx=(4, 8))
            bar = c.create_rectangle(0, 0, 0, BAR_H, fill=color, width=0)
            val = tk.Label(row, text="—", font=("Segoe UI", 9, "bold"),
                           fg=color, bg=BG_CARD, width=9, anchor="w")
            val.pack(side="left")
            return c, bar, val, max_val, color, unit

        def _section_header(parent, title, subtitle, color):
            row = tk.Frame(parent, bg=BG_CARD)
            row.pack(fill="x", pady=(4, 2))
            tk.Label(row, text=title, font=("Segoe UI", 9, "bold"),
                     fg=TEXT, bg=BG_CARD).pack(side="left")
            tk.Label(row, text=f"  {subtitle}", font=("Segoe UI", 8),
                     fg=color, bg=BG_CARD).pack(side="left")

        self._gauges = {}
        def _reg(key, *args): self._gauges[key] = _gauge_row(*args)

        _section_header(mon, "CPU", cpu_name, "#ff8844")
        _reg("cpu_usage", mon, "Usage",  "#ff8844", "%",    100)
        _reg("cpu_temp",  mon, "Temp",   "#ff5533", "°C",   self._limits.get("cpu_temp",  100))
        _reg("cpu_power", mon, "Power",  "#ffaa22", "W",    self._limits.get("cpu_power", 65))
        _reg("fan1_rpm",  mon, "Fan",    ACCENT,    " RPM", self._limits.get("fan1_rpm",  6000))

        tk.Frame(mon, bg=BORDER, height=1).pack(fill="x", pady=(8, 4))

        _section_header(mon, "GPU", gpu_name, "#44aaff")
        _reg("gpu_usage", mon, "Usage",  "#44aaff", "%",    100)
        _reg("gpu_temp",  mon, "Temp",   "#4488ff", "°C",   self._limits.get("gpu_temp",  100))
        _reg("gpu_power", mon, "Power",  "#cc44ff", "W",    self._limits.get("gpu_power", 80))
        _reg("fan2_rpm",  mon, "Fan",    ACCENT2,   " RPM", self._limits.get("fan2_rpm",  6000))

        # ── Fan mode cards ──
        FAN_MODES = [
            (keyboard.FAN_AUTO, "Auto", "Automatic thermal management", "#44cc88"),
            (keyboard.FAN_MAX,  "Max",  "100% fan speed always on",     "#ff4444"),
        ]

        self._fan_btns = {}
        try:
            current_fan = keyboard.fan_get_mode()
        except Exception:
            current_fan = keyboard.FAN_AUTO

        for mode_id, label, desc, color in FAN_MODES:
            card = tk.Frame(outer, bg=BG_CARD, cursor="hand2",
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=4)
            inner = tk.Frame(card, bg=BG_CARD, pady=8, padx=14)
            inner.pack(fill="x")

            tk.Frame(inner, bg=color, width=6).pack(side="left", fill="y", padx=(0, 12))

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")

            dot = tk.Label(inner, text="●", font=("Segoe UI", 14), fg=color, bg=BG_CARD)
            dot.pack(side="right", padx=8)
            dot.pack_forget()

            self._fan_btns[mode_id] = (card, dot, color)

            for w in (card, inner, txt):
                w.bind("<Button-1>", lambda e, m=mode_id: self._set_fan_mode(m))
            for lbl_w in txt.winfo_children():
                lbl_w.bind("<Button-1>", lambda e, m=mode_id: self._set_fan_mode(m))

        self._set_fan_mode(current_fan, write=False)


    def _set_fan_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._fan_btns.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(side="right", padx=8)
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()
        if write:
            keyboard.fan_set_mode(mode_id)

    def _update_gauge(self, key, value):
        """Update a gauge bar and value label. value=None shows '—'."""
        if key not in self._gauges:
            return
        c, bar, val_lbl, max_val, color, unit = self._gauges[key]
        if value is None:
            val_lbl.config(text="—")
            c.coords(bar, 0, 0, 0, 10)
            return
        pct   = max(0.0, min(1.0, value / max_val))
        bar_w = int(pct * 180)
        # Bar fill shifts color as load rises — value label stays static
        if pct < 0.6:
            fill = color
        elif pct < 0.85:
            fill = "#ff8844"
        else:
            fill = "#ff3333"
        c.coords(bar, 0, 0, bar_w, 10)
        c.itemconfig(bar, fill=fill)
        # Value label color never changes
        val_lbl.config(text=f"{value}{unit}")

    def _poll_fan_status(self):
        import threading
        def _fetch():
            results = {}
            # EC chip — fans + CPU temp
            try:
                s = keyboard.fan_get_status()
                results["fan1_rpm"]  = s.get("fan1_rpm")
                results["fan2_rpm"]  = s.get("fan2_rpm")
                results["fan1_duty"] = s.get("fan1_duty")
                results["fan2_duty"] = s.get("fan2_duty")
                results["cpu_temp"]  = s.get("cpu_temp")
            except Exception:
                pass
            # CPU usage
            try:
                results["cpu_usage"] = get_cpu_usage()
            except Exception:
                pass
            # GPU (pynvml)
            try:
                g = get_gpu_stats()
                results["gpu_usage"] = g.get("gpu_usage")
                results["gpu_temp"]  = g.get("gpu_temp")
                results["gpu_power"] = g.get("gpu_power_w")
            except Exception:
                pass
            # CPU power via psutil (package power if available)
            try:
                import psutil
                bat = psutil.sensors_battery()
                # fallback — not ideal but available without WMI
            except Exception:
                pass
            self.root.after(0, lambda: self._apply_poll(results))

        threading.Thread(target=_fetch, daemon=True).start()
        self._fan_poll = self.root.after(2000, self._poll_fan_status)

    def _apply_poll(self, r):
        """Apply fetched monitoring data to gauges (always on main thread)."""
        self._update_gauge("fan1_rpm",  r.get("fan1_rpm"))
        self._update_gauge("fan2_rpm",  r.get("fan2_rpm"))
        self._update_gauge("cpu_temp",  r.get("cpu_temp"))
        self._update_gauge("cpu_usage", r.get("cpu_usage"))
        self._update_gauge("gpu_usage", r.get("gpu_usage"))
        self._update_gauge("gpu_temp",  r.get("gpu_temp"))
        self._update_gauge("gpu_power", r.get("gpu_power"))
        # cpu_power — not yet available, show dash
        self._update_gauge("cpu_power", None)

    # ── Settings Tab ──────────────────────────────────────────────────────────

    def _build_settings_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=16)

        tk.Label(outer, text="Settings", font=("Segoe UI", 13, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0, 16))

        # ── Helper to build a toggle row ──────────────────────────────────────
        def toggle_row(parent, label, desc, initial, on_toggle):
            card = tk.Frame(parent, bg=BG_CARD,
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=5)
            inner = tk.Frame(card, bg=BG_CARD, pady=10, padx=14)
            inner.pack(fill="x")

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")

            var = tk.BooleanVar(value=initial)

            def _update_btn():
                if var.get():
                    btn.config(text="ON", bg=ACCENT, fg="#ffffff")
                else:
                    btn.config(text="OFF", bg=BG_PANEL, fg=TEXT_DIM)

            def _toggle():
                var.set(not var.get())
                _update_btn()
                on_toggle(var.get())

            btn = tk.Button(inner, text="", font=("Segoe UI", 9, "bold"),
                            width=6, bd=0, pady=4, cursor="hand2",
                            command=_toggle)
            btn.pack(side="right", padx=(8, 0))
            _update_btn()
            return var

        # ── Boot Effect ───────────────────────────────────────────────────────
        tk.Label(outer, text="Keyboard", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0, 6))

        toggle_row(outer,
            "Boot Effect",
            "Show RGB animation when the laptop starts up",
            initial=True,
            on_toggle=lambda on: keyboard.override_boot_effect(not on)
        )

        # ── Sleep Timer ───────────────────────────────────────────────────────
        timer_card = tk.Frame(outer, bg=BG_CARD,
                              highlightbackground=BORDER, highlightthickness=1)
        timer_card.pack(fill="x", pady=5)
        timer_inner = tk.Frame(timer_card, bg=BG_CARD, pady=10, padx=14)
        timer_inner.pack(fill="x")

        txt = tk.Frame(timer_inner, bg=BG_CARD)
        txt.pack(side="left", fill="both", expand=True)
        tk.Label(txt, text="Sleep Timer",
                 font=("Segoe UI", 11, "bold"), fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
        tk.Label(txt, text="Turn off keyboard backlight after N seconds of inactivity (0 = never)",
                 font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")

        timer_right = tk.Frame(timer_inner, bg=BG_CARD)
        timer_right.pack(side="right")

        self._timer_var = tk.IntVar(value=0)
        self._timer_lbl = tk.Label(timer_right, text="Off",
                                    font=("Segoe UI", 10, "bold"), fg=ACCENT,
                                    bg=BG_CARD, width=6)
        self._timer_lbl.pack()

        def _on_timer(val):
            v = int(float(val))
            if v == 0:
                self._timer_lbl.config(text="Off", fg=TEXT_DIM)
                keyboard.turn_sleep_timer_off()
            else:
                self._timer_lbl.config(text=f"{v}s", fg=ACCENT)
                keyboard.set_sleep_timer(v)

        tk.Scale(timer_right, variable=self._timer_var,
                 from_=0, to=600, resolution=10,
                 orient="horizontal", length=160,
                 bg=BG_CARD, fg=TEXT, highlightthickness=0,
                 troughcolor=BG_PANEL, activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=_on_timer).pack()

        tk.Frame(timer_right, bg=BG_CARD).pack()
        tk.Label(timer_right, text="0          10min",
                 font=("Segoe UI", 7), fg=TEXT_DIM, bg=BG_CARD).pack()

        # ── Touchpad (placeholder until we get Touchpad.cs) ───────────────────
        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(14, 10))
        tk.Label(outer, text="Input", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0, 6))

        toggle_row(outer,
            "Touchpad",
            "Toggle touchpad on/off  (Ctrl+Win+F24)",
            initial=True,
            on_toggle=lambda on: self._toggle_touchpad(on)
        )

    def _toggle_touchpad(self, enable: bool):
        # Touchpad.cs uses user32.dll keybd_event to send Ctrl+Win+F24
        # This is the standard Windows touchpad toggle — same as Fn+F1 on most laptops
        # 'enable' param is ignored — it's always a toggle, matching the original source
        try:
            user32 = ctypes.WinDLL("user32.dll")
            KEYDOWN, KEYUP = 0, 2
            for vk in (17, 91, 135):   # Ctrl, Win, F24
                user32.keybd_event(vk, 0, KEYDOWN, 0)
            for vk in (17, 91, 135):
                user32.keybd_event(vk, 0, KEYUP, 0)
            print("[OK] Touchpad toggled")
        except Exception as e:
            print(f"[ERR] Touchpad toggle failed: {e}")

    def on_close(self):
        _stop_all()
        if hasattr(self, "_hotkeys"):
            self._hotkeys.stop()
        self.root.destroy()