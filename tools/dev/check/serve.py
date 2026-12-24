"""지금 소스로 화면을 빌드해 새 복사본 data로 시험 서버(8799 또는 PL_PORT, 가짜 AI)를 켜고, 준비되면 명령을 돌린 뒤 끈다. 화면 사진(shots.mjs)·기능 확인(features.mjs)이 쓴다.

사용: serve.py <이름> [--demo] [--delay 초] -- <명령…>
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from common import BASE, PORT, ROOT, TMP, fresh_copy, lock_port, my_turn


def ready() -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(f"http://127.0.0.1:{PORT}/api/health", timeout=2).status == 200
    except OSError:
        return False


def main() -> None:
    k = sys.argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--delay", default="0")
    a = ap.parse_args(sys.argv[1:k])
    _lock, _turn = lock_port(), my_turn()
    if ready():
        sys.exit(f"{PORT} 포트에 이미 서버가 있습니다. 그것부터 끄세요")
    t0 = time.time()
    if a.demo:
        data = TMP / a.name
        shutil.rmtree(data, ignore_errors=True)  # 체험판은 빈 자료에서 시작
        data.mkdir(parents=True)
    else:
        data = fresh_copy(a.name)
    copied = time.time() - t0
    cmd = [sys.executable, str(ROOT / "tools/dev/test_server.py"), str(data), "--fake-ai", "--ai-delay", a.delay, "--port", PORT]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    log = open(TMP / f"{a.name}.server.log", "w", encoding="utf-8")  # noqa: SIM115
    srv = subprocess.Popen(cmd + ["--demo"] * a.demo + ["--build"], stdout=log, stderr=log, env=env)
    try:
        t0 = time.time()
        while not ready():
            if srv.poll() is not None or time.time() - t0 > 1800:
                sys.exit("시험 서버가 켜지지 않음:\n" + (TMP / f"{a.name}.server.log").read_text(encoding="utf-8")[-2000:])
            time.sleep(0.3)
        print(f"시험 서버 준비: 복사 {copied:.0f}초, 켜기 {time.time() - t0:.0f}초", flush=True)
        code = subprocess.run(sys.argv[k + 1 :], env={**env, "PL_URL": f"http://127.0.0.1:{PORT}", "PL_BASE": str(BASE), "PL_DATA": str(data)}).returncode
    finally:
        srv.kill()
        srv.wait()
    sys.exit(code)


if __name__ == "__main__":
    main()
