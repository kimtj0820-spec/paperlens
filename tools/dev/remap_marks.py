"""번역 글에 칠한 형광펜·밑줄·질문 자리를 새 번역 글로 옮긴다(import_translations.py로 번역을 바꾸기 전에 미리 보고, 바꾼 뒤 --apply).

형광펜·밑줄(marks의 kind와 상관없이 번역 글 조각 ko가 있는 것 모두)은 문단과 '칠한 글'(빈칸 뺀 글 + 앞 16글자)로 기억하므로, 그 문단을 다시 번역하면 글이 달라져 자리를 잃는다.
옛 번역에서 칠한 부분을 표시해 새 번역과 함께 AI(내 Claude 구독)에게 주고, 새 번역에서 같은 뜻의 부분을 그대로 옮겨 적게 한 뒤,
그 글이 새 번역에 정말 있을 때만 바꾼다(없으면 그대로 두고 알려 줌).

사용: .venv\\Scripts\\python.exe tools\\dev\\remap_marks.py <새 번역이 든 복사본 data> <대상 data> --base <번역 전 복사본> [--apply]
  --base: 대상의 번역이 이것과 같을 때만 '바뀔 문단'으로 본다(import_translations.py와 같은 기준)
  --apply 없이: 옮길 자리를 AI로 찾아 보여 주고 remap_plan.json에 적는다. --apply: 대상 번역이 이미 새 번역으로 바뀐 문단만, 적어 둔 자리로 바꾼다.
대상 data는 먼저 snapshot_data.py로 백업해 둔다.
"""

import argparse
import asyncio
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from paperlens import config  # noqa: E402
from paperlens.ai import cc_engine as cc, client  # noqa: E402
from paperlens.ai.texts import KO_PRE_LEN as PRE_LEN, KO_SKIP_RE as SKIP, flat_index, visible_ko as visible  # noqa: E402,F401  (화면 글 기준은 서버와 같은 것을 쓴다)

SYSTEM = """You map a highlighted span from an old Korean translation of a paragraph to the new Korean translation of the same paragraph.
In OLD, the highlighted span is between ⟦ and ⟧. Find the part of NEW that says the same thing (the same content, about the same extent).
Output only that part, copied character for character from NEW as one contiguous piece. No quotes, no explanation."""


def locate(flat: str, q: str, pre: str) -> int:
    best = -1
    i = flat.find(q)
    while i >= 0:
        if best < 0:
            best = i
        if pre and flat[max(0, i - len(pre)) : i] == pre:
            return i
        i = flat.find(q, i + 1)
    return best


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}/paperlens.db?mode=ro", uri=True)


async def ask(exe: str, old_marked: str, new: str) -> str:
    text, _, _ = await cc.run(exe, "sonnet", "", SYSTEM, f"OLD:\n{old_marked}\n\nNEW:\n{new}")
    return (text or "").strip().strip("\"'“”")


async def plan(src: Path, dst: Path, base: Path) -> dict:
    exe = client.ensure_subscription(config.load_settings())
    sdb, ddb, bdb = ro(src), ro(dst), ro(base)
    tr = lambda db, pid, sid: (db.execute("SELECT ko FROM translations WHERE paper_id=? AND seg_id=?", (pid, sid)).fetchone() or [None])[0]  # noqa: E731
    out: dict = {}
    for mid, pid, aj in ddb.execute("SELECT id, paper_id, anchor_json FROM marks ORDER BY id"):
        a = json.loads(aj or "{}")
        parts = a.get("ko") or []
        if not parts:
            continue
        segs = {s["id"]: s for s in json.loads((dst / "papers" / pid / "structure.json").read_text(encoding="utf-8"))["segments"]}
        new_parts, quotes, changed = [], [], False
        for p in parts:
            old, new, was = tr(ddb, pid, p["seg"]), tr(sdb, pid, p["seg"]), tr(bdb, pid, p["seg"])
            seg = segs.get(p["seg"])
            if not (old and new and seg) or old != was or new == old:
                new_parts.append(p)
                continue
            for math_text in (False, True):
                ov, nv = visible(seg, old, math_text), visible(seg, new, math_text)
                of, oi = flat_index(ov)
                k = locate(of, p["q"], p.get("pre", ""))
                if k >= 0:
                    break
            if k < 0:
                print(f"  {mid} {pid[:4]} {p['seg']}: 옛 번역에서 칠한 글을 못 찾음 — 그대로 둠")
                new_parts.append(p)
                continue
            a0, a1 = oi[k], oi[k + len(p["q"]) - 1] + 1
            got = await ask(exe, ov[:a0] + "⟦" + ov[a0:a1] + "⟧" + ov[a1:], nv)
            nf, _ = flat_index(nv)
            q = SKIP.sub("", got)
            j = locate(nf, q, "") if q else -1
            if j < 0:
                print(f"  {mid} {pid[:4]} {p['seg']}: 새 번역에서 자리를 못 찾음({got[:40]!r}) — 그대로 둠")
                new_parts.append(p)
                continue
            new_parts.append({"seg": p["seg"], "q": q, "pre": nf[max(0, j - PRE_LEN) : j]})
            quotes.append(got)
            changed = True
            print(f"  {mid} {pid[:4]} {p['seg']}: {ov[a0:a1][:50]!r} → {got[:50]!r}")
        if changed:
            # 칠한 글(노트 탭 목록에 보이는 글)은 모든 조각이 옮겨졌을 때만 새 글로
            out[str(mid)] = {"paper": pid, "ko": new_parts, "quote": " ".join(quotes) if len(quotes) == len(parts) else None, "segs": {p["seg"]: tr(sdb, pid, p["seg"]) for p in new_parts}}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--base", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    src, dst, base = Path(a.src).resolve(), Path(a.dst).resolve(), Path(a.base).resolve()
    plan_file = src / "remap_plan.json"
    if not a.apply:
        p = asyncio.run(plan(src, dst, base))
        plan_file.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"옮길 형광펜·밑줄·질문 {len(p)}개를 {plan_file}에 적었습니다(번역을 가져온 뒤 --apply).")
        return
    p = json.loads(plan_file.read_text(encoding="utf-8"))
    db = sqlite3.connect(dst / "paperlens.db", timeout=30)
    done = 0
    for mid, m in p.items():
        # 대상 번역이 계획 때의 새 번역과 같은 문단만(가져오기가 끝난 문단)
        if any((db.execute("SELECT ko FROM translations WHERE paper_id=? AND seg_id=?", (m["paper"], s)).fetchone() or [None])[0] != ko for s, ko in m["segs"].items()):
            print(f"  {mid}: 번역이 아직 바뀌지 않았거나 달라 건너뜀")
            continue
        row = db.execute("SELECT anchor_json FROM marks WHERE id=?", (int(mid),)).fetchone()
        if not row:
            continue
        anchor = json.loads(row[0] or "{}")
        anchor["ko"] = m["ko"]
        db.execute("UPDATE marks SET anchor_json=?, quote=COALESCE(?, quote) WHERE id=?", (json.dumps(anchor, ensure_ascii=False), m["quote"], int(mid)))
        done += 1
    db.commit()
    print(f"형광펜·밑줄·질문 {done}개의 자리를 새 번역으로 옮겼습니다.")


if __name__ == "__main__":
    main()
