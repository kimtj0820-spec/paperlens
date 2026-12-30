"""불량 쪽(스캔·글꼴 깨짐)의 글을 쪽 그림에서 되살리는 길(vision.json의 쪽 기록).

prepare_page: 레이아웃 모델의 상자를 번호 붙인 조각 그림으로 → (밖에서 AI가 읽음) → finish_page: 읽은 줄마다 쪽 위의 자리를 재어 저장용 기록으로.
page_lines: 저장된 기록을 분석기의 글줄(Line/Span)로. 그 뒤로는 뽑은 글줄과 같은 규칙이 돈다.
좌표는 모두 돌림을 푼 쪽의 pt. AI는 여기서 부르지 않는다."""

from __future__ import annotations

import itertools
import re
import statistics
import unicodedata

import numpy as np
import pymupdf

from . import layout_model  # 바꿔 끼우는 값(detect)은 이 모듈을 거쳐 읽는다
from .common import Box, Line, Span, _area, _inter
from .rich_text import _M_RE, _escape

UNSENT = ("figure", "header", "footer")
PAD = 4.0  # 조각 둘레 여백(pt): 상자가 글자에 꼭 맞아 그대로 자르면 획 끝이 잘린다
LABEL = 64  # 번호 칸 너비(px)
INK_DPI = 100

TEXT_FONT, MATH_FONT = "Restored", "Restored-STIXMath"  # (식 꼴 줄을 가리는 규칙이 수식 글꼴로 알아보는 이름: MATH_FONT_RE)
SCRIPTS = {"sub": 1 << 28, "sup": 1 << 29}  # Span.flags에 적는 첨자 표시(글꼴 정보가 쓰는 자리와 DRAWN_GLYPH는 피한다)
_TAG_RE = re.compile(r"<(/?)(m|sub|sup)>")
_ENTITY = {"&lt;": "<", "&gt;": ">", "&amp;": "&"}
_LOW = set("gjpqyQ,;()[]{}|/_$@çμβγρφχψηζξ")  # 기준선 아래로 내려가는 글자


# ---------- 쪽 그림과 조각 ----------


def _open_page(doc: pymupdf.Document, pno: int) -> pymupdf.Page:
    page = doc.load_page(pno)
    page.remove_rotation()  # 분석기와 같은 좌표
    return page


def _gray(page: pymupdf.Page, dpi: int) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def _pick(boxes: list, W: float, H: float) -> list:
    """같은 글을 두 번 읽지 않게 겹친 상자를 뺀다: 점수가 더 높은 상자에 거의 다 든 것(그림 속 캡션은 남긴다)과 쪽을 다 덮는 그림(스캔 그림 자체)."""
    keep: list = []
    for b in sorted(boxes, key=lambda b: -b[5]):
        if b[4] == "figure" and _area(b) > 0.7 * W * H:
            continue
        if any(_inter(b, k) >= 0.7 * _area(b) and not (b[4] == "caption" and k[4] == "figure") for k in keep):
            continue
        keep.append(b)
    if all(b[4] in UNSENT for b in keep):
        keep.append([0.0, 0.0, W, H, "text", 0.5])  # 글 상자를 하나도 못 찾은 쪽은 통째로
    return [[*(round(float(v), 2) for v in b[:4]), b[4], round(float(b[5]), 3)] for b in keep]


def _piece(img: np.ndarray, boxes: list, i: int, z: float, pad: float) -> np.ndarray:
    """상자 i의 조각. 이웃 상자의 글은 희게 지운다(여백에 걸친 줄, 이 상자 안에 따로 잡힌 상자): 옆 조각의 글이 두 번 읽히지 않게."""
    h, w = img.shape
    rect = lambda b, p=0.0: (max(0, int((b[0] - p) * z)), max(0, int((b[1] - p) * z)), min(w, int(np.ceil((b[2] + p) * z))), min(h, int(np.ceil((b[3] + p) * z))))  # noqa: E731
    b = boxes[i]
    x0, y0, x1, y1 = rect(b, pad)
    out = img[y0:y1, x0:x1].copy()

    def cut(r) -> tuple:
        return slice(max(r[1] - y0, 0), max(r[3] - y0, 0)), slice(max(r[0] - x0, 0), max(r[2] - x0, 0))

    around = [o for j, o in enumerate(boxes) if j != i and _inter(o, b) < 0.7 * _area(b)]  # (이 상자를 품은 큰 상자는 뺀다)
    for o in around:
        out[cut(rect(o))] = 255
    own = rect(b)
    out[cut(own)] = img[own[1] : own[3], own[0] : own[2]]
    for o in around:
        if _inter(o, b) >= 0.7 * _area(o):
            out[cut(rect(o))] = 255
    return out


def _ink(a: np.ndarray) -> np.ndarray:
    """바탕(가운데값)보다 뚜렷이 어두운 점. 어두운 바탕에 흰 글자면 밝은 점. 잡티 한 점은 옆 점이 없으면 뺀다."""
    if not a.size:
        return np.zeros(a.shape, bool)
    bg = float(np.median(a))
    on = a < 0.65 * bg if bg > 110 else a > bg + 0.5 * (255 - bg)
    n = np.pad(on, 1).astype(np.uint8)
    return on & (n[:-2, 1:-1] + n[2:, 1:-1] + n[1:-1, :-2] + n[1:-1, 2:] >= 1)


def _numbered(piece: np.ndarray, n: int) -> bytes:
    """왼쪽 흰 여백에 검은 바탕 흰 번호를 그려 넣은 PNG(논문 글자와 헷갈리지 않게 글자색을 뒤집는다)."""
    doc = pymupdf.open()
    pg = doc.new_page(width=LABEL - 16, height=34)
    pg.draw_rect(pg.rect, color=(0, 0, 0), fill=(0, 0, 0))
    pg.insert_text(((LABEL - 16 - pymupdf.get_text_length(str(n), "hebo", 26)) / 2, 26.5), str(n), fontsize=26, fontname="hebo", color=(1, 1, 1))
    tag = _gray(pg, 72)
    doc.close()
    h, w = piece.shape
    out = np.full((max(h, 34) + 16, LABEL + w + 8), 255, np.uint8)
    out[8 : 8 + tag.shape[0], 8 : 8 + tag.shape[1]] = tag
    out[8 : 8 + h, LABEL : LABEL + w] = piece
    return pymupdf.Pixmap(pymupdf.csGRAY, out.shape[1], out.shape[0], out.tobytes(), False).tobytes("png")


def prepare_page(path: str, pno: int, why: str, dpi: int = 200, model=None) -> dict:
    """쪽(0부터)의 상자를 찾아 읽을 조각을 만든다 → {"record": {why, boxes, units}, "images": [PNG]}. images[i]가 번호 i+1, 번호는 읽는 차례.
    shortcut: 모델이 상자를 못 찾은 글(기울고 잡음 많은 스캔의 'and' 같은 한 줄)은 빠진다. 자주 보이면 상자 밖의 잉크를 줄로 묶어 조각으로 더한다."""
    from .own_model import OWN_CLS

    with pymupdf.open(path) as doc:
        page = _open_page(doc, pno)
        W, H = page.rect.width, page.rect.height
        boxes = _pick(layout_model.detect(page, model) if model else layout_model.detect(page), W, H)
        img = _gray(page, dpi)
    # (줄 수를 아직 몰라 모두 세 줄로 친다: 단 사이는 세 줄 이상인 글 상자로 찾는다)
    todo = [Box(page=k, bbox=tuple(b[:4]), cls=OWN_CLS.get(b[4], b[4]), lines=[None] * 3) for k, b in enumerate(boxes) if b[4] not in UNSENT]
    units, images = [], []
    for k in (bx.page for bx in layout_model.order(todo, W)):
        piece = _piece(img, boxes, k, dpi / 72, PAD)
        n = 0
        if _ink(piece).sum() >= 10:
            n = len(images) + 1
            images.append(_numbered(piece, n))
        units.append({"n": n, "box": k, "kind": boxes[k][4]})
    return {"record": {"why": why, "boxes": boxes, "units": units}, "images": images}


def _rows(img: np.ndarray, boxes: list, i: int, n: int) -> list:
    """상자 i의 줄 n개의 자리: 잉크가 있는 높이를 똑같이 나누고, 줄마다 잉크의 좌우 끝을 잰다. 줄 높이의 가운데 반만 본다:
    1도쯤 기운 스캔은 줄 끝이 위아래로 3~4pt 밀려, 띠를 다 보면 옆 줄의 글자가 들어온다."""
    z = INK_DPI / 72
    x0, y0, x1, y1 = boxes[i][:4]
    on = _ink(_piece(img, boxes, i, z, 0.0))
    ys = np.flatnonzero(on.any(1))
    if len(ys):
        y0, y1 = max(y0, int(y0 * z) / z + ys[0] / z), min(y1, int(y0 * z) / z + (ys[-1] + 1) / z)
    h = (y1 - y0) / n
    top = int(boxes[i][1] * z)
    out = []
    for k in range(n):
        a, b = y0 + k * h, y0 + (k + 1) * h
        xs = np.flatnonzero(on[max(int((a + h / 4) * z) - top, 0) : max(int(np.ceil((b - h / 4) * z)) - top, 1)].any(0))
        l, r = (int(x0 * z) / z + xs[0] / z, int(x0 * z) / z + (xs[-1] + 1) / z) if len(xs) else (x0, x1)
        out.append([round(float(v), 2) for v in (max(l, x0), a, min(r, x1), b)])
    return out


def finish_page(path: str, pno: int, record: dict, texts: dict) -> dict:
    """texts: {번호: {"st", "lines"}}. 줄마다 자리(rows)를 채운 저장용 기록. 답에 빠진 번호는 bad."""
    with pymupdf.open(path) as doc:
        img = _gray(_open_page(doc, pno), INK_DPI)
    units = []
    for u in record["units"]:
        got = (texts.get(u["n"]) or {"st": "bad"}) if u["n"] else {"st": "empty"}
        lines = [t for t in (str(x).strip() for x in got.get("lines") or []) if t] if got["st"] == "ok" else []
        st = "empty" if got["st"] == "ok" and not lines else got["st"]
        units.append({**u, "st": st, "lines": lines, "rows": _rows(img, record["boxes"], u["box"], len(lines)) if lines else []})
    return {**record, "units": units}


# ---------- 저장된 기록 → 분석기의 글줄 ----------


def _runs(line: str) -> list:
    """표시가 든 줄 → [(글, 첨자, 수식인가)]. 짝이 맞지 않는 표시는 줄 끝에서 닫힌 것으로 보고, 첨자는 수식의 시작·끝에서도 닫는다
    (AI가 </sub>를 빠뜨리면 그 줄 끝까지 첨자가 되었다)."""
    line = re.sub(r"<(su[bp])><m>([^<]*)</m></\1>", r"<m><\1>\2</\1></m>", line)  # 짝이 맞는 첨자가 수식을 감싼 답은 그대로 첨자
    out, script, math, pos = [], "", False, 0
    for m in [*_TAG_RE.finditer(line), None]:
        t = re.sub(r"&(?:lt|gt|amp);", lambda e: _ENTITY[e.group(0)], line[pos : m.start() if m else None])
        if t:
            out.append((t, script, math))
        if m:
            pos = m.end()
            if m.group(2) == "m":
                script, math = "", not m.group(1)
            else:
                script = "" if m.group(1) else m.group(2)
    return out


def _width(text: str, script: str = "") -> float:
    """글자 너비 어림(글자 크기의 배수): 라틴 글자 0.47, 한중일 1, 첨자는 0.7배"""
    return sum(1.0 if unicodedata.east_asian_width(c) in "WF" else 0.47 for c in text) * (0.7 if script else 1.0)


def _flat(rows: list, runs: list) -> bool:
    """기준선 아래로 내려가는 글자(g·p·쉼표·괄호, 한중일, 아래첨자)가 없는 한 줄짜리인가('Abstract', '1. Introduction').
    한 줄짜리는 줄 자리가 잉크 높이 그대로라, 이때는 아래 끝이 곧 기준선이고 높이가 글자 크기의 0.7배쯤뿐이다."""
    return len(rows) == 1 and not any(s == "sub" or c in _LOW or unicodedata.east_asian_width(c) in "WF" for t, s, _ in runs[0] for c in t)


def _line(runs: list, row: list, size: float, flat: bool = False) -> Line:
    """줄 하나. 글자 자리는 줄 너비를 글자 수대로 나눈 짐작이라, 이것으로 원문 조각 그림을 자르지 않는다(line_text)."""
    x0, y0, x1, y1 = row
    base = y1 if flat else y0 + 0.78 * (y1 - y0)
    unit = (x1 - x0) / max(sum(_width(t, s) for t, s, _ in runs), 0.1)
    spans, x = [], x0
    for t, script, math in runs:
        at = [x]
        for c in t:
            at.append(at[-1] + unit * _width(c, script))
        s = 0.7 * size if script else size
        b = base + {"sup": -0.35, "sub": 0.18, "": 0.0}[script] * size
        spans.append(Span(
            text=t, font=MATH_FONT if math else TEXT_FONT, size=round(s, 1), flags=SCRIPTS.get(script, 0), bbox=(x, b - 0.78 * s, at[-1], b + 0.22 * s), origin=(x, b),
            chars=tuple((p, q) for c, p, q in zip(t, at, at[1:]) if not c.isspace()),
        ))
        x = at[-1]
    return Line(bbox=(x0, y0, x1, y1), spans=spans)


def line_text(spans: list) -> tuple:
    """page_lines의 줄을 읽은 그대로의 표시로(assemble_line_ex와 같은 모양). 글꼴과 자리로 수식을 짐작하는 규칙은 거치지 않는다: 이미 붙은
    표시를 넓히거나 옮긴다. 글자 자리가 짐작이라 원문 그림의 자리(수식 조각·□)는 모두 None, 낱말은 빈 목록."""
    rich = ""
    for math, part in itertools.groupby(spans, key=lambda sp: sp.font == MATH_FONT):
        body = ""
        for script, run in itertools.groupby(part, key=lambda sp: next((k for k, v in SCRIPTS.items() if sp.flags & v), "")):
            t = _escape("".join(sp.text for sp in run))
            body += f"<{script}>{t}</{script}>" if script else t
        rich += f"<m>{body}</m>" if math else body
    rich, plain = (re.sub(r"\s+", " ", t).strip() for t in (rich, "".join(sp.text for sp in spans)))
    return rich, plain, [None] * rich.count("<m>"), [None] * _M_RE.sub("", rich).count("□"), []


def _size(rows: list, runs: list) -> float:
    """글자 크기 어림: 줄 간격에서 얻은 값과 글자 너비에서 얻은 값 중 작은 쪽(두 줄 간격 원고, 기울어서 높아진 상자에서 부풀지 않게)."""
    by_pitch = (rows[-1][3] - rows[0][1]) / (1.2 * len(rows) - (0.48 if _flat(rows, runs) else 0.3))
    by_width = statistics.median((r[2] - r[0]) / max(sum(_width(t, s) for t, s, _ in rs), 0.5) for r, rs in zip(rows, runs))
    return max(4.0, min(by_pitch, 1.1 * by_width))


def page_lines(record: dict) -> list:
    """vision.json의 한 쪽 → 글줄(list[Line]). 읽지 못한 조각(bad·empty)은 줄이 없다."""
    todo = []
    for u in record["units"]:
        if u.get("st") != "ok" or not u.get("lines"):
            continue
        if u["kind"] == "formula":  # LaTeX 한 줄을 통째로 수식 하나로. 식 번호는 화면의 식 링크가 찾는 꼴 '(3)'로
            tex = [re.sub(r"\\tag\*?\{\(?([^{}()]*)\)?\}", r" (\1)", t).strip("$ ") for t in u["lines"]]
            runs = [[(t, "", True)] for t in tex if t]
            rows = u["rows"][: len(runs)]
        else:
            runs, rows = [_runs(t) for t in u["lines"]], u["rows"]
        got = [(rs, r) for rs, r in zip(runs, rows) if rs]
        if got:
            runs, rows = zip(*got)
            todo.append((u, runs, rows, _size(rows, runs)))
    # 상자마다 따로 어림한 크기가 조금씩 다르면 본문 크기를 못 정하고 번역 글자도 들쭉날쭉하다: 본문의 가운데값에 가까우면 그 값으로
    body = [z for u, runs, _r, z in todo if u["kind"] == "text" for _ in runs]
    mid = statistics.median(body) if body else 0.0
    return [_line(rs, r, mid if abs(z - mid) <= 0.15 * mid else z, _flat(rows, runs)) for _u, runs, rows, z in todo for rs, r in zip(runs, rows)]
