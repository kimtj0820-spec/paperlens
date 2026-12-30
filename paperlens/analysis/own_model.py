"""내 레이아웃 모델 길(engine='own'): 모델이 정한 상자에 글줄 넣기, 고른 옛 규칙만 부르기, 이상한 쪽 알리기."""

from __future__ import annotations

import collections
import re
from typing import Optional

import pymupdf

from .columns import _is_fragment, _place_fragments
from .common import Box, _area, _inter, _line_text, _union
from .figures import _block_labels, _caption_figures, _image_labels, _split_caption_tails, _split_float_captions
from .font_maps import _is_math_font
from .formulas import _insert_rule_bars, _split_formula_at_text, _split_formula_prose, _split_text_display_math
from .paragraphs import _indent_paragraphs, _join_split_paragraphs
from .patterns import CAPTION_SENTENCE_RE, CONTINUED_RE, LIST_ITEM_LINE_RE, TRANSLATABLE_KINDS, _EQNUM_ONLY_RE
from .prose_rows import _row_prose_stats, _rows_of

# ---------------------------------------------------------------------------
# 내 레이아웃 모델 길(engine="own", 6단계): 모델 + 글 규칙(layout_model.py)이 정한 블록과 종류를 그대로 쓰고,
# 옛 모델의 실수를 메우던 규칙은 OWN_STEPS로 고른 것만 부른다. 옛 길(pymupdf)은 이 함수들을 부르지 않는다.
# ---------------------------------------------------------------------------

OWN_CLS = {"heading": "section-header", "list": "list-item", "figure": "picture", "header": "page-header", "footer": "page-footer",
           }  # 내 모델 종류 → cls(옛 이름이 있으면 그 이름). 목차(index)·기호 목록(symbols)은 제 종류로, 번역하지 않음(약속 18·19)
# 내 모델 길에서도 부를 옛 규칙(확인 2, 2026-12-07: 하나씩 켜 보고 dev·lib58 점수가 오른 것만): 1~2쪽 출판 정보·키워드 등(meta),
# 쪽마다 되풀이되는 머리말·꼬리말(repeats), 1쪽 머리(front), 목록 항목 나누기(items). _fix_column_order(colfix)·수식 가르기(formula)·
# 본문 보정(fixes)·그림 속 글(figtext)·참고문헌 절(refs)은 깎았고, 나머지(indent·vertical·capfig·capsplit·grow·mono)는 그대로였다
# 2026-12-08 사용자가 새 논문에서 찾은 것: 알고리즘 상자 하나로(algo), 안 든 줄을 식·본문으로(loose)
OWN_STEPS: set = {"meta", "repeats", "front", "items", "algo", "loose"}


def _own_info(model=None) -> dict:
    from . import layout_model

    return layout_model.info(model)


def _own_prepare(doc: pymupdf.Document, pno: int) -> list:
    """옛 길의 parse_document가 남기는 흔적을 똑같이(글줄을 같게 뽑으려고): 구조 정보 지우기, 쪽 돌림 풀기, 글자 상자 보정 끄기."""
    from pymupdf import mupdf

    pymupdf.TOOLS.unset_quad_corrections(True)
    if doc.is_pdf:
        root = mupdf.pdf_dict_get(mupdf.pdf_trailer(pymupdf._as_pdf_document(doc)), pymupdf.PDF_NAME("Root"))
        root.pdf_dict_del(pymupdf.PDF_NAME("StructTreeRoot"))
    doc.load_page(pno).remove_rotation()
    return []


def _own_boxes(page: pymupdf.Page, pno: int, lines: list, ctx: dict, found: Optional[list] = None) -> tuple[list, list]:
    """모델 + 글 규칙의 블록에 글줄을 넣는다(줄마다 가운데점을 품는 가장 작은 블록: 앱 밖 채점과 같은 규칙).
    found: 저장해 둔 모델 상자(복원한 쪽). → (읽는 차례로 늘어놓은 영역, 어느 블록에도 안 든 줄)"""
    from . import layout_model

    blocks = layout_model.page_blocks(page, [(ln.bbox, _line_text(ln)) for ln in lines], pno, ctx, found)
    boxes = [Box(page=pno + 1, bbox=tuple(b["bbox"]), cls=OWN_CLS.get(b["kind"], b["kind"]), score=b.get("score")) for b in blocks]
    orphans = []
    for ln in lines:
        cx, cy = (ln.bbox[0] + ln.bbox[2]) / 2, (ln.bbox[1] + ln.bbox[3]) / 2
        hit = [bx for bx in boxes if bx.bbox[0] <= cx <= bx.bbox[2] and bx.bbox[1] <= cy <= bx.bbox[3]]
        (min(hit, key=lambda bx: _area(bx.bbox)).lines if hit else orphans).append(ln)
    # 글 규칙이 안 든 줄로 만든 블록이 조각 줄('{'·'(4)')뿐이면 풀어서, 옛 길처럼 _place_fragments가 수식 영역에 넣게 한다
    keep = []
    for bx, b in zip(boxes, blocks):
        if b.get("orphan") and bx.lines and all(_is_fragment(ln) for ln in bx.lines):
            orphans += bx.lines
        elif bx.lines or bx.cls in ("picture", "table", "formula"):
            keep.append(bx)
    if "algo" in OWN_STEPS:
        orphans = _own_algorithms(page, pno, keep, orphans)
    if "loose" in OWN_STEPS:
        orphans = _own_loose(pno, keep, orphans, {id(bx) for bx, b in zip(boxes, blocks) if b.get("orphan")})
    # 조각 줄은 여기서 제 영역에 넣고 그 영역을 그 줄까지 넓힌다(옛 길의 _place_fragments는 넣기만 해서 큰 괄호가 영역 밖에 남았다)
    rest = _place_fragments(orphans, keep, page.rect.width)
    placed = {id(ln) for ln in orphans} - {id(ln) for ln in rest}
    for bx in keep:
        add = [ln.bbox for ln in bx.lines if id(ln) in placed]
        if add:
            bx.bbox = _union([bx.bbox] + add)
    return layout_model.order(keep, page.rect.width), rest


ALGO_CAP_RE = re.compile(r"^\s*algorithm\s+\d+\b", re.I)
ALGO_END_RE = re.compile(r"^\s*end\s+(procedure|function|algorithm)\b", re.I)


def _own_algorithms(page: pymupdf.Page, pno: int, keep: list, orphans: list) -> list:
    """'Algorithm N' 캡션 아래 알고리즘 본문을 code 영역 하나로(약속: 캡션 caption + code, 번역하지 않음). 모델이 알고리즘 상자를
    못 잡으면 그 줄들이 본문·목록·출판 정보로 흩어졌다. 범위: 캡션 바로 밑 가로줄부터 다음 가로줄까지(LaTeX algorithm 꼴),
    가로줄이 없으면 캡션 밑부터 'end procedure' 줄까지. → 남은 안 든 줄"""
    lines = [ln for bx in keep for ln in bx.lines] + orphans
    caps = [ln for ln in lines if ALGO_CAP_RE.match(_line_text(ln)) and not CAPTION_SENTENCE_RE.match(_line_text(ln))]
    if not caps:
        return orphans
    W = page.rect.width
    rules = [g["rect"] for g in page.get_drawings() if g["rect"].height < 2 and g["rect"].width > 0.2 * W]
    for cap in caps:
        x0, x1 = (0.0, W / 2) if cap.bbox[2] <= W / 2 + 5 else ((W / 2, W) if cap.bbox[0] >= W / 2 - 5 else (0.0, W))
        top, bottom = cap.bbox[3], None
        under = [r for r in rules if -1 <= r.y0 - cap.bbox[3] <= 6 and r.x0 <= cap.bbox[0] + 5]
        if under:
            top, x0, x1 = under[0].y0, under[0].x0 - 2, under[0].x1 + 2
            bottom = min((r.y0 for r in rules if r.y0 > top + 10 and min(r.x1, x1) - max(r.x0, x0) > 0.5 * (x1 - x0)), default=None)
        if bottom is None:
            bottom = min((ln.bbox[3] for ln in lines if ALGO_END_RE.match(_line_text(ln)) and ln.bbox[1] > top and x0 <= ln.bbox[0] < x1), default=None)
        if bottom is None:
            continue
        got = [ln for ln in lines if ln is not cap and x0 <= (ln.bbox[0] + ln.bbox[2]) / 2 <= x1 and top <= (ln.bbox[1] + ln.bbox[3]) / 2 <= bottom + 1]
        if not got:
            continue
        ids = {id(ln) for ln in got}
        region = _union([ln.bbox for ln in got])
        for bx in keep:
            if any(id(ln) in ids for ln in bx.lines):
                bx.lines = [ln for ln in bx.lines if id(ln) not in ids]
                if bx.lines and bx.cls not in ("picture", "table", "formula"):
                    bx.bbox = _union([ln.bbox for ln in bx.lines])
            if any(ln is cap for ln in bx.lines) and bx.cls in ("text", "section-header", "list-item"):
                bx.cls = "caption"
        # 알고리즘 안에 따로 잡힌 상자(줄을 다 잃었거나 거의 다 그 안에 든 것)는 버린다
        keep[:] = [bx for bx in keep if any(ln is cap for ln in bx.lines)
                   or ((bx.lines or bx.cls in ("picture", "table", "formula")) and _inter(bx.bbox, region) < 0.8 * _area(bx.bbox))]
        keep.append(Box(page=pno + 1, bbox=region, cls="code", lines=got))
        orphans = [ln for ln in orphans if id(ln) not in ids]
        lines = [ln for ln in lines if id(ln) not in ids]
    return orphans


def _own_loose(pno: int, keep: list, orphans: list, made: set) -> list:
    """어느 블록에도 안 든 줄을 무조건 출판 정보(meta)로 보내지 않는다(사용자: 번역할 곳과 안 할 곳을 잘 가르는 게 가장 중요).
    - 식 꼴 줄(낱말이 거의 없고 수식 글꼴이나 연산자): 위아래 2.5줄 안에 수식 영역이 있으면, 이어진 줄끼리 새 수식 영역 하나로.
      글 규칙이 안 든 식 줄로 만든 글·목록 블록(식 (24c) 조각들)도 풀어서 함께. 큰 괄호·식 번호 조각은 뒤의 _place_fragments가 붙인다.
    - 문장 줄(기능어 둘 이상, 낱말 셋 이상): 본문 글자 크기이고 본문 단 안(글 상자와 가로로 겹침)이며 쪽의 본문 영역들 사이에 있으면
      본문(text). 식과 식 사이의 'By taking a Taylor series expansion …, it is given as' 같은 줄.
    - 그 밖(쪽 가장자리, 그림 밖으로 나온 글자, 소속 줄 등)은 지금처럼 남겨 meta. → 남은 안 든 줄"""
    from . import text_rules

    pool = list(orphans)
    for bx in keep:
        if id(bx) in made and bx.cls in ("text", "list-item") and all(_own_mathy([ln]) for ln in bx.lines if not _is_fragment(ln)):
            pool += bx.lines
            bx.lines = []
    keep[:] = [bx for bx in keep if bx.lines or bx.cls in ("picture", "table", "formula")]
    formulas = [bx for bx in keep if bx.cls == "formula"]
    texts = [bx for bx in keep if bx.cls in ("text", "list-item", "abstract") and bx.lines]
    flow = [bx for bx in keep if bx.cls not in ("page-header", "page-footer", "meta", "footnote", "margin")]
    lo, hi = (min(bx.bbox[1] for bx in flow), max(bx.bbox[3] for bx in flow)) if flow else (0.0, 0.0)
    # 본문 단 안: 글 상자와 가로로 겹치고 쪽의 본문 영역들 사이(쪽 위아래 가장자리가 아님)
    in_body = lambda bb: lo < bb[1] and bb[3] < hi and any(min(t.bbox[2], bb[2]) - max(t.bbox[0], bb[0]) >= 0.6 * (bb[2] - bb[0]) for t in texts)  # noqa: E731
    used: set = set()
    bands: list = []
    for ln in sorted((ln for ln in pool if _own_mathy([ln])), key=lambda l: l.bbox[1]):
        h, fs = max(ln.bbox[3] - ln.bbox[1], 4.0), _own_size([ln])
        b = bands[-1] if bands else None
        if b and ln.bbox[1] <= max(l.bbox[3] for l in b) + 0.6 * h and ln.bbox[0] <= max(l.bbox[2] for l in b) + 3 * fs and ln.bbox[2] >= min(l.bbox[0] for l in b) - 3 * fs:
            b.append(ln)
        else:
            bands.append([ln])
    level = lambda ln, bb: min(ln.bbox[3], bb[3]) - max(ln.bbox[1], bb[1]) >= 0.5 * (ln.bbox[3] - ln.bbox[1])  # noqa: E731  같은 높이
    numbered = lambda ln: bool(_EQNUM_ONLY_RE.match(_line_text(ln).strip()))  # noqa: E731
    for band in bands:
        # (가까운 식을 잴 줄 높이는 가운데값: 큰 괄호 조각의 높이로 재면 멀리 있는 식까지 옆 식이 된다)
        bb, h = _union([l.bbox for l in band]), max(sorted(l.bbox[3] - l.bbox[1] for l in band)[len(band) // 2], 4.0)
        near = [f for f in formulas if min(f.bbox[2], bb[2]) > max(f.bbox[0], bb[0]) and max(f.bbox[1] - bb[3], bb[1] - f.bbox[3]) <= 2.5 * h]
        nums = [ln for ln in pool if id(ln) not in used and numbered(ln) and ln.bbox[0] >= bb[2] - 2 and level(ln, bb)]
        main = any(not _is_fragment(l) for l in band)
        # 식: 조각보다 긴 식 줄이 있고 위아래에 식이나 같은 높이 오른쪽에 식 번호가 있거나, 옆에 식 영역이 없고 식 번호가 있거나
        # 본문 단 안에 식 꼴 조각이 넷 이상 모인 것(모델이 통째로 놓친 행렬 식). 옆에 식 영역이 있으면 조각은 _place_fragments가 그 식에 넣는다
        if (main and (near or nums)) or (not near and (nums or (len(band) >= 4 and in_body(bb)))):
            # 같은 높이의 조각 줄(큰 괄호, 행렬 원소 '𝐊𝑖𝑏', 식 번호 '(23b)')도 이 식으로: 옆 식 영역(없으면 식 번호까지)의 단 너비 안에서
            c0 = min([f.bbox[0] for f in near] + [bb[0]]) - 2
            c1 = max([f.bbox[2] for f in near] + [n.bbox[2] for n in nums] + [bb[2]]) + 2
            while True:  # 괄호에 붙은 위·아래 첨자 줄('𝐟𝑏')은 괄호를 넣은 뒤에야 같은 높이가 된다
                bb = _union([l.bbox for l in band])
                more = [ln for ln in pool if _is_fragment(ln) and id(ln) not in used and ln not in band and c0 <= ln.bbox[0] and ln.bbox[2] <= c1 and level(ln, bb)]
                if not more:
                    break
                band += more
            keep.append(Box(page=pno + 1, bbox=bb, cls="formula", lines=band))
            used |= {id(l) for l in band}
    # 식 번호만 남은 줄('(30a)')은 같은 높이 왼쪽의 가장 가까운 영역이 식이면 그 식에: 짧은 식이면 번호가 단 오른쪽 끝에 멀리 있어
    # _place_fragments(쪽 너비 반까지)가 못 붙였다. 그 영역이 낱말 없는 식 꼴 줄뿐인 글 상자면 모델이 식을 글로 잡은 것이라 수식으로
    for ln in [l for l in pool if id(l) not in used and numbered(l)]:
        left = [bx for bx in keep if bx.lines and bx.bbox[2] <= ln.bbox[0] + 2 and level(ln, bx.bbox)]
        bx = max(left, key=lambda b: b.bbox[2]) if left else None
        if bx is not None and bx.cls in ("text", "list-item") and all(_own_mathy([l]) for l in bx.lines if not _is_fragment(l)):
            bx.cls = "formula"
        if bx is not None and bx.cls == "formula":
            bx.lines.append(ln)
            bx.bbox = _union([bx.bbox, ln.bbox])
            used.add(id(ln))
    if texts and flow:
        body = sorted(_own_size([ln]) for bx in texts for ln in bx.lines)[sum(len(bx.lines) for bx in texts) // 2]
        prose: list = []
        for row in _rows_of([ln for ln in pool if id(ln) not in used and not _is_fragment(ln)]):
            for chunk in _own_chunks(row):
                bb = _union([l.bbox for l in chunk])
                stop, words, pchars, nonsp = _row_prose_stats(chunk)
                if (stop >= 2 and words >= 3 and pchars >= 0.4 * max(nonsp, 1) and 0.85 * body <= _own_size(chunk) <= 1.15 * body
                        and in_body(bb) and not text_rules.AFFIL.search(" ".join(_line_text(l) for l in chunk))):
                    last = prose[-1] if prose else None
                    if last and bb[1] - last.bbox[3] <= 0.8 * (bb[3] - bb[1]) and min(last.bbox[2], bb[2]) > max(last.bbox[0], bb[0]):
                        last.lines += chunk
                        last.bbox = _union([last.bbox, bb])
                    else:
                        prose.append(Box(page=pno + 1, bbox=bb, cls="text", lines=list(chunk)))
                    used |= {id(l) for l in chunk}
        keep += prose
    return [ln for ln in pool if id(ln) not in used]


def _own_size(lines: list) -> float:
    """줄들의 본문 글자 크기(글자 수가 가장 많은 크기)"""
    n: dict = {}
    for ln in lines:
        for sp in ln.spans:
            n[round(sp.size, 1)] = n.get(round(sp.size, 1), 0) + len(sp.text.strip())
    return max(n, key=n.get) if n else 0.0


def _own_mathy(lines: list) -> bool:
    """식 꼴 줄: 낱말(기능어 포함)이 없고, 글자 반 넘게 수식 글꼴이거나 연산자가 있다('Clearly dim H = …'는 글)"""
    stop, words, _pchars, nonsp = _row_prose_stats(lines)
    math = sum(len(sp.text.strip()) for ln in lines for sp in ln.spans if _is_math_font(sp.font))
    return stop + words == 0 and nonsp > 0 and (math >= 0.5 * nonsp or any(c in "=+−×∑∫∂≈≤≥∈→" for ln in lines for c in _line_text(ln)))


def _own_chunks(row: list) -> list:
    """한 행의 줄을 가로 틈(글자 크기 3배 넘게)에서 나눈다: 두 단 쪽에서 같은 높이의 왼쪽·오른쪽 단 줄을 한 덩이로 보지 않게"""
    out: list = []
    for ln in sorted(row, key=lambda l: l.bbox[0]):
        if out and ln.bbox[0] - max(l.bbox[2] for l in out[-1]) <= 3 * max(_own_size([ln]), 4.0):
            out[-1].append(ln)
        else:
            out.append([ln])
    return out


def _own_regions(pages: list) -> None:
    """내 모델 길의 영역 고치기: OWN_STEPS로 고른 옛 단계만, 옛 길(_pp_regions)과 같은 차례로."""
    for name, step in (("capsplit", _split_caption_tails), ("capsplit", _split_float_captions), ("capfig", _caption_figures),
                       ("figtext", _block_labels), ("figtext", _image_labels), ("formula", _split_formula_prose),
                       ("formula", _split_text_display_math), ("formula", _split_formula_at_text)):
        if name in OWN_STEPS:
            step(pages)
    if "items" in OWN_STEPS:
        for pr in pages:
            pr.boxes = [nb for bx in pr.boxes for nb in (_own_items(bx) if bx.cls == "list-item" else [bx])]
    if "indent" in OWN_STEPS:
        for pr in pages:
            pr.boxes = [nb for bx in pr.boxes for nb in (_indent_paragraphs(bx, ended=True) if bx.cls == "text" else [bx])]
        _join_split_paragraphs(pages)
    _insert_rule_bars(pages)


def _own_items(bx: Box) -> list:
    """목록 상자를 글머리(•·1.·(a))로 시작하는 행마다 항목으로 나눈다: 내 모델은 이어진 항목(첫 쪽 Highlights)을 한 상자로 잡기도 한다
    (정답과 옛 모델은 항목마다 상자)."""
    items: list = []
    for row in _rows_of(bx.lines):
        t = _line_text(min(row, key=lambda l: l.bbox[0])).lstrip()
        if not items or t[:1] in "•●○◦▪▫■◆◇►▶‣⁃∙" or LIST_ITEM_LINE_RE.match(t):
            items.append([])
        items[-1] += row
    return [Box(page=bx.page, bbox=_union([l.bbox for l in it]), cls=bx.cls, lines=it) for it in items] if len(items) > 1 else [bx]


def _own_kinds(all_boxes: list) -> None:
    """옛 길에서는 종류 다시 정하기 안에서 하던 것 가운데 내 모델 길에도 늘 필요한 것: 어느 블록에도 안 든 줄, 1~2쪽 글 상자에서
    떼어 낸 출판 정보 줄, '(continued on next page)'는 번역하지 않고 원문 그대로."""
    for bx in all_boxes:
        if bx.cls == "orphan" or getattr(bx, "_publication", False) or (bx.kind in ("text", "list") and CONTINUED_RE.match(bx._plain.strip())):
            bx.kind = "meta"


# 안전장치 1차(7단계): 분석이 이상할 수 있는 쪽을 분석 정보 탭에 '확인해 보세요'로 알린다(번역 동작은 바꾸지 않음).
# 문턱은 PaperLens_layout의 dev·lib58 정답 423쪽으로 맞춤(2026-12-08): 셋 중 하나면 알림 → 35쪽(8%)을 알리고 그중 60%가 번역 구분이
# 실제로 틀린 쪽(아무 쪽이나는 22%), 틀린 쪽의 22%를 알림. 점수 문턱은 종류 문턱(0.5)과 가까운 상자: 0.6 미만
CHECK_ORPHAN = 50  # 어느 상자에도 안 들어 번역하지 않는 원문(meta)으로 돌린 글자(공백 빼고)가 이만큼 넘으면
CHECK_LOW, CHECK_LOW_N = 0.6, 3  # 모델 점수가 CHECK_LOW보다 낮은 상자가 CHECK_LOW_N개 이상이면
CHECK_MATHY = 1  # 낱말 없이 식처럼 보이는 번역할 상자가 이만큼 이상이면


def _own_checks(all_boxes: list) -> dict:
    """쪽 → 이상할 수 있는 까닭들(orphan: 안 든 글이 많음, low: 점수 낮은 상자가 많음, mathy: 식처럼 보이는 번역 문단)."""
    st: dict = collections.defaultdict(collections.Counter)
    for bx in all_boxes:
        s = st[bx.page]
        n = len(re.sub(r"\s", "", getattr(bx, "_plain", "") or ""))
        s["orphan"] += n if bx.cls == "orphan" else 0
        s["low"] += bx.score is not None and bx.score < CHECK_LOW
        s["mathy"] += bool(bx.lines) and bx.kind in TRANSLATABLE_KINDS and _own_mathy(bx.lines)
    out = {}
    for page, s in sorted(st.items()):
        why = [k for k, hit in (("orphan", s["orphan"] > CHECK_ORPHAN), ("low", s["low"] >= CHECK_LOW_N),
                                ("mathy", s["mathy"] >= CHECK_MATHY)) if hit]
        if why:
            out[page] = why
    return out
