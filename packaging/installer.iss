; Inno Setup script: turns dist\Dictation into DictationSetup.exe.
; Installs to Program Files, where changing the program needs administrator
; approval. That is what stops someone removing the macro tamper check.

#define AppVersion "0.15.0"
; Built twice: plain for the one-computer edition, and with /DNetworked for the
; edition that can use a dictation server. Both install to the same place, so
; installing one replaces the other and keeps your settings.
#ifdef Networked
  #define Source "DictationNetworked"
  #define Output "DictationNetworkedSetup"
  #define Title "Dictation (networked)"
#else
  #define Source "Dictation"
  #define Output "DictationSetup"
  #define Title "Dictation"
#endif

[Setup]
AppId={{6C1B2B5E-7B0A-4F3C-9E55-0D1C7A9D4E21}
AppName={#Title}
AppVersion={#AppVersion}
DefaultDirName={autopf}\Dictation
; Always offer the choice of folder, on updates too. Program Files stays the
; suggestion: anywhere else, the program's files can be changed without
; administrator approval, which weakens the macro tamper check.
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename={#Output}
SetupIconFile=dictation.ico
UninstallDisplayIcon={app}\Dictation.exe
Compression=lzma2
SolidCompression=yes
; Asks to close a running copy before installing or uninstalling.
AppMutex=DictationSoftwareSingleInstance

[InstallDelete]
; Clear the previous edition's libraries so nothing from it is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Dictation"; Filename: "{app}\Dictation.exe"

[Run]
Filename: "{app}\Dictation.exe"; Description: "Start Dictation now"; Flags: nowait postinstall skipifsilent runasoriginaluser
