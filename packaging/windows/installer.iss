; Inno Setup 6 installer script for 知络 KnowWeave (Windows x86_64).
; Per-user installation (PrivilegesRequired=lowest, no UAC elevation required) so
; in-app updates can atomically replace application files cleanly without touching user data.
;
; Build with:
;   iscc /DMyAppVersion=0.4.0 /DSourceDir=... /DOutDir=... packaging\windows\installer.iss

#ifndef MyAppVersion
  #define MyAppVersion "0.4.0"
#endif

#ifndef SourceDir
  #define SourceDir "..\..\stage\windows-desktop"
#endif

#ifndef OutDir
  #define OutDir "..\..\dist"
#endif

#define MyAppName "知络 KnowWeave"
#define MyAppExeName "知络 KnowWeave.exe"
#define MyAppPublisher "KnowWeave"
#define MyAppURL "https://github.com/Manuscript-chen/KnowWeave"

[Setup]
AppId={{C9A47B12-8D3E-4F18-9A7C-2B6E44D91E05}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\KnowWeave
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\..\backend\native\knowweave.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir={#OutDir}
OutputBaseFilename=KnowWeave-Setup-{#MyAppVersion}-win64
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
