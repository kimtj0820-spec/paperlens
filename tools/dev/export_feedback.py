"""피드백 게시판(paperlens-ai.com)의 자료를 백업하거나 모델 개선용 JSONL 데이터셋으로 내보낸다. 게시판의 관리자만 쓸 수 있다.

사용:
  .venv\\Scripts\\python.exe tools\\dev\\export_feedback.py --backup [<폴더>]   # 글·댓글·공감·비공개 자료 전부(JSON)와 이미지. 이미 받은 이미지는 건너뛴다
  .venv\\Scripts\\python.exe tools\\dev\\export_feedback.py [--out <폴더>] [--status approved] [--dry-run] [--mark-exported]
  .venv\\Scripts\\python.exe tools\\dev\\export_feedback.py --from-json <백업 파일> --out <폴더>   # 받아 둔 백업에서(인터넷 없이)

환경 변수:
  PAPERLENS_FEEDBACK_ADMIN  관리자 키(--from-json이 아니면 필수. 명령줄 인자로는 받지 않는다)
  PAPERLENS_FEEDBACK_URL    게시판 주소(기본 https://paperlens-ai.com)

출력 파일(out 폴더, id 기준 중복 건너뛰기 · append-only). '학습에 써도 좋다'고 한 글만:
  translation_pairs.jsonl   원문(prompt) + 모델 출력(rejected) + 사용자 수정안(chosen) (SFT/DPO 학습용)
  eval_cases.jsonl          번역·요약·질문 피드백 회귀 평가 케이스 (프롬프트·모델 비교용)
  layout_feedback.jsonl     레이아웃 오류 피드백 (PaperLens_layout reports.jsonl과 호환 구조)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

WORK = Path(os.environ.get("PAPERLENS_WORK") or Path(__file__).resolve().parents[3] / "PaperLens_work")
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # 옮겨 간 주소로 관리자 키를 넘기지 않는다


def call(base: str, key: str, path: str, method: str = "GET", body: dict | None = None) -> bytes:
    u = urllib.parse.urlsplit(base)
    if u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"):
        sys.exit("관리자 키를 보내므로 https 주소만 됩니다.")
    headers = {"User-Agent": "PaperLens-export", "X-PaperLens": "1", "Origin": base, "X-Admin-Secret": key, "Content-Type": "application/json"}
    req = urllib.request.Request(f"{base}/api/feedback/{path}", data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=60) as r:
        return r.read()


def backup(base: str, key: str, folder: Path) -> tuple[Path, int]:
    """(JSON 파일, 새로 받은 이미지 수). JSON은 받을 때마다 새 이름으로 쓴다"""
    raw = call(base, key, "export")
    images = folder / "images"
    images.mkdir(parents=True, exist_ok=True)
    path = folder / f"feedback-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_bytes(raw)
    new = 0
    for a in json.loads(raw)["attachments"]:
        f = images / f"{a['id']}.{EXT[a['mime']]}"
        if not f.exists():
            tmp = f.with_suffix(".tmp")
            try:
                tmp.write_bytes(call(base, key, f"attachments/{a['id']}"))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                print(f"이미지 없음(그 사이 지워짐): {a['id']}")
                continue
            tmp.replace(f)
            new += 1
    return path, new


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
    ap = argparse.ArgumentParser(description="피드백 게시판의 자료를 백업하거나 모델 개선용 JSONL로 내보냅니다.")
    ap.add_argument("--backup", nargs="?", const=str(WORK / "feedback_backup"), help="전체 백업만 하고 끝낸다(기본 폴더 PaperLens_work\\feedback_backup)")
    ap.add_argument("--out", default=str(WORK / "feedback_dataset"))
    ap.add_argument("--status", default="approved", choices=("approved", "pending", "all"))
    ap.add_argument("--from-json", default="", help="--backup으로 받아 둔 JSON 파일에서 읽기")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mark-exported", action="store_true", help="내보낸 항목의 training_status를 exported로 갱신")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    base = (os.environ.get("PAPERLENS_FEEDBACK_URL") or "https://paperlens-ai.com").strip().rstrip("/")
    key = (os.environ.get("PAPERLENS_FEEDBACK_ADMIN") or "").strip()
    if not key and not a.from_json:
        sys.exit("환경 변수 PAPERLENS_FEEDBACK_ADMIN에 관리자 키를 넣어 주세요(또는 --from-json).")
    if a.backup:
        path, new = backup(base, key, Path(a.backup).resolve())
        print(f"백업: {path} (새 이미지 {new}개)")
        return
    raw = Path(a.from_json).read_bytes() if a.from_json else call(base, key, "export")
    rows = [r for r in json.loads(raw)["posts"] if r["consent_training"] and a.status in ("all", r["training_status"])]

    out_dir = Path(a.out).resolve()
    res = export_records(rows, out_dir, dry_run=a.dry_run)
    print(
        f"내보내기 결과: translation_pairs={res['translation_pairs']}, "
        f"eval_cases={res['eval_cases']}, layout_feedback={res['layout_feedback']}"
        + (" (--dry-run)" if a.dry_run else f" -> {out_dir}")
    )
    if a.mark_exported and not a.dry_run and not a.from_json:
        for rid in res["exported_ids"]:
            call(base, key, f"posts/{rid}", "PATCH", {"training_status": "exported"})
        print(f"training_status='exported' 갱신 완료: {len(res['exported_ids'])}건")


if __name__ == "__main__":
    main()
