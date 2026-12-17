; Instal·lador de Windows (Inno Setup 6)
#define AppName "Desfilming Backup"
#define AppVersion "1.0.0"

[Setup]
AppId={{6B7B1C3E-2D7A-4E0B-9F1F-A1B2C3D4E5F6}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Desfilming Films, S.L.
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..
OutputBaseFilename=Desfilming-Backup-Windows-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "catalan"; MessagesFile: "compiler:Languages\Catalan.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea una icona a l'escriptori"; Flags: unchecked

[Files]
Source: "..\dist\Desfilming Backup\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\Desfilming Backup.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Desfilming Backup.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Desfilming Backup.exe"; Description: "Obre {#AppName}"; Flags: nowait postinstall skipifsilent
