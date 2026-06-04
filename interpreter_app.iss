; ===================================================================
;  Interpreter App — Inno Setup installer script
;  Compila con:  build_installer.bat   (o ISCC.exe interpreter_app.iss)
;  Genera:       installer\Interpreter App Setup.exe
; ===================================================================

#define MyAppName "Interpreter App"
#define MyAppVersion "1.0"
#define MyAppExe "Interpreter App.exe"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Interpreter App
DefaultDirName={localappdata}\Programs\Interpreter App
DefaultGroupName=Interpreter App
DisableProgramGroupPage=yes
; Per-user install (no admin) so the launcher can create venv\ in {app}
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=Interpreter App Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExe}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\Interpreter App.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "main.py";          DestDir: "{app}"; Flags: ignoreversion
Source: "ui.py";            DestDir: "{app}"; Flags: ignoreversion
Source: "state.py";         DestDir: "{app}"; Flags: ignoreversion
Source: "transcriber.py";   DestDir: "{app}"; Flags: ignoreversion
Source: "translator.py";    DestDir: "{app}"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "DISTRIBUCION.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}";              Filename: "{app}\{#MyAppExe}"
Name: "{group}\Desinstalar {#MyAppName}";  Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}";        Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Iniciar {#MyAppName}"; Flags: nowait postinstall skipifsilent

; On uninstall, also remove the venv + caches created on first run
[UninstallDelete]
Type: filesandordirs; Name: "{app}\venv"
Type: filesandordirs; Name: "{app}\__pycache__"
