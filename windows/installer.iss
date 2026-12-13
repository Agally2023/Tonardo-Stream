; Builds TornadoStream-Setup.exe. Installs for the current user, no admin needed.
[Setup]
AppName=Tornado Stream
AppVersion=2.4
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\TornadoStream.exe
CloseApplications=yes
DefaultDirName={localappdata}\Programs\TornadoStream
DefaultGroupName=Tornado Stream
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\out
OutputBaseFilename=TornadoStream-Setup
Compression=lzma2
SolidCompression=yes

[Tasks]
Name: "startup"; Description: "Start Tornado Stream when Windows starts, so the floating button is ready"

[Files]
Source: "..\dist\TornadoStream\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\extension\*"; DestDir: "{app}\extension"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Tornado Stream"; IconFilename: "{app}\icon.ico"; Filename: "{app}\TornadoStream.exe"
Name: "{group}\Browser extension folder"; Filename: "{app}\extension"
Name: "{autodesktop}\Tornado Stream"; IconFilename: "{app}\icon.ico"; Filename: "{app}\TornadoStream.exe"
Name: "{userstartup}\Tornado Stream"; IconFilename: "{app}\icon.ico"; Filename: "{app}\TornadoStream.exe"; Parameters: "--background"; Tasks: startup

[Run]
Filename: "{app}\TornadoStream.exe"; Description: "Start Tornado Stream"; Flags: postinstall nowait skipifsilent

[Code]
{ The app keeps running after its window closes, which locks its files. Stop it first.
  No /T: the in-app updater starts this installer, so the child processes must survive. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM TornadoStream.exe', '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);
  Sleep(1500);
  Result := '';
end;
