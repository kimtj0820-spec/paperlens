# PaperLens 구조 안내

PaperLens는 내 컴퓨터에서 도는 논문 PDF 읽기·번역·분석 웹앱이다. 서버는 파이썬(FastAPI + SQLite + PyMuPDF),
화면은 React + TypeScript + Vite + pdf.js다. `start.bat`이 `python -m paperlens`로 서버를 켜고(윈도우 설치판은 `paperlens/desktop.py`가 검은 창 없이 트레이로, 화면은 `paperlens/window.py`의 WebView2 창으로),
브라우저에서 http://127.0.0.1:8765 를 연다. 이 문서는 어디에 무엇이 있는지만 알려 준다.
고치는 규칙은 각 폴더의 `README.md`에 있다.

## 전체 짜임

```mermaid
flowchart LR
  ext["크롬 확장<br/>browser-extension"] -->|PDF 올리기| server
  ui["화면<br/>frontend"] <-->|"/api (JSON, 스트림)"| server["서버<br/>paperlens/server"]
  server --> analysis["PDF 분석기<br/>paperlens/analysis"]
  server --> ai["AI<br/>paperlens/ai"]
  server --> library["서재 자료<br/>paperlens/library"]
  server --> export["내보내기<br/>paperlens/export"]
  ai --> claude["Claude Code<br/>(사용자의 구독)"]
  library --> data[("data 폴더<br/>DB·PDF·분석 결과")]
```

## PDF에서 화면까지

```mermaid
flowchart TD
  pdf["original.pdf"] --> an["분석: 상자 종류·읽는 순서·문단<br/>analysis/analyze.py"]
  an --> st["structure.json<br/>(blocks, segments)"]
  st --> tr["번역: 문단 번호에 붙는다<br/>ai/translation.py"]
  tr --> db[("paperlens.db")]
  st --> view["읽기 화면<br/>frontend/src/reader"]
  db --> view
  pdf --> view
  view --> ov["겹쳐 보기: 원문 자리에 번역<br/>reader/pdf/overlay.ts"]
  ov --> out["번역본 PDF<br/>export/pdf_export.py"]
  an -->|"분석 판이 오르면"| mig["번역 옮기기<br/>analysis/migrate.py"]
  mig --> db
```

## 서버 폴더끼리 부르는 방향

화살표는 '이 쪽이 저 쪽을 불러온다'는 뜻이다. 폴더끼리는 거꾸로 부르지 않는다.

```mermaid
flowchart TD
  main["__main__.py, desktop.py<br/>(시작)"] --> server["server<br/>(주소와 작업)"]
  server --> ai & analysis & library & export
  server --> fb["feedback.py, feedback_hub.py<br/>(피드백 게시판)"]
  fb --> ai & analysis
  setup["claude_setup.py<br/>(Claude Code 준비)"] --> ai
  ai -->|migrate만| analysis
  main & server & ai & library & export & fb & setup --> top["공통 파일 paperlens/*.py<br/>config·i18n·langs·jobs·demo 등"]
```

- `analysis`는 자기 폴더 밖의 코드를 불러오지 않는다. `ai`가 `analysis`에서 쓰는 것은 `migrate`의 정규식뿐이다.
- 공통 파일 가운데 폴더를 부르는 예외: `feedback.py`는 `ai`(`client`, `prompts`)와 `analysis`(`analyze`, `common`)를,
  `claude_setup.py`는 `ai.cc_engine`을 부른다. `__main__.py`는 `server`를 부른다.

## 폴더 안내

| 폴더 | 맡은 일 |
|---|---|
| [paperlens/](paperlens/README.md) | 서버 전체. 시작 파일, 설정, 작업, 언어, 체험판 |
| [paperlens/server/](paperlens/server/README.md) | 주소(API), 접속 허용 규칙, 분석 작업 |
| [paperlens/ai/](paperlens/ai/README.md) | 번역·요약·질문, AI 연결 |
| [paperlens/analysis/](paperlens/analysis/README.md) | PDF를 문단 구조로 |
| [paperlens/library/](paperlens/library/README.md) | DB, 키워드, 학술지 이름, 여러 논문 대화 자료 |
| [paperlens/export/](paperlens/export/README.md) | 번역본 PDF, 엑셀, 마크다운 |
| [frontend/](frontend/README.md) | 화면 빌드와 폴더 안내 |
| [frontend/src/reader/](frontend/src/reader/README.md) | 읽기 화면 |
| [frontend/src/library/](frontend/src/library/README.md) | 서재 화면 |
| [frontend/src/chats/](frontend/src/chats/README.md) | 여러 논문 대화 화면 |
| [frontend/src/settings/](frontend/src/settings/README.md) | 설정 창 |
| [frontend/src/feedback/](frontend/src/feedback/README.md) | 피드백 게시판 |
| [tools/](tools/README.md) | 개발 도구, 배포 도구 |
| [tests/](tests/README.md) | 서버 쪽 시험 |
| [browser-extension/](browser-extension/README.md) | 크롬 확장 'PaperLens로 열기' |
| [docs/manual/](docs/manual/README.md) | 사용자용 설명서(기능을 바꾸면 함께 고침) |

그 밖에 `paperlens/models/`(레이아웃 모델 설정 `layout.json`, `.onnx` 파일은 git 밖), `paperlens/fonts/`(앱 글꼴), `data/`(사용자의 논문과 기록, git 밖)가 있다.

## 무엇을 고치려면 어디를 보나

| 고치려는 것 | 먼저 볼 곳 |
|---|---|
| 새 주소(API) | `paperlens/server/routes/`, [server](paperlens/server/README.md) |
| 접속 허용·보안 | `paperlens/server/main.py`의 `local_only_guard` |
| 문단이 잘못 나뉨, 그림·표·수식 분석 | [analysis](paperlens/analysis/README.md) |
| 스캔·깨진 PDF(Vision 모드) | `analysis/quality.py`·`restore.py`, `ai/vision.py`, `server/routes/vision.py`, `reader/VisionNotice.tsx`·`vision.ts` |
| 번역 말투·용어·흠 검사 | `ai/prompts.py`, `ai/translation.py`, `ai/flaws.py` |
| DB 칸·표 | `library/storage.py`, [library](paperlens/library/README.md) |
| 겹쳐 보기 글자 크기·줄 | `reader/pdf/overlay.ts`, [reader/pdf](frontend/src/reader/pdf/README.md) |
| Fig./Eq. 링크와 미리보기 | `reader/xref.ts`, `reader/linkpreview.ts` |
| 형광펜·메모·노트 | [reader/marks](frontend/src/reader/marks/README.md), `server/routes/marks.py` |
| 화면 글자(한/영) | `frontend/src/i18n/`, `paperlens/i18n.py` |
| 색·모양 | `frontend/src/styles/`(`index.css`의 차례를 지킨다) |
| 앱 켜기·창·파일 연결 | `__main__.py`, `app_window.py`, `open_pdf.pyw`, `winassoc.py` |
| 윈도우 설치 파일 | `tools/installer/`, `paperlens/desktop.py`, `paths.py` |
| 피드백 게시판 | [feedback](frontend/src/feedback/README.md), `server/routes/feedback.py`, `feedback.py`(중계), `feedback_hub.py`(저장) |
| 새 버전 알림·업데이트 | `paperlens/updates.py`, `server/routes/update.py`, `library/ShelfNotices.tsx`, `library/UpdateInstall.tsx`, `settings/DataTab.tsx`, `tools/installer/paperlens.iss` |
| 배포 zip, 공개 저장소 | `tools/make_release.py`, `tools/publish.py` |
