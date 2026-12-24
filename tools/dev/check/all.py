"""구조 정리의 기준 비교를 한 번에: 시험·타입 검사·API 목록·분석 결과·AI에 보내는 글·AI 막기·화면 사진·기능 확인을 재어 기준과 견주고 끝에 표를 찍는다.

사용: .venv\\Scripts\\python.exe tools\\dev\\check\\all.py <이름> [--quick] [--only 시험,API,분석,AI,사진,기능,체험판] [--baseline]
  <이름>      결과를 기준 폴더의 runs\\<이름>\\에 새로 쓴다(있으면 지우고)
  --quick     분석은 config.json의 대표 논문만. 빨리 볼 때만: 좁은 규칙의 변화는 놓친다(상수 다섯 개를 하나씩 바꿔 보니 둘만 잡혔다). 합격은 전체로 본다
  --only      고른 것만
  --baseline  견주지 않고 결과를 기준(baseline\\)으로 남긴다. 고른 것이 모두 통과했을 때만 기준을 바꾼다
파이썬 시험은 진짜 AI와 바깥 접속을 막고 돌린다(run_test.py). 막힌 것이 있으면 그 시험은 실패다.
시험 서버(8799)를 쓰는 사진·기능·체험판만 차례로, 나머지는 동시에 돈다. CPU는 절반까지만 쓴다(common.half_cpu).
다른 작업 폴더에서 함께 돌릴 때는 한쪽에 환경 변수 PL_PORT=8798을 준다(이름은 서로 다르게). 같은 포트로는 하나만 돌고, 시험 서버를 쓰는 부분은 서로 차례를 기다린다.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import BASE, ROOT, compare_json, half_cpu, lock_port, write_json
from compare_shots import compare_shots

HERE = Path(__file__).resolve().parent
PARTS = ["시험", "API", "분석", "AI", "사진", "기능", "체험판"]
MODES = ("cc", "api", "demo")
rows: list[tuple[str, bool, str, float]] = []
lock = threading.Lock()


def step(name: str, cmd: list, log: Path, check=None, cwd: Path = ROOT, env: dict | None = None, shell: bool = False) -> None:
    """명령 하나를 돌려 화면 글을 log에 남기고, 끝나면 check(화면 글)으로 기준과 견준다. (통과, 한 줄)"""
    t0 = time.time()
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", shell=shell)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(r.stdout, encoding="utf-8")
    ok, lines = r.returncode == 0, []
    if check:
        try:
            good, lines = check(r.stdout)
            ok = ok and good
        except Exception as e:  # noqa: BLE001 - 견주다 난 오류도 실패로 표에 남긴다
            ok, lines = False, [repr(e)]
    if r.returncode:
        lines = [f"끝난 값 {r.returncode}, {log.name}: {(r.stdout.strip().splitlines() or [''])[-1][:200]}", *lines]
    with lock:
        rows.append((name, ok, lines[0] if lines else "", time.time() - t0))
        print(f"{'통과' if ok else '실패'}  {name}  {time.time() - t0:.0f}초", *(f"\n      {x}" for x in lines[:20]), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default=",".join(PARTS))
    ap.add_argument("--baseline", action="store_true")
    a = ap.parse_args()
    want = a.only.split(",")
    if unknown := set(want) - set(PARTS):
        sys.exit(f"모르는 이름 {unknown}. 고를 수 있는 것: {PARTS}")
    if a.baseline and a.quick:
        sys.exit("기준은 --quick 없이 남긴다")
    if not re.fullmatch(r"[\w.-]*\w[\w.-]*", a.name):
        sys.exit("이름은 글자·숫자·-_.만")
    if not (BASE / "baseline").exists() and not a.baseline:
        sys.exit("기준이 없습니다. 바꾸기 전 코드에서 --baseline으로 먼저 남기세요")
    _lock = lock_port()
    if not (ROOT / "paperlens/static/index.html").exists():  # 새 작업 폴더: 화면 빌드가 pdfjs를, test_demo.py가 화면 파일을 여기서 본다(git 밖). 있으면 건드리지 않는다
        shutil.unpack_archive(ROOT / "paperlens/static.zip", ROOT / "paperlens/static")
    half_cpu()
    run, base, py = BASE / "runs" / a.name, BASE / "baseline", sys.executable
    shutil.rmtree(run, ignore_errors=True)
    logs = run / "logs"
    t0 = time.time()
    against = lambda f: (lambda _out: (True, ["견주지 않음(기준 만들기)"]) if a.baseline else f())  # noqa: E731

    def tests_same(key: str, count):
        """시험 개수가 기준보다 줄지 않았는가"""

        def check(out: str):
            n = count(out)
            write_json(run / "tests" / f"{key}.json", n)
            if a.baseline:
                return n > 0, [f"{n}개"]
            if not (base / "tests" / f"{key}.json").exists():
                return False, [f"{n}개 (기준 없음)"]
            old = json.loads((base / "tests" / f"{key}.json").read_text(encoding="utf-8"))
            return n >= old > 0, [f"{n}개 (기준 {old}개)"]

        return check

    def bytes_same(rel: str):
        def f():
            x, y = (base / rel).read_text(encoding="utf-8").splitlines(), (run / rel).read_text(encoding="utf-8").splitlines()
            if x == y:
                return True, [f"보낸 글 {len(y)}개 바이트까지 같음"]
            k = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            if k >= min(len(x), len(y)):
                return False, [f"개수 {len(x)} → {len(y)}"]
            p, q = x[k], y[k]
            c = next((i for i, (m, n) in enumerate(zip(p, q)) if m != n), min(len(p), len(q)))
            return False, [f"{k + 1}째 글({json.loads(q)['call']})이 다름: …{p[max(0, c - 30) : c + 40]!r} → …{q[max(0, c - 30) : c + 40]!r}"]

        return against(f)

    free, port = [], []  # 동시에 돌릴 것, 시험 서버를 쓰는 차례
    if "시험" in want:
        checks = lambda f: sum(1 for _ in re.finditer(r"^\w+\(\)", (ROOT / "tests" / f).read_text(encoding="utf-8"), re.M)) + (ROOT / "tests" / f).read_text(encoding="utf-8").count("assert ")  # noqa: E731
        for f in ("test_guard_and_export", "test_layout_model", "test_demo", "test_routes"):
            free.append(lambda f=f: step(f"시험 {f} (assert 수)", [py, HERE / "run_test.py", f"tests/{f}.py"], logs / f"{f}.txt", tests_same(f, lambda out: checks(f + ".py") if re.search(r"\bok\b", out) else 0)))
        free.append(lambda: step("시험 npm test", ["npm", "test"], logs / "npm.txt", tests_same("npm", lambda out: int((re.search(r"^\D*pass (\d+)", out, re.M) or [0, 0])[1])), ROOT / "frontend", shell=True))
        free.append(lambda: step("타입 검사 tsc", ["npx", "tsc", "-b"], logs / "tsc.txt", None, ROOT / "frontend", shell=True))
    if "API" in want:
        free.append(lambda: step("API 목록", [py, HERE / "routes.py", run / "api"], logs / "api.txt", against(lambda: compare_json(base / "api", run / "api"))))
    if "AI" in want:
        for m in MODES:
            f = f"ai/{m}.jsonl"
            free.append(lambda m=m, f=f: step(f"AI에 보내는 글 {m}", [py, HERE / "ai.py", m, "prompts", run / f], logs / f"ai-{m}-prompts.txt", bytes_same(f)))
            for w, label in (("block", "AI 막기"), ("control", "AI 막기 점검이 헛돌지 않음")):
                free.append(lambda m=m, w=w, label=label: step(f"{label} {m}", [py, HERE / "ai.py", m, w], logs / f"ai-{m}-{w}.txt"))
    if "분석" in want:
        free.insert(0, lambda: step("분석 결과" + (" (대표 논문)" if a.quick else ""), [py, HERE / "analysis.py", run / "analysis"] + ["--quick"] * a.quick, logs / "analysis.txt", against(lambda: compare_json(base / "analysis", run / "analysis", a.quick))))

    shots = lambda d: against(lambda: compare_shots(base / d, run / d))  # noqa: E731
    feats = lambda f: against(lambda: compare_json(base / f, run / f))  # noqa: E731
    serve = lambda name, *opt: [py, HERE / "serve.py", name, *opt, "--", "node"]  # noqa: E731
    if "사진" in want:
        port.append(lambda: step("화면 사진", serve("shots") + [HERE / "shots.mjs", run / "shots"], logs / "shots.txt", shots("shots"), env={"PL_JOBS": "12"}))
    if "기능" in want:
        port.append(lambda: step("기능 확인", serve("features", "--delay", "0.02") + [HERE / "features.mjs", run / "features/features.json"], logs / "features.txt", feats("features")))
    if "체험판" in want:
        port.append(lambda: step("체험판 사진", serve("demo", "--demo") + [HERE / "shots.mjs", run / "demo-shots"], logs / "demo-shots.txt", shots("demo-shots"), env={"PL_DEMO": "1"}))
        port.append(lambda: step("체험판 기능", serve("demo", "--demo", "--delay", "0.02") + [HERE / "features.mjs", run / "demo-features/features.json"], logs / "demo-features.txt", feats("demo-features"), env={"PL_DEMO": "1"}))

    # shortcut: 동시에 4개까지. 분석(프로세스 7개, 가장 낮은 우선순위)과 화면 사진이 함께 돌아도 사진이 밀리지 않는 수로 골랐다
    with ThreadPoolExecutor(4) as pool, ThreadPoolExecutor(1) as lane:
        jobs = [lane.submit(f) for f in port] + [pool.submit(f) for f in free]
    for j in jobs:
        j.result()

    width = max(len(r[0]) for r in rows) + 2
    print(f"\n{'=' * 60}\n{a.name}: 모두 {time.time() - t0:.0f}초")
    for name, ok, line, sec in sorted(rows):
        print(f"{'통과' if ok else '실패'} | {name:<{width}} | {sec:4.0f}초 | {line[:150]}")
    bad = [r for r in rows if not r[1]]
    print(f"{'모두 통과' if not bad else f'실패 {len(bad)}개'} ({len(rows)}개 가운데)  자세한 글: {logs}")
    if a.baseline and not bad:
        base.mkdir(exist_ok=True)
        for d in run.iterdir():
            shutil.rmtree(base / d.name, ignore_errors=True)
            shutil.copytree(d, base / d.name, copy_function=os.link)  # 같은 파일을 함께 쓴다(결과 파일은 고치지 않고 지우고 새로 쓴다)
        print(f"기준을 남김: {base}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
