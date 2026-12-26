# paperlens/ (서버)

Python 3.13, FastAPI + SQLite + PyMuPDF. `python -m paperlens`로 켠다. 앱은 `127.0.0.1:8765`에서만 열린다.
`start.bat`(맥은 `start.command`)이 `.venv`를 만들고 켠다.

## 파일

| 파일 | 맡은 일 |
|---|---|
| `__main__.py` | 서버를 켜고 앱 창을 연다. 먼저 끊긴 연결의 시끄러운 로그를 감춘다(`quiet_disconnects`) |
| `config.py` | 경로와 설정(`settings.json`). 모델 이름 기본값은 여기에만 있다 |
| `jobs.py` | 오래 걸리는 작업(분석·번역·요약)의 진행과 취소 |
| `i18n.py` | 서버가 사용자에게 보여 주는 말(ko·en). AI에게 보내는 말은 `ai/prompts.py` |
| `langs.py` | AI 출력 언어, 논문 원문 언어 |
| `segmarks.py` | AI 글의 근거 표시 `[[s12:"…"]]` 읽기(정리·엑셀·대화·다시 분석이 함께 씀). 화면의 `shared/markdown.ts`와 같은 규칙이라 함께 고친다 |
| `secret_store.py` | API 키 보관(윈도우 DPAPI) |
| `claude_setup.py` | 켤 때 Claude Code 설치·로그인 도움 |
| `app_window.py` | 설치한 앱 창(크롬·엣지)으로 열기 |
| `open_pdf.pyw`, `winassoc.py` | 파일 탐색기에서 'PaperLens로 열기'(윈도우만) |
| `demo.py` | 웹 체험판(`PAPERLENS_MODE=demo`): 방문자, 요청마다의 언어(`config.REQ_LANG`), 한도, 청소 |
| `feedback.py` | 피드백 게시판 중계(개인 경로·키는 가리고 보낸다) |
| `static.zip` | 빌드한 화면. 켤 때 바뀐 경우에만 `static/`으로 푼다 |
| `models/layout.json` | 레이아웃 모델 판 목록과 sha256. `.onnx` 파일은 git 밖 |
| `fonts/` | 겹쳐 보기와 번역본 PDF가 쓰는 글꼴 |

하위 폴더: [server](server/README.md), [ai](ai/README.md), [analysis](analysis/README.md),
[library](library/README.md), [export](export/README.md). 전체 그림은 [ARCHITECTURE.md](../ARCHITECTURE.md).

## 지킬 규칙

- **AI는 기본이 Claude 구독(Claude Code 헤드리스)이다.** API 키 방식은 사용자가 설정에서 고를 때만 쓴다. 기본을 바꾸지 않는다.
- **`data/`는 사용자의 실제 자료다.** 코드를 시험할 때는 `PAPERLENS_DATA_DIR`로 복사본을 쓴다.
- 모델 이름은 코드 곳곳에 적지 않고 `settings`에서 읽는다(일부러 고정한 곳은 `ai/pairs.py`의 `PAIR_MODELS`).
- 체험판이 아니면 `HOST`를 바깥에 열 수 없다(`config.py`가 막는다). 로그인이 없는 앱이기 때문이다.
- 설정 칸을 더할 때는 `config.py`의 `DEFAULT_SETTINGS`와 `save_settings`의 검증에 더한다. 화면에서 바꾸는 값이면
  `server/routes/settings.py` `put_settings`의 `allowed` 목록에도 더한다(빠뜨리면 새 설정이 말없이 버려진다).
  화면 쪽은 `frontend/src/shared/types.ts`의 `Settings`, `frontend/src/settings/ctx.ts`의 `Patch`.
- 화면에 새로 보이는 말은 `i18n.py`의 ko와 en에 같은 키와 `{자리}`로 넣는다(시험이 확인한다).
- `requirements.txt`는 한 글자만 바뀌어도 사용자의 앱이 패키지를 다시 설치한다. 꼭 필요할 때만 고친다.
  `start.bat`·`start.command`가 저장소 맨 위의 이 파일을 견주므로 자리도 옮기지 않는다.

## 옮기면 안 되는 파일

- `open_pdf.pyw`, `paperlens.ico`: 윈도우 '연결 프로그램'에 이 경로가 그대로 등록된다(`winassoc.py`).
  옮기면 파일 탐색기의 'PaperLens로 열기'가 끊긴다.
- `app_window.py`: `open_pdf.pyw`가 같은 폴더에서 `import app_window`로 불러온다.
- `claude_setup.py`: `start.bat`·`start.command`가 `-m paperlens.claude_setup`으로 이름을 불러 켠다.
- `models/`: git 밖의 모델 파일(`.onnx`)을 놓는 자리다. 옮기면 이미 놓아 둔 파일을 못 찾는다.
- `fonts/`: 번역본 PDF를 만들 때 읽는다(`export/pdf_export.py`의 `FONTS_DIR`).
- `static.zip`: 켤 때 풀고(`__main__.py`), 배포 도구도 이 자리에 만든다.

## 고친 뒤

```
.venv\Scripts\python.exe tests\test_guard_and_export.py
.venv\Scripts\python.exe tests\test_routes.py
```

시험 서버는 저장소 폴더에서 `python -m paperlens`로 켜지 않는다. 켤 때 `static.zip`을 풀어 실제 앱의 화면 파일을 덮는다.
`tools\dev\test_server.py`를 쓴다([tools](../tools/README.md)).
