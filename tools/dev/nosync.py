"""버려도 되는 시험 자료 전용: DB에 저장할 때마다 디스크 기록이 끝나기를 기다리지 않게 한다(PRAGMA synchronous=OFF).

하드디스크에서는 저장 하나에 수십 ms~몇 초가 걸려, 여러 시험이 함께 돌면 컴퓨터 전체가 밀린다. 저장되는 내용은 같다.
사용: install()을 앱보다 먼저 부르거나, nosync.py <스크립트> [인자…]로 그 스크립트를 돌린다(시험 파일을 고치지 않고).
"""

import runpy
import sqlite3
import sys
from pathlib import Path


def install() -> None:
    connect = sqlite3.connect

    def quick(*args, **kw):
        db = connect(*args, **kw)
        db.execute("PRAGMA synchronous=OFF")
        return db

    sqlite3.connect = quick


if __name__ == "__main__":
    install()
    sys.argv = sys.argv[1:]
    sys.path[0] = str(Path(sys.argv[0]).resolve().parent)
    runpy.run_path(sys.argv[0], run_name="__main__")
