"""
dll_bridge.py
-------------
ctypes wrapper for InsydeDCHU.dll
Exposes a singleton `keyboard` used throughout the app.
"""

import ctypes
import os

DLL_PATH = os.path.join(os.path.dirname(__file__), "InsydeDCHU.dll")


class KeyboardDLL:
    def __init__(self):
        self.dll = None
        self.available = False
        self._load()

    def _load(self):
        try:
            self.dll = ctypes.WinDLL(DLL_PATH)
            self.dll.SetDCHU_Data.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int]
            self.dll.SetDCHU_Data.restype = ctypes.c_int
            self.dll.WriteAppSettings.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            self.dll.WriteAppSettings.restype = ctypes.c_int
            self.dll.ReadAppSettings.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
            self.dll.ReadAppSettings.restype = ctypes.c_int
            self.available = True
            print("[OK] InsydeDCHU.dll loaded")
        except Exception as e:
            print(f"[DEMO] DLL not loaded: {e}")

    def set_colour(self, r: int, g: int, b: int):
        if not self.available:
            return
        buf = (ctypes.c_ubyte * 4)(g, r, b, 240)
        self.dll.SetDCHU_Data(103, buf, 4)
        rgb = (ctypes.c_ubyte * 3)(r, g, b)
        self.dll.WriteAppSettings(2, 81, 3, ctypes.cast(rgb, ctypes.POINTER(ctypes.c_ubyte)))
        mode = (ctypes.c_ubyte * 1)(8)
        self.dll.WriteAppSettings(2, 32, 1, ctypes.cast(mode, ctypes.POINTER(ctypes.c_ubyte)))

    def set_brightness(self, value: int):
        if not self.available:
            return
        buf = (ctypes.c_ubyte * 4)(value, 0, 0, 244)
        self.dll.SetDCHU_Data(103, buf, 4)
        v = (ctypes.c_ubyte * 1)(value)
        self.dll.WriteAppSettings(2, 35, 1, ctypes.cast(v, ctypes.POINTER(ctypes.c_ubyte)))


keyboard = KeyboardDLL()