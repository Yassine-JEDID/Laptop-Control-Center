"""
window/keyboard_page.py
-----------------------
Mixin: Keyboard page (color, effects, profiles).
Taken verbatim from main_window.py.
"""

import tkinter as tk

from src.core.hardware_api import keyboard
from src.utils.threads import EffectThread, ScreenSampler
from src.utils.profiles import load_profiles, save_profiles, load_quick_colors, save_quick_colors
from src.ui.keyboard_view import KeyboardView

from .constants   import (BG, BG_CARD, BG_HOVER, BORDER,
                           ACCENT, ACCENT2, ACCENT3, TEXT, TEXT_DIM, load_icon)
from .state       import _state, _widgets, _hex, _stop_all
from .color_wheel import ColorWheel


class KeyboardPageMixin:
    _EFFECT_UI_SKIP_FRAMES = 4
    _EFFECT_HW_DELTA_THRESHOLD = 8

    # ── Page builder ──────────────────────────────────────────────────────────

    def _build_keyboard_page(self, parent):
        self._page_header(parent, "Keyboard", "Color, effects and profiles")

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

        def _on_wheel(e):
            x, y = canvas_s.winfo_rootx(), canvas_s.winfo_rooty()
            w, h = canvas_s.winfo_width(), canvas_s.winfo_height()
            if x <= e.x_root <= x+w and y <= e.y_root <= y+h:
                canvas_s.yview_scroll(-1*(e.delta//120), "units")

        self.root.bind("<MouseWheel>", _on_wheel, add="+")
        canvas_s.bind("<Destroy>", lambda e: self.root.unbind("<MouseWheel>"))

        body = tk.Frame(inner, bg=BG, padx=32, pady=20)
        body.pack(fill="both", expand=True)

        # ── COLOR ─────────────────────────────────────────────────────────────
        tk.Label(body, text="COLOR", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0, 6))

        color_row = tk.Frame(body, bg=BG)
        color_row.pack(fill="x")

        col1 = tk.Frame(color_row, bg=BG)
        col1.pack(side="left", anchor="n")

        self._wheel = ColorWheel(col1, on_color=self._on_wheel_color)
        self._wheel.pack()

        rgb_row = tk.Frame(col1, bg=BG)
        rgb_row.pack(fill="x", pady=(10, 0))
        for label, key, col in [("R","r","#f87171"),("G","g","#4ade80"),("B","b","#60a5fa")]:
            f = tk.Frame(rgb_row, bg=BG_CARD, padx=10, pady=6)
            f.pack(side="left", expand=True, fill="x", padx=(0,4))
            tk.Label(f, text=label, fg=col, bg=BG_CARD,
                     font=("Consolas", 9, "bold")).pack()
            lbl = tk.Label(f, text="255", fg=TEXT, bg=BG_CARD,
                           font=("Consolas", 11, "bold"))
            lbl.pack()
            _widgets[f"{key}_label"] = lbl

        SLIDER_H = 200
        SLIDER_W = 36
        GRAD_W   = 14

        col2 = tk.Frame(color_row, bg=BG)
        col2.pack(side="left", padx=(14, 0), anchor="n")

        tk.Label(col2, text="INTENSITY", font=("Consolas", 7),
                 fg=TEXT_DIM, bg=BG).pack()

        slider_row = tk.Frame(col2, bg=BG)
        slider_row.pack()

        grad_canvas = tk.Canvas(slider_row, width=GRAD_W, height=SLIDER_H,
                                highlightthickness=0, bd=0, bg=BG)
        grad_canvas.pack(side="left", padx=(0, 2))
        _widgets["grad_canvas"] = grad_canvas

        def _draw_gradient(r, g, b):
            grad_canvas.delete("all")
            for i in range(SLIDER_H):
                f = 1.0 - i / (SLIDER_H - 1)
                cr = int(r * f); cg = int(g * f); cb = int(b * f)
                grad_canvas.create_line(0, i, GRAD_W, i,
                                        fill=f"#{cr:02x}{cg:02x}{cb:02x}")
        _widgets["draw_gradient"] = _draw_gradient
        _draw_gradient(*_state["color"])

        bri_var = tk.IntVar(value=_state["brightness"])
        _widgets["bri_var"] = bri_var

        def _on_intensity(v):
            val = int(float(v))
            _state["brightness"] = val
            bri_lbl.config(text=str(val))
            keyboard.set_brightness(val)
            self._schedule_save()
            r, g, b = _state["color"]
            f = val / 255.0
            self._update_kb(int(r*f), int(g*f), int(b*f))

        tk.Scale(slider_row, variable=bri_var,
                 from_=255, to=0,
                 orient="vertical", length=SLIDER_H, width=SLIDER_W,
                 bg=BG, fg=TEXT, highlightthickness=0,
                 troughcolor="#2a2a3a", activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=_on_intensity).pack(side="left")

        bri_lbl = tk.Label(col2, text=str(_state["brightness"]),
                           font=("Consolas", 11, "bold"), fg=ACCENT, bg=BG)
        bri_lbl.pack(pady=(4, 0))
        _widgets["bri_label"] = bri_lbl

        col3 = tk.Frame(color_row, bg=BG)
        col3.pack(side="left", padx=(20, 0), anchor="n")

        tk.Label(col3, text="PREVIEW", font=("Consolas", 7),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w")
        self._kb_view = KeyboardView(col3, scale=0.55)
        self._kb_view.pack(anchor="w", pady=(4, 0))

        # ── QUICK COLORS ──────────────────────────────────────────────────────
        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(14, 0))

        qc_header = tk.Frame(body, bg=BG)
        qc_header.pack(fill="x", pady=(8, 4))
        tk.Label(qc_header, text="QUICK COLORS", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(side="left")

        add_btn = tk.Label(qc_header, text=" + ",
                           font=("Segoe UI", 9, "bold"),
                           fg=TEXT, bg=BG_CARD, cursor="hand2",
                           padx=4, pady=2)
        add_btn.pack(side="left", padx=(8, 4))

        self._qc_edit_mode = False
        edit_btn = tk.Label(qc_header, text=" Edit ",
                            font=("Segoe UI", 9),
                            fg=TEXT_DIM, bg=BG_CARD, cursor="hand2",
                            padx=4, pady=2)
        edit_btn.pack(side="left")

        quick_frame = tk.Frame(body, bg=BG)
        quick_frame.pack(anchor="w", fill="x")
        _widgets["quick_frame"] = quick_frame

        self._quick_colors = load_quick_colors()

        def _refresh_quick():
            for w in quick_frame.winfo_children(): w.destroy()
            for i, (r, g, b) in enumerate(self._quick_colors):
                hx = _hex(r, g, b)
                cell = tk.Frame(quick_frame, bg=hx,
                                width=32, height=32, cursor="hand2")
                cell.pack(side="left", padx=3, pady=3)
                cell.pack_propagate(False)
                if self._qc_edit_mode:
                    x_lbl = tk.Label(cell, text="×",
                                     font=("Consolas", 8, "bold"),
                                     fg="white", bg=hx, cursor="hand2")
                    x_lbl.place(relx=1.0, rely=0.0, anchor="ne")
                    def _remove(idx=i):
                        self._quick_colors.pop(idx)
                        save_quick_colors(self._quick_colors)
                        _refresh_quick()
                    x_lbl.bind("<Button-1>",
                               lambda e, fn=_remove: (fn(), "break"))
                else:
                    def _apply(rv=r, gv=g, bv=b):
                        self._apply_color(rv, gv, bv)
                    cell.bind("<Button-1>", lambda e, fn=_apply: fn())

        def _add_color():
            r, g, b = _state["color"]
            if [r, g, b] not in self._quick_colors:
                self._quick_colors.append([r, g, b])
                save_quick_colors(self._quick_colors)
                _refresh_quick()

        def _toggle_edit():
            self._qc_edit_mode = not self._qc_edit_mode
            if self._qc_edit_mode:
                edit_btn.config(text=" Done ", fg=ACCENT, bg=BG_HOVER)
            else:
                edit_btn.config(text=" Edit ", fg=TEXT_DIM, bg=BG_CARD)
            _refresh_quick()

        add_btn.bind("<Button-1>",  lambda e: _add_color())
        edit_btn.bind("<Button-1>", lambda e: _toggle_edit())
        _widgets["refresh_quick"] = _refresh_quick
        _refresh_quick()

        # ── EFFECTS ───────────────────────────────────────────────────────────
        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(16, 0))
        tk.Label(body, text="EFFECTS", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(10, 6))

        effects_row = tk.Frame(body, bg=BG)
        effects_row.pack(anchor="w", pady=(0, 4))

        EFFECTS = [
            ("screen_sync",  "Screen Sync",  "#34d399", "📺"),
            ("wave_rgb",     "RGB Wave",     ACCENT2,   "🌈"),
            ("breathing",    "Breathing",    "#a78bfa",  "💨"),
            ("fire",         "Fire",         "#fb923c",  "🔥"),
            ("ocean",        "Ocean",        ACCENT3,   "🌊"),
            ("random_flash", "Random Flash", "#f9a8d4",  "✨"),
            ("static",       "Static",       ACCENT,    "⬛"),
        ]

        EFFECTS.insert(1, ("screen_sweep", "Screen Sweep", "#22c55e", "SW"))

        self._effect_cards = {}
        TILE = 88
        COLS = 4

        tiles_frame = tk.Frame(effects_row, bg=BG)
        tiles_frame.grid(row=0, column=0, sticky="nw")

        for idx, (key, name, color, emoji) in enumerate(EFFECTS):
            row_f = idx // COLS
            col_f = idx % COLS

            card = tk.Frame(tiles_frame, bg=BG_CARD,
                            width=TILE, height=TILE,
                            highlightthickness=2, highlightbackground=BORDER,
                            cursor="hand2")
            card.grid(row=row_f, column=col_f, padx=5, pady=5)
            card.pack_propagate(False)
            card.grid_propagate(False)

            tk.Frame(card, bg=color, height=3).pack(fill="x")

            icon_img = load_icon(key, size=36)
            if icon_img:
                self._icon_refs[key] = icon_img
                icon_lbl = tk.Label(card, image=icon_img,
                                    bg=BG_CARD, cursor="hand2")
            else:
                icon_lbl = tk.Label(card, text=emoji,
                                    font=("Segoe UI Emoji", 22),
                                    bg=BG_CARD, cursor="hand2")
            icon_lbl.pack(expand=True)

            name_lbl = tk.Label(card, text=name,
                                font=("Segoe UI", 7, "bold"),
                                fg=TEXT_DIM, bg=BG_CARD,
                                cursor="hand2", wraplength=TILE-8)
            name_lbl.pack(pady=(0, 4))

            dot = tk.Label(card, text="●", font=("Segoe UI", 8),
                           fg=color, bg=BG_CARD)
            if key == (_state.get("active_effect") or "static"):
                dot.pack()
            else:
                dot.pack(); dot.pack_forget()

            if key in ("screen_sync", "screen_sweep"):
                bar = tk.Frame(card, bg=BG_CARD, height=3)
                bar.pack(fill="x")
                _widgets["screen_preview_bar"] = bar

            def _bind_tile(widget, k, card_ref):
                widget.bind("<Button-1>", lambda e, k=k: self._activate_effect(k))
                widget.bind("<Enter>",
                    lambda e, c=card_ref, col=color: c.config(highlightbackground=col))
                widget.bind("<Leave>",
                    lambda e, c=card_ref, k=k: c.config(
                        highlightbackground=color if k==_state.get("active_effect") else BORDER))
                for child in widget.winfo_children():
                    _bind_tile(child, k, card_ref)

            _bind_tile(card, key, card)
            self._effect_cards[key] = (card, None, dot, color)

        SPEED_H = (TILE + 10) * 2
        spd_col = tk.Frame(effects_row, bg=BG)
        spd_col.grid(row=0, column=1, sticky="ns", padx=(18, 0))

        tk.Label(spd_col, text="SPEED", font=("Consolas", 7),
                 fg=TEXT_DIM, bg=BG).pack()

        self._speed_var = tk.DoubleVar(value=_state.get("speed", 2.0))
        self._speed_lbl = tk.Label(spd_col, text="2.0×",
                                   font=("Consolas", 9, "bold"),
                                   fg=ACCENT, bg=BG)
        self._speed_lbl.pack(pady=(2, 4))

        tk.Scale(spd_col, variable=self._speed_var,
                 from_=3.0, to=0.1, resolution=0.05,
                 orient="vertical", length=SPEED_H, width=28,
                 bg=BG, fg=TEXT, highlightthickness=0,
                 troughcolor=BG_CARD, activebackground=ACCENT,
                 sliderrelief="flat", showvalue=False,
                 command=self._on_speed_change).pack()

        # ── PROFILES ──────────────────────────────────────────────────────────
        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(16, 0))
        tk.Label(body, text="PROFILES", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(10, 6))

        save_row = tk.Frame(body, bg=BG)
        save_row.pack(fill="x", pady=(0, 10))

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

        self._profile_list = tk.Frame(body, bg=BG)
        self._profile_list.pack(fill="x")
        self._refresh_profiles()

    # ── Color helpers ─────────────────────────────────────────────────────────

    def _update_kb(self, r, g, b):
        if not hasattr(self, "_kb_view"): return
        self._kb_view.set_color(r, g, b)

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
        if "r_label" in _widgets:
            _widgets["r_label"].config(text=str(r))
            _widgets["g_label"].config(text=str(g))
            _widgets["b_label"].config(text=str(b))
        if "draw_gradient" in _widgets:
            _widgets["draw_gradient"](r, g, b)
        self._update_kb(r,g,b)

    # ── Effects helpers ───────────────────────────────────────────────────────

    def _deactivate_all_effect_cards(self):
        if not hasattr(self, "_effect_cards"): return
        for k, (card, _, dot, color) in self._effect_cards.items():
            card.config(highlightbackground=BORDER)
            dot.pack_forget()

    def _on_speed_change(self, val):
        speed = float(val)
        _state["speed"] = speed
        _state.setdefault("effect_speeds", {})[_state.get("active_effect", "static")] = speed
        self._speed_lbl.config(text=f"{speed:.1f}×")
        self._schedule_save()
        t = _state.get("effect_thread")
        if t: t.speed = speed
        st = _state.get("screen_thread")
        if st: st.speed = speed

    def _activate_effect(self, key):
        _stop_all()
        self._deactivate_all_effect_cards()
        _state["active_effect"] = key
        speed = _state.setdefault("effect_speeds", {}).get(key, _state.get("speed", 2.0))
        _state["speed"] = float(speed)
        if hasattr(self, "_speed_var"):
            self._speed_var.set(_state["speed"])
        self._effect_frame_counter = 0
        self._last_effect_color = None
        if hasattr(self, "_hotkeys"):
            self._hotkeys.set_effect_index(key)

        if hasattr(self, "_effect_cards") and key in self._effect_cards:
            card, _, dot, color = self._effect_cards[key]
            card.config(highlightbackground=color)
            dot.pack()

        if key == "static":
            keyboard.set_colour(*_state["color"])
            self._schedule_save()
            return

        if key in ("screen_sync", "screen_sweep"):
            speed = self._speed_var.get() if hasattr(self,"_speed_var") else 2.0
            t = ScreenSampler(self.root, self._on_screen_color, mode=key, speed=speed)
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
        keyboard.set_colour(r,g,b)
        if "screen_preview_bar" in _widgets:
            _widgets["screen_preview_bar"].config(bg=_hex(r,g,b))
        if hasattr(self, "_wheel"):
            self._wheel.set_color(r, g, b)
        self._sync_color_widgets(r,g,b)

    def _effect_callback(self, r, g, b):
        _state["color"] = (r, g, b)
        if self._should_push_effect_color(r, g, b):
            keyboard.set_colour(r, g, b)
            self._last_effect_color = (r, g, b)

        frame = getattr(self, "_effect_frame_counter", 0) + 1
        self._effect_frame_counter = frame
        if frame % self._EFFECT_UI_SKIP_FRAMES != 0:
            return

        if hasattr(self, "_wheel"):
            self._wheel.set_color(r, g, b)
        self._sync_color_widgets(r, g, b)

    def _should_push_effect_color(self, r, g, b):
        prev = getattr(self, "_last_effect_color", None)
        if prev is None:
            return True
        pr, pg, pb = prev
        delta = abs(r - pr) + abs(g - pg) + abs(b - pb)
        return delta >= self._EFFECT_HW_DELTA_THRESHOLD

    def _apply_brightness(self, r, g, b):
        bri = _state.get("brightness", 255)
        f   = bri / 255.0
        return int(r * f), int(g * f), int(b * f)

    # ── Profiles helpers ──────────────────────────────────────────────────────

    def _save_profile(self):
        name = self._profile_name.get().strip()
        if not name or name == "Profile name…": return
        r,g,b = _state["color"]
        _state["profiles"][name] = {
            "color":      [r,g,b],
            "brightness": _widgets["bri_var"].get() if "bri_var" in _widgets else 200,
            "effect":     _state.get("active_effect"),
            "speed":      float(_state.get("speed", 2.0)),
        }
        save_profiles(_state["profiles"])
        self._profile_name.delete(0,"end")
        self._refresh_profiles()

    def _refresh_profiles(self):
        for w in self._profile_list.winfo_children(): w.destroy()
        if not _state["profiles"]:
            tk.Label(self._profile_list, text="No profiles yet.",
                     font=("Segoe UI", 10), fg=TEXT_DIM, bg=BG).pack(pady=10)
            return
        for name, data in _state["profiles"].items():
            r,g,b = data.get("color",[255,255,255])
            card  = self._card(self._profile_list)
            card.pack(fill="x", pady=3)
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
        speed = data.get("speed", 2.0)
        try:
            speed = max(0.1, min(3.0, float(speed)))
        except (TypeError, ValueError):
            speed = 2.0
        _state["speed"] = speed
        if hasattr(self, "_speed_var"):
            self._speed_var.set(speed)
        if hasattr(self, "_speed_lbl"):
            self._speed_lbl.config(text=f"{speed:.1f}×")
        self._schedule_save()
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
