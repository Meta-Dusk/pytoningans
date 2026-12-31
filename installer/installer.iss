#define MyAppName "PyToNingans"
#define MyAppVersion "0.16.0"
#define MyAppPublisher "MetaDusk Inc."
#define MyAppURL "https://github.com/Meta-Dusk/pytoningans"
#define MyAppExeName "PyToNingans.dist\PyToNingans.exe"
#define MyAppAssocName MyAppName + " File"
#define MyAppAssocExt ".pyto"
#define MyAppAssocKey StringChange(MyAppAssocName, " ", "") + MyAppAssocExt

[Setup]
AppId={{F467C371-D29D-489F-83F2-564EDCEDCE26}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=no
DisableProgramGroupPage=yes
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes
RestartApplications=yes
OutputDir=..\dist\installer
OutputBaseFilename={#MyAppName}-v{#MyAppVersion}-Win64-Installer
Compression=lzma
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\icon.ico
#ifndef NoSign
SignTool=signtool
SignedUninstaller=yes
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "freshinstall"; Description: "Fresh install (reset settings, caches, and logs; keeps your mods folder)"; GroupDescription: "Update / Installation Options:"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\PyToNingans.dist"; Tasks: freshinstall
Type: files; Name: "{userdocs}\{#MyAppName}\settings.json"; Tasks: freshinstall
Type: filesandordirs; Name: "{userdocs}\{#MyAppName}\cache"; Tasks: freshinstall
Type: filesandordirs; Name: "{userdocs}\{#MyAppName}\logs"; Tasks: freshinstall
Type: filesandordirs; Name: "{userdocs}\{#MyAppName}\avatars"; Tasks: freshinstall

[Types]
Name: "full"; Description: "Full installation (App + Modding API + Offline Docs + Sample Modpacks)"
Name: "compact"; Description: "Compact installation (Core App Only)"
Name: "custom"; Description: "Custom installation"; Flags: iscustom

[Components]
; The core app is fixed and cannot be unchecked
Name: "core"; Description: "Core Engine Files"; Types: full compact custom; Flags: fixed

; Optional local Modding API package for IDE autocomplete
Name: "mods\api"; Description: "Local Modding API Package (Documents/PyToNingans/mods/api)"; Types: full

; Optional offline sample modpacks bundled at build time from installer/sample_mods.json
Name: "mods\samples"; Description: "Sample Modpacks (Documents/PyToNingans/mods)"; Types: full

; Optional offline documentation bundle (can also be downloaded/removed in-app)
Name: "docs"; Description: "Offline Documentation (Documents/PyToNingans/docs)"; Types: full

[Files]
; Core Application
Source: "..\build\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "..\assets\icon.ico"; DestDir: "{app}"; Flags: ignoreversion; Components: core
Source: "..\cloud_config.json"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist; Components: core
Source: "..\src\pytoningans\core\api\*"; DestDir: "{app}\PyToNingans.dist\assets\api"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core

; Modding API
Source: "..\src\pytoningans\core\api\*"; DestDir: "{userdocs}\{#MyAppName}\mods\api"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall; Components: mods\api

; Optional Sample Modpacks
Source: "..\build_samples\*"; DestDir: "{userdocs}\{#MyAppName}\mods"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall skipifsourcedoesntexist; Components: mods\samples

; Offline Documentation
Source: "..\docs\*"; DestDir: "{userdocs}\{#MyAppName}\docs"; Excludes: "stylesheets\*,assets\favicon.ico,assets\logo.png"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: docs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}\PyToNingans.dist"; IconFilename: "{app}\icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}\PyToNingans.dist"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent