; ===================================================================
;  Interpreter App — Legion Go (AMD Vulkan) installer
;  Compila:  build_installer_legiongo.bat
;  Genera:   ..\installer\Interpreter App Legion Go Setup.exe
; ===================================================================

#define MyAppName "Interpreter App Legion Go"
#define MyAppVersion "1.0"
#define MyAppExe "Interpreter App Legion Go.exe"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Interpreter App
DefaultDirName={localappdata}\Programs\Interpreter App Legion Go
DefaultGroupName=Interpreter App Legion Go
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\installer
OutputBaseFilename=Interpreter App Legion Go Setup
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
; Launcher
Source: "dist_legiongo\Interpreter App Legion Go.exe"; DestDir: "{app}"; Flags: ignoreversion
; App source
Source: "main.py";          DestDir: "{app}"; Flags: ignoreversion
Source: "ui.py";            DestDir: "{app}"; Flags: ignoreversion
Source: "state.py";         DestDir: "{app}"; Flags: ignoreversion
Source: "transcriber.py";   DestDir: "{app}"; Flags: ignoreversion
Source: "translator.py";    DestDir: "{app}"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
; whisper.cpp Vulkan binaries (NOT the models — those are downloaded on 1st run)
Source: "whispercpp\*.exe"; DestDir: "{app}\whispercpp"; Flags: ignoreversion
Source: "whispercpp\*.dll"; DestDir: "{app}\whispercpp"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}";             Filename: "{app}\{#MyAppExe}"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}";       Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Iniciar {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\venv"
Type: filesandordirs; Name: "{app}\whispercpp\models"
Type: filesandordirs; Name: "{app}\__pycache__"
