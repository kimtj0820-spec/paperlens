# settings/ (설정 창)

지금 화면 위에 뜨는 창이다. `Settings.tsx`가 뼈대(탭 목록, 저장 알림, 저장, 초점)를 맡고 탭 안은 `<이름>Tab.tsx`.

| 파일 | 맡은 일 |
|---|---|
| `AiTab.tsx` | AI 연결: Claude Code 상태·설치·로그인 안내, API 키, 답의 언어 |
| `ModelTab.tsx` | 작업마다 모델과 effort, 묶음 크기·동시 개수 |
| `UsageTab.tsx` | 구독 한도, 작업별 사용량 |
| `ScreenTab.tsx` | 언어, 밝게·어둡게, 읽기 화면 |
| `KeysTab.tsx` | 단축키 바꾸기 |
| `DataTab.tsx`, `PdfOpenSection.tsx` | 자료 폴더, 보내는 자료 안내, 모두 지우기, PDF 기본 앱(윈도우), 새 버전 확인(설치판은 '업데이트' 버튼, `library/UpdateInstall.tsx`)과 후원 링크(웹 체험판에는 없음) |
| `ctx.ts`, `parts.tsx`, `tasks.ts` | 탭들이 함께 받는 것과 쓰는 작은 부품, 작업 이름 |

탭 이름 해석은 `routes.ts`의 `parseSettingsTab`. 단축키 정의는 `shared/shortcuts.ts`.

## 지킬 규칙

- 설정·사용량을 읽지 못하면 까닭과 '다시 읽기'(`parts.tsx`의 `ReadFailed`)를 보인다. '불러오는 중'이나 '기록 없음'으로 두지 않는다. 앱(`App.tsx`)은 설정을 읽을 때까지 3초마다 다시 읽는다.
- 단축키는 글자가 아니라 자판 자리(`KeyboardEvent.code`)로 읽는다. 한/영 상태와 상관없이 같게 하기 위해서다.
- Ctrl+글자는 브라우저가 이미 쓴다. 글자 하나를 기본으로 하고 같은 일의 밑줄 판만 Shift를 더한다.
- 밝기와 단축키는 이 브라우저에만 저장한다. 모델·언어 같은 것은 서버의 `settings.json`.
- 설치판(`view.installed`)에는 `start.bat`·`.venv`가 없다. 그 말이 든 안내는 설치판용 글을 따로 둔다.
- 맥에서는 윈도우 전용 항목을 숨기고 터미널 명령을 보인다(`view.platform`).
- 신고 관련 칸은 `release.REPORTS`가 거짓이면 뺀다(배포판).

## 고친 뒤

`npm test`(`shortcuts.test.ts`, `routes.test.ts`)와 `npx tsc -b`.
