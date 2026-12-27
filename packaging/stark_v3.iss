#ifndef VersaoApp
  #define VersaoApp "3.0.0"
#endif

[Setup]
AppId={{6F4C8E21-9A3B-4D72-8E15-3C9B2A7F5D10}
AppName=Stark
AppVersion={#VersaoApp}
AppPublisher=Isaque Leonez Costa
DefaultDirName={localappdata}\Stark\app
DefaultGroupName=Stark
PrivilegesRequired=lowest
OutputDir=..\dist_release
OutputBaseFilename=Instalar_Stark
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Area de Trabalho"; GroupDescription: "Atalhos adicionais:"; Flags: unchecked
Name: "autostart"; Description: "Iniciar o Stark com o Windows"; GroupDescription: "Inicializacao:"; Flags: unchecked

[Files]
Source: "..\dist\Stark\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Stark\Stark"; Filename: "{app}\Stark.exe"
Name: "{userdesktop}\Stark"; Filename: "{app}\Stark.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Stark"; ValueData: """{app}\Stark.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\Stark.exe"; Description: "Abrir o Stark agora"; Flags: nowait postinstall skipifsilent