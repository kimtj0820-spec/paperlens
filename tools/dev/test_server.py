"""시험 서버(기본 포트 8799): 복사본 data와 복사본 앱 코드로 띄운다. AI는 부르지 않는다(구독 사용량 0).
막기는 두 겹: 앱의 AI 호출 함수를 바꿔 끼우고(block_ai), 그것이 안 들어도 claude 실행·AI 서버 접속에서 막는다(fake_ai.py).

실제 앱(8765)과 실제 data는 건드리지 않는다. 앱 코드를 복사해 쓰는 까닭: 앱은 켤 때 paperlens\\static.zip을
paperlens\\static에 풀기 때문에, 저장소 폴더 그대로 띄우면 실제 앱의 화면 파일을 덮는다.

사용: .venv\\Scripts\\python.exe tools\\dev\\test_server.py <복사본 data 폴더> [--build] [--port 8799] [--demo]
  복사본은 snapshot_data.py <이름> --pdf 로 만든다.
  --demo: 웹 체험판 모드(PAPERLENS_MODE=demo)로 띄운다. 새 빈 폴더를 줘도 된다. --build와 함께면 체험판 화면(VITE_PL_MODE=web)으로 빌드.
  --fake-ai: 정해진 답을 돌려주는 가짜 AI(fake_ai.py)로 번역·요약·질문 등을 끝까지 돌려 본다. 진짜 AI는 부르지 않는다.
    --ai-log <파일>: AI에 보내려던 글(지시문·사용자 글·모델·effort)을 한 줄에 하나씩 적는다. --ai-delay <초>: 답 조각 사이 쉬는 시간(진행 화면 보기용)
  --build: 지금 frontend 소스로 화면을 새로 빌드해 넣는다(없으면 저장소의 static.zip 그대로).
  브라우저는 새로 고침을 강하게(주소에 ?r=숫자) 해야 새 화면을 받는다. 끝내려면 Ctrl+C 또는 그 포트의 프로세스를 끈다.
"""

import argparse
import os
import shutil
import socket
import sys
from pathlib import Path

import fake_ai
import nosync
from build import DATA, ROOT, WORK, build_static_zip


def block_ai() -> None:
    """앱의 AI 호출을 막는다. 모듈 자리가 바뀌면 여기를 고친다(정말 막히는지는 check/ai.py block이 본다)"""
    from paperlens.ai import cc_engine, client, gemini

    def no_ai(*_a, **_k):
        raise client.AIError("시험 서버: AI 호출 금지")

    cc_engine.stream = no_ai
    cc_engine.run = no_ai
    client.get_client = no_ai  # API 키 방식도 막는다
    gemini.stream = gemini.run = no_ai  # 체험판(Gemini API)도 막는다


def link_model(src: str, dst: str) -> None:
    """모델 파일(78MB)은 켤 때마다 새로 쓰지 않고 하드링크로 함께 쓴다(앱은 읽기만 한다). 다른 드라이브면 복사"""
    if src.endswith(".onnx"):
        try:
            return os.link(src, dst)
        except OSError:
            pass
    shutil.copy2(src, dst)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--port", default="8799")
    ap.add_argument("--ai", action="store_true", help="AI 호출을 막지 않는다(복사본에서 실제로 다시 번역해 볼 때. 구독 사용량이 든다)")
    ap.add_argument("--demo", action="store_true", help="웹 체험판 모드. AI는 --ai일 때 GEMINI_API_KEY로(쓴 만큼 돈이 든다)")
    ap.add_argument("--fake-ai", action="store_true")
    ap.add_argument("--ai-log")
    ap.add_argument("--ai-delay", type=float, default=0.0)
    a = ap.parse_args()
    if a.ai and a.fake_ai:
        sys.exit("--ai와 --fake-ai는 함께 쓸 수 없습니다")
    data = Path(a.data_dir).resolve()
    if data == DATA.resolve() or not (a.demo or (data / "paperlens.db").exists()):
        sys.exit(f"복사본 data 폴더가 아닙니다: {data}")
    os.environ.setdefault("PAPERLENS_FEEDBACK_URL", "http://127.0.0.1:9")  # 진짜 게시판(paperlens-ai.com)에 시험 글을 쓰지 않게. 이어 보려면 --demo 서버의 주소를 넣는다
    if a.demo:
        os.environ["PAPERLENS_MODE"] = "demo"
        os.environ.setdefault("PAPERLENS_DEMO_FEEDBACK", "1")
        if a.fake_ai:
            os.environ["GEMINI_API_KEY"] = "test-not-real"
        data.mkdir(parents=True, exist_ok=True)
    if a.port == "8765":
        sys.exit("8765는 실제 앱 포트입니다")
    with socket.socket() as s:  # 앱 복사본을 지우기 전에 본다: 이미 도는 서버의 것일 수 있다
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", int(a.port))) == 0:
            sys.exit(f"{a.port} 포트에 이미 서버가 있습니다. 그것부터 끄세요")
    mine = "" if a.port == "8799" else f"-{a.port}"  # 다른 포트로 함께 도는 시험 서버와 폴더를 나눈다
    app = WORK / f"test-app{mine}"
    shutil.rmtree(app / "paperlens", ignore_errors=True)
    shutil.copytree(ROOT / "paperlens", app / "paperlens", ignore=shutil.ignore_patterns("__pycache__", "static"), copy_function=link_model)
    if a.build:
        print("화면 빌드:", build_static_zip(app / "paperlens" / "static.zip", {"VITE_PL_MODE": "web"} if a.demo else None, WORK / f"build{mine}" / "static"))
    os.environ["PAPERLENS_DATA_DIR"] = str(data)
    sys.path.insert(0, str(app))
    sys.argv = ["paperlens", "--port", a.port, "--no-browser"]
    nosync.install()
    from paperlens import __main__ as entry

    if not a.ai:
        fake_ai.install(answer=a.fake_ai, log=a.ai_log, delay=a.ai_delay)
        if not a.fake_ai:
            block_ai()
    print(f"시험 서버 http://127.0.0.1:{a.port}  data={data}")
    entry.main()


if __name__ == "__main__":
    main()
