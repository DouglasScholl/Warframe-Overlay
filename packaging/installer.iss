; Instalador do WF Overlay (Inno Setup 6). Gerado pelo GitHub Actions.
; Instala na pasta do usuário, sem pedir administrador.
; Uso: ISCC /DAppVersion=1.2.3 packaging\installer.iss
;
; O atualizador das versões já instaladas depende deste arquivo (ver core/updater.py):
; não mude o AppId, o OutputBaseFilename nem a reabertura no modo silencioso.

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif

[Setup]
AppId={{6F2B8C1E-5A0D-4F3B-9C2E-7D41A9E3B5F0}
AppName=WF Overlay
AppVersion={#AppVersion}
AppPublisher=WF Overlay (projeto independente, sem vínculo com a Digital Extremes)
LicenseFile=..\LICENSE
DefaultDirName={localappdata}\Programs\WF Overlay
DefaultGroupName=WF Overlay
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=WFOverlay-Setup-{#AppVersion}
SetupIconFile=..\build\wf-overlay.ico
WizardImageFile=..\build\wizard.bmp
WizardSmallImageFile=..\build\wizard-small.bmp
DisableWelcomePage=no
UninstallDisplayIcon={app}\WFOverlay.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Messages]
WelcomeLabel1=Instalar o WF Overlay
WelcomeLabel2=Um painel que só observa o jogo.%n%nProjeto de fã, sem vínculo nem aval da Digital Extremes. Use por sua conta e risco.

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; Flags: unchecked
Name: "startup"; Description: "Abrir junto com o Windows"; Flags: unchecked

[InstallDelete]
; Bibliotecas da versão anterior: sem isto, as que saíram do pacote ficariam misturadas
; com as novas. As preferências ficam em outra pasta (%LOCALAPPDATA%\wf-overlay).
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\WFOverlay\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\WF Overlay"; Filename: "{app}\WFOverlay.exe"
Name: "{group}\WF Overlay (demo, sem o jogo)"; Filename: "{app}\WFOverlay.exe"; Parameters: "--demo"
Name: "{group}\Desinstalar WF Overlay"; Filename: "{uninstallexe}"
Name: "{userdesktop}\WF Overlay"; Filename: "{app}\WFOverlay.exe"; Tasks: desktopicon
Name: "{userstartup}\WF Overlay"; Filename: "{app}\WFOverlay.exe"; Tasks: startup

[Run]
Filename: "{app}\WFOverlay.exe"; Description: "Abrir o WF Overlay agora"; Flags: nowait postinstall skipifsilent
; Atualização pelo próprio overlay (instalação silenciosa): reabre o programa no fim.
Filename: "{app}\WFOverlay.exe"; Flags: nowait; Check: WizardSilent

[Code]
function SetEnvironmentVariable(Name, Value: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

{ Aberto pelo próprio overlay, o instalador herda as variáveis do PyInstaller da versão
  antiga. Isto faz o overlay reaberto começar do zero, sem reaproveitar nada dela. }
function InitializeSetup(): Boolean;
begin
  SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1');
  Result := True;
end;
