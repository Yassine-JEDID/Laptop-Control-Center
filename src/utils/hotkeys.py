"""
hotkeys.py
----------
Global keyboard shortcuts via Windows RegisterHotKey API.
No pynput — fully ctypes-based, safe on Python 3.13 Windows Store.

Hotkeys:
  Alt + Numpad *   → next effect
  Alt + Numpad /   → previous effect
  Alt + Numpad +   → brightness +20
  Alt + Numpad -   → brightness -20
  Alt + Escape     → show/hide window
"""

import ctypes
import ctypes.wintypes
import threading
from typing import Callable

# ── Windows constants ─────────────────────────────────────────────────────────

MOD_ALT        = 0x0001
MOD_NOREPEAT   = 0x4000

VK_MULTIPLY    = 0x6A   # Numpad *
VK_DIVIDE      = 0x6F   # Numpad /
VK_ADD         = 0x6B   # Numpad +
VK_SUBTRACT    = 0x6D   # Numpad -
VK_ESCAPE      = 0x1B

WM_HOTKEY      = 0x0312
WM_QUIT        = 0x0012

HWND_MESSAGE   = ctypes.cast(ctypes.c_void_p(-3), ctypes.wintypes.HWND)

# Hotkey IDs
_ID_NEXT   = 1
_ID_PREV   = 2
_ID_BRI_UP = 3
_ID_BRI_DN = 4
_ID_TOGGLE = 5

EFFECTS = [
    "screen_sync",
    "screen_sweep",
    "wave_rgb",
    "breathing",
    "fire",
    "ocean",
    "random_flash",
    "static",
]


class HotkeyManager:
    def __init__(self,
                 on_effect:      Callable[[str], None],
                 on_brightness:  Callable[[int], None],
                 on_tray_toggle: Callable[[], None] = None):
        self._on_effect      = on_effect
        self._on_brightness  = on_brightness
        self._on_tray_toggle = on_tray_toggle
        self._effect_idx     = 0
        self._thread         = None
        self._hwnd           = None

    def set_effect_index(self, effect: str):
        try:
            self._effect_idx = EFFECTS.index(effect)
        except ValueError:
            pass

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        if self._hwnd:
            ctypes.windll.user32.PostMessageW(self._hwnd, WM_QUIT, 0, 0)

    def _run(self):
        user32 = ctypes.windll.user32

        # Create a message-only window to receive WM_HOTKEY
        # (RegisterHotKey with hwnd=None posts to the thread queue;
        #  using a real HWND_MESSAGE window is cleaner)
        WS_OVERLAPPED = 0x00000000

        class WNDCLASSEX(ctypes.Structure):
            _fields_ = [
                ("cbSize",        ctypes.c_uint),
                ("style",         ctypes.c_uint),
                ("lpfnWndProc",   ctypes.c_void_p),
                ("cbClsExtra",    ctypes.c_int),
                ("cbWndExtra",    ctypes.c_int),
                ("hInstance",     ctypes.wintypes.HANDLE),
                ("hIcon",         ctypes.wintypes.HANDLE),
                ("hCursor",       ctypes.wintypes.HANDLE),
                ("hbrBackground", ctypes.wintypes.HANDLE),
                ("lpszMenuName",  ctypes.wintypes.LPCWSTR),
                ("lpszClassName", ctypes.wintypes.LPCWSTR),
                ("hIconSm",       ctypes.wintypes.HANDLE),
            ]

        DefWindowProcW = user32.DefWindowProcW
        DefWindowProcW.restype  = ctypes.c_long
        DefWindowProcW.argtypes = [
            ctypes.wintypes.HWND, ctypes.c_uint,
            ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.wintypes.HWND,
            ctypes.c_uint, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM)

        wnd_proc = WNDPROC(lambda h, m, w, l: DefWindowProcW(h, m, w, l))

        cls_name = "CC_HotkeyWindow"
        wc = WNDCLASSEX()
        wc.cbSize        = ctypes.sizeof(WNDCLASSEX)
        wc.lpfnWndProc   = ctypes.cast(wnd_proc, ctypes.c_void_p)
        wc.hInstance     = ctypes.windll.kernel32.GetModuleHandleW(None)
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        # Set argtypes so hWndParent (arg 9) is treated as c_void_p,
        # avoiding the 32-bit overflow when passing HWND_MESSAGE = -3.
        user32.CreateWindowExW.argtypes = [
            ctypes.wintypes.DWORD,   # dwExStyle
            ctypes.wintypes.LPCWSTR, # lpClassName
            ctypes.wintypes.LPCWSTR, # lpWindowName
            ctypes.wintypes.DWORD,   # dwStyle
            ctypes.c_int,            # X
            ctypes.c_int,            # Y
            ctypes.c_int,            # nWidth
            ctypes.c_int,            # nHeight
            ctypes.c_void_p,         # hWndParent  ← must be void* for HWND_MESSAGE
            ctypes.wintypes.HMENU,   # hMenu
            ctypes.wintypes.HINSTANCE, # hInstance
            ctypes.c_void_p,         # lpParam
        ]
        user32.CreateWindowExW.restype = ctypes.wintypes.HWND

        hwnd = user32.CreateWindowExW(
            0, cls_name, "CC_Hotkeys",
            WS_OVERLAPPED, 0, 0, 0, 0,
            -3,   # HWND_MESSAGE as raw int — argtypes maps it to c_void_p
            None, wc.hInstance, None)

        if not hwnd:
            print("[HOTKEYS] Failed to create message window — hotkeys disabled")
            return

        self._hwnd = hwnd

        mods = MOD_ALT | MOD_NOREPEAT
        user32.RegisterHotKey(hwnd, _ID_NEXT,   mods, VK_MULTIPLY)
        user32.RegisterHotKey(hwnd, _ID_PREV,   mods, VK_DIVIDE)
        user32.RegisterHotKey(hwnd, _ID_BRI_UP, mods, VK_ADD)
        user32.RegisterHotKey(hwnd, _ID_BRI_DN, mods, VK_SUBTRACT)
        user32.RegisterHotKey(hwnd, _ID_TOGGLE, mods, VK_ESCAPE)

        print("[OK] Global hotkeys — Alt+Numpad */: cycle | "
              "Alt+Numpad +-: brightness | Alt+Esc: toggle")

        class MSG(ctypes.Structure):
            _fields_ = [
                ("hwnd",    ctypes.wintypes.HWND),
                ("message", ctypes.c_uint),
                ("wParam",  ctypes.wintypes.WPARAM),
                ("lParam",  ctypes.wintypes.LPARAM),
                ("time",    ctypes.wintypes.DWORD),
                ("pt",      ctypes.wintypes.POINT),
            ]

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY:
                self._handle(msg.wParam)
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        # Unregister before exit
        for hid in (_ID_NEXT, _ID_PREV, _ID_BRI_UP, _ID_BRI_DN, _ID_TOGGLE):
            user32.UnregisterHotKey(hwnd, hid)

    def _handle(self, hotkey_id):
        if hotkey_id == _ID_NEXT:
            self._effect_idx = (self._effect_idx + 1) % len(EFFECTS)
            self._on_effect(EFFECTS[self._effect_idx])

        elif hotkey_id == _ID_PREV:
            self._effect_idx = (self._effect_idx - 1) % len(EFFECTS)
            self._on_effect(EFFECTS[self._effect_idx])

        elif hotkey_id == _ID_BRI_UP:
            self._on_brightness(+20)

        elif hotkey_id == _ID_BRI_DN:
            self._on_brightness(-20)

        elif hotkey_id == _ID_TOGGLE:
            if self._on_tray_toggle:
                self._on_tray_toggle()
