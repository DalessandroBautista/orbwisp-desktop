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
; Cuando la app se actualiza sola, se vuelve a abrir al terminar.
Filename: "{app}\orbwisp.exe"; Flags: nowait; Check: Updating
[Code]
function OpenProcess(Access: DWORD; Inherit: BOOL; Pid: DWORD): THandle; external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Process: THandle; Time: DWORD): DWORD; external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Process: THandle): BOOL; external 'CloseHandle@kernel32.dll stdcall';

function Updating: Boolean;
begin
  Result := StrToIntDef(ExpandConstant('{param:PID|0}'), 0) > 0;
end;

function InitializeSetup: Boolean;
var
  Process: THandle;
begin
  if Updating then begin
    Process := OpenProcess($100000, False, StrToInt(ExpandConstant('{param:PID|0}')));  // SYNCHRONIZE
    if Process <> 0 then begin
      WaitForSingleObject(Process, 30000);
      CloseHandle(Process);
    end;
  end;
  Result := True;
end;
