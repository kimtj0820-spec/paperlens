"""재분석 모의 실험: 복사본 data에서, 분석기 판(ANALYSIS_VERSION)을 올렸을 때 앱이 켜지며 하는 일을 그대로 해 본다.

번역이 있는 논문은 server.analyze_jobs.start_layout_upgrade와 같은 판단(버려지는 번역이 없고 migrate.acceptable이면 새 결과로 바꾸고
번역·요약 번호를 옮김, 아니면 겹쳐 보기 정보만 보충), 번역이 없는 논문은 새 결과로 바꾼다. AI는 부르지 않는다.
복사본에 결과를 쓰므로, 다시 해 보려면 복사본을 새로 만든다(snapshot_data.py <이름> --pdf).

사용: .venv\\Scripts\\python.exe tools\\dev\\dryrun_reanalyze.py <복사본 data 폴더> [--version 19] [--model <판>]
  --version: 올릴 판(기본: 지금 판 + 1). 지금 코드의 분석기로 분석한다.
  --only <논문 ID>: 그 논문만, 판과 상관없이(그 논문만 '다시 분석'할 때 미리 보기. force와 같게 새 결과로 바꾼다)
  --layout own|pymupdf: 이 엔진으로 분석(기본: 앱처럼 논문마다 처음 쓴 엔진, analyze.engine_for)
  --model <판>: 내 모델로 분석하는 논문을 이 판(layout.json)으로(기본: 앱처럼 논문마다 처음 쓴 판). 새 판으로 바꾸면 lost·stale이 얼마인지 보기
  --ids <ID,ID,…>: 그 논문들만(--only와 달리 판단은 앱이 켜질 때와 같다. 여러 프로세스로 나눠 돌릴 때)
  --out <폴더>: 새 분석 결과 전체와 판단 값을 논문마다 <ID>.<엔진>.json으로도 남긴다(걸린 시간 빼고. tools/dev/check가 견주는 데 씀)
  --view: 복사본에 아무것도 쓰지 않고 보기만(how·lost 등은 바꿨다면 어떻게 됐을지, shown은 지금 보이는 번역 수만)
논문마다 한 줄: how(adopted=새 결과 / layout-only=예전 문단 유지), lost(버려지는 번역), stale('이전 번역' = 다시 번역 필요),
migrated(수식 조각 등을 고쳐 옮긴 번역), textchanged(원문 글이 바뀐 문단), shown(보이는 번역 수 전→후), summary_same, bad_cites(요약 근거가 없는 문단을 가리킴).
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from build import DATA, ROOT


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--version", type=int)
    ap.add_argument("--only")
    ap.add_argument("--layout", choices=["own", "pymupdf"])
    ap.add_argument("--model")
    ap.add_argument("--view", action="store_true")
    ap.add_argument("--ids", type=lambda t: set(t.split(",")))
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    data = Path(a.data_dir).resolve()
    if data == DATA.resolve() or not (data / "paperlens.db").exists():
        sys.exit(f"복사본 data 폴더가 아닙니다: {data}")
    os.environ["PAPERLENS_DATA_DIR"] = str(data)
    sys.path.insert(0, str(ROOT))
    from paperlens import config, segmarks, server
    from paperlens.analysis import analyze, common, migrate, reanalyze

    assert config.DATA_DIR.resolve() == data, config.DATA_DIR  # 실제 data에는 절대 쓰지 않는다
    common.ANALYSIS_VERSION = a.version or common.ANALYSIS_VERSION + 1
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    for p in st.list_papers():
        pid = p["id"]
        if (a.only and pid != a.only) or (a.ids and pid not in a.ids):
            continue
        if not a.only and (p["status"] != "ready" or (p.get("analysisVersion") or 0) >= common.ANALYSIS_VERSION):
            continue
        cur = st.load_structure(pid)
        before_shown = server.analyze_jobs._translated_count(pid, cur)
        summ_before = (st.get_summary(pid) or {}).get("markdown") or ""
        t0 = time.time()
        vision = st.pdf_path(pid).parent / "vision.json"  # 그림에서 되살린 쪽이 있으면 앱처럼 함께 넣는다(옛 모델로 돌리라고 하면 빼고)
        restored = json.loads(vision.read_text(encoding="utf-8")).get("pages") if vision.is_file() and a.layout != "pymupdf" else None
        engine = a.layout or analyze.engine_for(cur, restored)
        model = (a.model or (cur.get("layout") or {}).get("model")) if engine == "own" else None
        result = analyze.analyze_pdf(str(st.pdf_path(pid)), None, lambda: False, engine=engine, model=model, restored=restored)
        saved = json.dumps({**result, "stats": {k: v for k, v in result["stats"].items() if k != "seconds"}}, ensure_ascii=False) if a.out else ""  # 아래 판단이 result를 고치기 전에
        mapping = reanalyze.segment_mapping(cur, result)
        plan = server.analyze_jobs._plan_translations(pid, cur, result, mapping)
        lost = server.analyze_jobs._lost_translations(pid, plan)
        old_text = {s["id"]: s["text"] for s in cur["segments"]}
        changed = sum(1 for s in result["segments"] if s["id"] in old_text and s["text"] != old_text[s["id"]])
        adopt = bool(a.only or (not lost and migrate.acceptable(plan, before_shown)))
        if a.view:
            row = dict(title=p["title"][:40], layout=engine, model=model, how="adopted" if adopt else "layout-only", lost=lost, kept=plan["kept"],
                       migrated=plan["migrated"], stale=plan["stale"], stale_ids=plan["stale_ids"][:8], textchanged=changed, shown_before=before_shown)
            if a.out:
                full = {**row, "stale_ids": plan["stale_ids"], "plan": plan, "mapping": mapping, "app_engine": analyze.engine_for(cur, restored)}
                (a.out / f"{pid}.{engine}.json").write_text(f'{{"view": {json.dumps(full, ensure_ascii=False, default=sorted)},\n"structure": {saved}}}', encoding="utf-8")
            print(json.dumps({**row, "sec": round(time.time() - t0, 1)}, ensure_ascii=False), flush=True)
            continue
        if adopt:
            server.analyze_jobs._keep_user_title(cur, result)
            st.save_structure(pid, result)
            if any(k != v for k, v in plan["mapping"].items()) or plan["rows"]:
                st.remap_segments(pid, plan["mapping"], plan["rows"])
            st.update_paper(pid, analysis_version=result["version"], pages=result["pageCount"])
            how = "adopted"
        else:
            reanalyze.merge_layout(cur, result, str(st.pdf_path(pid)))
            cur["upgradeTried"] = common.ANALYSIS_VERSION
            st.save_structure(pid, cur)
            how = "layout-only"
        now = st.load_structure(pid)
        summ_after = (st.get_summary(pid) or {}).get("markdown") or ""
        ids_now = {s["id"] for s in now["segments"]}
        bad = [x for c in segmarks.MARK_RE.findall(summ_after) for x, _ in segmarks.items(c) if x not in ids_now]
        row = dict(
            title=p["title"][:40], ver=p.get("analysisVersion"), layout=engine, model=model, how=how, lost=lost, kept=plan["kept"], migrated=plan["migrated"],
            stale=plan["stale"], stale_ids=plan["stale_ids"][:8], textchanged=changed, shown=f"{before_shown}->{server.analyze_jobs._translated_count(pid, now)}",
            summary_same=summ_before == summ_after, bad_cites=len(bad), sec=round(time.time() - t0, 1),
        )
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
