"""
main_window.py
--------------
Control Center UI — sidebar navigation, no ttk notebook.
Taken verbatim from source. Page logic lives in window/ mixins.
"""

import tkinter as tk
import ctypes
import math
import traceback
import os
import sys

from src.core.hardware_api  import keyboard
import src.core.dll_bridge as _dll_bridge
from src.core.ec_state       import load as load_ec_state, update as ec_update
from src.utils.profiles      import (
    load_profiles,
    load_last_state,
    save_last_state,
    load_idle_settings,
    save_idle_settings,
    load_app_setting,
    load_power_mode,
    save_battery_charge_settings,
)

from src.ui.window.constants   import (BG, BG_PANEL, BG_CARD, BG_HOVER,
                                 ACCENT, ACCENT2, TEXT, TEXT_DIM,
                                 BORDER, SIDEBAR_W, WIN_W, WIN_H)
from src.ui.window.state       import _state, _widgets, _clamp, _stop_all
from src.ui.window.keyboard_page  import KeyboardPageMixin
from src.ui.window.power_page     import PowerPageMixin
from src.ui.window.fan_page       import FanPageMixin
from src.ui.window.settings_page  import SettingsPageMixin


class MainWindow(KeyboardPageMixin,
                 PowerPageMixin,
                 FanPageMixin,
                 SettingsPageMixin):

    def __init__(self, root: tk.Tk):
        self.root = root
        _dll_bridge.set_tk_root(root)
        _state["profiles"] = load_profiles()
        self._save_timer   = None
        self._active_page  = None
        self._page_frames  = {}
        self._nav_btns     = {}
        self._power_poll   = None
        self._fan_poll     = None
        self._icon_refs    = {}

        # ── idle / power state ────────────────────────────────────────────────
        idle_cfg = load_idle_settings()
        self._idle_cfg            = idle_cfg
        self._rgb_idle_state      = "active"
        self._pre_idle_effect     = None
        self._on_ac               = None
        self._battery_pct         = None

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
        try:
            _state["speed"] = max(0.1, min(3.0, float(last.get("speed", 2.0))))
        except (TypeError, ValueError):
            _state["speed"] = 2.0
        _state["effect_speeds"] = {
            str(k): max(0.1, min(3.0, float(v)))
            for k, v in (last.get("effect_speeds", {}) or {}).items()
            if isinstance(v, (int, float))
        }

        keyboard.set_colour(*_state["color"])
        keyboard.set_brightness(0)
        keyboard.turn_sleep_timer_off()
        boot_effect_enabled = load_app_setting("boot_effect_enabled", True)
        keyboard.override_boot_effect(not bool(boot_effect_enabled))

        sleep_timer = load_app_setting("sleep_timer", 0)
        try:
            sleep_timer = max(0, min(600, int(sleep_timer)))
        except (TypeError, ValueError):
            sleep_timer = 0
        if sleep_timer > 0:
            keyboard.set_sleep_timer(round(sleep_timer / 10) * 10)

        self._restore_battery_charge_limit()

        self._build_ui()
        self._bind_shortcuts()
        self._show_page("keyboard")

        if last.get("effect") and last["effect"] not in (None, "static"):
            self.root.after(200, lambda: self._activate_effect(last["effect"]))

        self.root.after(400, self._restore_brightness)

        # ── start monitors ────────────────────────────────────────────────────
        from src.utils.power_monitor import PowerMonitor, IdleMonitor

        self._power_monitor = PowerMonitor(
            root,
            on_ac_change      = self._on_ac_changed,
            on_battery_change = self._on_battery_changed,
        )
        self._power_monitor.start()

        self._idle_monitor = IdleMonitor(
            root,
            idle_t1          = idle_cfg["idle_t1"],
            idle_t2          = idle_cfg["idle_t2"],
            on_state_change  = self._on_rgb_idle_state,
            enabled          = idle_cfg["idle_rgb_enabled"],
        )
        self._idle_monitor.start()

    def _remember_battery_charge_limit(self, lower, upper, mode):
        lower = int(lower)
        upper = int(upper)
        mode = str(mode or "custom")
        ec_update(
            battery_charge_enabled=True,
            battery_charge_lower=lower,
            battery_charge_upper=upper,
            battery_charge_mode=mode,
        )
        settings = {
            "battery_charge_enabled": True,
            "battery_charge_lower": lower,
            "battery_charge_upper": upper,
            "battery_charge_mode": mode,
        }
        if mode == "custom":
            settings["battery_charge_custom_lower"] = lower
            settings["battery_charge_custom_upper"] = upper
        save_battery_charge_settings(settings)

    def _restore_battery_charge_limit(self):
        try:
            state = load_ec_state()
            if state.get("battery_charge_enabled"):
                lower = int(state.get("battery_charge_lower", 70))
                upper = int(state.get("battery_charge_upper", 80))
                mode = state.get("battery_charge_mode", "custom")
                result = keyboard.set_battery_charge_limit(lower, upper)
                if isinstance(result, dict) and int(result.get("result", 0)) < 0:
                    return
                self._remember_battery_charge_limit(lower, upper, mode)
                return

            discovered = keyboard.get_battery_charge_limit()
            if isinstance(discovered, dict) and discovered.get("enabled"):
                print(
                    "[BATTERY] Discovered limiter from "
                    f"{discovered.get('source', 'dll')}: "
                    f"{discovered.get('lower')}-{discovered.get('upper')} "
                    f"({discovered.get('mode', 'custom')})"
                )
                self._remember_battery_charge_limit(
                    discovered.get("lower", 70),
                    discovered.get("upper", 80),
                    discovered.get("mode", "custom"),
                )
        except Exception as exc:
            print(f"[BATTERY] limiter restore/discovery failed: {exc}")

    @staticmethod
    def _report_tk_exception(exc_type, exc_value, exc_tb):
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

    # ── Power / battery callbacks ─────────────────────────────────────────────

    def _on_ac_changed(self, on_ac: bool):
        self._on_ac = on_ac
        self._update_battery_ui()
        if self._idle_cfg.get("battery_powersave", True):
            if on_ac:
                keyboard.set_power_mode(load_power_mode())
            else:
                keyboard.set_power_mode(keyboard.POWER_SAVING)
        if self._active_page == "power":
            try:
                self._set_power_mode(keyboard.get_power_mode(), write=False)
            except Exception:
                pass

    def _on_battery_changed(self, pct):
        self._battery_pct = pct
        self._update_battery_ui()

    def _update_battery_ui(self):
        if not hasattr(self, "_batt_lbl"):
            return
        pct   = self._battery_pct
        on_ac = self._on_ac
        if pct is None:
            self._batt_lbl.config(text="🔋 —")
        else:
            icon = "🔌" if on_ac else ("🔋" if pct > 20 else "🪫")
            self._batt_lbl.config(text=f"{icon} {pct}%")
        if hasattr(self, "_render_battery_status"):
            try:
                self._render_battery_status()
            except Exception:
                pass

    # ── RGB idle state machine ────────────────────────────────────────────────

    def _on_rgb_idle_state(self, new_state: str):
        from src.utils.power_monitor import RGB_ACTIVE, RGB_IDLE, RGB_SLEEP
        if new_state == self._rgb_idle_state:
            return
        prev = self._rgb_idle_state
        self._rgb_idle_state = new_state

        if new_state == RGB_ACTIVE:
            self._rgb_wake()
        elif new_state == RGB_IDLE:
            if prev == RGB_ACTIVE:
                self._pre_idle_effect = _state.get("active_effect", "static")
            _stop_all()
            r, g, b = _state["color"]
            from src.utils.threads import EffectThread
            t = EffectThread("breathing", (r, g, b), 0.5,
                             lambda rv, gv, bv: self._idle_callback(rv, gv, bv))
            t.start(self.root)
            _state["effect_thread"] = t
        elif new_state == RGB_SLEEP:
            if prev == RGB_ACTIVE:
                self._pre_idle_effect = _state.get("active_effect", "static")
            _stop_all()
            keyboard.set_brightness(0)
            keyboard.turn_off()

    def _idle_callback(self, r, g, b):
        scale = 0.30
        keyboard.set_colour(int(r*scale), int(g*scale), int(b*scale))

    def _rgb_wake(self):
        keyboard.turn_on()
        keyboard.set_brightness(_state["brightness"])
        effect = self._pre_idle_effect or "static"
        self._pre_idle_effect = None
        if effect == "static":
            keyboard.set_colour(*_state["color"])
            _state["active_effect"] = "static"
        else:
            self._activate_effect(effect)

    # ── UI skeleton ───────────────────────────────────────────────────────────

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
            ("keyboard", "⌨  Keyboard"),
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

        self._batt_lbl = tk.Label(self._sidebar, text="🔋 —",
                                   font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_PANEL)
        self._batt_lbl.pack(pady=(0, 4))

        tk.Label(self._sidebar,
                 text=" Alt + (*) (/)  cycle \n Alt + (+)/(-)  bright \n Build By Yassine Jedid \n To suggest a new feature:\n jdidyassine@gmail.com",
                 font=("Consolas", 7), fg=TEXT_DIM, bg=BG_PANEL,
                 justify="left").pack(padx=16, pady=12, anchor="w")

        tk.Frame(self.root, bg=BORDER, width=1).pack(side="left", fill="y")

        self._content = tk.Frame(self.root, bg=BG)
        self._content.pack(side="left", fill="both", expand=True)

        for key, builder in [
            ("keyboard", self._build_keyboard_page),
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

    # ── Hotkeys & save ────────────────────────────────────────────────────────

    def _bind_shortcuts(self):
        from src.utils.hotkeys import HotkeyManager
        self._hotkeys = HotkeyManager(
            on_effect=      lambda e: self.root.after(0, lambda e=e: self._activate_effect(e)),
            on_brightness=  lambda d: self.root.after(0, lambda d=d: self._brightness_delta(d)),
            on_tray_toggle= lambda:   self.root.after(0, self._toggle_window),
        )
        self._hotkeys.start()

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
        self._schedule_save()
        if "bri_var"   in _widgets: _widgets["bri_var"].set(new)
        if "bri_label" in _widgets: _widgets["bri_label"].config(text=str(new))
        keyboard.set_brightness(new)

    def _schedule_save(self):
        if self._save_timer: self.root.after_cancel(self._save_timer)
        self._save_timer = None
        self._do_save()

    def _do_save(self):
        r,g,b = _state["color"]
        bri   = _widgets["bri_var"].get() if "bri_var" in _widgets else _state["brightness"]
        save_last_state(
            r,
            g,
            b,
            bri,
            _state.get("active_effect", "static"),
            _state.get("speed", 2.0),
            _state.get("effect_speeds", {}),
        )

    def on_close(self):
        _stop_all()
        if hasattr(self, "_hotkeys"):      self._hotkeys.stop()
        if hasattr(self, "_idle_monitor"): self._idle_monitor.stop()
        if hasattr(self, "_power_monitor"): self._power_monitor.stop()
        self.root.destroy()
