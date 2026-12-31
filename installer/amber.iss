#ifndef AppVersion
  #error AppVersion must be provided with /DAppVersion=...
#endif
#ifndef SourceDir
  #error SourceDir must be provided with /DSourceDir=...
#endif
#ifndef AppNumericVersion
  #error AppNumericVersion must be provided with /DAppNumericVersion=...
#endif
#ifndef OutputDir
  #error OutputDir must be provided with /DOutputDir=...
#endif
#ifndef AppIcon
  #error AppIcon must be provided with /DAppIcon=...
#endif
#ifndef OutputName
  #define OutputName "Amber-Setup-" + AppVersion
#endif
#ifndef WebView2Bootstrapper
  #error WebView2Bootstrapper must be provided with /DWebView2Bootstrapper=...
#endif

#define AppName "Amber"
#define AppExeName "Amber.exe"

[Setup]
AppId={{0D785DE8-6541-4BC7-A0FC-34B69D8B50A8}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Amber
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
SetupIconFile={#AppIcon}
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter={#AppExeName}
RestartApplications=no
VersionInfoVersion={#AppNumericVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription=Amber 安装程序
VersionInfoCompany=Amber
#ifdef EnableSigning
SignTool=AmberSign
SignedUninstaller=yes
#endif

[Languages]
Name: "chinesesimp"; MessagesFile: "languages\ChineseSimplified.isl"; InfoAfterFile: "community.zh-CN.txt"
Name: "english"; MessagesFile: "compiler:Default.isl"; InfoAfterFile: "community.en.txt"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#WebView2Bootstrapper}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy

[CustomMessages]
chinesesimp.WebView2Installing=正在安装 Microsoft Edge WebView2 Runtime...
chinesesimp.WebView2InstallFailed=Microsoft Edge WebView2 Runtime 安装失败，退出码：%1。请检查网络后重试。
english.WebView2Installing=Installing Microsoft Edge WebView2 Runtime...
english.WebView2InstallFailed=Microsoft Edge WebView2 Runtime installation failed with exit code %1. Check the network connection and retry.

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#AppExeName}"; Flags: nowait skipifnotsilent; Check: IsUpdateMode

[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Code]
const
  WebView2ClientGuid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function IsUpdateMode(): Boolean;
begin
  Result := CompareText(ExpandConstant('{param:UPDATE|0}'), '1') = 0;
end;

function WebView2Installed(): Boolean;
var
  Version: String;
  Key: String;
begin
  Key := 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + WebView2ClientGuid;
  Result :=
    RegQueryStringValue(HKLM32, Key, 'pv', Version) or
    RegQueryStringValue(HKLM64, Key, 'pv', Version) or
    RegQueryStringValue(HKCU32, Key, 'pv', Version) or
    RegQueryStringValue(HKCU64, Key, 'pv', Version);
  Result := Result and (Version <> '') and (Version <> '0.0.0.0');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';
  if WebView2Installed() then
    Exit;

  WizardForm.StatusLabel.Caption := CustomMessage('WebView2Installing');
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  if not Exec(
    ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'),
    '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode
  ) then
  begin
    Result := FmtMessage(CustomMessage('WebView2InstallFailed'), ['launch']);
    Exit;
  end;

  if ResultCode = 3010 then
    NeedsRestart := True;
  if (ResultCode <> 0) and (ResultCode <> 3010) then
  begin
    Result := FmtMessage(CustomMessage('WebView2InstallFailed'), [IntToStr(ResultCode)]);
    Exit;
  end;
  if not WebView2Installed() then
    Result := FmtMessage(CustomMessage('WebView2InstallFailed'), [IntToStr(ResultCode)]);
end;
