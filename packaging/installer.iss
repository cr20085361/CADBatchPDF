; CADBatchPDF 离线安装包脚本 (Inno Setup 6)
; 严格遵守 installer-version-naming 规范：快捷方式、控制面板、安装目录与安装包名全部包含完整版本号。

#define MyAppName "CADBatchPDF"
#define MyAppVersion "1.1.0"
#define MyAppDisplay MyAppName + " " + MyAppVersion
#define MyAppPublisher "CADBatchPDF Engineering Tools"
#define MyAppExeName "CADBatchPDF.exe"
#define MyAppId "{{8B64F2C1-4D9A-4E7B-9C52-3A71E8F04D12}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppDisplay}
AppVersion={#MyAppVersion}
AppVerName={#MyAppDisplay}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppDisplay}
DefaultGroupName={#MyAppDisplay}
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename={#MyAppName}-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icons\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppDisplay}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=yes
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppDisplay}
VersionInfoDescription={#MyAppDisplay} 离线安装程序

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式 ({#MyAppDisplay})"; GroupDescription: "附加任务:"
Name: "contextmenu"; Description: "添加资源管理器右键菜单：使用 {#MyAppDisplay} 批量转 PDF"; GroupDescription: "效率增强:"

[Files]
; 主程序及 Python/PyQt6/PyMuPDF/ezdxf 运行时
Source: "..\dist\CADBatchPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 内置零依赖 ODA DWG 解码核心
Source: "..\assets\runtime\oda\*"; DestDir: "{app}\runtime\oda"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\{#MyAppDisplay}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{group}\{#MyAppDisplay}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppDisplay}"; Filename: "{uninstallexe}"

[Registry]
; 右键文件夹一键打开 CADBatchPDF 并自动载入该目录全部图纸
Root: HKA; Subkey: "Software\Classes\Directory\shell\CADBatchPDF"; ValueType: string; ValueName: ""; ValueData: "使用 {#MyAppDisplay} 批量转 PDF"; Flags: uninsdeletekey; Tasks: contextmenu
Root: HKA; Subkey: "Software\Classes\Directory\shell\CADBatchPDF"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#MyAppExeName}"",0"; Tasks: contextmenu
Root: HKA; Subkey: "Software\Classes\Directory\shell\CADBatchPDF\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: contextmenu
; 右键 .dwg 文件一键打开
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.dwg\shell\CADBatchPDF"; ValueType: string; ValueName: ""; ValueData: "使用 {#MyAppDisplay} 转为矢量 PDF"; Flags: uninsdeletekey; Tasks: contextmenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.dwg\shell\CADBatchPDF"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#MyAppExeName}"",0"; Tasks: contextmenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.dwg\shell\CADBatchPDF\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: contextmenu

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppDisplay}"; Flags: nowait postinstall skipifsilent

[Code]
procedure RemoveOldVersionShortcuts(const Folder: string);
var
  FindRec: TFindRec;
begin
  if FindFirst(ExpandConstant(Folder) + '\{#MyAppName} *.lnk', FindRec) then
  begin
    try
      repeat
        if CompareText(FindRec.Name, '{#MyAppDisplay}.lnk') <> 0 then
          DeleteFile(ExpandConstant(Folder) + '\' + FindRec.Name);
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    // 升级安装时清理旧版本号残留快捷方式，确保桌面与开始菜单仅保留当前版本
    RemoveOldVersionShortcuts('{autodesktop}');
    RemoveOldVersionShortcuts('{userdesktop}');
    RemoveOldVersionShortcuts('{commondesktop}');
  end;
end;
