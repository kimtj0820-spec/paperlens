# PaperLens

**논문 PDF를 원문 그대로 보면서 한국어 번역을 나란히 읽고, 요약을 보고, 드래그한 부분을 AI에게 묻는 앱.**
내 컴퓨터에서 돌고, 논문과 기록은 내 컴퓨터의 `data` 폴더에만 저장됩니다.

설치하지 않고 먼저 써 보기: https://paperlens-ai.com (샘플 논문과 내 논문 1편)

[English summary below](#english)

## 할 수 있는 것

- **나란히·겹쳐 읽기:** 원문 PDF 옆에 문단별 번역을 보여 주고, 원문 자리에 번역을 겹쳐 그립니다. 수식·그림·표는 원문 그대로 둡니다.
- **번역본 PDF:** 번역을 원문 PDF의 같은 자리에 놓은 PDF로 내보냅니다.
- **요약과 근거:** 논문 요약의 문장을 누르면 근거가 된 원문 문단으로 갑니다.
- **고른 곳 질문:** 문장·그림·표·수식을 고르거나 영역을 그려서 묻습니다.
- **서재:** 폴더, 형광펜·밑줄·메모·노트, 여러 논문을 함께 넣은 대화, 엑셀·Markdown 내보내기.
- **피드백 게시판:** 앱이나 [웹](https://paperlens-ai.com/feedback)에서 불편한 점과 바라는 기능을 한 줄로 남기고 답변을 봅니다(로그인 없음, [쓰는 법](docs/manual/feedback.md)).
- **레이아웃 분석:** 문단·제목·캡션·각주·참고문헌을 나눠 번역할 곳만 고릅니다(PyMuPDF).

## 설치 (Windows · Apple 실리콘 맥)

**Windows 10/11 64비트(x64, 추천):** [PaperLens-Setup.exe 받기](https://github.com/kimtj0820-spec/paperlens/releases/latest/download/PaperLens-Setup.exe)

1. 받은 파일을 실행합니다. 관리자 권한과 Python 설치는 필요 없습니다.
2. 코드 서명이 아직 없어 'Windows의 PC 보호' 창이 뜰 수 있습니다. **추가 정보 → 실행**을 누릅니다.
3. 설치가 끝나면 PaperLens 창이 열리고, 알림 영역(시계 옆)에 PaperLens 아이콘이 남습니다(열기·데이터 폴더·종료).

**Apple 실리콘(M1 이후) 맥:** [Releases](https://github.com/kimtj0820-spec/paperlens/releases/latest)의 `PaperLens-Mac.zip`을 풀고 `start.command`를 두 번 클릭합니다.

**설치 없이(Windows):** 같은 곳의 `PaperLens-Windows.zip`을 풀고 `start.bat`을 두 번 클릭합니다. zip은 Python 3.11~3.13이 필요하고(없으면 설치를 도움), 처음 한 번은 패키지를 준비하느라 몇 분 걸립니다.

- 받은 파일은 `SHA256SUMS.txt`로 확인할 수 있습니다.
- 업데이트: 새 버전이 나오면 앱이 알려 줍니다. 윈도우 설치판은 **업데이트** 버튼으로 받아 설치하고 다시 켭니다(0.2.4까지는 버튼이 없어 새 설치 파일을 받아 실행). 자료는 남습니다.
- zip에서 설치판으로 바꿀 때 자료는 자동으로 옮겨지지 않습니다. [옮기는 법](docs/manual/install.md#zip으로-쓰던-자료-옮기기)

**AI 기능(번역·요약·질문)은 각자의 Claude 구독(Pro/Max)으로 동작합니다.** 앱이 내 컴퓨터의 공식 Claude Code를 불러 쓰므로 API 요금이 따로 들지 않고, 사용량은 요금제 한도에서 차감됩니다. 원하면 설정에서 Claude API 키 방식으로 바꿀 수 있습니다. PDF 열기·검색·목차는 AI 없이 쓸 수 있습니다.

처음 쓰는 법은 [MANUAL.md](MANUAL.md)에, 자세한 사용법·외부로 보내는 내용·문제 해결은 [사용 설명서](docs/manual/README.md)에 있습니다(모두 한국어).

## 개인정보

- 앱은 이 컴퓨터(127.0.0.1)에서만 열리고, 논문·번역·대화는 `data` 폴더에만 저장됩니다(설치판은 `%LOCALAPPDATA%\PaperLens\data`, 업데이트·제거해도 남음).
- 하루에 한 번쯤 GitHub에 새 버전이 있는지 묻습니다. 접속 IP와 'PaperLens'라는 이름만 가며, 설정에서 끌 수 있습니다.
- AI 기능을 쓸 때만 필요한 논문 내용이 Anthropic(Claude)으로 전송됩니다. 무엇을 보내는지는 [개인정보와 외부 전송](docs/manual/privacy.md)에 모두 적혀 있습니다.
- 피드백 게시판을 열거나 글을 올릴 때만 그 내용이 PaperLens 서버(paperlens-ai.com)로 갑니다. 올린 글은 비공개로 고르지 않으면 누구나 볼 수 있습니다([보내는 것](docs/manual/privacy.md#피드백-게시판)).
- 웹 체험판은 별도 서버에서 돌며, 올린 논문은 올린 사람만 보고 72시간 뒤 지워집니다. 체험판의 AI는 Google Gemini API를 씁니다.

## 소스에서 실행하기 (개발자)

```
git clone https://github.com/kimtj0820-spec/paperlens.git
cd paperlens/frontend
npm ci
npm run build          # 화면을 paperlens/static 에 빌드
cd ..
start.bat              # 맥: ./start.command
```

- 서버: `paperlens/` (Python 3.13, FastAPI + SQLite + PyMuPDF). 화면: `frontend/` (React + TypeScript + Vite + pdf.js).
- 코드 구조와 '어디를 고치나': [ARCHITECTURE.md](ARCHITECTURE.md), 폴더마다 `README.md`.
- 시험: `python tests/test_guard_and_export.py`, `python tests/test_demo.py` (끝에 `ok`), `cd frontend && npm test && npx tsc -b`.

### 웹 체험판 서버 띄우기

`PAPERLENS_MODE=demo`일 때만 켜지는 별도 모드입니다. 방문자를 쿠키로 나누고, 열어 둔 API만 받고, 방문자·IP·하루·월 금액 한도를 겁니다. 이 값이 없으면 설치판은 한 줄도 다르게 돌지 않습니다.
`Dockerfile`(화면을 `VITE_PL_MODE=web`으로 빌드)과 `fly.toml`(Fly.io, 도쿄)을 그대로 쓸 수 있습니다.

| 환경 변수 | 뜻 |
|---|---|
| `GEMINI_API_KEY` | 체험판 AI 키(비밀값: `fly secrets set`으로만 넣기) |
| `GEMINI_MODEL` | Gemini 모델(기본 `gemini-3.5-flash-lite`). 단가표는 `paperlens/config.py`의 `GEMINI_PRICES` |
| `PAPERLENS_PUBLIC_HOSTS` | 받을 주소(예: `paperlens-staging.fly.dev`). 다른 Host는 403 |
| `PAPERLENS_DEMO_DAY_USD`, `PAPERLENS_DEMO_MONTH_USD` | 전체 AI 금액 상한(기본 0.75, 22) |
| `PAPERLENS_DEMO_LIMIT_UPLOAD` · `_TRANSLATE` · `_SUMMARY` · `_ASK` | 방문자 한 명의 한도(기본 1·1·1·5) |

## 개발자 응원하기

PaperLens는 개인 개발자가 만드는 무료 오픈소스입니다. 도움이 되셨다면 [리틀리](https://litt.ly/paperlens)나 [Ko-fi](https://ko-fi.com/paperlens)에서 응원해 주세요. 후원하지 않아도 기능은 같습니다.

## 라이선스

[GNU AGPL v3](LICENSE). PaperLens는 AGPL v3인 PyMuPDF 위에서 만들어졌습니다. 고친 판을 네트워크 서비스로 운영하면 그 서비스 사용자에게 소스를 제공해야 합니다. 글꼴(SIL OFL 1.1), pdf.js(Apache-2.0) 등 다른 구성 요소의 고지는 [NOTICE](NOTICE)에 있습니다.
PaperLens는 Anthropic, Google, Artifex와 관계가 없습니다.

---

<a id="english"></a>
## English

Try it on the web without installing: https://paperlens-ai.com/en

PaperLens is a local web app for reading research papers. It shows the original PDF next to a paragraph-by-paragraph
Korean translation (or draws the translation over the original layout), writes summaries whose sentences link back to
their source paragraphs, and lets you ask an AI about any selected sentence, figure, table, equation or region. Papers,
translations and notes stay in the app's `data` folder on your computer.

- **Install on Windows 10/11 64-bit (x64, recommended):** download
  [PaperLens-Setup.exe](https://github.com/kimtj0820-spec/paperlens/releases/latest/download/PaperLens-Setup.exe) and run it. No admin rights or Python needed.
  The file is not code-signed yet, so if "Windows protected your PC" appears, choose **More info → Run anyway**.
  PaperLens runs from a tray icon (open, data folder, quit).
- **Mac (Apple silicon):** unzip `PaperLens-Mac.zip` from [Releases](https://github.com/kimtj0820-spec/paperlens/releases/latest)
  and double-click `start.command`. **Without installing on Windows:** unzip `PaperLens-Windows.zip` and double-click
  `start.bat` (needs Python 3.11–3.13; it helps you install it).
- **Updates:** the app asks GitHub about once a day whether there is a newer version (only your IP and the name
  "PaperLens" are sent; you can turn it off in Settings). In the Windows installed version, the **Update** button downloads
  the installer, checks it, installs it and reopens the app (up to 0.2.4 there is no button: download and run the installer
  yourself). The zip and Mac versions only notify you. Your data stays. `SHA256SUMS.txt` lets you verify downloads.
- **Moving from the zip version:** data is not moved automatically. Close the old app and the new one. In
  `%LOCALAPPDATA%\PaperLens`, rename the `data` folder if there is one (don't copy over it), then *copy* the whole old
  `data` folder there. Keep the old folder until you have checked the new app.
- **Feedback board:** leave a one-line bug report or feature request from the app or [on the web](https://paperlens-ai.com/en/feedback) (no sign-in).
  Nothing is sent until you open it; posts are public unless you mark them private.
- **AI:** translation, summaries and Q&A run through your own Claude subscription (Pro/Max) via the official Claude Code
  CLI, so there are no separate API charges. A Claude API key mode is also available. Reading, search and the table of
  contents work without AI.
- **Web demo:** `PAPERLENS_MODE=demo` turns on a separate, sandboxed mode for a public server (per-visitor cookies, an
  API allowlist, per-visitor and daily/monthly spending limits, Google Gemini API). See `Dockerfile` and `fly.toml`.
- **Build from source:** `cd frontend && npm ci && npm run build`, then run `start.bat`. Tests: `python tests/test_guard_and_export.py`, `cd frontend && npm test`.
- **Code map:** [ARCHITECTURE.md](ARCHITECTURE.md) and the `README.md` in each folder (in Korean).
- **Support the developer:** PaperLens is free and made by one person. If it helps you, you can chip in at
  [ko-fi.com/paperlens](https://ko-fi.com/paperlens) or [litt.ly/paperlens](https://litt.ly/paperlens) (Korean won). Every feature stays the same either way.
- **License:** GNU AGPL v3 (PaperLens builds on PyMuPDF, which is AGPL v3). Third-party notices are in [NOTICE](NOTICE).
  The UI and the manual ([MANUAL.md](MANUAL.md), [docs/manual](docs/manual/README.md)) are in Korean; the UI also has an English mode.
