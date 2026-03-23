"""
keyboard_view.py
----------------
Draws a full keyboard (with numpad) using tkinter Canvas.
The entire keyboard lights up with the current color.
Call set_color(r, g, b) to update it live.
"""

import tkinter as tk

# ── Key layout definition ─────────────────────────────────────────────────────
# Each key: (col, row, width, label)  — width in key units (1.0 = standard key)

ROWS = [
    # Row 0 — Fn row
    [
        (0.0,  0, 1.0, "Esc"),
        (1.25, 0, 1.0, "F1"), (2.25, 0, 1.0, "F2"), (3.25, 0, 1.0, "F3"), (4.25, 0, 1.0, "F4"),
        (5.5,  0, 1.0, "F5"), (6.5,  0, 1.0, "F6"), (7.5,  0, 1.0, "F7"), (8.5,  0, 1.0, "F8"),
        (9.75, 0, 1.0, "F9"), (10.75,0, 1.0, "F10"),(11.75,0, 1.0, "F11"),(12.75,0, 1.0, "F12"),
        (14.0, 0, 1.0, "PrtSc"),(15.0,0, 1.0, "ScrLk"),(16.0,0,1.0,"Pause"),
        # Numpad top row
        (17.25,0, 1.0, "NmLk"),(18.25,0,1.0,"N/"),(19.25,0,1.0,"N*"),(20.25,0,1.0,"N-"),
    ],
    # Row 1 — Number row
    [
        (0.0,  1, 1.0, "`"),
        (1.0,  1, 1.0, "1"),(2.0,1,1.0,"2"),(3.0,1,1.0,"3"),(4.0,1,1.0,"4"),
        (5.0,  1, 1.0, "5"),(6.0,1,1.0,"6"),(7.0,1,1.0,"7"),(8.0,1,1.0,"8"),
        (9.0,  1, 1.0, "9"),(10.0,1,1.0,"0"),(11.0,1,1.0,"-"),(12.0,1,1.0,"="),
        (13.0, 1, 2.0, "Backspace"),
        (15.0, 1, 1.0, "Ins"),(16.0,1,1.0,"Home"),(17.0,1,1.0,"PgUp"),
        (18.25,1, 1.0, "N7"),(19.25,1,1.0,"N8"),(20.25,1,1.0,"N9"),(21.25,1,1.0,"N+"),
    ],
    # Row 2 — QWERTY
    [
        (0.0,  2, 1.5, "Tab"),
        (1.5,  2, 1.0, "Q"),(2.5,2,1.0,"W"),(3.5,2,1.0,"E"),(4.5,2,1.0,"R"),
        (5.5,  2, 1.0, "T"),(6.5,2,1.0,"Y"),(7.5,2,1.0,"U"),(8.5,2,1.0,"I"),
        (9.5,  2, 1.0, "O"),(10.5,2,1.0,"P"),(11.5,2,1.0,"["),(12.5,2,1.0,"]"),
        (13.5, 2, 1.5, "\\"),
        (15.0, 2, 1.0, "Del"),(16.0,2,1.0,"End"),(17.0,2,1.0,"PgDn"),
        (18.25,2, 1.0, "N4"),(19.25,2,1.0,"N5"),(20.25,2,1.0,"N6"),
    ],
    # Row 3 — ASDF
    [
        (0.0,  3, 1.75, "Caps"),
        (1.75, 3, 1.0, "A"),(2.75,3,1.0,"S"),(3.75,3,1.0,"D"),(4.75,3,1.0,"F"),
        (5.75, 3, 1.0, "G"),(6.75,3,1.0,"H"),(7.75,3,1.0,"J"),(8.75,3,1.0,"K"),
        (9.75, 3, 1.0, "L"),(10.75,3,1.0,";"),(11.75,3,1.0,"'"),
        (12.75,3, 2.25,"Enter"),
        (18.25,3, 1.0, "N1"),(19.25,3,1.0,"N2"),(20.25,3,1.0,"N3"),(21.25,3,1.0,"NEnter"),
    ],
    # Row 4 — ZXCV
    [
        (0.0,  4, 2.25, "Shift"),
        (2.25, 4, 1.0, "Z"),(3.25,4,1.0,"X"),(4.25,4,1.0,"C"),(5.25,4,1.0,"V"),
        (6.25, 4, 1.0, "B"),(7.25,4,1.0,"N"),(8.25,4,1.0,"M"),(9.25,4,1.0,","),
        (10.25,4, 1.0, "."),(11.25,4,1.0,"/"),
        (12.25,4, 2.75,"RShift"),
        (14.0, 4, 1.0, "↑"),
        (17.0, 4, 1.0, "End2"),
        (18.25,4, 2.0, "N0"),(20.25,4,1.0,"N."),
    ],
    # Row 5 — Bottom row
    [
        (0.0,  5, 1.25, "Ctrl"),
        (1.25, 5, 1.25, "Win"),
        (2.5,  5, 1.25, "Alt"),
        (3.75, 5, 6.25, "Space"),
        (10.0, 5, 1.25, "RAlt"),
        (11.25,5, 1.25, "RWin"),
        (12.5, 5, 1.25, "Menu"),
        (13.75,5, 1.25, "RCtrl"),
        (15.0, 5, 1.0,  "←"),
        (16.0, 5, 1.0,  "↓"),
        (17.0, 5, 1.0,  "→"),
    ],
]

KEY_SIZE  = 36   # pixels per key unit
KEY_GAP   = 3    # gap between keys
CORNER_R  = 4    # corner radius


def _rounded_rect(canvas, x1, y1, x2, y2, r, **kw):
    canvas.create_arc(x1,   y1,   x1+2*r, y1+2*r, start=90,  extent=90,  style="pieslice", **kw)
    canvas.create_arc(x2-2*r,y1,  x2,     y1+2*r, start=0,   extent=90,  style="pieslice", **kw)
    canvas.create_arc(x1,   y2-2*r,x1+2*r,y2,     start=180, extent=90,  style="pieslice", **kw)
    canvas.create_arc(x2-2*r,y2-2*r,x2,   y2,     start=270, extent=90,  style="pieslice", **kw)
    canvas.create_rectangle(x1+r, y1,   x2-r, y2,   **kw)
    canvas.create_rectangle(x1,   y1+r, x2,   y2-r, **kw)


class KeyboardView(tk.Frame):
    """
    Full keyboard canvas that recolors every key when set_color() is called.
    scale: 1.0 = full size, 0.55 = compact for embedding in color tab
    """
    def __init__(self, parent, scale=1.0, **kw):
        super().__init__(parent, bg="#0d0812", **kw)

        ks = int(KEY_SIZE * scale)
        kg = max(2, int(KEY_GAP * scale))
        kr = max(2, int(CORNER_R * scale))
        font_size = max(5, int(7 * scale))

        W = int(22.5 * ks) + 20
        H = int(6.5  * ks) + 20

        self._canvas = tk.Canvas(self, width=W, height=H,
                                  bg="#0d0812", highlightthickness=0)
        self._canvas.pack(padx=6, pady=4)

        self._key_ids = []
        self._color   = (255, 60, 120)
        self._build(ks, kg, kr, font_size)
        self.set_color(*self._color)

    def _build(self, ks, kg, kr, font_size):
        canvas = self._canvas
        ox, oy = 10, 10

        for row in ROWS:
            for (col, row_idx, width, label) in row:
                x1 = ox + col * ks + kg
                y1 = oy + row_idx * (ks + kg // 2)
                x2 = x1 + width * ks - kg * 2
                y2 = y1 + ks - kg

                r = kr
                ids = []
                ids.append(canvas.create_rectangle(
                    x1+r, y1, x2-r, y2, outline="", fill="#1a1028"))
                ids.append(canvas.create_rectangle(
                    x1, y1+r, x2, y2-r, outline="", fill="#1a1028"))
                for ax, ay, start in [
                    (x1, y1, 90), (x2-2*r, y1, 0),
                    (x1, y2-2*r, 180), (x2-2*r, y2-2*r, 270)
                ]:
                    ids.append(canvas.create_arc(
                        ax, ay, ax+2*r, ay+2*r,
                        start=start, extent=90, style="pieslice",
                        outline="", fill="#1a1028"))

                cx = (x1 + x2) / 2
                cy = (y1 + y2) / 2
                short = label[:3] if len(label) > 3 else label
                lbl_id = canvas.create_text(
                    cx, cy, text=short,
                    font=("Segoe UI", font_size),
                    fill="#887799")

                self._key_ids.append((ids, lbl_id))

    def set_color(self, r, g, b):
        self._color = (r, g, b)
        # Key fill: dimmed version of the color
        fr = max(20, int(r * 0.35))
        fg = max(10, int(g * 0.35))
        fb = max(30, int(b * 0.35))
        fill_hex = f"#{fr:02x}{fg:02x}{fb:02x}"

        # Key glow (brighter, used for text/edge)
        gr2 = min(255, int(r * 0.8))
        gg  = min(255, int(g * 0.8))
        gb  = min(255, int(b * 0.8))
        glow_hex  = f"#{gr2:02x}{gg:02x}{gb:02x}"
        text_hex  = f"#{min(255,r):02x}{min(255,g):02x}{min(255,b):02x}"

        canvas = self._canvas
        for (ids, lbl_id) in self._key_ids:
            for item_id in ids:
                canvas.itemconfig(item_id, fill=fill_hex)
            canvas.itemconfig(lbl_id, fill=glow_hex)
