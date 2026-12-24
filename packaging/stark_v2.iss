; Script do Inno Setup para o Stark v2.0.0 (atualização por cima da v1.0.0)

#define MyAppName "Stark"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Isaque Leonez"
#define MyAppURL "https://github.com/isaqueleonez/assistente-stark"
#define MyAppExeName "Stark.exe"

[Setup]
; IMPORTANTE: Cole aqui o MESMO AppId do seu packaging\stark.iss antigo!
; É esse código que faz o Windows instalar a v2.0.0 por cima da v1.0.0.
AppId={{COLE-AQUI-O-MESMO-APPID-DA-V1}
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
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent