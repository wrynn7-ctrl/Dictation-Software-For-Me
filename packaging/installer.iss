; Inno Setup script: turns dist\Dictation into DictationSetup.exe.
; Installs to Program Files, where changing the program needs administrator
; approval. That is what stops someone removing the macro tamper check.

#define AppVersion "0.6.0"

[Setup]
AppId={{6C1B2B5E-7B0A-4F3C-9E55-0D1C7A9D4E21}
AppName=Dictation
AppVersion={#AppVersion}
DefaultDirName={autopf}\Dictation
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=DictationSetup
SetupIconFile=dictation.ico
UninstallDisplayIcon={app}\Dictation.exe
Compression=lzma2
SolidCompression=yes
; Asks to close a running copy before installing or uninstalling.
AppMutex=DictationSoftwareSingleInstance

[Files]
Source: "..\dist\Dictation\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Dictation"; Filename: "{app}\Dictation.exe"

[Run]
Filename: "{app}\Dictation.exe"; Description: "Start Dictation now"; Flags: nowait postinstall skipifsilent runasoriginaluser
