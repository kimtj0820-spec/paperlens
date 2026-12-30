# chats/ (여러 논문 대화)

| 파일 | 맡은 일 |
|---|---|
| `MultiChat.tsx` | 서재의 '여러 논문 대화' 화면: 시작 화면, 열 대화, 지우기·이름 바꾸기 |
| `ChatRoom.tsx` | 대화창 하나. 서재와 읽기 화면 오른쪽이 함께 쓴다(`compact`) |
| `ChatList.tsx` | 날짜로 묶은 대화 목록 |
| `Composer.tsx`, `Answer.tsx` | 질문 칸, 답과 근거 칩 |
| `PaperPicker.tsx` | 논문 고르기(찾기, 폴더로 거르기) |
| `RelatedPanel.tsx` | 관련 논문(서재 안, 바깥에서 가져오기) |
| `PopMenu.tsx`, `DeleteDialog.tsx` | 작은 메뉴, 지우기 확인(이름 칸은 `shared/NameInput.tsx`) |
| `common.ts` | 화면 없는 도우미: 마지막 대화·탭 기억, 논문 화면 주소, 논문의 짧은 이름 |

서버 쪽은 `server/routes/chats.py`, 자료 만들기는 `library/chats.py`.

## 지킬 규칙

- **시작 단추가 없다. 질문 칸이 시작 단추다.** 첫 질문을 보낼 때 대화를 만든다. 첫 질문이 거절되면 빈 대화를 지우고
  고른 것과 쓴 질문을 되돌린다.
- 근거 칩은 `#/paper/<id>/<문단>?chat=<대화>`로 간다(`common.paperHash`). 지금 열린 논문의 근거는 같은 읽기 화면에서 옮긴다.
- 다른 논문의 근거를 눌러 화면이 바뀌어도 쓰던 답의 요청은 끊지 않는다. 서버가 끝까지 만들어 저장하고, 새 화면은
  '답을 쓰는 중'을 띄우고 다시 읽는다.
- 실패한 답은 대화에 남고, 마지막 답일 때만 '다시 보내기'가 붙는다(`retry`: 같은 질문이 두 번 쌓이지 않게).
- 도중에 끊긴 답은 '받은 글 + 빈 줄 + ⚠️ 까닭'이다(`shared/markdown.ts`의 `cutAnswer`·`splitCut`, 읽기 화면·서버와 같은 모양). 받은 글은 보통 답으로, 까닭은 그 아래 오류 칸으로 그린다.
  `done`의 글은 서버가 준 그대로 쓰고(또 붙이지 않는다), `error` 신호·신호 없이 끝남·연결 오류는 화면이 붙인다.
- 대화 위의 줄(`.mc-status`)은 서재의 진행·오류·알림이다(`status`, 서재의 `ShelfStatus`). 휴대폰은 목록과 대화 가운데 보이는 쪽에 하나만 그린다.
- 답을 쓰는 동안 다른 대화로 옮기지 못하게 한다.
- 쓰던 질문은 대화마다 남는다(`draftKey`, `library/kept.ts`. 서재와 읽기 화면의 같은 대화가 함께 쓴다). 새 대화의 글과 고른 폴더·논문도.
  보내거나 대화를 지우면 지운다. 서버가 받지 못한 질문(거절·끊김)은 칸이 비었을 때 되돌리고, 그 글을 그대로 다시 보내면 '다시 보내기'로 본다. 그사이 지운 폴더·논문은 `folder`·`picked`에서 빠지므로 남은 값(`keptFolder`·`keptPicked`)을 바로 쓰지 않는다.
- `LIB_TAB_KEY`와 `batchText`는 서재도 쓴다.
- AI는 늘 Claude 구독이다. 설정이 API 키 방식이어도 그렇다.

## 고친 뒤

`npm test`(`markdown.test.ts`), 서버 쪽 `tests\test_guard_and_export.py`의 `multi_chats`·`chat_retry`.
