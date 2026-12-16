# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]

a = Analysis(
    [str(ROOT / 'control_center.py')],
    pathex=[str(ROOT)],
    binaries=[
        (str(ROOT / 'assets' / 'InsydeDCHU.dll'), '.'),
    ],
    datas=[
        (str(ROOT / 'assets' / 'rgboff.ico'), 'assets'),
    ],
    hiddenimports=[
        'pystray._win32',
        'pynput.keyboard._win32',
        'pynput.mouse._win32',
        'pynput._util.win32',
        'PIL._tkinter_finder',
        'mss',
        'mss.windows',
        'numpy',
        'collections.abc',
        'psutil',
        'pynvml',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'pystray._darwin',
        'pystray._appindicator',
        'pystray._gtk',
        'pystray._xorg',
        'pynput.keyboard._darwin',
        'pynput.keyboard._xorg',
        'pynput.keyboard._uinput',
        'pynput.mouse._darwin',
        'pynput.mouse._xorg',
        'pynput._util.darwin',
        'pynput._util.xorg',
        'pynput._util.uinput',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Gigabyte Control Center',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / 'assets' / 'rgboff.ico'),
    uac_admin=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Gigabyte Control Center',
)