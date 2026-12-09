; Inno Setup script for TDM.  Easiest: python tools/build_installer.py
; By hand:
;   pyinstaller packaging/tdm.spec --noconfirm
;   iscc /DAppVersion=1.2.0 packaging/installer.iss
; Output: packaging/Output/TDM-Setup-<version>.exe
;
; Self-update: TDM runs this installer with /VERYSILENT /UPDATE=1 after it has quit;
; the [Run] entry with Check: IsUpdate starts TDM again.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6C1E7C52-5B7E-4E44-9B0B-7D3A3E1F0A11}
AppName=TDM
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=TDM
DefaultDirName={autopf}\TDM
DefaultGroupName=TDM
DisableProgramGroupPage=yes
OutputBaseFilename=TDM-Setup-{#AppVersion}
SetupIconFile=tdm.ico
UninstallDisplayIcon={app}\TDM.exe
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
; An update keeps the per-user or all-users choice of the first install.
UsePreviousPrivileges=yes
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked
Name: "autostart"; Description: "Start TDM when Windows starts"

[Files]
Source: "..\dist\TDM\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\TDM"; Filename: "{app}\TDM.exe"
Name: "{autodesktop}\TDM"; Filename: "{app}\TDM.exe"; Tasks: desktopicon

[Registry]
; Start with Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TDM"; \
  ValueData: """{app}\TDM.exe"" --minimized"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
; Register the native messaging host for Chrome, Edge and Firefox (writes the host manifests + HKCU keys).
Filename: "{app}\TDM.exe"; Parameters: "install-host"; Flags: runhidden waituntilterminated
Filename: "{app}\TDM.exe"; Description: "Launch TDM"; Flags: nowait postinstall skipifsilent
; After a silent self-update, start TDM again.
Filename: "{app}\TDM.exe"; Flags: nowait runasoriginaluser; Check: IsUpdate

[UninstallRun]
Filename: "{app}\TDM.exe"; Parameters: "uninstall-host"; Flags: runhidden waituntilterminated; RunOnceId: "UninstallHost"

[Code]
function IsUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:UPDATE|0}') = '1');
end;
