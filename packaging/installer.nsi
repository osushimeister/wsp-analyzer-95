; SPDX-License-Identifier: GPL-3.0-only
; Copyright (C) 2026 osushimeister
; -*- coding: utf-8 -*-
Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
!include "WordFunc.nsh"
!include "nsDialogs.nsh"
!include "Sections.nsh"

!ifndef RELEASE_DIR
!error "RELEASE_DIR must be defined"
!endif
!ifndef ASSET_DIR
!error "ASSET_DIR must be defined"
!endif
!ifndef PRODUCT_VERSION
!define PRODUCT_VERSION "1.0.0"
!endif

!define PRODUCT_NAME "WSP Analyzer 95"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\WSPAnalyzer95"
Name "${PRODUCT_NAME}"
OutFile "${RELEASE_DIR}\WSPAnalyzer95-Setup-${PRODUCT_VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\WSPAnalyzer95"
InstallDirRegKey HKCU "Software\WSPAnalyzer95" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
ShowInstDetails show
ShowUninstDetails show
BrandingText "WSP Analyzer 95  |  感水紙・散布分布解析"
VIProductVersion "${PRODUCT_VERSION}.0"
VIAddVersionKey /LANG=1041 "ProductName" "${PRODUCT_NAME} セットアップ"
VIAddVersionKey /LANG=1041 "FileDescription" "${PRODUCT_NAME} セットアップ"
VIAddVersionKey /LANG=1041 "FileVersion" "${PRODUCT_VERSION}"
VIAddVersionKey /LANG=1041 "ProductVersion" "${PRODUCT_VERSION}"
VIAddVersionKey /LANG=1041 "LegalCopyright" ""

!define MUI_ICON "${ASSET_DIR}\app.ico"
!define MUI_UNICON "${ASSET_DIR}\app.ico"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "${ASSET_DIR}\header.bmp"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${ASSET_DIR}\welcome.bmp"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "WSP Analyzer 95$\r$\nセットアップへようこそ"
!define MUI_WELCOMEPAGE_TEXT "感水紙画像から被覆率と散布分布を解析するアプリをインストールします。$\r$\n$\r$\nインストール先とショートカットを選択して進めてください。"
!define MUI_FINISHPAGE_RUN "$INSTDIR\WSPAnalyzer95.exe"
!define MUI_FINISHPAGE_RUN_TEXT "WSP Analyzer 95 を起動する"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!insertmacro MUI_PAGE_WELCOME
Page custom MaintenancePage
!define MUI_PAGE_CUSTOMFUNCTION_SHOW ComponentsShow
!define MUI_COMPONENTSPAGE_TEXT_TOP "必要な構成要素を選択してください。下のボタンを押すと続行します。"
!insertmacro MUI_PAGE_COMPONENTS
!define MUI_PAGE_CUSTOMFUNCTION_PRE DirectoryPre
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "Japanese"

Var VerifyOnly
Var ExistingVersion
Var ExistingInstall
Var InstallOperation
Var DesktopSelected
Var MaintenanceDialog

Function .onInit
    SetShellVarContext current
    SetRegView 64
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "64ビット版のWindows 10 / 11が必要です。"
        Abort
    ${EndIf}
    StrCpy $VerifyOnly "0"
    ${GetParameters} $R0
    ClearErrors
    ${GetOptions} $R0 "/VERIFYONLY" $R1
    ${IfNot} ${Errors}
        StrCpy $VerifyOnly "1"
    ${EndIf}
    Call DetectExisting
    ${If} $VerifyOnly == "0"
        FindWindow $R0 "TkTopLevel" "WSP Analyzer 95 — 感水紙・散布分布解析"
        ${If} $R0 != "0"
            MessageBox MB_OK|MB_ICONINFORMATION "WSP Analyzer 95を終了してから、セットアップを実行してください。"
            Abort
        ${EndIf}
    ${EndIf}
FunctionEnd

Section "アプリ本体（必須）" SecMain
    SectionIn RO
    SetOutPath "$INSTDIR"
    ; Extract first, then replace the old executable. A failed replacement
    ; restores the previous executable instead of removing the working app.
    IfFileExists "$INSTDIR\.WSPAnalyzer95.backup.exe" 0 +4
        MessageBox MB_OK|MB_ICONSTOP "前回の更新のバックアップが残っています。復旧してからセットアップを実行してください。" /SD IDOK
        SetErrorLevel 5
        Abort
    ClearErrors
    File /oname=.WSPAnalyzer95.pending.exe "${RELEASE_DIR}\WSPAnalyzer95.exe"
    ${If} ${Errors}
        Delete "$INSTDIR\.WSPAnalyzer95.pending.exe"
        SetErrorLevel 5
        Abort "アプリの展開に失敗しました。既存のアプリは変更していません。"
    ${EndIf}
    ${If} ${FileExists} "$INSTDIR\WSPAnalyzer95.exe"
        ClearErrors
        Rename "$INSTDIR\WSPAnalyzer95.exe" "$INSTDIR\.WSPAnalyzer95.backup.exe"
        ${If} ${Errors}
            Delete "$INSTDIR\.WSPAnalyzer95.pending.exe"
            MessageBox MB_OK|MB_ICONSTOP "アプリを置き換えられません。WSP Analyzer 95を終了してから再実行してください。" /SD IDOK
            SetErrorLevel 5
            Abort
        ${EndIf}
    ${EndIf}
    ClearErrors
    Rename "$INSTDIR\.WSPAnalyzer95.pending.exe" "$INSTDIR\WSPAnalyzer95.exe"
    ${If} ${Errors}
        Rename "$INSTDIR\.WSPAnalyzer95.backup.exe" "$INSTDIR\WSPAnalyzer95.exe"
        Delete "$INSTDIR\.WSPAnalyzer95.pending.exe"
        SetErrorLevel 5
        Abort "アプリの更新に失敗しました。以前の版を復元しました。"
    ${EndIf}
    Delete "$INSTDIR\.WSPAnalyzer95.backup.exe"
    File "${RELEASE_DIR}\はじめに.txt"
    File "${RELEASE_DIR}\THIRD_PARTY_NOTICES.txt"
    File "${RELEASE_DIR}\LICENSE"
    File "${RELEASE_DIR}\COPYRIGHT"
    File "${RELEASE_DIR}\使い方.txt"
    File "${ASSET_DIR}\app.ico"
    WriteINIStr "$INSTDIR\installation.ini" "Install" "VerifyOnly" "$VerifyOnly"
    WriteINIStr "$INSTDIR\installation.ini" "Install" "ProductVersion" "${PRODUCT_VERSION}"
    WriteINIStr "$INSTDIR\installation.ini" "Install" "Operation" "$InstallOperation"
    WriteINIStr "$INSTDIR\installation.ini" "Install" "PreviousVersion" "$ExistingVersion"
    WriteINIStr "$INSTDIR\installation.ini" "Install" "DesktopShortcut" "0"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    ${If} $VerifyOnly == "0"
        WriteRegStr HKCU "Software\WSPAnalyzer95" "InstallDir" "$INSTDIR"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${PRODUCT_NAME}"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${PRODUCT_VERSION}"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "WSP Analyzer 95"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\WSPAnalyzer95.exe,0"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
        WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '$\"$INSTDIR\Uninstall.exe$\" /S'
        WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
        WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
        ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
        WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" $0
        CreateDirectory "$SMPROGRAMS\${PRODUCT_NAME}"
        CreateShortcut "$SMPROGRAMS\${PRODUCT_NAME}\${PRODUCT_NAME}.lnk" "$INSTDIR\WSPAnalyzer95.exe"
        CreateShortcut "$SMPROGRAMS\${PRODUCT_NAME}\使い方.lnk" "$INSTDIR\使い方.txt"
        CreateShortcut "$SMPROGRAMS\${PRODUCT_NAME}\アンインストール.lnk" "$INSTDIR\Uninstall.exe"
    ${EndIf}
SectionEnd

Section /o "デスクトップアイコン" SecDesktop
    WriteINIStr "$INSTDIR\installation.ini" "Install" "DesktopShortcut" "1"
    ${If} $VerifyOnly == "0"
        CreateShortcut "$DESKTOP\${PRODUCT_NAME}.lnk" "$INSTDIR\WSPAnalyzer95.exe"
    ${EndIf}
SectionEnd

Function DetectExisting
    StrCpy $ExistingInstall "0"
    StrCpy $ExistingVersion ""
    StrCpy $InstallOperation "install"
    ${If} $VerifyOnly == "0"
        ReadRegStr $0 HKCU "Software\WSPAnalyzer95" "InstallDir"
        ${If} $0 != ""
            StrCpy $INSTDIR $0
        ${EndIf}
    ${EndIf}
    ${If} ${FileExists} "$INSTDIR\WSPAnalyzer95.exe"
        StrCpy $ExistingInstall "1"
        ReadINIStr $ExistingVersion "$INSTDIR\installation.ini" "Install" "ProductVersion"
        ${If} $ExistingVersion == ""
            ClearErrors
            GetDLLVersion "$INSTDIR\WSPAnalyzer95.exe" $0 $1
            ${IfNot} ${Errors}
                IntOp $2 $0 >> 16
                IntOp $3 $0 & 0xFFFF
                IntOp $4 $1 >> 16
                IntOp $5 $1 & 0xFFFF
                StrCpy $ExistingVersion "$2.$3.$4.$5"
            ${Else}
                StrCpy $ExistingVersion "0.0.0"
            ${EndIf}
        ${EndIf}
        ${VersionCompare} "$ExistingVersion" "${PRODUCT_VERSION}" $0
        ${If} $0 == "1"
            MessageBox MB_OK|MB_ICONSTOP "新しいバージョン ($ExistingVersion) が既にインストールされています。古い版への更新は行いません。" /SD IDOK
            SetErrorLevel 1638
            Abort
        ${ElseIf} $0 == "0"
            StrCpy $InstallOperation "repair"
        ${Else}
            StrCpy $InstallOperation "update"
        ${EndIf}
        StrCpy $DesktopSelected "0"
        ${If} $VerifyOnly == "1"
            ReadINIStr $DesktopSelected "$INSTDIR\installation.ini" "Install" "DesktopShortcut"
        ${Else}
            IfFileExists "$DESKTOP\${PRODUCT_NAME}.lnk" 0 +2
                StrCpy $DesktopSelected "1"
        ${EndIf}
        ${If} $DesktopSelected == "1"
            !insertmacro SelectSection ${SecDesktop}
        ${EndIf}
    ${EndIf}
FunctionEnd

Function MaintenancePage
    ${If} $ExistingInstall != "1"
        Abort
    ${EndIf}
    ${If} $InstallOperation == "update"
        !insertmacro MUI_HEADER_TEXT "インストール済みソフトのアップデート" "既存のインストール先を新しいバージョンへ更新します。"
    ${Else}
        !insertmacro MUI_HEADER_TEXT "インストール済みソフトの修復" "同じバージョンを再インストールして修復します。"
    ${EndIf}
    nsDialogs::Create 1018
    Pop $MaintenanceDialog
    ${If} $MaintenanceDialog == error
        Abort
    ${EndIf}
    ${NSD_CreateLabel} 0 8u 100% 25u "インストール済み: $ExistingVersion$\r$\n今回のバージョン: ${PRODUCT_VERSION}"
    Pop $0
    ${NSD_CreateLabel} 0 42u 100% 40u "更新先:$\r$\n$INSTDIR"
    Pop $0
    ${NSD_CreateLabel} 0 94u 100% 45u "アプリ本体を更新します。保存した実験ファイル・画像・解析結果と、ユーザーの設定は保持します。$\r$\n$\r$\n「次へ」を押して進めてください。"
    Pop $0
    nsDialogs::Show
FunctionEnd

Function DirectoryPre
    ${If} $ExistingInstall == "1"
        Abort
    ${EndIf}
FunctionEnd

Function ComponentsShow
    ${If} $ExistingInstall == "1"
        GetDlgItem $0 $HWNDPARENT 1
        ${If} $InstallOperation == "update"
            SendMessage $0 ${WM_SETTEXT} 0 "STR:更新(&U)"
        ${Else}
            SendMessage $0 ${WM_SETTEXT} 0 "STR:修復(&R)"
        ${EndIf}
    ${EndIf}
FunctionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
!insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "アプリ本体、使い方、アンインストール機能をインストールします。"
!insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "デスクトップに起動用のショートカットを追加します。"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Function un.onInit
    SetShellVarContext current
    SetRegView 64
    ReadINIStr $VerifyOnly "$INSTDIR\installation.ini" "Install" "VerifyOnly"
    ${If} $VerifyOnly == "0"
        FindWindow $R0 "TkTopLevel" "WSP Analyzer 95 — 感水紙・散布分布解析"
        ${If} $R0 != "0"
            MessageBox MB_OK|MB_ICONINFORMATION "WSP Analyzer 95を終了してから、アンインストールしてください。"
            Abort
        ${EndIf}
    ${EndIf}
FunctionEnd

Section "Uninstall"
    ${If} $VerifyOnly == "0"
        Delete "$DESKTOP\${PRODUCT_NAME}.lnk"
        Delete "$SMPROGRAMS\${PRODUCT_NAME}\${PRODUCT_NAME}.lnk"
        Delete "$SMPROGRAMS\${PRODUCT_NAME}\使い方.lnk"
        Delete "$SMPROGRAMS\${PRODUCT_NAME}\アンインストール.lnk"
        RMDir "$SMPROGRAMS\${PRODUCT_NAME}"
        DeleteRegKey HKCU "${UNINSTALL_KEY}"
        DeleteRegKey HKCU "Software\WSPAnalyzer95"
    ${EndIf}
    Delete "$INSTDIR\WSPAnalyzer95.exe"
    Delete "$INSTDIR\.WSPAnalyzer95.pending.exe"
    Delete "$INSTDIR\.WSPAnalyzer95.backup.exe"
    Delete "$INSTDIR\はじめに.txt"
    Delete "$INSTDIR\THIRD_PARTY_NOTICES.txt"
    Delete "$INSTDIR\LICENSE"
    Delete "$INSTDIR\COPYRIGHT"
    Delete "$INSTDIR\使い方.txt"
    Delete "$INSTDIR\app.ico"
    Delete "$INSTDIR\installation.ini"
    Delete "$INSTDIR\Uninstall.exe"
    ; A non-recursive removal preserves any files the user saved here.
    RMDir "$INSTDIR"
SectionEnd
