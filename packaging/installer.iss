; Inno Setup script for JobHunt Agent (per-user install, no admin rights needed)
#define AppName "JobHunt Agent"
#define AppVersion "0.3.0"

[Setup]
AppId={{7B1E3C52-6A0D-4C1B-9E2F-5A7C1D3B9E01}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=JobHunt Agent contributors
DefaultDirName={localappdata}\Programs\JobHuntAgent
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
; Version-independent name so ".../releases/latest/download/<name>" links never change.
OutputBaseFilename=JobHuntAgent-Windows-x64-Setup
SetupIconFile=icons\icon.ico
UninstallDisplayIcon={app}\JobHuntAgent.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\JobHuntAgent\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\JobHuntAgent.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\JobHuntAgent.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JobHuntAgent.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

; User data lives in %LOCALAPPDATA%\JobHuntAgent and is intentionally kept on uninstall/upgrade.
