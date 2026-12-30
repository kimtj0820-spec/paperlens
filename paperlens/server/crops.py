"""원문 PDF에서 그림 조각 만들기: 그림·표·고른 영역(디스크에 저장), 글 속 수식(메모리에 잠시)."""

from __future__ import annotations

import collections
import hashlib
import threading
from pathlib import Path
from typing import Callable, Optional

import pymupdf

from .. import config, i18n
from . import state
from .errors import err

_INK = bytes(255 if v < 205 else 0 for v in range(256))  # 흰 종이·옅은 바탕은 0, 글자·선은 255


def _uncut(pg: "pymupdf.Page", rect: "pymupdf.Rect") -> "pymupdf.Rect":
    """분석 블록이 그림보다 좁은 PDF: 자를 변을 글자·선이 가로지르면 빈 띠가 나오는 데까지 그 변을 넓힌다.
    위·아래에 조금 걸친 글 줄은 남의 것(앞 문단, 다음 그림의 캡션)이라 안쪽 빈 띠까지 도로 줄인다."""
    z = 2  # pt마다 화소
    reach = (140, 60, 140, 60)  # 왼·위·오른·아래로 넓히는 한도(pt)
    area = pymupdf.Rect(rect.x0 - reach[0], rect.y0 - reach[1], rect.x1 + reach[2], rect.y1 + reach[3]) & pg.rect
    if max(area.width, area.height) > 2000:
        return rect  # 포스터처럼 큰 쪽은 살피는 그림이 수십 MB라 그대로 자른다
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=area, colorspace=pymupdf.csGRAY, alpha=False)
    ink, w, h, stride = pix.samples.translate(_INK), pix.width, pix.height, pix.stride
    origin = (pix.x, pix.y, pix.x, pix.y)
    edge = [round(v * z) - o for v, o in zip(rect, origin)]
    start = list(edge)

    def band(side: int, at: int) -> bytes:
        left, top, right, bottom = (max(0, v) for v in edge)
        if side % 2:
            return ink[at * stride + left : at * stride + min(right, w)]
        return ink[top * stride + at : min(bottom, h) * stride + at : stride]

    def blank(side: int, step: int, limit: int) -> Optional[int]:
        at, run, need = edge[side], 0, 3 if side % 2 else 6  # 빈 띠: 위·아래 1.5pt, 옆 3pt(단 사이보다 좁게)
        for _ in range(limit):
            at += step
            if not 0 <= at < (h if side % 2 else w):
                break
            run = 0 if 255 in band(side, at) else run + 1
            if run >= need:
                return at
        return None

    for _ in range(2):  # 옆을 넓히면 위·아래에 새로 걸치는 것이 있다
        for side, step in enumerate((-1, -1, 1, 1)):
            at = edge[side]
            if not 1 <= at < (h if side % 2 else w) - 1:
                continue
            if not any(a & b & c for a, b, c in zip(band(side, at - 1), band(side, at), band(side, at + 1))):
                continue  # 가로지르는 것 없음
            to = None
            if side % 2:
                to = blank(side, step, 4 * z)  # 바로 끝나는 것(표의 맨 아래 선)은 넣고
                if to is None:
                    to = blank(side, -step, min(12 * z, (edge[3] - edge[1]) // 3))  # 조금 걸친 남의 줄은 뺀다(낮은 영역이 없어지지 않게)
            if to is None:
                to = blank(side, step, reach[side] * z)
            if to is not None:
                edge[side] = to
    return pymupdf.Rect([v if a == b else (a + o) / z for v, a, b, o in zip(rect, edge, start, origin)]) & pg.rect


class _DocCache:
    """작은 그림(그림·표 잘라 내기, 글 속 수식 그림)을 많이 만들 때 PDF를 매번 새로 열지 않도록 최근 몇 개를 열어 둔다.
    PyMuPDF 문서는 여러 스레드가 동시에 쓰면 안 되므로 잠금 안에서만 쓴다."""

    def __init__(self, size: int = 3):
        self.size = size
        self.docs: "collections.OrderedDict[str, dict]" = collections.OrderedDict()
        self.lock = threading.Lock()

    def _get(self, pid: str) -> dict:
        ent = self.docs.get(pid)
        if ent is None:
            ent = {"doc": pymupdf.open(str(SAMPLE_PDF if pid == SAMPLE_ID else state.storage.pdf_path(pid))), "pages": {}}
            self.docs[pid] = ent
            while len(self.docs) > self.size:
                _, old = self.docs.popitem(last=False)
                try:
                    old["doc"].close()
                except Exception:
                    pass
        self.docs.move_to_end(pid)
        return ent

    def render(self, pid: str, page: int, nb: tuple, dpi: int, max_side: int, fit: bool = False) -> bytes:
        x0, y0, x1, y1 = nb
        with self.lock:
            ent = self._get(pid)
            doc = ent["doc"]
            if page < 1 or page > doc.page_count:
                err(400, i18n.msg("crop.bad_page"))
            pg = ent["pages"].get(page)
            if pg is None:
                pg = doc.load_page(page - 1)
                try:
                    pg.remove_rotation()
                except Exception:
                    pass
                ent["pages"][page] = pg
                if len(ent["pages"]) > 12:
                    ent["pages"].pop(next(iter(ent["pages"])))
            W, H = pg.rect.width, pg.rect.height
            rect = pymupdf.Rect(x0 * W, y0 * H, x1 * W, y1 * H)
            if fit:
                rect = _uncut(pg, rect)
            scale = dpi / 72.0
            longest = max(rect.width, rect.height) * scale
            if longest > max_side:
                scale = max_side / max(rect.width, rect.height)
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect, alpha=False)
            return pix.tobytes("png")

    def drop(self, pid: str) -> None:
        with self.lock:
            ent = self.docs.pop(pid, None)
            if ent:
                try:
                    ent["doc"].close()
                except Exception:
                    pass

    def drop_all(self) -> None:
        with self.lock:
            for ent in self.docs.values():
                try:
                    ent["doc"].close()
                except Exception:
                    pass
            self.docs.clear()


_docs = _DocCache()
# 화면의 체험용 샘플 논문(frontend/src/release.ts의 SAMPLE_PAPER_ID): DB에 없고 PDF는 화면 파일에 있다.
# 글·번역은 화면이 들고 있고, 서버는 번역 보기·노트의 그림 자르기(crop)만 해 준다
SAMPLE_ID = "sample"
SAMPLE_PDF = config.STATIC_DIR / "sample" / "kan.pdf"


def render_crop(pid: str, page: int, nb: tuple, dpi: int = 160, max_side: int = 1800, fit: bool = False) -> bytes:
    """정규화 좌표(0~1) 영역을 PNG로. 디스크에 캐시. fit이면 잘리는 변을 옮겨서(_uncut)."""
    x0, y0, x1, y1 = [min(1.0, max(0.0, float(v))) for v in nb]
    if x1 - x0 < 0.002 or y1 - y0 < 0.002:
        err(400, i18n.msg("crop.too_small"))
    dpi = max(50, min(300, int(dpi)))
    if pid == SAMPLE_ID:  # 샘플은 data에 아무것도 남기지 않는다
        return _docs.render(pid, page, (x0, y0, x1, y1), dpi, max_side, fit)
    key = hashlib.sha1(f"{page}:{x0:.4f}:{y0:.4f}:{x1:.4f}:{y1:.4f}:{dpi}:{max_side}{':fit' if fit else ''}".encode()).hexdigest()[:20]
    cdir = state.storage.paper_dir(pid) / "crops"
    cdir.mkdir(exist_ok=True)
    cp = cdir / f"{key}.png"
    if cp.exists():
        return cp.read_bytes()
    draw = lambda: _docs.render(pid, page, (x0, y0, x1, y1), dpi, max_side, fit)  # noqa: E731
    if config.DEMO:
        return _in_memory(f"{pid}:{key}", lambda: _save_if_room(cp, draw()))
    png = draw()
    cp.write_bytes(png)
    return png


_save_lock = threading.Lock()


def _save_if_room(cp: Path, png: bytes) -> bytes:
    """웹 체험판: 좌표만 조금씩 바꿔 불러 디스크를 채우지 못하게, 논문 하나의 조각은 PDF 상한만큼만 둔다. 넘으면 그려만 준다
    (같은 것을 또 물으면 _in_memory가 준다). 작은 파일도 디스크 한 칸(4KB)으로 센다"""
    with _save_lock:
        if sum(max(f.stat().st_size, 4096) for f in cp.parent.iterdir()) + max(len(png), 4096) <= config.DEMO_MAX_MB * 2**20:
            cp.write_bytes(png)
    return png


# 글 속 수식 그림: 작고 많으며 확대 비율마다 해상도가 달라 디스크 대신 메모리에 잠시 둔다
_mclip_cache: "collections.OrderedDict[str, bytes]" = collections.OrderedDict()
_mclip_bytes = 0
_mclip_lock = threading.Lock()


def _in_memory(key: str, draw: Callable[[], bytes]) -> bytes:
    global _mclip_bytes
    with _mclip_lock:
        png = _mclip_cache.get(key)
        if png is not None:
            _mclip_cache.move_to_end(key)
            return png
    png = draw()
    with _mclip_lock:
        _mclip_bytes += len(png) - len(_mclip_cache.get(key, b""))  # 그 사이 같은 것을 함께 그렸을 수 있다
        _mclip_cache[key] = png
        while _mclip_bytes > 48 * 1024 * 1024 and _mclip_cache:
            _, old = _mclip_cache.popitem(last=False)
            _mclip_bytes -= len(old)
    return png


def render_mclip(pid: str, page: int, nb: tuple, dpi: int) -> bytes:
    x0, y0, x1, y1 = [min(1.0, max(0.0, float(v))) for v in nb]
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        err(400, i18n.msg("crop.too_small"))
    dpi = max(72, min(800, int(dpi)))
    key = f"{pid}:{page}:{x0:.4f}:{y0:.4f}:{x1:.4f}:{y1:.4f}:{dpi}"
    return _in_memory(key, lambda: _docs.render(pid, page, (x0, y0, x1, y1), dpi, 1600))
