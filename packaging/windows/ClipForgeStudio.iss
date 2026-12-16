#define AppName "ClipForge Studio"
; publish_release.ps1 passes /DAppVersion=X.Y.Z; this is the fallback for a manual compile.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppPublisher "ClipForge Studio"
#define AppExeName "ClipForgeStudio.exe"

[Setup]
AppId={{8B2172C7-9FC8-4E93-A5C0-E4467B3012D0}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\ClipForge Studio
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\release
OutputBaseFilename=ClipForgeStudio-Setup
SetupIconFile=..\assets\clipforge.ico
UninstallDisplayIcon={app}\{#AppExeName}
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
Uninstallable=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "..\..\dist\ClipForgeStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\WebView2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos adicionales:"

[Run]
Filename: "{tmp}\WebView2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Preparando el componente de ventana de Windows..."; Flags: waituntilterminated runhidden
Filename: "{app}\{#AppExeName}"; Description: "Iniciar ClipForge Studio"; Flags: nowait postinstall skipifsilent
; Updates run silently from inside the app (/SILENT /RELAUNCH=1): open the new version once installed.
Filename: "{app}\{#AppExeName}"; Flags: nowait runasoriginaluser; Check: RelaunchRequested

[Code]
function RelaunchRequested: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  ProbeResult: Integer;
begin
  Result := '';
  if Exec(ExpandConstant('{cmd}'), '/C where ffmpeg >nul 2>nul', '', SW_HIDE,
    ewWaitUntilTerminated, ProbeResult) and (ProbeResult = 0) then
    Exit;

  if not Exec(ExpandConstant('{cmd}'), '/C where winget >nul 2>nul', '', SW_HIDE,
    ewWaitUntilTerminated, ProbeResult) or (ProbeResult <> 0) then
  begin
    Result := 'FFmpeg no está instalado y no se encontró WinGet. Instalá FFmpeg y volvé a ejecutar el instalador.';
    Exit;
  end;

  if not Exec(ExpandConstant('{cmd}'), '/C winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
    Result := 'No se pudo instalar FFmpeg con WinGet. Instalalo y volvé a ejecutar el instalador.';
end;
