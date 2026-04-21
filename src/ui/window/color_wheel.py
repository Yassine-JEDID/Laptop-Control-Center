"""
window/color_wheel.py
---------------------
HSV color-wheel widget. Taken verbatim from main_window.py.
Value locked at 1.0 — wheel picks hue + saturation only.
"""

import math
import tkinter as tk

from .constants import BG_PANEL
from .state     import _hsv_to_rgb, _rgb_to_hsv


class ColorWheel(tk.Canvas):
    SIZE = 200

    def __init__(self, parent, on_color, **kw):
        super().__init__(parent, width=self.SIZE, height=self.SIZE,
                         bg=BG_PANEL, highlightthickness=0, **kw)
        self.on_color = on_color
        self._hue = 0.0; self._sat = 1.0
        self._img = None
        self._cx = self._cy = self.SIZE // 2
        self._r  = self.SIZE // 2 - 2
        self._draw_wheel(); self._draw_cursor()
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>",     self._on_drag)

    def _draw_wheel(self):
        if self._img: return
        size = self.SIZE; img = tk.PhotoImage(width=size, height=size)
        cx = cy = size//2; r = size//2 - 2; rows = []
        for y in range(size):
            row = []
            for x in range(size):
                dx=x-cx; dy=y-cy; dist=math.hypot(dx,dy)
                if dist<=r:
                    hue=(math.degrees(math.atan2(-dy,dx))+360)%360
                    rv,gv,bv=_hsv_to_rgb(hue, dist/r, 1.0)
                    row.append(f"#{rv:02x}{gv:02x}{bv:02x}")
                else:
                    row.append(BG_PANEL)
            rows.append("{"+' '.join(row)+"}")
        img.put(' '.join(rows)); self._img=img
        self.create_image(0,0,anchor="nw",image=img,tags="wheel")

    def _draw_cursor(self):
        self.delete("cursor")
        angle=math.radians(self._hue); dist=self._sat*self._r
        cx=self._cx+dist*math.cos(angle); cy=self._cy-dist*math.sin(angle)
        self.create_oval(cx-6,cy-6,cx+6,cy+6,outline="white",width=2,tags="cursor")

    def _on_press(self, e): self._pick(e.x, e.y)
    def _on_drag(self, e):  self._pick(e.x, e.y)

    def _pick(self, x, y):
        dx=x-self._cx; dy=y-self._cy; dist=math.hypot(dx,dy)
        if dist<=self._r+8:
            self._hue=(math.degrees(math.atan2(-dy,dx))+360)%360
            self._sat=min(1.0, dist/self._r)
        self._draw_cursor()
        r,g,b=_hsv_to_rgb(self._hue, self._sat, 1.0)
        self.on_color(r,g,b)

    def set_color(self, r, g, b):
        h,s,_=_rgb_to_hsv(r,g,b)
        self._hue=h; self._sat=s
        self._draw_cursor()