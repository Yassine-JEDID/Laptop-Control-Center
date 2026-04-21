"""
window/constants.py
-------------------
Palette, layout dimensions and icon-loading helper.
Taken verbatim from main_window.py.
"""

import os
import sys

# ── Palette ───────────────────────────────────────────────────────────────────

BG        = "#0f0f12"
BG_PANEL  = "#13131a"
BG_CARD   = "#1a1a24"
BG_HOVER  = "#202030"
ACCENT    = "#00ccff"
ACCENT2   = "#f472b6"
ACCENT3   = "#76B900"
TEXT      = "#f1f0f5"
TEXT_DIM  = "#6b6880"
BORDER    = "#262636"
SIDEBAR_W = 250
WIN_W     = 900
WIN_H     = 660

# ── Icon helpers ──────────────────────────────────────────────────────────────

def _ui_folder():
    if getattr(sys, "frozen", False) or hasattr(sys, "__compiled__"):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        # src/ui/window/constants.py  →  two levels up  →  src/ui
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "ui")


def load_icon(key, size=52):
    """Load ui/<key>.png resized to size×size. Returns PhotoImage or None."""
    try:
        from PIL import Image, ImageTk
        path = os.path.join(_ui_folder(), f"{key}.png")
        if not os.path.exists(path):
            return None
        img = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None