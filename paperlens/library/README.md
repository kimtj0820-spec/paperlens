# paperlens/library/ (서재 자료)

## 파일

| 파일 | 맡은 일 |
|---|---|
| `storage.py` | SQLite 하나(`data\paperlens.db`)와 논문 파일(`data\papers\<id>\original.pdf`, `structure.json`), 잘라 낸 그림 |
| `keywords.py` | 목록의 제목 밑 키워드. AI를 부르지 않는다(논문의 키워드 → PDF 정보 → 요약의 핵심 용어) |
| `journal.py` | PDF에서 학술지 이름 찾기(AI 없음). 확실하지 않으면 빈 칸 |
| `chats.py` | 여러 논문 대화: 이름, AI에 보낼 자료 묶기, 관련 논문(서재 안, OpenAlex) |

## 지킬 규칙

- **DB는 더하기만 한다.** 칸을 더할 때는 `Storage.__init__`의 `ALTER TABLE` 방식으로 예전 DB를 넓힌다.
  안 쓰는 칸·표(`glossary` 표, `papers.folder_id`)는 지우지 않는다. 예전 판으로 되돌릴 때를 위해서다.
- 여러 문장을 묶어야 하면 `with self._tx():`(잠금 + BEGIN/COMMIT/ROLLBACK).
- 논문별 표를 새로 만들면 `_PAPER_TABLES`에 더한다(`delete_paper`·`delete_all`이 함께 쓴다). `chat_papers`는 일부러 뺀다:
  지운 논문도 대화에는 제목과 번호가 남아야 예전 답의 근거가 다른 논문을 가리키지 않는다.
- 다 못 지운 논문 폴더(윈도우는 열린 파일을 못 지운다)는 `leftover_dirs`에 이름만 적고 켤 때 그것만 지운다(`sweep_leftovers`).
  DB에 없는 폴더를 찾아 지우지 않는다: DB를 예전 것으로 되돌려 놓은 사용자의 자료를 지울 수 있다.
- 대화 안의 논문 번호 `n`(`[[P2:s12]]`의 2)은 한 번 정하면 바꾸지 않는다.
- 다시 분석해 문단 번호가 바뀌면 `_remap_in_tx`가 번역·형광펜·대화 근거를 함께 옮긴다. 문단에 붙는 새 자료를
  만들면 여기에도 더한다.
- 논문 폴더의 `vision.json`(그림에서 읽은 원문, `load_vision`·`save_vision`)은 다시 만들려면 AI 사용량이 든다. 읽기 오류를 빈 것으로
  보고 덮어쓰지 않는다. `structure.meta.json`의 `badPages`·`restoredPages`는 불량 논문에만 있고, `vision_info`는 그 논문에서만 `vision.json`을 읽는다.
- 형광펜과 밑줄은 `PAINT_KINDS`로 함께 다룬다.
- 노트를 쓸 때는 `base`(고친 시각)가 낡으면 409를 낸다. 덮어쓰기를 막기 위해서다.
- `chats.py`는 다른 분석·AI 모듈을 불러오지 않게 짜여 있다. 근거 표시 정규식은 일부러 사본이다.
- 바깥 검색(OpenAlex)은 키 없이 쓰고 같은 인터넷 주소가 하루 한도를 나눠 쓴다. 한 번 검색에 요청 한 번만 한다.

## 대화 자료 만드는 법(`chats.build_context`)

- 질문마다 새로 만든다. 논문마다 제목·키워드·저장된 요약을 넣고 남는 길이(`MULTI_BUDGET`)에 본문을 넣는다.
- 질문에 맞춰 고르지 않는다. 질문이 한국어라 영어 본문과 낱말로 맞추기 어렵고, 자료가 같아야 캐시를 다시 쓴다.
- 함께 고른 논문을 가리키는 참고문헌은 맨 앞에 알려 준다(`reference_links`). 연도·DOI로 거르지 않는다(판이 다를 수 있다).

## 고친 뒤

`tests\test_guard_and_export.py`(`folders`, `marks_and_notes`, `multi_chats` 등)와 `tests\test_routes.py`.
DB를 복사할 때는 SQLite 백업 API를 쓴다(`tools\dev\snapshot_data.py`가 한다). 파일 복사는 쓰는 중인 DB를 깨뜨린다.
