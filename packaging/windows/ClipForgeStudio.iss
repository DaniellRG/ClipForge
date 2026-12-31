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
#if AppExeName == "ClipForgeStudio.exe"
procedure CurStepChanged(CurStep: TSetupStep);
begin
  // The previous editor needs both scripts if the upgrade rolls back.
  if CurStep <> ssDone then Exit;
  DeleteFile(ExpandConstant('{app}\_internal\app\static\js\vincular.js'));
  DeleteFile(ExpandConstant('{app}\_internal\app\static\js\vincular_logic.js'));
end;
#endif

function RelaunchRequested: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;

// A ClipForge Studio still running from the install folder keeps ClipForgeStudio.exe locked and the copy fails with
// "DeleteFile falló; código 5". Only processes started from the install folder count, never another installation.
function AppProcessScript(Action: String): String;
var
  Dir: String;
begin
  Dir := ExpandConstant('{app}');
  StringChangeEx(Dir, '''', '''''', True);
  Result := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$p = @(Get-Process ClipForgeStudio -ErrorAction SilentlyContinue | '
    + 'Where-Object { $_.Path -and $_.Path.StartsWith(''' + Dir + '\'', [StringComparison]::OrdinalIgnoreCase) }); ' + Action + '"';
end;

function AppRunning: Boolean;
var
  Code: Integer;
begin
  Result := Exec('powershell.exe', AppProcessScript('if ($p.Count) { exit 1 }; exit 0'), '', SW_HIDE, ewWaitUntilTerminated, Code)
    and (Code = 1);
end;

procedure StopApp;
var
  Code: Integer;
begin
  Exec('powershell.exe', AppProcessScript('$p | Stop-Process -Force -ErrorAction SilentlyContinue'), '', SW_HIDE,
    ewWaitUntilTerminated, Code);
end;

function EnsureAppClosed: String;
var
  I, Waits: Integer;
begin
  Result := '';
  if not AppRunning then
    Exit;
  // An in-app update starts this setup while the app is still exiting: give it time first.
  if WizardSilent then Waits := 30 else Waits := 4;
  for I := 1 to Waits do
  begin
    Sleep(500);
    if not AppRunning then
      Exit;
  end;
  if not WizardSilent then
    if MsgBox('ClipForge Studio sigue abierto. Guardá tu trabajo y tocá Aceptar para cerrarlo y seguir con la instalación.',
      mbConfirmation, MB_OKCANCEL) <> IDOK then
    begin
      Result := 'Cerrá ClipForge Studio y volvé a ejecutar el instalador.';
      Exit;
    end;
  StopApp;
  for I := 1 to 10 do
  begin
    Sleep(500);
    if not AppRunning then
      Exit;
  end;
  Result := 'No se pudo cerrar ClipForge Studio. Cerralo desde el Administrador de tareas y volvé a ejecutar el instalador.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  ProbeResult: Integer;
begin
  Result := EnsureAppClosed;
  if Result <> '' then
    Exit;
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
