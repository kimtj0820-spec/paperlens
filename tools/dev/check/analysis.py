"""분석 결과 재기: 논문마다 내 모델(own)과 예전 모델(pymupdf)로 새로 분석해 structure.json 전체와 옮기기 판단을 남긴다.

사용: analysis.py <결과 폴더> [--quick]     (dryrun_reanalyze.py를 여러 프로세스로 나눠 돌린다. CPU는 절반까지)
  --quick: config.json의 quick 논문만
결과: <논문 ID>.<엔진>.json마다 view(dryrun --view의 판단 값: how·lost·stale·migrated…, 옮기기 계획 전체, 앱이 고를 엔진 app_engine), structure.
  '앱처럼'은 app_engine 쪽 파일과 같은 분석이라 따로 다시 재지 않는다(앱과 같은 analyze_pdf(엔진, 처음 쓴 판) 호출).
뺀 값: structure.stats.seconds(걸린 시간)뿐.
"""

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import ROOT, config, fresh_copy, half_cpu

WORKERS = 7


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    half_cpu(idle=True)
    t0 = time.time()
    data = fresh_copy(f"analysis-{a.out.name}-{os.getpid()}")
    db = sqlite3.connect(data / "paperlens.db")
    db.execute("PRAGMA journal_mode=WAL")  # 여러 프로세스가 함께 열 수 있게 미리
    pages = dict(db.execute("SELECT id, pages FROM papers"))
    db.close()
    if a.quick:
        pages = {k: pages[k] for k in config()["quick"]}
    shutil.rmtree(a.out, ignore_errors=True)
    a.out.mkdir(parents=True)
    # 긴 논문부터 지금 가장 덜 찬 묶음에. 묶음 하나 = 프로세스 하나(엔진 하나)
    bins: list[list] = [[0, e, []] for e in ("own", "pymupdf") for _ in range(min(WORKERS * 2, len(pages)))]
    for e in ("own", "pymupdf"):
        for pid in sorted(pages, key=pages.get, reverse=True):
            b = min((b for b in bins if b[1] == e), key=lambda b: b[0])
            b[0] += pages[pid]
            b[2].append(pid)

    def run(b):
        cmd = [sys.executable, str(ROOT / "tools/dev/dryrun_reanalyze.py"), str(data), "--view", "--layout", b[1], "--ids", ",".join(b[2]), "--out", str(a.out)]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        return r.returncode, r.stderr

    with ThreadPoolExecutor(WORKERS) as pool:
        bad = [err for code, err in pool.map(run, sorted(bins, key=lambda b: -b[0])) if code]
    n = len(list(a.out.glob("*.json")))
    shutil.rmtree(data, ignore_errors=True)
    print(f"논문 {len(pages)}편, 분석 {n}개, {time.time() - t0:.0f}초")
    if bad or n != 2 * len(pages):
        sys.exit("분석 실패:\n" + "\n".join(e[-1500:] for e in bad))


if __name__ == "__main__":
    main()
