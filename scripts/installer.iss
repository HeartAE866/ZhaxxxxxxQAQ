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

; A reinstall may reuse an existing directory. Never remove it while nonempty.
[Dirs]
Name: "{app}"; Flags: uninsalwaysuninstall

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
Filename: "{app}\{#Exe}"; Parameters: "--updated-from={code:UpdateHash}"; Flags: nowait skipifnotsilent; Check: RestartUpdatedApp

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

function UpdateHash(Param: String): String;
begin
  Result := '';
  if Updating then Result := Lowercase(GetSHA256OfFile(ExpandConstant('{srcexe}')));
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

function Localized(const ZH, EN: String): String;
begin
  if ActiveLanguage() = 'english' then Result := EN else Result := ZH;
end;

function Attributes(Path: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function Linked(const Path: String): Boolean;
var
  Flags: Cardinal;
begin
  Flags := Attributes(Path);
  Result := (Flags <> $FFFFFFFF) and ((Flags and $400) <> 0);
end;

procedure StopUninstall(const Reason: String);
begin
  Log(Reason);
  if not UninstallSilent then MsgBox(Reason, mbError, MB_OK);
  Abort;
end;

procedure PrepareRemoval;
var
  Root, Exe, Mode, Key: String;
  Code: Integer;
begin
  Root := ExpandConstant('{app}');
  Exe := Root + '\{#Exe}';
  Key := Lowercase(GetSHA256OfUnicodeString(Lowercase(Root)));
  CreateMutex('Local\ZhaxxxxxxQAQ.Uninstall.' + Key);
  if Linked(Root) or Linked(Exe) or Linked(Root + '\_internal') or
     Linked(Root + '\installed.txt') then
    StopUninstall(Localized('安装目录包含不安全的链接，已停止卸载。',
                            'Unsafe link in installation directory. Uninstall stopped.'));
  if not FileExists(Exe) or not FileExists(Root + '\installed.txt') then
    StopUninstall(Localized('安装文件不完整，请先覆盖安装同一版本再卸载。',
                            'Missing installation files. Repair this version before uninstalling.'));
  if UninstallSilent then Mode := 'keep' else Mode := 'ask';
#ifdef UpgradeTest
  if ExpandConstant('{param:TESTPURGE|}') = '1' then begin
    CreateMutex('Local\ZhaxxxxxxQAQ.Fixture.' + Key);
    Mode := 'fixture';
  end;
#endif
  if not Exec(Exe, '--prepare-uninstall ' + Mode + ' ' + ActiveLanguage(), Root,
              SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then Code := 2;
  if Code = 1 then Abort;
  if Code = 3 then
    StopUninstall(Localized('请保存并关闭编辑和设置窗口，确认可保存数据后从托盘退出，再重试。',
                            'Save your edits, close settings, then exit from the tray and retry.'));
  if Code <> 0 then
    StopUninstall(Localized('无法安全完成清理。请备份数据，检查文件占用、权限和目录链接后重试。',
                            'Cleanup stopped. Back up your data and check for locked files, permissions or links.'));
end;

{ An in-place upgrade reuses existing runtime directories. Only prune empty ones. }
procedure TrimRuntime(const Folder: String);
var
  Entry: TFindRec;
begin
  if not DirExists(Folder) or Linked(Folder) then Exit;
  if FindFirst(Folder + '\*', Entry) then begin
    try
      repeat
        if ((Entry.Attributes and $10) <> 0) and (Entry.Name <> '.') and
           (Entry.Name <> '..') and ((Entry.Attributes and $400) = 0) then
          TrimRuntime(Folder + '\' + Entry.Name);
      until not FindNext(Entry);
    finally
      FindClose(Entry);
    end;
  end;
  RemoveDir(Folder);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Cmd, Key, Root, Exe: String;
begin
  Root := ExpandConstant('{app}');
  Exe := Root + '\{#Exe}';
  if Step = usUninstall then begin
    PrepareRemoval;
#ifndef UpgradeTest
    Key := 'Software\Microsoft\Windows\CurrentVersion\Run';
    if RegQueryStringValue(HKCU, Key, 'ZhaxxxxxxQAQ', Cmd) and
       (CompareText(RemoveQuotes(Trim(Cmd)), Exe) = 0) and
       not RegDeleteValue(HKCU, Key, 'ZhaxxxxxxQAQ') then
      StopUninstall(Localized('无法移除本程序的开机启动项。', 'Could not remove this auto-start entry.'));
#endif
  end;
  if Step = usPostUninstall then begin
    TrimRuntime(Root + '\_internal');
    RemoveDir(Root);
    if FileExists(Exe) or DirExists(Root + '\_internal') or FileExists(Root + '\installed.txt') then begin
      Log('Check residual files in ' + Root);
      if not UninstallSilent then
        MsgBox(Localized('仍有文件被占用或存在未识别的文件。请检查以下目录，勿删除个人文件。',
                         'Locked or unknown files remain. Check this folder and keep your work.') + #13#10 + Root,
               mbInformation, MB_OK);
    end;
  end;
end;
