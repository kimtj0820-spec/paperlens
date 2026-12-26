# tools/ (개발·배포 도구)

파이썬은 늘 `.venv\Scripts\python.exe`. 작업 폴더는 저장소 밖 `..\PaperLens_work\`(환경 변수 `PAPERLENS_WORK`).
각 도구의 인자는 파일 머리글에 있다.

## 자료를 다루는 도구 (`dev/`)

| 도구 | 하는 일 |
|---|---|
| `snapshot_data.py <이름> [--pdf]` | 실제 data를 작업 폴더로 백업·복사(data는 읽기만) |
| `test_server.py <복사본> [--build] [--ai] [--fake-ai]` | 복사본 data로 시험 서버(기본 포트 8799). 기본은 AI를 막는다 |
| `dryrun_reanalyze.py <복사본>` | 다시 분석 모의 실험: 버려지는 번역·다시 번역할 문단 수 |
| `import_translations.py <복사본> <대상>` | 복사본에서 확인한 번역을 같은 문단에 넣기(AI 없음) |
| `remap_marks.py <새 번역> <대상> --base <전>` | 다시 번역한 문단의 형광펜 자리 옮기기(AI) |
| `deploy.py [--restart]` | 화면 빌드 → `static.zip` → 앱 다시 켜기(작업·AI 실행 중이면 멈춤) |
| `build.py` | 도구가 함께 쓰는 화면 빌드(`build_static_zip`) |
| `export_feedback.py` | 피드백 게시판 자료를 내보내기 |

그 밖: `fake_ai.py`(가짜 AI와 막기), `nosync.py`(시험 DB 빠르게), `landing_shots.js`(소개 화면 사진), `feature_shots.mjs`(기능 페이지의 영상·사진과 공유 그림 og, 포트는 `PL_URL`), `feature_cam.mjs`(그 촬영 틀: 시간을 멈추고 한 장씩 찍어 ffmpeg로 묶음).

## 전체 확인 (`dev/check/`)

`all.py <이름> [--quick] [--only 시험,API,분석,AI,사진,기능,체험판] [--baseline]`이 시험·API 목록·분석 결과·
AI에 보내는 글·AI 막기·화면 사진·기능 확인을 재어 기준과 견준다. 구조를 옮길 때 '전과 같은가'를 보는 도구다.
눌러 볼 순서는 [FEATURES.md](dev/check/FEATURES.md)와 [FEATURES-library.md](dev/check/FEATURES-library.md). 두 작업 폴더에서 함께 돌릴 때는 한쪽에 `PL_PORT=8798`.

`pages.py <주소>`는 웹 체험판의 공개 페이지를 검색 로봇처럼(자바스크립트 없이) 받아 제목·설명·본문·언어 짝·FAQ 답·링크·404·`sitemap.xml`·네이버 소유 확인 파일을 본다.
시험 서버에도, 배포한 뒤 `https://paperlens-ai.com`에도 쓴다. 틀리면 어느 주소의 무엇인지 찍고 1로 끝난다.

## 배포 도구

| 도구 | 하는 일 |
|---|---|
| `make_release.py [--with-model]` | 윈도우·맥 설치 zip. 배포판 화면은 신고 단추 없이 따로 빌드 |
| `publish.py [--push]` | 공개해도 되는 파일만 공개 저장소로. 빼는 목록은 `EXCLUDE`, 개인 정보 검사 `scan` |
| `make_sample_pdf.py` | 체험판 샘플 논문 |
| `public/` | 공개 저장소의 루트에 놓을 파일 |

## 시험판 나눠 주기

`.venv\Scripts\python.exe tools\make_release.py`를 돌리면 `dist\PaperLens-Windows-날짜-시각.zip`과
`dist\PaperLens-Mac-날짜-시각.zip`이 생긴다(실행 파일과 안내문만 다르고 나머지는 같음).

- zip에 들어가는 설명서는 `README.md`와 `docs/manual/`이다. 폴더마다 있는 개발용 `README.md`는 넣지 않는다.
- 라이선스로 `LICENSE`·`NOTICE`와 `licenses/D-FINE-Apache-2.0.txt`(레이아웃 모델의 D-FINE 라이선스 전문)도 넣는다.
- 내 `data`(논문·번역·대화·설정)와 `.venv`는 들어가지 않는다.
- 레이아웃 모델 파일(`paperlens\models\*.onnx`)도 넣지 않는다. 받은 사람의 앱은 예전 모델로 분석한다(넣으려면 `--with-model`).
- 화면은 레이아웃 신고('이상해요'·'신고') 단추를 뺀 판으로 따로 빌드해 넣는다
  (`VITE_PL_REPORTS=0`, `frontend/src/release.ts`. 내 `static.zip`은 그대로).
- 받는 사람은 zip 맨 위의 `READ_ME_FIRST.txt`대로 압축을 풀고 `start.bat`(맥은 `start.command`)을 더블클릭한다.
  검은 창이 Python·Claude Code 설치와 로그인을 차례로 묻는다(`start.bat`·`start.command`, `paperlens/claude_setup.py`).
  - 안내문 원본은 윈도우용 `tools/READ_ME_FIRST.txt`, 맥용 `tools/READ_ME_FIRST-mac.txt`다.
- Python 설치 파일의 버전과 SHA-256은 `start.bat`(윈도우용)과 `start.command`(맥용 `.pkg`)에 적혀 있다.
  버전을 바꿀 때는 python.org 릴리스 페이지의 값으로 모두 바꾼다.
- `start.command`는 줄바꿈이 LF여야 하고, zip에는 실행 권한을 붙여 넣는다(`make_release.py`).

## 지킬 규칙

- 시험은 복사본 data로 한다. 실제 앱(8765)과 `data\`는 건드리지 않는다.
- 저장소 폴더로 서버를 띄우지 않는다. `static.zip`을 풀어 실제 앱 화면을 덮는다.
- `--ai`를 붙이면 실제 AI를 부른다(사용량이 든다). 안 붙이면 프로세스·HTTP 단계에서도 막는다.
- `publish.py`는 확인 없이 돌리지 않는다. 내보낸 것은 되돌릴 수 없다.
- 파이썬이 한국어를 콘솔(cp949)에 찍으면 멈출 수 있다: `PYTHONIOENCODING=utf-8`.
- 맥용 `start.command`는 LF 줄바꿈이어야 하고, zip에 실행 권한을 붙인다(`make_release.py`가 한다).
