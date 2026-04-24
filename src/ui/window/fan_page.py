"""
window/fan_page.py
------------------
Mixin: Fan & Thermals page.
"""

import concurrent.futures
import math
import tkinter as tk

from src.core.ec_state import load as load_ec_state, update as ec_update
from src.core.hardware_api import keyboard
from src.utils.monitor import get_cpu_usage, get_gpu_name, get_cpu_name, get_gpu_stats
from src.utils.profiles import load_limits

from .constants import (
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
    _FAN_OFFSET_MIN = 0
    _FAN_OFFSET_MAX = 50

    def _make_speedometer(self, parent, label, color, max_rpm):
        size = 180
        cx = size // 2
        cy = size // 2 + 10
        r_out = 78
        r_in = 55
        r_ndl = 68
        ticks = 7
        start_ang = 225
        sweep = 270

        canvas = tk.Canvas(parent, width=size, height=size, bg=BG_CARD, highlightthickness=0)

        canvas.create_arc(
            cx - r_out,
            cy - r_out,
            cx + r_out,
            cy + r_out,
            start=-45,
            extent=-sweep,
            outline=BORDER,
            width=2,
            style="arc",
        )
        canvas.create_arc(
            cx - r_in,
            cy - r_in,
            cx + r_in,
            cy + r_in,
            start=-45,
            extent=-sweep,
            outline="#1e1e2e",
            width=10,
            style="arc",
        )

        for i in range(ticks):
            frac = i / (ticks - 1)
            angle = math.radians(start_ang - frac * sweep)
            r1, r2 = r_out - 2, r_out - 10
            x1 = cx + r1 * math.cos(angle)
            y1 = cy - r1 * math.sin(angle)
            x2 = cx + r2 * math.cos(angle)
            y2 = cy - r2 * math.sin(angle)
            canvas.create_line(x1, y1, x2, y2, fill=TEXT_DIM, width=1)
            if i % 2 == 0:
                lx = cx + (r_out - 20) * math.cos(angle)
                ly = cy - (r_out - 20) * math.sin(angle)
                canvas.create_text(
                    lx,
                    ly,
                    text=f"{int(max_rpm * frac / 1000)}k",
                    font=("Consolas", 6),
                    fill=TEXT_DIM,
                )

        hub = 7
        canvas.create_oval(
            cx - hub,
            cy - hub,
            cx + hub,
            cy + hub,
            fill="#2a2a3a",
            outline=color,
            width=2,
            tags="hub",
        )
        canvas.create_text(cx, cy + r_out - 4, text=label, font=("Consolas", 8, "bold"), fill=TEXT_DIM)
        canvas.create_text(cx, cy + 22, text="- RPM", font=("Consolas", 11, "bold"), fill=TEXT, tags="rpm_text")

        def update(rpm):
            if rpm is None:
                canvas.itemconfig("rpm_text", text="- RPM")
                canvas.delete("arc_fill")
                canvas.delete("needle")
                canvas.tag_raise("hub")
                return

            rpm = max(0, rpm)
            nonlocal max_rpm
            if rpm > max_rpm:
                max_rpm = int(rpm * 1.2)
            frac = rpm / max_rpm
            filled = frac * sweep
            tip_color = "#4ade80" if frac < 0.5 else "#fb923c" if frac < 0.75 else "#f87171"

            canvas.delete("arc_fill")
            if filled > 1:
                segments = max(1, int(filled))
                for i in range(segments):
                    sf = i / segments
                    seg_start = start_ang - sf * filled
                    seg_ext = -(filled / segments + 0.5)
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
                    canvas.create_arc(
                        cx - r_in,
                        cy - r_in,
                        cx + r_in,
                        cy + r_in,
                        start=seg_start,
                        extent=seg_ext,
                        outline=f"#{sr:02x}{sg:02x}{sb:02x}",
                        width=10,
                        style="arc",
                        tags="arc_fill",
                    )

            needle_angle = math.radians(start_ang - frac * sweep)
            nx = cx + r_ndl * math.cos(needle_angle)
            ny = cy - r_ndl * math.sin(needle_angle)
            canvas.delete("needle")
            canvas.create_line(cx, cy, nx, ny, fill=tip_color, width=2, tags="needle")
            canvas.tag_raise("hub")
            canvas.itemconfig("rpm_text", text=f"{int(rpm)} RPM", fill=tip_color)

        canvas._update = update
        return canvas, update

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
        self._gauges["cpu_temp"] = gauge(cpu_col, "Temp", "#f87171", " C", self._limits.get("cpu_temp", 95))
        self._gauges["cpu_power"] = gauge(cpu_col, "Power", "#ffffff", "W", self._limits.get("cpu_power", 65))

        gpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER)
        gpu_col.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tk.Label(gpu_col, text="GPU", font=("Segoe UI", 10, "bold"), fg=ACCENT3, bg=BG_CARD).pack(anchor="w", pady=(0, 4))
        self._gauges["gpu_usage"] = gauge(gpu_col, "Usage", "#ffffff", "%", 100)
        self._gauges["gpu_temp"] = gauge(gpu_col, "Temp", "#76B900", " C", self._limits.get("gpu_temp", 95))
        self._gauges["gpu_power"] = gauge(gpu_col, "Power", "#ffffff", "W", self._limits.get("gpu_power", 100))

        tk.Label(body, text="FAN MODE", font=("Consolas", 8), fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0, 6))

        fan_modes = [
            (keyboard.FAN_AUTO, "Auto", "Automatic fan speed", "#247AFD"),
            (keyboard.FAN_MAX, "Max", "Maximum fan speed", "#ff0f0f"),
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
            dot = tk.Label(inner, text="o", font=("Segoe UI", 16), fg=color, bg=BG_CARD)
            dot.pack(side="right", padx=8)
            dot.pack_forget()
            self._fan_cards[mode_id] = (card, dot, color)

            def _bind_fan(widget, m):
                widget.bind("<Button-1>", lambda e, m=m: self._set_fan_mode(m))
                for child in widget.winfo_children():
                    _bind_fan(child, m)

            _bind_fan(card, mode_id)

        self._offset_panel = tk.Frame(body, bg=BG)
        self._offset_panel.pack(fill="x", pady=(8, 0))
        self._build_offset_panel(self._offset_panel)

        try:
            current_mode = keyboard.fan_get_mode()
        except Exception:
            current_mode = keyboard.FAN_AUTO

        if current_mode not in self._fan_cards:
            current_mode = keyboard.FAN_AUTO
        self._set_fan_mode(current_mode, write=False)

    def _set_fan_mode(self, mode_id, write=True):
        for mid, (card, dot, color) in self._fan_cards.items():
            if mid == mode_id:
                card.config(highlightbackground=color)
                dot.pack(side="right", padx=8)
            else:
                card.config(highlightbackground=BORDER)
                dot.pack_forget()

        if write:
            keyboard.fan_set_mode(mode_id)

        if hasattr(self, "_offset_status"):
            mode_name = {keyboard.FAN_AUTO: "Auto", keyboard.FAN_MAX: "Max"}.get(mode_id, str(mode_id))
            self._offset_status.config(text=f"Fan mode set to {mode_name}.", fg=TEXT_DIM)

    def _update_gauge(self, key, value):
        bar_w = 160
        if key not in self._gauges:
            return
        canvas, bar, val_lbl, max_val, color, unit = self._gauges[key]
        if value is None:
            val_lbl.config(text="-", fg=TEXT_DIM)
            canvas.coords(bar, 0, 0, 0, 8)
            return
        pct = _clamp(value / max_val, 0, 1)
        width = int(pct * bar_w)
        fill = "#f87171" if pct > 0.85 else "#fb923c" if pct > 0.6 else color
        canvas.coords(bar, 0, 0, width, 8)
        canvas.itemconfig(bar, fill=fill)
        val_lbl.config(text=f"{int(value)}{unit}", fg=TEXT_DIM)

    def _poll_fan_status(self):
        if self._active_page != "fan":
            return

        if not hasattr(self, "_fan_executor"):
            self._fan_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            self._fan_sys_result = None

        result = {}

        try:
            status = keyboard.fan_get_status()
            result["CPU_FAN_rpm"] = status.get("CPU_FAN_rpm")
            result["GPU_FAN_rpm"] = status.get("GPU_FAN_rpm")
            result["cpu_temp"] = status.get("cpu_temp")
            result["gpu_temp"] = status.get("gpu_temp")
        except Exception:
            pass

        sys_result = self._fan_sys_result
        self._fan_sys_result = None
        if sys_result is not None:
            result.update(sys_result)
            if result.get("gpu_temp") in (None, 0) and sys_result.get("gpu_temp"):
                result["gpu_temp"] = sys_result["gpu_temp"]

        self._apply_poll(result)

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

    def _apply_poll(self, result):
        try:
            if hasattr(self, "_fan_canvas_cpu"):
                self._fan_canvas_cpu._update(result.get("CPU_FAN_rpm"))
        except Exception:
            pass
        try:
            if hasattr(self, "_fan_canvas_gpu"):
                self._fan_canvas_gpu._update(result.get("GPU_FAN_rpm"))
        except Exception:
            pass

        for key in ("cpu_temp", "cpu_usage", "gpu_usage", "gpu_temp", "gpu_power"):
            try:
                self._update_gauge(key, result.get(key))
            except Exception:
                pass

        try:
            self._update_gauge("cpu_power", None)
        except Exception:
            pass

    def _build_offset_panel(self, parent):
        container = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
        container.pack(fill="x")
        self._fan_offset_last_applied = None

        header = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
        header.pack(fill="x")
        tk.Label(header, text="FAN OFFSET", font=("Consolas", 8, "bold"), fg=ACCENT3, bg=BG_CARD).pack(side="left")
        tk.Label(
            header,
            text="Use firmware fan offset while the custom profile command is unreliable",
            font=("Segoe UI", 8),
            fg=TEXT_DIM,
            bg=BG_CARD,
        ).pack(side="left", padx=(12, 0))

        body = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
        body.pack(fill="x")

        self._fan_offset_var = tk.IntVar(value=0)
        self._offset_value_label = tk.Label(
            body,
            text="+0%",
            font=("Segoe UI", 18, "bold"),
            fg=TEXT,
            bg=BG_CARD,
            width=5,
        )
        self._offset_value_label.pack(side="left", padx=(0, 14))

        slider_col = tk.Frame(body, bg=BG_CARD)
        slider_col.pack(side="left", fill="x", expand=True)

        self._offset_scale = tk.Scale(
            slider_col,
            from_=self._FAN_OFFSET_MIN,
            to=self._FAN_OFFSET_MAX,
            orient="horizontal",
            showvalue=False,
            resolution=5,
            sliderlength=18,
            troughcolor=BG_PANEL,
            highlightthickness=0,
            bd=0,
            bg=BG_CARD,
            fg=TEXT,
            activebackground=ACCENT3,
            variable=self._fan_offset_var,
            command=self._on_offset_preview,
        )
        self._offset_scale.pack(fill="x")
        self._offset_scale.bind("<ButtonRelease-1>", lambda e: self._apply_fan_offset())

        marks = tk.Frame(slider_col, bg=BG_CARD)
        marks.pack(fill="x")
        tk.Label(marks, text="0%", font=("Consolas", 7), fg=TEXT_DIM, bg=BG_CARD).pack(side="left")
        tk.Label(marks, text="+25%", font=("Consolas", 7), fg=TEXT_DIM, bg=BG_CARD).pack(side="left", expand=True)
        tk.Label(marks, text="+50%", font=("Consolas", 7), fg=TEXT_DIM, bg=BG_CARD).pack(side="right")

        quick_row = tk.Frame(slider_col, bg=BG_CARD)
        quick_row.pack(fill="x", pady=(8, 0))

        for label, value in (("0%", 0), ("+25%", 25), ("+50%", 50)):
            btn = tk.Label(
                quick_row,
                text=f"  {label}  ",
                font=("Segoe UI", 9),
                bg=BG_PANEL,
                fg=TEXT_DIM,
                cursor="hand2",
                padx=6,
                pady=5,
            )
            btn.pack(side="left", padx=(0, 8))
            btn.bind("<Button-1>", lambda e, value=value: self._set_offset_and_apply(value))

        btn_row = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
        btn_row.pack(fill="x")

        read_btn = tk.Label(
            btn_row,
            text="  Read Current  ",
            font=("Segoe UI", 9),
            bg=BG_PANEL,
            fg=TEXT_DIM,
            cursor="hand2",
            padx=6,
            pady=6,
        )
        read_btn.pack(side="left", padx=(10, 0))
        read_btn.bind("<Button-1>", lambda e: self._refresh_fan_offset())

        self._offset_status = tk.Label(btn_row, text="", font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG_CARD)
        self._offset_status.pack(side="left", padx=(14, 0))

        try:
            supported = keyboard.get_capabilities().get("SupportFanOffset", True)
        except Exception as exc:
            supported = True
            print(f"[FAN_OFFSET] Capability read failed: {exc}")

        if not supported:
            self._offset_scale.config(state="disabled")
            apply_btn.config(bg="#4b5563", fg=TEXT_DIM, cursor="")
            read_btn.config(cursor="")
            self._offset_status.config(text="This firmware does not expose fan offset support.", fg="#f87171")
            return

        self._refresh_fan_offset()

    def _on_offset_preview(self, value):
        self._update_offset_label(int(float(value)))

    def _update_offset_label(self, value):
        if hasattr(self, "_offset_value_label"):
            self._offset_value_label.config(text=f"+{int(value)}%")

    def _set_offset_slider(self, value):
        value = int(round(_clamp(value, self._FAN_OFFSET_MIN, self._FAN_OFFSET_MAX) / 5.0) * 5)
        self._fan_offset_var.set(value)
        if hasattr(self, "_offset_scale"):
            self._offset_scale.set(value)
        self._update_offset_label(value)

    def _set_offset_and_apply(self, value):
        self._set_offset_slider(value)
        self._apply_fan_offset()

    def _normalize_offset(self, raw):
        value = int(raw) & 0xFF
        return int(round(_clamp(value, self._FAN_OFFSET_MIN, self._FAN_OFFSET_MAX) / 5.0) * 5)

    def _refresh_fan_offset(self):
        try:
            offset = self._normalize_offset(keyboard.fan_get_offset())
            ec_update(fan_offset=offset)
            self._set_offset_slider(offset)
            self._fan_offset_last_applied = offset
            if hasattr(self, "_offset_status"):
                self._offset_status.config(text=f"Current firmware offset is +{offset}%.", fg=TEXT_DIM)
        except Exception as exc:
            print(f"[FAN_OFFSET] Read failed: {exc}")
            try:
                saved_offset = self._normalize_offset(load_ec_state().get("fan_offset", 0))
                self._set_offset_slider(saved_offset)
                self._fan_offset_last_applied = saved_offset
                if hasattr(self, "_offset_status"):
                    self._offset_status.config(
                        text=f"DLL read failed, using saved offset +{saved_offset}%.",
                        fg="#fb923c",
                    )
                return
            except Exception:
                pass
            if hasattr(self, "_offset_status"):
                self._offset_status.config(text=f"Read failed: {exc}", fg="#f87171")

    def _apply_fan_offset(self):
        offset = int(round(_clamp(self._fan_offset_var.get(), self._FAN_OFFSET_MIN, self._FAN_OFFSET_MAX) / 5.0) * 5)
        if getattr(self, "_fan_offset_last_applied", None) == offset:
            return
        try:
            keyboard.fan_set_offset(offset)
            readback = self._normalize_offset(keyboard.fan_get_offset())
            ec_update(fan_offset=readback)
            self._set_offset_slider(readback)
            self._fan_offset_last_applied = readback
            if hasattr(self, "_offset_status"):
                self._offset_status.config(text=f"Fan offset applied: +{readback}%.", fg=ACCENT3)
                self.root.after(
                    3000,
                    lambda: self._offset_status.config(text=f"Current firmware offset is +{readback}%.", fg=TEXT_DIM)
                    if hasattr(self, "_offset_status") else None,
                )
            print(f"[FAN_OFFSET] Applied offset +{offset}%, read back +{readback}%")
        except Exception as exc:
            print(f"[FAN_OFFSET] Apply failed: {exc}")
            ec_update(fan_offset=offset)
            self._fan_offset_last_applied = None
            if hasattr(self, "_offset_status"):
                self._offset_status.config(text=f"Apply failed: {exc}", fg="#f87171")
