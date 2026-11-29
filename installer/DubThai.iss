; DubThai installer (Inno Setup 6). Build with installer\build.ps1 (it stages the files and passes AppVersion).
; Installs for the current user only (no admin), then opens the setup window that installs what the PC is missing.
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#ifndef Stage
  #define Stage "..\dist\stage"
#endif

[Setup]
AppId={{6B0E2D51-7C3A-4F5B-9E2A-D0B7A11C2E61}
AppName=DubThai
AppVersion={#AppVersion}
AppVerName=DubThai {#AppVersion}
AppPublisher=Appland
AppPublisherURL=https://github.com/applandth/dubthai
AppSupportURL=https://github.com/applandth/dubthai/issues
DefaultDirName={localappdata}\Programs\DubThai
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=DubThai-Setup
SetupIconFile=..\assets\DubThai.ico
UninstallDisplayIcon={app}\assets\DubThai.ico
UninstallDisplayName=DubThai
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
CloseApplications=yes

[Messages]
WelcomeLabel2=This will install DubThai {#AppVersion} on your computer.%n%nDubThai dubs movies you watch in Chrome (Netflix, YouTube, Disney+) into Thai with AI that runs on your own PC.%n%nAfter copying the program, a setup window checks your PC and installs anything missing (Python, AI libraries, Chrome...). This needs about 25 GB of disk space and an internet connection.

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Icons:"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\DubThai"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\DubThai.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\DubThai.ico"; Comment: "DubThai - Thai dubbing"
Name: "{autoprograms}\DubThai Setup and Repair"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\installer\setup.ps1"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\DubThai.ico"; Flags: runminimized
Name: "{autodesktop}\DubThai"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\DubThai.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\DubThai.ico"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\installer\setup.ps1"""; WorkingDir: "{app}"; Description: "Prepare this PC now (install what is missing)"; Flags: postinstall nowait runhidden skipifsilent

[UninstallRun]
; stop a running DubThai first (only processes started from this folder)
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""Get-CimInstance Win32_Process | Where-Object {{ $_.Name -in 'python.exe','pythonw.exe','python3.12.exe','pythonw3.12.exe','chrome.exe' -and $_.CommandLine -like '*{app}*' } | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"""; Flags: runhidden; RunOnceId: "StopDubThai"

[UninstallDelete]
; Python environments, settings, logs and the DubThai Chrome profile live in the program folder
Type: filesandordirs; Name: "{app}"
