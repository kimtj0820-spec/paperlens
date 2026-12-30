# frontend/ (화면)

React 19 + TypeScript + Vite + pdf.js. 브라우저에서 도는 화면 전부가 여기 있다.

## 빌드와 배포 방식

- 처음 한 번은 `cd frontend && npm install`로 필요한 것을 받는다.
- `npm run build`(`tsc -b` + `vite build`)는 `paperlens/static/`(git 밖)에 쓴다. 켜 둔 앱이 그 폴더를 쓰므로
  **시험하다가 직접 돌리지 않는다.** 시험 화면은 `tools\dev\test_server.py --build`.
- git에 들어가는 것은 `paperlens/static.zip`이다. 서버가 **켤 때**, 묶음이 바뀌었으면 풀어 쓴다.
  화면을 고치면 zip을 다시 만들고 앱을 다시 켜야 한다(`tools\dev\deploy.py`가 함께 한다).
- 화면을 안 고쳤는데 zip이 바뀌었으면(빌드할 때마다 바이트가 달라진다) `git checkout -- paperlens/static.zip`.
- `vite.config.ts`의 pdf.js 파일 복사는 `--outDir`를 무시하고 늘 `paperlens/static/pdfjs`로 간다.
- `vite.config.ts`는 빌드 때 pdf.js 워커의 한 식을 고쳐 싣는다(`fixPdfjsGlyphNames`). pdf.js 판을 올려 그 식이
  없어지면 빌드가 멈춘다. 그때 pdf.js가 고쳤는지 보고 뺀다.
- 배포판 화면은 `VITE_PL_REPORTS=0`(신고 단추 없음), 웹 체험판은 `VITE_PL_MODE=web`(`src/release.ts`만 읽는다).
- 후원 주소는 `VITE_PL_SPONSOR_URL_KO`(한국어 화면, 리틀리)와 `VITE_PL_SPONSOR_URL_KOFI`·`VITE_PL_SPONSOR_URL_GITHUB`(영어 화면), 기본값은 `release.ts`(`sponsorsFor`).
  그 언어의 것이 없으면 다른 쪽을 쓰고, 모두 비면 후원 단추와 안내가 사라진다. 링크는 늘 `shared/SponsorLink.tsx`로 그린다: 곳이 하나면 바로 새 탭,
  둘이면 고르는 창. 그 창이 떠 있는 동안의 키는 이 파일이 `window`에서 먼저 막아 뒤 창(설정·한도 안내·사용법)이 Esc에 닫히지 않는다.
- `index.html`의 애드센스 스크립트는 웹 빌드에만 남는다(`vite.config.ts`의 `dropAds`). 그중 피드백 페이지에서는 뺀다(`publicPages.ts`의 `NO_ADS`).
- 첫 화면의 내려받기 단추는 윈도우 설치 파일·맥 zip을 바로 받고(`release.ts`의 `WINDOWS_SETUP_URL`·`MAC_ZIP_URL`), 앱 안의 '설치' 단추는
  릴리스 페이지(`GITHUB_RELEASES_URL`)로 간다(맥 방문자도 보고, 단추 글이 GitHub이다).

## 폴더

| 폴더 | 맡은 일 |
|---|---|
| [`src/reader/`](src/reader/README.md) | 읽기 화면(원문, 겹쳐 보기, 번역 칸, AI 패널, 막대) |
| [`src/library/`](src/library/README.md) | 서재 |
| [`src/chats/`](src/chats/README.md) | 여러 논문 대화 |
| [`src/settings/`](src/settings/README.md) | 설정 창 |
| [`src/feedback/`](src/feedback/README.md) | 피드백 게시판: 앱의 작은 창과 웹의 `/feedback` |
| `src/welcome/` | 웹 체험판 공개 페이지(아래), 샘플 논문, 첫 사용 안내 |
| `src/shared/` | 서버 API(`api.ts`), 아이콘, 마크다운, 단축키, 밝기, 터치, 복사(`clipboard.ts`), 이름 고치는 칸(`NameInput.tsx`), 탭 제목(`title.ts`), 공통 형식 |
| `src/i18n/` | 화면 말(ko·en). 서버 쪽 말은 `paperlens/i18n.py`. 언어 목록은 `config.LANGS`와 같이 고친다 |
| `src/styles/` | CSS. `index.css`가 불러오는 차례를 바꾸지 않는다(뒤에 온 규칙이 이긴다) |
| `src/App.tsx`, `src/routes.ts` | 해시 주소 라우팅 |
| `tests/` | 화면 쪽 단위 시험(`node --test`) |

## 웹 체험판의 공개 페이지 (`VITE_PL_MODE=web`만)

`/`, `/features`, `/feedback`, `/en`, `/en/features`, `/en/feedback`, `/about`, `/privacy`, `/terms`는 자바스크립트 없이도 제목과 본문이 보이는 HTML이다.

| 파일 | 맡은 일 |
|---|---|
| `src/welcome/publicPages.ts` | 페이지 목록(주소·언어·짝·파일 이름), 링크 주소, 광고 스크립트를 뺄 페이지(`NO_ADS`) |
| `src/welcome/prerender.tsx` | 페이지 하나를 HTML로(제목·설명·canonical·hreflang·og·본문). 빌드 끝에 `vite.config.ts`의 `publicPages()`가 부른다 |
| `src/welcome/SiteChrome.tsx` | 공통 머리글·아래 줄. 문구는 `i18n/{ko,en}/site.ts`(`st.`) |
| `src/welcome/Landing.tsx` | 첫 화면. 제목·설명·문구는 `i18n/{ko,en}/landing.ts`(`lp.`), 모양은 `styles/landing.css` |
| `src/welcome/Features.tsx` | 기능 페이지: 묶음 8개 탭(`#g1`~`#g8`)과 큰 기능의 그림·영상. 설치판 표시·파일 이름·탭 차례는 `APP`·`BIG`·`PICKS`, 글은 `i18n/{ko,en}/features.ts`(`ft.`), 모양은 `styles/features.css` |
| `src/welcome/FeatureMedia.tsx` | 큰 그림 한 칸(첫 사진·영상·재생 단추). 파일은 `public/landing/features/{ko,en}-<이름>[-m].{webp,mp4}`(`-m`은 폭 700 이하). `public/landing/{ko,en}-ft-overlay.webp`는 공유 그림(`feature_shots.mjs og`)에만 쓴다 |
| [`src/feedback/FeedbackPage.tsx`](src/feedback/README.md) | 피드백 게시판. HTML에는 제목과 소개만 있고 글은 브라우저에서 받는다 |
| `src/welcome/InfoPage.tsx` | 소개·개인정보처리방침·이용약관(한국어만). 제목·설명은 `INFO_META` |
| `public/naver2cebd1bc01e3e9ee9b388fa92ff8005c.html` | 네이버 서치어드바이저 소유 확인. 고치거나 지우지 않는다(목록·`sitemap.xml`에도 넣지 않는다) |
| `public/boot.js` | 화면보다 먼저 돈다: 앱 주소면 첫 화면을 숨김, 저장된 밝기, 고른 언어의 짝 주소로 |

- 이 화면들은 빌드 때 node에서도 그린다. 처음 그릴 때 `window`·`document`를 쓰지 않는다(`useEffect`와 누를 때는 된다).
- 언어: 공개 페이지는 주소가 정하고, 언어 링크로 직접 고른 값(`pl.lang`)이 있으면 그 짝 주소로 보낸다. 앱 주소(`#/app` 등)는 고른 값, 없으면 들어온 주소의 언어.
- 체험판의 결과 언어(번역·요약·답)는 이 브라우저의 `pl.out`이 정한다(`auto`면 화면 언어). `i18n/index.ts`의 `langHeaders`가 `shared/api.ts`의 모든 요청에
  `X-PL-Lang`·`X-PL-Out`으로 싣고 서버(`paperlens/demo.py`)가 그 요청에만 쓴다. 그래서 체험판의 `/api` 요청은 `shared/api.ts`를 거친다. 설치판은 싣지 않는다.
- 샘플 논문의 번역은 늘 한국어이고 요약·대화·노트만 영어 글(`src/welcome/samplePaper.en.ts`)이 있다. 한국어 글을 고치면 함께 고친다(`tests/samplepaper.test.ts`).
- 페이지 사이는 `PageLink`(진짜 `<a href>`)로 잇는다. 설치판의 `#/welcome`에서는 웹사이트로 나간다.
- 메뉴가 가리키는 자리는 첫 화면의 `id` `install`·`compare`·`faq`. 지우거나 이름을 바꾸지 않는다.
- 페이지를 더하면 `publicPages.ts`, 서버의 `PAGES`(`paperlens/server/main.py`), `public/sitemap.xml`을 함께 고친다(`tests/test_demo.py`가 견준다).
- 확인: 체험판 시험 서버를 켜고 `tools\dev\check\pages.py http://127.0.0.1:<포트>`.

## 화면 글꼴

- IBM Plex Sans KR(화면에 쓰는 글자만 남기고 이름을 'PaperLens Sans KR'로 바꾼 수정본)과 Hahmlet을 앱에 넣어 둔다.
  그래서 인터넷 없이도 같은 모양으로 보인다.
- 둘 다 SIL Open Font License 1.1이다. 사용 허락 전문은 `frontend/public/licenses/`(앱에서는 설정 맨 아래 '글꼴 사용 허락 보기')에 있다.

## 지킬 규칙

- 뒤 화면을 막는 안내 창은 `shared/ModalDialog.tsx`로 그린다(초점 가두기, 닫으면 연 단추로 초점, 뒤 화면 단축키 막기). Esc 키를 따로 듣지 않는다.
- 서버를 바꾸는 요청에는 `X-PaperLens` 헤더가 있어야 한다. `shared/api.ts`를 거쳐 부른다.
- 서버에 닿지 못한 오류는 `shared/api.ts`가 우리말로 바꾸고 `status`가 없다. 거절(`ApiError`, `status` 있음)과 이것으로 가른다(못 닿은 저장만 다시 보낸다).
- 클립보드 복사는 `shared/clipboard.ts`의 `copyText`로 하고, `false`면 알린다(실패했는데 '복사했습니다'를 띄우지 않는다).
- 브라우저에 기억하는 값은 `shared/theme.ts`의 `pref`/`setPref`(못 쓰면 기본값).
- prettier 같은 자동 서식 도구를 돌리지 않는다(기존 파일 서식이 크게 바뀐다).
- `?:`로 된 선택 값을 빠뜨리면 타입 검사가 못 잡는다. 컴포넌트를 다른 컴포넌트 안에서 정의하지 않는다
  (다시 그릴 때마다 새로 만들어져 입력이 지워지고, 타입 검사도 못 잡는다).
- `:root` 하나짜리 CSS 규칙은 뒤에 붙는 pdf.js CSS에 질 수 있다(`:root[data-theme=…]`처럼 세게 쓴다).
- 움직임 줄이기 CSS는 `transition: none`(`transition-duration: 0.01ms`를 쓰면 안 된다).
  겹쳐 보기의 글자 재기에 transition이 걸리면 글씨가 크게 줄어든다.
- 한글 입력 칸의 Enter는 조합 중(`isComposing`, keyCode 229)이면 무시한다. 마지막 글자가 빠진다.
- 확장자 없는 `import`는 `node --test`가 못 찾는다. 시험은 `tests/ts-resolve.mjs`로 돈다.

## 고친 뒤

```
cd frontend && npm test
cd frontend && npx tsc -b
cd frontend && node --import ./tests/ts-resolve.mjs --test tests/xref.test.ts   # 하나만
```

새 시험 파일은 `package.json`의 `test` 목록에도 넣는다.

`npm test`가 보는 것: 수식이 든 낱말 묶기(`words.ts`), 상호 참조(`xref.ts`), 여러 논문 대화의 근거 칩(`markdown.ts`),
요약 근거 문장(`citeflash.ts`), 링크 미리보기(`linkpreview.ts`), 두 줄로 쌓인 식 묶기(`mathimg.ts`),
후원 주소와 안내 조건(`release.ts`, `library/sponsor.ts`), 형광펜·메모 자리(`marks.ts`), 그림·표·식 누르기(`figmenu.ts`), 공개 페이지의 짝과 `boot.js`(`publicPages.ts`) 등.
