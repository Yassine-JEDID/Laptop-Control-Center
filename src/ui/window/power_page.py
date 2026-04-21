"""
window/power_page.py
--------------------
Mixin: Power page. Taken verbatim from main_window.py.
"""

import tkinter as tk

from src.core.dll_bridge import keyboard

from .constants import (BG, BG_CARD, BORDER, TEXT, TEXT_DIM, ACCENT)


class PowerPageMixin:

    def _build_power_page(self, parent):
        self._page_header(parent, "Power Mode", "Controls Laptop performance")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=32, pady=20)

        cards_row = tk.Frame(body, bg=BG)
        cards_row.pack(fill="x", pady=(0, 18))

        MODES = [
            (keyboard.POWER_PERFORMANCE,   "Performance",  "Full CPU/GPU power",                  "#ffbc00"),
            (keyboard.POWER_ENTERTAINMENT, "Entertainment","Balanced for media and light gaming",  ACCENT),
            (keyboard.POWER_QUIET,         "Quiet",        "Low noise, reduced performance",       "#50f000"),
            (keyboard.POWER_SAVING,        "Power Saving", "Maximum battery life, minimal TDP",   "#d59674"),
        ]

        self._power_cards = {}
        for mode_id, label, desc, color in MODES:
            card = self._card(cards_row)
            card.pack(side="left", fill="both", expand=True, padx=5)

            inner = tk.Frame(card, bg=BG_CARD, padx=14, pady=14)
            inner.pack(fill="both", expand=True)

            tk.Frame(inner, bg=color, height=4).pack(fill="x", pady=(0, 12))

            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 12, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="center",
                     justify="center").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9),
                     fg=TEXT_DIM, bg=BG_CARD, anchor="center",
                     justify="center", wraplength=160).pack(fill="x", pady=(6, 0))

            dot = tk.Label(inner, text="●", font=("Segoe UI", 16),
                           fg=color, bg=BG_CARD)
            dot.pack(pady=(10, 0))
            dot.pack_forget()

            self._power_cards[mode_id] = (card, dot, color)

            def _bind_power(widget, m):
                widget.bind("<Button-1>", lambda e, m=m: self._set_power_mode(m))
                for child in widget.winfo_children():
                    _bind_power(child, m)
            _bind_power(card, mode_id)

        battery_card = self._card(body)
        battery_card.pack(fill="x", pady=(8, 0))

        battery_inner = tk.Frame(battery_card, bg=BG_CARD, padx=24, pady=18)
        battery_inner.pack(fill="x")

        tk.Label(battery_inner, text="BATTERY", font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG_CARD).pack(anchor="w")

        battery_row = tk.Frame(battery_inner, bg=BG_CARD)
        battery_row.pack(fill="x", pady=(10, 0))

        self._battery_canvas = tk.Canvas(
            battery_row,
            width=220,
            height=92,
            bg=BG_CARD,
            highlightthickness=0,
            bd=0,
        )
        self._battery_canvas.pack(side="left")

        battery_text = tk.Frame(battery_row, bg=BG_CARD)
        battery_text.pack(side="left", fill="both", expand=True, padx=(18, 0))

        self._battery_title_lbl = tk.Label(
            battery_text,
            text="Battery status unavailable",
            font=("Segoe UI", 12, "bold"),
            fg=TEXT,
            bg=BG_CARD,
            anchor="w",
        )
        self._battery_title_lbl.pack(fill="x")

        self._battery_detail_lbl = tk.Label(
            battery_text,
            text="Waiting for power data",
            font=("Segoe UI", 9),
            fg=TEXT_DIM,
            bg=BG_CARD,
            anchor="w",
        )
        self._battery_detail_lbl.pack(fill="x", pady=(4, 0))

        self._battery_pct_lbl = tk.Label(
            battery_text,
            text="--%",
            font=("Consolas", 22, "bold"),
            fg=TEXT,
            bg=BG_CARD,
            anchor="w",
        )
        self._battery_pct_lbl.pack(fill="x", pady=(10, 0))

        self._render_battery_status()

        try:
            self._set_power_mode(keyboard.get_power_mode(), write=False)
        except Exception:
            pass

    def _set_power_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._power_cards.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(pady=(10, 0))
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()
        if write:
            keyboard.set_power_mode(mode_id)

    def _render_battery_status(self):
        if not hasattr(self, "_battery_canvas"):
            return

        canvas = self._battery_canvas
        canvas.delete("all")

        pct = self._battery_pct
        on_ac = self._on_ac

        x1, y1, x2, y2 = 18, 18, 190, 74
        tip_x1, tip_y1, tip_x2, tip_y2 = 190, 34, 202, 58

        fill_color = TEXT_DIM
        if pct is not None:
            if pct <= 20:
                fill_color = "#f87171"
            elif pct <= 50:
                fill_color = "#fb923c"
            else:
                fill_color = "#4ade80"
        if on_ac:
            fill_color = ACCENT

        canvas.create_rectangle(x1, y1, x2, y2, outline=BORDER, width=2)
        canvas.create_rectangle(tip_x1, tip_y1, tip_x2, tip_y2, outline=BORDER, width=2)

        if pct is not None and pct > 0:
            usable = x2 - x1 - 10
            level_width = max(8, int(usable * max(0, min(100, pct)) / 100))
            canvas.create_rectangle(
                x1 + 5, y1 + 5, x1 + 5 + level_width, y2 - 5,
                outline="", fill=fill_color
            )

        if on_ac:
            canvas.create_polygon(
                104, 24,
                84, 50,
                104, 50,
                92, 68,
                124, 40,
                104, 40,
                fill="white",
                outline="",
            )

        if pct is None:
            title = "Battery status unavailable"
            detail = "Waiting for power data"
            pct_text = "--%"
        else:
            title = "Charging" if on_ac else "On battery"
            detail = "External power connected" if on_ac else "Running on battery power"
            pct_text = f"{pct}%"

        self._battery_title_lbl.config(text=title)
        self._battery_detail_lbl.config(text=detail)
        self._battery_pct_lbl.config(text=pct_text, fg=fill_color if pct is not None else TEXT)

    def _poll_power_mode(self):
        try:
            cur = keyboard.get_power_mode()
            self._set_power_mode(cur, write=False)
        except Exception:
            pass
        self._power_poll = self.root.after(3000, self._poll_power_mode)
