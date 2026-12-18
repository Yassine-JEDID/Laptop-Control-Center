"""
Read-only live Fn key event monitor using InsydeDCHU.dll.

Maps Clevo/Tuxedo GET_EVENT (0x01) codes confirmed on this laptop and watches
AppSettings(2, 32, 16) so repeated presses of Fn+Numpad + / - / * are detected
even when GET_EVENT stays latched at the last code.

Never performs EC writes.

Usage (run as Administrator):
    py scripts/probe_fn_events.py
"""

from __future__ import annotations

import ctypes
import os
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DLL_CANDIDATES = (
    os.path.join(ROOT, "src", "core", "InsydeDCHU.dll"),
    os.path.join(ROOT, "assets", "InsydeDCHU.dll"),
)
POLL_INTERVAL_SECONDS = 0.04

# Confirmed on this laptop / tuxedo-drivers (clevo_wmi.c / tuxedo-wmi.c).
EVENT_NAMES = {
    0x00: "Fn + F12 / idle",
    0x59: "Fn + 3 (\")",
    0x5D: "Fn + F1  (Touchpad toggle)",
    0x7B: "Fn + Backspace",
    0x81: "Fn + Numpad -  (KB brightness down)",
    0x82: "Fn + Numpad +  (KB brightness up)",
    0x83: "Fn + Numpad /  (KB next mode / effect)",
    0x86: "Fn + F11",
    0x8F: "Fn + 1 (&)  (Fan boost)",
    0x95: "Fn + Esc  (Control Center)",
    0x9F: "Fn + Numpad *  (KB backlight toggle)",
    0xCC: "Fn + Insert",
    0xD7: "Fn + F2  (Screen backlight toggle)",
    0xF4: "Airplane mode hotkey",
    0xF7: "Fn + F10",
    0xFA: "Fn + F5  (Mute)",
    0xFB: "Fn + F3",
}


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _resolve_dll() -> str:
    for path in DLL_CANDIDATES:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"InsydeDCHU.dll not found in: {DLL_CANDIDATES}")


def _load_dll(dll_path: str):
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # STA COM
    except Exception:
        pass

    dll = ctypes.WinDLL(dll_path)
    dll.GetDCHU_Data_Integer.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    dll.GetDCHU_Data_Integer.restype = ctypes.c_int
    dll.ReadAppSettings.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_ubyte),
    ]
    dll.ReadAppSettings.restype = ctypes.c_int
    return dll


def _read_event(dll) -> tuple[int, int]:
    val = ctypes.c_int(0)
    ret = dll.GetDCHU_Data_Integer(1, ctypes.byref(val))
    return int(ret), int(val.value) & 0xFF


def _read_app(dll, page: int, offset: int, length: int) -> tuple[int, bytes]:
    buf = (ctypes.c_ubyte * length)()
    ret = dll.ReadAppSettings(page, offset, length, buf)
    return int(ret), bytes(buf)


def _stamp() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def _describe_event(code: int) -> str:
    return EVENT_NAMES.get(code, f"Unknown Fn event (0x{code:02X})")


def _print_summary(discovered: dict[int, str], app_changes: list[str]) -> None:
    print("\n=== Discovered Fn Events (paste this back) ===")
    if discovered:
        for code in sorted(discovered):
            print(f"    0x{code:02X}: {discovered[code]!r},  # ({code})")
    else:
        print("    (no new GET_EVENT codes labeled)")
    if app_changes:
        print("\n=== Other AppSettings[2,32..47] Changes ===")
        for line in app_changes:
            print(f"    {line}")
    print("==============================================\n")


def main() -> int:
    if not _is_admin():
        print("[WARN] Run as Administrator so InsydeDCHU.dll can read EC events.")

    dll_path = _resolve_dll()
    dll = _load_dll(dll_path)
    print(f"[OK] Loaded {dll_path}")

    known = dict(EVENT_NAMES)
    discovered: dict[int, str] = {}
    app_changes: list[str] = []

    prev_ev_ret, prev_ev = _read_event(dll)
    prev_app_ret, prev_app = _read_app(dll, 2, 32, 16)
    print(f"[INIT] Last latched GET_EVENT: 0x{prev_ev:02X} ({prev_ev}) -> {_describe_event(prev_ev)}")
    print(f"[INIT] AppSettings[2,32..47]:  ret={prev_app_ret} rgb_off={prev_app[2]} brightness={prev_app[3]}")
    print()
    print("Press Fn combinations now (Ctrl+C to stop and print summary).")
    print("When an unrecognized GET_EVENT code appears, you'll be asked what key you pressed")
    print("(type 'q' to stop, or press Enter to skip).")
    print("Note: GET_EVENT stays latched, so pressing the exact same Fn key twice in a row")
    print("      only repeats here if it also changes a byte in AppSettings[2,32..47].\n")

    try:
        while True:
            ev_ret, ev = _read_event(dll)
            if (ev_ret, ev) != (prev_ev_ret, prev_ev):
                if ev in known:
                    print(
                        f"[{_stamp()}] PRESSED: {known[ev]}  "
                        f"[GET_EVENT=0x{ev:02X} / {ev}, ret={ev_ret}]"
                    )
                    prev_ev_ret, prev_ev = ev_ret, ev
                else:
                    print(
                        f"\n[{_stamp()}] UNKNOWN: GET_EVENT=0x{ev:02X} ({ev}, ret={ev_ret})"
                    )
                    try:
                        label = input("  What key did you press? (Enter to skip, 'q' to finish): ").strip()
                    except EOFError:
                        break
                    if label.lower() == "q":
                        break
                    if label:
                        known[ev] = label
                        discovered[ev] = label
                        print(f"  Saved: 0x{ev:02X} -> {label!r}\n")
                    else:
                        print(f"  Skipped 0x{ev:02X}\n")
                    # Re-sync after blocking input so stray changes don't flood prompts.
                    prev_ev_ret, prev_ev = _read_event(dll)
                    prev_app_ret, prev_app = _read_app(dll, 2, 32, 16)
                    continue

            app_ret, app = _read_app(dll, 2, 32, 16)
            if app_ret == prev_app_ret and app != prev_app:
                old_off, new_off = prev_app[2], app[2]
                old_bri, new_bri = prev_app[3], app[3]

                if new_off != old_off:
                    state = "OFF" if new_off else "ON"
                    print(f"[{_stamp()}] PRESSED: Fn + Numpad *  (KB backlight -> {state})")

                if new_bri != old_bri:
                    direction = "up" if new_bri > old_bri else "down"
                    key = "Fn + Numpad +" if new_bri > old_bri else "Fn + Numpad -"
                    print(f"[{_stamp()}] PRESSED: {key}  (KB brightness {direction}: {old_bri} -> {new_bri})")

                other_diffs = [
                    f"[2,{32 + i}]: 0x{a:02X}->0x{b:02X}"
                    for i, (a, b) in enumerate(zip(prev_app, app))
                    if a != b and i not in (2, 3)
                ]
                if other_diffs:
                    line = f"[{_stamp()}] {' '.join(other_diffs)} (last GET_EVENT=0x{prev_ev:02X})"
                    print(f"APP_STATE changed: {line}")
                    app_changes.append(line)

                prev_app = app
            elif app_ret != prev_app_ret:
                prev_app_ret, prev_app = app_ret, app

            time.sleep(POLL_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        _print_summary(discovered, app_changes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
