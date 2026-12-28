"""Interactive Fn shortcut mapper for Clevo ACPI bridge (ACPI\\CLV0001).

Run with:
    python scripts/test_fn_shortcuts.py

Press Fn + <key> (e.g. Fn + Arrow Up/Down/Left/Right).
Known codes are displayed immediately; unknown codes prompt you for a label
and are saved so you can paste the mapping back into ControlCenter.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys

IOCTL_REGISTER = 0x322404
IOCTL_GET_EVENT = 0x322408
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102

FALLBACK_DEVICE_PATH = r"\\?\ACPI#CLV0001#1#{86994c74-ad43-4812-b7e7-0c420b5c5fd7}"

KNOWN_CODES: dict[int, str] = {
    0x00: "Fn + F12",
    0x59: "Fn + \"",
    0x5D: "Fn + F1 (Touchpad Toggle)",
    0x7B: "Fn + Backspace / Delete",
    0x81: "Fn + Numpad - (Brightness Down)",
    0x82: "Fn + Numpad + (Brightness Up)",
    0x83: "Fn + Numpad / (Prev Effect)",
    0x86: "Fn + F11",
    0x8F: "Fn + &",
    0x95: "Fn + Esc (Toggle Window)",
    0x9F: "Fn + Numpad * (Next Effect)",
    0xCC: "Fn + Insert",
    0xD7: "Fn + F2",
    0xF6: "Fn + F10 (Camera Off)",
    0xF7: "Fn + F10 (Camera On)",
    0xFA: "Fn + F5",
    0xFB: "Fn + F3",
}

MAPPING_OUTPUT_PATH = Path(__file__).resolve().parent / "fn_shortcuts_discovered.json"


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def setup_win32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    cfgmgr32 = ctypes.WinDLL("cfgmgr32", use_last_error=True)

    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE

    kernel32.DeviceIoControl.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    kernel32.DeviceIoControl.restype = wintypes.BOOL

    kernel32.CreateEventW.argtypes = [
        wintypes.LPVOID,
        wintypes.BOOL,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateEventW.restype = wintypes.HANDLE

    kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
    kernel32.ResetEvent.restype = wintypes.BOOL

    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    cfgmgr32.CM_Get_Device_Interface_List_SizeW.argtypes = [
        ctypes.POINTER(wintypes.ULONG),
        ctypes.POINTER(GUID),
        wintypes.LPCWSTR,
        wintypes.ULONG,
    ]
    cfgmgr32.CM_Get_Device_Interface_List_SizeW.restype = wintypes.ULONG

    cfgmgr32.CM_Get_Device_Interface_ListW.argtypes = [
        ctypes.POINTER(GUID),
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.WCHAR),
        wintypes.ULONG,
        wintypes.ULONG,
    ]
    cfgmgr32.CM_Get_Device_Interface_ListW.restype = wintypes.ULONG

    return kernel32, cfgmgr32


def find_device_path(cfgmgr32) -> str:
    guid = GUID(
        0x86994C74,
        0xAD43,
        0x4812,
        (ctypes.c_ubyte * 8)(0xB7, 0xE7, 0x0C, 0x42, 0x0B, 0x5C, 0x5F, 0xD7),
    )
    length = wintypes.ULONG(0)
    if cfgmgr32.CM_Get_Device_Interface_List_SizeW(ctypes.byref(length), ctypes.byref(guid), None, 0) != 0:
        return FALLBACK_DEVICE_PATH
    if length.value <= 1:
        return FALLBACK_DEVICE_PATH

    buf = (wintypes.WCHAR * length.value)()
    if cfgmgr32.CM_Get_Device_Interface_ListW(ctypes.byref(guid), None, buf, length.value, 0) != 0:
        return FALLBACK_DEVICE_PATH

    raw = ctypes.wstring_at(buf, length.value)
    paths = [p for p in raw.split("\x00") if p]
    return paths[0] if paths else FALLBACK_DEVICE_PATH


def save_discovered(discovered: dict[int, str]) -> None:
    payload = {f"0x{k:02X}": v for k, v in sorted(discovered.items())}
    MAPPING_OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> int:
    kernel32, cfgmgr32 = setup_win32()
    path = find_device_path(cfgmgr32)
    print(f"Opening ACPI bridge: {path}")

    device = kernel32.CreateFileW(
        path,
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None,
    )
    if device == INVALID_HANDLE_VALUE or not device:
        err = ctypes.get_last_error()
        print(f"Failed to open ACPI\\CLV0001 (Win32 error {err}). Try running as Administrator.")
        return 1

    event_handle = kernel32.CreateEventW(None, True, False, None)
    if not event_handle:
        kernel32.CloseHandle(device)
        print("Failed to create Win32 event.")
        return 1

    discovered: dict[int, str] = {}
    if MAPPING_OUTPUT_PATH.exists():
        try:
            loaded = json.loads(MAPPING_OUTPUT_PATH.read_text(encoding="utf-8"))
            for k, v in loaded.items():
                discovered[int(k, 16)] = str(v)
        except Exception:
            pass

    try:
        reg_buf = ctypes.c_void_p(event_handle)
        bytes_ret = wintypes.DWORD(0)
        ok = kernel32.DeviceIoControl(
            device,
            IOCTL_REGISTER,
            ctypes.byref(reg_buf),
            ctypes.sizeof(ctypes.c_void_p),
            None,
            0,
            ctypes.byref(bytes_ret),
            None,
        )
        if not ok:
            err = ctypes.get_last_error()
            print(f"IOCTL_REGISTER failed (Win32 error {err}).")
            return 1

        print("Listening for Fn + key combinations... (Press Ctrl+C to stop)\n")
        out_buf = ctypes.c_uint64(0)

        while True:
            wait = kernel32.WaitForSingleObject(event_handle, 250)
            if wait == WAIT_TIMEOUT:
                continue
            if wait != WAIT_OBJECT_0:
                break

            kernel32.ResetEvent(event_handle)
            out_buf.value = 0
            if not kernel32.DeviceIoControl(
                device,
                IOCTL_GET_EVENT,
                None,
                0,
                ctypes.byref(out_buf),
                8,
                ctypes.byref(bytes_ret),
                None,
            ):
                continue

            code = int(out_buf.value) & 0xFFFFFFFF
            if code in KNOWN_CODES:
                print(f"[KNOWN]   0x{code:02X} ({code:3d}) -> {KNOWN_CODES[code]}")
            elif code in discovered:
                print(f"[MAPPED]  0x{code:02X} ({code:3d}) -> {discovered[code]}")
            else:
                print(f"\n[UNKNOWN] 0x{code:02X} ({code:3d})")
                label = input("  What key did you press? (leave blank to skip): ").strip()
                if label:
                    discovered[code] = label
                    save_discovered(discovered)
                    print(f"  Saved: 0x{code:02X} -> {label}\n")
                # Drain any queued event that arrived while typing
                kernel32.ResetEvent(event_handle)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        kernel32.CloseHandle(event_handle)
        kernel32.CloseHandle(device)

    if discovered:
        print("\nDiscovered mappings:")
        for code, label in sorted(discovered.items()):
            print(f"  0x{code:02X}: {label!r},  # ({code})")
        print(f"\nSaved to: {MAPPING_OUTPUT_PATH}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
