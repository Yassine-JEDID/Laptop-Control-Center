@echo off
setlocal

cd /d "%~dp0.."
if errorlevel 1 exit /b 1

set "APP_VERSION=2.0.0"
set "BUILD_ROOT=artifacts\build\v2.0"
set "NUITKA_DIST=%BUILD_ROOT%\nuitka\control_center.dist"
set "DIST_ROOT=artifacts\dist\ControlCenter-v2.0"

if not exist "%BUILD_ROOT%" mkdir "%BUILD_ROOT%"
if errorlevel 1 exit /b 1

dotnet publish ControlCenter.App\ControlCenter.App.csproj -c Release -r win-x64 --self-contained true -p:Version=%APP_VERSION% -o "%BUILD_ROOT%\ControlCenter.App"
if errorlevel 1 exit /b 1

python -m nuitka --standalone --windows-console-mode=disable --windows-icon-from-ico=assets\rgboff.ico --company-name=YassineJEDID --product-name="Control Center" --product-version=%APP_VERSION% --file-version=%APP_VERSION% --file-description="Laptop Control Center" --output-filename=ControlCenter.exe --output-dir="%BUILD_ROOT%\nuitka" --include-data-dir="%BUILD_ROOT%\ControlCenter.App=ControlCenter.App" --include-data-files=assets\InsydeDCHU.dll=InsydeDCHU.dll --include-data-files=assets\rgboff.ico=assets\rgboff.ico --python-flag=no_docstrings --enable-plugins=tk-inter --include-module=win32serviceutil --include-module=win32service --include-module=win32event --include-module=servicemanager control_center.py
if errorlevel 1 exit /b 1

robocopy "%BUILD_ROOT%\ControlCenter.App" "%NUITKA_DIST%\ControlCenter.App" /E /NFL /NDL /NJH /NJS /NP >nul
set "ROBOCOPY_EXIT=%ERRORLEVEL%"
if %ROBOCOPY_EXIT% GEQ 8 (
    echo Failed to stage the published WPF application.
    exit /b %ROBOCOPY_EXIT%
)

if not exist "%DIST_ROOT%" mkdir "%DIST_ROOT%"
if errorlevel 1 exit /b 1

robocopy "%NUITKA_DIST%" "%DIST_ROOT%" /E /NFL /NDL /NJH /NJS /NP >nul
set "ROBOCOPY_EXIT=%ERRORLEVEL%"
if %ROBOCOPY_EXIT% GEQ 8 (
    echo Failed to stage the Nuitka distribution.
    exit /b %ROBOCOPY_EXIT%
)

set "MAKENSIS="
where makensis >nul 2>nul
if not errorlevel 1 set "MAKENSIS=makensis"
if not defined MAKENSIS if exist "%ProgramFiles(x86)%\NSIS\makensis.exe" set "MAKENSIS=%ProgramFiles(x86)%\NSIS\makensis.exe"
if not defined MAKENSIS if exist "%ProgramFiles%\NSIS\makensis.exe" set "MAKENSIS=%ProgramFiles%\NSIS\makensis.exe"
if not defined MAKENSIS (
    echo NSIS is not installed. Standalone release is available at "%DIST_ROOT%".
    exit /b 0
)

"%MAKENSIS%" "%CD%\packaging\installer\installer.nsi"
if errorlevel 1 exit /b 1

echo Release 2.0 built at "%DIST_ROOT%".
