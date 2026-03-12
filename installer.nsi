; ============================================================
;  Gigabyte Control Center — NSIS Installer Script
;  Build with: makensis installer.nsi
;  Requires: NSIS 3.x  (https://nsis.sourceforge.io)
;
;  Place this file next to the "Gigabyte Control Center" dist folder:
;    Gigabyte Control Center\   ← PyInstaller output folder
;    installer.nsi
;    rgboff.ico
; ============================================================

Unicode True

; ── Metadata ────────────────────────────────────────────────
!define APP_NAME        "Gigabyte Control Center"
!define APP_VERSION     "1.0"
!define APP_PUBLISHER   "YassineJEDID"
!define APP_EXE         "Gigabyte Control Center.exe"
!define INSTALL_DIR     "$PROGRAMFILES64\${APP_NAME}"
!define REG_KEY         "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

; ── General ─────────────────────────────────────────────────
Name            "${APP_NAME}"
OutFile         "Gigabyte Control Center Setup.exe"
InstallDir      "${INSTALL_DIR}"
InstallDirRegKey HKLM "${REG_KEY}" "InstallLocation"
RequestExecutionLevel admin
SetCompressor   /SOLID lzma
BrandingText    "${APP_PUBLISHER}"

; ── Icons ───────────────────────────────────────────────────
!ifdef NSIS_UNICODE
  Icon "rgboff.ico"
  UninstallIcon "rgboff.ico"
!endif
Icon            "rgboff.ico"
UninstallIcon   "rgboff.ico"

; ── Pages ───────────────────────────────────────────────────
!include "MUI2.nsh"

!define MUI_ICON                        "rgboff.ico"
!define MUI_UNICON                      "rgboff.ico"
!define MUI_WELCOMEPAGE_TITLE           "Welcome to ${APP_NAME} Setup"
!define MUI_WELCOMEPAGE_TEXT            "This wizard will install ${APP_NAME} ${APP_VERSION} on your computer.$\n$\nClick Next to continue."
!define MUI_FINISHPAGE_RUN              "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT         "Launch ${APP_NAME}"
!define MUI_FINISHPAGE_SHOWREADME       ""
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

; ── Installer Section ────────────────────────────────────────
Section "Main" SecMain

  SetOutPath "$INSTDIR"

  ; Copy everything from the PyInstaller dist folder
  File /r "dist\Gigabyte Control Center\*.*"

  ; Write uninstaller
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  ; Registry — Add/Remove Programs entry
  WriteRegStr   HKLM "${REG_KEY}" "DisplayName"      "${APP_NAME}"
  WriteRegStr   HKLM "${REG_KEY}" "DisplayVersion"   "${APP_VERSION}"
  WriteRegStr   HKLM "${REG_KEY}" "Publisher"        "${APP_PUBLISHER}"
  WriteRegStr   HKLM "${REG_KEY}" "InstallLocation"  "$INSTDIR"
  WriteRegStr   HKLM "${REG_KEY}" "UninstallString"  "$INSTDIR\Uninstall.exe"
  WriteRegStr   HKLM "${REG_KEY}" "DisplayIcon"      "$INSTDIR\${APP_EXE}"
  WriteRegDWORD HKLM "${REG_KEY}" "NoModify"         1
  WriteRegDWORD HKLM "${REG_KEY}" "NoRepair"         1

  ; Set exe to always run as admin (avoids UAC prompt each time)
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" \
                   "$INSTDIR\${APP_EXE}" "RUNASADMIN"

  ; Start Menu shortcut
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut  "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" \
                  "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0

  ; Desktop shortcut
  CreateShortcut  "$DESKTOP\${APP_NAME}.lnk" \
                  "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0

  ; Auto-start with Windows (optional — comment out if not wanted)
  ; WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Run" \
  ;             "${APP_NAME}" '"$INSTDIR\${APP_EXE}"'

SectionEnd

; ── Uninstaller Section ──────────────────────────────────────
Section "Uninstall"

  ; Kill running instance first
  ExecWait 'taskkill /f /im "${APP_EXE}"'

  ; Remove files
  RMDir /r "$INSTDIR"

  ; Remove shortcuts
  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"

  ; Remove registry entries
  DeleteRegKey HKLM "${REG_KEY}"
  DeleteRegValue HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" \
                      "$INSTDIR\${APP_EXE}"
  ; DeleteRegValue HKLM "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_NAME}"

SectionEnd
