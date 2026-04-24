"""
window/power_page.py
--------------------
Mixin: Power page.
"""

import tkinter as tk

from src.core.ec_state import load as load_ec_state, update as ec_update
from src.core.hardware_api import keyboard
from src.utils.profiles import (
    load_battery_charge_settings,
    save_battery_charge_settings,
    save_power_mode,
)

from .constants import (BG, BG_CARD, BORDER, TEXT, TEXT_DIM, ACCENT, ACCENT3)


class PowerPageMixin:

    def _build_power_page(self, parent):
        self._page_header(parent, "Power Mode", "Controls Laptop performance")

        scroll_host = tk.Frame(parent, bg=BG)
        scroll_host.pack(fill="both", expand=True)
        canvas_s = tk.Canvas(scroll_host, bg=BG, highlightthickness=0)
        vsb = tk.Scrollbar(scroll_host, orient="vertical", command=canvas_s.yview)
        body = tk.Frame(canvas_s, bg=BG)
        body.bind("<Configure>", lambda e: canvas_s.configure(scrollregion=canvas_s.bbox("all")))
        canvas_s.create_window((0, 0), window=body, anchor="nw")
        canvas_s.configure(yscrollcommand=vsb.set)
        canvas_s.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        def _on_wheel_power(e):
            x, y = canvas_s.winfo_rootx(), canvas_s.winfo_rooty()
            w, h = canvas_s.winfo_width(), canvas_s.winfo_height()
            if x <= e.x_root <= x + w and y <= e.y_root <= y + h:
                canvas_s.yview_scroll(-1 * (e.delta // 120), "units")

        self.root.bind("<MouseWheel>", _on_wheel_power, add="+")
        canvas_s.bind("<Destroy>", lambda e: self.root.unbind("<MouseWheel>"))

        body.configure(padx=32, pady=20)

        cards_row = tk.Frame(body, bg=BG)
        cards_row.pack(fill="x", pady=(0, 18))

        modes = [
            (keyboard.POWER_PERFORMANCE, "Performance", "Full CPU/GPU power", "#ffbc00"),
            (keyboard.POWER_ENTERTAINMENT, "Entertainment", "Balanced for media and light gaming", ACCENT),
            (keyboard.POWER_QUIET, "Quiet", "Low noise, reduced performance", "#50f000"),
            (keyboard.POWER_SAVING, "Power Saving", "Maximum battery life, minimal TDP", "#d59674"),
        ]

        self._power_cards = {}
        for mode_id, label, desc, color in modes:
            card = self._card(cards_row)
            card.pack(side="left", fill="both", expand=True, padx=5)

            inner = tk.Frame(card, bg=BG_CARD, padx=14, pady=14)
            inner.pack(fill="both", expand=True)

            tk.Frame(inner, bg=color, height=4).pack(fill="x", pady=(0, 12))

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(fill="both", expand=True)
            tk.Label(
                txt, text=label, font=("Segoe UI", 12, "bold"),
                fg=TEXT, bg=BG_CARD, anchor="center", justify="center"
            ).pack(fill="x")
            tk.Label(
                txt, text=desc, font=("Segoe UI", 9),
                fg=TEXT_DIM, bg=BG_CARD, anchor="center",
                justify="center", wraplength=160
            ).pack(fill="x", pady=(6, 0))

            dot = tk.Label(inner, text="●", font=("Segoe UI", 16), fg=color, bg=BG_CARD)
            dot.pack(pady=(10, 0))
            dot.pack_forget()

            self._power_cards[mode_id] = (card, dot, color)

            def _bind_power(widget, m):
                widget.bind("<Button-1>", lambda e, m=m: self._set_power_mode(m))
                for child in widget.winfo_children():
                    _bind_power(child, m)

            _bind_power(card, mode_id)

        self._battery_limit_lower = tk.IntVar(value=70)
        self._battery_limit_upper = tk.IntVar(value=80)
        self._battery_limit_syncing = False
        self._battery_drag_target = None
        self._battery_selected_mode = "recommended"
        self._battery_mode_cards = {}
        self._battery_mode_title = {}

        battery_card = self._card(body)
        battery_card.pack(fill="both", expand=True, pady=(8, 0))

        battery_inner = tk.Frame(battery_card, bg=BG_CARD, padx=24, pady=20)
        battery_inner.pack(fill="both", expand=True)

        tk.Label(
            battery_inner,
            text="BATTERY CHARGE OPTIONS",
            font=("Consolas", 9, "bold"),
            fg=TEXT_DIM,
            bg=BG_CARD,
        ).pack(anchor="w")

        hero = tk.Frame(battery_inner, bg=BG_CARD)
        hero.pack(fill="both", expand=True, pady=(12, 0))

        left = tk.Frame(hero, bg=BG_CARD)
        left.pack(side="left", fill="both", expand=True, padx=(0, 18))

        right = tk.Frame(hero, bg=BG_CARD, width=280)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        mode_panel = tk.Frame(left, bg=BG_CARD)
        mode_panel.pack(fill="x", pady=(6, 10))

        self._build_battery_mode_card(
            mode_panel,
            "max",
            "Maximum Battery Charge",
            "Keep charging to 100% capacity.",
            lambda: self._apply_battery_charge_limit(95, 100, selected_mode="max"),
        )
        self._build_battery_mode_card(
            mode_panel,
            "recommended",
            "Recommended Battery Charge",
            "Charge below 70% and stop at 80%.",
            lambda: self._apply_battery_charge_limit(70, 80, selected_mode="recommended"),
        )
        self._build_battery_mode_card(
            mode_panel,
            "custom",
            "Custom Battery Charge",
            "Set the start and stop charge thresholds.",
            self._select_custom_battery_mode,
        )

        custom_panel = tk.Frame(left, bg=BG_CARD)
        custom_panel.pack(fill="both", expand=True, pady=(6, 0))

        self._battery_limit_status_lbl = tk.Label(
            custom_panel,
            text="Custom Battery Charge",
            font=("Segoe UI", 16, "bold"),
            fg=ACCENT3,
            bg=BG_CARD,
            anchor="w",
        )
        self._battery_limit_status_lbl.pack(anchor="w")

        self._battery_limit_hint_lbl = tk.Label(
            custom_panel,
            text="Set the start and stop charge threshold.",
            font=("Segoe UI", 10),
            fg=TEXT,
            bg=BG_CARD,
            anchor="w",
        )
        self._battery_limit_hint_lbl.pack(anchor="w", pady=(4, 12))

        self._battery_custom_panel = tk.Frame(custom_panel, bg=BG_CARD)
        self._battery_custom_panel.pack(fill="both", expand=True)

        values_row = tk.Frame(self._battery_custom_panel, bg=BG_CARD)
        values_row.pack(fill="x")

        self._lower_value_lbl = self._build_big_value_block(
            values_row,
            "Start charging when capacity is under",
            self._battery_limit_lower.get(),
        )
        self._upper_value_lbl = self._build_big_value_block(
            values_row,
            "Stop charging when capacity reaches",
            self._battery_limit_upper.get(),
        )

        gauge_row = tk.Frame(self._battery_custom_panel, bg=BG_CARD)
        gauge_row.pack(fill="x", pady=(6, 0))

        self._battery_gauge = tk.Canvas(
            gauge_row,
            width=420,
            height=130,
            bg=BG_CARD,
            highlightthickness=0,
            bd=0,
        )
        self._battery_gauge.pack(side="left", padx=(0, 18))
        self._battery_gauge.bind("<Button-1>", self._on_battery_gauge_press)
        self._battery_gauge.bind("<B1-Motion>", self._on_battery_gauge_drag)
        self._battery_gauge.bind("<ButtonRelease-1>", self._on_battery_gauge_release)

        sliders = tk.Frame(gauge_row, bg=BG_CARD)
        sliders.pack(side="left", fill="both", expand=True)

        self._lower_drag_lbl = tk.Label(
            sliders,
            text="Start charging below 70%",
            font=("Segoe UI", 10, "bold"),
            fg=ACCENT3,
            bg=BG_CARD,
            anchor="w",
        )
        self._lower_drag_lbl.pack(anchor="w", pady=(4, 6))

        self._upper_drag_lbl = tk.Label(
            sliders,
            text="Stop charging at 80%",
            font=("Segoe UI", 10, "bold"),
            fg=TEXT,
            bg=BG_CARD,
            anchor="w",
        )
        self._upper_drag_lbl.pack(anchor="w", pady=(0, 10))

        self._battery_canvas = tk.Canvas(
            right,
            width=220,
            height=320,
            bg=BG_CARD,
            highlightthickness=0,
            bd=0,
        )
        self._battery_canvas.pack(anchor="n", pady=(20, 10))

        self._battery_title_lbl = tk.Label(
            right,
            text="Battery status unavailable",
            font=("Segoe UI", 12, "bold"),
            fg=TEXT,
            bg=BG_CARD,
            anchor="center",
        )
        self._battery_title_lbl.pack(fill="x")

        self._battery_detail_lbl = tk.Label(
            right,
            text="Waiting for power data",
            font=("Segoe UI", 10),
            fg=TEXT_DIM,
            bg=BG_CARD,
            anchor="center",
            justify="center",
            wraplength=240,
        )
        self._battery_detail_lbl.pack(fill="x", pady=(4, 0))

        self._battery_pct_lbl = tk.Label(
            right,
            text="--%",
            font=("Consolas", 28, "bold"),
            fg=TEXT,
            bg=BG_CARD,
            anchor="center",
        )
        self._battery_pct_lbl.pack(fill="x", pady=(10, 0))

        limit_state = load_battery_charge_settings()
        self._battery_saved_settings = dict(limit_state)
        lower = int(limit_state.get("battery_charge_lower", 50))
        upper = int(limit_state.get("battery_charge_upper", 70))
        self._set_battery_limit_preview(lower, upper, limit_state.get("battery_charge_mode", "recommended"))
        self._render_battery_status()

        try:
            self._set_power_mode(keyboard.get_power_mode(), write=False)
        except Exception:
            pass

    def _build_battery_mode_card(self, parent, key, title, desc, callback):
        card = tk.Frame(
            parent,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=14,
            pady=12,
            cursor="hand2",
        )
        card.pack(fill="x", pady=5)

        row = tk.Frame(card, bg=BG_CARD, cursor="hand2")
        row.pack(fill="x")

        bullet = tk.Label(row, text="□", font=("Consolas", 11, "bold"), fg=TEXT_DIM, bg=BG_CARD, cursor="hand2")
        bullet.pack(side="left", padx=(0, 10))

        text_wrap = tk.Frame(row, bg=BG_CARD, cursor="hand2")
        text_wrap.pack(side="left", fill="both", expand=True)

        title_lbl = tk.Label(
            text_wrap, text=title, font=("Segoe UI", 11, "bold"),
            fg=TEXT_DIM, bg=BG_CARD, anchor="w", cursor="hand2"
        )
        title_lbl.pack(fill="x")
        desc_lbl = tk.Label(
            text_wrap, text=desc, font=("Segoe UI", 9),
            fg=TEXT, bg=BG_CARD, anchor="w", justify="left", cursor="hand2"
        )
        desc_lbl.pack(fill="x", pady=(4, 0))

        self._battery_mode_cards[key] = (card, bullet)
        self._battery_mode_title[key] = title_lbl

        clickable = [card, row, bullet, text_wrap, title_lbl, desc_lbl]
        for widget in clickable:
            widget.bind("<Button-1>", lambda e, cb=callback: cb(), add="+")

    def _build_big_value_block(self, parent, label, value):
        wrap = tk.Frame(parent, bg=BG_CARD)
        wrap.pack(side="left", fill="x", expand=True, padx=(0, 18))
        tk.Label(
            wrap, text=label, font=("Segoe UI", 10),
            fg=TEXT, bg=BG_CARD, anchor="center", justify="center"
        ).pack(fill="x")
        value_lbl = tk.Label(
            wrap, text=str(value), font=("Consolas", 24, "bold"),
            fg=ACCENT3, bg=BG_CARD
        )
        value_lbl.pack(pady=(4, 0))
        return value_lbl

    def _set_power_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._power_cards.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(pady=(10, 0))
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()
        if write:
            save_power_mode(mode_id)
            keyboard.set_power_mode(mode_id)

    def _render_battery_status(self):
        if not hasattr(self, "_battery_canvas"):
            return

        canvas = self._battery_canvas
        canvas.delete("all")

        pct = self._battery_pct
        on_ac = self._on_ac

        if pct is None:
            title = "Battery status unavailable"
            detail = "Waiting for power data"
            pct_text = "--%"
            fill_color = TEXT_DIM
        else:
            title = "Plugged in" if on_ac else "On battery"
            detail = "" if on_ac else "Running on battery power"
            pct_text = f"{pct}%"
            if pct <= 20:
                fill_color = "#f87171"
            elif pct <= 50:
                fill_color = "#fb923c"
            else:
                fill_color = ACCENT3
            if on_ac:
                fill_color = ACCENT3

        if on_ac:
            canvas.create_text(110, 18, text="⚡ Plugged in", fill=ACCENT3, font=("Segoe UI", 12, "bold"))
        elif pct is not None:
            canvas.create_text(110, 18, text="Battery mode", fill=TEXT_DIM, font=("Segoe UI", 12))

        x1, y1, x2, y2 = 62, 42, 158, 270
        tip_x1, tip_y1, tip_x2, tip_y2 = 88, 28, 132, 42

        canvas.create_rectangle(x1, y1, x2, y2, outline="#9296a3", width=2)
        canvas.create_rectangle(tip_x1, tip_y1, tip_x2, tip_y2, outline="#9296a3", width=2)
        canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 3, outline=BORDER)

        if pct is not None and pct > 0:
            usable = y2 - y1 - 12
            level_height = int(usable * max(0, min(100, pct)) / 100)
            if level_height > 0:
                fill_top = y2 - 6 - level_height
                canvas.create_rectangle(
                    x1 + 6, fill_top, x2 - 6, y2 - 6,
                    outline="", fill=fill_color
                )
                for i in range(0, level_height, 6):
                    yy = y2 - 6 - i
                    canvas.create_line(
                        x1 + 6, yy, x2 - 6, yy,
                        fill="#ffffff", stipple="gray50"
                    )

        canvas.create_text(
            110, 156,
            text=pct_text,
            fill=TEXT,
            font=("Consolas", 28, "bold"),
        )

        self._battery_title_lbl.config(text=title)
        self._battery_detail_lbl.config(text=detail)
        self._battery_pct_lbl.config(text=pct_text, fg=fill_color if pct is not None else TEXT)

    def _render_battery_limit_gauge(self, lower, upper):
        if not hasattr(self, "_battery_gauge"):
            return

        canvas = self._battery_gauge
        canvas.delete("all")

        x1 = 28
        x2 = 392
        y = 72
        track_h = 12

        canvas.create_line(x1, y, x2, y, fill="#2f3342", width=track_h, capstyle=tk.ROUND)

        lower_x = self._battery_value_to_x(lower)
        upper_x = self._battery_value_to_x(upper)
        canvas.create_line(lower_x, y, upper_x, y, fill=ACCENT3, width=track_h, capstyle=tk.ROUND)

        for tick in range(0, 101, 10):
            tx = self._battery_value_to_x(tick)
            tick_len = 12 if tick not in (0, 100) else 16
            canvas.create_line(tx, y - tick_len, tx, y + tick_len, fill=TEXT if tick >= 40 else TEXT_DIM, width=2)
            canvas.create_text(tx, y + 26, text=str(tick), fill=TEXT_DIM, font=("Segoe UI", 9))

        self._battery_scale_bounds = (x1, x2, y)
        self._battery_lower_handle = self._draw_scale_handle(canvas, lower_x, y, "#d9d9d9")
        self._battery_upper_handle = self._draw_scale_handle(canvas, upper_x, y, "#ffffff")

        canvas.create_text(210, 108, text=f"HOLD RANGE  {lower}% - {upper}%", fill=ACCENT3, font=("Consolas", 13, "bold"))

    def _draw_scale_handle(self, canvas, x, y, color):
        canvas.create_line(x, y - 20, x, y + 20, fill=color, width=4)
        canvas.create_oval(x - 8, y - 8, x + 8, y + 8, fill=color, outline=BG)
        return (x, y)

    def _battery_value_to_x(self, value):
        x1, x2, _ = getattr(self, "_battery_scale_bounds", (28, 392, 72))
        return x1 + ((int(value) / 100.0) * (x2 - x1))

    def _point_to_battery_value(self, x, y):
        x1, x2, _ = getattr(self, "_battery_scale_bounds", (28, 392, 72))
        clamped = max(x1, min(x2, x))
        raw = ((clamped - x1) / float(x2 - x1)) * 100.0
        stepped = int(round(raw / 10.0) * 10)
        return max(0, min(100, stepped))

    def _distance_sq(self, p1, p2):
        return (p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2

    def _on_battery_gauge_press(self, event):
        lower_handle = getattr(self, "_battery_lower_handle", None)
        upper_handle = getattr(self, "_battery_upper_handle", None)
        if not lower_handle or not upper_handle:
            return

        point = (event.x, event.y)
        lower_dist = self._distance_sq(point, lower_handle)
        upper_dist = self._distance_sq(point, upper_handle)
        self._battery_drag_target = "lower" if lower_dist <= upper_dist else "upper"
        self._update_battery_limit_from_point(event.x, event.y)

    def _on_battery_gauge_drag(self, event):
        if not self._battery_drag_target:
            return
        self._update_battery_limit_from_point(event.x, event.y)

    def _on_battery_gauge_release(self, event):
        had_drag_target = self._battery_drag_target is not None
        self._battery_drag_target = None
        if had_drag_target:
            self._apply_custom_battery_charge_limit()

    def _update_battery_limit_from_point(self, x, y):
        value = self._point_to_battery_value(x, y)
        lower = self._battery_limit_lower.get()
        upper = self._battery_limit_upper.get()

        if self._battery_drag_target == "lower":
            lower = min(value, upper - 10)
        elif self._battery_drag_target == "upper":
            upper = max(value, lower + 10)
        else:
            return

        self._set_battery_limit_preview(lower, upper, "custom")

    def _set_battery_limit_preview(self, lower, upper, mode="custom"):
        lower = max(0, min(90, int(round(int(lower) / 10.0) * 10)))
        upper = max(lower + 10, min(100, int(round(int(upper) / 10.0) * 10)))
        self._battery_limit_syncing = True
        try:
            self._battery_limit_lower.set(lower)
            self._battery_limit_upper.set(upper)
        finally:
            self._battery_limit_syncing = False

        self._lower_value_lbl.config(text=str(lower))
        self._upper_value_lbl.config(text=str(upper))
        if hasattr(self, "_lower_drag_lbl"):
            self._lower_drag_lbl.config(text=f"Start charging below {lower}%")
        if hasattr(self, "_upper_drag_lbl"):
            self._upper_drag_lbl.config(text=f"Stop charging at {upper}%")
        self._render_battery_limit_gauge(lower, upper)

        if mode == "max":
            title = "Maximum Battery Charge"
            hint = "Keep the battery available for long unplugged sessions."
            selected = "max"
        elif mode == "recommended":
            title = "Recommended Battery Charge"
            hint = "Balanced range for keeping the battery healthier over time."
            selected = "recommended"
        else:
            title = "Custom Battery Charge"
            hint = f"Charge starts below {lower}% and stops when it reaches {upper}%."
            selected = "custom"

        self._battery_selected_mode = selected
        self._battery_limit_status_lbl.config(text=title)
        self._battery_limit_hint_lbl.config(text=hint)
        self._set_battery_mode_selection(selected)
        if hasattr(self, "_battery_custom_panel"):
            if selected == "custom":
                self._battery_custom_panel.pack(fill="both", expand=True)
            else:
                self._battery_custom_panel.pack_forget()


    def _set_battery_mode_selection(self, selected):
        for key, (card, bullet) in self._battery_mode_cards.items():
            active = key == selected
            card.config(highlightbackground=ACCENT3 if active else BORDER, bg=BG_CARD)
            bullet.config(text="▣" if active else "□", fg=ACCENT3 if active else TEXT_DIM)
            self._battery_mode_title[key].config(fg=ACCENT3 if active else TEXT_DIM)

    def _select_custom_battery_mode(self):
        saved = getattr(self, "_battery_saved_settings", {})
        self._set_battery_limit_preview(
            int(saved.get("battery_charge_custom_lower", self._battery_limit_lower.get())),
            int(saved.get("battery_charge_custom_upper", self._battery_limit_upper.get())),
            "custom",
        )

    def _on_battery_lower_changed(self, value):
        if getattr(self, "_battery_limit_syncing", False):
            return
        lower = int(value)
        upper = self._battery_limit_upper.get()
        if lower >= upper:
            upper = min(100, lower + 1)
            self._battery_limit_upper.set(upper)
        self._set_battery_limit_preview(lower, upper, "custom")

    def _on_battery_upper_changed(self, value):
        if getattr(self, "_battery_limit_syncing", False):
            return
        upper = int(value)
        lower = self._battery_limit_lower.get()
        if upper <= lower:
            lower = max(0, upper - 10)
            self._battery_limit_lower.set(lower)
        self._set_battery_limit_preview(lower, upper, "custom")

    def _apply_custom_battery_charge_limit(self):
        self._apply_battery_charge_limit(
            self._battery_limit_lower.get(),
            self._battery_limit_upper.get(),
            selected_mode="custom",
        )

    def _apply_battery_charge_limit(self, lower, upper, selected_mode=None):
        try:
            result = keyboard.set_battery_charge_limit(lower, upper)
            if isinstance(result, dict) and int(result.get("result", 0)) < 0:
                self._battery_limit_status_lbl.config(text="Battery limiter unavailable")
                self._battery_limit_hint_lbl.config(text="The OEM DLL is not available on this system.")
                return

            lower = int(result.get("lower", lower)) if isinstance(result, dict) else int(lower)
            upper = int(result.get("upper", upper)) if isinstance(result, dict) else int(upper)
            mode = result.get("mode", "custom") if isinstance(result, dict) else "custom"
            if selected_mode is not None:
                mode = selected_mode

            ec_update(
                battery_charge_enabled=True,
                battery_charge_lower=lower,
                battery_charge_upper=upper,
                battery_charge_mode=mode,
            )
            settings_update = {
                "battery_charge_enabled": True,
                "battery_charge_lower": lower,
                "battery_charge_upper": upper,
                "battery_charge_mode": mode,
            }
            if mode == "custom":
                settings_update["battery_charge_custom_lower"] = lower
                settings_update["battery_charge_custom_upper"] = upper
            save_battery_charge_settings(settings_update)
            self._battery_saved_settings = load_battery_charge_settings()
            self._set_battery_limit_preview(lower, upper, mode)
        except Exception as exc:
            self._battery_limit_status_lbl.config(text="Failed to apply battery limiter")
            self._battery_limit_hint_lbl.config(text=str(exc))

    def _poll_power_mode(self):
        try:
            cur = keyboard.get_power_mode()
            self._set_power_mode(cur, write=False)
        except Exception:
            pass
        self._power_poll = self.root.after(3000, self._poll_power_mode)
