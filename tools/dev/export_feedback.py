"""Supabase 피드백 데이터를 모델 개선용 JSONL 데이터셋으로 내보낸다.

사용:
  .venv\\Scripts\\python.exe tools\\dev\\export_feedback.py [--out <폴더>] [--status approved] [--dry-run] [--mark-exported]
  .venv\\Scripts\\python.exe tools\\dev\\export_feedback.py --from-json sample.json --out <폴더>   # 오프라인·시험용

필수 환경변수(--from-json 미사용 시):
  SUPABASE_URL               예: https://<project-ref>.supabase.co
  SUPABASE_SERVICE_ROLE_KEY  Supabase service_role 키(비공개 발췌 열람용)

출력 파일(out 폴더, id 기준 중복 건너뛰기 · append-only):
  translation_pairs.jsonl   원문(prompt) + 모델 출력(rejected) + 사용자 수정안(chosen) (SFT/DPO 학습용)
  eval_cases.jsonl          번역·요약·질문 피드백 회귀 평가 케이스 (프롬프트·모델 비교용)
  layout_feedback.jsonl     레이아웃 오류 피드백 (PaperLens_layout reports.jsonl과 호환 구조)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def fetch_from_supabase(url: str, service_key: str, status: str) -> list[dict[str, Any]]:
    base = url.rstrip("/")
    params = [
        ("select", "*"),
        ("order", "created_at.asc"),
        ("limit", "1000"),
    ]
    if status != "all":
        params.append(("training_status", f"eq.{status}"))
    endpoint = f"{base}/rest/v1/v_feedback_training_ready?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        endpoint,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Accept": "application/json",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def mark_exported(url: str, service_key: str, ids: list[str]) -> None:
    if not ids:
        return
    base = url.rstrip("/")
    in_list = ",".join(ids)
    endpoint = f"{base}/rest/v1/feedback_posts?id=in.({urllib.parse.quote(in_list, safe=',')})"
    data = json.dumps({"training_status": "exported"}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        method="PATCH",
    )
    with urllib.request.urlopen(req, timeout=20):
        pass


def _existing_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            if rec.get("id"):
                out.add(str(rec["id"]))
        except Exception:
            pass
    return out


def _append_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def export_records(rows: list[dict[str, Any]], out_dir: Path, *, dry_run: bool = False) -> dict[str, Any]:
    pairs_path = out_dir / "translation_pairs.jsonl"
    eval_path = out_dir / "eval_cases.jsonl"
    layout_path = out_dir / "layout_feedback.jsonl"

    seen_pairs = _existing_ids(pairs_path)
    seen_eval = _existing_ids(eval_path)
    seen_layout = _existing_ids(layout_path)

    new_pairs: list[dict[str, Any]] = []
    new_eval: list[dict[str, Any]] = []
    new_layout: list[dict[str, Any]] = []
    exported_ids: list[str] = []

    for r in rows:
        rid = str(r.get("id") or "")
        if not rid:
            continue
        cat = r.get("category")
        meta = {
            "feature_type": r.get("feature_type"),
            "view_mode": r.get("view_mode"),
            "source_lang": r.get("source_lang") or "en",
            "target_lang": r.get("target_lang") or "ko",
            "academic_domain": r.get("academic_domain"),
            "segment_kind": r.get("segment_kind"),
            "rating": r.get("rating"),
            "sentiment": r.get("sentiment"),
            "issue_tags": r.get("issue_tags") or [],
            "ai_engine": r.get("ai_engine"),
            "llm_model": r.get("llm_model"),
            "llm_effort": r.get("llm_effort"),
            "prompt_version": r.get("prompt_version"),
            "analysis_version": r.get("analysis_version"),
            "created_at": r.get("created_at"),
        }

        touched = False
        src = (r.get("source_text") or "").strip()
        out_txt = (r.get("model_output") or "").strip()
        corr = (r.get("user_correction") or "").strip()

        # 1) DPO/SFT 번역·AI 개선 쌍 (원문 + 모델 출력 + 사용자 수정안이 모두 있는 고가치 데이터)
        if cat == "translation_ai" and src and out_txt and corr and rid not in seen_pairs:
            new_pairs.append(
                {
                    "id": rid,
                    "task": r.get("feature_type") or "translate",
                    "prompt": src,
                    "context_before": (r.get("context_before") or "").strip() or None,
                    "rejected": out_txt,
                    "chosen": corr,
                    "meta": meta,
                }
            )
            seen_pairs.add(rid)
            touched = True

        # 2) 회귀 평가 케이스 (수정안이 없더라도 원문·출력·평점/태그가 있으면 평가셋으로 활용)
        if cat == "translation_ai" and (src or out_txt) and rid not in seen_eval:
            new_eval.append(
                {
                    "id": rid,
                    "task": r.get("feature_type") or "translate",
                    "source_text": src or None,
                    "model_output": out_txt or None,
                    "reference": corr or None,
                    "meta": meta,
                }
            )
            seen_eval.add(rid)
            touched = True

        # 3) 레이아웃 모델 개선 케이스 (PaperLens_layout 호환)
        lay = r.get("layout_payload")
        if cat == "layout" and isinstance(lay, dict) and rid not in seen_layout:
            new_layout.append(
                {
                    "id": rid,
                    "page": lay.get("page"),
                    "w": lay.get("w"),
                    "h": lay.get("h"),
                    "bbox": lay.get("bbox"),
                    "blocks": lay.get("blocks") or [],
                    "engine": r.get("layout_engine"),
                    "model": r.get("layout_model"),
                    "analysis_version": r.get("analysis_version"),
                    "issue_tags": r.get("issue_tags") or [],
                    "created_at": r.get("created_at"),
                }
            )
            seen_layout.add(rid)
            touched = True

        if touched:
            exported_ids.append(rid)

    if not dry_run:
        _append_jsonl(pairs_path, new_pairs)
        _append_jsonl(eval_path, new_eval)
        _append_jsonl(layout_path, new_layout)

    return {
        "translation_pairs": len(new_pairs),
        "eval_cases": len(new_eval),
        "layout_feedback": len(new_layout),
        "exported_ids": exported_ids,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Supabase 피드백 데이터를 모델 개선용 JSONL로 내보냅니다.")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[3] / "PaperLens_work" / "feedback_dataset"))
    ap.add_argument("--status", default="approved", choices=("approved", "pending", "all"))
    ap.add_argument("--from-json", default="", help="오프라인 JSON 배열 파일에서 읽기(시험용)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mark-exported", action="store_true", help="내보낸 항목의 training_status를 exported로 갱신")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if a.from_json:
        rows = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        sb_url = sb_key = ""
    else:
        sb_url = (os.environ.get("SUPABASE_URL") or "").strip()
        sb_key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not sb_url or not sb_key:
            sys.exit("SUPABASE_URL과 SUPABASE_SERVICE_ROLE_KEY 환경변수를 설정해 주세요(또는 --from-json 사용).")
        rows = fetch_from_supabase(sb_url, sb_key, a.status)

    out_dir = Path(a.out).resolve()
    res = export_records(rows, out_dir, dry_run=a.dry_run)
    print(
        f"내보내기 결과: translation_pairs={res['translation_pairs']}, "
        f"eval_cases={res['eval_cases']}, layout_feedback={res['layout_feedback']}"
        + (" (--dry-run)" if a.dry_run else f" -> {out_dir}")
    )
    if a.mark_exported and not a.dry_run and sb_url and sb_key and res["exported_ids"]:
        mark_exported(sb_url, sb_key, res["exported_ids"])
        print(f"training_status='exported' 갱신 완료: {len(res['exported_ids'])}건")


if __name__ == "__main__":
    main()
