; ============================================================
;  Control Center — NSIS Installer Script
;  Build with: makensis installer.nsi
;  Requires: NSIS 3.x  (https://nsis.sourceforge.io)
;
;  Place this file next to:
;    dist\ControlCenter.exe   ← Nuitka onefile output
;    rgboff.ico
; ============================================================

Unicode True

; ── Metadata ────────────────────────────────────────────────
!define APP_NAME        "Control Center"
!define APP_VERSION     "1.0"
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

; ── Pages ───────────────────────────────────────────────────
!include "MUI2.nsh"

!define MUI_ICON                        "rgboff.ico"
!define MUI_UNICON                      "rgboff.ico"
!define MUI_WELCOMEPAGE_TITLE           "Welcome to ${APP_NAME} Setup"
!define MUI_WELCOMEPAGE_TEXT            "This wizard will install ${APP_NAME} ${APP_VERSION} on your computer.$\n$\nClick Next to continue."
!define MUI_FINISHPAGE_RUN              "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT         "Launch ${APP_NAME}"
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

  ; Nuitka onefile — single exe
  File "dist\${APP_EXE}"

  ; Write uninstaller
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
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" \
                   "$INSTDIR\${APP_EXE}" "RUNASADMIN"

  ; Start Menu shortcut
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut  "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" \
                  "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0

  ; Desktop shortcut
  CreateShortcut  "$DESKTOP\${APP_NAME}.lnk" \
                  "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0

  ; Auto-start with Windows (hidden in tray)
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Run" \
              "${APP_NAME}" '"$INSTDIR\${APP_EXE}" --tray'

SectionEnd

; ── Uninstaller Section ──────────────────────────────────────
Section "Uninstall"

  ExecWait 'taskkill /f /im "${APP_EXE}"'

  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir  "$INSTDIR"

  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"

  DeleteRegKey  HKLM "${REG_KEY}"
  DeleteRegValue HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" \
                      "$INSTDIR\${APP_EXE}"
  DeleteRegValue HKLM "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_NAME}"

SectionEnd
