"""복사본에서 확인한 번역을 다른 data로 가져온다(AI를 부르지 않는다. 구독 사용량 0).

분석기를 고친 뒤 복사본에서 다시 분석·번역해 화면으로 확인한 번역을, 대상 data의 같은 문단(논문·문단 번호·원문이 모두 같음)에 넣는다.
대상의 논문이 아직 새 분석 결과로 바뀌지 않았으면 문단 번호나 원문이 달라 그 문단은 건너뛴다: 앱에서 '다시 분석'한 뒤 한 번 더 돌린다.

넣는 경우
  - 대상에 번역이 없을 때, '이전 번역'(원문이 바뀜)일 때
  - 대상 번역에 흠(한자·번역자 주석·영어로 남은 구절)이 있을 때
  - --base를 주었고 대상 번역이 그 '번역 전 복사본'의 번역과 똑같을 때: 대상은 다시 분석만 한 상태 그대로이므로(사용자가 손대지
    않음) 복사본에서 다시 번역해 확인한 것으로 바꾼다(원문 낱말이 바뀐 문단: '10 0 0 단계' → '1000 단계')
그 밖의 대상 번역은 복사본과 달라도 그대로 둔다(스냅숏 뒤에 사용자가 다시 번역한 것일 수 있다). 대상에서 번역한 적이 없는 논문은
건너뛴다. 형광펜·메모·요약·대화·읽던 자리는 건드리지 않는다.
번역을 넣은 논문은 복사본의 내부 용어 목록(terms.json)도 함께 옮긴다.

사용: .venv\\Scripts\\python.exe tools\\dev\\import_translations.py <복사본 data 폴더> <대상 data 폴더> [--base <번역 전 복사본>] [--apply]
  --base: 같은 스냅숏을 다시 분석만 하고(dryrun_reanalyze.py) 번역은 하지 않은 복사본
  --apply 없이 돌리면 무엇이 바뀔지만 보여 준다. 대상 data는 먼저 snapshot_data.py로 백업해 둔다.
"""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from paperlens.ai import flaws, texts  # noqa: E402


def rows(db: sqlite3.Connection, pid: str) -> dict:
    q = "SELECT seg_id, src_hash, ko, model, glossary_hash FROM translations WHERE paper_id=?"
    return {sid: (h, ko, model, gh or "") for sid, h, ko, model, gh in db.execute(q, (pid,))}


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}/paperlens.db?mode=ro", uri=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--base")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    src, dst = Path(a.src).resolve(), Path(a.dst).resolve()
    base = Path(a.base).resolve() if a.base else None
    if src == dst or not all((p / "paperlens.db").exists() for p in (src, dst, *([base] if base else []))):
        sys.exit("복사본과 대상 data 폴더를 확인해 주세요(서로 다른 폴더, 모두 paperlens.db가 있어야 함).")
    sdb, bdb = ro(src), ro(base) if base else None
    ddb = sqlite3.connect(dst / "paperlens.db", timeout=30)
    total = 0
    for sdir in sorted((src / "papers").iterdir()):
        pid = sdir.name
        df = dst / "papers" / pid / "structure.json"
        if not df.exists() or not (sdir / "structure.json").exists():
            continue
        segs = [s for s in json.loads(df.read_text(encoding="utf-8"))["segments"] if s.get("translatable")]
        have, want, was = rows(ddb, pid), rows(sdb, pid), rows(bdb, pid) if bdb else {}
        if not have:
            print(f"{pid[:8]} 건너뜀: 대상에서 번역한 적이 없는 논문")
            continue
        put, kept, absent = [], 0, 0
        for s in segs:
            h = texts.src_hash(s)
            c, r = want.get(s["id"]), have.get(s["id"])
            fresh = bool(r) and r[0] == h
            if not c or c[0] != h:
                absent += not fresh  # 복사본에 이 문단의 번역이 없다(문단 번호·원문이 다름): 대상에서 따로 번역해야 한다
                continue
            untouched = fresh and was.get(s["id"], ())[:2] == r[:2]  # 다시 분석만 한 상태 그대로
            if fresh and (r[1] == c[1] or not (untouched or flaws.flawed(s, r[1]) or flaws.left_english(s, r[1]))):
                kept += 1
            else:
                put.append((pid, s["id"], h, c[1], c[2], c[3], time.time()))
        print(f"{pid[:8]} 넣음 {len(put):3d}  그대로 {kept:3d}  복사본에 없음 {absent:3d}  (번역 대상 {len(segs)})")
        terms = sdir / "terms.json"
        if a.apply and put and terms.exists():
            (dst / "papers" / pid / "terms.json").write_bytes(terms.read_bytes())  # 넣은 번역이 따른 내부 용어 목록도(뒤에 대상에서 번역할 문단이 같은 용어를 쓰게)
        if a.apply and put:
            ddb.executemany("INSERT OR REPLACE INTO translations (paper_id, seg_id, src_hash, ko, model, glossary_hash, created_at) VALUES (?,?,?,?,?,?,?)", put)
        total += len(put)
    ddb.commit()
    print(f"모두 {total}문단 " + ("넣었습니다." if a.apply else "넣을 예정입니다(--apply를 붙이면 실제로 넣습니다)."))


if __name__ == "__main__":
    main()
