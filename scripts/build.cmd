@echo off
setlocal

cd /d "%~dp0.."
if errorlevel 1 exit /b 1

set "APP_VERSION=2.2.0"
set "DIST_ROOT=artifacts\dist\ControlCenter-v2.2"

if exist "%DIST_ROOT%" rmdir /s /q "%DIST_ROOT%"
mkdir "%DIST_ROOT%"
if errorlevel 1 exit /b 1

dotnet publish ControlCenter.App\ControlCenter.App.csproj -c Release -r win-x64 --self-contained true -p:PublishReadyToRun=true -p:Version=%APP_VERSION% -o "%DIST_ROOT%"
if errorlevel 1 exit /b 1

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

echo Release 2.2 built at "%DIST_ROOT%".
