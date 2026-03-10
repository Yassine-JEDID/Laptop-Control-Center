"""
main_window.py
--------------
Full tkinter UI for KeyLight keyboard RGB controller.
Screen Sync is now one of the Effects.
"""

import tkinter as tk
from tkinter import ttk, colorchooser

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


def _stop_effects():
    t = _state["effect_thread"]
    if t:
        t.stop()
        _state["effect_thread"] = None


def _stop_screen():
    t = _state["screen_thread"]
    if t:
        t.stop()
        _state["screen_thread"] = None


def _stop_all():
    _stop_effects()
    _stop_screen()
    _state["active_effect"] = None


# ── Main Window ───────────────────────────────────────────────────────────────

class MainWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        _state["profiles"] = load_profiles()

        root.title("KeyLight — Keyboard RGB")
        root.geometry("700x560")
        root.minsize(700, 520)
        root.configure(bg=BG)

        self._build_ui()
        self._apply_color_full(*_state["color"])

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook",     background=BG,      borderwidth=0)
        style.configure("TNotebook.Tab", background=BG_CARD, foreground=TEXT_DIM,
                        padding=[16, 8], font=("Segoe UI", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", ACCENT)],
                  foreground=[("selected", "white")])
        style.configure("TFrame", background=BG)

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
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        left = tk.Frame(outer, bg=BG_PANEL)
        left.pack(side="left", fill="both", expand=True)

        # Swatch
        tk.Label(left, text="Current Color", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w")
        swatch = tk.Frame(left, bg=_hex(*_state["color"]),
                          width=180, height=80, cursor="hand2")
        swatch.pack(anchor="w", pady=(4, 12))
        swatch.bind("<Button-1>", self._open_color_picker)
        swatch.pack_propagate(False)
        tk.Label(swatch, text="Click to pick", fg="white",
                 bg=_hex(*_state["color"]), font=("Segoe UI", 9)).place(relx=0.5, rely=0.5, anchor="center")
        _widgets["swatch"] = swatch

        # RGB sliders
        r_var = tk.IntVar(value=_state["color"][0])
        g_var = tk.IntVar(value=_state["color"][1])
        b_var = tk.IntVar(value=_state["color"][2])
        _widgets["r_var"] = r_var
        _widgets["g_var"] = g_var
        _widgets["b_var"] = b_var

        for label, var, col in [("R", r_var, "#ff4466"), ("G", g_var, "#44ff88"), ("B", b_var, "#4488ff")]:
            row = tk.Frame(left, bg=BG_PANEL)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=label, font=("Segoe UI", 10, "bold"),
                     fg=col, bg=BG_PANEL, width=2).pack(side="left")
            tk.Scale(row, variable=var, from_=0, to=255,
                     orient="horizontal", bg=BG_PANEL, fg=TEXT,
                     highlightthickness=0, troughcolor=BG_CARD,
                     activebackground=ACCENT, sliderrelief="flat",
                     showvalue=False,
                     command=lambda v: self._on_slider()).pack(side="left", fill="x", expand=True)
            lbl = tk.Label(row, text=str(var.get()), font=("Segoe UI", 9),
                           fg=TEXT_DIM, bg=BG_PANEL, width=4)
            lbl.pack(side="left")
            _widgets[f"{label.lower()}_label"] = lbl

        # Brightness
        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)
        tk.Label(left, text="Brightness", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w")
        bri_row = tk.Frame(left, bg=BG_PANEL)
        bri_row.pack(fill="x")
        bri_var = tk.IntVar(value=_state["brightness"])
        _widgets["bri_var"] = bri_var
        bri_lbl = tk.Label(bri_row, text=str(_state["brightness"]),
                           font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_PANEL, width=4)
        tk.Scale(bri_row, variable=bri_var, from_=0, to=255,
                 orient="horizontal", bg=BG_PANEL, fg=TEXT,
                 highlightthickness=0, troughcolor=BG_CARD,
                 activebackground=ACCENT, sliderrelief="flat",
                 showvalue=False,
                 command=lambda v: [
                     keyboard.set_brightness(int(float(v))),
                     bri_lbl.config(text=str(int(float(v))))
                 ]).pack(side="left", fill="x", expand=True)
        bri_lbl.pack(side="left")

        # Quick colors
        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)
        tk.Label(left, text="Quick Colors", font=("Segoe UI", 10),
                 fg=TEXT_DIM, bg=BG_PANEL).pack(anchor="w", pady=(0, 6))
        qrow = tk.Frame(left, bg=BG_PANEL)
        qrow.pack(anchor="w")
        for hx in ("#ff2244","#ff8800","#ffee00","#00ff88","#0088ff","#cc44ff","#ffffff"):
            r = int(hx[1:3],16); g = int(hx[3:5],16); b = int(hx[5:7],16)
            btn = tk.Frame(qrow, bg=hx, width=30, height=30, cursor="hand2")
            btn.pack(side="left", padx=3)
            btn.pack_propagate(False)
            btn.bind("<Button-1>", lambda e, r=r,g=g,b=b: self._apply_color_full(r,g,b))

    def _open_color_picker(self, event=None):
        r, g, b = _state["color"]
        result = colorchooser.askcolor(color=_hex(r,g,b), title="Pick a color", parent=self.root)
        if result and result[0]:
            r2, g2, b2 = (int(x) for x in result[0])
            self._apply_color_full(r2, g2, b2)

    def _on_slider(self):
        _stop_all()
        self._deactivate_all_cards()
        r = _widgets["r_var"].get()
        g = _widgets["g_var"].get()
        b = _widgets["b_var"].get()
        _widgets["r_label"].config(text=str(r))
        _widgets["g_label"].config(text=str(g))
        _widgets["b_label"].config(text=str(b))
        _state["color"] = (r, g, b)
        _widgets["swatch"].config(bg=_hex(r, g, b))
        keyboard.set_colour(r, g, b)

    def _apply_color_full(self, r, g, b):
        _stop_all()
        self._deactivate_all_cards()
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        if "swatch" in _widgets:
            _widgets["swatch"].config(bg=_hex(r, g, b))
        if "r_var" in _widgets:
            _widgets["r_var"].set(r); _widgets["g_var"].set(g); _widgets["b_var"].set(b)
            _widgets["r_label"].config(text=str(r))
            _widgets["g_label"].config(text=str(g))
            _widgets["b_label"].config(text=str(b))

    # ── Effects Tab ───────────────────────────────────────────────────────────

    def _build_effects_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        tk.Label(outer, text="Effects", font=("Segoe UI", 16, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0, 16))

        # (name, key, description, is_screen_sync)
        EFFECTS = [
            ("Screen Sync", "screen_sync", "Matches your keyboard to the dominant color on screen",  True),
            ("Breathing",   "breathing",   "Pulses in and out with your chosen color",               False),
            ("RGB Wave",    "wave_rgb",    "Cycles through the full spectrum",                        False),
            ("Fire",        "fire",        "Warm flickering orange flame",                            False),
            ("Ocean",       "ocean",       "Cool shifting blue-green tides",                          False),
            ("Static",      "static",      "Solid color, no animation",                               False),
        ]

        self._effect_btns = {}

        # Screen sync gets a special card with a color preview strip
        for name, key, desc, is_sync in EFFECTS:
            card = tk.Frame(outer, bg=BG_CARD, cursor="hand2",
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=5)

            inner = tk.Frame(card, bg=BG_CARD, pady=10, padx=14)
            inner.pack(fill="x")

            tk.Label(inner, text=name, font=("Segoe UI", 12, "bold"),
                     fg=TEXT, bg=BG_CARD).pack(side="left")
            tk.Label(inner, text=f"  {desc}", font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD).pack(side="left")

            dot = tk.Label(inner, text="●", fg=ACCENT, bg=BG_CARD, font=("Segoe UI", 14))
            dot.pack(side="right")
            dot.pack_forget()

            # Screen sync gets a live color preview bar below the title
            preview = None
            if is_sync:
                preview = tk.Frame(card, bg=BG_CARD, height=6)
                preview.pack(fill="x", padx=14, pady=(0, 8))
                _widgets["screen_preview_bar"] = preview
                _widgets["screen_preview_label"] = tk.Label(
                    inner, text="", font=("Segoe UI", 8),
                    fg=TEXT_DIM, bg=BG_CARD)
                _widgets["screen_preview_label"].pack(side="right", padx=(0,8))

            for widget in [card, inner] + list(inner.winfo_children()):
                widget.bind("<Button-1>", lambda e, k=key: self._activate_effect(k))

            self._effect_btns[key] = (card, inner, dot)

    def _deactivate_all_cards(self):
        if not hasattr(self, "_effect_btns"):
            return
        for k, (card, inner, dot) in self._effect_btns.items():
            card.config(highlightbackground=BORDER)
            inner.config(bg=BG_CARD)
            for w in inner.winfo_children():
                try: w.config(bg=BG_CARD)
                except: pass
            dot.pack_forget()
            if k == "screen_sync" and "screen_preview_bar" in _widgets:
                _widgets["screen_preview_bar"].config(bg=BG_CARD)

    def _activate_effect(self, key):
        _stop_all()
        self._deactivate_all_cards()
        _state["active_effect"] = key

        if key == "static":
            return

        # Highlight active card
        card, inner, dot = self._effect_btns[key]
        card.config(highlightbackground=ACCENT)
        inner.config(bg="#1e0e18")
        for w in inner.winfo_children():
            try: w.config(bg="#1e0e18")
            except: pass
        dot.config(bg="#1e0e18")
        dot.pack(side="right")

        if key == "screen_sync":
            self._start_screen_sync()
        else:
            t = EffectThread(
                key, _state["color"],
                lambda r, g, b: self.root.after(0, lambda r=r,g=g,b=b: self._effect_callback(r,g,b))
            )
            t.start()
            _state["effect_thread"] = t

    def _start_screen_sync(self):
        def on_color(r, g, b):
            self.root.after(0, lambda r=r,g=g,b=b: self._on_screen_color(r,g,b))

        t = ScreenSamplerThread(on_color)
        t.start()
        _state["screen_thread"] = t

    def _on_screen_color(self, r, g, b):
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        hex_col = _hex(r, g, b)
        if "swatch" in _widgets:
            _widgets["swatch"].config(bg=hex_col)
        if "screen_preview_bar" in _widgets:
            _widgets["screen_preview_bar"].config(bg=hex_col)
        if "screen_preview_label" in _widgets:
            _widgets["screen_preview_label"].config(text=f"rgb({r},{g},{b})")

    def _effect_callback(self, r, g, b):
        _state["color"] = (r, g, b)
        keyboard.set_colour(r, g, b)
        if "swatch" in _widgets:
            _widgets["swatch"].config(bg=_hex(r,g,b))

    # ── Profiles Tab ──────────────────────────────────────────────────────────

    def _build_profiles_tab(self, parent):
        outer = tk.Frame(parent, bg=BG_PANEL)
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        tk.Label(outer, text="Profiles", font=("Segoe UI", 16, "bold"),
                 fg=TEXT, bg=BG_PANEL).pack(anchor="w", pady=(0, 16))

        save_row = tk.Frame(outer, bg=BG_PANEL)
        save_row.pack(fill="x", pady=(0, 12))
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
                  font=("Segoe UI", 10, "bold"),
                  bg="#880044", fg="white",
                  activebackground=ACCENT, bd=0,
                  padx=14, pady=6, cursor="hand2",
                  command=self._save_profile).pack(side="left")

        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))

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
        if not name or name == "Profile name...":
            return
        r, g, b = _state["color"]
        _state["profiles"][name] = {
            "color":      [r, g, b],
            "brightness": _widgets["bri_var"].get() if "bri_var" in _widgets else 200,
            "effect":     _state.get("active_effect"),
        }
        save_profiles(_state["profiles"])
        self._profile_name.delete(0, "end")
        self._refresh_profiles()

    def _refresh_profiles(self):
        for w in self._profile_list.winfo_children():
            w.destroy()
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
            tk.Label(row, text=name, font=("Segoe UI", 11),
                     fg=TEXT, bg=BG_CARD).pack(side="left")
            tk.Button(row, text="X", font=("Segoe UI", 9),
                      bg="#2a0a0a", fg="#ff4444", bd=0, padx=8, pady=3, cursor="hand2",
                      command=lambda n=name: self._delete_profile(n)).pack(side="right", padx=(4,0))
            tk.Button(row, text="Load", font=("Segoe UI", 9),
                      bg=BG_PANEL, fg=TEXT, bd=0, padx=10, pady=3, cursor="hand2",
                      command=lambda d=data: self._load_profile(d)).pack(side="right")

    def _load_profile(self, data):
        r, g, b = data.get("color", [255,255,255])
        bri     = data.get("brightness", 200)
        effect  = data.get("effect")
        if "bri_var" in _widgets:
            _widgets["bri_var"].set(bri)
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
        self.root.destroy()