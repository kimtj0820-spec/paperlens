# paperlens/server/ (주소와 작업)

화면이 부르는 주소(API)를 받고 분석·번역·요약 작업을 돌린다.

## 파일

| 파일 | 맡은 일 |
|---|---|
| `main.py` | FastAPI 앱. 접속 허용 규칙, 압축, 오류 처리, 시작할 때 할 일, 주소 붙이기, 화면 파일 |
| `state.py` | 함께 쓰는 값(`storage`, `jobs`, 잠금)과 서재에서 자료를 찾는 도우미 |
| `common.py` | 출력 언어, 번호 목록 다듬기, 답 스트림 조각, 맥의 https 인증서 |
| `fetch.py` | 주소로 가져오기(`import-url`)의 내려받기: 주소를 보낼 수 있는 꼴로 바꾸고, 이 PC·내부망으로는 잇지 않는다 |
| `errors.py` | 화면에 보낼 오류(`err`)와 오류를 응답으로 바꾸는 함수 |
| `router.py` | `new_router()`: 받은 JSON의 깨진 글자를 버리는 라우터 |
| `analyze_jobs.py` | 새 분석, 다시 분석, 번역 옮기기 |
| `crops.py` | 원문 PDF에서 그림·표·영역·수식 조각 만들기. 체험판은 논문마다 디스크에 두는 양에 상한이 있다(`_save_if_room`) |
| `routes/` | 주제마다 파일 하나: `papers`, `folders`, `reading`, `pdf`, `translations`, `summaries`, `ask`, `chats`, `marks`, `suggestions`, `export`, `settings`, `jobs`, `feedback`, `update`, `vision` |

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
- 사용자가 준 주소에서 받는 것은 `fetch.get`으로만 한다: 이름을 풀어 나온 주소가 모두 공개 주소일 때만 **그 주소로** 잇고(다시 풀지 않음), 넘겨질 때마다 다시 본다. http·https만.
  `198.18.0.0/15`는 받는다(일부 VPN이 모든 이름을 이 대역의 가짜 주소로 푼다). 그 대역을 내부망에 진짜로 쓰는 곳에서는 그리로도 이어지고,
  이런 VPN에서는 이름이 정말 어디인지 알 수 없다(VPN이 잇는 내부망이면 못 막는다). 프록시를 쓰면 이름을 이 PC에서 풀 수 있을 때만 미리 보고, 퍼센트로 적은 호스트와 네 숫자로 적지 않은 IP는 받지 않는다.
- 다른 기기에서 열 수 있게 하려면 **반드시 따로 접근 제한**이 있어야 한다. 공개 터널이나 포트 열기는 쓰지 않는다.
- 설치판의 `POST /api/system/quit`(끄기)·`claude-setup`(고정된 명령만 새 콘솔로)은 이 PC에서 온 요청만 받는다(`_this_pc_only`: 원격 주소와 `X-Forwarded-For`가 붙은 요청은 403).
  끄기는 `desktop.py`로 켰을 때만 되고(`state.desktop`, 아니면 404) 작업 중이면 409. `demo.ALLOW`에 넣지 않는다.
- 업데이트(`routes/update.py`): `GET /api/update/install`은 진행 상태 `{state, done, total, error}`, `POST`는 받아 설치하기.
  `POST`는 **요청에서 받는 값이 없다**(주소·버전은 서버가 GitHub에서 다시 읽는다). 끄기와 같이 설치판이 아니면 404, 이 PC가 아니면 403,
  작업 중이면 409. 하는 중이면 지금 상태, 정보를 못 읽었거나 새 판이 없으면 409. 둘 다 `demo.ALLOW`에 넣지 않는다.
  받는 주소·넘어가는 곳·크기·SHA-256 확인(`updates.py`)을 느슨하게 하지 않는다.
- 웹 체험판은 별도 모드다: 방문자 쿠키, 열어 둔 주소만, 한도(`paperlens/demo.py`).
  언어는 요청의 `X-PL-Lang`·`X-PL-Out`을 `config.LANGS`와 견주어 `config.load_settings()`에 얹는다. 스레드로 넘길 때는
  `asyncio.to_thread`를 쓴다(`run_in_executor`는 이 값을 넘기지 않아 한국어가 나온다).

## 피드백 게시판 (`routes/feedback.py`)

글은 paperlens-ai.com 한 곳에 있다. 체험판 모드(`config.DEMO`)는 `feedback_hub.py`로 직접 저장하고, 설치판은 같은 주소를 `feedback.relay`가 그리로 중계한다.
**화면은 어느 쪽이든 자기 서버의 같은 주소를 부른다.** 게시판 주소는 `config.FEEDBACK_URL`(시험할 때만 `PAPERLENS_FEEDBACK_URL`).

보내는 것은 다른 API와 같다: GET이 아니면 `X-PaperLens: 1`, 언어는 `X-PL-Lang`(`shared/api.ts`가 붙인다). 관리자는 여기에 `X-Admin-Secret`.
응답은 모두 200, 오류는 `{"error": 화면 언어의 글, "code": …}`. 글 번호는 UUID(아니면 404).

| 주소 | 보내는 것 | 받는 것 | 설치판 |
|---|---|---|---|
| `GET /api/feedback/config` | | `{configured: true, alias, context, adminEnabled}`. 웹은 `alias`가 늘 `""`, `context`는 `{app_version}`뿐 | 직접 답함, `adminEnabled`는 늘 false |
| `PUT /api/feedback/config` | `{alias}`(40자까지) | 위와 같음 | 직접 답함. **웹은 403 `demo_locked`** |
| `GET /api/feedback/context` | `?paper_id&seg_id&feature_type&view_mode&page` | `{autoMeta, excerptCandidate}`(읽기 화면에서 채워 넣을 값) | 직접 답함. **웹은 403 `demo_locked`** |
| `GET /api/feedback/posts` | `?category&status&sort=latest\|upvotes&q&mine=1&limit(50까지)&offset` | `{posts: [글], total}`. 공개 글과 내 비공개 글 | 중계 |
| `GET /api/feedback/posts/{id}` | | `{post: 글, comments: [댓글], private_payload}`. `private_payload`는 쓴 사람·관리자만, 아니면 `null` | 중계 |
| `POST /api/feedback/posts` | 아래 '글 쓰기' | `{post: 글}` | 중계 |
| `POST /api/feedback/posts/{id}/extra` | 아래 '보태기' | `{post: 글}`. 쓴 사람만(관리자도 남의 글은 못 고친다) | 중계 |
| `DELETE /api/feedback/posts/{id}` | | `{ok: true}`. 쓴 사람·관리자. 댓글·공감·이미지도 지워진다 | 중계 |
| `POST /api/feedback/posts/{id}/vote` | | `{voted, upvote_count}`(누를 때마다 뒤집힘) | 중계 |
| `POST /api/feedback/posts/{id}/comments` | `{body(3000자), author_alias?}` | `{comment: 댓글}`. 관리자 키가 있으면 공식 답변(`is_admin: true`) | 중계 |
| `DELETE /api/feedback/comments/{id}` | | `{ok: true}`. 쓴 사람·관리자 | 중계 |
| `POST /api/feedback/attachments` | multipart `file`(PNG·JPEG·WebP, 2MB까지), `width?`, `height?` | `{attachment: 이미지}` | 중계 |
| `GET /api/feedback/attachments/{id}` | | 이미지 바이트. 올린 사람·관리자만 | 중계 |
| `GET /api/feedback/admin` | 관리자 키 | `{ok: true}`. 키가 맞는지 확인하는 길 | 늘 403 `feedback_admin` |
| `PATCH /api/feedback/posts/{id}` | 관리자 키, `{status?, hidden?: bool, training_status?, admin_note?}` | `{post: 글}` | 늘 403 `feedback_admin` |
| `GET /api/feedback/export` | 관리자 키 | 전부(`posts, comments, votes, attachments`). `tools/dev/export_feedback.py`가 쓴다 | 늘 403 `feedback_admin` |

- **글**: `frontend/src/shared/types.ts`의 `FeedbackPost` + `source_channel`(`desktop_app` 앱, `web_portal` 웹, 서버가 정함).
  쓴 사람과 관리자에게는 `app_version, build_id, ai_engine, analysis_version, os_platform, viewport, paper_hash`도,
  관리자에게는 `hidden, training_status, admin_note`도 온다. 관리자 키로 목록을 부르면 숨긴 글과 모든 비공개 글이 함께 온다.
- **댓글**: `{id, author_alias, is_admin, body, created_at, is_mine}`. 공식 답변은 이름이 아니라 `is_admin`으로 가린다(이름은 누구나 적을 수 있다).
- **이미지**: `{path, mime, size, width, height, signed_url}`. `path`는 이미지 번호, `signed_url`은 `/api/feedback/attachments/<번호>`(만료 없음).
  관리자가 남의 이미지를 볼 때는 `<img>`가 헤더를 못 붙이므로 `fetch`로 받아 `blob:` 주소로 보인다.
- **글 쓰기**: `category`(bug·translation_ai·layout·feature)와 `title`(2~150자)은 꼭. 나머지는 `FeedbackPost`의 칸과
  `private_payload: {source_text, model_output, user_correction, context_before, layout_payload, diagnostics, attachments: [올리고 받은 이미지, 3개까지]}`.
  앱은 `paper_id`·`seg_id`를 함께 보내면 버전·모델을 서버가 채운다(이 번호는 밖으로 안 나간다). 올리고 하루 안에 글에 붙이지 않은 이미지는 지워진다(모두 합쳐 `FEEDBACK_LOOSE_MB`를 넘으면 10분 지난 것부터).
  `issue_tags`·`feature_type`·`viewport`는 소문자로 시작하는 영문·숫자·밑줄만 받고 나머지는 버린다(화면이 이 id로 이름표를 찾는다).
- **보태기**: `{description?, feature_type?, issue_tags?, severity?, private_payload?, consent_training?}`. 보낸 칸만 바뀌고 빈 칸은 무시한다(하나도 없으면 400).
  제목·종류·공개 여부는 못 바꾼다. 이미지는 이미 붙은 것까지 3개. 같은 이미지를 다시 보내도 된다(답을 못 받아 다시 보낸 경우).
- 숨긴 글과 남의 비공개 글은 없는 글과 똑같이 404다. 숨긴 글은 쓴 사람에게도 안 보인다(지울 수는 있다).

| 상태 | `code` | 뜻 |
|---|---|---|
| 400 | `feedback_invalid` | 틀린 값(제목이 짧음, 종류 없음, 빈 댓글, 없어진 이미지, 이미지 3개 넘음, 보탤 것 없음, `layout_payload`·`diagnostics`가 20겹보다 깊음 등). `error`를 그대로 보여 준다 |
| 400, 413 | `feedback_image` | 이미지 종류나 크기(413은 본문이 3MB를 넘어 읽다가 멈춘 것) |
| 413 | `feedback_too_large` | `layout_payload`와 `diagnostics`를 합쳐 10만 바이트가 넘거나, 본문 전체가 512KB를 넘음 |
| 403 | `feedback_not_owner` | 남의 글·댓글을 지우거나 남의 글에 보태려 함 |
| 403 | `feedback_admin` | 관리자 키가 없거나 틀림, 관리자 기능 꺼짐, 설치판에서 부름 |
| 404 | `feedback_not_found` | 없거나 볼 수 없음 |
| 429 | `feedback_limit` | 이 사람이나 이 네트워크의 하루 상한. 같은 글의 공감은 한 IP에서 하루 다섯 사람까지(취소는 늘 된다) |
| 429 | `feedback_full` | 게시판 전체의 하루 상한이나 저장 공간이 참(관리자는 막히지 않는다) |
| 429 | `feedback_admin_tries` | 한 IP에서 관리자 키를 하루 10번 넘게 틀림. 맞는 키는 그 뒤에도 받는다 |
| 429 | `feedback_busy` | 설치판만: 게시판 서버의 분당 요청 한도. 잠시 뒤 다시 |
| 502 | `feedback_unreachable` | 설치판만: 게시판 서버에 못 닿음(인터넷 없음) |
| 502 | `feedback_down` | 설치판만: 게시판 서버가 이상한 답을 함(5xx, 막힘, 아직 배포 전) |
| 504 | `feedback_timeout` | 설치판만: 답이 늦음(15초) |
| 429 | `demo_limit` | 웹만: 체험판 공통의 분당 요청 한도(`kind: "rate"`) |

지킬 것:

- 쓴 사람의 번호(설치판 `settings.json`의 `feedback.testerId`, 웹의 방문자 쿠키)는 비공개 글을 여는 열쇠다.
  게시판은 HMAC 값만 저장하고, 어떤 응답에도(설치판의 `config`·`/api/settings`에도) 넣지 않는다. 소금은 `demo_salt`라 이 파일을 잃으면 모두 자기 글을 잃는다.
- 상한은 `config.py`의 `FEEDBACK_*`: 사람·IP·전체, `feedback/` 폴더와 `feedback.db`의 크기. 24시간으로 센다.
- IP: `fly-client-ip`는 바로 앞의 주소라 Cloudflare를 거치면 Cloudflare의 것이다. 그 주소가 Cloudflare 대역일 때만 `cf-connecting-ip`를 믿는다(`demo.client_ip`). IPv6는 /56으로 묶는다.
  체험판 공통의 분당 한도와 논문·AI 횟수(`demo.charge`)도 이것을 소금 친 해시(`demo.ip_key`)로 센다.
- 본문 크기는 `demo.BodyLimit`이 받은 바이트로 센다(길이를 안 적은 chunked도). `local_only_guard`의 안쪽에 두고, 본문을 미리 읽는 미들웨어를 그 앞에 넣지 않는다.
- 관리자 키는 게시판 서버의 환경 변수 `PAPERLENS_FEEDBACK_ADMIN`(16자 이상, 짧거나 없으면 꺼짐)으로만. `fly secrets set`으로 넣고 저장소·로그에 적지 않는다.
- 중계는 `User-Agent: PaperLens/<버전>`과 게시판 주소의 `Origin`을 꼭 붙인다(없으면 Cloudflare와 `demo.check`가 막는다). 옮김(3xx)은 따라가지 않는다.

## Vision LLM 모드 (`routes/vision.py`, 약속은 `docs/private/vision-mode.md`)

`vision` 작업은 쪽을 읽어 `vision.json`에 저장하고, 분석 작업을 시켜 기다린 뒤(`asyncio.shield`), 번역 작업을 켠다.
`analyze_for`를 부르는 곳은 모두 `storage.restored_pages(pid)`를 함께 넘긴다(빠뜨리면 되살린 글이 말없이 사라진다).
새로 읽은 쪽(`pending`)을 처음 넣는 분석에서는 원문이 달라진 문단에 옮겨 담는 번역을 '이전 번역'으로 둔다(`_keep_as_previous`, 글자만 바꿔 끼우면 깨진 글의 찌꺼기가 남는다).

| `vision`이 도는 동안 | 어떻게 |
|---|---|
| 번역·요약·질문 시작, 다시 분석, 거절(`decline`) | 409 `vision.running` |
| `vision` 다시 누름 | 도는 작업을 돌려준다 |
| 한꺼번에 요약·번역 | 그 논문은 `vision`이 끝나기를 기다린다. 아직 안 고른(`ask`) 논문은 `result.skipped`에 까닭과 함께 |
| 여러 논문 대화의 질문 | 받는다. 끝의 분석이 답이 끝나기를 기다린다 |
| 켤 때의 자동 갱신(`layout`) | 함께 돈다. `vision`이 분석을 시작하며 그만두게 한다 |
| 논문 지우기, 자료 모두 지우기 | 작업을 멈추고 지운다 |
| 끄기, 업데이트 설치 | 작업 중이라 409 |

반대로 `vision`은 분석 중(409 `paper.analyzing`)이거나 `ai_busy`(409 `vision.ai_busy`)면 시작하지 않는다.
`ai_busy`에 `vision`을 넣지 않는다: 그 작업이 기다리는 분석이 `ai_busy`를 기다려 서로 멈춘다.
모양이 틀린 `vision.json`은 깨진 것으로 다루고(`vision.broken`), 내 모델 파일이 없으면 아직 안 읽은 논문(`ask`·`few`)에는 Vision 칸을 주지 않는다.

## 지킬 규칙

- 새 라우터는 `new_router()`로만 만든다. 아니면 깨진 글자(짝 없는 서로게이트)가 저장·AI 호출을 멈춘다.
- 새 주소 파일(`routes/`)을 만들면 `main.py`의 '주소 붙이기' 목록(`for part in (…)`)에도 넣는다(안 넣으면 404).
  웹 체험판에서도 쓸 주소는 `paperlens/demo.py`의 `ALLOW`에 더한다(없으면 체험판에서 403).
- 먼저 붙인 주소가 먼저 맞는다. `main.py`의 붙이는 차례를 바꾸지 않는다(`/api/folders/order`는 `/{fid}`보다 앞).
- `state.storage`처럼 늘 모듈을 거쳐 읽는다. 시작할 때 채워지고 시험이 바꿔 끼우기 때문이다.
- AI는 `client.ensure_ready(…)`처럼 모듈을 거쳐 부른다. 이름을 복사해 오면 시험의 가짜가 안 먹는다.
- 문단 번호에 붙는 글(번역·요약·질문의 답)과 문단 번호를 바꾸는 분석은 함께 돌리지 않는다. AI 작업을 시작하는 길은 `state.structure_for_ai_or_409`로
  분석 결과를 받고 **작업을 시작할 때까지 `await`를 두지 않는다**(횟수 세기 `demo.charge`도 그 뒤에). 작업(`jobs`)이 아닌 스트림은 `state.AnswerStream`으로 돌려준다.
  스트림을 만드는 함수는 연결이 끊기면 `yield` 자리에서 `GeneratorExit`를, `await` 자리에서 `CancelledError`를 받는다. 둘 다 잡아 받은 글을 저장하고 다시 올린다(그 뒤 `yield`·`await` 금지).
  분석은 저장하기 직전에 `state.ai_busy`가 풀리기를 기다리고, 그 뒤로 번호 옮기기까지 `await`가 없다. 켤 때의 자동 갱신(`layout`)은 막지 않고, 그때 AI가 돌면 번호를 안 바꾼다.
- 분석이 어디에서 멈추거나 틀려도 `analyze_jobs._give_up`을 거친다: 전의 분석 결과가 있으면 `ready`, 처음 분석이면 `error`. 앱을 끄는 중이면 `analyzing`으로 남겨 다음에 켤 때 이어 한다.
  취소되어도 분석 스레드가 PDF를 놓을 때까지 잠금을 쥔다(`_in_thread`). 새 분석 결과와 번호 옮기기는 `_save`로 함께 저장한다(하나가 안 되면 둘 다 그대로).
- 번역·요약 작업은 출력 언어(`Job.lang`)마다 따로다. 새 언어로 시작하면 옛 언어의 것은 그만둔다(`state.cancel_other_langs`, 한 것은 남음). 논문 한 편의 `jobs`와 번역·요약의 `job`에는
  지금 출력 언어의 것만 넣는다: 화면은 도는 것이 있으면 시작 단추를 감춘다. 서재 목록(`GET /api/papers`)의 `jobs`에는 모두 넣는다(앱을 다시 켤 때 이것을 본다).
- 작업을 그만두게 하고 자료를 지울 때는 `await state.jobs.stop(pid, kind)`로 끝나기를 기다린다(지운 뒤에 다시 저장하지 않게).
- 논문 번호는 `get_paper_or_404`, 폴더 번호는 `_get_folder_or_404`로 확인한다.
- 웹 체험판의 공개 페이지(`/features`, `/en` 등)는 `main.py`의 `PAGES`가 주소와 빌드가 찍은 HTML을 짝짓는다. 끝에 `/`가 붙으면 뗀 주소로 옮긴다.
  목록의 기준은 `frontend/src/welcome/publicPages.ts`다([frontend](../../frontend/README.md)). 설치판에는 이 주소가 없다.
  목록에 없는 화면 주소를 브라우저로 열면 상태 404로 첫 화면(`index.html`)을 보인다(`_WebScreen`). `/api/`와 이름에 점이 있는 파일의 404는 JSON 그대로다.
- 화면 파일의 `Content-Type`은 `STATIC_TYPES`가 직접 정한다. 윈도우 레지스트리를 따르면 pdf.js가 거부되는 PC가 있다.
- 휴대폰이 느린 연결로 열므로 글(JS·CSS·JSON)은 gzip, `assets/`는 immutable 캐시다. PDF는 압축하지 않는다.
- `index.html`은 `Cache-Control: no-cache`다. 그래도 화면이 안 바뀌면 Ctrl+F5.

## 시험이 바꿔 끼우는 값

`state.storage`, `analyze_jobs.start_analysis`, `routes.summaries.BATCH_PARALLEL`,
`routes.suggestions.FOLDER_BATCH`·`METHOD_BATCH`, `ai.vision.PARALLEL`·`BUSY_WAIT`, `analysis.layout_model.detect`, `crops.SAMPLE_PDF`, `main._remote`, `updates.fetch_latest`·`open_download`·`subprocess`·`shutil`.

## 고친 뒤

`tests\test_routes.py`는 화면이 부르는 주소마다 되는 길과 틀린 값의 답을 본다. 끝에 주소 목록도 확인하니
새 주소를 만들면 여기에 점검을 더한다. 접속 허용 규칙은 `tests\test_guard_and_export.py`.
