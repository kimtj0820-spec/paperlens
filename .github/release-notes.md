논문 PDF를 원문 그대로 보면서 번역을 읽고, 요약을 보고, AI에게 묻는 앱입니다.

### 0.2.4에서 바뀐 것 (Windows 설치판)

- **PaperLens 창:** 브라우저나 크롬 앱 창 대신 PaperLens 자기 창으로 열립니다. 최소화·최대화·닫기만 있고, 크기·위치·확대를 기억합니다.
- **새 창으로 열기:** 파일 탐색기나 크롬 확장의 'PaperLens로 열기'로 연 논문은 새 창에 열립니다.
- **종료:** 알림 영역에서 종료하면 열린 창도 함께 닫힙니다.
- 밝기·글꼴·단축키 같은 화면 설정은 새 창에서 한 번 다시 골라야 합니다. 논문·번역·노트는 그대로입니다.
- Windows의 WebView2가 없는 PC에서는 전처럼 브라우저로 열립니다. zip판과 맥은 바뀐 것이 없습니다.

### 받을 파일

| 내 컴퓨터 | 파일 | 쓰는 법 |
|---|---|---|
| Windows 10/11 64비트(x64, 권장) | `PaperLens-Setup.exe` | 두 번 클릭해 설치 |
| Windows 10/11 64비트(설치 없이) | `PaperLens-Windows.zip` | 압축을 풀고 `READ_ME_FIRST.txt`를 먼저 읽기 |
| Apple 실리콘 맥 | `PaperLens-Mac.zip` | 압축을 풀고 `READ_ME_FIRST.txt`를 먼저 읽기 (실제 맥에서는 아직 충분히 시험하지 못했습니다) |

### 처음 실행할 때 파란 창(SmartScreen)이 뜨면

아직 코드 서명이 없어 Windows가 모르는 앱이라고 알립니다. 이 페이지에서 받은 파일이면 **추가 정보 → 실행**을 누르세요.

### AI 기능

번역·요약·질문에는 Claude Pro/Max 구독(또는 Claude API 키)이 필요하고, 쓸 때 논문 내용이 Anthropic으로 전송됩니다.

### 받은 파일 확인(SHA-256)

아래에서 나온 값이 `SHA256SUMS.txt`의 값과 같은지 보세요.

- Windows(PowerShell): `Get-FileHash .\PaperLens-Setup.exe`
- 맥(터미널): `shasum -a 256 PaperLens-Mac.zip`
