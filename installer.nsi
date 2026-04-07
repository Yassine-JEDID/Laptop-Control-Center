; ============================================================
;  Control Center — NSIS Installer Script
;  Build with: makensis installer.nsi
;  Requires: NSIS 3.x  (https://nsis.sourceforge.io)
;
;  Place this file next to:
;    dist\ControlCenter.exe   <- Nuitka onefile output
;    rgboff.ico
; ============================================================

Unicode True

; ── Metadata ────────────────────────────────────────────────
!define APP_NAME        "Control Center"
!define APP_VERSION     "1.03"
!define APP_PUBLISHER   "YassineJEDID"
!define APP_EXE         "ControlCenter.exe"
!define INSTALL_DIR     "$PROGRAMFILES64\${APP_NAME}"
!define REG_KEY         "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

; ── General ─────────────────────────────────────────────────
Name            "${APP_NAME}"
OutFile         "Control Center Setup.exe"
InstallDir      "${INSTALL_DIR}"
InstallDirRegKey HKLM "${REG_KEY}" "InstallLocation"
RequestExecutionLevel admin
SetCompressor   /SOLID lzma
BrandingText    "${APP_PUBLISHER}"

; ── Icons ───────────────────────────────────────────────────
Icon            "rgboff.ico"
UninstallIcon   "rgboff.ico"

; ── MUI Setup ───────────────────────────────────────────────
!include "MUI2.nsh"
!include "Sections.nsh"
!include "LogicLib.nsh"

!define MUI_ICON                        "rgboff.ico"
!define MUI_UNICON                      "rgboff.ico"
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

  SetOutPath "$INSTDIR"
  File "dist\${APP_EXE}"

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

  ; Checked by default
  WriteRegStr HKLM \
    "Software\Microsoft\Windows\CurrentVersion\Run" \
    "${APP_NAME}" '"$INSTDIR\${APP_EXE}" --tray'

SectionEnd

Section "Add Windows Defender exclusion (recommended)" SecDefender

  DetailPrint "Requesting user confirmation for Defender exclusion..."

  ; Create temporary script
  SetOutPath "$TEMP"
  FileOpen $0 "$TEMP\defender_prompt.ps1" w

  FileWrite $0 "$p = '$INSTDIR'$\r$\n"
  FileWrite $0 "Write-Host ''$\r$\n"
  FileWrite $0 "Write-Host '===============================' -ForegroundColor Yellow$\r$\n"
  FileWrite $0 "Write-Host ' Windows Defender Exclusion' -ForegroundColor Yellow$\r$\n"
  FileWrite $0 "Write-Host '===============================' -ForegroundColor Yellow$\r$\n"
  FileWrite $0 "Write-Host ''$\r$\n"
  FileWrite $0 "Write-Host 'The installer wants to add the following folder:'$\r$\n"
  FileWrite $0 "Write-Host $p -ForegroundColor Cyan$\r$\n"
  FileWrite $0 "Write-Host ''$\r$\n"
  FileWrite $0 "$r = Read-Host 'Do you want to allow this? (Y/N)'$\r$\n"
  FileWrite $0 "if ($r -eq 'Y' -or $r -eq 'y') {$\r$\n"
  FileWrite $0 "  try { Add-MpPreference -ExclusionPath $p -ErrorAction Stop; Write-Host 'Done.' -ForegroundColor Green }$\r$\n"
  FileWrite $0 "  catch { Write-Host 'Failed to add exclusion.' -ForegroundColor Red }$\r$\n"
  FileWrite $0 "} else {$\r$\n"
  FileWrite $0 "  Write-Host 'Skipped by user.' -ForegroundColor Yellow$\r$\n"
  FileWrite $0 "}$\r$\n"
  FileWrite $0 "Read-Host 'Press Enter to continue...'$\r$\n"

  FileClose $0

  ; Execute visibly
  ExecWait '"powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$TEMP\defender_prompt.ps1"'

SectionEnd

; ── Section descriptions (shown in components page tooltip) ─
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain}     \
    "Installs ${APP_NAME} and creates shortcuts."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartup}  \
    "Automatically starts ${APP_NAME} when Windows boots, minimized to the system tray."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDefender} \
    "Tells Windows Defender to ignore the install folder. Recommended because the app is unsigned and may otherwise be quarantined."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ── Uninstaller ─────────────────────────────────────────────
Section "Uninstall"

  ExecWait 'taskkill /f /im "${APP_EXE}"'

  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir  "$INSTDIR"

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

  ; Remove Defender exclusion
  DetailPrint "Removing Windows Defender exclusion ..."
  nsExec::ExecToLog \
    'powershell -NoProfile -ExecutionPolicy Bypass -Command \
     "Remove-MpPreference -ExclusionPath ''$INSTDIR''"'

SectionEnd
