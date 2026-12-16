# Laptop Control Center

## Project layout

- `control_center.py` and `control_center_service.py` are the Python entry points.
- `src/` contains the Python hardware, UI, and utility modules.
- `ControlCenter.App/` contains the WPF app; UI, hardware services, and state are grouped under `Views/`, `Services/`, and `State/`.
- `assets/` contains shared packaged assets.
- `scripts/` contains build, setup, and diagnostic scripts.
- `packaging/` contains PyInstaller specs and the NSIS installer script.
- `artifacts/` contains generated build and distribution outputs.

## Build

Run commands from the repository root.

```powershell
dotnet build ControlCenter.App\ControlCenter.App.csproj -c Release
.\scripts\build.cmd
```

The build script publishes the self-contained WPF application, packages the Python launcher with Nuitka, and invokes NSIS when it is installed in a standard location or available on `PATH`.

The PyInstaller spec can also be built with:

```powershell
python -m PyInstaller --workpath=artifacts\build --distpath=artifacts\dist packaging\pyinstaller\GigabyteControlCenter.spec
```
