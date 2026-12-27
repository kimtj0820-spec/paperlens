# paperlens/server/ (주소와 작업)

화면이 부르는 주소(API)를 받고 분석·번역·요약 작업을 돌린다.

## 파일

| 파일 | 맡은 일 |
|---|---|
| `main.py` | FastAPI 앱. 접속 허용 규칙, 압축, 오류 처리, 시작할 때 할 일, 주소 붙이기, 화면 파일 |
| `state.py` | 함께 쓰는 값(`storage`, `jobs`, 잠금)과 서재에서 자료를 찾는 도우미 |
| `common.py` | 출력 언어, 번호 목록 다듬기, 답 스트림 조각, 맥의 https 인증서 |
| `errors.py` | 화면에 보낼 오류(`err`)와 오류를 응답으로 바꾸는 함수 |
| `router.py` | `new_router()`: 받은 JSON의 깨진 글자를 버리는 라우터 |
| `analyze_jobs.py` | 새 분석, 다시 분석, 번역 옮기기 |
| `crops.py` | 원문 PDF에서 그림·표·영역·수식 조각 만들기 |
| `routes/` | 주제마다 파일 하나: `papers`, `folders`, `reading`, `pdf`, `translations`, `summaries`, `ask`, `chats`, `marks`, `suggestions`, `export`, `settings`, `jobs`, `feedback`, `update` |

시작할 때 하는 일: 중단된 분석을 다시 시작하고, 분석 판(`ANALYSIS_VERSION`)이 낮은 논문을 다시 분석한다.
번역이 있는 논문은 번역이 하나도 버려지지 않을 때만 새 결과로 바꾼다([analysis](../analysis/README.md)).

## 보안 (느슨하게 하지 않는다. 로그인이 없다)

- 서버는 `127.0.0.1`에만 묶인다(`config.HOST`). "이 컴퓨터에서만 열린다"는 것이 지금의 보호 장치다.
- `main.py`의 `local_only_guard`가 모든 요청을 거른다.
  - `Host`가 `127.0.0.1:포트`, `localhost:포트`, `[::1]:포트`가 아니면 403. DNS 리바인딩을 막기 위해서다.
  - 이 PC 주소인데 `X-Forwarded-For`·`X-Forwarded-Host`가 있어도 403. `tailscale serve`는 다른 기기가 꾸민 `Host`를 그대로 넘기므로, 없으면 계정 확인을 건너뛸 수 있다.
  - `/api/`의 GET이 아닌 요청은 `X-PaperLens: 1` 헤더가 꼭 있어야 한다(화면 `shared/api.ts`가 붙인다). CSRF를 막기 위해서다.
  - `Origin`도 위 주소만 허용한다. 예외 하나: 크롬 확장(`browser-extension/`, `chrome-extension://…`)의 `POST /api/papers`.
- CSP: `script-src 'self'`(인라인 스크립트 불가), `font-src 'self' data:` 등.
- 아이폰·아이패드: `settings.json`의 `remote`(`host`는 `….ts.net`, `users`는 Tailscale 로그인 이름)가 둘 다 있을 때만,
  `tailscale serve`가 붙이는 `Tailscale-User-Login`이 목록에 있는 요청을 받는다. 설정 API로는 바꿀 수 없다(`load_remote`).
- 다른 기기에서 열 수 있게 하려면 **반드시 따로 접근 제한**이 있어야 한다. 공개 터널이나 포트 열기는 쓰지 않는다.
- 설치판의 `POST /api/system/quit`(끄기)·`claude-setup`(고정된 명령만 새 콘솔로)은 이 PC에서 온 요청만 받는다(`_this_pc_only`: 원격 주소와 `X-Forwarded-For`가 붙은 요청은 403).
  끄기는 `desktop.py`로 켰을 때만 되고(`state.desktop`, 아니면 404) 작업 중이면 409. `demo.ALLOW`에 넣지 않는다.
- 웹 체험판은 별도 모드다: 방문자 쿠키, 열어 둔 주소만, 한도(`paperlens/demo.py`).
  언어는 요청의 `X-PL-Lang`·`X-PL-Out`을 `config.LANGS`와 견주어 `config.load_settings()`에 얹는다. 스레드로 넘길 때는
  `asyncio.to_thread`를 쓴다(`run_in_executor`는 이 값을 넘기지 않아 한국어가 나온다).

## 지킬 규칙

- 새 라우터는 `new_router()`로만 만든다. 아니면 깨진 글자(짝 없는 서로게이트)가 저장·AI 호출을 멈춘다.
- 새 주소 파일(`routes/`)을 만들면 `main.py`의 '주소 붙이기' 목록(`for part in (…)`)에도 넣는다(안 넣으면 404).
  웹 체험판에서도 쓸 주소는 `paperlens/demo.py`의 `ALLOW`에 더한다(없으면 체험판에서 403).
- 먼저 붙인 주소가 먼저 맞는다. `main.py`의 붙이는 차례를 바꾸지 않는다(`/api/folders/order`는 `/{fid}`보다 앞).
- `state.storage`처럼 늘 모듈을 거쳐 읽는다. 시작할 때 채워지고 시험이 바꿔 끼우기 때문이다.
- AI는 `client.ensure_ready(…)`처럼 모듈을 거쳐 부른다. 이름을 복사해 오면 시험의 가짜가 안 먹는다.
- 논문 번호는 `get_paper_or_404`, 폴더 번호는 `_get_folder_or_404`로 확인한다.
- 웹 체험판의 공개 페이지(`/features`, `/en` 등)는 `main.py`의 `PAGES`가 주소와 빌드가 찍은 HTML을 짝짓는다. 끝에 `/`가 붙으면 뗀 주소로 옮긴다.
  목록의 기준은 `frontend/src/welcome/publicPages.ts`다([frontend](../../frontend/README.md)). 설치판에는 이 주소가 없다.
- 화면 파일의 `Content-Type`은 `STATIC_TYPES`가 직접 정한다. 윈도우 레지스트리를 따르면 pdf.js가 거부되는 PC가 있다.
- 휴대폰이 느린 연결로 열므로 글(JS·CSS·JSON)은 gzip, `assets/`는 immutable 캐시다. PDF는 압축하지 않는다.
- `index.html`은 `Cache-Control: no-cache`다. 그래도 화면이 안 바뀌면 Ctrl+F5.

## 시험이 바꿔 끼우는 값

`state.storage`, `analyze_jobs.start_analysis`, `routes.summaries.BATCH_PARALLEL`,
`routes.suggestions.FOLDER_BATCH`·`METHOD_BATCH`, `crops.SAMPLE_PDF`, `main._remote`, `updates.fetch_latest`.

## 고친 뒤

`tests\test_routes.py`는 화면이 부르는 주소마다 되는 길과 틀린 값의 답을 본다. 끝에 주소 목록도 확인하니
새 주소를 만들면 여기에 점검을 더한다. 접속 허용 규칙은 `tests\test_guard_and_export.py`.
