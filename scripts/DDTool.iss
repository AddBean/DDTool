#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{74BA741E-0B31-469B-8B9A-1D9AD4129696}
AppName=DDTool
AppVersion={#AppVersion}
AppPublisher=AddBean
DefaultDirName={localappdata}\Programs\DDTool
DefaultGroupName=DDTool
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=DDTool-Windows-x64-Setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\DDTool.exe
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "prepare-upgrade.ps1"; Flags: dontcopy
Source: "..\dist\DDTool\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DDTool"; Filename: "{app}\DDTool.exe"

[UninstallRun]
Filename: "{app}\DDTool.exe"; Parameters: "--remove-install-integrations"; Flags: waituntilterminated; RunOnceId: "DDToolIntegrations"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
  ErrorFile, Params: String;
  Lines: TArrayOfString;
begin
  Result := '';
  if not FileExists(ExpandConstant('{app}\DDTool.exe')) and
     not DirExists(ExpandConstant('{app}\_internal\vendor')) then
    Exit;

  ExtractTemporaryFile('prepare-upgrade.ps1');
  ErrorFile := ExpandConstant('{tmp}\upgrade-error.txt');
  DeleteFile(ErrorFile);
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{tmp}\prepare-upgrade.ps1') + '" "' +
    ExpandConstant('{app}') + '" "' + ErrorFile + '"';
  if not Exec(ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe'),
              Params, ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ExitCode) then
    Result := 'Could not start Windows PowerShell: ' + SysErrorMessage(ExitCode)
  else if ExitCode <> 0 then
  begin
    Result := Format('DDTool upgrade check failed (exit code %d).', [ExitCode]);
    if LoadStringsFromFile(ErrorFile, Lines) then
      if GetArrayLength(Lines) > 0 then
        Result := Lines[0];
  end;
  if Result <> '' then
  begin
    Log(Result);
    Result := Result + #13#10 + 'Close DDTool and any apps using these files, check folder permissions, then retry.';
  end;
end;
