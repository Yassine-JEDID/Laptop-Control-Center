
@echo off
dotnet build ControlCenter.App\ControlCenter.App.csproj -c Debug --no-restore
setlocal

cd /d "%~dp0.."
if errorlevel 1 exit /b 1

set "APP_VERSION="
for /f "usebackq tokens=* delims= " %%A in ("build\version.txt") do (
    if not defined APP_VERSION set "APP_VERSION=%%A"
)
if not defined APP_VERSION (
    echo Failed to read version from build\version.txt
    exit /b 1
)

set "PE_VERSION=%APP_VERSION%"
for /f "tokens=1-4 delims=." %%a in ("%APP_VERSION%") do (
    if "%%c"=="" (
        set "PE_VERSION=%%a.%%b.0.0"
    ) else if "%%d"=="" (
        set "PE_VERSION=%%a.%%b.%%c.0"
    ) else (
        set "PE_VERSION=%%a.%%b.%%c.%%d"
    )
)

set "DIST_ROOT=artifacts\dist\ControlCenter-v%APP_VERSION%"
set "INSTALLER_EXE=%CD%\artifacts\Control Center Setup v%APP_VERSION%.exe"

for %%V in (
  "%ProgramFiles%\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
  "%ProgramFiles%\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"
  "%ProgramFiles%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
) do (
  if exist %%V (
    call %%V >nul
    cl /nologo /O2 /W4 /LD src\native\rgb_engine.c /Fe:src\native\rgb_engine.dll /Fo:src\native\rgb_engine.obj /link user32.lib gdi32.lib winmm.lib ole32.lib
    if errorlevel 1 exit /b 1
    del /q src\native\rgb_engine.obj src\native\rgb_engine.exp src\native\rgb_engine.lib 2>nul
    cl /nologo /O2 /W4 /LD src\native\audio_router.c /Fe:src\native\audio_router.dll /Fo:src\native\audio_router.obj /link ole32.lib avrt.lib uuid.lib
    if errorlevel 1 exit /b 1
    del /q src\native\audio_router.obj src\native\audio_router.exp src\native\audio_router.lib 2>nul
    cl /nologo /O2 /W4 src\native\cc_service.c /Fe:src\native\ControlCenterService.exe /Fo:src\native\cc_service.obj /link advapi32.lib wtsapi32.lib userenv.lib
    if errorlevel 1 exit /b 1
    del /q src\native\cc_service.obj 2>nul
    goto :rgb_built
  )
)
:rgb_built

if exist "%DIST_ROOT%" rmdir /s /q "%DIST_ROOT%"
mkdir "%DIST_ROOT%"
if errorlevel 1 exit /b 1

dotnet publish ControlCenter.App\ControlCenter.App.csproj -c Release -r win-x64 --self-contained true -p:PublishReadyToRun=true -p:Version=%APP_VERSION% -o "%DIST_ROOT%"
if errorlevel 1 exit /b 1
copy /y "src\native\ControlCenterService.exe" "%DIST_ROOT%\ControlCenterService.exe" >nul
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
    "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com "%DIST_ROOT%\ControlCenter.App.exe" "%DIST_ROOT%\ControlCenterService.exe" "%DIST_ROOT%\rgb_engine.dll" "%DIST_ROOT%\audio_router.dll" >nul 2>nul
    if errorlevel 1 (
        "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 "%DIST_ROOT%\ControlCenter.App.exe" "%DIST_ROOT%\ControlCenterService.exe" "%DIST_ROOT%\rgb_engine.dll" "%DIST_ROOT%\audio_router.dll" >nul 2>nul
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

"%MAKENSIS%" /DAPP_VERSION=%APP_VERSION% /DPE_VERSION=%PE_VERSION% /DDIST_ROOT="%CD%\%DIST_ROOT%" "%CD%\build\installer.nsi"
if errorlevel 1 exit /b 1

if defined SIGNTOOL (
    "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com "%INSTALLER_EXE%" >nul 2>nul
    if errorlevel 1 (
        "%SIGNTOOL%" sign /n "YassineJEDID" /fd SHA256 "%INSTALLER_EXE%" >nul 2>nul
    )
)

echo Release %APP_VERSION% built at "%DIST_ROOT%" and "%INSTALLER_EXE%".
