; Inno Setup script. Build the program first, then:
;     iscc /DVersion=0.4.0 packaging\windows\ducat.iss
; It installs for the current user, so it needs no administrator.

[Setup]
AppId={{6B0C9B2E-5D0A-4C1B-9C0E-2B7A6E0D7A41}
AppName=Ducat
AppVersion={#Version}
AppPublisher=Crimson
AppPublisherURL=https://github.com/CrimsonMac/ducat
DefaultDirName={autopf}\Ducat
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\..\LICENSE
SetupIconFile=ducat.ico
UninstallDisplayIcon={app}\Ducat.exe
OutputDir=..\..\dist
OutputBaseFilename=Ducat-{#Version}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; Left over files of an older version would be loaded with the new one.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\dist\Ducat\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Ducat"; Filename: "{app}\Ducat.exe"
Name: "{autodesktop}\Ducat"; Filename: "{app}\Ducat.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Ducat.exe"; Description: "{cm:LaunchProgram,Ducat}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Ducat.exe"; Flags: nowait; Check: Updating

[UninstallRun]
Filename: "{app}\Ducat.exe"; Parameters: "--quit"; RunOnceId: "Quit"

[Registry]
; Written by Ducat itself when "Start when I log in" is on.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Ducat"; Flags: uninsdeletevalue dontcreatekey

[Code]
{ Ducat starts the setup with /UPDATE=yes and expects to be started again. }
function Updating: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|no}') = 'yes';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { Its files cannot be replaced while it runs. }
  if FileExists(ExpandConstant('{app}\Ducat.exe')) then
    Exec(ExpandConstant('{app}\Ducat.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
