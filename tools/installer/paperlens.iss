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
english.ContinueAnyway=If PaperLens is already closed, you can continue. Continue?
korean.ContinueAnyway=PaperLens가 이미 꺼져 있으면 계속해도 됩니다. 계속할까요?
english.DataKept=PaperLens was removed. Your papers, translations and chats were kept in this folder:
korean.DataKept=PaperLens를 제거했습니다. 논문·번역·대화는 지우지 않고 이 폴더에 남겨 두었습니다:

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; 옛 판의 파일이 섞이지 않게 세 폴더를 비우고 새로 깐다. 우리가 깐 폴더일 때만(표시 파일이 app에 있으므로 app이 맨 나중)
Type: filesandordirs; Name: "{app}\python"; Check: IsOurs
Type: filesandordirs; Name: "{app}\site-packages"; Check: IsOurs
Type: filesandordirs; Name: "{app}\app"; Check: IsOurs

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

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
Type: dirifempty; Name: "{app}"

[Code]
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

{ 빈 글이 아니면 설치가 멈춘다(종료 코드 7). 조용한 설치는 /SUPPRESSMSGBOXES도 함께 줘야 알림 창 없이 끝난다 }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := QuitError(WizardSilent);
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
