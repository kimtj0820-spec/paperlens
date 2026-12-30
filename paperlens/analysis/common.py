"""분석기 전체가 함께 쓰는 것: 분석 판 번호, 자료형(Span·Line·Box·PageRaw), 도형 도우미, 줄 하나를 읽는 작은 도우미."""

from __future__ import annotations

import collections
import re
from dataclasses import dataclass, field
from typing import Optional

import pymupdf

ANALYSIS_VERSION = 45  # 45: 문장 괄호(짝 전에 낱말이 오는 여는 괄호)·숫자 뒤 쉼표·"):"는 수식을 가르고, 여러 번호 인용·수식 글꼴 없는 무리는 수식에서 뺀다. 44: 닫는 괄호가 붙은 본문 쉼표·마침표('),')도 수식을 가른다. 43: 세로 글 문단(세로 캡션)은 번역하지 않음. 42: 눕혀 찍은 표·그림의 세로 캡션은 옆에 표·그림이 있으면 캡션(여백 아님), 'Table 3.2 (Continued)'는 같은 번호 캡션으로 세지 않음. 41: 선 그림 기호(□)는 수식, 그 줄에서 수식에 붙은 기울인 한 글자 변수·'/'도 수식, 납작한 '='도 선 그림 기호. 40: 그림과 번호 캡션 사이의 번호 없는 '캡션'은 그림 속 설명 글, 'Plate 2 space-averaged …'처럼 이름표 번호 뒤 소문자 낱말은 캡션 아님, 그림 없이 붙어 쌓인 같은 이름표 캡션('Plate 1: …', 'Plate 2: …')은 목록. 39: 사용자 영역 문자(괄호 조각은 표준 글자로, 나머지는 □), 본문·캡션까지 덮은 그림 영역 줄이기·그림 속 이름표 합치기·묻힌 표/식/둘째 그림 떼기, 캡션 아래 그림(SAE), 쌍점 번호 제목. 38: 선 그림 수식 기호(□)·수식/그림 영역 넓히기·캡션 위 그림 만들기·코드 상자·U+0007 빼기(교재 점검)
# 겹쳐 보기용 정보(블록 글자 크기 lay, 글 속 수식 위치 mb)의 판. 예전 분석 결과에는 이것만 보충할 수 있다.
LAYOUT_VERSION = 6

# 텍스트 추출 플래그: 공백 보존, 합자(ﬁ 등) 풀기, 페이지 밖 텍스트 제외
EXTRACT_FLAGS = (
    pymupdf.TEXT_PRESERVE_WHITESPACE
    | pymupdf.TEXT_MEDIABOX_CLIP
    | pymupdf.TEXT_COLLECT_STYLES
)


@dataclass
class Span:
    text: str
    font: str
    size: float
    flags: int
    bbox: tuple
    origin: tuple
    chars: tuple = ()  # 공백이 아닌 글자들의 (x0, x1) — 첨자 줄 붙이기에서 가로 겹침 판단용
    color: int = 0  # 글자 색(sRGB 정수) — 겹쳐 보기에서 번역 글자 색으로 쓴다
    cxs: tuple = ()  # 단어로 나눈 조각의 글자 x 위치(수식 위치 찾기에만 쓴다. chars와 달리 줄 배치 판단에 쓰지 않는다)


@dataclass
class Line:
    bbox: tuple
    spans: list
    dir: tuple = (1.0, 0.0)


@dataclass
class Box:
    page: int  # 1-based
    bbox: tuple
    cls: str  # PyMuPDF Layout 분류
    lines: list = field(default_factory=list)
    kind: str = "text"
    level: int = 0
    text: str = ""
    order: int = 0
    table_md: str = ""
    raw: list = field(default_factory=list)  # 행으로 묶기 전의 줄(영역을 다시 나눌 때 쓴다)
    score: Optional[float] = None  # 내 모델 길: 모델이 이 상자에 준 점수(글 규칙·뒤 단계가 만든 상자는 None). 옛 길은 늘 None


class AnalysisCancelled(Exception):
    pass


def _area(r) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _inter(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def _union(rects):
    rects = [r for r in rects if r]
    if not rects:
        return None
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


DRAWN_GLYPH = 1 << 30  # 선 그림 기호로 만든 □ 조각 표시(Span.flags): 그림·표·제목·머리말 영역의 줄에서는 다시 뺀다


def _line_size(ln: Line) -> float:
    w = collections.Counter()
    for sp in ln.spans:
        n = len(sp.text.strip())
        if n:
            w[round(sp.size, 1)] += n
    return max(w.items(), key=lambda kv: kv[1])[0] if w else 0.0
_ACCENT_SOLO = set("˜¯ˆ˙¨ˇ˘")  # 번역문에서 뒤 글자에 합쳐 보여 줄 수 있는 악센트(frontend accents.ts와 같은 것들)


# 괄호와 근호: 글꼴이 알려 주는 상자가 실제 그림과 어긋나기 쉬워(큰 괄호·근호는 아래로 길다) 실제 글자 모양 상자로 재고, 붙어 있는 글자의 줄에 붙인다
BRACKET_MARKS = set("()[]{}⟨⟩⎧⎨⎩⎫⎬⎭⎡⎣⎤⎦⎛⎝⎞⎠⎢⎥⎜⎟⎪√")


def _line_text(ln: Line) -> str:
    return "".join(sp.text for sp in ln.spans).strip()


@dataclass
class PageRaw:
    pno: int
    width: float
    height: float
    rotation: int
    boxes: list  # list[Box]
    lines: list  # 모든 줄
    images: list
    chars: int
    bad_chars: int
    layout_ok: bool
    image_cover: float
    drawings: list = field(default_factory=list)  # 벡터 그림 조각 영역 (x0, y0, x1, y1)
    restored: bool = False  # 쪽 그림에서 읽은 글(vision.json)로 채운 쪽: 글자 자리는 짐작한 값이다
    fault: Optional[str] = None  # 글을 믿을 수 없는 까닭(quality.page_fault: scan / ocr / garbled / picture / words)


def _line_main(spans: list[Span]):
    """줄의 본문 글자 크기와 기준선. 기준선은 그 크기 글자들의 글자 수 가중 중앙값으로 정한다
    (분수 C/H처럼 기준선이 다른 짧은 조각이 섞여도 본문 기준선을 고르기 위해)."""
    weight = collections.Counter()
    bases: dict[float, list] = {}
    for sp in spans:
        n = len(sp.text.strip())
        if not n:
            continue
        key = round(sp.size, 1)
        weight[key] += n
        bases.setdefault(key, []).append((sp.origin[1], n))
    if not weight:
        return (spans[0].size if spans else 10.0), (spans[0].origin[1] if spans else 0.0)
    size = max(weight.items(), key=lambda kv: (kv[1], kv[0]))[0]
    pts = sorted(bases[size])
    half = sum(n for _, n in pts) / 2
    acc = 0
    base = pts[-1][0]
    for y, n in pts:
        acc += n
        if acc >= half:
            base = y
            break
    return size, base


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9가-힣]", "", (s or "").lower())


def _body_size(boxes: list) -> float:
    """본문 글자 크기: 글 상자에서 글자 수가 가장 많은 크기"""
    sz = collections.Counter()
    for bx in boxes:
        if bx.cls in ("text", "list-item", "orphan"):
            for ln in bx.lines:
                for sp in ln.spans:
                    n = len(sp.text.strip())
                    if n:
                        sz[round(sp.size, 1)] += n
    return max(sz.items(), key=lambda kv: kv[1])[0] if sz else 10.0
