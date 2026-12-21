; scripts/build_release.py supplies SourceDir, AppVersion, Win7 and output name.
#define Exe "ZhaxxxxxxQAQ.exe"
#ifdef Win7
  #define Title "ZhaxxxxxxQAQ Win7"
  #define Minimum "6.1sp1"
#else
  #define Title "ZhaxxxxxxQAQ"
  #define Minimum "10.0.17763"
#endif

[Setup]
#ifdef Win7
AppId={{C2BCAD70-6B75-45B0-ABA2-5E16B971A7A9}
#else
AppId={{8F2B4E7A-3C1D-4E5F-9A0B-6D2C3E4F5A6B}
#endif
AppName={#Title}
AppVersion={#AppVersion}
VersionInfoVersion={#FileVersion}
VersionInfoProductVersion={#FileVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoTextVersion={#AppVersion}
; Never append the v1.3.0 uninstall log, which included project and data removal.
UninstallLogMode=overwrite
AppPublisher=HeartAE866
#ifdef UpgradeTest
DefaultDirName={src}\legacy-app
#else
DefaultDirName={localappdata}\Programs\{#Title}
#endif
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion={#Minimum}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\resources\tray_round.ico
Compression=lzma2/fast
SolidCompression=yes
#ifdef UpgradeTest
; Test the uninstaller in an isolated directory without registering it on the host.
CreateUninstallRegKey=no
UsePreviousAppDir=no
UsePreviousTasks=no
CloseApplications=no
#else
CloseApplications=yes
#endif
RestartApplications=no
UninstallDisplayIcon={app}\{#Exe}

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:AutoStartProgram,{#Title}}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\{#Exe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\installed.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\使用说明.md"; DestDir: "{app}"; Flags: ignoreversion

#ifdef UpgradeTest
[Icons]
Name: "{app}\TestLinks\{#Title}"; Filename: "{app}\{#Exe}"; Tasks: desktopicon
[Run]
Filename: "{app}\{#Exe}"; Parameters: "--check-runtime"; Flags: waituntilterminated skipifnotsilent; Check: RestartUpdatedApp
#else
[Icons]
Name: "{userdesktop}\{#Title}"; Filename: "{app}\{#Exe}"; Tasks: desktopicon
Name: "{userprograms}\{#Title}"; Filename: "{app}\{#Exe}"

[Run]
Filename: "{app}\{#Exe}"; Description: "{cm:LaunchProgram,{#Title}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#Exe}"; Flags: nowait skipifnotsilent; Check: RestartUpdatedApp

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ZhaxxxxxxQAQ"; ValueData: """{app}\{#Exe}"""; Tasks: autostart
#endif

[Code]
var
  Updating: Boolean;

function RestartUpdatedApp(): Boolean;
begin
  Result := Updating;
end;

#ifdef Win7
function InitializeSetup(): Boolean;
begin
  Result := FileExists(ExpandConstant('{sysnative}\ucrtbase.dll'));
  if not Result then begin
    if ActiveLanguage() = 'chinesesimplified' then
      MsgBox('请先安装 Windows 7 SP1 的通用 C 运行库更新 KB2999226 或更新的系统补丁。', mbError, MB_OK)
    else
      MsgBox('Please install the Universal C Runtime update KB2999226 or a later update first.', mbError, MB_OK);
  end;
end;
#endif

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  { Older installed clients launch Setup silently without an explicit directory. }
  Updating := WizardSilent and FileExists(ExpandConstant('{app}\{#Exe}')) and
    FileExists(ExpandConstant('{app}\installed.txt')) and
    ((ExpandConstant('{param:RESTARTAPP|}') = '1') or
     (ExpandConstant('{param:DIR|}') = ''));
#ifdef Win7
  if DirExists(ExpandConstant('{app}\_internal\PySide6')) then
#else
  if DirExists(ExpandConstant('{app}\_internal\PySide2')) then
#endif
    Result := 'Another edition is installed here. Please choose a separate folder.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  S: String;
begin
  if (CurStep = ssPostInstall) and not FileExists(ExpandConstant('{app}\config.json')) then begin
    if ActiveLanguage() = 'english' then S := '{"language":"en"}'
    else S := '{"language":"zh"}';
    SaveStringToFile(ExpandConstant('{app}\config.json'), S, False);
  end;
end;

#ifndef UpgradeTest
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Cmd, Key: String;
begin
  if Step = usUninstall then begin
    Key := 'Software\Microsoft\Windows\CurrentVersion\Run';
    if RegQueryStringValue(HKCU, Key, 'ZhaxxxxxxQAQ', Cmd) and
       (CompareText(Cmd, '"' + ExpandConstant('{app}\{#Exe}') + '"') = 0) then
      RegDeleteValue(HKCU, Key, 'ZhaxxxxxxQAQ');
  end;
end;
#endif
