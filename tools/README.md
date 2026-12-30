# tools/ (개발·배포 도구)

파이썬은 늘 `.venv\Scripts\python.exe`. 작업 폴더는 저장소 밖 `..\PaperLens_work\`(환경 변수 `PAPERLENS_WORK`).
각 도구의 인자는 파일 머리글에 있다.

## 자료를 다루는 도구 (`dev/`)

| 도구 | 하는 일 |
|---|---|
| `snapshot_data.py <이름> [--pdf]` | 실제 data를 작업 폴더로 백업·복사(data는 읽기만) |
| `test_server.py <복사본> [--build] [--ai] [--fake-ai]` | 복사본 data로 시험 서버(기본 포트 8799). 기본은 AI를 막고, 피드백 게시판도 진짜 paperlens-ai.com에 잇지 않는다(이어 보려면 `--demo --port 8798` 서버를 함께 켜고 `PAPERLENS_FEEDBACK_URL=http://127.0.0.1:8798`) |
| `dryrun_reanalyze.py <복사본>` | 다시 분석 모의 실험: 버려지는 번역·다시 번역할 문단 수 |
| `import_translations.py <복사본> <대상>` | 복사본에서 확인한 번역을 같은 문단에 넣기(AI 없음) |
| `remap_marks.py <새 번역> <대상> --base <전>` | 다시 번역한 문단의 형광펜 자리 옮기기(AI) |
| `vision_probe.py --pdf <PDF> --pages 1,3 [--dry]` | Vision 모드 실험: 쪽을 그림으로 바꿔 읽히고 원래 글과 견줌(글자 오류율·번호 뒤바뀜·시간·토큰). `--dry` 없으면 AI를 부른다 |
| `deploy.py [--restart]` | 화면 빌드 → `static.zip` → 앱 다시 켜기(작업·AI 실행 중이면 멈춤) |
| `build.py` | 도구가 함께 쓰는 화면 빌드(`build_static_zip`) |
| `export_feedback.py [--backup]` | 피드백 게시판의 전체 백업(글·댓글·이미지) 또는 모델 개선용 JSONL. 관리자 키는 환경 변수 `PAPERLENS_FEEDBACK_ADMIN`으로만 |

그 밖: `fake_ai.py`(가짜 AI와 막기, Vision 모드의 조각 읽기 답 포함), `nosync.py`(시험 DB 빠르게), `landing_shots.js`(소개 화면 사진), `feature_shots.mjs`(기능 페이지의 영상·사진과 공유 그림 og, 포트는 `PL_URL`), `feature_cam.mjs`(그 촬영 틀: 시간을 멈추고 한 장씩 찍어 ffmpeg로 묶음).

## 전체 확인 (`dev/check/`)

`all.py <이름> [--quick] [--only 시험,API,분석,AI,사진,기능,체험판] [--baseline]`이 시험·API 목록·분석 결과·
AI에 보내는 글·AI 막기·화면 사진·기능 확인을 재어 기준과 견준다. 구조를 옮길 때 '전과 같은가'를 보는 도구다.
눌러 볼 순서는 [FEATURES.md](dev/check/FEATURES.md)와 [FEATURES-library.md](dev/check/FEATURES-library.md). 두 작업 폴더에서 함께 돌릴 때는 한쪽에 `PL_PORT=8798`.

`pages.py <주소>`는 웹 체험판의 공개 페이지를 검색 로봇처럼(자바스크립트 없이) 받아 제목·설명·본문·언어 짝·FAQ 답·링크·404·`sitemap.xml`·네이버 소유 확인 파일을 본다.
시험 서버에도, 배포한 뒤 `https://paperlens-ai.com`에도 쓴다. 틀리면 어느 주소의 무엇인지 찍고 1로 끝난다.

## 배포 도구

| 도구 | 하는 일 |
|---|---|
| `make_release.py [--with-model] [--fixed-names]` | 윈도우·맥 설치 zip(공개 저장소에서도 같은 내용). 배포판 화면은 신고 단추 없이 따로 빌드 |
| `installer/build_installer.py [--stage-only]` | 윈도우 설치 파일 `dist\PaperLens-Setup.exe`(아래 '윈도우 설치 파일') |
| `installer/smoke.py <설치 폴더>` | 설치된 폴더를 임시 자료로 켜 샘플 PDF 분석까지 확인 |
| `publish.py [--push]` | 공개해도 되는 파일만 공개 저장소로. 빼는 목록은 `EXCLUDE`, 개인 정보 검사 `scan` |
| `make_sample_pdf.py` | 체험판 샘플 논문 |
| `public/` | 공개 저장소의 루트에 놓을 파일 |

## 태그로 자동 릴리스 (공개 저장소의 GitHub Actions)

공개 저장소에 `v<__version__>`(시험은 `v…-rc.1`) 태그를 올리면 `public/.github/workflows/release.yml`이
버전 확인 → 시험 → `PaperLens-Setup.exe`·zip 두 개·`SHA256SUMS.txt` 빌드 → 릴리스까지 한다.
릴리스 글은 `public/.github/release-notes.md`.

- 모델은 git에 없어 공개 저장소의 릴리스 `model-full-v4`(prerelease)에서 받고 `layout.json`의 SHA-256과 맞춰 본다.
  그 릴리스를 먼저 올려 둬야 한다(모델 판을 바꾸면 `model-<판>`도 새로).
- 자동 시험은 모델을 쓰는 것만 모델을 받는다. 새 시험이 모델을 쓰면 `release.yml`의 목록에 더하고, 태그 전에 `publish.py --out <빈 폴더>`로 뽑은 폴더에서 돌려 본다(내 PC에는 모델이 있어 드러나지 않는다).
- 워크플로 파일이 바뀐 것을 `publish.py --push`로 올리려면 GitHub 로그인에 `workflow` 권한이 있어야 한다.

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

## 윈도우 설치 파일 (`installer/`)

공식 Python embeddable + 패키지 + 앱 + 화면 + 모델을 `PAPERLENS_WORK\installer\stage`에 설치될 모습 그대로 만들고(`build_installer.py`),
Inno Setup 6으로 묶는다(`paperlens.iss`). 파이썬 3.13, `frontend`의 `npm ci`, 모델 파일이 먼저 있어야 한다.

- 패키지 버전은 `constraints.txt`에 모두 고정한다. `requirements.txt`를 바꾸면 여기도 고친다(빠지면 빌드가 멈춘다).
- pywebview(창)는 `requirements-desktop.txt`에만 있다. 딸린 `proxy_tools`는 PyPI에 wheel이 없어 빌드 때 만들고, .NET·다른 CPU용 DLL은 import 표 검사에서 뺀다(`OTHER_ARCH`).
- `msvcp140.dll` 등은 빌드 PC의 Visual Studio Redist, 없으면 SHA-256을 고정한 Microsoft 공식 `vc_redist.x64.exe`에서 꺼낸다(실행 안 함).
  모든 dll·pyd의 import 표를 읽어 빠진 DLL이 있으면 멈춘다.
- `paperlens.iss`의 `AppId`는 바꾸지 않는다. 손대는 것은 `python\`·`site-packages\`·`app\`(과 그 `.old`)뿐이고 자료 폴더는 건드리지 않는다.
- 덮어 설치할 때는 세 폴더를 `.old`로 옮겨 두고, 성공하면 지우고 실패·취소하면 되돌린다. 파일이 잡혀 못 옮기면 아무것도 안 바꾸고 멈춘다.
  `app\installed`는 `[Files]`에서 **맨 나중에** 깐다(이것이 있으면 세 폴더가 온전하다는 뜻이라, 차례를 바꾸지 않는다).
- 묻지 않고 설치할 때는 `/VERYSILENT /SUPPRESSMSGBOXES`(업데이트 버튼은 진행 창이 보이는 `/SILENT`). 설치 파일은 한 번에 하나만 돈다(`SetupMutex`). 앱이 작업 중이거나 못 끄면 종료 코드 7로 멈춘다.
  `/RELAUNCH=1`(업데이트 버튼)이면 끝에 앱을 켠다. 앱을 끈 뒤 실패해도 켜고, 작업 중이라 멈춘 때는 켜지 않는다.
- 만든 Setup.exe는 내가 쓰는 PC에서 시험하지 않는다. `smoke.py --setup`은 GitHub Actions나 샌드박스에서만.
  설치·덮어 설치·업데이트 버튼(성공, 작업 중, 실패 두 가지)·제거를 본다. `--real-download`를 붙이면 공개된 최신 판을 GitHub에서 진짜로 받아 설치한다(인터넷 필요).
