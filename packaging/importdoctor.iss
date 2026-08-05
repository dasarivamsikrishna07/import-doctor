; Inno Setup script for Import Doctor.
;
; Invoked by packaging/build_windows.ps1 after PyInstaller has produced dist/ImportDoctor.
; Build by hand with:  iscc packaging/importdoctor.iss
;
; Version is passed in by the build script so the installer can never disagree with the
; package metadata:  iscc /DAppVersion=0.9.0 packaging/importdoctor.iss

#ifndef AppVersion
  #define AppVersion "0.9.0"
#endif

#define AppName        "Import Doctor"
#define AppPublisher   "Import Doctor"
#define AppExeName     "ImportDoctor.exe"

[Setup]
AppId={{7F4C1E92-3A6D-4C21-9E0B-5D2A8C7F1B34}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
; Per-user install by default: no administrator prompt, which is one less reason for a
; first-time user to abandon the install.
PrivilegesRequiredOverridesAllowed=dialog
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ImportDoctor-{#AppVersion}-Setup
SetupIconFile=..\src\importdoctor\ui\assets\app.ico
; The customer must be shown the terms before they can install, and must be able to reach the
; privacy policy and third-party notices afterwards without hunting for them.
LicenseFile=..\EULA.txt
InfoBeforeFile=..\PRIVACY.md
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; The product is offline-first; the installer has no reason to reach the network either.
AllowNetworkDrive=no
DisableProgramGroupPage=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
; The whole PyInstaller one-folder bundle. recursesubdirs picks up the Qt plugins and the
; bundled template JSON; ignoreversion keeps upgrades from skipping files whose version
; resource is missing, which is most of them.
Source: "..\dist\ImportDoctor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\License agreement"; Filename: "{app}\EULA.txt"
Name: "{group}\Third-party notices"; Filename: "{app}\THIRD-PARTY-NOTICES.txt"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Leave the user's own settings and sessions in place on uninstall: those are their data, not
; ours, and silently deleting a saved session would be indefensible.
Type: dirifempty; Name: "{app}"
