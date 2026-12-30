# tests/ (서버 쪽 시험)

pytest가 아니라 파일 맨 아래에서 함수를 차례로 부르는 스크립트다. 끝에 `ok`가 찍히면 통과.
**새 점검은 함수를 만들고 맨 아래 목록에 더한다.** 모두 임시 data를 쓰고 AI를 부르지 않는다.

| 파일 | 보는 것 |
|---|---|
| `test_guard_and_export.py` | 접속 허용 규칙, 설치판(자료 폴더·탐색기 연결·끄기), 번역본 PDF, 분석 규칙, 번역 옮기기, 폴더, 표시, 대화 |
| `test_routes.py` | 화면이 부르는 주소마다 되는 길과 틀린 값의 답, 시작과 끝(가짜 AI, 바깥 인터넷 막음). Vision 모드 부분은 `paperlens\models\full-v4.onnx`가 있어야 돈다 |
| `test_layout_model.py` | 내 레이아웃 모델 길. `paperlens\models\full-v4.onnx`가 있어야 돈다 |
| `test_restore.py` | 스캔·글꼴 깨진 쪽 판정, 쪽 그림에서 읽은 글로 되살리는 길(읽은 글은 손으로 넣음). 모델 파일이 있어야 돈다 |
| `test_vision.py` | Vision 모드의 AI 호출: 번호대로 받기, 의심 조각 다시 묻기, 거절·한도, 꾸밈 표시 벗기기(가짜 AI) |
| `test_demo.py` | 웹 체험판: 방문자 나누기, 허용 목록, 한도, 청소, 공개 페이지 주소(화면 파일은 가짜), 피드백 게시판의 저장·권한·상한·관리자 |

```
.venv\Scripts\python.exe tests\test_guard_and_export.py
.venv\Scripts\python.exe tests\test_routes.py
.venv\Scripts\python.exe tools\dev\check\run_test.py tests\test_demo.py   # 진짜 AI·인터넷을 막고 돌리기
```

`test_guard_and_export.py`는 위 표의 것 말고도 수식 낱말 고르기, 엑셀·Markdown 내보내기, 요약 한꺼번에 만들기,
논문 키워드, 새 버전 확인 규칙, 업데이트 설치의 받기·확인(가짜 GitHub, 설치 파일은 안 돌림), 폴더 제안·핵심 방법 이름·여러 논문 대화(가짜 AI·가짜 OpenAlex), 노트, 피드백 게시판의 중계(게시판 서버를 임시 data로 따로 띄워 실제로 잇는다)를 본다.

화면 쪽 시험은 `frontend/tests/`([frontend](../frontend/README.md)).

## 시험할 때 지킬 것

- 시험 서버를 저장소 폴더에서 `python -m paperlens`로 켜지 않는다. `static.zip`이 바뀌었으면 켜져 있는 앱이 쓰는
  `paperlens/static`을 지우고 다시 푼다. `tools\dev\test_server.py`를 쓴다.
- DB 복사는 SQLite 백업으로(`snapshot_data.py`). 쓰는 중인 파일을 그냥 복사하면 깨질 수 있다.
- 같은 주소의 해시만 바꾸는 이동은 페이지를 다시 읽지 않는다. 새 빌드를 볼 때는 `location.reload()`.
- 끌어다 놓기는 Playwright `dragTo`로 시험한다. 앱 안 브라우저 창의 마우스 끌기는 HTML 끌어다 놓기가 안 된다.
- 가려진 브라우저 칸에서는 부드러운 스크롤이 움직이지 않는다. `scrollTo`를 instant로 바꿔 잰다.
