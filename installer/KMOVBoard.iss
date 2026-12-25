#define AppName "KMOV Board"
#define AppVersion "1.0.0"
#define AppExe "KMOVBoard.exe"

[Setup]
AppId={{75F4CE8D-943E-4E13-9F84-39E6C9357B2C}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\KMOV Board
DefaultGroupName=KMOV Board
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=KMOVBoard-Setup-{#AppVersion}
SetupIconFile=..\assets\icons\app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Tasks]
Name: "desktopicon"; Description: "Tạo lối tắt trên màn hình nền"; GroupDescription: "Lối tắt"

[Files]
Source: "..\dist\KMOVBoard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\KMOV Board"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\Gỡ KMOV Board"; Filename: "{uninstallexe}"
Name: "{autodesktop}\KMOV Board"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Classes\.kmov"; ValueType: string; ValueName: ""; ValueData: "KMOVBoard.Document"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKCU; Subkey: "Software\Classes\KMOVBoard.Document"; ValueType: string; ValueName: ""; ValueData: "Bảng KMOV"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\KMOVBoard.Document\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"
Root: HKCU; Subkey: "Software\Classes\KMOVBoard.Document\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\KMOVBoard.PDF"; ValueType: string; ValueName: ""; ValueData: "PDF với KMOV Board"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\KMOVBoard.PDF\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"
Root: HKCU; Subkey: "Software\Classes\KMOVBoard.PDF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "KMOVBoard.PDF"; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\Applications\KMOVBoard.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "KMOV Board"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Applications\KMOVBoard.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\Applications\KMOVBoard.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\Applications\KMOVBoard.exe\SupportedTypes"; ValueType: string; ValueName: ".kmov"; ValueData: ""

[Run]
Filename: "{app}\{#AppExe}"; Description: "Mở KMOV Board"; Flags: nowait postinstall skipifsilent
