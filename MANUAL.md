# PaperLens — 내 컴퓨터에서 쓰는 논문 읽기·번역·분석 도우미

논문 PDF를 원문 그대로 보면서 한국어 번역을 나란히 읽고, 요약을 확인하고,
드래그한 부분을 AI에게 물어보는 로컬 웹앱입니다.
이 컴퓨터(127.0.0.1)에서만 열리고, 논문과 기록은 내 컴퓨터의 자료 폴더 `data` 안에만 저장됩니다.
(설정하면 Tailscale로 [내 아이폰·아이패드](docs/manual/iphone-ipad.md)에서도 쓸 수 있습니다.)

## 켜는 법

**Windows는 설치 파일을 추천합니다:** [PaperLens-Setup.exe](https://github.com/kimtj0820-spec/paperlens/releases/latest/download/PaperLens-Setup.exe)를 실행해 설치하고
시작 메뉴의 **PaperLens**를 켜면 PaperLens 창이 열립니다. 관리자 권한과 Python이 필요 없고, 끌 때는 알림 영역 아이콘 → **종료**입니다.
'Windows의 PC 보호' 창이 뜨면 **추가 정보 → 실행**. 자세한 것: [설치와 실행](docs/manual/install.md)

설치 없이 zip·소스로 쓸 때(맥 포함):

1. 이 폴더의 **`start.bat`** 을 더블클릭합니다(맥은 **`start.command`** 를 두 번 클릭).
2. 처음 한 번은 Python 환경을 만들고 패키지(약 100MB)를 설치하느라 1~5분 걸립니다.
   필요한 것이 없으면 검은 창이 차례로 묻습니다(Enter = 예).
3. 준비가 끝나면 브라우저가 **http://127.0.0.1:8765** 를 엽니다.
4. 끝낼 때는 검은 창을 닫습니다.

자세한 것(필요한 것, 크롬·엣지 앱 창으로 쓰기, 맥): [설치와 실행](docs/manual/install.md)

## AI 연결

- PDF 열람·검색·목차는 설정 없이 쓸 수 있습니다.
- 번역·요약·질문은 **내 Claude 요금제(Pro/Max)** 로 동작합니다(API 요금 없음).
- 설치판은 설정 → AI 연결의 단추가, zip·소스는 `start.bat`이 Claude Code 설치와 로그인을 도와줍니다.
  직접 하려면 [AI 연결](docs/manual/ai-connection.md)을 보세요.
- AI 기능을 쓸 때는 필요한 논문 내용이 Anthropic으로 전송됩니다([보내는 것](docs/manual/privacy.md)).
- 스캔본·글꼴이 깨진 PDF는 쪽 그림을 AI가 읽어 원문을 되살릴 수 있습니다([Vision LLM 모드와 한계](docs/manual/limits.md)).

## 처음 쓰기

1. 서재 화면에 PDF를 끌어다 놓거나 **PDF 추가**를 누릅니다([논문 추가](docs/manual/library-add.md)).
2. 논문 제목을 눌러 열고, 맨 위의 **전체 번역 시작**을 누릅니다([번역](docs/manual/translation.md)).
3. 아래 도구막대에서 '원문 / 겹쳐 보기 / 대조 / 번역'을 바꿔 봅니다([읽기 화면](docs/manual/reader.md)).
4. 글을 드래그해 **질문하기**나 **쉽게 설명**을 눌러 봅니다([질문하기](docs/manual/questions.md)).

## 설명서

전체 목차: **[docs/manual/README.md](docs/manual/README.md)**

| 찾는 것 | 파일 |
|---|---|
| 설치와 실행, AI 연결 | [설치](docs/manual/install.md) · [AI 연결](docs/manual/ai-connection.md) |
| 서재: 추가·찾기·폴더 | [추가](docs/manual/library-add.md) · [찾기](docs/manual/library-find.md) · [폴더](docs/manual/library-folders.md) |
| 읽기 화면, 번역, 링크 | [읽기](docs/manual/reader.md) · [번역](docs/manual/translation.md) · [링크](docs/manual/links.md) |
| 요약·질문·표시 | [요약](docs/manual/summary.md) · [질문](docs/manual/questions.md) · [형광펜·노트](docs/manual/marks-notes.md) |
| 여러 논문 대화 | [대화](docs/manual/multi-chat.md) |
| 내보내기, 크롬 확장 | [내보내기](docs/manual/export.md) · [확장](docs/manual/chrome-extension.md) |
| 아이폰·아이패드, 저장·삭제 | [휴대폰](docs/manual/iphone-ipad.md) · [저장·삭제](docs/manual/storage-delete.md) |
| 설정, 모델, 처리 범위 | [설정](docs/manual/settings.md) · [모델](docs/manual/models-usage.md) · [한계](docs/manual/limits.md) |
| 불편한 점·바라는 기능 남기기 | [피드백 게시판](docs/manual/feedback.md) |
| 안 될 때 | [문제 해결](docs/manual/troubleshooting.md) |

개발자용 안내는 소스 저장소의 `ARCHITECTURE.md`와 폴더마다 있는 `README.md`에 있습니다.
