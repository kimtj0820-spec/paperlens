# paperlens/ai/ (번역·요약·질문)

## 파일

| 파일 | 맡은 일 |
|---|---|
| `client.py` | 어느 AI를 쓰는지(구독·API 키·체험판), 준비 확인, 오류 문구, 사용량, 모델 목록 |
| `cc_engine.py` | Claude Code CLI를 헤드리스(`claude -p`)로 부른다. 기본 엔진 |
| `gemini.py` | 웹 체험판의 Gemini API. `run`·`stream`이 `cc_engine`과 같은 모양 |
| `api_stream.py` | API 키 방식의 스트리밍과 인용 |
| `prompts.py` | AI 지시문 전부. 판(`PROMPT_VERSION`)이 바뀌면 캐시 열쇠도 바뀐다 |
| `texts.py` | 수식 표기, 문단 번호가 붙은 문서 만들기, 근거 표시, 화면에 보일 번역 |
| `translation.py` | 문단 묶음 번역, 용어 목록, 흠 있는 문단 다시 하기 |
| `flaws.py` | 번역 흠 검사(한자·영어 남음, 메모 섞임, 옆 문단으로 밀림) |
| `summary.py` | 요약(근거 인용) |
| `questions.py` | 고른 글·영역에 대한 질문, 쉽게 설명, 선택 번역, 이어지는 대화 |
| `multi_chat.py` | 여러 논문 대화 |
| `suggest.py` | 폴더 제안, 핵심 방법 이름·키워드·저자 |
| `pairs.py` | 원문에 칠한 글과 뜻이 같은 번역 글 찾기(형광펜 짝) |
| `vision.py` | 스캔·글꼴 깨진 쪽의 조각 그림을 번호대로 읽기(Vision LLM 모드, 늘 구독). 빠지거나 의심스러운 조각만 다시 |

불러오는 차례: `cc_engine`·`gemini`·`prompts` → `client`·`texts`·`flaws` → `api_stream`·`translation`
→ `summary`·`questions`·`multi_chat`·`suggest`·`pairs`·`vision`. 아래 쪽이 위 쪽을 부른다.

## 지킬 규칙

- **늘 맡은 파일을 거쳐 부른다**(`client.ensure_ready`, `translation.translate_batch`). `from .client import ensure_ready`처럼
  이름을 복사하면 시험의 가짜가 조용히 안 먹는다. 바꿔 끼우는 값: `client.ensure_ready`·`get_client`,
  `translation.run_translation`·`translate_batch`, `summary.run_summary`, `questions.stream_ask`,
  `cc_engine.run`·`stream`·`require_ready`·`status`, `gemini.run`·`stream`·`_client`.
- async 안에서 `client.ensure_ready`·`ensure_subscription`·`cc_engine.require_ready`·`status`는 `await asyncio.to_thread(…)`로 부른다
  (60초마다 claude를 두 번 실행해 그동안 앱 전체가 멈춘다. `test_routes.py`가 이벤트 루프에서 부른 곳을 잡는다).
- 번역 중의 DB 저장은 `await jobs.in_thread(…)`로 한다. 취소되어도 저장하던 스레드가 끝난 뒤에 작업이 끝나므로 지우기·분석과의 차례가 지켜진다.
  `on_seg`는 `await`로 부르는 함수다.
- `ai/__init__.py`에서 아무것도 불러오지 않는다. 켜기 직전에 `claude_setup.py`가 `cc_engine`만 가볍게 쓴다.
- `analysis`에서는 `migrate`의 정규식만 불러온다. `analysis`는 `ai`를 불러오지 않는다.
- Claude Code는 도구를 끄고(`--tools ""`) 설정·플러그인·훅을 불러오지 않는 모드(`--safe-mode`)로 부른다. 글만 주고받는다.
- claude는 `cc_engine._popen`으로만 켜고 `_end`로 끝낸다. npm 설치(`claude.cmd`)는 cmd.exe 아래에서 node가 돌아 `proc.kill()`만으로는 남는다(윈도우는 job object, 맥은 프로세스 그룹).
  명령줄에는 모델 이름·effort·경로만 싣고 논문 글과 질문은 표준 입력과 파일로 보낸다. cmd.exe를 거치는 값은 `_cmd_quote`가 감싼다(`&`·`%`·`"`가 명령이 되지 않게).
- `clean_env`에서 `HOME`을 지우지 않는다. 로그인 정보가 `HOME` 아래에 있다. 설치 위치는 `_candidates`가 두 곳을 본다.
- 사용량이 드는 일이다. 질문마다 다시 만드는 자료는 되도록 같게 두어 Claude Code의 프롬프트 캐시를 다시 쓴다.
- 지시문이 바뀌어 저장해 둔 답을 다시 쓰면 안 될 때 `PROMPT_VERSION`을 올린다. '쉽게 설명'(고른 글, 질문 없는 영역)·선택 번역
  답의 캐시 열쇠라, 올리면 그 답을 다시 만들어 사용량이 든다(저장한 문단 번역·요약은 그대로).
  `tests\test_guard_and_export.py`가 지금 값을 적어 두고 있으니 함께 고친다.
- 질문의 답은 저장해 다시 쓰지 않는다(`questions._reusable`): 앞 대화와 인용한 답에 따라 답이 달라진다. 영역에 질문을 적은 것, 카드에서 이어 물은 것도 같다.

## 겪은 함정

- 번역 용어 목록은 큰 모델로 만든다. 작은 모델은 분야 용어를 그럴듯한 틀린 말로 옮겼다.
- 묶음 번역은 작은 모델에서 칸이 밀릴 수 있다. `flaws.misplaced`·`rejected`가 잡고, 그런 번역은 저장하지 않는다.
- 번역은 문단 번호에 붙는다. 한 문단이 끝나면 바로 저장하고(`on_seg`), 저장 못 한 문단은 끝에 작은 묶음으로 다시 한다.
- Claude Code의 한도 문구는 자주 바뀐다(`cc_engine._LIMIT_RE`). 못 알아봐도 연속으로 실패하면 `run_translation`이 그 논문만 멈추고(`give_up`), 여러 편 묶음은 논문이 잇달아 실패하면 멈춘다(`summaries.py`의 `lost`). 보낸 글 탓인 오류는 코드로 가린다: `TOO_LONG`(나눠 다시), `REFUSED`(그 묶음만 건너뜀).
- AI가 넣는 꾸밈 태그(`<i>`·`<b>`)는 화면에 보일 때 뺀다(`texts.shown_ko`). 저장한 번역은 그대로 둔다.
- 번역이 수식 조각 `<m>…</m>`을 바꾸면 화면이 원문 그림과 짝을 못 짓는다. `flaws.flawed`가 다른 조각과 □ 수를 본다.
- 분석기가 'N_s + 1'의 N을 수식 밖에 두면 AI가 조각만 쓰고 고쳐 말하기도 한다('총 s + 1이 아닌 N_s + 1'). `flaws._lost_base`가 앞 글자를 잃은 조각을 흠으로 본다.
- 근거 표시 `[[s12]]`는 형식이 어긋나도 `normalize_markers`로 고치고, 없는 번호는 지운다.
- AI가 '없음'이라고 한 것(용어 없음, 못 읽은 수식)은 저장해 다시 묻지 않는다. '용어 없음'은 `NONE`이라고 답한 것만이다.
  오류·빈 답·거절이나 꼴이 어긋난 답·답에서 빠지거나 번호 뒤가 빈 그림은 저장하지 않는다. '다시 번역'은 빈 용어 목록을, '다시 분석'은 둘 다 다시 묻는다(`storage.forget_empty`).
- AI가 빈 답(근거 표시뿐인 것도)을 주면 저장하지 않고 오류(`ai.empty`)로 끝낸다. 빈 글이 좋은 요약을 덮은 일이 있다. 질문은 `routes/ask.py`·`chats.py`가 본다.
- 체험판 AI는 분당 한도(429)를 만나면 알려 준 시간만큼 함께 쉬었다가 잇는다.

## 고친 뒤

`tests\test_guard_and_export.py`(가짜 AI로 번역·대화를 확인)와 `tests\test_routes.py`.
AI에 보내는 글이 바뀌는지는 `tools\dev\check\`의 AI 확인으로 볼 수 있다([tools](../../tools/README.md)).
