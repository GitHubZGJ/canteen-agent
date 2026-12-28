Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"

Name "膳见 · 食堂助手"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\CanteenDesk"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
Icon "${ICON}"
UninstallIcon "${ICON}"
BrandingText "膳见  1.0.2"
VIProductVersion "1.0.2.0"
VIAddVersionKey "ProductName" "膳见 · 食堂助手"
VIAddVersionKey "FileDescription" "膳见安装程序"
VIAddVersionKey "FileVersion" "1.0.2"
VIAddVersionKey "ProductVersion" "1.0.2"
VIAddVersionKey "LegalCopyright" "CanteenDesk"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CanteenDesk"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "安装膳见 · 食堂助手"
!define MUI_WELCOMEPAGE_TEXT "管理日常经营，查看菜品表现，在对话中生成建议与周报。$\r$\n$\r$\n程序仅安装到当前 Windows 账户。示例食堂和我的食堂使用不同的本机数据库。$\r$\n$\r$\n请先关闭正在运行的膳见，再继续安装。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\膳见.exe"
!define MUI_FINISHPAGE_RUN_TEXT "立即打开膳见"
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "创建桌面快捷方式"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION DesktopLink
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "卸载膳见及快捷方式。工作区、历史记录和模型设置会保留在当前账户的本地应用数据目录。"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

!macro CheckWindow
  FindWindow $2 "" "膳见 · 食堂助手"
  ${If} $2 != 0
    MessageBox MB_OK|MB_ICONEXCLAMATION "请先关闭膳见，再运行安装或卸载程序。" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
!macroend

Var Portable
Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "请使用 64 位 Windows。"
    Abort
  ${EndIf}
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/PORTABLE" $1
  ${IfNot} ${Errors}
    StrCpy $Portable "yes"
  ${Else}
    !insertmacro CheckWindow
  ${EndIf}
FunctionEnd

Function un.onInit
  !insertmacro CheckWindow
FunctionEnd

Function DesktopLink
  ${If} $Portable != "yes"
    CreateShortcut "$DESKTOP\膳见.lnk" "$INSTDIR\膳见.exe"
  ${EndIf}
FunctionEnd

Section "膳见"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "${APP}\*"
  ${If} $Portable != "yes"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\膳见.lnk" "$INSTDIR\膳见.exe"
    WriteRegStr HKCU "${UNKEY}" "DisplayName" "膳见 · 食堂助手"
    WriteRegStr HKCU "${UNKEY}" "Publisher" "CanteenDesk"
    WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "1.0.2"
    WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\膳见.exe"
    WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
    WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
    ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
    WriteRegDWORD HKCU "${UNKEY}" "EstimatedSize" "$0"
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
  ${If} $0 != "$INSTDIR"
    MessageBox MB_OK|MB_ICONSTOP "未找到对应的膳见安装记录，已停止卸载。"
    Abort
  ${EndIf}
  !include "${REMOVE_LIST}"
  Delete "$DESKTOP\膳见.lnk"
  Delete "$SMPROGRAMS\膳见.lnk"
  Delete "$INSTDIR\Uninstall.exe"
  DeleteRegKey HKCU "${UNKEY}"
  RMDir "$INSTDIR"
SectionEnd
