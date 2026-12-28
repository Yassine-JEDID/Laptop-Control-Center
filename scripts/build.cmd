@echo off
setlocal

cd /d "%~dp0.."
if errorlevel 1 exit /b 1

set "APP_VERSION=3.0.1"
set "DIST_ROOT=artifacts\dist\ControlCenter-v3.01"

for %%V in (
  "%ProgramFiles%\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
  "%ProgramFiles%\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"
  "%ProgramFiles%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
) do (
  if exist %%V (
    call %%V >nul
    cl /nologo /O2 /W4 /LD src\native\rgb_engine.c /Fe:src\native\rgb_engine.dll /Fo:src\native\rgb_engine.obj /link user32.lib gdi32.lib winmm.lib
    if errorlevel 1 exit /b 1
    del /q src\native\rgb_engine.obj src\native\rgb_engine.exp src\native\rgb_engine.lib 2>nul
    goto :rgb_built
  )
)
:rgb_built

if exist "%DIST_ROOT%" rmdir /s /q "%DIST_ROOT%"
mkdir "%DIST_ROOT%"
if errorlevel 1 exit /b 1

dotnet publish ControlCenter.App\ControlCenter.App.csproj -c Release -r win-x64 --self-contained true -p:PublishReadyToRun=true -p:Version=%APP_VERSION% -o "%DIST_ROOT%"
if errorlevel 1 exit /b 1

set "SIGNTOOL="
where signtool >nul 2>nul
if not errorlevel 1 set "SIGNTOOL=signtool"
if not defined SIGNTOOL (
    for /f "delims=" %%S in ('dir /b /s "%ProgramFiles(x86)%\Windows Kits\10\bin\signtool.exe" 2^>nul ^| findstr /i "\\x64\\signtool.exe$"') do (
        set "SIGNTOOL=%%S"
    )
)
if defined SIGNTOOL (
    "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com "%DIST_ROOT%\ControlCenter.App.exe" "%DIST_ROOT%\rgb_engine.dll" >nul 2>nul
    if errorlevel 1 (
        "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 "%DIST_ROOT%\ControlCenter.App.exe" "%DIST_ROOT%\rgb_engine.dll" >nul 2>nul
    )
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

if defined SIGNTOOL (
    "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com "%CD%\artifacts\Control Center Setup.exe" >nul 2>nul
    if errorlevel 1 (
        "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 "%CD%\artifacts\Control Center Setup.exe" >nul 2>nul
    )
)

echo Release 3.01 built at "%DIST_ROOT%".
