# 문제 해결

## 켜기와 설치

### 설치판

- 'Windows의 PC 보호' 창 → **추가 정보 → 실행**([설치](install.md)).
- 켰는데 창이 없으면 알림 영역(시계 옆 `^`)의 PaperLens 아이콘 → **PaperLens 열기**.
- PaperLens 창 대신 브라우저가 열리면: Windows의 WebView2 런타임이 없거나 고장 난 것입니다. 브라우저로도 똑같이 쓸 수 있고,
  Microsoft의 [WebView2 런타임](https://developer.microsoft.com/microsoft-edge/webview2/)을 설치하면 다음부터 창으로 열립니다.
  까닭은 `%LOCALAPPDATA%\PaperLens\data\window\error.log`에 적힙니다.
- 설치·제거가 '아직 작업 중입니다'로 멈추면: 번역 같은 작업이 끝난 뒤 다시 합니다.
- **업데이트** 버튼이 안 될 때(지금 버전은 그대로 쓸 수 있고, **직접 받기**로 설치해도 됩니다):
  - '작업이 돌고 있어 업데이트하지 않았습니다' → 번역 같은 작업이 끝난 뒤 다시 누릅니다.
  - '디스크에 빈 자리가 모자라…' → 1GB쯤 비운 뒤 다시 합니다.
  - '설치 파일을 실행하지 못했습니다' → 백신이나 Windows 보안(스마트 앱 컨트롤)이 막았는지 봅니다.
  - '지난번 업데이트를 마치지 못했습니다' → 열어 둔 **Claude Code 설치·로그인 창**이 있으면 닫고 다시 합니다.
    설치 기록은 `%LOCALAPPDATA%\PaperLens\data\update\setup.log`입니다.
    드물게 시작 메뉴의 바로 가기가 사라질 수 있습니다. 설치 파일을 받아 다시 실행하면 돌아옵니다.
- 설치 파일이 'PaperLens의 파일을 다른 프로그램이 쓰고 있어…'로 멈추면: 다른 PaperLens 창이나 Claude Code 설치 창을 닫고 다시 실행합니다. 바뀐 것은 없습니다.
- zip에서 쓰던 논문이 안 보이면: 자동으로 옮겨지지 않습니다([자료 옮기기](install.md#zip으로-쓰던-자료-옮기기)).
- '포트 8765를 다른 프로그램이 쓰고 있어서…' → 그 프로그램을 끄거나 Windows 사용자 환경 변수 `PAPERLENS_PORT`를 `8766`으로 만든 뒤 다시 켭니다
  (이때 [크롬 확장](chrome-extension.md)은 8765로만 보내므로 안 됩니다).
- 켜지지 않으면 오류 기록을 봅니다: `%LOCALAPPDATA%\PaperLens\data\paperlens.log`.

### zip·소스

- 브라우저가 안 열리면 직접 http://127.0.0.1:8765 를 엽니다.
- '포트 8765를 다른 프로그램이 쓰고 있습니다' → 명령 창에서 `set PAPERLENS_PORT=8766` 후 `start.bat` 실행.
- 패키지 설치 실패 → 인터넷 연결 확인 후 `start.bat` 다시 실행. 계속 실패하면 `.venv` 폴더를 지우고 다시 실행.

## Claude Code와 로그인

- 'Claude Code가 설치되어 있지 않습니다' → 설치판은 설정 → AI 연결의 **Claude Code 설치·로그인 창 열기**, 그 밖에는 [AI 연결](ai-connection.md)의 설치 명령을 실행한 뒤 설정에서 '다시 확인'.
  - 그래도 못 찾으면 설정 → AI 연결 탭의 **고급**을 펼쳐 **Claude Code 실행 파일 위치**에
    `C:\Users\(이름)\.local\bin\claude.exe` 를 입력합니다.
- '로그인이 필요합니다' → PowerShell에서 `& "$env:USERPROFILE\.local\bin\claude.exe" auth login`.
  - 브라우저에 나온 승인 코드를 `Paste code here if prompted >` 뒤에 붙여 넣을 때 Ctrl+V가 안 되면
    **마우스 오른쪽 클릭** 또는 **Shift+Insert**로 붙여 넣고 Enter를 누르세요. 코드는 `#`를 포함한 전체를 복사해야 합니다.
- PowerShell에서 `claude`가 "인식되지 않습니다" → 설치 폴더가 PATH에 없어서입니다.
  - 위처럼 전체 경로로 실행하거나, 아래 한 줄을 실행한 뒤 PowerShell을 새로 열면 `claude`만 쳐도 됩니다
    (PaperLens는 이 설정 없이도 claude.exe를 찾습니다).
  - `$p = [Environment]::GetEnvironmentVariable('PATH','User'); [Environment]::SetEnvironmentVariable('PATH', "$p;$env:USERPROFILE\.local\bin", 'User')`
- '요금제 사용 한도에 도달했습니다' → 표시된 초기화 시각 이후 다시 시도합니다(번역은 남은 문단부터 이어짐).

## 화면

- 번역이 안 되는 스캔본이거나 글자가 엉뚱하게 뽑히면 → [Vision LLM 모드](limits.md). '새 레이아웃 모델 파일이 없어…'가 뜨면
  `paperlens\models\full-v4.onnx`가 없는 것입니다([레이아웃 인식 모델](analysis.md#레이아웃-인식-모델)).
- 화면이 이상하면 Ctrl+F5(강력 새로 고침).
- 'PaperLens에 연결하지 못했습니다' → PaperLens가 꺼졌으면 다시 켭니다. 휴대폰·태블릿에서 쓰는 중이면 PC가 켜져 있는지와 인터넷 연결도 봅니다.
- 'PDF를 열지 못했습니다: Setting up fake worker failed … pdf.worker…mjs' → 브라우저에 남은 예전 화면 파일 때문입니다.
  지웁니다: Ctrl+Shift+Delete → 기간 '전체 기간', '캐시된 이미지 및 파일'만 체크 → 삭제.

## 피드백 게시판

- '피드백 서버에 연결할 수 없습니다' → 인터넷 연결을 확인하고 **다시 불러오기**(쓰던 글은 남습니다. [연결이 안 될 때](feedback.md#연결이-안-될-때)).

## 아이폰·아이패드

- 아주 느리거나 'PDF를 열지 못했습니다 … module script'가 뜨면: Tailscale이 기기와 PC를 바로 잇지 못해
  중계 서버를 거치는 경우입니다.
  - PC의 PowerShell에서 `& "C:\Program Files\Tailscale\tailscale.exe" ping <기기 이름>` 결과에 `via DERP` 가 보이면 중계입니다.
  - 받다가 끊기면 화면의 **다시 불러오기**를 누르세요. 화면 파일은 한 번 받으면 기기에 보관되어 다음부터는 빨라집니다.
