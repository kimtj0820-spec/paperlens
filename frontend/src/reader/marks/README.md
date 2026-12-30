# reader/marks/ (형광펜·밑줄·메모·노트)

모두 AI를 쓰지 않는다(형광펜 짝 글 찾기만 예외: `ai/pairs.py`).

| 파일 | 맡은 일 |
|---|---|
| `marks.ts` | 고른 글 → 칠할 자리, 다시 그릴 때마다 찾아 칠하기, 질문 표시 자리 |
| `Notes.tsx` | AI 패널 '노트' 탭(`NoteTab`), 번역 칸의 메모 카드(`MemoCard`) |
| `note.ts` | 노트 글과 저장(화면 요소를 다루지 않아 node 시험) |
| `marksave.ts` | 형광펜·메모·질문 표시의 고침과 지우기 저장: 차례, 다시 보내기, 브라우저 보관(node 시험) |
| `notesavers.ts` | 논문마다 하나뿐인 노트 저장·표시 저장. 읽기 화면보다 오래 산다 |

서버 쪽은 `server/routes/marks.py`와 `library/storage.py`.

## 자료의 모양

- `marks`의 kind는 `hl`(형광펜)·`ul`(밑줄)·`memo`·`ask`(질문한 자리). 색은 노랑·초록·파랑·분홍.
- 칠한 자리는 `rects`(원문 글자 층, 쪽 비율) 또는 `ko`(번역 글: 문단, 빈칸 뺀 글, 바로 앞 16자).
- `ask` 표시에서 질문(note)이 비었으면 '쉽게 설명' 전구다(`isExplain`). note를 채우거나 비우면 종류가 바뀐다.
- 노트는 논문마다 한 장의 글. 그림·표는 글 사이의 한 줄 표시 `[[Fig. 3 | p.5 | x0,y0,x1,y1]]`로 둔다.
  문단 번호가 아니라 쪽 자리라 다시 분석해도 같은 곳을 가리킨다. 표시 없는 예전 노트는 글 그대로다.

## 형광펜 색을 더할 때

색 이름을 아래 곳에 모두 넣는다. 서버를 빠뜨리면 새 색으로 칠할 때 오류(400)가 난다.

- `frontend/src/shared/types.ts`의 `MarkColor`
- `marks.ts`의 `MARK_COLORS`
- `frontend/src/shared/shortcuts.ts`의 `COLORS`(색과 단축키 글자. 다른 단축키와 겹치지 않게)
- `frontend/src/i18n/ko/settings.ts`·`en/settings.ts`의 `mk.색`
- `frontend/src/styles/reader-marks.css`에서 `pink`가 나오는 곳마다(`.c-pink`, `::highlight(pl-pink)`, `.hl-dot.c-pink` 등,
  어두운 바탕 포함)
- 서버 `paperlens/server/routes/marks.py`의 `MARK_COLORS`

## 지킬 규칙

- 번역 글은 `<mark>`로 감싸지 않는다. 겹쳐 보기 상자는 새로 그려지고 번역 칸은 React가 그려, 감싼 요소가
  지워지거나 React와 부딪친다. CSS Custom Highlight로 칠한다.
- `notesavers.ts`의 `PAGE`·`noteSavers`·`markSavers`는 하나만 있어야 한다. 사본을 만들면 저장이 둘로 갈려 글이 덮인다.
- 표시를 고치거나 지울 때는 `Reader.updateMark`·`deleteMark`(→ `marksave.ts`)를 거친다. 직접 `PUT`·`DELETE`하면 실패한 것이 저장된 것처럼 남는다.
  한 번 못 보낸 고침은 `resend`에서 서버의 것과 견준 뒤에만 보낸다(그냥 보내면 그새 다른 창이 고친 것을 알림 없이 덮는다).
  원문 위 메모의 열린 쓰는 칸은 그릴 때 글을 건드리지 않는다(커서·한글 조합). 다른 창의 글을 남길 때만 `PdfPane.setMemoText`로 바꾼다.
  서버에서 읽은 표시 목록은 `load()`로 읽고 `overlay()`를 거쳐 화면에 넣는다(저장 안 된 고침이 옛 값으로 돌아가지 않게).
  새로 만든 표시도 `overlay()`를 거친다(고치기 전 값을 알아야 다른 창이 고친 것을 가린다).
- 원문 형광펜 층은 `z-index: 0` + 곱하기 + `pointer-events: none`. 글 고르기를 막지 않기 위해서다.
- 겹쳐 보기 번역 상자의 `mousedown`은 `preventDefault`를 하므로, 쓰는 중인 메모는 밖에서 `pointerdown`이 오면
  직접 닫는다(`onMemoDown`). 메모 안 단추도 `pointerdown`에서 `preventDefault`(사파리).
- 질문 카드 끄는 자리는 접은 물음표 자리만 저장한다. 펼친 카드를 끈 자리는 잠깐만 쓴다.
- 밑줄 두께는 소수점 없는 px 테두리다. 비율 두께는 줄마다 굵기가 들쑥날쑥해 보인다.
- 다시 분석하면 `_remap_in_tx`가 문단을 옮긴다. 없어진 문단의 조각은 빼되 형광펜은 지우지 않는다.

## 고친 뒤

`tests\test_guard_and_export.py`의 `marks_and_notes`, `frontend/tests/marks.test.ts`·`marksave.test.ts`·`note.test.ts`.
