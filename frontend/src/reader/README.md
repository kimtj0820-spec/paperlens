# reader/ (읽기 화면)

`Reader.tsx`가 논문의 자료·상태와 저장을 맡고 위 띠·원문·번역·AI 패널·아래 막대를 한데 놓는다.
보기는 네 가지(원문 / 겹쳐 보기 / 대조 / 번역)이고, 모두 유지해야 한다.

## 파일과 폴더

| 곳 | 맡은 일 |
|---|---|
| [`pdf/`](pdf/README.md) | 원문 칸(pdf.js), 겹쳐 보기, 번역본 PDF, 링크, 두 손가락 확대 |
| [`marks/`](marks/README.md) | 형광펜·밑줄·메모·노트 |
| [`text/`](text/README.md) | 번역 글 마크업, 수식 그림(`mathimg.ts`), 문장 짝(`sentalign.ts`) |
| `bar/` | 아래 막대의 움직임(`bottombar.ts`), 검색 칸, 겹쳐 보기 옵션 |
| `float/` | 고른 글·그림 옆에 뜨는 막대들(형광펜, 메모, 질문, 신고) |
| `ai/` | AI 패널의 탭(요약·질문·분석 정보)과 근거 칩 |
| `AiPanel.tsx`, `TransStatus.tsx`, `TocNav.tsx`, `BackBar.tsx` | 패널 틀, 번역 상태, 목차, '읽던 곳으로' |
| `TranslationPane.tsx` | '대조'·'번역' 칸 |
| `backspot.ts` | '읽던 곳으로'가 뜰 자리(옮겨 간 곳의 영역, 번역 칸에서 재기, 자리 고르기 `placeBack`), 돌아올 번역 칸의 자리(`textView`) |
| `xref.ts`, `linkpreview.ts` | Fig./Eq./참고문헌 링크와 미리보기 |
| `citeflash.ts`, `answerquote.ts` | 근거 문장 잠깐 칠하기, AI 답의 글을 인용해 다시 묻기 |
| `warnings.ts`, `toc.ts`, `useAiWidth.ts`, `tourtarget.ts` | 분석 경고 말, 목차 번호, 패널 너비, 안내 대상 |

## 지킬 규칙

- 아래 막대는 `bottombar.ts`가 DOM을 직접 다룬다. React가 그 class·hidden·자리를 건드리지 않게 한다.
  단추를 DOM에서 빼지 않는다: 숨거나 ⋯ 메뉴로 접힌 단추도 단축키가 눌러야 한다.
- 프로그램이 굴린 스크롤(읽던 곳 복원, 목차, 검색, 참조 이동)로 막대가 숨거나 나오면 안 된다.
- 읽던 위치·확대·보기 방식은 `PUT /api/papers/{id}/position`으로 저장한다.
- 화면에 보이는 번역 글의 언어는 `outLang()`이 아니라 `trLang()`으로 묻는다(체험판의 샘플 논문은 영어 화면에서도 번역이 한국어다).
- 번역하지 않는 것(키워드, 출판 정보: 교신저자·DOI·저작권 등)은 원문 그대로 둔다.
- 상호 참조는 원문 표기 그대로 두고 누르면 옮겨 간다. 옮겨 간 곳 옆에 뜨는 '읽던 곳으로'(Backspace)로 돌아온다.
- '읽던 곳으로'의 자리는 `BackBar.tsx`가 스크롤·크기 변화마다(한 화면에 한 번) 다시 재서 `.back-float`의 transform에 바로 쓴다.
  스크롤이 멈추기를 기다리지 않는다. 아래 막대는 높이를 읽기만 한다. 자리 셈을 고치면 `tests/backspot.test.ts`.
- 옮겨 가는 길은 모두 `Reader.jumpTo`를 거친다(떠난 자리를 쌓는다). PDF에 든 링크도 pdf.js가 옮기지 않고 `onLink`로 온다.
  떠난 자리는 보이는 칸마다 그 칸의 것을 적는다(`readingAt`). 저장하는 읽던 위치(`posRef`)는 원문 칸만 적으므로 쓰지 않는다.
- AI 패널에서 옮겨 가는 단추는 먼저 `uncover()`를 부른다(패널이 논문을 덮는 폭이면 숨긴다. 지우지 않아 다시 열면 그대로).
- 다시 분석해 번역이 버려지면 개수를 알리고 고르게 한다. '이전 번역'이 된 수는 닫을 때까지 남는 안내로 알린다.
- 원문 칸(PdfPane)이 치워진 뒤의 로딩 실패는 알리지 않는다(원문 나란히를 빠르게 여닫을 때).
- AI 패널이 `ai/`의 탭에 넘기는 값은 `ai/props.ts`.

## 고친 뒤

`npm test`, `npx tsc -b`([frontend](../../README.md)). 화면은 복사본 data의 시험 서버에서 본다.
앱 안의 브라우저 창 끌기는 HTML 끌어다 놓기를 만들지 못한다. Playwright의 `dragTo`는 된다.
