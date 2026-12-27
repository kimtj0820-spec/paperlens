"""고친 것을 실제 앱에 반영한다: 화면 빌드 → paperlens\\static.zip(예전 것은 백업) → 앱 다시 켜기 → 확인.

1) 번역·요약 작업(GET /api/papers의 jobs)이나 AI 실행(서버의 자식 프로세스)이 있으면 아무것도 하지 않고 멈춘다
2) 화면 빌드 → static.zip. 바꾸기 전 static.zip은 PaperLens_work\\backups\\static.zip.<날짜-시각>
3) start.bat이 연 cmd 창만 닫고(taskkill /T /F) explorer.exe로 start.bat을 다시 연다
4) 새 화면 묶음(index-….js)과 논문 수를 확인한다

사용: .venv\\Scripts\\python.exe tools\\dev\\deploy.py            화면 빌드 + 다시 켜기
      .venv\\Scripts\\python.exe tools\\dev\\deploy.py --restart  서버(파이썬)만 고쳤을 때: 다시 켜기만
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request

from build import ROOT, WORK, build_static_zip

APP = "http://127.0.0.1:8765"


def get(path: str):
    with urllib.request.urlopen(APP + path, timeout=10) as r:
        return r.read()


def papers() -> list:
    d = json.loads(get("/api/papers"))
    return d if isinstance(d, list) else d.get("papers", [])


def processes() -> list:
    """(PID, 부모 PID, 이름, 명령 줄) 목록"""
    # 콘솔 기본 인코딩(cp949)으로 나오면 글자를 못 읽으므로 UTF-8로 내보내게 한다
    ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine | ConvertTo-Json -Compress"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8").stdout
    return [(p["ProcessId"], p["ParentProcessId"], p["Name"], p["CommandLine"] or "") for p in json.loads(out)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--restart", action="store_true", help="빌드 없이 다시 켜기만")
    a = ap.parse_args()
    procs = processes()
    launcher = [p for p in procs if p[2].lower() == "cmd.exe" and "paperlens\\start.bat" in p[3].lower()]
    servers = {p[0] for p in procs if "-m paperlens" in p[3]}
    busy = [(t["title"][:30], j.get("kind")) for t in papers() for j in (t.get("jobs") or []) if j.get("status") in ("running", "queued")]
    ai = [p[2] for p in procs if p[1] in servers and p[2].lower() not in ("python.exe", "conhost.exe")]
    if busy or ai:
        sys.exit(f"작업이 돌고 있어 멈춤(끝난 뒤 다시): 작업 {busy}, 실행 중 {ai}")
    if len(launcher) != 1:
        sys.exit(f"start.bat 창을 하나로 찾지 못함: {launcher}")
    if not a.restart:
        WORK.joinpath("backups").mkdir(parents=True, exist_ok=True)
        zip_path = ROOT / "paperlens" / "static.zip"
        shutil.copy2(zip_path, WORK / "backups" / f"static.zip.{time.strftime('%Y%m%d-%H%M%S')}")
        print("화면 빌드:", build_static_zip(zip_path))
    subprocess.run(["taskkill", "/PID", str(launcher[0][0]), "/T", "/F"], capture_output=True)
    time.sleep(2)
    subprocess.Popen(["explorer.exe", str(ROOT / "start.bat")])
    for _ in range(60):
        time.sleep(1)
        try:
            html = get("/").decode("utf-8")
            break
        except OSError:
            continue
    else:
        sys.exit("앱이 60초 안에 켜지지 않음: start.bat 창을 확인(Claude Code 로그인이 풀려 있으면 '지금 로그인할까요?'에서 기다린다)")
    js = re.search(r"index-[\w-]+\.js", html)
    print(f"다시 켬: 화면 {js.group(0) if js else '?'}, 논문 {len(papers())}편")


if __name__ == "__main__":
    main()
