"""한 쪽 분석(analyze_page_raw): 레이아웃 모델의 상자와 뽑은 글줄을 PageRaw로 묶는다."""

from __future__ import annotations

import logging
import re
from typing import Optional

import pymupdf

from . import own_model, quality, restore  # 바꿔 끼우는 값(OWN_STEPS)은 이 모듈을 거쳐 읽는다
from .columns import _fix_column_order, _join_formula_numbers, _join_row_tails, _place_fragments
from .common import Box, DRAWN_GLYPH, EXTRACT_FLAGS, Line, PageRaw, _area, _inter, _line_text, _union
from .line_order import _arrange
from .own_model import _own_boxes, _own_prepare
from .patterns import COPYRIGHT_LINE_RE
from .raw_lines import _raw_lines

log = logging.getLogger("paperlens.pdf")


# ---------------------------------------------------------------------------
# 1단계: 페이지별 레이아웃 + 원시 텍스트
# ---------------------------------------------------------------------------


def _layout_boxes(doc: pymupdf.Document, pno: int):
    """PyMuPDF Layout으로 (bbox, 분류, 표 마크다운) 목록을 읽기 순서대로 얻는다."""
    from pymupdf4llm.helpers import document_layout as DL  # 무거운 모듈: 필요할 때 로드

    parsed = DL.parse_document(
        doc,
        pages=[pno],
        use_ocr=False,
        force_text=False,
        embed_images=False,
        write_images=False,
        show_progress=False,
    )
    page = parsed.pages[0]
    out = []
    for b in page.boxes:
        md = ""
        if b.boxclass == "table" and b.table:
            md = b.table.get("markdown") or ""
        out.append(((b.x0, b.y0, b.x1, b.y1), b.boxclass, b.header_level or 0, md))
    return out


def _grow_formula_boxes(page: pymupdf.Page, boxes: list) -> None:
    """수식 영역을 같은 행의 선 그림 기호(왼쪽 큰 괄호, 좌변, 위아래로 큰 기호)까지 넓힌다: 수식 영역은 레이아웃 모델과 글자 줄로만
    정해져, 선 그림으로 그린 기호가 밖에 남으면 대조·번역 보기의 수식 그림과 식 미리보기에서 잘렸다(Wiley 교재 식 (15.45) 좌변 등).
    채운 도형(폭 1~20pt, 높이 3~80pt)이 영역과 높이가 겹치고 가로로 20pt 안에 있을 때만, 넓힌 영역이 다른 글 영역의 줄을 덮지 않을 때만."""
    formulas = [bx for bx in boxes if bx.cls == "formula"]
    if not formulas:
        return
    try:
        drs = page.get_cdrawings()
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return
    cands = [tuple(d["rect"]) for d in drs if "f" in (d.get("type") or "") and len(d.get("items") or ()) > 3
             and 1 <= d["rect"][2] - d["rect"][0] <= 20 and 3 <= d["rect"][3] - d["rect"][1] <= 80]
    if not cands or len(cands) > 5000:
        return
    body = [ln.bbox for bx in boxes if bx.cls not in ("formula", "picture", "table", "page-header", "page-footer") for ln in bx.lines]
    for bx in formulas:
        for _ in range(3):  # 괄호 → 좌변처럼 이어진 기호
            grown = bx.bbox
            for g in cands:
                gh = g[3] - g[1]
                if min(g[3], grown[3]) - max(g[1], grown[1]) <= 0.3 * gh or g[2] < grown[0] - 20 or g[0] > grown[2] + 20:
                    continue
                if g[0] >= grown[0] and g[2] <= grown[2] and g[1] >= grown[1] and g[3] <= grown[3]:
                    continue
                u = _union([grown, g])
                if any(_inter(u, b) > 0.3 * _area(b) for b in body):
                    continue
                grown = u
            if grown == bx.bbox:
                break
            bx.bbox = grown


def _grow_figure_boxes(page: pymupdf.Page, boxes: list) -> None:
    """그림·표 영역의 가장자리를 가로지르는 선 그림(반은 안, 반은 밖)이 있으면 그 그림까지 넓힌다(이어진 그림도 네 번까지):
    레이아웃 모델이 영역을 글자·이미지로만 정해, 선으로 그린 그림의 일부(오른쪽 절반, 위 25pt, 점선 타원, 표의 위아래 줄)가 밖에
    남아 미리보기·번역 보기에서 잘렸다(Wiley 교재). 쪽 대부분을 덮는 그림·쪽 폭 가로줄은 보지 않고, 넓힌 영역이 다른 글 영역의 줄을
    덮으면 넓히지 않는다."""
    figs = [bx for bx in boxes if bx.cls in ("picture", "table")]
    if not figs:
        return
    W, H = page.rect.width, page.rect.height
    try:
        rects = [tuple(d["rect"]) for d in page.get_cdrawings()]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return
    # (쪽 밖으로 나간 자르기 틀 같은 그림은 쪽 안으로 자른다)
    # (쪽 가장자리에 닿는 그림(바탕·자르기 틀)도 보지 않는다: 그림 영역이 쪽 왼쪽 끝까지 넓어지던 것)
    rects = [(max(r[0], 0), max(r[1], 0), min(r[2], W), min(r[3], H)) for r in rects]
    rects = [r for r in rects if r[2] - r[0] < 0.8 * W and _area(r) < 0.5 * W * H and r[2] > r[0] - 0.01 and r[3] > r[1] - 0.01
             and r[0] > 2 and r[1] > 2 and r[2] < W - 2 and r[3] < H - 2]
    if not rects:
        return
    body = [ln.bbox for bx in boxes if bx.cls not in ("picture", "table", "page-header", "page-footer") for ln in bx.lines]
    for bx in figs:
        base = max(_area(bx.bbox), 1.0)
        for _ in range(4):
            b = bx.bbox
            # (그 그림보다 훨씬 큰 그림(다른 그림의 바탕·자르기 틀)은 아니다)
            cross = [r for r in rects if min(r[2], b[2]) > max(r[0], b[0]) - 0.5 and min(r[3], b[3]) > max(r[1], b[1]) - 0.5 and _area(r) <= 2 * base
                     and (r[0] < b[0] - 1.5 or r[1] < b[1] - 1.5 or r[2] > b[2] + 1.5 or r[3] > b[3] + 1.5)]
            u = b
            for r in cross:
                v = _union([u, r])
                if _area(v) <= 2.5 * base and not any(_inter(v, lb) > 0.3 * _area(lb) and _inter(b, lb) <= 0.3 * _area(lb) for lb in body):
                    u = v
            if u == b:
                break
            bx.bbox = u


def _fallback_boxes(page: pymupdf.Page):
    """레이아웃 모델이 실패했을 때: 블록을 단(column) 기준으로 정렬하는 단순 방식."""
    W = page.rect.width
    d = page.get_text("dict", flags=EXTRACT_FLAGS)
    boxes = []
    for b in d["blocks"]:
        if b.get("type") != 0:
            continue
        bb = tuple(b["bbox"])
        boxes.append((bb, "text", 0, ""))
    full = [bx for bx in boxes if (bx[0][2] - bx[0][0]) > 0.55 * W]
    narrow = [bx for bx in boxes if (bx[0][2] - bx[0][0]) <= 0.55 * W]
    # 전체 폭 블록을 경계로 띠(band)를 나누고, 띠 안에서 왼쪽 단 → 오른쪽 단 순서
    full.sort(key=lambda bx: bx[0][1])
    ordered = []
    cuts = [bx[0][1] for bx in full] + [1e9]
    prev = -1e9
    fi = 0
    for cut in cuts:
        band = [bx for bx in narrow if prev <= bx[0][1] < cut]
        left = sorted([bx for bx in band if (bx[0][0] + bx[0][2]) / 2 < W / 2], key=lambda b: b[0][1])
        right = sorted([bx for bx in band if (bx[0][0] + bx[0][2]) / 2 >= W / 2], key=lambda b: b[0][1])
        ordered += left + right
        if fi < len(full):
            ordered.append(full[fi])
            fi += 1
        prev = cut
    return ordered


def analyze_page_raw(doc: pymupdf.Document, pno: int, own: Optional[dict] = None, restored: Optional[dict] = None) -> PageRaw:
    """restored: 이 쪽을 그림에서 읽은 기록(vision.json의 쪽, 내 모델 길에서만). 저장된 상자와 줄을 쓰고, PDF의 글자와 선 그림은 보지 않는다."""
    page = doc.load_page(pno)
    rotation = page.rotation
    layout_ok = True
    try:
        lboxes = _layout_boxes(doc, pno) if own is None else _own_prepare(doc, pno)
    except Exception as exc:  # 모델 실패 → 단순 방식
        if own is not None:
            raise  # 내 모델 길은 쪽마다 단순 방식과 섞지 않는다(논문 전체를 옛 모델로 다시 할지는 부르는 쪽이 정함)
        log.warning("layout failed on page %s: %s", pno + 1, exc)
        lboxes = None
        layout_ok = False
    page = doc.load_page(pno)
    try:
        page.remove_rotation()
    except Exception:
        pass
    if restored is None:
        lines, images = _raw_lines(page)
    else:
        lines, images = restore.page_lines(restored), []
    if lboxes is None:
        lboxes = _fallback_boxes(page)

    text_all = "".join(sp.text for ln in lines for sp in ln.spans)
    chars = len(text_all.strip())
    bad = sum(1 for c in text_all if c == "�" or 0xE000 <= ord(c) <= 0xF8FF)

    W, H = page.rect.width, page.rect.height
    img_cover = 0.0
    if images:
        # 큰 이미지 하나가 페이지 대부분을 덮는지(스캔 판별용)
        img_cover = max(_area(im) for im in images) / max(1.0, W * H)

    boxes = [Box(page=pno + 1, bbox=tuple(bb), cls=cls, level=int(hl or 0), table_md=md) for (bb, cls, hl, md) in lboxes]

    # 줄을 영역에 배정
    orphans: list[Line] = []
    if own is not None:
        boxes, orphans = _own_boxes(page, pno, lines, own, restored["boxes"] if restored else None)
        for bx in boxes if restored else ():
            if bx.cls == "table":
                bx.table_md = "\n".join(_line_text(ln) for ln in bx.lines)  # 요약·질문에 행 나눔을 살려 넣는다(화면은 원문 그림)
    for ln in lines if own is None else ():  # (내 모델 길은 위에서 넣었음)
        la = max(_area(ln.bbox), 1e-3)
        best, best_ov = None, 0.0
        for bx in boxes:
            ov = _inter(ln.bbox, bx.bbox) / la
            if ov > best_ov:
                best, best_ov = bx, ov
        # 줄이 겹친 두 영역에 거의 다 들면 작은 쪽이 제 영역이다: 큰 그림 영역 안에 따로 잡힌 캡션 영역('Fig. 8. …' 네 줄)의 줄이
        # 영역 끝의 0.1% 차이로 큰 그림 쪽에 가서 캡션이 두 줄만 남고, 나머지가 앞 문단 끝에 붙던 것
        # (작은 영역이 큰 영역 안에 통째로 들어 있을 때만: 옆으로 겹친 두 영역이면 그대로)
        # 그림·표 영역과 글 영역에 똑같이 드는 줄은 글 영역의 줄이다: 큰 그림 영역이 아래 문단 윗부분까지 덮어 문단 첫 줄들이 그림으로
        # 갔다가 따로 떨어져 나오면, 문단 영역이 그 줄들 위까지 덮어 번역이 겹쳐 쓰이고 원문 한 줄이 비쳐 보인다
        if best is not None:
            b0 = best
            tied = [bx for bx in boxes if _inter(ln.bbox, bx.bbox) / la >= best_ov - 0.02]
            # (그림 쪽이 더 크게 품어도 글 영역이 거의 다(90% 넘게) 품으면 글 영역: 줄 맨 앞의 짧은 조각 'δ_Ms'가 오른쪽 단을 덮은
            #  그림 영역 끝보다 0.8pt 왼쪽에 있어 그림으로 가서, 다음 줄 'opt'만 남고 δ가 빠졌다)
            near = [bx for bx in boxes if bx.cls in ("text", "list-item") and _inter(ln.bbox, bx.bbox) / la >= max(0.9, best_ov - 0.05)]
            if b0.cls in ("picture", "table") and (any(bx.cls in ("text", "list-item") for bx in tied) or near):
                b0 = max((bx for bx in tied + near if bx.cls in ("text", "list-item")), key=lambda bx: _inter(ln.bbox, bx.bbox))
                tied = tied + [bx for bx in near if bx not in tied]
            # (그림·표 영역 안에 따로 잡힌 캡션 영역이 줄을 85% 넘게 품으면 캡션: 캡션 둘째 줄이 영역 아래 끝보다 1pt 아래로 나와
            #  그림 쪽으로 가서 영어로 남던 것)
            if b0.cls in ("picture", "table"):
                tied = tied + [bx for bx in boxes if bx.cls == "caption" and bx not in tied and _inter(ln.bbox, bx.bbox) / la >= 0.85 and _inter(bx.bbox, b0.bbox) >= 0.95 * _area(bx.bbox)]
            best = min((bx for bx in tied if bx is b0 or _inter(bx.bbox, b0.bbox) >= 0.95 * _area(bx.bbox)), key=lambda bx: _area(bx.bbox))
        if best is not None and best_ov >= 0.5:
            # 큰 영역 안에 그 줄의 영역이 따로 잡혀 있으면 작은 쪽이 제 영역이다: 수식 영역 안의 글 영역(식과 식 사이의
            # 'Introducing the vector notations' 한 줄), 글·목록 영역 안의 소제목 영역('References')
            wanted = {"formula": ("text", "list-item"), "text": ("section-header",), "list-item": ("section-header",)}.get(best.cls)
            if wanted:
                lw = ln.bbox[2] - ln.bbox[0]
                inner = [
                    bx for bx in boxes
                    if bx.cls in wanted and _area(bx.bbox) < _area(best.bbox) and _inter(bx.bbox, best.bbox) >= 0.5 * _area(bx.bbox)
                    and (
                        _inter(ln.bbox, bx.bbox) / la >= 0.5
                        or (_inter(ln.bbox, bx.bbox) >= 0.6 * _area(bx.bbox) and min(ln.bbox[2], bx.bbox[2]) - max(ln.bbox[0], bx.bbox[0]) >= 0.8 * lw)
                    )
                ]
                if inner:
                    best = min(inner, key=lambda bx: _area(bx.bbox))
            best.lines.append(ln)
            continue
        # 영역이 글자 그림에 꼭 맞게 잡혀 줄 상자(글꼴 높이)의 반을 못 채운 짧은 줄('as' 한 낱말, 쪽 번호, 식 번호):
        # 영역이 거의 통째로 줄 안에 있고 줄의 가로 폭을 다 덮으면 그 영역의 줄이다
        tight = None
        for bx in boxes:
            it = _inter(ln.bbox, bx.bbox)
            hov = min(ln.bbox[2], bx.bbox[2]) - max(ln.bbox[0], bx.bbox[0])
            if it >= 0.6 * max(_area(bx.bbox), 1e-3) and hov >= 0.8 * (ln.bbox[2] - ln.bbox[0]) and (tight is None or it > tight[0]):
                tight = (it, bx)
        if tight is not None:
            tight[1].lines.append(ln)
        else:
            orphans.append(ln)

    orphans = _place_fragments(orphans, boxes, W)
    _join_row_tails(boxes)
    _join_formula_numbers(boxes, W)
    # 1~2쪽 글 상자에 붙어 잡힌 출판 정보 줄(초록 끝의 저작권·DOI·접수 이력·편집자, 단 맨 위의 'Pages: 1513–1525')은 따로 떼어
    # 출판 정보로 둔다. 그대로 두면 초록이나 본문 첫 문단에 섞여 번역된다
    if pno < 2:
        for bx in list(boxes):
            if bx.cls not in ("text", "list-item", "abstract") or len(bx.lines) < 2:
                continue
            rows = sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
            cut = [l for l in rows[:1] if re.match(r"^\s*pages?\s*:\s*\d", _line_text(l), re.I)]
            k = next((i for i, l in enumerate(rows) if i > 0 and COPYRIGHT_LINE_RE.search(_line_text(l))), None)
            if k is not None and len(rows) - k <= 4:
                lo = min(l.bbox[1] for l in rows[k:])
                cut += [l for l in rows if l.bbox[1] >= lo - 0.5 and l not in cut]
            if not cut or len(cut) >= len(rows):
                continue
            keep = [l for l in bx.lines if l not in cut]
            bx.lines, bx.bbox = keep, _union([l.bbox for l in keep])
            nb = Box(page=bx.page, bbox=_union([l.bbox for l in cut]), cls="text", lines=cut)
            nb._publication = True  # type: ignore[attr-defined]
            boxes.append(nb)

    # 배정되지 않은 줄은 가까운 줄끼리 묶어서 새 영역으로 추가
    if orphans:
        orphans.sort(key=lambda l: (round(l.bbox[1]), l.bbox[0]))
        groups: list[list[Line]] = []
        for ln in orphans:
            if groups:
                g = groups[-1]
                gb = _union([x.bbox for x in g])
                same_col = not (ln.bbox[0] > gb[2] or ln.bbox[2] < gb[0])
                if same_col and ln.bbox[1] - gb[3] < max(ln.bbox[3] - ln.bbox[1], 4) * 1.2:
                    g.append(ln)
                    continue
            groups.append([ln])
        for g in groups:
            gb = _union([x.bbox for x in g])
            nb = Box(page=pno + 1, bbox=gb, cls="orphan", lines=g)
            # 읽기 순서에 끼워 넣기: 같은 단에서 바로 위에 있는 영역 다음
            insert_at = len(boxes)
            best_y = -1e9
            for i, bx in enumerate(boxes):
                xo = min(bx.bbox[2], gb[2]) - max(bx.bbox[0], gb[0])
                if xo > 0 and bx.bbox[3] <= gb[1] + 2 and bx.bbox[3] > best_y:
                    best_y = bx.bbox[3]
                    insert_at = i + 1
            if best_y == -1e9:
                # 위에 아무것도 없으면 같은 단의 첫 영역 앞
                for i, bx in enumerate(boxes):
                    xo = min(bx.bbox[2], gb[2]) - max(bx.bbox[0], gb[0])
                    if xo > 0:
                        insert_at = i
                        break
            boxes.insert(insert_at, nb)

    if own is None or "colfix" in own_model.OWN_STEPS:  # (옛 종류 이름만 아는 규칙: 내 모델 길에서는 첫 쪽 차례를 뒤섞었다)
        _fix_column_order(boxes, W)
    # 선 그림 기호(□)는 글·수식 영역에서만 쓴다: 그림 속 범례 표시, 제목·머리말 옆 아이콘은 뺀다
    for bx in boxes:
        if bx.cls in ("picture", "table", "title", "section-header", "page-header", "page-footer"):
            for ln in bx.lines:
                if any(sp.flags & DRAWN_GLYPH for sp in ln.spans):
                    ln.spans = [sp for sp in ln.spans if not sp.flags & DRAWN_GLYPH]

    for bx in boxes:
        bx.raw = list(bx.lines)
        bx.lines = _arrange(bx.lines)
    if own is None or "grow" in own_model.OWN_STEPS:
        _grow_formula_boxes(page, boxes)
        _grow_figure_boxes(page, boxes)

    try:
        drawings = [_drawing_rect(d) for d in page.get_cdrawings() if d.get("rect")] if restored is None else []
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        drawings = []
    return PageRaw(
        pno=pno,
        width=W,
        height=H,
        rotation=rotation,
        boxes=boxes,
        lines=lines,
        images=images,
        chars=chars,
        bad_chars=bad,
        layout_ok=layout_ok,
        image_cover=img_cover,
        drawings=drawings if len(drawings) <= 5000 else [],
        restored=restored is not None,
        # 덮는 비율은 이미지 넓이의 합: 스캔 그림이 가는 띠 여러 장으로 쪼개진 PDF는 가장 큰 것이 쪽의 몇 %뿐이다
        fault=quality.page_fault(page, text_all, chars, min(1.0, sum(map(_area, images)) / max(1.0, W * H)), len(drawings)) if restored is None else None,
    )


def _drawing_rect(d: dict) -> tuple:
    """벡터 조각 영역. 굵은 선은 굵기만큼 넓힌다: SAE 캡션 이름표('FIGURE 1')의 색 상자는 굵기 12pt인 가로선이라, 그대로면
    높이 0인 선으로 잡혀 덮개가 상자를 덮어야 하는 줄 몰랐다"""
    r = tuple(d["rect"])
    w = d.get("width") or 0
    if "s" in (d.get("type") or "") and w >= 3 and min(r[2] - r[0], r[3] - r[1]) < w:
        r = (r[0], r[1] - w / 2, r[2], r[3] + w / 2) if r[2] - r[0] >= r[3] - r[1] else (r[0] - w / 2, r[1], r[2] + w / 2, r[3])
    return r
