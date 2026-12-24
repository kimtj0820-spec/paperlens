"""번역본 PDF 내보내기: 겹쳐 보기 모양 그대로 원문 PDF 위에 번역을 얹는다.

화면(겹쳐 보기)이 쪽마다 그린 결과에서 덮개 상자, 글자 하나하나의 자리, 글 속 수식 그림의 자리(pt)를 받는다.
덮개 자리를 종이색으로 덮은 뒤, 같은 자리에 같은 글꼴로 글자를 놓는다.
줄 나눔·글자 간격은 화면에서 이미 정해졌으므로 여기서는 다시 계산하지 않는다.
글 속 수식은 화면처럼 원문의 그 자리를 잘라 낸 그림으로 넣는다.
"""

from __future__ import annotations

import math
import os
import sys
import threading
from pathlib import Path

import pymupdf

from .. import config
from ..i18n import msg as _msg

FONTS_DIR = config.APP_DIR / "fonts"
WIN_FONTS = Path(os.environ.get("WINDIR") or r"C:\Windows") / "Fonts"
# 맥에는 아래 윈도우 글꼴이 없어 비슷한 맥 글꼴을 차례대로 찾는다(없으면 다음 글꼴로 넘어간다)
MAC_FONT_DIRS = [Path("/System/Library/Fonts/Supplemental"), Path("/System/Library/Fonts"), Path("/Library/Fonts")]
MAC_FONTS = {
    "batang.ttc": ["AppleMyungjo.ttf"],
    "cambria.ttc": ["STIXTwoMath.otf", "STIXGeneral.otf", "Times New Roman.ttf"],
    "seguisym.ttf": ["Apple Symbols.ttf"],
}

# 앱 글꼴(고딕·명조)에 없는 글자는 화면(브라우저)처럼 다른 글꼴로 채운다:
# 명조에 없는 한글은 바탕, 그리스 문자·수식 문자는 Cambria, 기호는 Segoe UI Symbol, 그 밖(한자 등)은 PyMuPDF에 든 글꼴
CHAINS = {
    ("sans", 0): ["pl-sans-kr-400.ttf"],
    ("sans", 1): ["pl-sans-kr-700.ttf"],
    ("serif", 0): ["pl-serif-400.ttf", "batang.ttc"],
    ("serif", 1): ["pl-serif-700.ttf", "batang.ttc"],
    ("math", 0): ["cambria.ttc"],
    ("math", 1): ["cambria.ttc"],
}
FALLBACK = ["cambria.ttc", "seguisym.ttf", "pl-sans-kr-400.ttf", "cjk"]
# 한글 글꼴에는 기울임꼴이 없어 브라우저처럼 비스듬히 기울여 그린다
ITALIC = pymupdf.Matrix(1, 0, 0.2, 1, 0, 0)
LIGHT = (0.957, 0.957, 0.957)  # 어두운 바탕 위의 글자색(화면과 같은 #f4f4f4)

_lock = threading.Lock()  # PyMuPDF 문서·글꼴은 여러 스레드가 동시에 쓰면 안 된다
_fonts: dict[str, pymupdf.Font | None] = {}
_picked: dict[tuple, pymupdf.Font] = {}


def _font(name: str) -> pymupdf.Font | None:
    if name not in _fonts:
        try:
            if name == "cjk":
                _fonts[name] = pymupdf.Font("cjk")
            else:
                if sys.platform == "darwin":
                    cands = [FONTS_DIR / name] + [d / n for n in MAC_FONTS.get(name, []) for d in MAC_FONT_DIRS]
                else:
                    cands = [FONTS_DIR / name, WIN_FONTS / name]
                path = next((p for p in cands if p.exists()), None)
                _fonts[name] = pymupdf.Font(fontfile=str(path)) if path else None
        except Exception:
            _fonts[name] = None
    return _fonts[name]


def _pick(family: str, bold: int, ch: str) -> pymupdf.Font:
    """이 글자를 그릴 글꼴: 차례대로 보아 글자가 있는 첫 글꼴"""
    key = (family, bold, ch[0])
    f = _picked.get(key)
    if f is None:
        names = CHAINS[(family, bold)] + FALLBACK
        fonts = [x for x in map(_font, names) if x]
        if not fonts:
            raise RuntimeError(_msg("export_pdf.no_fonts"))
        f = next((x for x in fonts if x.has_glyph(ord(ch[0]))), fonts[0])
        _picked[key] = f
    return f


def _num(v, lo: float = -1e5, hi: float = 1e5) -> float:
    v = float(v)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError("number out of range")
    return v


def _rect(v) -> pymupdf.Rect:
    if not isinstance(v, list) or len(v) != 4:
        raise ValueError("bad rect")
    return pymupdf.Rect(*[_num(x) for x in v])


def _items(v, limit: int) -> list:
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > limit:
        raise ValueError("bad list")
    return v


def _paper_color(pix: pymupdf.Pixmap, z: float, r: pymupdf.Rect) -> tuple:
    """덮개 자리의 종이색: 원문 쪽 그림에서 가장 많이 쓰인 색"""
    ir = pymupdf.IRect(r * z) & pix.irect
    if ir.is_empty:
        return (1.0, 1.0, 1.0)
    _, px = pix.color_topusage(clip=ir)
    return tuple(b / 255 for b in px[:3])


def _draw_page(doc: pymupdf.Document, src: pymupdf.Document, item: dict, images: dict) -> None:
    pno = int(item["page"]) - 1
    if not 0 <= pno < doc.page_count:
        raise ValueError("bad page")
    page = doc[pno]
    covers = [_rect(r) for r in _items(item.get("covers"), 3000)]
    if not covers:
        return
    z = min(2.0, 800 / max(1.0, page.rect.width))
    pix = src[pno].get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
    dark = []
    shape = page.new_shape()
    for r in covers:
        c = _paper_color(pix, z, r)
        dark.append(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] < 0.42)
        shape.draw_rect(r)
        shape.finish(color=None, fill=c, width=0)
    # 덮개 아래 원문 글자는 지우지 않고 덮기만 한다(화면과 같음). PDF의 글자 지우기는 덮개에 조금 걸친
    # 이웃 수식의 글자까지 통째로 지워서 쓰지 않는다.
    shape.commit()
    # 번역에 덮인 원래 링크(참고문헌 번호 등)는 엉뚱한 자리에 남게 되므로 뺀다
    for ln in page.get_links():
        c = (ln["from"].tl + ln["from"].br) / 2
        if any(c in r for r in covers):
            page.delete_link(ln)

    for im in _items(item.get("imgs"), 20000):
        q = int(im["p"]) - 1
        if not 0 <= q < src.page_count:
            raise ValueError("bad page")
        nb = [_num(v, 0, 1) for v in _items(im.get("clip"), 4)]
        if len(nb) != 4 or nb[2] <= nb[0] or nb[3] <= nb[1]:
            raise ValueError("bad clip")
        key = (q, *nb)
        if key in images:  # 같은 수식 조각은 한 번만 넣고 다시 쓴다
            page.insert_image(_rect(im["r"]), xref=images[key])
            continue
        W, H = src[q].rect.width, src[q].rect.height
        # shortcut: 수식은 원문을 400dpi 그림으로 옮긴다(화면의 수식 그림과 같은 방식). 아주 크게 확대하면 조금 흐려진다.
        # 선이 더 선명해야 하면 같은 문서 안 Form XObject로 바꿀 것(show_pdf_page는 그 쪽의 그림·도형까지 통째로 복사해 파일이 두 배가 된다).
        mp = src[q].get_pixmap(dpi=400, clip=pymupdf.Rect(nb[0] * W, nb[1] * H, nb[2] * W, nb[3] * H), alpha=False)
        images[key] = page.insert_image(_rect(im["r"]), pixmap=mp)

    writers: dict[tuple, pymupdf.TextWriter] = {}
    for run in _items(item.get("runs"), 50000):
        family = run.get("f") if run.get("f") in ("sans", "serif", "math") else "sans"
        bold = 1 if run.get("b") else 0
        size = _num(run["s"], 0.5, 400)
        y = _num(run["y"])
        gs, xs = _items(run.get("g"), 5000), [_num(x) for x in _items(run.get("x"), 5000)]
        if len(gs) != len(xs) or not gs:
            raise ValueError("bad run")
        c = _items(run.get("c"), 3)
        color = tuple(_num(v, 0, 255) / 255 for v in c) if len(c) == 3 else (0.086, 0.086, 0.086)
        start = pymupdf.Point(xs[0], y)
        if any(d and start in r for d, r in zip(dark, covers)):
            color = LIGHT
        tw = pymupdf.TextWriter(page.rect) if run.get("i") else writers.get(color) or writers.setdefault(color, pymupdf.TextWriter(page.rect))
        for g, x in zip(gs, xs):
            if not isinstance(g, str) or not g or len(g) > 16:
                raise ValueError("bad glyph")
            tw.append((x, y), g, font=_pick(family, bold, g), fontsize=size)
        if run.get("i"):
            tw.write_text(page, color=color, morph=(start, ITALIC))
    for color, tw in writers.items():
        tw.write_text(page, color=color)


def build(pdf_path: Path, pages) -> bytes:
    """pages: 쪽마다 {page, covers: [[x0,y0,x1,y1]], imgs: [{r, p, clip}], runs: [{f, b, i, s, c, y, g: [글자], x: [x]}]} (pt)"""
    pages = _items(pages, 5000)
    with _lock:
        doc = pymupdf.open(str(pdf_path))
        src = pymupdf.open(str(pdf_path))  # 종이색을 읽고 수식을 떼어 올 원문(손대지 않는다)
        try:
            # 화면(분석 결과)의 좌표는 회전을 푼 쪽 기준이다
            for d in (doc, src):
                for p in d:
                    if p.rotation:
                        p.remove_rotation()
            images: dict = {}
            for item in pages:
                if not isinstance(item, dict):
                    raise ValueError("bad page")
                _draw_page(doc, src, item, images)
            doc.subset_fonts()
            return doc.tobytes(garbage=3, deflate=True)
        finally:
            doc.close()
            src.close()
