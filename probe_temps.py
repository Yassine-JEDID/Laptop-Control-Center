"""
probe_temps.py
--------------
Dumps fan buffer repeatedly so we can identify which bytes
are CPU temp, GPU temp, and which change with fan mode.
Run as Administrator.
"""
import ctypes, os, time

DLL_PATH = os.path.join(os.path.dirname(__file__), "InsydeDCHU.dll")
dll = ctypes.WinDLL(DLL_PATH)
dll.GetDCHU_Data_Buffer.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]
dll.GetDCHU_Data_Buffer.restype  = ctypes.c_int

def read(cmd):
    buf = (ctypes.c_ubyte * 256)()
    dll.GetDCHU_Data_Buffer(cmd, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    return list(buf)

print("Sampling cmd=12 every 2s. Press Ctrl+C to stop.")
print("Watch which bytes change when you switch fan modes.")
print()
print(f"{'idx':>4}  " + "  ".join(f"{i:>3}" for i in range(32)))
print("-" * 130)

prev = None
while True:
    data = read(12)
    row  = data[:32]
    if row != prev:
        changed = []
        if prev:
            changed = [i for i in range(32) if row[i] != prev[i]]
        markers = ["^^" if i in changed else "  " for i in range(32)]
        print("val:  " + "  ".join(f"{v:>3}" for v in row))
        if changed:
            print("chg:  " + "  ".join(m for m in markers))
            print()
        prev = row
    time.sleep(2)