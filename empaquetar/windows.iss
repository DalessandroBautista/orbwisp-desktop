; Inno Setup: arma el instalador de Windows con lo que dejó PyInstaller en build\app\claude-live.
#ifndef Version
  #define Version "0.0.0"
#endif
[Setup]
AppId={{6E0B9C3A-6B7E-4F0C-9C55-7B9A1C0F4D21}
AppName=OrbWisp
AppVersion={#Version}
DefaultDirName={autopf}\OrbWisp
DefaultGroupName=OrbWisp
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=claude-live-{#Version}-windows
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\claude-live.exe
[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"
[Files]
Source: "..\build\app\claude-live\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\OrbWisp"; Filename: "{app}\claude-live.exe"
Name: "{autodesktop}\OrbWisp"; Filename: "{app}\claude-live.exe"; Tasks: escritorio
[Run]
Filename: "{app}\claude-live.exe"; Description: "Abrir OrbWisp"; Flags: nowait postinstall skipifsilent
