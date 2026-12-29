# browser-extension/ (크롬 확장 'PaperLens로 열기')

보고 있는 PDF를 브라우저 쿠키(학교 로그인 등)와 함께 받아 내 컴퓨터의 PaperLens에 올리고, 그 논문을 연다.
번역은 시작하지 않는다. 같은 PDF가 이미 서재에 있으면 그 논문을 연다.

| 파일 | 맡은 일 |
|---|---|
| `manifest.json` | 확장 정보와 권한. 고치면 `version`을 올린다 |
| `background.js` | 전부. PDF 찾기(링크 → 틀 → 페이지 → 끼워 넣은 문서 → 열려 있는 PDF 탭)와 올리기 |
| `icon-*.png` | 아이콘 |

## PDF를 찾아 보내는 차례

1. `background.js`가 PDF를 `fetch(credentials: 'include')`로 받는다(확장이 사이트 권한이 있으면 브라우저 쿠키가 붙음).
2. 탭 주소가 PDF가 아니면 `chrome.scripting`으로 모든 틀의 embed·iframe·object 주소와 pdf.js 보기 화면의 `?file=`을 찾아 받는다.
3. 그래도 없고 탭 자체가 PDF면 그 탭 안에서 `fetch(cache: 'force-cache')`로 브라우저 사본을 읽는다.
   주소를 바로 연 탭에서만 되고 다른 사이트에서 넘어온 탭은 안 된다.
4. 기존 업로드 `POST /api/papers`(form: `file`, `source_url`, `open_in_app=1`)로 보낸다.
5. 서버는 설치판이면 자기 창(`paperlens/window.py`), 아니면 크롬에 설치한 PaperLens 앱이 있을 때(`app_window.find_app`) 그 앱 창에서 `#/paper/<id>`를 열고 `opened: true`를 돌려준다.
   없으면 확장이 크롬 새 탭으로 연다.

서버의 `local_only_guard`는 Origin이 `chrome-extension://`인 요청을 이 PC 주소의 `POST /api/papers`에만 받는다
(`X-PaperLens: 1`은 그대로 필요. 웹사이트는 Origin을 꾸밀 수 없음).

## 지킬 규칙

- 서버 주소는 `background.js`의 `SERVER`(`127.0.0.1:8765`). `PAPERLENS_PORT`로 포트를 바꿨으면 같이 바꾼다.
- 서버는 확장에 `POST /api/papers`(PDF 올리기) 하나만 연다(`X-PaperLens: 1` 헤더 필요).
  다른 주소를 부르게 만들지 말고, 서버의 허용 범위를 넓히지 않는다([server](../paperlens/server/README.md)).
- 잠깐만 유효한 PDF 주소는 다시 받으면 거절된다. 주소를 바로 연 PDF 탭이면 브라우저가 보관한 사본을 읽는다.
  사이트가 보관을 금지했거나 파일이 아주 크면 못 읽고 안내만 한다(코드의 `shortcut:` 주석).

## 확인

크롬의 확장 프로그램 화면에서 '개발자 모드' → '압축해제된 확장 프로그램 로드'로 이 폴더를 고른다.
고친 뒤에는 그 화면에서 새로 고친다. 앱 쪽 접속 규칙은 `tests\test_guard_and_export.py`가 본다.
