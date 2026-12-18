"""
window/state.py
---------------
Shared mutable state dict, widget registry and pure helper functions.
Taken verbatim from main_window.py.
"""

# ── Shared state ──────────────────────────────────────────────────────────────

_state = {
    "color":         (255, 60, 180),
    "brightness":    200,
    "speed":         2.0,
    "effect_speeds":  {},
    "effect_thread": None,
    "screen_thread": None,
    "active_effect": "static",
}

_widgets = {}

# ── Pure helpers ──────────────────────────────────────────────────────────────

def _hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"

def _clamp(v, lo, hi):
    return max(lo, min(hi, v))

def _hsv_to_rgb(h, s, v):
    h = h % 360
    c = v * s; x = c * (1 - abs((h / 60) % 2 - 1)); m = v - c
    if   h < 60:  r, g, b = c, x, 0
    elif h < 120: r, g, b = x, c, 0
    elif h < 180: r, g, b = 0, c, x
    elif h < 240: r, g, b = 0, x, c
    elif h < 300: r, g, b = x, 0, c
    else:         r, g, b = c, 0, x
    return int((r+m)*255), int((g+m)*255), int((b+m)*255)

def _rgb_to_hsv(r, g, b):
    r, g, b = r/255, g/255, b/255
    cmax = max(r,g,b); cmin = min(r,g,b); diff = cmax - cmin
    if diff == 0:       h = 0
    elif cmax == r:     h = (60*((g-b)/diff))%360
    elif cmax == g:     h = 60*((b-r)/diff)+120
    else:               h = 60*((r-g)/diff)+240
    s = 0 if cmax == 0 else diff/cmax
    return h, s, cmax

def _stop_all():
    t = _state["effect_thread"]
    if t: t.stop()
    _state["effect_thread"] = None
    t = _state["screen_thread"]
    if t: t.stop()
    _state["screen_thread"] = None
    _state["active_effect"] = None
