; Instalador do Fluxa (Inno Setup 6 - https://jrsoftware.org/isinfo.php)
; Gera: Output\Fluxa-Setup.exe  (rode depois do build: dist\Fluxa precisa existir)

#define AppName "Fluxa"
#define AppVersion "1.0.0"

[Setup]
AppId={{7C2F4E8A-5B1D-4C3E-9A60-F1A7D0C2B9E4}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Fluxa
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\Fluxa.exe
OutputDir=Output
OutputBaseFilename=Fluxa-Setup
SetupIconFile=assets\fluxa.ico
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"
Name: "assoc"; Description: "Abrir arquivos .fluxa com o Fluxa"; GroupDescription: "Associações:"
Name: "assocvisio"; Description: "Abrir também arquivos do Visio (.vsdx) com o Fluxa"; GroupDescription: "Associações:"; Flags: unchecked

[Files]
Source: "dist\Fluxa\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "exemplos\*"; DestDir: "{app}\exemplos"; Flags: ignoreversion

[Icons]
Name: "{group}\Fluxa"; Filename: "{app}\Fluxa.exe"
Name: "{group}\Exemplos"; Filename: "{app}\exemplos"
Name: "{group}\Desinstalar Fluxa"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Fluxa"; Filename: "{app}\Fluxa.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.fluxa"; ValueType: string; ValueName: ""; ValueData: "Fluxa.Diagrama"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Fluxa.Diagrama"; ValueType: string; ValueName: ""; ValueData: "Diagrama Fluxa"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Fluxa.Diagrama\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Fluxa.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Fluxa.Diagrama\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Fluxa.exe"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.vsdx\OpenWithProgids"; ValueType: string; ValueName: "Fluxa.Visio"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assocvisio
Root: HKA; Subkey: "Software\Classes\Fluxa.Visio"; ValueType: string; ValueName: ""; ValueData: "Desenho do Visio (Fluxa)"; Flags: uninsdeletekey; Tasks: assocvisio
Root: HKA; Subkey: "Software\Classes\Fluxa.Visio\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Fluxa.exe"" ""%1"""; Tasks: assocvisio

[Run]
Filename: "{app}\Fluxa.exe"; Description: "Abrir o Fluxa agora"; Flags: nowait postinstall skipifsilent
