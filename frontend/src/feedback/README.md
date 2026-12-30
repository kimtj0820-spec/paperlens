# feedback/ (피드백 게시판)

글은 paperlens-ai.com 한 곳에 있고, 앱의 창과 웹의 `/feedback`이 같은 부품을 쓴다. 둘 다 자기 서버의 `/api/feedback/…`만 부른다.
주소·응답·오류 표는 [paperlens/server/README.md](../../../paperlens/server/README.md)의 '피드백 게시판'.

| 파일 | 맡은 일 |
|---|---|
| `FeedbackDock.tsx` | 앱: 설정처럼 가운데에 뜨는 창(`ModalDialog` + 설정의 `.dlg` 모양). 뒤 화면은 막힌다 |
| `FeedbackPage.tsx` | 웹: `/feedback`, `/en/feedback`. 글 하나는 `?p=<번호>`, 관리자는 `#admin` |
| `Board.tsx` | 둘이 함께 쓰는 게시판: 쓰는 칸, 거르기, 한 줄 목록, 펼친 글 |
| `Composer.tsx` | 제목 한 줄(사진·내용은 선택) → 올리기 → 올린 뒤 보태기(내용·유형·사진·발췌), 비슷한 글 |
| `PostView.tsx` | 펼친 글: 비공개 자료, 댓글, 지우기, 관리자 단추 |
| `draft.ts` | 쓰던 글. 부품 밖에 두어 창을 닫아도 남고, 보내는 일과 사진 받기(`shotInput`: 붙여넣기·끌어다 놓기)도 여기서 한다 |
| `feedback.ts` | 순수 로직: 종류 짐작, 비슷한 글, 보낼 값, 오류 글(`tests/feedback.test.ts`) |
| `text.tsx`, `image.ts` | 상태·종류 이름표와 작은 부품, 사진 줄이기 |

모양은 `styles/feedback.css`, 문구는 `i18n/{ko,en}/feedback.ts`(`fb.`).

## 지킬 규칙

- 바탕에 `--paper`를 쓰지 않는다. 어둡게에서도 흰색이라 예전 창이 섞여 보였다.
- 원문·번역 발췌와 사진은 직접 고를 때만 보낸다. 체크는 기본 꺼짐이고 문단을 바꾸면 다시 꺼진다. 브라우저에도 저장하지 않는다.
- 실패해도 쓰던 글과 고른 그림을 지우지 않는다. 지우는 곳은 `clearDraft` 하나다.
- 오류 글은 서버가 화면 언어로 준다(`code`가 있다). 화면이 짓는 것은 `code` 없는 실패와 `feedback_timeout`(올라갔을 수도 있다)뿐이다.
- 비공개 글에는 '웹에서 보기'를 두지 않는다. 로그인이 없어 웹은 앱에서 쓴 사람을 모른다.
- 체험판에서는 `GET context`와 `PUT config`를 부르지 않는다(403).
- 관리자 키는 그 탭의 `sessionStorage`에만 두고 `shared/api.ts`가 `/api/feedback/` 요청에만 싣는다. 주소·콘솔에 남기지 않는다.
- 글에 든 값은 남이 마음대로 보낸 것이다. 이름표는 `label`(`Object.hasOwn`)로 찾고, 객체일 수 있는 값을 그대로 그리거나 `String()`에 넣지 않는다.
- 사진은 글보다 먼저 올린다(`sendShots`). 글 하나에 `MAX_SHOTS`장까지라 올린 뒤에는 `shotsSent`를 뺀 만큼만 더 받는다.
- 비공개 이미지는 `<img src>`가 아니라 `getBlob`으로 받는다(`<img>`는 관리자 헤더를 못 붙인다).
- 비슷한 글은 화면이 받아 둔 새 글 50개와 공감 많은 글 50개 안에서만 찾는다. 글자마다 요청하지 않는다(분당 한도).

## 고친 뒤

`npm test`(`feedback.test.ts`, `publicpages.test.ts`)와 `npx tsc -b`. 눌러 볼 때는 시험 서버 두 대:

```
test_server.py <빈 폴더> --demo --build --port 8801                                        # 게시판(PAPERLENS_FEEDBACK_ADMIN으로 시험용 키)
PAPERLENS_FEEDBACK_URL=http://127.0.0.1:8801  test_server.py <복사본> --build --port 8802   # 앱
```
