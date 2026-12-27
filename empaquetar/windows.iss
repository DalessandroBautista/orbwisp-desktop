; Inno Setup: arma el instalador de Windows con lo que dejó PyInstaller en build\app\orbwisp.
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
OutputBaseFilename=orbwisp-{#Version}-windows
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\orbwisp.exe
[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"
[Files]
Source: "..\build\app\orbwisp\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[InstallDelete]
; Hasta la 0.1.3 el programa se llamaba así.
Type: files; Name: "{app}\claude-live.exe"
[Icons]
Name: "{autoprograms}\OrbWisp"; Filename: "{app}\orbwisp.exe"
Name: "{autodesktop}\OrbWisp"; Filename: "{app}\orbwisp.exe"; Tasks: escritorio
[Run]
Filename: "{app}\orbwisp.exe"; Description: "Abrir OrbWisp"; Flags: nowait postinstall skipifsilent
