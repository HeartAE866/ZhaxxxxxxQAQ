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
  CallerDir, CallerProcessDir, LegacyTarget, LegacyError: String;

function RestartUpdatedApp(): Boolean;
begin
  Result := Updating;
end;

function UpdateHash(Param: String): String;
begin
  Result := '';
  if Updating then Result := Lowercase(GetSHA256OfFile(ExpandConstant('{srcexe}')));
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

{ v1.3.0 starts Setup without /DIR. Capture the launching working directory and
  the exact app process path (while its QLockFile still identifies that process).
  Never silently install into a fresh default directory in this legacy flow. }
function OpenProcess(Access: Cardinal; Inherit: Boolean; PID: Cardinal): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function QueryFullProcessImageName(Handle: THandle; Flags: Cardinal; Buffer: String;
  var Size: Cardinal): Boolean;
  external 'QueryFullProcessImageNameW@kernel32.dll stdcall';
function CloseProcessHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function NormalizeDir(const P: String): String;
begin
  Result := '';
  if Trim(P) <> '' then Result := RemoveBackslashUnlessRoot(ExpandFileName(RemoveQuotes(Trim(P))));
end;

function SameDir(const A, B: String): Boolean;
begin
  Result := (A <> '') and (B <> '') and (CompareText(NormalizeDir(A), NormalizeDir(B)) = 0);
end;

function AppPresent(const P: String): Boolean;
begin
  Result := (P <> '') and DirExists(P) and FileExists(P + '\{#Exe}') and
    DirExists(P + '\_internal') and not Linked(P) and not Linked(P + '\{#Exe}') and
    not Linked(P + '\_internal');
end;

function EditionMatches(const P: String): Boolean;
begin
#ifdef Win7
  Result := DirExists(P + '\_internal\PySide2') and not DirExists(P + '\_internal\PySide6');
#else
  Result := DirExists(P + '\_internal\PySide6') and not DirExists(P + '\_internal\PySide2');
#endif
end;

function LegacyInstallMarker(const P: String): Boolean;
var
  Entry: TFindRec;
  VersionMS, VersionLS: Cardinal;
  Exe, DataFile: String;
begin
  Result := False;
#ifndef Win7
  { The actual v1.3.0 installer did not ship installed.txt. Its Inno uninstall
    executable and data file distinguish the installed release from its ZIP. }
  if GetVersionNumbers(P + '\{#Exe}', VersionMS, VersionLS) and (VersionMS >= $00010004) then Exit;
  if FindFirst(P + '\unins*.dat', Entry) then begin
    try
      repeat
        DataFile := P + '\' + Entry.Name;
        Exe := ChangeFileExt(DataFile, '.exe');
        if ((Entry.Attributes and $10) = 0) and not Linked(DataFile) and
           FileExists(Exe) and not Linked(Exe) then begin
          Result := True;
          Exit;
        end;
      until not FindNext(Entry);
    finally
      FindClose(Entry);
    end;
  end;
#endif
end;

function InstalledApp(const P: String): Boolean;
begin
  Result := False;
  if not AppPresent(P) or not EditionMatches(P) then Exit;
  if FileExists(P + '\installed.txt') then Result := not Linked(P + '\installed.txt')
  else Result := LegacyInstallMarker(P);
end;

function RunningAppDir(): String;
var
  Raw: AnsiString;
  Line, Path: String;
  Pid, N: Integer;
  H: THandle;
  Size: Cardinal;
begin
  Result := '';
  if not LoadStringFromFile(ExpandConstant('{localappdata}\ZhaxxxxxxQAQ\app.lock'), Raw) then Exit;
  Line := String(Raw);
  N := Pos(#10, Line);
  if N > 0 then Line := Copy(Line, 1, N - 1);
  Pid := StrToIntDef(Trim(Line), 0);
  if Pid <= 0 then Exit;
  H := OpenProcess($1000, False, Pid);
  if H = 0 then Exit;
  try
    Size := 32768;
    SetLength(Path, Size);
    if QueryFullProcessImageName(H, 0, Path, Size) then begin
      SetLength(Path, Size);
      if CompareText(ExtractFileName(Path), '{#Exe}') = 0 then begin
        Path := NormalizeDir(ExtractFileDir(Path));
        if AppPresent(Path) then Result := Path;
      end;
    end;
  finally
    CloseProcessHandle(H);
  end;
end;

function InitializeSetup(): Boolean;
begin
  CallerDir := NormalizeDir(GetCurrentDir);
#ifdef UpgradeTest
  { Isolated installer tests must never target or examine the host app. }
  CallerProcessDir := '';
  if Pos(Lowercase(AddBackslash(ExpandConstant('{src}'))), Lowercase(AddBackslash(CallerDir))) <> 1 then
    CallerDir := '';
#else
  CallerProcessDir := RunningAppDir();
#endif
  Result := True;
#ifdef Win7
  Result := FileExists(ExpandConstant('{sysnative}\ucrtbase.dll'));
  if not Result then
    MsgBox(Localized('请先安装 Windows 7 SP1 的通用 C 运行库更新 KB2999226 或更新的系统补丁。',
      'Please install the Universal C Runtime update KB2999226 or a later update first.'), mbError, MB_OK);
#endif
end;

function RegisteredDir(): String;
var
  Key, P: String;
begin
  Result := '';
#ifndef UpgradeTest
#ifdef Win7
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{C2BCAD70-6B75-45B0-ABA2-5E16B971A7A9}_is1';
#else
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F2B4E7A-3C1D-4E5F-9A0B-6D2C3E4F5A6B}_is1';
#endif
  { Only accept the explicit registry record Inno selected, never an existing
    directory merely because it is the current default. }
  if not RegQueryStringValue(HKCU, Key, 'Inno Setup: App Path', P) then
    if not RegQueryStringValue(HKCU, Key, 'InstallLocation', P) then P := '';
  if SameDir(P, WizardDirValue) and InstalledApp(NormalizeDir(P)) then Result := NormalizeDir(P);
#else
  { Inject a registry-path fixture only in the non-registering test build. }
  P := NormalizeDir(ExpandConstant('{param:TESTREGISTERED|}'));
  if (Pos(Lowercase(AddBackslash(ExpandConstant('{src}'))), Lowercase(AddBackslash(P))) = 1) and
     InstalledApp(P) then Result := P;
#endif
end;

function LegacyRegistryEligible(const P: String): Boolean;
var
  VersionMS, VersionLS: Cardinal;
begin
  Result := InstalledApp(P);
  { v1.4.0 and newer frozen clients pass /DIR. If a legacy caller cannot be
    identified and a registry entry points at a modern app, it may be the
    unintended second installation. Never silently select it. }
  if Result and GetVersionNumbers(P + '\{#Exe}', VersionMS, VersionLS) then
    if VersionMS >= $00010004 then Result := False;
end;

function PathError(): String;
begin
  Result := Localized('未能安全确定原软件安装目录，已停止自动更新，原数据未被移动。请退出旧版，备份数据，然后下载对应安装包并手动选择原目录覆盖安装；便携版请下载 ZIP 覆盖原目录。请勿先卸载。',
    'Could not safely identify the original installation. The update was stopped and your data was not moved. Exit the old app, back up your data and manually upgrade in its original folder. Portable users should download the matching ZIP. Do not uninstall first.');
end;

procedure InitializeWizard();
var
  RegistryPath, WorkPath: String;
begin
  LegacyTarget := '';
  LegacyError := '';
  if not WizardSilent or (ExpandConstant('{param:DIR|}') <> '') then Exit;
  RegistryPath := RegisteredDir();
  WorkPath := '';
  if AppPresent(CallerDir) then WorkPath := CallerDir;
  { The running instance is stronger evidence than a stale Windows install record.
    A portable or mismatched instance must not be converted to another edition. }
  if CallerProcessDir <> '' then LegacyTarget := CallerProcessDir
  else if WorkPath <> '' then begin
    if (RegistryPath <> '') and not SameDir(WorkPath, RegistryPath) then LegacyError := PathError()
    else LegacyTarget := WorkPath;
  end
  else if LegacyRegistryEligible(RegistryPath) then LegacyTarget := RegistryPath;
  if not InstalledApp(LegacyTarget) then LegacyError := PathError();
  if LegacyError = '' then WizardForm.DirEdit.Text := LegacyTarget;
  Log('Legacy update path: working=' + CallerDir + '; running=' + CallerProcessDir +
      '; registered=' + RegistryPath + '; selected=' + LegacyTarget);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Target: String;
begin
  Result := '';
  Target := NormalizeDir(ExpandConstant('{app}'));
  if WizardSilent and (ExpandConstant('{param:DIR|}') = '') then begin
    if (LegacyError <> '') or not SameDir(Target, LegacyTarget) or not InstalledApp(Target) then begin
      Result := PathError();
#ifndef UpgradeTest
      MsgBox(Result, mbError, MB_OK);
#endif
      Exit;
    end;
  end;
  { Explicit modern updater path must also be an existing installation. }
  if (ExpandConstant('{param:RESTARTAPP|}') = '1') and not InstalledApp(Target) then begin
    Result := PathError();
#ifndef UpgradeTest
    MsgBox(Result, mbError, MB_OK);
#endif
    Exit;
  end;
  Updating := WizardSilent and InstalledApp(Target) and
    ((ExpandConstant('{param:RESTARTAPP|}') = '1') or (ExpandConstant('{param:DIR|}') = ''));
#ifdef Win7
  if DirExists(Target + '\_internal\PySide6') then
#else
  if DirExists(Target + '\_internal\PySide2') then
#endif
    Result := Localized('此目录中已安装另一系统版本，请选择其他目录。',
      'Another edition is installed here. Please choose a separate folder.');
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

#ifndef Win7
{ The v1.3.0 log was overwritten deliberately to protect user files. Remove only
  exact, obsolete app-local DLLs that cannot be recorded by a newer installer. }
procedure RemoveKnownLegacyDll(const Root, Name, Digest: String);
var
  Path: String;
begin
  if Linked(Root) or Linked(Root + '\_internal') then Exit;
  Path := Root + '\_internal\' + Name;
  if not FileExists(Path) or Linked(Path) then Exit;
  try
    if CompareText(GetSHA256OfFile(Path), Digest) = 0 then
      if not DeleteFile(Path) then Log('Could not remove known legacy runtime: ' + Name);
  except
    Log('Could not verify known legacy runtime: ' + Name);
  end;
end;
#include "legacy_v130_runtime.iss"
#endif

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
#ifndef Win7
    RemoveV130Runtime(Root);
#endif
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
