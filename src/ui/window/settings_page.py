"""
window/settings_page.py
-----------------------
Mixin: Settings page. Taken verbatim from main_window.py.
"""

import ctypes
import tkinter as tk

from src.core.hardware_api import keyboard
from src.utils.profiles import save_idle_settings, load_app_setting, save_app_setting

from .constants import (BG, BG_CARD, BG_PANEL, BORDER,
                         ACCENT, TEXT, TEXT_DIM)


class SettingsPageMixin:

    def _build_settings_page(self, parent):
        self._page_header(parent, "Settings", "")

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

        def _on_wheel_settings(e):
            x, y = canvas_s.winfo_rootx(), canvas_s.winfo_rooty()
            w, h = canvas_s.winfo_width(), canvas_s.winfo_height()
            if x <= e.x_root <= x+w and y <= e.y_root <= y+h:
                canvas_s.yview_scroll(-1*(e.delta//120), "units")

        self.root.bind("<MouseWheel>", _on_wheel_settings, add="+")
        canvas_s.bind("<Destroy>", lambda e: self.root.unbind("<MouseWheel>"))

        body = tk.Frame(inner, bg=BG, padx=32, pady=20)
        body.pack(fill="both", expand=True)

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

        boot_effect_enabled = load_app_setting("boot_effect_enabled", True)
        if not isinstance(boot_effect_enabled, bool):
            boot_effect_enabled = True

        def _on_boot_effect(on):
            save_app_setting("boot_effect_enabled", bool(on))
            keyboard.override_boot_effect(not on)

        toggle_row("Boot Effect", "Show RGB animation on laptop startup",
                   boot_effect_enabled, _on_boot_effect)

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
        saved_sleep_timer = load_app_setting("sleep_timer", 0)
        try:
            saved_sleep_timer = max(0, min(600, int(saved_sleep_timer)))
        except (TypeError, ValueError):
            saved_sleep_timer = 0
        saved_sleep_timer = round(saved_sleep_timer / 10) * 10
        self._timer_var = tk.IntVar(value=saved_sleep_timer)
        self._timer_lbl = tk.Label(timer_right, text="Off",
                                    font=("Consolas",11,"bold"), fg=TEXT_DIM, bg=BG_CARD, width=6)
        self._timer_lbl.pack()
        def _on_timer(val):
            v = int(float(val))
            save_app_setting("sleep_timer", v)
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
        tk.Label(body, text="IDLE & POWER", font=("Consolas",8),
                 fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0,6))

        def _on_battery_ps(on):
            self._idle_cfg["battery_powersave"] = on
            save_idle_settings(self._idle_cfg)

        toggle_row("Power-save on Battery",
                   "Switch to power saving mode when unplugged",
                   self._idle_cfg.get("battery_powersave", True),
                   _on_battery_ps)

        def _on_idle_rgb(on):
            self._idle_cfg["idle_rgb_enabled"] = on
            save_idle_settings(self._idle_cfg)
            if hasattr(self, "_idle_monitor"):
                self._idle_monitor.enabled = on

        toggle_row("Idle RGB Control",
                   "Dim then turn off keyboard when idle",
                   self._idle_cfg.get("idle_rgb_enabled", True),
                   _on_idle_rgb)

        def _slider_row(parent, label, key, lo, hi, unit, default):
            card = self._card(parent)
            card.pack(fill="x", pady=5)
            inner = tk.Frame(card, bg=BG_CARD, padx=18, pady=10)
            inner.pack(fill="x")
            tk.Label(inner, text=label, font=("Segoe UI", 11, "bold"),
                     fg=TEXT, bg=BG_CARD, anchor="w").pack(side="left")
            val_lbl = tk.Label(inner, text=f"{self._idle_cfg.get(key, default)}{unit}",
                               font=("Consolas", 10, "bold"), fg=ACCENT, bg=BG_CARD, width=7)
            val_lbl.pack(side="right")
            var = tk.IntVar(value=self._idle_cfg.get(key, default))
            def _upd(v):
                iv = int(float(v))
                val_lbl.config(text=f"{iv}{unit}")
                self._idle_cfg[key] = iv
                save_idle_settings(self._idle_cfg)
                if hasattr(self, "_idle_monitor"):
                    setattr(self._idle_monitor, key, iv)
            tk.Scale(inner, variable=var, from_=lo, to=hi, resolution=5,
                     orient="horizontal", length=180,
                     bg=BG_CARD, fg=TEXT, highlightthickness=0,
                     troughcolor=BG_PANEL, activebackground=ACCENT,
                     sliderrelief="flat", showvalue=False,
                     command=_upd).pack(side="right", padx=(0,8))

        _slider_row(body, "Dim after",  "idle_t1",  10,  600, "s", 60)
        _slider_row(body, "Off after",  "idle_t2",  30, 1800, "s", 300)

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

    def _get_update_status(self) -> str:
        try:
            from src.utils.updater import get_last_check, LOCAL_VERSION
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
            from src.utils.updater import check_for_updates, prompt_and_update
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
