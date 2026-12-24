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
- **레이아웃 분석:** 문단·제목·캡션·각주·참고문헌을 나눠 번역할 곳만 고릅니다(PyMuPDF).

## 설치 (Windows · Apple 실리콘 맥)

1. [Releases](https://github.com/kimtj0820-spec/paperlens/releases/latest)에서 내 컴퓨터에 맞는 zip(`PaperLens-Windows-…zip` 또는 `PaperLens-Mac-…zip`)을 받습니다.
2. 압축을 풉니다.
3. **`start.bat`**(맥은 `start.command`)을 두 번 클릭합니다. 처음 한 번은 Python과 패키지(약 100MB)를 준비하느라 몇 분 걸리고, 필요한 것이 없으면 검은 창이 하나씩 물어봅니다. 끝나면 브라우저에 http://127.0.0.1:8765 가 열립니다.

필요한 것: Windows 10/11 또는 Apple 실리콘(M1 이후) 맥, Python 3.11~3.13(없으면 `start.bat`이 설치를 도움), 인터넷.

**AI 기능(번역·요약·질문)은 각자의 Claude 구독(Pro/Max)으로 동작합니다.** 앱이 내 컴퓨터의 공식 Claude Code를 불러 쓰므로 API 요금이 따로 들지 않고, 사용량은 요금제 한도에서 차감됩니다. 원하면 설정에서 Claude API 키 방식으로 바꿀 수 있습니다. PDF 열기·검색·목차는 AI 없이 쓸 수 있습니다.

처음 쓰는 법은 [MANUAL.md](MANUAL.md)에, 자세한 사용법·외부로 보내는 내용·문제 해결은 [사용 설명서](docs/manual/README.md)에 있습니다(모두 한국어).

## 개인정보

- 앱은 이 컴퓨터(127.0.0.1)에서만 열리고, 논문·번역·대화는 앱 폴더의 `data`에만 저장됩니다.
- AI 기능을 쓸 때만 필요한 논문 내용이 Anthropic(Claude)으로 전송됩니다. 무엇을 보내는지는 [개인정보와 외부 전송](docs/manual/privacy.md)에 모두 적혀 있습니다.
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

- **Install (Windows, Apple silicon Mac):** download the zip from
  [Releases](https://github.com/kimtj0820-spec/paperlens/releases/latest), unzip it, and double-click `start.bat`
  (`start.command` on a Mac). It sets up Python and the packages on first run and opens http://127.0.0.1:8765.
- **AI:** translation, summaries and Q&A run through your own Claude subscription (Pro/Max) via the official Claude Code
  CLI, so there are no separate API charges. A Claude API key mode is also available. Reading, search and the table of
  contents work without AI.
- **Web demo:** `PAPERLENS_MODE=demo` turns on a separate, sandboxed mode for a public server (per-visitor cookies, an
  API allowlist, per-visitor and daily/monthly spending limits, Google Gemini API). See `Dockerfile` and `fly.toml`.
- **Build from source:** `cd frontend && npm ci && npm run build`, then run `start.bat`. Tests: `python tests/test_guard_and_export.py`, `cd frontend && npm test`.
- **Code map:** [ARCHITECTURE.md](ARCHITECTURE.md) and the `README.md` in each folder (in Korean).
- **License:** GNU AGPL v3 (PaperLens builds on PyMuPDF, which is AGPL v3). Third-party notices are in [NOTICE](NOTICE).
  The UI and the manual ([MANUAL.md](MANUAL.md), [docs/manual](docs/manual/README.md)) are in Korean; the UI also has an English mode.
