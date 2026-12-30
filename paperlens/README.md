# paperlens/ (서버)

Python 3.13, FastAPI + SQLite + PyMuPDF. `python -m paperlens`로 켠다. 앱은 `127.0.0.1:8765`에서만 열린다.
`start.bat`(맥은 `start.command`)이 `.venv`를 만들고 켠다. 윈도우 설치판은 `pythonw -m paperlens.desktop`으로 켠다(검은 창 없음, 트레이).

## 파일

| 파일 | 맡은 일 |
|---|---|
| `__main__.py` | 서버를 켜고 앱 창을 연다. 먼저 끊긴 연결의 시끄러운 로그를 감춘다(`quiet_disconnects`) |
| `desktop.py` | 설치판의 시작: 트레이 아이콘, 하나만 켜기(뮤텍스), 끄기(`--quit`), 기록(`paperlens.log`). pystray·Pillow(와 `window.py`의 pywebview)는 설치판에만 있어 여기서만 불러온다 |
| `paths.py` | 앱 폴더, 설치판인지(`INSTALLED`: 앱 폴더의 빈 파일 `installed`), 자료 폴더. 표준 라이브러리만 |
| `config.py` | 경로와 설정(`settings.json`). 모델 이름 기본값은 여기에만 있다 |
| `jobs.py` | 오래 걸리는 작업(분석·번역·요약)의 진행과 취소 |
| `i18n.py` | 서버가 사용자에게 보여 주는 말(ko·en). AI에게 보내는 말은 `ai/prompts.py` |
| `langs.py` | AI 출력 언어, 논문 원문 언어 |
| `segmarks.py` | AI 글의 근거 표시 `[[s12:"…"]]` 읽기와 도중에 끊긴 답의 모양 `cut_answer`(정리·엑셀·대화·다시 분석이 함께 씀). 화면의 `shared/markdown.ts`와 같은 규칙이라 함께 고친다 |
| `secret_store.py` | API 키 보관(윈도우 DPAPI) |
| `claude_setup.py` | 켤 때 Claude Code 설치·로그인 도움. 설치판은 설정의 단추가 새 콘솔로 띄운다 |
| `app_window.py` | 주소 열기(`open_url`): 설치판은 `window.py`, 그 밖은 크롬·엣지에 설치한 앱 창이나 브라우저. 메시지 상자 |
| `window.py` | 설치판의 창(WebView2, pywebview). 창 하나가 프로세스 하나. 못 띄우면 브라우저로 넘긴다 |
| `open_pdf.pyw`, `winassoc.py` | 파일 탐색기에서 'PaperLens로 열기'(윈도우만) |
| `demo.py` | 웹 체험판(`PAPERLENS_MODE=demo`): 방문자, 요청마다의 언어(`config.REQ_LANG`), 한도, 청소 |
| `updates.py` | 새 버전 확인: GitHub 최신 릴리스를 읽어 하루 기억한다. 설치판에서 '업데이트'를 누를 때만 설치 파일을 `data\update\`에 받아 크기·SHA-256을 확인하고 실행한다. 받은 파일은 다음에 켤 때 지운다(`setup.log`는 남김) |
| `feedback.py` | 설치판의 피드백 게시판 중계(paperlens-ai.com으로. 개인 경로·키는 가리고 보낸다), 이미지 종류 확인 |
| `feedback_hub.py` | 피드백 게시판의 저장소(체험판 서버에서만): `feedback.db`와 `feedback/`(이미지), 쓴 사람 구분, 하루 상한, 관리자. 주소 표는 [server](server/README.md)의 '피드백 게시판' |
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
- 설치판은 `config.INSTALLED`로만 가린다. 표시 파일이 없으면 zip판·개발판은 예전과 똑같이 돌아야 한다.
  예외: `app_window.py`는 `open_pdf.pyw`가 이름으로 불러와 자기 `INSTALLED`로 같은 표시 파일을 본다.
  설치판의 파이썬은 embeddable(`._pth`)이라 PYTHONPATH와 스크립트 폴더를 보지 않는다.
- 창(`window.py`)은 설치 폴더의 파일을 쓰는 프로세스다. 끌 때 `desktop.close_windows`가 서버보다 먼저 닫는다(노트 저장을 서버가 받고, 업데이트·제거가 막히지 않게).
- 설치판의 폴더는 업데이트·제거 때 통째로 바뀐다. 쓰는 파일은 모두 `DATA_DIR` 아래에 둔다(설치판은 `%LOCALAPPDATA%\PaperLens\data`).
- `requirements.txt`는 한 글자만 바뀌어도 사용자의 앱이 패키지를 다시 설치한다. 꼭 필요할 때만 고친다.
  `start.bat`·`start.command`가 저장소 맨 위의 이 파일을 견주므로 자리도 옮기지 않는다.

## 옮기면 안 되는 파일

- `open_pdf.pyw`, `paperlens.ico`: 윈도우 '연결 프로그램'에 이 경로가 그대로 등록된다(`winassoc.py`).
  옮기면 파일 탐색기의 'PaperLens로 열기'가 끊긴다.
- `app_window.py`, `paths.py`: `open_pdf.pyw`가 같은 폴더에서 이름으로 불러온다.
- `window.py`: `app_window.py`가 `-m paperlens.window`로 이름을 불러 띄운다.
- `desktop.py`: 설치 파일의 바로 가기·업데이트·제거가 `-m paperlens.desktop`으로 이름을 불러 켠다.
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
