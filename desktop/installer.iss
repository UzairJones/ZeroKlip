; Inno Setup 6 script for the Windows desktop app. Run it through desktop\build.ps1, which passes AppVersion.
; Installs for the current user only, so no administrator password is needed. The books are in
; %LOCALAPPDATA%\ZeroKlip, outside the program folder: upgrading and uninstalling never touch them.
#ifndef AppVersion
  #error Run desktop\build.ps1, or pass /DAppVersion=x.y.z
#endif

[Setup]
AppId={{1C1362A8-C932-4A48-BC66-AABBCCF688C2}
AppName=ZeroKlip
AppVersion={#AppVersion}
AppVerName=ZeroKlip {#AppVersion}
AppPublisher=Uzair Jones
AppPublisherURL=https://uzairjones.github.io/ZeroKlip/
AppSupportURL=https://github.com/UzairJones/ZeroKlip/issues
VersionInfoVersion={#AppVersion}
LicenseFile=..\LICENSE
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ZeroKlip
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=dist
OutputBaseFilename=ZeroKlip-{#AppVersion}-setup
SetupIconFile=zeroklip.ico
UninstallDisplayIcon={app}\ZeroKlip.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Files of the version being replaced
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\ZeroKlip\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\ZeroKlip"; Filename: "{app}\ZeroKlip.exe"
Name: "{autodesktop}\ZeroKlip"; Filename: "{app}\ZeroKlip.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ZeroKlip.exe"; Description: "{cm:LaunchProgram,ZeroKlip}"; Flags: nowait postinstall skipifsilent

[Messages]
ConfirmUninstall=Remove %1 from this computer?%n%nYour books are kept. They stay in your user folder, in AppData\Local\ZeroKlip.
