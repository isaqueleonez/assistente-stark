; Script do Inno Setup para o Stark v2.0.0 (atualização por cima da v1.0.0)

#define MyAppName "Stark"
#ifndef MyAppVersion
#define MyAppVersion "2.0.27"
#endif
#define MyAppPublisher "Isaque Leonez"
#define MyAppURL "https://github.com/isaqueleonez/assistente-stark"
#define MyAppExeName "Stark.exe"

[Setup]
PrivilegesRequired=lowest
; Se quiser sobrescrever exatamente a v1.0.0, troque este GUID pelo mesmo AppId do packaging\stark.iss antigo
AppId={{8F4E2A91-6C3D-4B7E-9A12-5D8C3F0E7B21}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

; Mesmo diretório padrão da v1.0.0 para sobrescrever os arquivos
DefaultDirName={autopf}\{#MyAppName}
UsePreviousAppDir=yes
DisableProgramGroupPage=yes

; Ícone oficial do Stark
SetupIconFile=..\logo_stark.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

; Fecha o Stark se ele estiver aberto antes de atualizar
CloseApplications=yes
RestartApplications=no

; Saída do instalador
OutputDir=..\dist
OutputBaseFilename=Instalar_Stark
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Pega o Stark.exe gerado pelo PyInstaller
Source: "..\dist\Stark\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\Stark.exe"; Description: "Iniciar Stark"; Flags: nowait postinstall skipifsilent
