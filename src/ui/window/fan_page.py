"""
window/fan_page.py
------------------
Mixin: Fan & Thermals page.
Base code taken verbatim from main_window.py.
Fan curve / custom profile additions kept from the earlier split.
"""

import concurrent.futures
import math
import tkinter as tk

from src.core.dll_bridge import keyboard
from src.ui.fan_curve import (
    DEFAULT_CPU_CURVE,
    DEFAULT_GPU_CURVE,
    FanCurveEditor,
    load_fan_curves,
    save_fan_curves,
)
from src.utils.monitor import get_cpu_usage, get_gpu_stats
from src.utils.profiles import load_limits

from .constants import (
    ACCENT,
    ACCENT3,
    BG,
    BG_CARD,
    BG_PANEL,
    BORDER,
    TEXT,
    TEXT_DIM,
)
from .state import _clamp


class FanPageMixin:

    def _make_speedometer(self, parent, label, color, max_rpm):
        S = 180
        CX = S // 2
        CY = S // 2 + 10
        R_OUT = 78
        R_IN = 55
        R_NDL = 68
        TICKS = 7
        START_ANG = 225
        SWEEP = 270

        c = tk.Canvas(parent, width=S, height=S, bg=BG_CARD, highlightthickness=0)

        c.create_arc(
            CX - R_OUT, CY - R_OUT, CX + R_OUT, CY + R_OUT,
            start=-45, extent=-SWEEP, outline=BORDER, width=2, style="arc"
        )
        c.create_arc(
            CX - R_IN, CY - R_IN, CX + R_IN, CY + R_IN,
            start=-45, extent=-SWEEP, outline="#1e1e2e", width=10, style="arc"
        )

        for i in range(TICKS):
            frac = i / (TICKS - 1)
            angle = math.radians(START_ANG - frac * SWEEP)
            r1, r2 = R_OUT - 2, R_OUT - 10
            x1 = CX + r1 * math.cos(angle)
            y1 = CY - r1 * math.sin(angle)
            x2 = CX + r2 * math.cos(angle)
            y2 = CY - r2 * math.sin(angle)
            c.create_line(x1, y1, x2, y2, fill=TEXT_DIM, width=1)
            if i % 2 == 0:
                lx = CX + (R_OUT - 20) * math.cos(angle)
                ly = CY - (R_OUT - 20) * math.sin(angle)
                c.create_text(
                    lx, ly, text=f"{int(max_rpm * frac / 1000)}k",
                    font=("Consolas", 6), fill=TEXT_DIM
                )

        hub = 7
        c.create_oval(
            CX - hub, CY - hub, CX + hub, CY + hub,
            fill="#2a2a3a", outline=color, width=2, tags="hub"
        )
        c.create_text(CX, CY + R_OUT - 4, text=label, font=("Consolas", 8, "bold"), fill=TEXT_DIM)
        c.create_text(CX, CY + 22, text="- RPM", font=("Consolas", 11, "bold"), fill=TEXT, tags="rpm_text")

        def update(rpm):
            if rpm is None:
                c.itemconfig("rpm_text", text="- RPM")
                c.delete("arc_fill")
                c.delete("needle")
                c.tag_raise("hub")
                return

            rpm = max(0, rpm)
            nonlocal max_rpm
            if rpm > max_rpm:
                max_rpm = int(rpm * 1.2)
            frac = rpm / max_rpm
            sweep = frac * SWEEP

            tip_color = "#4ade80" if frac < 0.5 else "#fb923c" if frac < 0.75 else "#f87171"

            c.delete("arc_fill")
            if sweep > 1:
                segments = max(1, int(sweep))
                for i in range(segments):
                    sf = i / segments
                    seg_start = START_ANG - sf * sweep
                    seg_ext = -(sweep / segments + 0.5)
                    if sf < 0.5:
                        t = sf / 0.5
                        sr = int(74 + (251 - 74) * t)
                        sg = int(222 + (146 - 222) * t)
                        sb = int(128 + (0 - 128) * t)
                    else:
                        t = (sf - 0.5) / 0.5
                        sr = int(251 + (248 - 251) * t)
                        sg = int(146 + (113 - 146) * t)
                        sb = int(0 + (113 - 0) * t)
                    c.create_arc(
                        CX - R_IN, CY - R_IN, CX + R_IN, CY + R_IN,
                        start=seg_start, extent=seg_ext,
                        outline=f"#{sr:02x}{sg:02x}{sb:02x}",
                        width=10, style="arc", tags="arc_fill"
                    )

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
        inner_scroll.bind("<Configure>", lambda e: canvas_s.configure(scrollregion=canvas_s.bbox("all")))
        canvas_s.create_window((0, 0), window=inner_scroll, anchor="nw")
        canvas_s.configure(yscrollcommand=vsb.set)
        canvas_s.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        def _on_wheel_fan(e):
            x, y = canvas_s.winfo_rootx(), canvas_s.winfo_rooty()
            w, h = canvas_s.winfo_width(), canvas_s.winfo_height()
            if x <= e.x_root <= x + w and y <= e.y_root <= y + h:
                canvas_s.yview_scroll(-1 * (e.delta // 120), "units")

        self.root.bind("<MouseWheel>", _on_wheel_fan, add="+")
        canvas_s.bind("<Destroy>", lambda e: self.root.unbind("<MouseWheel>"))

        body = tk.Frame(inner_scroll, bg=BG, padx=32, pady=20)
        body.pack(fill="both", expand=True)

        from src.utils.monitor import get_cpu_name, get_gpu_name

        self._limits = load_limits()
        self._gauges = {}

        speedo_row = tk.Frame(body, bg=BG)
        speedo_row.pack(fill="x", pady=(0, 16))

        cpu_max_rpm = self._limits.get("CPU_FAN_rpm", 8000)
        gpu_max_rpm = self._limits.get("GPU_FAN_rpm", 8000)

        cpu_side = tk.Frame(speedo_row, bg=BG_CARD, padx=12, pady=12, highlightthickness=1, highlightbackground=BORDER)
        cpu_side.pack(side="left", fill="both", expand=True, padx=(0, 8))
        tk.Label(cpu_side, text="CPU FAN", font=("Consolas", 8, "bold"), fg="#fb923c", bg=BG_CARD).pack()
        cpu_speedo, _cpu_update = self._make_speedometer(cpu_side, get_cpu_name(), "#fb923c", cpu_max_rpm)
        cpu_speedo.pack(pady=4)

        gpu_side = tk.Frame(speedo_row, bg=BG_CARD, padx=12, pady=12, highlightthickness=1, highlightbackground=BORDER)
        gpu_side.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tk.Label(gpu_side, text="GPU FAN", font=("Consolas", 8, "bold"), fg=ACCENT3, bg=BG_CARD).pack()
        gpu_speedo, _gpu_update = self._make_speedometer(gpu_side, get_gpu_name(), ACCENT3, gpu_max_rpm)
        gpu_speedo.pack(pady=4)

        self._fan_canvas_cpu = cpu_speedo
        self._fan_canvas_gpu = gpu_speedo

        gauges_row = tk.Frame(body, bg=BG)
        gauges_row.pack(fill="x", pady=(0, 16))

        bar_w = 160

        def gauge(parent, title, color, unit, max_val):
            row = tk.Frame(parent, bg=BG_CARD, pady=5)
            row.pack(fill="x")
            tk.Label(row, text=title, font=("Consolas", 8), fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="w").pack(side="left", padx=(0, 6))
            cv = tk.Canvas(row, width=bar_w, height=8, bg="#1e1e2e", highlightthickness=0)
            cv.pack(side="left", padx=(0, 8))
            bar = cv.create_rectangle(0, 0, 0, 8, fill=color, width=0)
            val = tk.Label(row, text="-", font=("Consolas", 9), fg=TEXT_DIM, bg=BG_CARD, width=9, anchor="w")
            val.pack(side="left")
            return cv, bar, val, max_val, color, unit

        cpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER)
        cpu_col.pack(side="left", fill="both", expand=True, padx=(0, 8))
        tk.Label(cpu_col, text="CPU", font=("Segoe UI", 10, "bold"), fg="#0071C5", bg=BG_CARD).pack(anchor="w", pady=(0, 4))
        self._gauges["cpu_usage"] = gauge(cpu_col, "Usage", "#ffffff", "%", 100)
        self._gauges["cpu_temp"] = gauge(cpu_col, "Temp", "#f87171", "°C", self._limits.get("cpu_temp", 95))
        self._gauges["cpu_power"] = gauge(cpu_col, "Power", "#ffffff", "W", self._limits.get("cpu_power", 65))

        gpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER)
        gpu_col.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tk.Label(gpu_col, text="GPU", font=("Segoe UI", 10, "bold"), fg=ACCENT3, bg=BG_CARD).pack(anchor="w", pady=(0, 4))
        self._gauges["gpu_usage"] = gauge(gpu_col, "Usage", "#ffffff", "%", 100)
        self._gauges["gpu_temp"] = gauge(gpu_col, "Temp", "#76B900", "°C", self._limits.get("gpu_temp", 95))
        self._gauges["gpu_power"] = gauge(gpu_col, "Power", "#ffffff", "W", self._limits.get("gpu_power", 100))

        tk.Label(body, text="FAN MODE", font=("Consolas", 8), fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0, 6))

        fan_modes = [
            (keyboard.FAN_AUTO, "Auto", "Automatic fan speed", "#247AFD"),
            (keyboard.FAN_MAX, "Max", "Maximum fan speed", "#ff0f0f"),
            (keyboard.FAN_CUSTOM, "Custom", "Use your own temperature / speed curve", "#a78bfa"),
        ]
        self._fan_cards = {}

        for mode_id, label, desc, color in fan_modes:
            card = self._card(body)
            card.pack(fill="x", pady=4)
            inner = tk.Frame(card, bg=BG_CARD, padx=18, pady=12)
            inner.pack(fill="x")
            tk.Frame(inner, bg=color, width=4).pack(side="left", fill="y", padx=(0, 14))
            txt = tk.Frame(inner, bg=BG_CARD)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=label, font=("Segoe UI", 11, "bold"), fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
            tk.Label(txt, text=desc, font=("Segoe UI", 9), fg=TEXT_DIM, bg=BG_CARD, anchor="w").pack(fill="x")
            dot = tk.Label(inner, text="●", font=("Segoe UI", 16), fg=color, bg=BG_CARD)
            dot.pack(side="right", padx=8)
            dot.pack_forget()
            self._fan_cards[mode_id] = (card, dot, color)

            def _bind_fan(widget, m):
                widget.bind("<Button-1>", lambda e, m=m: self._set_fan_mode(m))
                for child in widget.winfo_children():
                    _bind_fan(child, m)

            _bind_fan(card, mode_id)

        self._curve_panel = tk.Frame(body, bg=BG)
        self._curve_panel.pack(fill="x", pady=(8, 0))
        self._build_curve_panel(self._curve_panel)

        try:
            self._set_fan_mode(keyboard.fan_get_mode(), write=False)
        except Exception:
            self._set_fan_mode(keyboard.FAN_AUTO, write=False)

    def _set_fan_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._fan_cards.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(side="right", padx=8)
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()

        if hasattr(self, "_curve_container"):
            if mode_id == keyboard.FAN_CUSTOM:
                self._curve_container.pack(fill="x")
            else:
                self._curve_container.pack_forget()

        if write:
            if mode_id == keyboard.FAN_CUSTOM:
                self._apply_custom_curve()
            else:
                keyboard.fan_set_mode(mode_id)

        if hasattr(self, "_curve_status") and mode_id != keyboard.FAN_CUSTOM:
            self._curve_status.config(text=f"Firmware mode set to {mode_id}.", fg=TEXT_DIM)

    def _update_gauge(self, key, value):
        bar_w = 160
        if key not in self._gauges:
            return
        c, bar, val_lbl, max_val, color, unit = self._gauges[key]
        if value is None:
            val_lbl.config(text="-", fg=TEXT_DIM)
            c.coords(bar, 0, 0, 0, 8)
            return
        pct = _clamp(value / max_val, 0, 1)
        width = int(pct * bar_w)
        fill = "#f87171" if pct > 0.85 else "#fb923c" if pct > 0.6 else color
        c.coords(bar, 0, 0, width, 8)
        c.itemconfig(bar, fill=fill)
        val_lbl.config(text=f"{int(value)}{unit}", fg=TEXT_DIM)

    def _poll_fan_status(self):
        if self._active_page != "fan":
            return

        if not hasattr(self, "_fan_executor"):
            self._fan_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            self._fan_sys_result = None

        r = {}

        try:
            s = keyboard.fan_get_status()
            r["CPU_FAN_rpm"] = s.get("CPU_FAN_rpm")
            r["GPU_FAN_rpm"] = s.get("GPU_FAN_rpm")
            r["cpu_temp"] = s.get("cpu_temp")
            r["gpu_temp"] = s.get("gpu_temp")
        except Exception:
            pass

        sys_r = self._fan_sys_result
        self._fan_sys_result = None
        if sys_r is not None:
            r.update(sys_r)
            if r.get("gpu_temp") in (None, 0) and sys_r.get("gpu_temp"):
                r["gpu_temp"] = sys_r["gpu_temp"]

        self._apply_poll(r)

        cpu_t = r.get("cpu_temp")
        gpu_t = r.get("gpu_temp")
        if cpu_t and hasattr(self, "_cpu_curve_editor"):
            self._cpu_curve_editor.set_live_temp(cpu_t)
        if gpu_t and hasattr(self, "_gpu_curve_editor"):
            self._gpu_curve_editor.set_live_temp(gpu_t)

        def _sys_fetch():
            out = {}
            try:
                out["cpu_usage"] = get_cpu_usage()
            except Exception:
                pass
            try:
                g = get_gpu_stats()
                out["gpu_usage"] = g.get("usage")
                out["gpu_power"] = g.get("power")
                out["gpu_temp"] = g.get("temp")
            except Exception:
                pass
            self._fan_sys_result = out

        self._fan_executor.submit(_sys_fetch)
        self._fan_poll = self.root.after(750, self._poll_fan_status)

    def _apply_poll(self, r):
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

    def _build_curve_panel(self, parent):
        curves = load_fan_curves()
        self._fan_curves = curves

        container = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
        container.pack(fill="x")
        self._curve_container = container

        header = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
        header.pack(fill="x")
        tk.Label(header, text="CUSTOM FAN CURVE", font=("Consolas", 8, "bold"), fg="#a78bfa", bg=BG_CARD).pack(side="left")
        tk.Label(
            header,
            text="Drag the 3 control points to shape the custom fan response",
            font=("Segoe UI", 8),
            fg=TEXT_DIM,
            bg=BG_CARD,
        ).pack(side="left", padx=(12, 0))

        editors_row = tk.Frame(container, bg=BG_CARD, padx=16, pady=4)
        editors_row.pack(fill="x")

        cpu_col = tk.Frame(editors_row, bg=BG_CARD)
        cpu_col.pack(side="left", padx=(0, 24))
        tk.Label(cpu_col, text="CPU Fan", font=("Segoe UI", 10, "bold"), fg="#fb923c", bg=BG_CARD).pack(anchor="w")
        tk.Label(cpu_col, text="<- Temp (°C) ->   ^ Fan duty (%)", font=("Consolas", 6), fg=TEXT_DIM, bg=BG_CARD).pack(anchor="w")
        self._cpu_curve_editor = FanCurveEditor(
            cpu_col,
            color="#fb923c",
            points=curves["cpu"],
            on_change=lambda pts: self._on_curve_change("cpu", pts),
        )
        self._cpu_curve_editor.pack(pady=(4, 0))

        gpu_col = tk.Frame(editors_row, bg=BG_CARD)
        gpu_col.pack(side="left")
        tk.Label(gpu_col, text="GPU Fan", font=("Segoe UI", 10, "bold"), fg=ACCENT3, bg=BG_CARD).pack(anchor="w")
        tk.Label(gpu_col, text="<- Temp (°C) ->   ^ Fan duty (%)", font=("Consolas", 6), fg=TEXT_DIM, bg=BG_CARD).pack(anchor="w")
        self._gpu_curve_editor = FanCurveEditor(
            gpu_col,
            color=ACCENT3,
            points=curves["gpu"],
            on_change=lambda pts: self._on_curve_change("gpu", pts),
        )
        self._gpu_curve_editor.pack(pady=(4, 0))

        btn_row = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
        btn_row.pack(fill="x")

        apply_btn = tk.Label(btn_row, text="  Apply Curve  ", font=("Segoe UI", 9, "bold"), bg="#a78bfa", fg="white", cursor="hand2", padx=6, pady=6)
        apply_btn.pack(side="left")
        apply_btn.bind("<Button-1>", lambda e: self._apply_custom_curve())

        reset_btn = tk.Label(btn_row, text="  Reset Defaults  ", font=("Segoe UI", 9), bg=BG_PANEL, fg=TEXT_DIM, cursor="hand2", padx=6, pady=6)
        reset_btn.pack(side="left", padx=(10, 0))
        reset_btn.bind("<Button-1>", lambda e: self._reset_curves())

        self._curve_status = tk.Label(
            btn_row,
            text="Firmware custom writes currently target the CPU curve path.",
            font=("Segoe UI", 8),
            fg=ACCENT3,
            bg=BG_CARD,
        )
        self._curve_status.pack(side="left", padx=(14, 0))

        container.pack_forget()

    def _on_curve_change(self, fan: str, pts):
        self._fan_curves[fan] = list(pts)
        save_fan_curves(self._fan_curves)

    def _apply_custom_curve(self):
        try:
            cpu = self._fan_curves["cpu"]
            t1, d1 = cpu[0]
            t2, d2 = cpu[1]
            t3, d3 = cpu[2]
            keyboard.fan_set_custom(t1, d1, t2, d2, t3, d3)
            applied_mode = keyboard.fan_get_mode()
            if hasattr(self, "_curve_status"):
                if applied_mode == keyboard.FAN_CUSTOM:
                    self._curve_status.config(
                        text="CPU curve applied. GPU custom fan writes are not exposed by the current DLL wrapper.",
                        fg=ACCENT3,
                    )
                else:
                    self._curve_status.config(
                        text=f"Curve write sent, but firmware mode stayed at {applied_mode}.",
                        fg="#f87171",
                    )
                self.root.after(
                    3000,
                    lambda: self._curve_status.config(text="") if hasattr(self, "_curve_status") else None,
                )
            print(f"[FAN_CURVE] Applied CPU curve: {cpu}")
        except Exception as e:
            print(f"[FAN_CURVE] Apply failed: {e}")
            if hasattr(self, "_curve_status"):
                self._curve_status.config(text=f"Error: {e}", fg="#f87171")

    def _reset_curves(self):
        self._fan_curves = {
            "cpu": list(DEFAULT_CPU_CURVE),
            "gpu": list(DEFAULT_GPU_CURVE),
        }
        save_fan_curves(self._fan_curves)
        if hasattr(self, "_cpu_curve_editor"):
            self._cpu_curve_editor.set_points(DEFAULT_CPU_CURVE)
        if hasattr(self, "_gpu_curve_editor"):
            self._gpu_curve_editor.set_points(DEFAULT_GPU_CURVE)
        if hasattr(self, "_curve_status"):
            self._curve_status.config(text="Reset to defaults", fg=TEXT_DIM)
            self.root.after(2000, lambda: self._curve_status.config(text="") if hasattr(self, "_curve_status") else None)
