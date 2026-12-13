; Inno Setup script for the crashwhy installer. Built by scripts/Build-Desktop.ps1 -Installer,
; which passes AppVersion, Dist (the folder holding crashwhy.exe and crashwhy-desktop\) and Repo.
;
; It installs for the current user only (no admin prompt), into
; %LOCALAPPDATA%\Programs\crashwhy, unless the person picks "for all users" on the first page:
;   crashwhy-desktop.exe   the desktop app, with a Start menu entry
;   crashwhy.exe           the MCP server and the browser viewer, for clients and scripts
; and, if the task is left ticked, makes crashwhy the program that opens .dmp files.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Dist
  #define Dist "..\..\dist"
#endif
#ifndef Repo
  #define Repo "..\.."
#endif

[Setup]
AppId={{BFA8106C-9CB8-4B82-AC6A-B430A974FF37}
AppName=crashwhy
AppVersion={#AppVersion}
AppVerName=crashwhy {#AppVersion}
AppPublisher=jhtrace
AppPublisherURL=https://github.com/jhtrace/crashwhy
DefaultDirName={autopf}\crashwhy
DefaultGroupName=crashwhy
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=crashwhy-setup-{#AppVersion}
SetupIconFile={#Repo}\assets\mcp-windbg.ico
UninstallDisplayIcon={app}\crashwhy-desktop.exe
LicenseFile={#Repo}\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes

[Tasks]
Name: "dmpassoc"; Description: "Open .dmp files with crashwhy"; GroupDescription: "Files:"
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "{#Dist}\crashwhy-desktop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Dist}\crashwhy.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\crashwhy"; Filename: "{app}\crashwhy-desktop.exe"; Comment: "Read a crash dump"
Name: "{autodesktop}\crashwhy"; Filename: "{app}\crashwhy-desktop.exe"; Tasks: desktopicon

[Registry]
; The program shows under "Open with" for .dmp files either way; the task makes it the default.
Root: HKA; Subkey: "Software\Classes\crashwhy.dump"; ValueType: string; ValueName: ""; ValueData: "Crash dump"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\crashwhy.dump\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\crashwhy-desktop.exe,0"
Root: HKA; Subkey: "Software\Classes\crashwhy.dump\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\crashwhy-desktop.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.dmp\OpenWithProgids"; ValueType: string; ValueName: "crashwhy.dump"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.dmp"; ValueType: string; ValueName: ""; ValueData: "crashwhy.dump"; Flags: uninsdeletevalue; Tasks: dmpassoc
Root: HKA; Subkey: "Software\Classes\Applications\crashwhy-desktop.exe\SupportedTypes"; ValueType: string; ValueName: ".dmp"; ValueData: ""; Flags: uninsdeletekey

[Run]
Filename: "{app}\crashwhy-desktop.exe"; Description: "Open crashwhy now"; Flags: nowait postinstall skipifsilent
