"""PDF 구조 분석.

PyMuPDF Layout(문서 레이아웃 인식 모델)으로 영역 종류와 읽기 순서를 얻고,
텍스트는 직접 추출해 다음을 처리한다.

- 다단 편집의 읽기 순서, 단/페이지를 넘어가는 문단 이어 붙이기
- 제목·소제목·문단·목록·캡션·각주·수식·표·그림·머리말/꼬리말·참고문헌 구분
- 인라인 수식(<m>), 위/아래 첨자(<sup>/<sub>) 보존
- 스캔 페이지, 깨진 글꼴(텍스트 추출 불가) 감지

결과는 JSON으로 저장되어 화면(대조 보기)과 AI 작업에서 함께 쓰인다.
"""

from __future__ import annotations

import collections
import logging
import os
import re
import time
from typing import Callable, Optional

import pymupdf

from . import common, quality  # 바꿔 끼우는 값(ANALYSIS_VERSION, LAYOUT_VERSION)은 이 모듈을 거쳐 읽는다
from .common import AnalysisCancelled, PageRaw
from .outline import build_toc
from .own_model import _own_info
from .page_raw import analyze_page_raw
from .postprocess import postprocess
from .rich_text import Dehyphenator

log = logging.getLogger("paperlens.pdf")

DEFAULT_ENGINE = os.environ.get("PAPERLENS_LAYOUT", "own")  # 새 논문을 분석할 엔진(own = 내 모델, 관문 3 통과 2026-12-08부터 기본 / pymupdf = 옛 모델)


def engine_for(old: Optional[dict], restored: Optional[dict] = None) -> str:
    """이 논문을 분석할 엔진: 처음이면 기본 엔진, 예전 분석 결과가 있으면 그때 쓴 엔진(layout 기록이 없으면 지금 모델).
    그래서 한 논문 안에서 두 모델의 결과가 섞이지 않고(merge_layout도 같은 엔진의 결과끼리), 기본값을 바꿔도 이미 번역한 논문은 그대로다.
    그림에서 되살린 쪽(restored)이 있으면 늘 내 모델: 저장된 상자가 내 모델의 것이라 옛 길에는 넣을 수 없다(옛 길의 스캔 쪽에는 상자도 없다)."""
    if restored:
        return "own"
    return DEFAULT_ENGINE if not old else (old.get("layout") or {}).get("engine", "pymupdf")


def analyze_for(path: str, old: Optional[dict], progress=None, cancelled=None, restored: Optional[dict] = None) -> Optional[dict]:
    """engine_for(old, restored)로 분석한다. restored: vision.json의 pages(그림에서 되살린 쪽들). 내 모델 길이 실패하면(모델 파일 없음·깨짐 등) 새 논문은 지금 모델로 다시 하고(결과에 layout이 없어
    지금 모델로 기록됨), 이미 내 모델로 분석한 논문은 None: 다시 분석하지 않고 그대로 둔다(지금 모델로 바뀌면 번역이 버려진다)."""
    engine = engine_for(old, restored)
    # 내 모델로 분석했던 논문은 그때의 판으로(그 판이 layout.json에 없거나 파일이 없으면 아래에서 None: 그대로 둔다)
    model = (old.get("layout") or {}).get("model") if old and engine == "own" else None
    try:
        return analyze_pdf(path, progress, cancelled, engine=engine, model=model, restored=restored)
    except AnalysisCancelled:
        raise
    except Exception:
        if engine != "own":
            raise
        log.exception("own layout failed: %s", path)
        return None if old else analyze_pdf(path, progress, cancelled)


def layout_status() -> dict:
    """상태 확인 주소(/api/health)에 보이는 새 논문용 엔진."""
    if DEFAULT_ENGINE != "own":
        return {"engine": DEFAULT_ENGINE}
    from . import layout_model

    return {**layout_model.info(), "ready": (layout_model.DIR / layout_model.info()["file"]).is_file()}


def title_hint_from(doc: pymupdf.Document) -> str:
    """PDF 정보(메타데이터 제목, 책갈피 첫 항목)에서 논문 제목 후보를 얻는다(믿을 만할 때만)."""
    cands = [(doc.metadata or {}).get("title") or ""]
    try:
        toc = doc.get_toc(simple=True)
        if toc and int(toc[0][2]) == 1:
            cands.append(toc[0][1])
    except Exception:
        pass
    for c in cands:
        c = re.sub(r"\s+", " ", c or "").strip()
        if len(c) < 12 or len(c.split()) < 3:
            continue
        if re.search(r"(microsoft|\.docx?\b|\.pdf\b|\.tex\b|untitled|^(paper|manuscript|title|article)\b)", c, re.I):
            continue
        return c
    return ""


def _unknown_symbols_message(n: int) -> str:
    return (
        f"수식 기호 약 {n}곳이 PDF 안에 문자 정보 없이 모양만 들어 있습니다. 화면(겹쳐 보기·번역 칸)에서는 원문을 잘라 낸 그림으로 "
        "보여 주지만, AI에게 보내는 글에는 □로 들어갑니다. 그 기호가 들어간 식의 뜻은 '영역 질문'으로 원문 이미지를 보여 주고 물어보세요."
    )


def analyze_pdf(
    path: str,
    progress: Optional[Callable[[int, int], None]] = None,
    cancelled: Optional[Callable[[], bool]] = None,
    engine: str = "pymupdf",
    model: Optional[str] = None,
    restored: Optional[dict] = None,
) -> dict:
    """model: 내 모델 길에서 쓸 판(None = layout.json의 기본 판). restored: {"쪽 번호": 쪽 기록}(vision.json의 pages, 내 모델 길만)."""
    t0 = time.time()
    if engine not in ("pymupdf", "own"):
        raise ValueError(f"모르는 레이아웃 엔진: {engine}")
    if restored and engine != "own":
        raise ValueError("그림에서 되살린 쪽은 내 레이아웃 모델 길에서만 넣을 수 있습니다.")
    own = ({"model": model} if model else {}) if engine == "own" else None  # 내 모델 길: 글 규칙이 논문 하나 동안 이어 쓰는 ctx(+ 쓸 판)
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("암호가 걸린 PDF는 지원하지 않습니다. 암호를 해제한 PDF를 올려 주세요.")
    if not doc.is_pdf:
        raise ValueError("PDF 파일이 아닙니다.")
    n = doc.page_count
    if n == 0:
        raise ValueError("페이지가 없는 PDF입니다.")

    pages: list[PageRaw] = []
    dh = Dehyphenator()
    for pno in range(n):
        if cancelled and cancelled():
            raise AnalysisCancelled()
        pr = analyze_page_raw(doc, pno, own, (restored or {}).get(str(pno + 1)))
        pages.append(pr)
        for ln in pr.lines:
            dh.feed("".join(sp.text for sp in ln.spans))
        if progress:
            progress(pno + 1, n)

    result = postprocess(pages, dh, title_hint=title_hint_from(doc), own=own is not None)

    # 페이지 정보와 경고
    warnings = []
    page_info = []
    scanned_pages, garbled_pages, nolayout_pages = [], [], []
    for pr in pages:
        scanned = pr.chars < 40 and pr.image_cover > 0.45
        empty = pr.chars < 40 and not scanned
        garbled = pr.chars >= 40 and pr.bad_chars / max(pr.chars, 1) > 0.05
        if scanned:
            scanned_pages.append(pr.pno + 1)
        if garbled:
            garbled_pages.append(pr.pno + 1)
        if not pr.layout_ok:
            nolayout_pages.append(pr.pno + 1)
        page_info.append(
            {
                "w": round(pr.width, 2),
                "h": round(pr.height, 2),
                "rotation": pr.rotation,
                "chars": pr.chars,
                "scanned": scanned,
                "empty": empty,
                "garbled": garbled,
                **({"restored": True} if pr.restored else {}),
            }
        )

    segs = result["segments"]
    kinds = collections.Counter(s["kind"] for s in segs)
    formula_inline = sum(s["text"].count("<m>") for s in segs if s["translatable"])

    def pages_str(ps):
        if len(ps) > 12:
            return ", ".join(map(str, ps[:12])) + f" 외 {len(ps) - 12}쪽"
        return ", ".join(map(str, ps))

    if scanned_pages:
        ratio = len(scanned_pages) / n
        warnings.append(
            {
                "code": "scanned",
                "level": "error" if ratio > 0.5 else "warn",
                "pages": scanned_pages,
                "message": (
                    f"스캔(이미지) 페이지 {len(scanned_pages)}쪽 ({pages_str(scanned_pages)}): 글자 정보가 없어 그대로는 번역·요약·텍스트 선택이 되지 않습니다. "
                    "Vision LLM 모드로 쪽 그림에서 원문을 읽으면 번역·요약을 할 수 있습니다. 한 부분만 볼 때는 '영역 질문'(이미지로 AI에게 질문)을 이용하세요."
                ),
            }
        )
    faults = {str(pr.pno + 1): {"picture": "scan", "words": "garbled"}.get(pr.fault, pr.fault) for pr in pages if pr.fault}
    if faults:
        bad_pages = [int(p) for p in faults]
        where = f"{len(faults)}쪽 ({pages_str(bad_pages)})"
        warnings.append(
            {
                "code": "bad_text",
                "level": "warn" if quality.ask(pages) else "info",  # warn이면 화면이 먼저 묻는다
                "pages": bad_pages,
                "message": (
                    f"스캔 그림에서 자동으로 읽어 넣은 글자를 쓰는 페이지 {where}: 수식·기호·참고문헌 번호가 틀려 번역·요약도 틀릴 수 있습니다. "
                    "Vision LLM 모드로 쪽 그림에서 원문을 다시 읽을 수 있습니다."
                    if set(faults.values()) == {"ocr"} else
                    f"글을 제대로 읽을 수 없는 페이지 {where}: 스캔본이거나 글꼴의 문자 정보가 깨져 있어 그대로는 번역·요약이 제대로 되지 않습니다. "
                    "Vision LLM 모드로 쪽 그림에서 원문을 읽어 되살릴 수 있습니다."
                ),
                "detail": faults,
            }
        )
    if garbled_pages:
        warnings.append(
            {
                "code": "garbled",
                "level": "warn",
                "pages": garbled_pages,
                "message": (
                    f"글자가 깨져 추출되는 페이지 {len(garbled_pages)}쪽 ({pages_str(garbled_pages)}): PDF 글꼴에 문자 정보가 없어 일부 문장이 잘못 번역될 수 있습니다. "
                    "해당 부분은 영역 질문을 이용하세요."
                ),
            }
        )
    if nolayout_pages:
        warnings.append(
            {
                "code": "layout_fallback",
                "level": "warn",
                "pages": nolayout_pages,
                "message": f"레이아웃 인식에 실패해 단순 방식으로 읽은 페이지: {pages_str(nolayout_pages)}. 읽기 순서가 어긋날 수 있습니다.",
            }
        )
    if kinds.get("table"):
        warnings.append(
            {
                "code": "tables",
                "level": "info",
                "message": f"표 {kinds['table']}개: 표는 원문 이미지로 보여 주고 캡션만 번역합니다. 셀 단위 번역은 지원하지 않습니다.",
            }
        )
    if kinds.get("formula") or formula_inline:
        parts = []
        if kinds.get("formula"):
            parts.append(f"수식 블록 {kinds['formula']}개는 원문 이미지로 보존")
        if formula_inline:
            parts.append(f"문장 속 수식·기호 {formula_inline}곳은 원문 기호 그대로 유지(복잡한 첨자·분수·큰 연산자는 정확히 재현되지 않을 수 있음)")
        warnings.append({"code": "formulas", "level": "info", "message": "수식: " + ", ".join(parts) + "."})
    # 문자 정보가 없는 기호(PDF 글꼴에 유니코드 대응이 없음) — 화면과 번역문에 □로 남는다
    unknown = sum(s["text"].count("□") + s["text"].count("�") for s in segs if s["translatable"])
    if unknown >= 10:
        warnings.append(
            {
                "code": "unknown_symbols",
                "level": "warn",
                "message": _unknown_symbols_message(unknown),
            }
        )
    if kinds.get("figure"):
        warnings.append(
            {
                "code": "figures",
                "level": "info",
                "message": f"그림 {kinds['figure']}개: 그림 안의 글자는 번역하지 않습니다. 그림 내용은 '영역 질문'으로 물어볼 수 있습니다.",
            }
        )
    if kinds.get("reference"):
        warnings.append(
            {
                "code": "references",
                "level": "info",
                "message": "참고문헌 목록은 번역하지 않고 원문 그대로 보여 줍니다.",
            }
        )
    if result.get("checks"):  # 내 모델 길만. info: 번역 칸 위 띠·탭 점 없이 분석 정보 탭에만
        why_ko = {"orphan": "어느 문단에도 안 든 글이 많음", "low": "모델이 자신 없는 영역이 많음", "mathy": "식처럼 보이는 글을 번역함"}
        warnings.append(
            {
                "code": "check_pages",
                "level": "info",
                "message": f"확인해 보세요: 분석이 이상할 수 있는 쪽이 있습니다({pages_str(list(result['checks']))}쪽). 이상하면 신고해 주세요.",
                "pages": list(result["checks"]),
                "detail": {str(p): ", ".join(why_ko[w] for w in ws) for p, ws in result["checks"].items()},
            }
        )
    translatable = [s for s in segs if s["translatable"]]
    if not translatable:
        warnings.append(
            {
                "code": "no_text",
                "level": "error",
                "message": "번역할 수 있는 글자를 찾지 못했습니다. 스캔본이거나 글자가 이미지로 들어간 PDF일 수 있습니다.",
            }
        )

    meta = doc.metadata or {}
    title_seg = next((s for s in segs if s["kind"] == "title"), None)
    title = (title_seg["plain"].strip() if title_seg else "") or (meta.get("title") or "").strip()
    toc = build_toc(doc, segs)
    doc.close()

    return {
        "version": common.ANALYSIS_VERSION,
        "layoutVersion": common.LAYOUT_VERSION,
        "pageCount": n,
        "pages": page_info,
        "blocks": result["blocks"],
        "segments": segs,
        "toc": toc,
        "title": title[:300],
        "warnings": warnings,
        "stats": {
            "bodySize": result["body_size"],
            "kinds": dict(kinds),
            "translatableChars": sum(len(s["plain"]) for s in translatable),
            "translatableSegments": len(translatable),
            "seconds": round(time.time() - t0, 1),
        },
        **({"layout": _own_info(model)} if own is not None else {}),  # 내 모델로 분석했을 때만
    }
