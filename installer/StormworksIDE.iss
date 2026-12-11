; Установщик StormworksIDE (Inno Setup).
;
; Компиляция (из корня репозитория):
;   "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer\StormworksIDE.iss
; Результат: dist\StormworksIDE_Setup.exe
;
; Перед компиляцией должна быть собрана сама программа:
;   .venv\Scripts\python.exe -m PyInstaller StormworksIDE.spec --noconfirm
;
; Установка per-user (без UAC): по умолчанию —
; %LOCALAPPDATA%\Programs\StormworksIDE, папку можно сменить на любую.
; НЕ рекомендуется Program Files: приложение хранит настройки
; (config\settings.ini, custom-темы, пользовательские библиотеки) рядом с
; exe в _internal — в защищённых папках Windows запретит запись.

#define public AppVersion "1.0.0"

[Setup]
AppId={{7B4A2E31-9C5D-4F6E-8A10-3D2B5C9E1F47}
AppName=StormworksIDE
AppVersion={#AppVersion}
AppPublisher=StormworksIDE
DefaultDirName={localappdata}\Programs\StormworksIDE
DefaultGroupName=StormworksIDE
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
WizardStyle=modern
SetupIconFile=..\Stormworks_IDE.ico
UninstallDisplayIcon={app}\StormworksIDE.exe
OutputDir=..\dist
OutputBaseFilename=StormworksIDE_Setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\StormworksIDE\StormworksIDE.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\StormworksIDE\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\StormworksIDE"; Filename: "{app}\StormworksIDE.exe"; WorkingDir: "{app}"
Name: "{group}\{cm:UninstallProgram,StormworksIDE}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\StormworksIDE"; Filename: "{app}\StormworksIDE.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
; Чекбокс «Запустить программу» на последней странице (в тихой установке пропускается)
Filename: "{app}\StormworksIDE.exe"; Description: "{cm:LaunchProgram,StormworksIDE}"; Flags: nowait postinstall skipifsilent
