; Kodi POV IL 22 for Windows: one file, one double click, and the build opens.
;
;   makensis -DTREE=<Kodi 22 with the build inside> -DREDIST=<vcredist_x64.exe> -DICON=<povil.ico>
;            -DVERSION=22.0-povil.1 -DFILE_VERSION=22.0.0.1 -DOUT=<file.exe> windows.nsi
;
; TREE is Kodi's own program folder with the folders of build_inside.py laid over it. Nothing is fetched here and nothing is
; asked, apart from one question to whoever has the Kodi 21 build on this computer.
; It goes into the user's own folder: no administrator, and the build can bring its own updates without one. The Kodi 21
; build and an ordinary Kodi stay as they are.
; This file has to stay UTF-8 with a BOM: the texts are Hebrew.

Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "WordFunc.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define APP "Kodi POV IL 22"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\KodiPOVIL22"
!define KEY "Software\KodiPOVIL22"          ; where the build is. It outlives an uninstall that kept the viewer's things
; The C++ runtime kodi.exe was linked for (14.42). An older one on the computer may make it fall at once.
!define RUNTIME "14.42.0.0"
; The boxes have no flags for right to left: with a language like Hebrew NSIS sets them by itself, and one that is given as
; well is taken away again (util.c, my_MessageBox).

Name "${APP}"
OutFile "${OUT}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ManifestDPIAware true
AutoCloseWindow true
ShowInstDetails nevershow
ShowUninstDetails nevershow
BrandingText "${U+202A}${VERSION}${U+202C}"          ; (left to right, or it reads povil.3-22.0)
VIProductVersion "${FILE_VERSION}"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Kodi is a trademark of the XBMC Foundation"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_PAGE_HEADER_TEXT "מתקינים את הבילד"
!define MUI_PAGE_HEADER_SUBTEXT "בסוף קודי ייפתח לבד."
!define MUI_INSTFILESPAGE_ABORTHEADER_TEXT "לא הצלחנו לסיים"          ; (once for both: NSIS clears the others behind a page, these two it keeps)
!define MUI_INSTFILESPAGE_ABORTHEADER_SUBTEXT "אפשר לסגור את החלון ולנסות שוב."
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_HEADER_TEXT "מסירים את הבילד"
!define MUI_PAGE_HEADER_SUBTEXT "זה לוקח כמה שניות."
!define MUI_INSTFILESPAGE_FINISHHEADER_TEXT "הבילד הוסר"
!define MUI_INSTFILESPAGE_FINISHHEADER_SUBTEXT "אפשר לסגור את החלון."
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Hebrew"

Var Old
Var From
Var Shared
Var Given
Var Runtime

; The line above the bar says what is going on, and not the name of every file.
!macro SAY WORDS
  SetDetailsPrint textonly
  DetailPrint "${WORDS}"
  SetDetailsPrint none
!macroend

; $Runtime is 1 when Microsoft's C++ runtime is here and new enough. (Sysnative: the 64-bit System32, as a 32-bit program sees it)
Function LookForRuntime
  StrCpy $Runtime 0
  ${If} ${FileExists} "$WINDIR\Sysnative\vcruntime140_1.dll"
  ${AndIf} ${FileExists} "$WINDIR\Sysnative\concrt140.dll"
    ClearErrors
    GetDLLVersion "$WINDIR\Sysnative\msvcp140.dll" $0 $1
    ${IfNot} ${Errors}
      IntOp $2 $0 >> 16
      IntOp $2 $2 & 0xFFFF
      IntOp $3 $0 & 0xFFFF
      ${VersionCompare} "$2.$3.0.0" "${RUNTIME}" $4
      ${If} $4 <> 2
        StrCpy $Runtime 1
      ${EndIf}
    ${EndIf}
  ${EndIf}
  ClearErrors
FunctionEnd

; A computer may have more than one old build, and the accounts are in the one that somebody uses (two viewers, 1 Jan 2027). Kodi writes
; its settings whenever it closes: the build that was closed last is asked about first, and after a "no" the one before it.
Var Closed          ; when: year, month, day, hours, minutes, seconds in one row
Var Before          ; only one that was closed before this
Var Told
!macro OR_THE_BUILD_IN FOLDER MARK
  ${If} ${FileExists} "${FOLDER}\userdata\guisettings.xml"
  ${AndIf} ${FileExists} "${FOLDER}\userdata\${MARK}"
    ClearErrors
    ${GetTime} "${FOLDER}\userdata\guisettings.xml" "M" $0 $1 $2 $3 $4 $5 $6          ; day, month, year, its name, hours, minutes, seconds
    ${IfNot} ${Errors}
      StrCpy $7 "$2$1$0$4$5$6"
      ${If} $7 S< $Before
      ${AndIf} $7 S> $Closed
        StrCpy $Closed $7
        StrCpy $From "${FOLDER}"
        StrCpy $Told "$0.$1.$2"
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend
!define STORE "$LOCALAPPDATA\Packages\XBMCFoundation.Kodi_4n2hpmxwrvr6p"
!define WHOLE "kodipovil.provisioned"          ; the Wizard's mark: the whole build stands there
Function LookForBuild
  StrCpy $From ""
  StrCpy $Closed "0"
  !insertmacro OR_THE_BUILD_IN "$PROGRAMFILES64\Kodi POV IL\portable_data" "guisettings.xml"
  ; whoever chose another folder in the old Setup: it wrote down where
  ReadRegStr $9 HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Kodi" "InstallLocation"
  ${If} $9 != ""
    !insertmacro OR_THE_BUILD_IN "$9\portable_data" "${WHOLE}"
  ${EndIf}
  !insertmacro OR_THE_BUILD_IN "$APPDATA\Kodi" "${WHOLE}"                             ; Kodi from kodi.tv
  !insertmacro OR_THE_BUILD_IN "${STORE}\LocalCache\Roaming\Kodi" "${WHOLE}"          ; and the one from Microsoft's store
  !insertmacro OR_THE_BUILD_IN "${STORE}\LocalState" "${WHOLE}"
  ClearErrors
FunctionEnd

!macro WAIT_UNTIL_CLOSED UN
; Any Kodi: the old build's files are copied too, and an open Kodi is still writing them. (Without a match tasklist answers
; in the language of Windows, so only the name is looked for.)
Function ${UN}WaitUntilClosed
  StrCpy $3 0
  again:
  nsExec::ExecToStack '"$SYSDIR\tasklist.exe" /FI "IMAGENAME eq kodi.exe" /NH'
  Pop $0
  Pop $1
  ${${UN}WordFind} "$1" "kodi.exe" "E+1{" $2
  IfErrors closed
  ${If} $3 < 40             ; (whoever closes it now does not have to come back here, and the app that brings its own next number closes itself)
    !insertmacro SAY "קודי פתוח עכשיו. סגרו אותו, ונמשיך לבד…"
    IntOp $3 $3 + 1
    Sleep 1000
    Goto again
  ${EndIf}
  MessageBox MB_RETRYCANCEL|MB_ICONINFORMATION "קודי פתוח עכשיו.$\r$\nסגרו אותו ולחצו על 'נסה שוב'." /SD IDCANCEL IDRETRY again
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
    MessageBox MB_OK|MB_ICONSTOP "הבילד הזה מתאים ל-Windows 10 ומעלה, 64 ביט." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  StrCpy $Shared 0
  StrCpy $Given 0

  ${If} $INSTDIR != ""                 ; (/D=<folder>, for tests: an update empties it, so it has to be ours or empty)
    StrCpy $Given 1
    ${IfNot} ${FileExists} "$INSTDIR\system\povil-inside.json"
      FindFirst $0 $1 "$INSTDIR\*.*"
      ${DoWhile} $1 != ""
        ${If} $1 != "."
        ${AndIf} $1 != ".."
        ${AndIf} $1 != "portable_data"
          MessageBox MB_OK|MB_ICONSTOP "בתיקייה שנבחרה יש כבר דברים אחרים. בחרו תיקייה ריקה." /SD IDOK
          Abort
        ${EndIf}
        FindNext $0 $1
      ${Loop}
      FindClose $0
    ${EndIf}
    Return
  ${EndIf}

  ReadRegStr $INSTDIR HKCU "${KEY}" "Folder"
  ${If} $INSTDIR != ""
  ${AndIf} ${FileExists} "$INSTDIR\*.*"
    SetShellVarContext all
    StrLen $0 "$APPDATA\"
    StrCpy $1 "$INSTDIR" $0
    ${If} $1 == "$APPDATA\"             ; (closed to the others again, in case the first time stopped in between)
      StrCpy $Shared 1
    ${EndIf}
    SetShellVarContext current
    Return
  ${EndIf}

  ; Kodi's gamepad add-on does not find its files under a folder with a Hebrew name, and Windows names the user's folder by
  ; the user. Such a user gets a folder where all programs keep theirs, one for each user of the computer and closed to the
  ; others. (In UTF-8 only plain letters take one byte each.)
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${APP}"
  StrLen $1 "$INSTDIR"
  System::Call 'kernel32::WideCharToMultiByte(i 65001, i 0, w "$INSTDIR", i -1, p 0, i 0, p 0, p 0) i .r0'
  IntOp $1 $1 + 1
  ${If} $0 <> $1
    StrCpy $Shared 1
    SetShellVarContext all
    StrCpy $INSTDIR "$APPDATA\${APP}"
    StrCpy $2 1
    ${While} ${FileExists} "$INSTDIR"           ; (the name alone: into another user's folder nobody can look)
      IntOp $2 $2 + 1
      StrCpy $INSTDIR "$APPDATA\${APP} $2"
    ${EndWhile}
    SetShellVarContext current
  ${EndIf}
FunctionEnd

Section "Install"
  Call WaitUntilClosed

  ; Asked before anything is written, so nobody comes back to a computer that still waits for an answer. A silent installation
  ; (/S) asks nobody, so it copies nobody's accounts. (/OLD=<folder>, for tests: a build to take them from that is no viewer's)
  StrCpy $Old ""
  ${IfNot} ${FileExists} "$INSTDIR\portable_data\userdata\*.*"
    StrCpy $Before "9"
    StrCpy $Closed ""
    ${GetParameters} $0
    ClearErrors
    ${GetOptions} $0 "/OLD=" $From          ; the build that brought this installer
    ${If} ${Errors}
      Call LookForBuild
    ${ElseIf} ${FileExists} "$From\userdata\guisettings.xml"
      ${GetTime} "$From\userdata\guisettings.xml" "M" $0 $1 $2 $3 $4 $5 $6
      StrCpy $Told "$0.$1.$2"
    ${Else}
      StrCpy $From ""
    ${EndIf}
    ClearErrors
    ${DoWhile} $From != ""
      ${If} $Before == "9"
        MessageBox MB_YESNO|MB_ICONQUESTION "מצאנו במחשב את הבילד הקודם.$\r$\nלהעביר לכאן את החשבונות, ההיסטוריה והקיצורים שלכם?$\r$\n$\r$\nהוא היה פתוח לאחרונה ב-$Told, ויישאר במקומו." /SD IDNO IDNO another
      ${Else}
        MessageBox MB_YESNO|MB_ICONQUESTION "יש במחשב עוד בילד, שהיה פתוח לאחרונה ב-$Told.$\r$\nלהעביר ממנו את החשבונות, ההיסטוריה והקיצורים?" /SD IDNO IDNO another
      ${EndIf}
      StrCpy $Old $From
      ${ExitDo}
      another:
      StrCpy $Before $Closed
      ${If} $Before == ""                     ; (the one that brought this installer: nobody is asked about others)
        ${ExitDo}
      ${EndIf}
      Call LookForBuild
    ${Loop}
  ${EndIf}

  !insertmacro SAY "מעתיקים את הקבצים…"
  ; An update: Kodi's own folders are replaced whole, portable_data (everything of the viewer's) is not touched
  RMDir /r "$INSTDIR\addons"
  RMDir /r "$INSTDIR\media"
  RMDir /r "$INSTDIR\system"
  RMDir /r "$INSTDIR\userdata"
  Delete "$INSTDIR\*.*"
  RMDir /r "$INSTDIR\portable_data-new"
  ${If} $Given = 0
    WriteRegStr HKCU "${KEY}" "Folder" "$INSTDIR"         ; before the folder is there: whoever starts again finds it again
  ${EndIf}
  SetOutPath "$INSTDIR"
  ${If} $Shared = 1
    ReadEnvStr $0 USERDOMAIN
    ReadEnvStr $1 USERNAME
    nsExec::Exec '"$SYSDIR\icacls.exe" "$INSTDIR" /inheritance:r /grant:r "$0\$1:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" /Q'
    Pop $0
  ${EndIf}
  ClearErrors
  File /r "${TREE}/*"
  File "/oname=povil.ico" "${ICON}"
  ${If} ${Errors}
  ${OrIfNot} ${FileExists} "$INSTDIR\system\povil-inside.json"
    MessageBox MB_OK|MB_ICONSTOP "ההתקנה לא הושלמה. בדקו שיש מספיק מקום במחשב ונסו שוב." /SD IDOK
    Abort
  ${EndIf}

  ${If} $Old != ""
    ; What Kodi makes again by itself stays behind (pictures, packages, the log, pictures of its crashes), and so do the old build's backups. The copy
    ; gets its name only when it is whole: a computer that went off in the middle is asked again, and never opens on half.
    !insertmacro SAY "מעבירים את החשבונות וההיסטוריה…"
    nsExec::Exec '"$SYSDIR\robocopy.exe" "$Old" "$INSTDIR\portable_data-new" /E /R:1 /W:1 /XJ /XD "$Old\temp" "$Old\cache" "$Old\addons\temp" "$Old\addons\packages" "$Old\userdata\Thumbnails" "$Old\My_Builds" /XF kodi.log kodi.old.log kodi_stacktrace*.txt kodi_crashlog*.dmp'
    Pop $0
    ${If} $0 != "error"
    ${AndIf} $0 < 8
      ; What the app carries itself does not come along: an add-on of Kodi 21 with a higher number would be the one that runs
      FindFirst $1 $2 "$INSTDIR\addons\*.*"
      ${DoWhile} $2 != ""
        ${If} $2 != "."
        ${AndIf} $2 != ".."
          RMDir /r "$INSTDIR\portable_data-new\addons\$2"
        ${EndIf}
        FindNext $1 $2
      ${Loop}
      FindClose $1
      RMDir "$INSTDIR\portable_data"           ; (only an empty one)
      ClearErrors
      Rename "$INSTDIR\portable_data-new" "$INSTDIR\portable_data"
      ${If} ${Errors}
        StrCpy $0 "error"
      ${EndIf}
    ${EndIf}
    ${If} $0 == "error"
    ${OrIf} $0 >= 8
      RMDir /r "$INSTDIR\portable_data-new"
      MessageBox MB_OK|MB_ICONINFORMATION "לא הצלחנו להעביר את החשבונות וההיסטוריה.$\r$\nהבילד החדש ייפתח נקי, והבילד הקודם נשאר בדיוק כמו שהיה." /SD IDOK
    ${EndIf}
  ${EndIf}
  CreateDirectory "$INSTDIR\portable_data"

  ; Microsoft's C++ runtime: nearly every computer has it. Only where it is missing or old does Windows ask for a permission.
  Call LookForRuntime
  ${If} $Runtime = 0
    !insertmacro SAY "מוסיפים למחשב רכיב של מיקרוסופט…"
    InitPluginsDir
    File "/oname=$PLUGINSDIR\vcredist_x64.exe" "${REDIST}"
    ExecShellWait "" "$PLUGINSDIR\vcredist_x64.exe" "/install /quiet /norestart"
    Call LookForRuntime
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

  ${If} $Runtime = 0
    MessageBox MB_OK|MB_ICONINFORMATION "הבילד הותקן, אבל חסר במחשב רכיב של מיקרוסופט שקודי צריך כדי להיפתח.$\r$\nהריצו את ההתקנה שוב, וכש-Windows מבקש אישור לחצו 'כן'." /SD IDOK
  ${ElseIfNot} ${Silent}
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
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "למחוק גם את החשבונות, ההיסטוריה וההגדרות שלכם בבילד הזה?" /SD IDNO IDNO keep
  !insertmacro SAY "מוחקים את הקבצים…"
  RMDir /r "$INSTDIR\portable_data"
  DeleteRegKey HKCU "${KEY}"
  keep:
  !insertmacro SAY "מוחקים את הקבצים…"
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
