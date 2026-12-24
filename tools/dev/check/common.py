"""점검 도구(tools/dev/check)가 함께 쓰는 것: 기준 폴더, 시험 자료 복사, CPU 절반만 쓰기, 두 폴더 견주기.

기준 폴더(저장소 밖, 논문 내용이 들어 있다): PaperLens_work\\restructure-baseline\\
  config.json   시험 자료 원본과 고른 논문(논문 이름은 저장소에 적지 않는다). 만드는 법은 그 기준 폴더의 README.md
  baseline\\     바꾸기 전 코드로 남긴 기준
  runs\\<이름>\\  다시 재어 본 결과, tmp\\ 잠깐 쓰는 복사본(8798이면 tmp-8798\\)
"""

import ctypes
import json
import os
import shutil
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import ROOT, WORK  # noqa: E402

BASE = WORK / "restructure-baseline"
# 시험 서버 포트. 두 작업 폴더에서 함께 돌릴 때 한쪽을 PL_PORT=8798로: 자료 복사본·앱 복사본·빌드 폴더도 포트마다 따로 쓴다
PORT = os.environ.get("PL_PORT") or "8799"
if PORT not in ("8799", "8798"):
    sys.exit(f"PL_PORT는 8799나 8798만 됩니다: {PORT}")
TMP = BASE / ("tmp" if PORT == "8799" else f"tmp-{PORT}")


def _lock(name: str, wait: int) -> sqlite3.Connection:
    """돌려준 것을 들고 있는 동안 잠긴다. 어떻게 죽어도 운영체제가 푼다(남는 .lock 파일은 잠금이 아니다). wait초 안에 못 잡으면 OperationalError"""
    db = sqlite3.connect(BASE / f"{name}.lock", timeout=wait, isolation_level=None)
    db.execute("BEGIN EXCLUSIVE")
    return db


def my_turn() -> sqlite3.Connection:
    """시험 서버와 브라우저를 쓰는 무거운 부분은 포트가 달라도 한 번에 하나만. 함께 돌면 디스크가 막혀 저마다 두 배 걸리니, 차례로 해도 늦지 않다"""
    t0 = time.time()
    try:
        turn = _lock("heavy", 7200)
    except sqlite3.OperationalError:
        sys.exit("다른 확인이 시험 서버를 두 시간 넘게 쓰고 있습니다")
    print(f"차례 기다림 {time.time() - t0:.0f}초", flush=True)
    return turn


def lock_port() -> sqlite3.Connection | None:
    """같은 포트로 확인이 둘 돌지 않게 잠근다"""
    if os.environ.get("PL_LOCKED") == PORT:  # all.py가 이미 잠그고 부른 것
        return None
    try:
        db = _lock(f"port-{PORT}", 0)
    except sqlite3.OperationalError:
        sys.exit(f"{PORT} 포트로 도는 확인이 이미 있습니다. 끝나기를 기다리거나, 다른 작업 폴더라면 PL_PORT={'8798' if PORT == '8799' else '8799'}로 돌리세요")
    os.environ["PL_LOCKED"] = PORT
    return db


def config() -> dict:
    return json.loads((BASE / "config.json").read_text(encoding="utf-8"))


def half_cpu(idle: bool = False) -> int:
    """이 프로세스와 여기서 켜는 모든 것을 논리 코어의 절반(물리 코어마다 하나)에만, 낮은 우선순위로 돌린다. 쓸 수 있는 코어 수를 돌려준다."""
    n = max(1, (os.cpu_count() or 2) // 2)
    if sys.platform == "win32":
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        me = k.GetCurrentProcess()
        if not k.SetProcessAffinityMask(me, sum(1 << (2 * i) for i in range(n))):
            raise ctypes.WinError(ctypes.get_last_error())
        k.SetPriorityClass(me, 0x40 if idle else 0x4000)  # IDLE(함께 도는 화면 사진 등에 늘 양보) 또는 BELOW_NORMAL
    return n


def fresh_copy(name: str) -> Path:
    """시험 자료 원본을 tmp\\<name>으로 새로 복사한다(원본은 읽기만). 개인 연결 설정(원격 접속·피드백 서버)은 복사본에서 비운다."""
    src, seed, dst = Path(config()["source"]), BASE / "seed", TMP / name
    if not seed.exists():  # 처음 한 번: 원본을 기준 폴더 안으로. 다 복사한 뒤 이름을 바꾸므로 여럿이 함께 시작해도 반쯤 된 것을 쓰지 않는다
        part = BASE / f"seed.{os.getpid()}"
        shutil.copytree(src, part)
        try:
            part.rename(seed)
        except OSError:  # 다른 프로세스가 먼저 만들었다
            shutil.rmtree(part)
    if dst.exists():
        shutil.rmtree(dst)
    # PDF와 structure.json은 seed의 것을 하드링크로 함께 쓴다: 앱은 PDF를 고치지 않고, 분석은 새 파일을 만들어 이름을 바꾼다(storage.save_structure).
    # 나머지는 제자리에서 고치는 것이 있어 진짜로 복사한다
    one = lambda a, b: os.link(a, b) if a.endswith((".pdf", "structure.json")) else shutil.copy2(a, b)  # noqa: E731
    with ThreadPoolExecutor(16) as ex:  # 새 파일마다 바이러스 검사를 기다리느라 하나씩 하면 1분 가까이 걸린다
        jobs = []
        shutil.copytree(seed, dst, copy_function=lambda a, b: jobs.append(ex.submit(one, a, b)))
        for j in jobs:
            j.result()
    s = json.loads((dst / "settings.json").read_text(encoding="utf-8"))
    s["remote"] = {"host": "", "users": []}
    s["feedback"] = {"url": "", "betaCode": "", "testerId": "00000000-0000-4000-8000-000000000000", "alias": ""}
    fake = BASE / "tmp" / "claude.exe"  # 빈 파일(모든 포트가 함께 쓴다): 이 PC에 Claude Code가 있든 없든 '설치됨'으로 보이게(실행은 fake_ai가 가로챈다)
    fake.parent.mkdir(exist_ok=True)
    fake.touch()
    s["claudeCode"] = {"path": str(fake)}
    write_json(dst / "settings.json", s)
    return dst


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def first_diff(a, b, at="") -> str:
    """두 JSON 값이 처음 달라지는 자리(글은 짧게). 같으면 ''"""
    if type(a) is not type(b):
        return f"{at}: {str(a)[:60]!r} → {str(b)[:60]!r}"
    if isinstance(a, dict):
        if list(a) != list(b):
            return f"{at}: 칸이 다름 {[k for k in a if k not in b][:5]} → {[k for k in b if k not in a][:5]} (같으면 차례가 다름)"
        return next((d for k in a if (d := first_diff(a[k], b[k], f"{at}.{k}"))), "")
    if isinstance(a, list):
        d = next((d for i, (x, y) in enumerate(zip(a, b)) if (d := first_diff(x, y, f"{at}[{i}]"))), "")
        return d or (f"{at}: 개수 {len(a)} → {len(b)}" if len(a) != len(b) else "")
    if a == b:
        return ""
    x, y = str(a), str(b)
    k = max(0, next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y))) - 20)  # 긴 글은 달라지는 자리부터
    return f"{at}: {x[k : k + 60]!r} → {y[k : k + 60]!r}"


def compare_json(base: Path, run: Path, partial: bool = False) -> tuple[bool, list[str]]:
    """두 폴더의 JSON을 바이트로 견준다. partial: run에 있는 것만(대표 논문만 쟀을 때). (통과, 알림 줄)"""
    a, b = ({p.name for p in d.glob("*.json")} for d in (base, run))
    lines = [f"기준에 없음: {n}" for n in sorted(b - a)] + ([] if partial else [f"이번에 없음: {n}" for n in sorted(a - b)])
    if not a or not b:
        lines.append(f"견줄 것이 없음: {base} {len(a)}개, {run} {len(b)}개")
    for n in sorted(a & b):
        x, y = (base / n).read_bytes(), (run / n).read_bytes()
        if x != y:
            lines.append(f"{n}{first_diff(json.loads(x), json.loads(y)) or ': 적는 꼴만 다름'}")
    return not lines, lines or [f"{len(b)}개 모두 같음"]
