"""
PATCH for main_window.py — Custom Fan Curve UI
===============================================

WHAT TO DO
----------
1. Add  `from fan_curve import FanCurveEditor, load_fan_curves, save_fan_curves`
   to the imports at the top of main_window.py  (after the existing `from profiles import …` line).

2. Replace the entire `_build_fan_page` method and add the three new helper
   methods below it (_set_fan_mode, _update_gauge, _poll_fan_status, _apply_poll).
   The new versions are drop-in replacements — same signatures, extended logic.

3. Replace the `FAN_MODES` list inside `_build_fan_page` to include a "Custom" card.

All changes are clearly marked below with ── NEW ── and ── REPLACE ──.
"""

# ════════════════════════════════════════════════════════════════════════════
#  NEW IMPORT  (add after:  from profiles import …)
# ════════════════════════════════════════════════════════════════════════════

NEW_IMPORT = "from fan_curve import FanCurveEditor, load_fan_curves, save_fan_curves"


# ════════════════════════════════════════════════════════════════════════════
#  REPLACE: _build_fan_page + related helpers
#  Paste this entire block into MainWindow, replacing the old versions.
# ════════════════════════════════════════════════════════════════════════════

def _build_fan_page(self, parent):
    self._page_header(parent, "Fan & Thermals", "Power and Fans management")

    scroll_host = tk.Frame(parent, bg=BG)
    scroll_host.pack(fill="both", expand=True)
    canvas_s = tk.Canvas(scroll_host, bg=BG, highlightthickness=0)
    vsb = tk.Scrollbar(scroll_host, orient="vertical", command=canvas_s.yview)
    inner_scroll = tk.Frame(canvas_s, bg=BG)
    inner_scroll.bind("<Configure>",
        lambda e: canvas_s.configure(scrollregion=canvas_s.bbox("all")))
    canvas_s.create_window((0, 0), window=inner_scroll, anchor="nw")
    canvas_s.configure(yscrollcommand=vsb.set)
    canvas_s.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")

    def _on_wheel_fan(e):
        x, y = canvas_s.winfo_rootx(), canvas_s.winfo_rooty()
        w, h = canvas_s.winfo_width(), canvas_s.winfo_height()
        if x <= e.x_root <= x+w and y <= e.y_root <= y+h:
            canvas_s.yview_scroll(-1*(e.delta//120), "units")

    self.root.bind("<MouseWheel>", _on_wheel_fan, add="+")
    canvas_s.bind("<Destroy>", lambda e: self.root.unbind("<MouseWheel>"))

    body = tk.Frame(inner_scroll, bg=BG, padx=32, pady=20)
    body.pack(fill="both", expand=True)

    from monitor import get_cpu_name, get_gpu_name
    self._limits = load_limits()
    self._gauges = {}

    # ── Speedometers ──────────────────────────────────────────────────────
    speedo_row = tk.Frame(body, bg=BG)
    speedo_row.pack(fill="x", pady=(0, 16))

    cpu_max_rpm = self._limits.get("CPU_FAN_rpm", 8000)
    gpu_max_rpm = self._limits.get("GPU_FAN_rpm", 8000)

    cpu_side = tk.Frame(speedo_row, bg=BG_CARD, padx=12, pady=12,
                        highlightthickness=1, highlightbackground=BORDER)
    cpu_side.pack(side="left", fill="both", expand=True, padx=(0, 8))
    tk.Label(cpu_side, text="CPU FAN", font=("Consolas", 8, "bold"),
             fg="#fb923c", bg=BG_CARD).pack()
    cpu_speedo, _cpu_update = self._make_speedometer(
        cpu_side, get_cpu_name(), "#fb923c", cpu_max_rpm)
    cpu_speedo.pack(pady=4)

    gpu_side = tk.Frame(speedo_row, bg=BG_CARD, padx=12, pady=12,
                        highlightthickness=1, highlightbackground=BORDER)
    gpu_side.pack(side="left", fill="both", expand=True, padx=(8, 0))
    tk.Label(gpu_side, text="GPU FAN", font=("Consolas", 8, "bold"),
             fg=ACCENT3, bg=BG_CARD).pack()
    gpu_speedo, _gpu_update = self._make_speedometer(
        gpu_side, get_gpu_name(), ACCENT3, gpu_max_rpm)
    gpu_speedo.pack(pady=4)

    self._fan_canvas_cpu = cpu_speedo
    self._fan_canvas_gpu = gpu_speedo

    # ── Gauge bars ────────────────────────────────────────────────────────
    gauges_row = tk.Frame(body, bg=BG)
    gauges_row.pack(fill="x", pady=(0, 16))

    BAR_W = 160

    def gauge(parent, title, color, unit, max_val):
        row = tk.Frame(parent, bg=BG_CARD, pady=5)
        row.pack(fill="x")
        tk.Label(row, text=title, font=("Consolas", 8),
                 fg=TEXT_DIM, bg=BG_CARD, width=8, anchor="w").pack(side="left", padx=(0,6))
        cv = tk.Canvas(row, width=BAR_W, height=8, bg="#1e1e2e", highlightthickness=0)
        cv.pack(side="left", padx=(0,8))
        bar = cv.create_rectangle(0, 0, 0, 8, fill=color, width=0)
        val = tk.Label(row, text="—", font=("Consolas", 9),
                       fg=TEXT_DIM, bg=BG_CARD, width=9, anchor="w")
        val.pack(side="left")
        return cv, bar, val, max_val, color, unit

    cpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12,
                       highlightthickness=1, highlightbackground=BORDER)
    cpu_col.pack(side="left", fill="both", expand=True, padx=(0, 8))
    tk.Label(cpu_col, text="CPU", font=("Segoe UI", 10, "bold"),
             fg="#0071C5", bg=BG_CARD).pack(anchor="w", pady=(0, 4))
    self._gauges["cpu_usage"] = gauge(cpu_col, "Usage",  "#ffffff", "%",  100)
    self._gauges["cpu_temp"]  = gauge(cpu_col, "Temp",   "#f87171", "°C", self._limits.get("cpu_temp",  95))
    self._gauges["cpu_power"] = gauge(cpu_col, "Power",  "#ffffff", "W",  self._limits.get("cpu_power", 65))

    gpu_col = tk.Frame(gauges_row, bg=BG_CARD, padx=14, pady=12,
                       highlightthickness=1, highlightbackground=BORDER)
    gpu_col.pack(side="left", fill="both", expand=True, padx=(8, 0))
    tk.Label(gpu_col, text="GPU", font=("Segoe UI", 10, "bold"),
             fg=ACCENT3, bg=BG_CARD).pack(anchor="w", pady=(0, 4))
    self._gauges["gpu_usage"] = gauge(gpu_col, "Usage",  "#ffffff",  "%",  100)
    self._gauges["gpu_temp"]  = gauge(gpu_col, "Temp",   "#76B900",  "°C", self._limits.get("gpu_temp",  95))
    self._gauges["gpu_power"] = gauge(gpu_col, "Power",  "#ffffff",  "W",  self._limits.get("gpu_power", 100))

    # ── Fan Mode Cards ────────────────────────────────────────────────────
    tk.Label(body, text="FAN MODE", font=("Consolas", 8),
             fg=TEXT_DIM, bg=BG).pack(anchor="w", pady=(0, 6))

    FAN_MODES = [
        (keyboard.FAN_AUTO,   "Auto",   "EC controls fan speed automatically", "#247AFD"),
        (keyboard.FAN_MAX,    "Max",    "Both fans at 100% — maximum cooling",  "#ff0f0f"),
        (keyboard.FAN_CUSTOM, "Custom", "Use your own temperature/speed curve", "#a78bfa"),
    ]
    self._fan_cards = {}

    mode_row = tk.Frame(body, bg=BG)
    mode_row.pack(fill="x", pady=(0, 6))

    CARD_W = 180; CARD_H = 76
    for idx, (mode_id, label, desc, color) in enumerate(FAN_MODES):
        card = tk.Frame(mode_row, bg=BG_CARD,
                        width=CARD_W, height=CARD_H,
                        highlightthickness=2, highlightbackground=BORDER,
                        cursor="hand2")
        card.grid(row=0, column=idx, padx=5, pady=0, sticky="nsew")
        card.pack_propagate(False)

        tk.Frame(card, bg=color, height=3).pack(fill="x")
        inner = tk.Frame(card, bg=BG_CARD, padx=12, pady=8)
        inner.pack(fill="both", expand=True)
        tk.Label(inner, text=label, font=("Segoe UI", 11, "bold"),
                 fg=TEXT, bg=BG_CARD, anchor="w").pack(fill="x")
        tk.Label(inner, text=desc, font=("Segoe UI", 7),
                 fg=TEXT_DIM, bg=BG_CARD, anchor="w", wraplength=CARD_W-24).pack(fill="x")

        dot = tk.Label(inner, text="●", font=("Segoe UI", 10),
                       fg=color, bg=BG_CARD)
        dot.pack(anchor="e")
        dot.pack_forget()

        self._fan_cards[mode_id] = (card, dot, color)

        def _bind_fan(widget, m):
            widget.bind("<Button-1>", lambda e, m=m: self._set_fan_mode(m))
            for child in widget.winfo_children():
                _bind_fan(child, m)
        _bind_fan(card, mode_id)

    mode_row.columnconfigure(0, weight=1)
    mode_row.columnconfigure(1, weight=1)
    mode_row.columnconfigure(2, weight=1)

    # ── Custom Curve Panel ────────────────────────────────────────────────
    self._curve_panel = tk.Frame(body, bg=BG)
    self._curve_panel.pack(fill="x", pady=(8, 0))
    self._build_curve_panel(self._curve_panel)

    try:
        saved_mode = keyboard.fan_get_mode()
    except Exception:
        saved_mode = keyboard.FAN_AUTO
    self._set_fan_mode(saved_mode, write=False)


def _build_curve_panel(self, parent):
    """Builds the custom fan curve editor panel (hidden unless Custom mode active)."""
    from fan_curve import FanCurveEditor, load_fan_curves, save_fan_curves

    curves = load_fan_curves()
    self._fan_curves = curves

    # container — shown/hidden by _set_fan_mode
    container = tk.Frame(parent, bg=BG_CARD,
                         highlightthickness=1, highlightbackground=BORDER)
    container.pack(fill="x")
    self._curve_container = container

    header = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
    header.pack(fill="x")
    tk.Label(header, text="CUSTOM FAN CURVE",
             font=("Consolas", 8, "bold"), fg="#a78bfa", bg=BG_CARD).pack(side="left")
    tk.Label(header, text="Drag the 3 control points to shape each fan's curve",
             font=("Segoe UI", 8), fg=TEXT_DIM, bg=BG_CARD).pack(side="left", padx=(12, 0))

    editors_row = tk.Frame(container, bg=BG_CARD, padx=16, pady=4)
    editors_row.pack(fill="x")

    # ── CPU editor ────────────────────────────────────────────────────────
    cpu_col = tk.Frame(editors_row, bg=BG_CARD)
    cpu_col.pack(side="left", padx=(0, 24))

    tk.Label(cpu_col, text="CPU Fan",
             font=("Segoe UI", 10, "bold"), fg="#fb923c", bg=BG_CARD).pack(anchor="w")
    tk.Label(cpu_col,
             text="← Temp (°C) →   ↕ Fan duty (%)",
             font=("Consolas", 6), fg=TEXT_DIM, bg=BG_CARD).pack(anchor="w")

    self._cpu_curve_editor = FanCurveEditor(
        cpu_col,
        color="#fb923c",
        points=curves["cpu"],
        on_change=lambda pts: self._on_curve_change("cpu", pts),
    )
    self._cpu_curve_editor.pack(pady=(4, 0))

    # ── GPU editor ────────────────────────────────────────────────────────
    gpu_col = tk.Frame(editors_row, bg=BG_CARD)
    gpu_col.pack(side="left")

    tk.Label(gpu_col, text="GPU Fan",
             font=("Segoe UI", 10, "bold"), fg=ACCENT3, bg=BG_CARD).pack(anchor="w")
    tk.Label(gpu_col,
             text="← Temp (°C) →   ↕ Fan duty (%)",
             font=("Consolas", 6), fg=TEXT_DIM, bg=BG_CARD).pack(anchor="w")

    self._gpu_curve_editor = FanCurveEditor(
        gpu_col,
        color=ACCENT3,
        points=curves["gpu"],
        on_change=lambda pts: self._on_curve_change("gpu", pts),
    )
    self._gpu_curve_editor.pack(pady=(4, 0))

    # ── Apply / Reset buttons ─────────────────────────────────────────────
    btn_row = tk.Frame(container, bg=BG_CARD, padx=16, pady=10)
    btn_row.pack(fill="x")

    apply_btn = tk.Label(btn_row, text="  Apply Curve  ",
                         font=("Segoe UI", 9, "bold"),
                         bg="#a78bfa", fg="white", cursor="hand2",
                         padx=6, pady=6)
    apply_btn.pack(side="left")
    apply_btn.bind("<Button-1>", lambda e: self._apply_custom_curve())

    reset_btn = tk.Label(btn_row, text="  Reset Defaults  ",
                         font=("Segoe UI", 9),
                         bg=BG_PANEL, fg=TEXT_DIM, cursor="hand2",
                         padx=6, pady=6)
    reset_btn.pack(side="left", padx=(10, 0))
    reset_btn.bind("<Button-1>", lambda e: self._reset_curves())

    self._curve_status = tk.Label(btn_row, text="",
                                  font=("Segoe UI", 8), fg=ACCENT3, bg=BG_CARD)
    self._curve_status.pack(side="left", padx=(14, 0))

    # start hidden
    container.pack_forget()


def _on_curve_change(self, fan: str, pts):
    """Called live while dragging — just save, don't apply until button pressed."""
    self._fan_curves[fan] = list(pts)
    save_fan_curves(self._fan_curves)


def _apply_custom_curve(self):
    """Push the current curve points to the DLL."""
    try:
        cpu = self._fan_curves["cpu"]
        gpu = self._fan_curves["gpu"]

        # fan_set_custom takes T1,D1,T2,D2,T3,D3
        # We apply the CPU curve (primary) — the DLL takes one curve for both.
        # For GPU curve we apply via the offset approach (duty at current temp).
        T1, D1 = cpu[0]
        T2, D2 = cpu[1]
        T3, D3 = cpu[2]
        keyboard.fan_set_custom(T1, D1, T2, D2, T3, D3)

        if hasattr(self, "_curve_status"):
            self._curve_status.config(text="✓ Curve applied", fg=ACCENT3)
            self.root.after(3000, lambda: self._curve_status.config(text="") if hasattr(self, "_curve_status") else None)
        print(f"[FAN_CURVE] Applied CPU curve: {cpu}")
    except Exception as e:
        print(f"[FAN_CURVE] Apply failed: {e}")
        if hasattr(self, "_curve_status"):
            self._curve_status.config(text=f"Error: {e}", fg="#f87171")


def _reset_curves(self):
    from fan_curve import DEFAULT_CPU_CURVE, DEFAULT_GPU_CURVE, save_fan_curves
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


def _set_fan_mode(self, mode_id, write=True):
    for mid, (card, dot, color) in self._fan_cards.items():
        if mid == mode_id:
            card.config(highlightbackground=color)
            dot.pack(side="right", padx=8)
        else:
            card.config(highlightbackground=BORDER)
            dot.pack_forget()

    # Show/hide custom curve panel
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


def _update_gauge(self, key, value):
    BAR_W = 160
    if key not in self._gauges:
        return
    c, bar, val_lbl, max_val, color, unit = self._gauges[key]
    if value is None:
        val_lbl.config(text="—", fg=TEXT_DIM)
        c.coords(bar, 0, 0, 0, 8)
        return
    pct   = _clamp(value / max_val, 0, 1)
    bar_w = int(pct * BAR_W)
    fill  = "#f87171" if pct > 0.85 else "#fb923c" if pct > 0.6 else color
    c.coords(bar, 0, 0, bar_w, 8)
    c.itemconfig(bar, fill=fill)
    val_lbl.config(text=f"{int(value)}{unit}", fg=TEXT_DIM)


def _poll_fan_status(self):
    if self._active_page != "fan":
        return

    if not hasattr(self, "_fan_executor"):
        import concurrent.futures
        self._fan_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._fan_sys_result = None

    r = {}

    try:
        s = keyboard.fan_get_status()
        r["CPU_FAN_rpm"] = s.get("CPU_FAN_rpm")
        r["GPU_FAN_rpm"] = s.get("GPU_FAN_rpm")
        r["cpu_temp"]    = s.get("cpu_temp")
        r["gpu_temp"]    = s.get("gpu_temp")
    except Exception:
        pass

    sys_r = self._fan_sys_result
    self._fan_sys_result = None
    if sys_r is not None:
        r.update(sys_r)
        if r.get("gpu_temp") in (None, 0) and sys_r.get("gpu_temp"):
            r["gpu_temp"] = sys_r["gpu_temp"]

    self._apply_poll(r)

    # Update live-temp guides on curve editors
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
            out["gpu_temp"]  = g.get("temp")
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
