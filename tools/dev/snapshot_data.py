"""실제 data를 작업 폴더에 복사한다(실제 data는 읽기만 함). 사용자 자료를 쓰기 전 백업, 시험용 복사본에 쓴다.

사용: .venv\\Scripts\\python.exe tools\\dev\\snapshot_data.py <이름> [--pdf]
  → PaperLens_work\\snapshots\\<날짜-시각>-<이름>\\
     paperlens.db(SQLite 백업 API로 안전하게), settings.json, papers\\<논문>\\structure.json 등.
     --pdf: 원문 PDF까지(시험 서버·재분석 모의 실험용 복사본)
되돌리기는 앱을 끈 뒤 손으로 한다(이 도구는 실제 data에 쓰지 않는다).
"""

import argparse
import shutil
import sqlite3
import time

from build import DATA, WORK

FILES = ["structure.json", "structure.meta.json", "keywords.json", "mathtex.json", "terms.json", "vision.json"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--pdf", action="store_true", help="원문 PDF도 복사(시험용 복사본)")
    a = ap.parse_args()
    dst = WORK / "snapshots" / f"{time.strftime('%Y%m%d-%H%M%S')}-{a.name}"
    (dst / "papers").mkdir(parents=True)
    src = sqlite3.connect(f"file:{(DATA / 'paperlens.db').as_posix()}?mode=ro", uri=True)
    out = sqlite3.connect(dst / "paperlens.db")
    src.backup(out)
    counts = [out.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("papers", "translations", "summaries")]
    out.close()
    src.close()
    shutil.copy2(DATA / "settings.json", dst)
    names = FILES + (["original.pdf"] if a.pdf else [])
    for p in (DATA / "papers").iterdir():
        if p.is_dir():
            (dst / "papers" / p.name).mkdir()
            for n in names:
                if (p / n).exists():
                    shutil.copy2(p / n, dst / "papers" / p.name / n)
    print(f"{dst}\n논문 {counts[0]}, 번역 {counts[1]}, 요약 {counts[2]}")


if __name__ == "__main__":
    main()
