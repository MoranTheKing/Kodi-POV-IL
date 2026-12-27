; Kodi POV IL 22 for Windows: one file, one double click, and the build opens.
;
;   makensis -DTREE=<Kodi 22 with the build inside> -DREDIST=<vcredist_x64.exe> -DVERSION=22.0-povil.1 -DFILE_VERSION=22.0.0.1 -DOUT=<file.exe> windows.nsi
;
; TREE is Kodi's own program folder with the folders of build_inside.py laid over it. Nothing is fetched here and nothing is
; asked, apart from one question to whoever has the Kodi 21 build on this computer.
; It goes into the user's own folder: no administrator, and the build can bring its own updates without one. The Kodi 21
; build and an ordinary Kodi stay as they are.
; This file has to stay UTF-8 with a BOM: the texts are Hebrew.

Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "WordFunc.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define APP "Kodi POV IL 22"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\KodiPOVIL22"
; The C++ runtime kodi.exe was linked for (14.42). An older one on the computer may make it fall at once.
!define RUNTIME "14.42.0.0"

Name "${APP}"
OutFile "${OUT}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ManifestDPIAware true
AutoCloseWindow true
ShowInstDetails nevershow
ShowUninstDetails nevershow
BrandingText "${VERSION}"
VIProductVersion "${FILE_VERSION}"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Kodi is a trademark of the XBMC Foundation"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Hebrew"

Var Old

!macro WAIT_UNTIL_CLOSED UN
; Any Kodi: the old build's files are copied too, and an open Kodi is still writing them. (Without a match tasklist answers
; in the language of Windows, so only the name is looked for.)
Function ${UN}WaitUntilClosed
  again:
  nsExec::ExecToStack '"$SYSDIR\tasklist.exe" /FI "IMAGENAME eq kodi.exe" /NH'
  Pop $0
  Pop $1
  ${${UN}WordFind} "$1" "kodi.exe" "E+1{" $2
  IfErrors closed
  MessageBox MB_RETRYCANCEL|MB_ICONINFORMATION|MB_RTLREADING|MB_RIGHT "קודי פתוח עכשיו.$\r$\nסגרו אותו ולחצו על 'נסה שוב'." /SD IDCANCEL IDRETRY again
  Abort
  closed:
  ClearErrors
FunctionEnd
!macroend
!insertmacro WAIT_UNTIL_CLOSED ""
!insertmacro WAIT_UNTIL_CLOSED "un."

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP|MB_RTLREADING|MB_RIGHT "הבילד הזה מתאים ל-Windows 10 ומעלה, 64 ביט." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  ; Kodi's gamepad add-on does not find its files under a folder with a Hebrew name, and Windows names the user's folder by
  ; the user: such a user gets the folder that all programs share. (In UTF-8 only plain letters take one byte each.)
  ${If} $INSTDIR != ""                 ; (/D=<folder>, for tests)
    Return
  ${EndIf}
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${APP}"
  StrLen $1 "$INSTDIR"
  System::Call 'kernel32::WideCharToMultiByte(i 65001, i 0, w "$INSTDIR", i -1, p 0, i 0, p 0, p 0) i .r0'
  IntOp $1 $1 + 1
  ${If} $0 <> $1
    SetShellVarContext all
    StrCpy $INSTDIR "$APPDATA\${APP}"
    SetShellVarContext current
  ${EndIf}
FunctionEnd

Section "Install"
  Call WaitUntilClosed

  ; Asked before anything is written, so nobody comes back to a computer that still waits for an answer
  StrCpy $Old ""
  ${IfNot} ${FileExists} "$INSTDIR\portable_data\userdata\*.*"
  ${AndIf} ${FileExists} "$PROGRAMFILES64\Kodi POV IL\portable_data\userdata\guisettings.xml"
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_RTLREADING|MB_RIGHT "מצאנו במחשב את הבילד הקודם.$\r$\nלהעביר לכאן את החשבונות, ההיסטוריה והקיצורים שלכם?$\r$\n$\r$\nהבילד הקודם יישאר במקומו." /SD IDYES IDNO fresh
    StrCpy $Old "$PROGRAMFILES64\Kodi POV IL\portable_data"
    fresh:
  ${EndIf}

  ; An update: Kodi's own folders are replaced whole, portable_data (everything of the viewer's) is not touched
  RMDir /r "$INSTDIR\addons"
  RMDir /r "$INSTDIR\media"
  RMDir /r "$INSTDIR\system"
  RMDir /r "$INSTDIR\userdata"
  Delete "$INSTDIR\*.*"
  SetOutPath "$INSTDIR"
  ClearErrors
  File /r "${TREE}/*"
  File "/oname=povil.ico" "${ICON}"
  ${If} ${Errors}
  ${OrIfNot} ${FileExists} "$INSTDIR\system\povil-inside.json"
    MessageBox MB_OK|MB_ICONSTOP|MB_RTLREADING|MB_RIGHT "ההתקנה לא הושלמה. בדקו שיש מספיק מקום במחשב ונסו שוב." /SD IDOK
    Abort
  ${EndIf}

  ${If} $Old != ""
    ; What Kodi makes again by itself stays behind: pictures, packages and the log
    nsExec::Exec '"$SYSDIR\robocopy.exe" "$Old" "$INSTDIR\portable_data" /E /R:1 /W:1 /XJ /XD "$Old\temp" "$Old\addons\packages" "$Old\userdata\Thumbnails"'
    Pop $0
    ${If} $0 == "error"
    ${OrIf} $0 >= 8
      RMDir /r "$INSTDIR\portable_data"
      MessageBox MB_OK|MB_ICONINFORMATION|MB_RTLREADING|MB_RIGHT "לא הצלחנו להעביר את החשבונות וההיסטוריה.$\r$\nהבילד החדש ייפתח נקי, והבילד הקודם נשאר בדיוק כמו שהיה." /SD IDOK
    ${EndIf}
  ${EndIf}
  CreateDirectory "$INSTDIR\portable_data"

  ; Microsoft's C++ runtime: nearly every computer has it. Only where it is missing or old does Windows ask for a permission.
  StrCpy $2 "0.0.0.0"
  ${DisableX64FSRedirection}
  ${If} ${FileExists} "$SYSDIR\vcruntime140_1.dll"
  ${AndIf} ${FileExists} "$SYSDIR\concrt140.dll"
    GetDLLVersion "$SYSDIR\msvcp140.dll" $0 $1
    ${IfNot} ${Errors}
      IntOp $3 $0 >> 16
      IntOp $3 $3 & 0xFFFF
      IntOp $4 $0 & 0xFFFF
      StrCpy $2 "$3.$4.0.0"
    ${EndIf}
  ${EndIf}
  ${EnableX64FSRedirection}
  ${VersionCompare} "$2" "${RUNTIME}" $3
  ${If} $3 = 2
    InitPluginsDir
    File "/oname=$PLUGINSDIR\vcredist_x64.exe" "${REDIST}"
    ExecShellWait "" "$PLUGINSDIR\vcredist_x64.exe" "/install /quiet /norestart"
  ${EndIf}

  ; -p: everything of the viewer's stays in the build's own folder
  CreateShortCut "$DESKTOP\${APP}.lnk" "$INSTDIR\kodi.exe" "-p" "$INSTDIR\povil.ico" 0
  CreateShortCut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\kodi.exe" "-p" "$INSTDIR\povil.ico" 0
  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\povil.ico"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1

  ${IfNot} ${Silent}
    Exec '"$INSTDIR\kodi.exe" -p'
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetRegView 64
  Call un.WaitUntilClosed
  ; Only a folder that is this build's: the uninstaller may have been copied elsewhere
  ${IfNot} ${FileExists} "$INSTDIR\system\povil-inside.json"
    Abort
  ${EndIf}
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2|MB_RTLREADING|MB_RIGHT "למחוק גם את החשבונות, ההיסטוריה וההגדרות שלכם בבילד הזה?" /SD IDNO IDNO keep
  RMDir /r "$INSTDIR\portable_data"
  keep:
  RMDir /r "$INSTDIR\addons"
  RMDir /r "$INSTDIR\media"
  RMDir /r "$INSTDIR\system"
  RMDir /r "$INSTDIR\userdata"
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\${APP}.lnk"
  Delete "$SMPROGRAMS\${APP}.lnk"
  DeleteRegKey HKCU "${UNKEY}"
SectionEnd
