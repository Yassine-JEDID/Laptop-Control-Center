# Laptop Control Center

A lightweight, native Windows replacement for Clevo / Gigabyte Control Center built with **.NET 10 WPF** and **native C** engines (`rgb_engine.dll`, `audio_router.dll`, and `ControlCenterService.exe`).

## Features

- **Keyboard & Quick Toggles**
  - Per-color RGB wheel, RGB sliders, intensity control, favorite colors, and native C effects (**Screen Sync**, **Screen Sweep**, **RGB Wave**, **Breathing**, **Fire**, **Ocean**, **Random Flash**, **Static**).
  - Hardware & system quick toggles: Camera, Touchpad, Num/Scr/Caps Lock, Win Lock, Win-Fn swap, Fn Lock, Airplane mode, Wi-Fi adapter reset, and AdGuard DNS.
  - Hardware `Fn` hotkey listener with on-screen display (OSD) notifications and `Fn + Esc` window toggle.
- **Power, Cooling & Battery**
  - Power modes (**Performance**, **Entertainment**, **Quiet**, **Power Saving**).
  - Live CPU & GPU telemetry (temperature, fan RPM, frequency, package/GPU power, utilization, RAM/VRAM).
  - Cooling modes (**Automatic**, **Maximum**, **Custom**) with separate CPU & GPU fan curves and fan offset.
  - Battery charge profiles (**Max 95%–100%**, **Recommended 70%–80%**, **Custom**) and **Full Charge 1×**.
- **Display & Audio**
  - **Display:** Screen intensity (WMI brightness) and Blue light filter sliders.
  - **Multi-Output Audio:** Driverless WASAPI loopback router to mirror system audio to multiple outputs simultaneously with per-device volume, Bluetooth sync delay compensation, and automatic disconnect handling.
- **Settings & Background Service**
  - Light, Dark (true black), Follow system, and Custom background themes with custom accent color.
  - Idle RGB dim/turn-off timers, boot effect, sleep timer, and UAC-free **Start on boot** managed via `ControlCenterService.exe`.
  - Built-in stock Clevo software detector/remover and GitHub release update checker (with 7-day ignore).

## Project Layout

- `ControlCenter.App/` — .NET 10 WPF application (`Views/`, `Services/`, `State/`, `Program.cs`).
- `src/native/` — Native C modules:
  - `rgb_engine.c` / `rgb_engine.h` — DXGI Desktop Duplication + GDI screen capture and hardware RGB effect loop.
  - `audio_router.c` / `audio_router.h` — WASAPI loopback multi-output audio router and default endpoint switcher.
  - `cc_service.c` — Lightweight Windows Service (`ControlCenter`) for session startup, Wi-Fi reset, and UAC-free startup configuration.
- `src/core/InsydeDCHU.dll` — Vendor EC/DCHU bridge library.
- `build/` — Single-source `version.txt`, `build.cmd`, and `installer.nsi` (NSIS installer script).
- `assets/` — Packaged application icons.
- `artifacts/` — Generated distribution folder and versioned NSIS installer (`Control Center Setup v<version>.exe`).

## Build

### Prerequisites

- **.NET 10 SDK** (`net10.0-windows`)
- **Visual Studio 2022** (Community / Enterprise / BuildTools with MSVC x64 C++ tools)
- **NSIS** (`makensis` on `PATH` or standard install path) for building the Windows installer

### Commands

Run from the repository root:

```powershell
# Build & package native C DLLs/service, self-contained WPF app, and NSIS installer
.\build\build.cmd

# Or build only the WPF project during development
dotnet build ControlCenter.App\ControlCenter.App.csproj -c Release
```

The version number is read from `build\version.txt` by `ControlCenter.App.csproj`, `build\build.cmd`, and `build\installer.nsi`.
