; Built by GitHub Actions: iscc /DVersion=1.2.3 installer.iss
[Setup]
AppId={{6B0E6B52-3C0B-4B0B-9C39-5B7D7E1F4A21}
AppName=Floating Lyrics
AppVersion={#Version}
AppPublisher=bennchann
DefaultDirName={localappdata}\Programs\FloatingLyrics
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=app.ico
UninstallDisplayIcon={app}\FloatingLyrics.exe
OutputDir=dist
OutputBaseFilename=FloatingLyrics-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; The running copy is closed in PrepareToInstall below
CloseApplications=no

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\FloatingLyrics\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Floating Lyrics"; Filename: "{app}\FloatingLyrics.exe"

[Run]
Filename: "{app}\FloatingLyrics.exe"; Flags: nowait; Check: not NoLaunch

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM FloatingLyrics.exe"; Flags: runhidden; RunOnceId: "Close"

[Code]
const RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

function NoLaunch: Boolean;
begin
  Result := ExpandConstant('{param:NOLAUNCH|0}') = '1';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Sleep(1000); { an updating copy is saving its settings and closing by itself }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM FloatingLyrics.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  { Versions before 1.2 ran from a Python folder in the user profile }
  Exec('powershell.exe', '-NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq ''pythonw.exe'' -and $_.CommandLine -like ''*floating_lyrics.pyw*'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
  Result := '';
end;

procedure RemoveOldVersion;
var
  Old: String;
begin
  Old := ExpandConstant('{%USERPROFILE}\FloatingLyrics');
  if not FileExists(Old + '\floating_lyrics.pyw') then
    exit;
  { Only the files that the old installer put there }
  DelTree(Old + '\venv', True, True, True);
  DelTree(Old + '\__pycache__', True, True, True);
  DeleteFile(Old + '\floating_lyrics.pyw');
  DeleteFile(Old + '\core.py');
  DeleteFile(Old + '\spotify.py');
  DeleteFile(Old + '\controls.py');
  DeleteFile(Old + '\updater.py');
  DeleteFile(Old + '\version.py');
  DeleteFile(Old + '\requirements.txt');
  DeleteFile(Old + '\Install.bat');
  DeleteFile(Old + '\Uninstall.bat');
  RemoveDir(Old);
end;

procedure CurStepChanged(Step: TSetupStep);
begin
  if Step = ssPostInstall then begin
    RemoveOldVersion;
    { Starting with Windows stays on, but must point at this copy }
    if RegValueExists(HKCU, RunKey, 'FloatingLyrics') then
      RegWriteStringValue(HKCU, RunKey, 'FloatingLyrics', '"' + ExpandConstant('{app}\FloatingLyrics.exe') + '"');
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usPostUninstall then begin
    RegDeleteValue(HKCU, RunKey, 'FloatingLyrics');
    DelTree(ExpandConstant('{userappdata}\FloatingLyrics'), True, True, True);
  end;
end;
