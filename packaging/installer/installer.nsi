; ============================================================
;  Control Center — NSIS Installer Script
;  Build from the repository root with: makensis packaging\installer\installer.nsi
;  Requires: NSIS 3.x  (https://nsis.sourceforge.io)
;
;  Compile from the repository root with:
;    makensis "%CD%\packaging\installer\installer.nsi"
; ============================================================

Unicode True

; ── Metadata ────────────────────────────────────────────────
!define ROOT_DIR        "${__FILEDIR__}\..\.."
!define APP_NAME        "Control Center"
!define APP_VERSION     "3.01"
!define APP_PUBLISHER   "YassineJEDID"
!define APP_EXE         "ControlCenter.App.exe"
!define INSTALL_DIR     "$PROGRAMFILES64\${APP_NAME}"
!define REG_KEY         "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

; ── General ─────────────────────────────────────────────────
Name            "${APP_NAME}"
OutFile         "${ROOT_DIR}\artifacts\Control Center Setup.exe"
InstallDir      "${INSTALL_DIR}"
InstallDirRegKey HKLM "${REG_KEY}" "InstallLocation"
RequestExecutionLevel admin
SetCompressor   /SOLID lzma
BrandingText    "${APP_PUBLISHER}"

; ── Version Info (PE Metadata) ───────────────────────────────
VIProductVersion "3.0.1.0"
VIFileVersion    "3.0.1.0"
VIAddVersionKey  "ProductName"     "${APP_NAME}"
VIAddVersionKey  "CompanyName"     "${APP_PUBLISHER}"
VIAddVersionKey  "FileDescription" "${APP_NAME} Installer"
VIAddVersionKey  "FileVersion"     "${APP_VERSION}"
VIAddVersionKey  "ProductVersion"  "${APP_VERSION}"
VIAddVersionKey  "LegalCopyright"  "Copyright (c) 2026 ${APP_PUBLISHER}"

; ── Icons ───────────────────────────────────────────────────
Icon            "${ROOT_DIR}\assets\rgboff.ico"
UninstallIcon   "${ROOT_DIR}\assets\rgboff.ico"

; ── MUI Setup ───────────────────────────────────────────────
!include "MUI2.nsh"
!include "Sections.nsh"
!include "LogicLib.nsh"

!define MUI_ICON                        "${ROOT_DIR}\assets\rgboff.ico"
!define MUI_UNICON                      "${ROOT_DIR}\assets\rgboff.ico"
!define MUI_WELCOMEPAGE_TITLE           "Welcome to ${APP_NAME} Setup"
!define MUI_WELCOMEPAGE_TEXT            "This wizard will install ${APP_NAME} ${APP_VERSION} on your computer.$\n$\nClick Next to continue."
!define MUI_FINISHPAGE_RUN              "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT         "Launch ${APP_NAME}"
!define MUI_ABORTWARNING

; ── Custom components page ───────────────────────────────────
; We use a components page so the user can tick/untick options.
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

; ── Sections ────────────────────────────────────────────────

; Main install — always required, greyed out
Section "!${APP_NAME} (required)" SecMain

  SectionIn RO   ; read-only = cannot be unchecked

  ; Stop/remove any legacy Python background service from v1/early v2 installs
  ExecWait 'taskkill /f /im "${APP_EXE}"'
  ExecWait 'taskkill /f /im "ControlCenter.exe"'
  nsExec::ExecToLog 'sc stop ControlCenter'
  nsExec::ExecToLog 'sc delete ControlCenter'

  SetOutPath "$INSTDIR"
  File /r "${ROOT_DIR}\artifacts\dist\ControlCenter-v3.01\*.*"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  ; Registry — Add/Remove Programs
  WriteRegStr   HKLM "${REG_KEY}" "DisplayName"      "${APP_NAME}"
  WriteRegStr   HKLM "${REG_KEY}" "DisplayVersion"   "${APP_VERSION}"
  WriteRegStr   HKLM "${REG_KEY}" "Publisher"        "${APP_PUBLISHER}"
  WriteRegStr   HKLM "${REG_KEY}" "InstallLocation"  "$INSTDIR"
  WriteRegStr   HKLM "${REG_KEY}" "UninstallString"  "$INSTDIR\Uninstall.exe"
  WriteRegStr   HKLM "${REG_KEY}" "DisplayIcon"      "$INSTDIR\${APP_EXE}"
  WriteRegDWORD HKLM "${REG_KEY}" "NoModify"         1
  WriteRegDWORD HKLM "${REG_KEY}" "NoRepair"         1

  ; Always run as admin
  WriteRegStr HKLM \
    "SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" \
    "$INSTDIR\${APP_EXE}" "RUNASADMIN"

  ; Start Menu + Desktop shortcuts
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut  "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" \
                  "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
  CreateShortcut  "$DESKTOP\${APP_NAME}.lnk" \
                  "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0

SectionEnd

; ── Optional: start with Windows ────────────────────────────
Section "Start with Windows (launch minimized to tray)" SecStartup

  ; Checked by default — use Task Scheduler with HIGHEST privileges so Windows
  ; launches the elevated app at logon without a UAC prompt or Run-key block.
  DeleteRegValue HKLM "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_NAME}"
  nsExec::ExecToLog 'schtasks /Create /TN "LaptopControlCenter" /TR "\"$INSTDIR\${APP_EXE}\" --tray" /SC ONLOGON /RL HIGHEST /F'

SectionEnd

Section "Add Windows Defender exclusion (recommended)" SecDefender

  DetailPrint "Adding Windows Defender exclusions for the install folder and executables ..."
  nsExec::ExecToLog \
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command \
     "$$ErrorActionPreference = ''Stop''; \
      Add-MpPreference -ExclusionPath ''$INSTDIR''; \
      Add-MpPreference -ExclusionProcess ''$INSTDIR\${APP_EXE}''"'

SectionEnd

; ── Section descriptions (shown in components page tooltip) ─
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain}     \
    "Installs ${APP_NAME} and creates Start Menu and Desktop shortcuts."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartup}  \
    "Automatically starts ${APP_NAME} when Windows boots, minimized to the system tray."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDefender} \
    "Adds Windows Defender exclusions for the install folder and both executables. Recommended because the app is unsigned and may otherwise be quarantined."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ── Uninstaller ─────────────────────────────────────────────
Section "Uninstall"

  ExecWait 'taskkill /f /im "${APP_EXE}"'
  nsExec::ExecToLog 'sc stop ControlCenter'
  nsExec::ExecToLog 'sc delete ControlCenter'

  RMDir /r "$INSTDIR"

  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"

  ; Remove all registry entries
  DeleteRegKey   HKLM "${REG_KEY}"
  DeleteRegValue HKLM \
    "SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" \
    "$INSTDIR\${APP_EXE}"
  DeleteRegValue HKLM \
    "Software\Microsoft\Windows\CurrentVersion\Run" \
    "${APP_NAME}"
  nsExec::ExecToLog 'schtasks /Delete /TN "LaptopControlCenter" /F'

  ; Remove Defender exclusion
  DetailPrint "Removing Windows Defender exclusions ..."
  nsExec::ExecToLog \
    'powershell -NoProfile -ExecutionPolicy Bypass -Command \
     "$$ErrorActionPreference = ''SilentlyContinue''; \
      Remove-MpPreference -ExclusionPath ''$INSTDIR''; \
      Remove-MpPreference -ExclusionProcess ''$INSTDIR\${APP_EXE}''"'

SectionEnd
