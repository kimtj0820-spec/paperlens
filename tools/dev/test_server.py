"""시험 서버(기본 포트 8799): 복사본 data와 복사본 앱 코드로 띄운다. AI는 부르지 않는다(구독 사용량 0).

실제 앱(8765)과 실제 data는 건드리지 않는다. 앱 코드를 복사해 쓰는 까닭: 앱은 켤 때 paperlens\\static.zip을
paperlens\\static에 풀기 때문에, 저장소 폴더 그대로 띄우면 실제 앱의 화면 파일을 덮는다.

사용: .venv\\Scripts\\python.exe tools\\dev\\test_server.py <복사본 data 폴더> [--build] [--port 8799] [--demo]
  복사본은 snapshot_data.py <이름> --pdf 로 만든다.
  --demo: 웹 체험판 모드(PAPERLENS_MODE=demo, PLAN-web-demo.md)로 띄운다. 새 빈 폴더를 줘도 된다. --build와 함께면 체험판 화면(VITE_PL_MODE=web)으로 빌드.
  --build: 지금 frontend 소스로 화면을 새로 빌드해 넣는다(없으면 저장소의 static.zip 그대로).
  브라우저는 새로 고침을 강하게(주소에 ?r=숫자) 해야 새 화면을 받는다. 끝내려면 Ctrl+C 또는 그 포트의 프로세스를 끈다.
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

from build import DATA, ROOT, WORK, build_static_zip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--port", default="8799")
    ap.add_argument("--ai", action="store_true", help="AI 호출을 막지 않는다(복사본에서 실제로 다시 번역해 볼 때. 구독 사용량이 든다)")
    ap.add_argument("--demo", action="store_true", help="웹 체험판 모드. AI는 --ai일 때 GEMINI_API_KEY로(쓴 만큼 돈이 든다)")
    a = ap.parse_args()
    data = Path(a.data_dir).resolve()
    if data == DATA.resolve() or not (a.demo or (data / "paperlens.db").exists()):
        sys.exit(f"복사본 data 폴더가 아닙니다: {data}")
    if a.demo:
        os.environ["PAPERLENS_MODE"] = "demo"
        data.mkdir(parents=True, exist_ok=True)
    if a.port == "8765":
        sys.exit("8765는 실제 앱 포트입니다")
    app = WORK / "test-app"
    shutil.rmtree(app / "paperlens", ignore_errors=True)
    shutil.copytree(ROOT / "paperlens", app / "paperlens", ignore=shutil.ignore_patterns("__pycache__", "static"))
    if a.build:
        print("화면 빌드:", build_static_zip(app / "paperlens" / "static.zip", {"VITE_PL_MODE": "web"} if a.demo else None))
    os.environ["PAPERLENS_DATA_DIR"] = str(data)
    sys.path.insert(0, str(app))
    sys.argv = ["paperlens", "--port", a.port, "--no-browser"]
    from paperlens import __main__ as entry, ai, cc_engine, gemini

    def no_ai(*_a, **_k):
        raise ai.AIError("시험 서버: AI 호출 금지")

    if not a.ai:
        cc_engine.stream = no_ai
        cc_engine.run = no_ai
        ai.get_client = no_ai  # API 키 방식도 막는다
        gemini.stream = gemini.run = no_ai  # 체험판(Gemini API)도 막는다
    print(f"시험 서버 http://127.0.0.1:{a.port}  data={data}")
    entry.main()


if __name__ == "__main__":
    main()
