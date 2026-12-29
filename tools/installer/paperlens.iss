; PaperLens 설치 파일. build_installer.py가 AppVersion과 Stage(설치될 모습 그대로의 폴더)를 넘겨 부른다.
; 이 파일은 BOM 있는 UTF-8이어야 한글이 깨지지 않는다.
; 자료 폴더({localappdata}\PaperLens\data)는 여기서 만들지도 지우지도 않는다.

[Setup]
; AppId는 바꾸지 않는다: 바뀌면 새 판이 덮어 깔리지 않고 따로 깔린다
AppId={{7B1E460E-3048-4134-ADA9-2E8A125DDFA9}
AppName=PaperLens
AppVersion={#AppVersion}
AppVerName=PaperLens {#AppVersion}
AppPublisher=PaperLens
AppPublisherURL=https://paperlens-ai.com
AppSupportURL=https://github.com/kimtj0820-spec/paperlens
VersionInfoVersion={#AppVersion}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
DefaultDirName={localappdata}\Programs\PaperLens
UsePreviousAppDir=no
; 설치 파일은 한 번에 하나만: 둘째가 첫째의 옮겨 둔 폴더를 '멈춘 설치'로 보고 되돌리지 않게. 앱을 끄기(PrepareToInstall) 전에 확인하고, 조용한 설치는 바로 끝난다
SetupMutex=PaperLens.Setup
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputBaseFilename=PaperLens-Setup
SetupIconFile={#Stage}\app\paperlens\paperlens.ico
UninstallDisplayIcon={app}\app\paperlens\paperlens.ico
UninstallDisplayName=PaperLens
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[CustomMessages]
english.LaunchApp=Start PaperLens
korean.LaunchApp=PaperLens 켜기
english.ClaudeSetup=Set up Claude Code: install and sign in (needed for translation, summaries and questions)
korean.ClaudeSetup=Claude Code 설치·로그인 준비(번역·요약·질문에 필요)
english.Busy=PaperLens is still working (for example, translating a paper). Please run this again when the work has finished.
korean.Busy=PaperLens가 아직 작업 중입니다. 번역 같은 작업이 끝난 뒤 다시 하세요.
english.QuitFailed=PaperLens could not be closed automatically. Close it yourself and run this again.
korean.QuitFailed=PaperLens를 자동으로 끄지 못했습니다. 직접 끈 뒤 다시 하세요.
english.FilesInUse=Some PaperLens files are in use, so nothing was changed. Close any other PaperLens or Claude Code setup windows and run this again.
korean.FilesInUse=PaperLens의 파일을 다른 프로그램이 쓰고 있어 아무것도 바꾸지 않았습니다. 다른 PaperLens 창이나 Claude Code 설치 창을 닫고 다시 하세요.
english.ContinueAnyway=If PaperLens is already closed, you can continue. Continue?
korean.ContinueAnyway=PaperLens가 이미 꺼져 있으면 계속해도 됩니다. 계속할까요?
english.DataKept=PaperLens was removed. Your papers, translations and chats were kept in this folder:
korean.DataKept=PaperLens를 제거했습니다. 논문·번역·대화는 지우지 않고 이 폴더에 남겨 두었습니다:

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
; 옛 판의 세 폴더는 [Code]의 MoveOld가 먼저 .old로 옮겨 둔다.
; 표시 파일은 맨 나중에: 이것이 있으면 세 폴더가 온전하다는 뜻이다(전원이 꺼져 도중에 멈춘 설치를 Recover가 가려낸다)
Source: "{#Stage}\*"; DestDir: "{app}"; Excludes: "\app\installed"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\app\installed"; DestDir: "{app}\app"; Flags: ignoreversion

[Icons]
; AppUserModelID는 창(paperlens/window.py)과 같은 이름: 작업 표시줄에 고정하면 이 바로 가기로 켜진다
; 하위 폴더에 둔다: 엣지의 '앱 설치'도 시작 메뉴에 PaperLens.lnk를 만들어, 같은 자리면 서로 덮어쓴다(app_window.find_app이 그것을 읽는다)
Name: "{userprograms}\PaperLens\PaperLens"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m paperlens.desktop"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\paperlens\paperlens.ico"; AppUserModelID: "PaperLens.App"
Name: "{userdesktop}\PaperLens"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m paperlens.desktop"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\paperlens\paperlens.ico"; AppUserModelID: "PaperLens.App"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m paperlens.desktop"; WorkingDir: "{app}\app"; Description: "{cm:LaunchApp}"; Flags: postinstall nowait skipifsilent
Filename: "{app}\python\python.exe"; Parameters: "-m paperlens.claude_setup"; WorkingDir: "{app}\app"; Description: "{cm:ClaudeSetup}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m paperlens.desktop --unregister"; WorkingDir: "{app}\app"; RunOnceId: "unregister"

[UninstallDelete]
; 실행 중에 생긴 __pycache__까지
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\site-packages"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python.old"
Type: filesandordirs; Name: "{app}\site-packages.old"
Type: filesandordirs; Name: "{app}\app.old"
Type: dirifempty; Name: "{app}"

[Code]
var
  Moved: Boolean;     { 옛 폴더를 .old로 옮겨 둠. 설치가 끝나지 않으면 되돌린다 }
  Relaunch: Boolean;  { /RELAUNCH=1이고 앱을 껐음. 성공하든 실패하든 끝에 앱을 켠다 }

function IsOurs: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\app\installed'));
end;

{ 이미 깔린 PaperLens를 끈다. 돌려주는 값: 0 = 꺼짐·안 깔림, 2 = 작업 중, 그 밖 = 실패 }
function QuitApp: Integer;
var
  Exe: String;
begin
  Result := 0;
  Exe := ExpandConstant('{app}\python\pythonw.exe');
  if IsOurs and FileExists(Exe) then
    if not Exec(Exe, '-m paperlens.desktop --quit', ExpandConstant('{app}\app'), SW_HIDE, ewWaitUntilTerminated, Result) then
      Result := 1;
  Log(Format('PaperLens --quit: %d', [Result]));
end;

{ 계속해도 되면 빈 글, 아니면 멈추는 까닭. 조용한 설치·제거에서는 묻지 않고 멈춘다 }
function QuitError(Silent: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  Code := QuitApp;
  if Code = 2 then
    Result := CustomMessage('Busy')
  else if Code <> 0 then
  begin
    Result := CustomMessage('QuitFailed');
    { 깔린 것이 망가져 --quit이 돌지 않는 사람도 다시 깔아 고칠 수 있게 }
    if not Silent then
      if MsgBox(Result + #13#10#13#10 + CustomMessage('ContinueAnyway'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        Result := '';
  end;
end;

{ 옮기는 차례. app에 표시 파일이 있으므로 app이 맨 나중 }
function Part(I: Integer): String;
begin
  case I of
    0: Result := ExpandConstant('{app}\python');
    1: Result := ExpandConstant('{app}\site-packages');
  else
    Result := ExpandConstant('{app}\app');
  end;
end;

{ 백신이나 막 끝난 프로세스가 잠깐 쥐고 있을 수 있어 10초까지 다시 해 본다 }
function MoveDir(From, Dest: String): Boolean;
var
  Tries: Integer;
begin
  Result := RenameFile(From, Dest);
  for Tries := 1 to 20 do
  begin
    if Result then
      Break;
    Sleep(500);
    Result := RenameFile(From, Dest);
  end;
  Log(Format('Move %s -> %s: %d', [From, Dest, Ord(Result)]));
end;

function DeleteDir(Dir: String): Boolean;
var
  Tries: Integer;
begin
  DelTree(Dir, True, True, True);
  for Tries := 1 to 20 do
  begin
    if not DirExists(Dir) then
      Break;
    Sleep(500);
    DelTree(Dir, True, True, True);
  end;
  Result := not DirExists(Dir);
  if not Result then
    Log('Could not delete ' + Dir);
end;

{ .old를 제자리로. app이 맨 나중이라 도중에 멈춰도 다음 설치의 Recover가 이어서 한다 }
function RestoreOld: Boolean;
var
  I: Integer;
begin
  Log('Restoring the previous version');
  DeleteFile(ExpandConstant('{app}\app\installed'));
  Result := True;
  for I := 0 to 2 do
    if Result and DirExists(Part(I) + '.old') then
      Result := DeleteDir(Part(I)) and MoveDir(Part(I) + '.old', Part(I));
end;

{ 앞선 설치가 도중에 멈춰(전원 꺼짐 등) 남긴 .old를 정리한다 }
function Recover: Boolean;
var
  I: Integer;
begin
  Result := True;
  if IsOurs then
  begin
    { 표시 파일이 있다: 지금 폴더가 온전하고 .old는 지우다 만 것이거나, 옮기다 만 것(제자리가 비어 있음)이다 }
    for I := 0 to 2 do
      if Result and DirExists(Part(I) + '.old') then
        if DirExists(Part(I)) then
          Result := DeleteDir(Part(I) + '.old')
        else
          Result := MoveDir(Part(I) + '.old', Part(I));
  end
  else if FileExists(ExpandConstant('{app}\app.old\installed')) then
    Result := RestoreOld;
end;

{ 옛 판의 파일이 섞이지 않고, 실패하면 되돌릴 수 있게 세 폴더를 옆으로 옮긴다. 우리가 깐 폴더일 때만 }
function MoveOld: Boolean;
var
  I: Integer;
begin
  Result := Recover;
  if not Result or not IsOurs then
    Exit;
  for I := 0 to 2 do
    if Result and DirExists(Part(I)) then
      Result := MoveDir(Part(I), Part(I) + '.old');
  if Result then
    Moved := True
  else
    { 옮긴 것만 제자리로. app은 옮기지 못했거나 맨 나중이라 그대로 있다 }
    Recover;
end;

{ 빈 글이 아니면 설치가 멈춘다(종료 코드 7). 조용한 설치는 /SUPPRESSMSGBOXES도 함께 줘야 알림 창 없이 끝난다 }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := QuitError(WizardSilent);
  { 작업 중이면 앱은 켜진 채다. 끄지 못했을 때는 꺼졌을 수도 있어 켠다(켜져 있으면 창만 열린다) }
  Relaunch := (ExpandConstant('{param:RELAUNCH|0}') = '1') and (Result <> CustomMessage('Busy'));
  if (Result = '') and not MoveOld then
    Result := CustomMessage('FilesInUse');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  I: Integer;
begin
  if (CurStep = ssPostInstall) and Moved then
  begin
    Moved := False;
    { 못 지운 것은 다음 설치나 제거가 지운다 }
    for I := 0 to 2 do
      DelTree(Part(I) + '.old', True, True, True);
  end;
end;

{ 설치가 어떻게 끝나든 맨 나중에 불린다(실패했으면 Inno가 새 파일을 되돌린 뒤). app 상수는 마법사가 만들어진 뒤에만 쓸 수 있어 표시부터 본다 }
procedure DeinitializeSetup;
var
  Code: Integer;
begin
  if Moved then
    RestoreOld;
  if Relaunch then
    if not Exec(ExpandConstant('{app}\python\pythonw.exe'), '-m paperlens.desktop', ExpandConstant('{app}\app'), SW_SHOWNORMAL, ewNoWait, Code) then
      Log('Could not restart PaperLens: ' + SysErrorMessage(Code));
end;

function InitializeUninstall: Boolean;
var
  Error: String;
begin
  Error := QuitError(UninstallSilent);
  Result := Error = '';
  if not Result and not UninstallSilent then
    MsgBox(Error, mbError, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  Data := ExpandConstant('{localappdata}\PaperLens\data');
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent and DirExists(Data) then
    MsgBox(CustomMessage('DataKept') + #13#10#13#10 + Data, mbInformation, MB_OK);
end;
