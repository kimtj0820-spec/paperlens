# 설치와 실행

## 설치 파일로 설치하기 (Windows, 추천)

- Windows 10/11 64비트(x64. ARM PC는 안 됨). 관리자 권한과 Python 설치는 필요 없습니다.

1. [PaperLens-Setup.exe](https://github.com/kimtj0820-spec/paperlens/releases/latest/download/PaperLens-Setup.exe)를 받아 두 번 클릭합니다.
2. 'Windows의 PC 보호' 창이 뜨면 **추가 정보 → 실행**을 누릅니다(아직 코드 서명이 없어서 뜹니다).
   - 받은 파일을 확인하려면 PowerShell에서 `Get-FileHash .\PaperLens-Setup.exe` 값을
     [Releases](https://github.com/kimtj0820-spec/paperlens/releases/latest)의 `SHA256SUMS.txt`와 견줍니다.
3. 마지막 화면에서 **PaperLens 켜기**를 두면 브라우저에 **http://127.0.0.1:8765** 가 열립니다.
   **Claude Code 설치·로그인 준비**를 두면 따로 창이 열려 차례로 도와줍니다([AI 연결](ai-connection.md)).

- 다시 켤 때는 시작 메뉴의 **PaperLens**(설치할 때 고르면 바탕 화면 바로 가기도)를 씁니다.
- 검은 창 없이 작업 표시줄 알림 영역(시계 옆, 숨어 있으면 `^`)에 아이콘이 남습니다.
  오른쪽 클릭 메뉴: **PaperLens 열기 · 데이터 폴더 열기 · 종료**. 브라우저 탭을 닫아도 앱은 켜져 있습니다.

| 무엇 | 위치 |
|---|---|
| 프로그램 | `%LOCALAPPDATA%\Programs\PaperLens` |
| 자료(논문·번역·대화·설정) | `%LOCALAPPDATA%\PaperLens\data` |

### 업데이트

- 앱이 하루에 한 번쯤 GitHub에 최신 버전을 물어, 새 버전이 있으면 서재 위에 알려 줍니다.
- **설치 파일 받기**로 받아 직접 실행하면 덮어 설치됩니다. 자료는 그대로입니다.
  번역 같은 작업이 돌고 있으면 끝난 뒤에 하세요(설치가 멈춥니다).
- 끄거나 바로 확인하려면 설정 → **데이터·개인정보** → **업데이트**(자동 확인, **지금 확인**).

### 제거

- Windows 설정 → 앱 → 설치된 앱 → **PaperLens** → 제거.
- 자료 폴더는 남습니다. 자료까지 없애려면 `%LOCALAPPDATA%\PaperLens` 폴더를 직접 지웁니다(되돌릴 수 없음).

### zip으로 쓰던 자료 옮기기

자료는 자동으로 옮겨지지 않습니다.

1. 옛 앱(검은 창)을 **먼저 닫습니다**. 켜져 있으면 같은 번호(8765)를 써서, 설치판 대신 zip판 창이 열립니다.
2. 새 앱도 끕니다(알림 영역 아이콘 → **종료**).
3. 파일 탐색기 주소 칸에 `%LOCALAPPDATA%\PaperLens`를 넣어 엽니다. 안에 `data` 폴더가 있으면 이름을 `data-before`로 바꿉니다.
   - 두 자료는 합쳐지지 않습니다. 새 앱에 넣은 논문이 있으면 옮긴 뒤 다시 넣어야 합니다.
   - `data` 위에 덮어 복사하지 마세요. 두 자료의 파일이 섞여 망가질 수 있습니다.
4. 옛 PaperLens 폴더의 `data` 폴더를 통째로 그 자리에 **복사**합니다(옮기지 말고 복사).
5. 새 앱에서 논문·번역이 보이는지 확인하기 전에는 옛 폴더를 지우지 마세요.

- '파일 탐색기에서 PDF 열기'를 옛 폴더에서 연결해 두었으면 설정에서 **다시 연결하기**를 누릅니다.
- 크롬 확장을 옛 폴더에서 불러왔으면 [새 위치에서 다시 불러옵니다](chrome-extension.md).

## zip·소스로 실행하기 (Windows, 설치 없이)

1. [Releases](https://github.com/kimtj0820-spec/paperlens/releases/latest)의 `PaperLens-Windows.zip`을 풀고
   PaperLens 폴더의 **`start.bat`** 을 더블클릭합니다.
2. 처음 한 번은 Python 환경을 만들고 패키지(약 100MB)를 설치하느라 1~5분 걸립니다.
   필요한 것이 없으면 검은 창이 차례로 묻습니다(Enter = 예):
   - Python 3.11~3.13이 없으면: python.org에서 3.13.17을 받아 이 사용자에게만 설치할지.
     받은 파일은 python.org에 공개된 SHA-256과 맞는지 확인한 뒤 실행합니다.
   - Claude Code가 없으면: 공식 명령으로 설치할지.
   - 로그인이 안 되어 있으면: 로그인할지([AI 연결](ai-connection.md)).
   - 이미 되어 있으면 묻지 않습니다. PDF 열기로 켤 때는 묻지 않습니다.
3. 준비가 끝나면 브라우저가 자동으로 **http://127.0.0.1:8765** 를 엽니다.
4. 끝낼 때는 검은 창(명령 창)을 닫습니다. 다시 쓸 때는 `start.bat` 을 다시 실행합니다.

- 자료는 PaperLens 폴더의 `data`에 저장됩니다.
- 필요한 것: Python 3.11~3.13(3.14 이상은 아직 안 됨. 없으면 `start.bat`이 설치를 돕습니다), 인터넷.
  - 직접 설치하려면 https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe 를 받아
    'Add python.exe to PATH'를 체크한 뒤 'Install Now'를 누릅니다.

## 앱 창으로 쓰기(선택)

- 평소 쓰는 크롬(또는 엣지)에서 http://127.0.0.1:8765 를 엽니다.
- 주소창 오른쪽의 **앱 설치** 단추를 누르면 탭 없는 PaperLens 창이 생깁니다.
- 그 뒤로는 PaperLens를 켤 때와 [PDF 열기](library-add.md)('파일 탐색기에서 열기')도 브라우저 탭 대신 이 앱 창으로 열립니다.
- 앱 창도 PaperLens가 켜져 있어야(트레이 아이콘이나 검은 창) 열립니다. 논문·번역은 탭과 똑같이 보입니다.
- 앱을 지우면 다시 탭으로 열립니다.

## 맥에서 실행하기

- 맥은 zip(`PaperLens-Mac.zip`)뿐입니다.
- 애플 실리콘(M1 이후) 맥만 됩니다(PDF를 읽는 부품 PyMuPDF가 인텔 맥용으로는 나오지 않음).
- 폴더의 **`start.command`** 를 두 번 클릭하면 터미널 창에서 위 'zip·소스로 실행하기' 1~4와 같은 일을 합니다.
  - 파이썬이 없으면 python.org의 `python-3.13.17-macos11.pkg`를 받아 SHA-256을 확인한 뒤 설치 창을 엽니다.
- 처음에 'Apple이 악성 코드를 확인할 수 없음' 창이 뜨면:
  - '완료'를 누르고 시스템 설정 → 개인정보 보호 및 보안 → **그래도 열기**를 누릅니다.
  - 또는 터미널에 `bash ` 를 치고 `start.command` 파일을 끌어다 놓은 뒤 Enter.
- 끝낼 때는 터미널 창을 닫습니다.
- 맥에서는 '파일 탐색기에서 열기'([논문 추가](library-add.md))가 없고, 브라우저 탭으로 열립니다.
