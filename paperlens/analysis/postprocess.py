"""문서 전체 보정(postprocess): 상자의 종류를 다시 정하고(머리말·첫 쪽·출판 정보·참고문헌 …) 문단 목록까지 차례로 부른다."""

from __future__ import annotations

import collections
import re

from . import own_model  # 바꿔 끼우는 값(OWN_STEPS)은 이 모듈을 거쳐 읽는다
from .columns import _split_cross_column
from .common import Box, PageRaw, _body_size, _line_text, _norm_key
from .figures import (
    _block_labels, _caption_figures, _figure_labels, _figure_notes, _fit_pictures, _image_labels, _split_caption_tails,
    _split_float_captions, _split_merged_tables, _split_table_over_figure, _split_text_pictures,
)
from .font_maps import _strip_subset
from .formulas import _header_formulas, _insert_rule_bars, _split_formula_at_text, _split_formula_prose, _split_text_display_math
from .overlay import _box_font_stats
from .own_model import _own_checks, _own_kinds, _own_regions
from .paragraphs import (
    _indent_paragraphs, _join_split_paragraphs, _promote_styled_headings, _split_front_table, _split_lead_label, _split_prose_tables,
    _split_side_columns, _split_step_labels, _split_title_lead,
)
from .patterns import (
    ABSTRACT_RE, AFFIL_RE, ALGO_STEP_RE, APPENDIX_RE, ARTICLE_INFO_PREFIX_RE, BACK_HEAD_RE, CAPTION_RE, CAPTION_SENTENCE_RE, CONTINUED_RE,
    COPYRIGHT_LINE_RE, CREDIT_RE, CREDIT_ROLE_RE, EDITORIAL_RE, EQNUM_END_RE, FLOW_KINDS, FOOTNOTE_HINT_RE, FOOTNOTE_START_RE,
    FORMAL_NOTE_RE, FRONT_STOP_RE, HEADING_NUM_RE, HIDDEN_KINDS, HISTORY_ONE_RE, HISTORY_RE, KEYWORDS_LEAD_RE, KEYWORDS_RE, LETTERSPACED_RE,
    LETTERSPACED_WORDS, MASTHEAD_RE, PAGE_NUM_RE, REFERENCES_RE, REF_ENTRY_RE, TERMINAL_RE,
)
from .prose_rows import _RELATIONS, _row_prose_stats, _rows_of
from .restore import line_text
from .rich_text import Dehyphenator, _clamp_math_boxes, _grow_math_to_drawings, assemble_box_text, assemble_line, plain_from_rich
from .segments import _pp_export

# ---------------------------------------------------------------------------
# 3단계: 문서 전체 분류 보정, 문단 연결, 목차
# ---------------------------------------------------------------------------


CLS_TO_KIND = {
    "title": "title",
    "section-header": "heading",
    "text": "text",
    "list-item": "list",
    "caption": "caption",
    "footnote": "footnote",
    "formula": "formula",
    "table": "table",
    "picture": "figure",
    "page-header": "header",
    "page-footer": "footer",
    "code": "code",
    "orphan": "text",
    "abstract": "abstract",  # 아래는 내 모델(own)에만 있는 종류
    "authors": "authors",
    "keywords": "keywords",
    "reference": "reference",
    "meta": "meta",
    "margin": "margin",
    "index": "index",
    "symbols": "symbols",
}


def _norm_repeat(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip().lower()))[:80]


def postprocess(pages: list[PageRaw], dh: Dehyphenator, title_hint: str = "", own: bool = False) -> dict:
    # 옛 길은 아래 단계를 모두 차례로 부른다. 내 모델 길(own)은 OWN_STEPS로 고른 옛 규칙만(모델이 정한 종류를 덮어쓰지 않게)
    _own_regions(pages) if own else _pp_regions(pages)
    st = (pages, dh, title_hint, *_pp_text(pages, dh, own))
    for name, step in (("vertical", _pp_vertical), ("repeats", _pp_repeats), ("front", _pp_front), ("fixes", _pp_fixes),
                       ("figtext", _pp_figure_text), ("meta", _pp_meta)):
        if not own or name in own_model.OWN_STEPS:
            step(*st)
    if own:
        _own_kinds(st[3])
        checks = _own_checks(st[3])
    _pp_levels(*st)
    if not own or "refs" in own_model.OWN_STEPS:
        _pp_refs(*st)
    out = _pp_export(*st)
    if own:
        out["checks"] = checks
    return out


def _pp_regions(pages: list[PageRaw]) -> None:
    _split_cross_column(pages)
    _header_formulas(pages)
    _split_merged_tables(pages)
    _split_caption_tails(pages)
    _split_float_captions(pages)
    _split_table_over_figure(pages)
    _caption_figures(pages)
    _block_labels(pages)
    _image_labels(pages)
    _split_text_pictures(pages)
    _figure_notes(pages)  # (그림 글 나누기 뒤: 문장 같은 설명 글이 든 그림을 본문을 삼킨 영역으로 보고 다시 나눴다)
    _fit_pictures(pages)
    _split_front_table(pages)  # (초록 상자 나누기보다 먼저: 제목이 '… Modeling Abstract'인 SAE 머리 표가 초록 상자로 보여 제목·저자·인용 줄이 한 문단이 되던 것)
    _split_prose_tables(pages)
    _split_side_columns(pages)
    _split_lead_label(pages)
    _split_step_labels(pages)
    _split_title_lead(pages)
    _split_formula_prose(pages)
    _split_text_display_math(pages)
    _split_formula_at_text(pages)
    _promote_styled_headings(pages)
    # 레이아웃 모델이 한 영역으로 묶은 여러 문단(번역이 한 문단으로 붙어 원문의 문단 나눔과 어긋난다)
    for pr in pages:
        pr.boxes = [nb for bx in pr.boxes for nb in (_indent_paragraphs(bx, ended=True) if bx.cls == "text" else [bx])]
    _join_split_paragraphs(pages)
    _insert_rule_bars(pages)
def _pp_text(pages: list[PageRaw], dh: Dehyphenator, own: bool = False) -> tuple:
    all_boxes: list[Box] = [bx for pr in pages for bx in pr.boxes]
    body = _body_size(all_boxes)
    guessed = {pr.pno + 1 for pr in pages if pr.restored}

    for bx in all_boxes:
        bx.kind = CLS_TO_KIND.get(bx.cls, "text")
        # 고정폭 글꼴(Courier 등)이 대부분인 여러 줄 글은 코드(원문 그대로): 교재의 MATLAB 코드가 본문으로 번역되고 줄이 한 문단으로 합쳐졌다
        if bx.kind in ("text", "list") and len(bx.lines) >= 2 and (not own or "mono" in own_model.OWN_STEPS):
            n = mono = 0
            for ln in bx.lines:
                for sp in ln.spans:
                    k = len(sp.text.strip())
                    n += k
                    mono += k if (sp.flags & 8 or re.search(r"courier|mono|consolas|menlo", sp.font, re.I)) else 0
            if n and mono >= 0.7 * n:
                bx.kind = "code"
        rich, plain = assemble_box_text(bx, dh, line_text) if bx.page in guessed else assemble_box_text(bx, dh)
        # 글머리 기호가 두 번('• •Young’s modulus': 기호 글꼴의 •와 글자 •가 겹쳐 찍힌 PDF)이면 하나로. 번역에 '• •'가 남던 것
        rich, plain = (re.sub(r"^(\s*)([•●▪◦‣∙])\s*\2\s*", r"\1\2 ", s) for s in (rich, plain))
        bx.text = rich
        bx._plain = plain  # type: ignore[attr-defined]
        bx._fs = _box_font_stats(bx)  # type: ignore[attr-defined]
        t = plain.strip()
        # 'A R T I C L E I N F O' → 'Article info' (알려진 머리글만; 암호문 같은 글자 나열은 그대로 둔다)
        if LETTERSPACED_RE.match(t) and t.replace(" ", "").lower() in LETTERSPACED_WORDS:
            bx.text = bx._plain = LETTERSPACED_WORDS[t.replace(" ", "").lower()]  # type: ignore[attr-defined]
            bx._math = bx._bare = bx._words = None  # type: ignore[attr-defined]
        # 'Keywords:' 아래 한 줄에 하나씩 적힌 키워드 → 'Keywords: a; b; c'
        elif len(bx.lines) >= 3:
            parts = [assemble_line(ln.spans) for ln in bx.lines]
            parts = [p for p in parts if p[1]]
            if parts and KEYWORDS_RE.match(parts[0][1]) and all(
                len(p[1]) < 70 and not re.search(r"[;,]$", p[1]) and re.match(r"[A-Z0-9(]", p[1]) for p in parts[1:]
            ):
                head = parts[0][1].strip().rstrip(":.—–-").strip()
                bx.text = f"{head}: " + "; ".join(p[0] for p in parts[1:])
                bx._math = bx._bare = bx._words = None  # type: ignore[attr-defined]
                bx._plain = f"{head}: " + "; ".join(p[1] for p in parts[1:])  # type: ignore[attr-defined]

    _grow_math_to_drawings(all_boxes, {pr.pno + 1: pr.drawings for pr in pages})
    _clamp_math_boxes(all_boxes)

    page_dims = {pr.pno + 1: (pr.width, pr.height) for pr in pages}
    page_drawings = {pr.pno + 1: pr.drawings for pr in pages}
    return all_boxes, body, page_dims, page_drawings

def _pp_vertical(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 세로 방향 텍스트(arXiv 여백 표기 등) → 여백
    for bx in all_boxes:
        if bx.lines and bx.kind in ("text", "header", "footer", "orphan"):
            vertical = sum(1 for ln in bx.lines if abs(ln.dir[0]) < 0.5)
            if vertical >= max(1, len(bx.lines) * 0.6):
                bx.kind = "margin"
                # 눕혀 찍은 표·그림의 세로 캡션('Table 3.2 …', 교재): 바로 옆(30pt 안)에 높이가 겹치는 표·그림 영역이 있으면 캡션이다(여백으로 버려 링크가 없었다)
                if CAPTION_RE.match(bx._plain or "") and any(
                    o.page == bx.page and o.kind in ("table", "figure") and min(o.bbox[3], bx.bbox[3]) - max(o.bbox[1], bx.bbox[1]) > 0.5 * (bx.bbox[3] - bx.bbox[1])
                    and -2 < max(o.bbox[0] - bx.bbox[2], bx.bbox[0] - o.bbox[2]) < 30 for o in all_boxes):
                    bx.kind = "caption"

def _pp_repeats(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 반복되는 머리말/꼬리말
    rep = collections.Counter()
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        # 레이아웃 모델이 어떤 쪽에서는 머리말로, 어떤 쪽에서는 본문으로 본 것도 함께 센다
        if bx.kind in FLOW_KINDS | {"heading", "header", "footer"} and (bx.bbox[3] < 0.09 * H or bx.bbox[1] > 0.91 * H):
            rep[_norm_repeat(bx._plain)] += 1
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        in_margin = bx.bbox[3] < 0.09 * H or bx.bbox[1] > 0.91 * H
        if not in_margin or bx.kind not in FLOW_KINDS | {"heading"}:
            continue
        t = bx._plain.strip()
        if (len(pages) >= 3 and rep[_norm_repeat(t)] >= 3) or PAGE_NUM_RE.match(t):
            bx.kind = "header" if bx.bbox[3] < 0.09 * H else "footer"
    # 쪽 맨 위에 다른 표시(내려받기 도장 등)가 있어 머리말 줄이 위 9% 밖으로 내려간 논문: 다른 쪽들에서 머리말로 잡힌 것과 같은 글이
    # 쪽 위·아래 15% 안에 짧게(두 줄까지) 있으면 머리말이다(본문으로 보면 쪽을 넘는 문장 한가운데에 머리말이 이어 붙는다)
    heads = collections.Counter(_norm_repeat(bx._plain) for bx in all_boxes if bx.kind in ("header", "footer") and bx._plain.strip())
    # 쪽 위·아래 15% 안에서 세 쪽 넘게 되풀이되는 짧은 글(아래 여백이 넓은 Wiley 논문의 'Copyright 2009 John Wiley & Sons, Ltd. Int. J. …'가
    # 각주로 잡혀 번역 대상이 되던 것). 그 글의 일부만 따로 뽑힌 조각('Int. J. Numer. Meth. Engng 2010; 81:939–970')도 머리말이다:
    # 본문으로 두면 다음 쪽 문단 앞에 이어 붙었다
    def edge(bx) -> bool:
        H = page_dims[bx.page][1]
        return bx.bbox[3] < 0.15 * H or bx.bbox[1] > 0.85 * H

    # (두 행까지: 왼쪽 저작권과 오른쪽 학술지 이름이 한 행에 따로 뽑혀 줄은 셋인 Wiley 꼬리말. 수식·참고문헌으로 잡힌 쪽,
    #  캡션 이름표 없이 캡션으로 잡힌 JASA 꼬리말 'J. Acoust. Soc. Am. 153 (4), April 2023'도)
    short = lambda bx: len(_rows_of(bx.lines)) <= 2  # noqa: E731
    repeatable = lambda bx: bx.kind in FLOW_KINDS | {"heading", "footnote", "formula", "reference"} or (bx.kind == "caption" and not CAPTION_RE.match(bx._plain))  # noqa: E731
    rep15 = collections.Counter(_norm_repeat(bx._plain) for bx in all_boxes if (repeatable(bx) or bx.kind in ("header", "footer")) and short(bx) and edge(bx) and bx._plain.strip())
    rep15 = {k: c for k, c in rep15.items() if c >= 3 and len(k) >= 12}
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        t = bx._plain.strip()
        n = _norm_repeat(t)
        if repeatable(bx) and short(bx) and len(t) >= 8 and edge(bx) and not CONTINUED_RE.match(t) and (
            (bx.kind != "footnote" and heads[n] >= 2)
            or (len(pages) >= 3 and (n in rep15 or (len(n) >= 12 and bx.bbox[1] > 0.5 * H and any(n in k for k in rep15))))
            # (조각 맞추기는 쪽 아래만: 1쪽 위 학술지 이름 'Mechanical Systems and Signal Processing'이 매 쪽 머리말의 일부라 숨겨지던 것)
        ):
            bx.kind = "header" if bx.bbox[3] < 0.5 * H else "footer"

def _pp_front(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 학술지 머리글(마스트헤드): 'Contents lists available at …'와 'journal homepage: …' 사이의 학술지 이름 등
    first = [bx for bx in all_boxes if bx.page == 1 and bx.kind not in HIDDEN_KINDS]
    if first:
        H1 = page_dims[1][1]
        marks = [i for i, b in enumerate(first) if b.bbox[1] < 0.3 * H1 and MASTHEAD_RE.search(b._plain)]
        if marks:
            for b in first[marks[0] : marks[-1] + 1]:
                if b.kind in ("text", "heading", "title", "list") and b.bbox[1] < 0.3 * H1:
                    b.kind = "meta"

    # 제목: PDF 정보(메타데이터·책갈피)의 제목과 같은 글이 1쪽에 있으면 그것, 아니면 1쪽 상단의 가장 큰 글자
    first = [bx for bx in first if bx.kind != "meta"]
    hinted = None
    if title_hint and first:
        H1 = page_dims[1][1]
        nh = _norm_key(title_hint)
        # 레이아웃 모델이 1쪽 위쪽의 큰 제목을 머리말(header)로 보기도 한다. 위 여백(9%) 밖에 있으면 제목 후보로도 본다
        tops = [bx for bx in all_boxes if bx.page == 1 and bx.kind == "header" and bx.bbox[3] >= 0.09 * H1]
        for bx in first + tops:
            if bx.kind not in ("heading", "text", "title", "list", "header") or bx.bbox[1] > 0.5 * H1:
                continue
            nb = _norm_key(bx._plain)
            if len(nb) >= 12 and (nb == nh or (nb in nh and len(nb) >= 0.6 * len(nh)) or (nh in nb and len(nh) >= 0.8 * len(nb))):
                hinted = bx
                break
    if hinted is not None:
        for bx in first:
            if bx.kind == "title" and bx is not hinted:
                bx.kind = "heading"
        hinted.kind = "title"
    elif first and not any(bx.kind == "title" for bx in first):
        H1 = page_dims[1][1]
        # 'Abstract', '1 Introduction' 같은 절 제목은 크게 써도 논문 제목이 아니다
        cands = [
            bx
            for bx in first
            if bx.bbox[1] < 0.4 * H1
            and bx.kind in ("heading", "text")
            and bx._fs["size"] >= body * 1.25
            and len(bx._plain) < 300
            and not (ABSTRACT_RE.match(bx._plain) or FRONT_STOP_RE.match(bx._plain) or HEADING_NUM_RE.match(bx._plain))
        ]
        if cands:
            top = max(cands, key=lambda b: (b._fs["size"], -b.bbox[1]))
            top.kind = "title"
        else:
            # 옛 학술지: 본문과 같은 크기의 대문자로만 쓴 제목(1쪽 위쪽의 첫 대문자 글). 제목이 본문으로 잡히면 번역되어 원문 제목이 가려진다
            caps = next(
                (
                    bx for bx in first
                    if bx.bbox[1] < 0.4 * H1 and bx.kind in ("heading", "text") and 20 <= len(bx._plain.strip()) < 300
                    and sum(c.isupper() for c in bx._plain) >= 0.9 * max(1, sum(c.isalpha() for c in bx._plain))
                    and not (ABSTRACT_RE.match(bx._plain) or FRONT_STOP_RE.match(bx._plain) or HEADING_NUM_RE.match(bx._plain) or MASTHEAD_RE.search(bx._plain))
                ),
                None,
            )
            if caps is not None:
                caps.kind = "title"
    # 여러 개로 나뉜 제목 합치기 표시는 생략(각각 title)

    # 초록
    for bx in all_boxes:
        if bx.page <= 2 and bx.kind == "text" and ABSTRACT_RE.match(bx._plain) and len(bx._plain) > 150:
            bx.kind = "abstract"

    # 1쪽 앞부분(front matter) 정리
    #  - 제목보다 위: 학술지 이름, 로고 옆 글, URL 등 → meta(번역하지 않음)
    #  - 제목 다음 ~ 초록/하이라이트/첫 절 이전: 저자, 소속, 투고·게재 날짜 → authors(번역하지 않음)
    if first:
        W1, H1 = page_dims[1]
        p1 = [b for b in all_boxes if b.page == 1]
        title_idx = next((i for i, b in enumerate(p1) if b.kind == "title"), None)
        if title_idx is not None:
            title_box = p1[title_idx]
            for b in p1[:title_idx]:
                if b.kind in ("text", "heading", "list") and b.bbox[3] <= title_box.bbox[1] + 2:
                    b.kind = "meta"
            for b in p1[title_idx + 1 :]:
                t = b._plain.strip()
                # 이름 머리글자로 시작하는 저자 줄('K. Sepahvand a,⇑, M. Scheffler b')은 'A. 소제목'이 아니다(쉼표·위첨자·다른 머리글자가 있다)
                names = bool(re.match(r"[A-Z]\.\s", t)) and ("," in t or "<sup>" in b.text or bool(re.search(r"\s[A-Z]\.\s", t)))
                if b.kind == "abstract" or (b.kind == "heading" and (ABSTRACT_RE.match(t) or FRONT_STOP_RE.match(t) or (HEADING_NUM_RE.match(t) and not names))):
                    break
                if b.kind == "text" and len(t) < 40 and (ABSTRACT_RE.match(t) or FRONT_STOP_RE.match(t)):
                    break  # 아직 본문으로 잡혀 있는 'Abstract' 머리글(아래에서 소제목이 된다)
                if b.kind == "text" and len(t) > 300 and not AFFIL_RE.search(t):
                    break
                if b.kind in ("text", "heading", "list"):
                    b.kind = "authors"

    # 저자로 잡힌 긴 산문은 초록이다('Abstract' 머리글 없이 제목 바로 아래 초록이 오는 ASME 학술지에서 모델이 초록을 저자로 답한다).
    # 위의 저자 묶기가 끝난 뒤에 고친다: 먼저 고치면 초록에서 멈춰 그 뒤에 오는 저자 이름이 소제목으로 남는다.
    # 초록 상자나 'Abstract' 머리글이 따로 있으면 그런 논문이 아니다(저자 기여 안내 'The first author conceived …'가 초록이 되지 않게)
    known = any(b.page <= 2 and (b.kind == "abstract" or (b.kind != "authors" and ABSTRACT_RE.match(b._plain))) for b in all_boxes)
    for b in all_boxes:
        words = b._plain.split()
        if (
            not known and b.page <= 2 and b.kind == "authors" and not AFFIL_RE.search(b._plain)
            and len(re.findall(r"[a-z]{2}\.\s+[A-Z]", b._plain)) >= 3 and sum(w[0].islower() for w in words) > 0.75 * len(words)
        ):
            b.kind = "abstract"

def _pp_fixes(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 본문(text)으로 분류된 각주 / 소제목 / 캡션 보정
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        fs = bx._fs
        t = bx._plain.strip()
        # 캡션 이름표('FIGURE 1 …')로 시작하고 그림·표 블록에 위아래로 맞닿은 각주·본문 블록은 캡션(쪽 아래의 작은 글씨라 각주로 잡히던 것)
        if (
            bx.kind in ("footnote", "text", "list")
            and CAPTION_RE.match(t)
            and len(t) < 600
            and not CAPTION_SENTENCE_RE.match(t)
            and any(
                o.page == bx.page and o.kind in ("figure", "table") and min(o.bbox[2], bx.bbox[2]) > max(o.bbox[0], bx.bbox[0])
                and (-4 < o.bbox[1] - bx.bbox[3] < 14 or -4 < bx.bbox[1] - o.bbox[3] < 14)
                for o in all_boxes
            )
        ):
            bx.kind = "caption"
            continue
        if bx.kind in ("text", "list") and bx.bbox[1] > 0.70 * H and fs["size"] and fs["size"] < body * 0.92 and len(t) < 600:
            # 아래쪽의 작은 글씨: 각주(교신저자, 이메일, DOI·저작권 표기 포함)
            if FOOTNOTE_START_RE.match(bx.text) or bx.text.startswith("<sup>") or bx.page == 1 or FOOTNOTE_HINT_RE.search(t):
                bx.kind = "footnote"
                continue
        if bx.kind in ("text", "list") and CONTINUED_RE.match(t):
            # '(continued on next page)': 본문 흐름에 끼면 쪽을 넘어 이어지는 문단과 한 문단이 된다
            bx.kind = "meta"
            continue
        if bx.kind == "text":
            if CAPTION_RE.match(t) and len(t) < 600 and not CAPTION_SENTENCE_RE.match(t):
                # 'Figure 3: ...' 로 시작하는 짧은 블록('Figure 11 presents the …'처럼 번호 뒤에 바로 소문자 낱말이 오는 본문 문장은 아니다)
                bx.kind = "caption"
                continue
            nlines = len(bx.lines)
            ends_sentence = t.endswith((".", "!", "?", ";")) and len(t) > 40
            if nlines <= 2 and 2 < len(t) <= 120 and not ends_sentence:
                strong = fs["bold"] > 0.6 or (fs["size"] >= body * 1.08)
                numbered = bool(HEADING_NUM_RE.match(t)) and (fs["bold"] > 0.5 or fs["italic"] > 0.6 or fs["size"] >= body * 1.05)
                if (strong or numbered) and not t.endswith(","):
                    bx.kind = "heading"
                    if not bx.level:
                        bx.level = 3
        if bx.kind == "heading" and not t:
            bx.kind = "text"
        if bx.kind in ("heading",) and len(t) > 200:
            bx.kind = "text"
        if bx.kind == "code" and fs["mono"] < 0.3:
            bx.kind = "text"
        if bx.kind in ("text", "list"):
            # 줄 번호를 1:, 2:, 3: … 차례로 매긴 알고리즘 상자는 코드처럼 원문 그대로 둔다(번역해 다시 흘리면 줄 구조가 무너진다)
            steps = [int(m.group(1)) for m in (ALGO_STEP_RE.match(_line_text(l)) for l in bx.lines) if m]
            # (줄 번호가 없어도 'Require:'·'Input:'으로 시작하는 세 줄 넘는 의사코드 상자도)
            first = _line_text(min(bx.lines, key=lambda l: (l.bbox[1], l.bbox[0]))) if bx.lines else ""
            if steps[:3] == [1, 2, 3] or (len(bx.lines) >= 4 and re.match(r"^\s*(Require|Ensure|Input|Output)\s*:", first)):
                bx.kind = "code"

    # 식 영역 안이나 두 식 사이에 홀로 놓인 연결어 줄('and', 'or')은 식의 일부로 원문 그대로 둔다(앞 문단에 이어 붙으면 번역이
    # 식 앞 문단 끝에 '그리고'로 붙는다)
    for bx in all_boxes:
        if bx.kind not in ("text", "heading") or len(bx.lines) != 1 or not re.fullmatch(r"(and|or|and hence|or equivalently|then|resp\.)[,.]?", bx._plain.strip()):
            continue
        cy = (bx.bbox[1] + bx.bbox[3]) / 2
        forms = [o for o in all_boxes if o.page == bx.page and o.kind == "formula"]
        inside = any(o.bbox[1] <= cy <= o.bbox[3] for o in forms)
        h = bx.bbox[3] - bx.bbox[1]
        between = any(o.bbox[3] <= bx.bbox[1] + 1 and bx.bbox[1] - o.bbox[3] < 2.5 * h for o in forms) and any(o.bbox[1] >= bx.bbox[3] - 1 and o.bbox[1] - bx.bbox[3] < 2.5 * h for o in forms)
        if inside or between:
            bx.kind = "formula"

def _pp_figure_text(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 그림·표 영역 안에 통째로 든 짧은 한 줄(문장 끝 없음)은 그 그림·표의 글자다(표 머리 칸 'fmax/Hz and Elements Per Wavelength'이
    # 본문으로 잡혀 번역되던 것)
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind != "text" or len(bx.lines) != 1 or not t or len(t.split()) > 12 or TERMINAL_RE.search(t) or re.match(r"[a-z]+(?:\s|$)", t):  # (문장 조각 'i are', 'and in terms of h as'는 빼고, 기호로 시작하는 'fmax/Hz and …'는)
            continue
        if any(o.page == bx.page and o.kind in ("figure", "table") and o.bbox[0] - 1 <= bx.bbox[0] and bx.bbox[2] <= o.bbox[2] + 1 and o.bbox[1] - 1 <= bx.bbox[1] and bx.bbox[3] <= o.bbox[3] + 1 for o in all_boxes):
            bx.kind = "figure"

    _figure_labels(pages, body)
    kept = {id(b) for pr in pages for b in pr.boxes}
    all_boxes[:] = [b for b in all_boxes if id(b) in kept]  # 그림에 합쳐진 글 블록

def _pp_meta(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 첫 쪽의 'Highlights' 이름표와 CRediT 저자 역할 문단('Sophie Cram: Writing – review & editing, …')은 출판·저자 정보다(원문 그대로)
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind in ("text", "heading") and ((bx.page <= 2 and re.fullmatch(r"(?i)highlights|graphical abstract", t)) or (CREDIT_RE.match(t) and len(CREDIT_ROLE_RE.findall(t)) >= 2)):
            bx.kind = "meta"
        # 어느 쪽이든 저작권 고지('… All rights reserved. No part of this publication …')와 ORCID 목록('ORCID', 'Sophie Cram https://orcid.org/…')
        elif bx.kind in ("text", "heading", "list", "footnote") and t and len(t) < 900 and (
            re.search(r"(?i)all rights reserved", t) or re.fullmatch(r"(?i)orcid(?: ids?)?", t) or len(re.sub(r"https?://orcid\.org/\S+", "", t)) < 0.5 * len(t)
        ):
            bx.kind = "meta"
        # 책 장 PDF 첫 쪽의 책 정보 줄('Engineering Vibroacoustic Analysis: …, First Edition. Edited by …')은 출판 정보(각주로 번역되던 것)
        elif bx.page == 1 and bx.kind in ("text", "footnote") and len(t) < 400 and re.search(r"\b(?:first|second|third|\d+(?:st|nd|rd|th))\s+edition\b.*\bedited by\s+[A-Z]", t, re.I):
            bx.kind = "meta"

    # 1~2쪽에서 글자를 하나씩 띄어 쓴 머리글(Elsevier 'a r t i c l e  i n f o  a b s t r a c t')은 출판 정보 이름표다: 번역하지 않고
    # 원문 그대로 둔다(번역하면 두 머리글이 '논문 정보 및 초록' 하나로 합쳐져 한쪽 자리에만 보인다)
    for bx in all_boxes:
        toks = bx._plain.split()
        if bx.page <= 2 and bx.kind in ("text", "heading", "list") and len(toks) >= 6 and all(len(t) == 1 and t.isalpha() for t in toks):
            bx.kind = "meta"

    # 1~2쪽의 출판·행정 정보 각주(교신 저자, 이메일, DOI·링크, 접수·게재일, 저작권·사용 허가, 연구비 지원, 주소)는
    # 번역하지 않고 원문 그대로 둔다(meta). 내용을 설명하는 각주는 그대로 번역한다.
    for bx in all_boxes:
        if bx.page > 2 or bx.kind not in ("footnote", "text", "list"):
            continue
        t = bx._plain.strip()
        if not t or len(t) > 900:
            continue
        if bx.kind != "footnote":
            # 본문으로 잡힌 것은 1쪽 아래쪽의 작은 글씨만
            H = page_dims[bx.page][1]
            if bx.page != 1 or bx.bbox[1] < 0.6 * H or not bx._fs["size"] or bx._fs["size"] >= body * 0.97:
                continue
        if FORMAL_NOTE_RE.search(t):
            bx.kind = "meta"

    # 1~2쪽의 키워드 목록은 번역하지 않고 원문 그대로 둔다(keywords). 편집 정보('Communicated by …',
    # 'Article history: Received …')와 'Article info' 머리글은 출판 정보(meta)로 둔다.
    # 'A R T I C L E I N F O'가 아래 내용과 한 블록으로 잡혔으면 그 머리글을 떼고 판단한다.
    for i, bx in enumerate(all_boxes):
        if bx.page > 2 or bx.kind not in ("text", "list", "heading", "abstract", "authors", "footnote"):
            continue
        t = bx._plain.strip()
        if not t or len(t) > 600:
            continue
        # 떼어 낸 출판 정보 줄, 접수 이력('Received …; Accepted …'), 저작권·DOI로 시작하는 짧은 상자
        if getattr(bx, "_publication", False) or (len(t) < 400 and HISTORY_RE.search(t)) or HISTORY_ONE_RE.match(t) or (len(t) < 300 and COPYRIGHT_LINE_RE.match(t)) or (len(t) < 200 and re.search(r"creativecommons\.org|\blicen[cs]e\s*\(https?://", t)):
            bx.kind = "meta"
            continue
        m = ARTICLE_INFO_PREFIX_RE.match(t)
        rest = t[m.end() :].strip() if m else t
        if KEYWORDS_LEAD_RE.match(rest):
            bx.kind = "keywords"
        elif KEYWORDS_RE.match(rest):
            # 'Keywords' 머리글만 따로 잡힌 경우: 바로 아래의 짧은 목록도 키워드
            bx.kind = "keywords"
            nx = next((b for b in all_boxes[i + 1 :] if b.kind not in HIDDEN_KINDS), None)
            if (
                nx is not None
                and nx.page == bx.page
                and nx.kind in ("text", "list", "authors")
                and len(nx._plain) < 400
                and not re.search(r"[a-z]{2}\.\s+[A-Z]", nx._plain)
                and 0 <= nx.bbox[1] - bx.bbox[3] < 30
            ):
                nx.kind = "keywords"
        elif EDITORIAL_RE.match(rest):
            bx.kind = "meta"
        elif m and not rest and bx.kind in ("heading", "authors", "text"):
            bx.kind = "meta"

    # 논문 첫 쪽(1~2쪽)에서 초록·서론 머리글 앞의 짧은 저자 줄('Caglar Gurbuz,a) Martin Eser, … and Steffen Marburg')과 소속 줄
    # ('Acoustic Division, PSA Peugeot-Citroën, …, France')은 저자 정보다(번역하지 않음). JASA는 표지 다음 쪽이 첫 쪽이다
    names = re.compile(r"^\s*([A-Z][\w'’\-]+\.?\s+){1,3}[A-Z][\w'’\-]+\s*(<sup>[^<]*</sup>)?\s*(,|\band\b)")
    affil = re.compile(r"\b(division|laboratoire|laborator(y|ies)|department|university|universit[éa]|institute|centre|center|corporation|school of|faculty)\b", re.I)
    for pg in (1, 2):
        idx = [i for i, b in enumerate(all_boxes) if b.page == pg]
        stop = next((i for i in idx if all_boxes[i].kind == "heading" and re.match(r"^\s*(abstract|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t|summary|i\.\s|1\.?\s+introduction|introduction)", all_boxes[i]._plain.strip(), re.I)), None)
        for i in idx:
            if stop is None or i >= stop:
                break
            b = all_boxes[i]
            if b.kind == "text" and len(b._plain.strip()) < 400 and (names.match(b.text or "") or affil.search(b._plain)):
                b.kind = "authors"

    # 책 장 PDF: 큰 장 번호('3')만 제목이 되면 바로 아래의 큰 글(장 이름 'Interior and Exterior Sound')이 제목이다(저자로 잡혀 있었다).
    # 장 번호는 원문 그대로 두는 출판 정보로
    tb = next((b for b in all_boxes if b.page == 1 and b.kind == "title"), None)
    if tb is not None and re.fullmatch(r"\d{1,3}", tb._plain.strip()):
        i = all_boxes.index(tb)
        nx = next((b for b in all_boxes[i + 1 : i + 4] if b.page == 1 and b.kind in ("authors", "text", "heading") and b._fs["size"] >= 1.3 * body), None)
        if nx is not None:
            tb.kind, nx.kind = "meta", "title"

    # 'Contact Information' 머리글 바로 아래의 연락처(소속·주소·이메일)는 저자 정보다
    for i, b in enumerate(all_boxes[:-1]):
        if b.kind == "heading" and re.match(r"^\s*(contact information|author information|corresponding author)\s*$", b._plain.strip(), re.I):
            for nx in all_boxes[i + 1 : i + 5]:
                if nx.kind == "reference" or nx.page != b.page or REFERENCES_RE.match(nx._plain.strip()) or APPENDIX_RE.match(nx._plain.strip()):
                    break
                if nx.kind == "text" and len(nx._plain) < 400:
                    nx.kind = "authors"

    # 그림 출처 표기('© SAE International and VIF.')는 원문 그대로. 목록으로 잡힌 번호 소제목('B.1.1. Convergence of …')과
    # 뒷부분 머리글('Data availability')은 소제목이다(번역하지 않고 원문으로 둔다).
    # 숫자 번호 소제목('2. Variance-based methods and Sobol’ decomposition')은 다른 번호 소제목과 글꼴(이름·크기)이 같을 때만
    # (본문 목록의 '1. Mesh generation'과 가르기 위해)
    def font_key(bx):
        c = collections.Counter()
        for ln in bx.lines:
            for sp in ln.spans:
                c[(_strip_subset(sp.font), round(sp.size))] += len(sp.text.strip())
        return c.most_common(1)[0][0] if c else None

    head_fonts = {font_key(b) for b in all_boxes if b.kind == "heading" and re.match(r"^\s*\d+(\.\d+)*\.?\s+[A-Z]", b._plain)}
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind in ("caption", "text") and len(t) < 120 and re.match(r"^\s*(©|ⓒ)", t):
            bx.kind = "meta"
        elif bx.kind == "list" and len(bx.lines) == 1 and len(t) < 90 and not re.search(r"[.:;,]\s*$", t) and (
            re.match(r"^\s*[A-Z](\.\d+){1,3}\.?\s+[A-Z]", t) or BACK_HEAD_RE.match(t)
            or (re.match(r"^\s*\d+(\.\d+){0,3}\.?\s+[A-Z]", t) and font_key(bx) in head_fonts)
        ):
            num = re.match(r"^\s*(\d+(?:\.\d+)*)", t)
            bx.kind, bx.level = "heading", len(num.group(1).split(".")) if num else 3

    # 소제목으로 잘못 잡힌 것 바로잡기
    #  - 'Fig. B.30.', 'Algorithm 2. …' → 캡션
    #  - 식 번호 '(15)'로 끝나거나 대부분 수식인 줄 → 수식
    #  - 소문자로 시작하는 짧은 조각('domain:') → 본문
    for bx in all_boxes:
        if bx.kind != "heading" or getattr(bx, "_is_ref_head", False):
            continue
        t = bx._plain.strip()
        if REFERENCES_RE.match(t) or APPENDIX_RE.match(t):
            continue
        if CAPTION_RE.match(t):
            bx.kind = "caption"
            continue
        math_len = sum(len(plain_from_rich(m)) for m in re.findall(r"<m>(.*?)</m>", bx.text))
        if (EQNUM_END_RE.search(t) and not HEADING_NUM_RE.match(t)) or math_len >= 0.4 * max(1, len(t)):
            bx.kind = "formula"
            continue
        # 변수를 본문 글꼴로 짠 번호 없는 식('v_Cb = Y_Cbc f̄_Sc', 번호 '(2)'는 따로 잡힘): 기능어 없이(낱말 하나까지) 등호·부등호가 있다
        if not HEADING_NUM_RE.match(t) and any(c in _RELATIONS for c in t) and bx.lines:
            stop, words, _pc, _ns = _row_prose_stats(bx.lines)
            if stop == 0 and words <= 1:
                bx.kind = "formula"
                continue
        # 쌍점으로 끝나는 여러 낱말 줄('Step 3: Interpolation and second set of PCE:')은 아래 목록을 여는 본문이다: 제목으로 두면 원문 그대로
        # 남아(다른 'Step' 줄은 번역됨) 바로 밑 번역 줄과 겹친다. 'ABSTRACT:' 같은 한 낱말 머리글은 제목 그대로
        # (번호로 시작하는 짧은 제목 '6.6. Experimental Observations:', '3. Materials and Methods:'는 제목 그대로)
        numbered_head = bool(re.match(r"^\d+(\.\d+)*\.?[\s.]+[A-Z]", t)) and len(t.split()) <= 8
        if (re.match(r"^[a-z]", t) and not re.match(r"^[a-z][.)]\s", t)) or (re.search(r"[:：]\s*$", t) and len(t.split()) >= 3 and not numbered_head):
            bx.kind = "text"
        # 한국어 문장('면 커버에 분포한다.': 단 맨 위로 넘어간 문장 끝)은 소제목이 아니다(한국어 소제목은 '…다.'로 끝나지 않는다)
        elif re.search(r"[가-힣]다\.$", t):
            bx.kind = "text"

    # 본문 문장으로 시작하는 캡션('Fig. 2a shows …', 'Figs. 9 and 10 present …', 'Fig. 9는 …')은 본문이다(레이아웃 모델이 캡션으로 잡던 것)
    for bx in all_boxes:
        if bx.kind == "caption" and CAPTION_SENTENCE_RE.match(bx._plain):
            bx.kind = "text"

    # 같은 이름표의 캡션이 그림·표 없이 위아래로 바로 붙어 쌓이면 캡션이 아니라 목록 줄이다('Plate 1: dimensions …', 'Plate 2: …':
    # 'plate'가 캡션 이름표 낱말이라 본문의 자료 목록이 캡션이 되었다). 캡션은 저마다 그림·표에 딸려 있어 둘이 바로 붙지 않는다
    caps = [bx for bx in all_boxes if bx.kind == "caption" and bx.lines]
    lab = lambda bx: (lambda m: m and m.group(1).lower().rstrip("."))(CAPTION_RE.match(bx._plain))  # noqa: E731
    stacked: list = []
    for a in caps:
        for b in caps:
            if a is b or a.page != b.page or not lab(a) or lab(a) != lab(b):
                continue
            size = max(bx._fs["size"] or 0 for bx in (a, b)) or 10.0
            if abs(a.bbox[0] - b.bbox[0]) <= size and 0 <= b.bbox[1] - a.bbox[3] <= 0.8 * size:
                stacked += [a, b]
    for bx in stacked:
        bx.kind = "list"

    # 같은 번호의 캡션이 둘이면('TABLE 8 Average …'와 표 아래 'Table 8. We see that …') 본문 글꼴로 짠 쪽은 본문이다:
    # 단을 넘어 이어지는 문장의 뒷부분이 캡션이 되어 앞 문장이 엉뚱한 다음 문단과 이어졌다
    def main_font(bx):
        c = collections.Counter()
        for ln in bx.lines:
            for sp in ln.spans:
                c[_strip_subset(sp.font)] += len(sp.text.strip())
        return c.most_common(1)[0][0] if c else ""

    body_font = collections.Counter()
    for bx in all_boxes:
        if bx.kind == "text":
            body_font[main_font(bx)] += len(bx._plain)
    body_font = body_font.most_common(1)[0][0] if body_font else ""
    labels = collections.defaultdict(list)
    for bx in all_boxes:
        m = bx.kind == "caption" and re.match(r"^\s*(fig\.?|figure|table|tab\.)\s*([A-Z]?\.?\s?[0-9IVXivx]+)", bx._plain, re.I)
        if m and not re.search(r"\(\s*cont(?:inued|'d)?\b", bx._plain, re.I):  # 다음 쪽으로 이어진 표의 'Table 3.2 (Continued)'는 같은 번호로 세지 않는다
            labels[("fig" if m.group(1).lower().startswith("fig") else "tab", m.group(2).replace(" ", "").upper())].append(bx)
    for group in labels.values():
        fonts = [main_font(bx) for bx in group]
        if len(group) > 1 and body_font and any(f != body_font for f in fonts):
            for bx, f in zip(group, fonts):
                if f == body_font:
                    bx.kind = "text"

def _pp_levels(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 소제목 수준: 번호 깊이 우선, 없으면 글자 크기
    head_sizes = sorted(
        {round(bx._fs["size"]) for bx in all_boxes if bx.kind == "heading" and bx.cls == "section-header"},
        reverse=True,
    )
    for bx in all_boxes:
        if bx.kind != "heading":
            continue
        t = bx._plain.strip()
        m = re.match(r"^\s*(?:§\s*)?(\d+(?:\.\d+)*)\.?\s", t)
        ma = re.match(r"^\s*[A-Z]((?:\.\d+)+)\.?\s", t)  # 부록 번호 'A.1.', 'B.1.2.'
        if m:
            bx.level = min(4, m.group(1).count(".") + 1)
        elif ma:
            bx.level = min(4, ma.group(1).count(".") + 1)
        elif APPENDIX_RE.match(t):
            bx.level = 1
        elif re.match(r"^\s*[IVX]+\.\s", t):
            bx.level = 1
        elif re.match(r"^\s*[A-Z]\.\s", t):
            bx.level = 2
        elif bx.cls == "section-header" and head_sizes:
            try:
                bx.level = min(3, head_sizes.index(round(bx._fs["size"])) + 1)
            except ValueError:
                bx.level = 2
        else:
            bx.level = 3

def _pp_refs(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 참고문헌 구간
    in_refs = False
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind in ("heading", "title", "text") and REFERENCES_RE.match(t):
            bx.kind = "heading"
            bx.level = bx.level or 1
            in_refs = True
            bx._is_ref_head = True  # type: ignore[attr-defined]
            continue
        if in_refs:
            if bx.kind == "heading":
                # 부록·감사의 글(SAE 논문은 참고문헌 뒤에 'Acknowledgments'가 온다) 등 새 절이 시작되면 참고문헌 구간 종료
                if APPENDIX_RE.match(t) or BACK_HEAD_RE.match(t) or re.match(r"^\s*([A-Z]|\d+)(\.\d+)*\.?\s+[A-Z]", t):
                    in_refs = False
                else:
                    bx.kind = "reference"
                continue
            if bx.kind in ("text", "list", "orphan", "footnote", "authors"):
                bx.kind = "reference"
    # 'References' 제목을 읽지 못한 논문(제목 글자가 비어 뽑힘): 끝쪽에 참고문헌 항목으로 시작하는 글 상자가 셋 넘게 이어지면
    # 그 묶음(쪽이 한 쪽 넘게 끊기지 않는 것)의 첫 항목부터 참고문헌으로 본다(부록 등 새 절 제목에서 멈춤).
    # 같은 쪽에서 그 앞에 있어도 항목이 든 상자('Data availability [2] El Khatiri W, …'처럼 옆 단과 붙어 뽑힌 것)는 참고문헌
    if not any(getattr(bx, "_is_ref_head", False) for bx in all_boxes):
        body_kinds = ("text", "list", "orphan", "footnote")
        starts = [i for i, bx in enumerate(all_boxes) if bx.kind in body_kinds and REF_ENTRY_RE.match(bx._plain.strip())]
        k = len(starts) - 1
        while k > 0 and all_boxes[starts[k - 1]].page >= all_boxes[starts[k]].page - 1:
            k -= 1
        if len(starts) - k >= 3:
            first, p0 = starts[k], all_boxes[starts[k]].page
            for i, bx in enumerate(all_boxes):
                t = bx._plain.strip()
                if i < first:
                    if bx.page == p0 and bx.kind in body_kinds and REF_ENTRY_RE.search(t):
                        bx.kind = "reference"
                    continue
                if bx.kind == "heading" and (APPENDIX_RE.match(t) or BACK_HEAD_RE.match(t) or re.match(r"^\s*([A-Z]|\d+)(\.\d+)*\.?\s+[A-Z]", t)):
                    break
                if bx.kind in body_kinds:
                    bx.kind = "reference"

    # 제목도 대괄호 번호도 없는 참고문헌 목록(AIP 형식의 위첨자 번호 '1S. Li, …', '12. Author …'): 번호가 1부터 차례로 이어지는
    # 항목이 다섯 넘게 문서 끝쪽까지 가고 대부분에 연도가 있으면 참고문헌이다(본문의 번호 목록은 짧고 연도가 없다)
    if not any(bx.kind == "reference" for bx in all_boxes):
        body_kinds = ("text", "list", "orphan", "footnote")
        num_re = re.compile(r"^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)]?)\s*(?=[A-Z])")
        cand = []
        for i, bx in enumerate(all_boxes):
            m = num_re.match(bx._plain) if bx.kind in body_kinds else None
            if m:
                cand.append((i, int(m.group(1) or m.group(2) or m.group(3))))
        start = next((k for k in range(len(cand) - 1, -1, -1) if cand[k][1] == 1), None)
        chain = cand[start:] if start is not None else []
        steady = all(0 < b[1] - a[1] <= 3 for a, b in zip(chain, chain[1:]))
        dated = sum(1 for i, _n in chain if re.search(r"\b(?:19|20)\d{2}\b", all_boxes[i]._plain))
        if len(chain) >= 5 and steady and dated >= 0.6 * len(chain) and all_boxes[chain[-1][0]].page >= len(pages) - 1:
            for bx in all_boxes[chain[0][0] :]:
                t = bx._plain.strip()
                if bx.kind == "heading" and (APPENDIX_RE.match(t) or BACK_HEAD_RE.match(t) or re.match(r"^\s*([A-Z]|\d+)(\.\d+)*\.?\s+[A-Z]", t)):
                    break
                if bx.kind in body_kinds:
                    bx.kind = "reference"

    # 제목도 번호도 없는 저자·연도 참고문헌 목록(JASA 형식 'Soize, C. (2000). “…”'): '성, 이름 머리글자. … (연도)'로 시작하는 항목이
    # 다섯 넘게 이어져 문서 끝쪽까지 가면 첫 항목부터 참고문헌이다. 항목 사이에는 짧은 이어짐 조각('5th ed. …')이나 그림·머리말만 낀다.
    # (본문으로 남으면 목록이 번역되고, 본문의 '(Soize, 2000)' 인용을 이을 곳이 없다)
    if not any(bx.kind == "reference" for bx in all_boxes):
        body_kinds = ("text", "list", "orphan", "footnote")
        entry = re.compile(r"^\s*[A-Z][\w'’\-]*[a-zà-ÿ][\w'’\-]*(?:[ \-][A-Z][\w'’\-]+)*,\s+(?:[A-Z][a-z]?\.[\s\-]?)+")
        dated = re.compile(r"\((?:19|20)\d{2}[a-z]?\)|,\s*(?:19|20)\d{2}[a-z]?\.")
        idx = [i for i, bx in enumerate(all_boxes) if bx.kind in body_kinds and entry.match(bx._plain) and dated.search(bx._plain[:300])]
        run: list = []
        for i in reversed(idx):
            if run:
                between = [b for b in all_boxes[i + 1 : run[0]] if b.kind in body_kinds]
                if any(len(b._plain) > 400 for b in between):  # 단을 넘어간 항목의 이어지는 조각은 끊지 않는다
                    break
            run.insert(0, i)
        if len(run) >= 5 and all_boxes[run[-1]].page >= len(pages) - 1:
            for bx in all_boxes[run[0] :]:
                if bx.kind == "heading" and APPENDIX_RE.match(bx._plain.strip()):
                    break
                if bx.kind in body_kinds:
                    bx.kind = "reference"
