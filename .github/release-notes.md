논문 PDF를 원문 그대로 보면서 번역을 읽고, 요약을 보고, AI에게 묻는 앱입니다.

### 0.2.2에서 바뀐 것

- **개발자 응원하기:** 서재 왼쪽 아래와 설정의 **자료** 탭에 후원 페이지를 여는 단추가 생겼습니다. 후원하지 않아도 기능은 같습니다.
- 며칠 쓴 뒤 서재에 후원 안내가 뜹니다. 닫거나 후원 페이지를 열면 그 브라우저에서는 다시 뜨지 않습니다.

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
