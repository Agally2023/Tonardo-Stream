; Builds TornadoStream-Setup.exe. Installs for the current user, no admin needed.
[Setup]
AppName=Tornado Stream
AppVersion=2.11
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
; After an update from the app, which installs silently, start it again.
Filename: "{app}\TornadoStream.exe"; Parameters: "--background"; Flags: nowait; Check: WizardSilent
