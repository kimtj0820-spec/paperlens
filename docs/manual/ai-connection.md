# AI 연결: Claude 구독(Claude Code)으로 쓰기 — API 요금 없음

PDF 열람·검색·목차는 설정 없이 쓸 수 있습니다.
번역·요약·질문은 **내 Claude 요금제(Pro/Max)** 로 동작합니다.
앱이 내 컴퓨터에 설치된 공식 **Claude Code** 를 대신 호출하고, 사용량은 요금제 한도에서 차감됩니다(별도 청구 없음).

## 가장 쉬운 방법

- **설치판:** 설정 → **AI 연결**의 **Claude Code 설치·로그인 창 열기**를 누르면 새 창에서 아래 1·2를 차례로 도와줍니다
  (설치 마지막 화면에서도 열립니다).
- **zip·소스:** `start.bat`을 더블클릭하면 검은 창에서 차례로 도와줍니다.

설치 파일에는 API 키가 들어 있지 않습니다. 각자 자기 계정(또는 자기 키)을 씁니다.

## 직접 하려면 (Windows)

1. **Claude Code 설치**: 시작 메뉴에서 PowerShell을 열고(**'관리자 권한으로 실행' 말고 그냥** 열기)
   아래 명령을 붙여 넣은 뒤 Enter:
   `irm https://claude.ai/install.ps1 | iex`
   - 관리자 PowerShell에서 설치하면 다른 계정 폴더에 깔려 PaperLens가 찾지 못할 수 있습니다.
2. **로그인**: PowerShell에서 아래 명령을 실행하고, 브라우저에서 지금 쓰는 Claude 계정으로 직접 로그인합니다.
   `& "$env:USERPROFILE\.local\bin\claude.exe" auth login`
   - 확인: `& "$env:USERPROFILE\.local\bin\claude.exe" auth status` 결과에 `"authMethod": "claude.ai"` 가 보이면 구독 로그인입니다.
   - 설치 프로그램은 PATH를 바꾸지 않아서 `claude`만 치면 "인식되지 않습니다"가 날 수 있습니다. 그래서 전체 경로로 실행합니다.
   - 위 명령이 "인식되지 않습니다"로 끝나면: 다른 프로그램이 `HOME` 환경변수를 바꿔 둔 PC에서는
     설치 프로그램이 `%HOME%\.local\bin`에 설치합니다(설치 끝의 `Location` 줄은 실제 위치와 다를 수 있음).
   - 아래 명령은 두 위치 중 있는 쪽으로 로그인합니다. PaperLens는 두 위치를 모두 찾습니다.
     `$c = @("$env:USERPROFILE\.local\bin\claude.exe", "$env:HOME\.local\bin\claude.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1; & $c auth login`
3. 앱의 **설정 → AI 연결** 탭의 **지금 상태**에 **Claude 구독으로 연결됨**이 보이면 준비 끝입니다
   (바로 아래에 '… 요금제 계정으로 로그인됨'이 보입니다). '연결 시험'으로 실제 동작을 확인할 수 있습니다.

## 맥

터미널(응용 프로그램 → 유틸리티)에서:

- 설치: `curl -fsSL https://claude.ai/install.sh | bash`
- 로그인: `~/.local/bin/claude auth login`
- `start.command` 가 두 번 클릭으로 도와주는 것도 같습니다.

## 알아 둘 점

- 사용량은 Claude 앱 채팅·Claude Code와 **같은 한도**를 씁니다(5시간마다 초기화, 주간 한도 있음).
  한도에 걸리면 작업이 멈추고 이유가 표시되며, 초기화 뒤 '남은 문단 번역'으로 이어서 할 수 있습니다.
- 앱은 Claude Code의 파일·명령 도구를 모두 끄고, 개인 설정·플러그인을 불러오지 않는 모드로 글만 주고받습니다.
  대화 기록도 Claude Code에 남기지 않습니다.
- 컴퓨터에 `ANTHROPIC_API_KEY` 환경변수가 있어도 앱은 그 값을 빼고 실행합니다(구독으로만 사용).
- **내 계정은 내 PC에서만** 씁니다. 다른 사람에게 나눠 줄 때도 각자 자기 PC에 설치하고 자기 Claude 계정으로 로그인합니다.
  내 PC의 PaperLens를 Tailscale 등으로 다른 사람에게 열어 주면 내 구독을 나눠 쓰는 계정 공유가 되므로 하지 마세요.

## (선택) API 키 방식

설정에서 'Claude API 키'를 고르고 키를 저장하면 사용량만큼 API 요금이 청구되는 방식으로 바꿀 수 있습니다.
키는 Windows DPAPI로 암호화되어 자료 폴더의 `api_key.dpapi`에 저장됩니다.
