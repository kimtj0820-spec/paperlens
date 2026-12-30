"""내 레이아웃 모델(models/layout.json에 적힌 판들: PaperLens_layout의 full-v4 등, PaperLens 종류 20가지)로 쪽의 상자와 종류를 얻는다.

onnxruntime + numpy + PyMuPDF만 쓴다(torch·Pillow 없음).
따른 기준: PaperLens_layout/tools/train_pilot.py의 render·Pixels·predict·owner·to_blocks·nested.
여기를 바꾸면 그쪽과 점수가 같은지(PaperLens_layout/tools/check_app.py) 다시 잰다.
"""
from __future__ import annotations

import collections
import functools
import hashlib
import json
import threading
from pathlib import Path
from typing import Optional

import numpy as np
import pymupdf

from . import text_rules

DIR = Path(__file__).resolve().parents[1] / "models"
LAYOUT = json.loads((DIR / "layout.json").read_text(encoding="utf-8"))  # {"default": 판, "models": {판: 설정}}
DEFAULT = LAYOUT["default"]  # 새 논문에 쓸 판. 이미 분석한 논문은 그때의 판(structure.layout.model)으로 다시 분석한다
CONF = LAYOUT["models"][DEFAULT]  # 기본 판의 설정
IMAGE_KINDS = ("figure", "table", "formula")
THREADS = 4  # 고정: 스레드 수에 따라 결과가 흔들리지 않게

_lock = threading.Lock()
_sess: dict = {}  # (판, 파일) → onnxruntime 세션
_files: dict = {}  # 판 → use()로 바꿔 쓰는 파일


def conf(model=None) -> dict:
    """그 판(None = 기본 판)의 설정. layout.json에 없는 판이면 KeyError."""
    return LAYOUT["models"][model or DEFAULT]


def use(file: str, model=None) -> None:
    """그 판(None = 기본 판)을 다른 모델 파일(그 판의 sha256에 적힌 것)로 바꾼다. 시험·확인용."""
    m = model or DEFAULT
    with _lock:
        _files[m] = file
        for k in [k for k in _sess if k[0] == m]:
            del _sess[k]


def _file(model) -> str:
    return _files.get(model, conf(model)["file"])


def info(model=None) -> dict:
    """분석 결과에 적는 모델 정보."""
    m = model or DEFAULT
    return {"engine": "own", "model": m, "file": _file(m), "sha256": conf(m)["sha256"].get(_file(m))}


def session(model=None):
    """그 판의 onnxruntime 세션(판마다 하나). 모델 파일이 없거나 sha256이 다르면 RuntimeError."""
    m = model or DEFAULT
    with _lock:
        f = _file(m)
        if (m, f) not in _sess:
            import onnxruntime as ort

            path = DIR / f
            if not path.is_file():
                raise RuntimeError(f"레이아웃 모델 파일이 없음: {path}")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != conf(m)["sha256"].get(f):
                raise RuntimeError(f"레이아웃 모델 파일이 깨짐(sha256 다름): {path}")
            so = ort.SessionOptions()
            so.intra_op_num_threads = THREADS
            so.inter_op_num_threads = 1
            _sess[(m, f)] = ort.InferenceSession(data, so, providers=["CPUExecutionProvider"])
        return _sess[(m, f)]


@functools.lru_cache(maxsize=16)
def _taps(n_in: int, n_out: int):
    """훈련 때 쓴 줄이기(HF 처리기 → torch의 uint8 antialias 쌍선형, PIL과 같은 셈)의 정수 무게: (번호, 무게, 정밀도).
    dev 15쪽에서 훈련 쪽 그림과 한 점도 다르지 않음을 확인함(2026-12-07)."""
    scale = n_in / n_out
    support, inv = (scale, 1 / scale) if scale >= 1 else (1.0, 1.0)
    rows = []
    for i in range(n_out):
        c = scale * (i + 0.5)
        lo = max(int(c - support + 0.5), 0)
        w = np.clip(1 - np.abs((np.arange(lo, min(int(c + support + 0.5), n_in)) - c + 0.5) * inv), 0, None)
        rows.append((lo, w / w.sum()))
    k = max(len(w) for _, w in rows)
    mx = max(w.max() for _, w in rows)
    prec = 0  # torch처럼: 가장 큰 무게가 int16에 들어가는 만큼(22자리까지)
    while prec < 22 and int(0.5 + mx * (1 << (prec + 1))) < 1 << 15:
        prec += 1
    idx = np.zeros((n_out, k), np.intp)
    wt = np.zeros((n_out, k), np.int32)
    for i, (lo, w) in enumerate(rows):
        idx[i] = lo + np.minimum(np.arange(k), len(w) - 1)  # 남는 칸은 무게 0
        wt[i, :len(w)] = np.floor(w * (1 << prec) + 0.5)
    return idx, wt, prec


def _resize(a: np.ndarray, n: int, axis: int) -> np.ndarray:
    idx, wt, prec = _taps(a.shape[axis], n)
    a = np.moveaxis(a, axis, 0).astype(np.int32)
    acc = np.full((n,) + a.shape[1:], 1 << (prec - 1), np.int32)
    for t in range(idx.shape[1]):
        acc += a[idx[:, t]] * wt[:, t, None, None]
    return np.moveaxis(np.clip(acc >> prec, 0, 255).astype(np.uint8), 0, axis)


def page_image(page: pymupdf.Page, model=None) -> np.ndarray:
    """쪽 그림 → size×size×3 uint8(그 판의 size·dpi). 훈련 때처럼 144dpi로 그린 뒤 가로세로 비율을 무시하고 가로 → 세로 차례로 줄인다
    (remove_rotation 뒤의 쪽)."""
    c = conf(model)
    pix = page.get_pixmap(dpi=c["dpi"], colorspace=pymupdf.csRGB, alpha=False)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
    return _resize(_resize(a, c["size"], 1), c["size"], 0)


def detect(page: pymupdf.Page, model=None) -> list:
    """쪽의 예측 상자 [x0, y0, x1, y1, kind, score](쪽 좌표). 질의마다 가장 높은 종류, 그 종류의 문턱 이상."""
    w, h = page.rect.width, page.rect.height
    c = conf(model)
    classes = c["classes"]
    x = page_image(page, model).transpose(2, 0, 1)[None].astype(np.float32) / 255
    logits, boxes = session(model).run(None, {"pixel_values": x})
    sc = 1 / (1 + np.exp(-logits[0].astype(np.float32)))
    cl = sc.argmax(-1)
    s = sc[np.arange(len(cl)), cl]
    keep = s >= np.array([c["threshold"][k] for k in classes], np.float32)[cl]
    # 쪽 밖으로 나간 상자는 쪽 안으로 자른다(빈 쪽에서 쪽보다 큰 그림 상자를 내기도 함)
    return [[float(max(0, (cx - bw / 2) * w)), float(max(0, (cy - bh / 2) * h)), float(min(w, (cx + bw / 2) * w)), float(min(h, (cy + bh / 2) * h)),
             classes[c], float(v)] for (cx, cy, bw, bh), c, v in zip(boxes[0][keep], cl[keep], s[keep])]


def _iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    i = w * h
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _owner(lines, boxes):
    """글줄마다 가운데점을 품는 상자 중 점수가 가장 높은 것의 번호(같으면 작은 상자), 없으면 None."""
    out = []
    for ln in lines:
        cx, cy = (ln[0] + ln[2]) / 2, (ln[1] + ln[3]) / 2
        hit = [(-b[5], (b[2] - b[0]) * (b[3] - b[1]), j) for j, b in enumerate(boxes) if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]]
        out.append(min(hit)[2] if hit else None)
    return out


def _nested(b, blocks, r=0.8):
    """그림·표·수식 블록이 같은 종류의 더 큰 블록 안에 r 이상 들어 있으면 True."""
    if b["kind"] not in IMAGE_KINDS:
        return False
    x0, y0, x1, y1 = b["bbox"]
    a = max(0, x1 - x0) * max(0, y1 - y0)
    for o in blocks:
        p0, q0, p1, q1 = o["bbox"]
        if o is not b and o["kind"] == b["kind"] and (p1 - p0) * (q1 - q0) > a and \
                max(0, min(x1, p1) - max(x0, p0)) * max(0, min(y1, q1) - max(y0, q0)) >= r * a:
            return True
    return False


def to_blocks(boxes: list, lines: list) -> list:
    """예측 상자 + 글줄 상자 → 블록 [{bbox, kind, score}] (위→아래, 왼→오른). score는 모델 점수(train_pilot에는 없음, 안전장치용).
    그림·표·수식은 예측 그대로(IoU>0.7 겹침은 점수 높은 것만), 나머지는 품은 글줄의 합집합으로 줄이고 글줄 없으면 버림."""
    boxes = sorted(boxes, key=lambda b: -b[5])
    keep = []
    for b in boxes:
        if b[4] in IMAGE_KINDS and any(k[4] in IMAGE_KINDS and _iou(b, k) > 0.7 for k in keep):
            continue
        keep.append(b)
    mine = collections.defaultdict(list)
    for ln, j in zip(lines, _owner(lines, keep)):
        if j is not None:
            mine[j].append(ln)
    out = []
    for j, b in enumerate(keep):
        if b[4] in IMAGE_KINDS:
            out.append({"bbox": [round(v, 2) for v in b[:4]], "kind": b[4], "score": b[5]})
        elif mine[j]:
            ls = mine[j]
            out.append({"bbox": [round(min(l[0] for l in ls), 2), round(min(l[1] for l in ls), 2),
                                 round(max(l[2] for l in ls), 2), round(max(l[3] for l in ls), 2)], "kind": b[4], "score": b[5]})
    out = [b for b in out if not _nested(b, out)]
    return sorted(out, key=lambda b: (b["bbox"][1], b["bbox"][0]))


def page_blocks(page: pymupdf.Page, lines: list, pno: int, ctx: dict, found: Optional[list] = None) -> list:
    """lines: [(bbox, 글)] 분석기 글줄 → 글 규칙까지 거친 블록 [{bbox, kind}].
    글 규칙에는 글줄 앞 60자만 준다(채점한 조건). ctx는 논문 하나 동안 이어 쓴다. ctx["model"]: 쓸 판(없으면 기본 판).
    found: 저장해 둔 detect 결과(복원한 쪽). 주면 모델을 다시 부르지 않는다."""
    model = ctx.get("model")
    # 판을 줄 때만 넘긴다(detect(page)로 바꿔 끼우는 시험·PaperLens_layout 도구와 맞게)
    if found is None:
        found = detect(page, model) if model else detect(page)
    blocks = to_blocks(found, [b for b, _ in lines])
    return text_rules.apply_page([(b, t[:60]) for b, t in lines], blocks, pno + 1, ctx)


# ---------- 읽는 순서: PaperLens_layout/tools/adapter.py의 order·merge_spans·gutters·xy_cut을 옮김 ----------
# (영역: .bbox·.cls·.lines가 있는 것. 단 사이는 FLOW 종류로 찾고, xy_cut은 더 넓은 틈에서 먼저 자른다: 확인 2에서 dev·lib58 순서가 오름.
#  분석기의 _fix_column_order는 옛 종류 이름만 알아 내 모델 길에서는 부르지 않는다)
FLOW = ("text", "list-item", "abstract", "reference")  # 단을 이루는 글(출판 정보처럼 단을 살짝 넘는 상자가 단 사이를 지우지 않게)


def _xc(b):
    return (b.bbox[0] + b.bbox[2]) / 2


def _yc(b):
    return (b.bbox[1] + b.bbox[3]) / 2


def order(boxes: list, W: float) -> list:
    """머리말 → 몸통 → 꼬리말. 몸통은 단 사이 빈 띠를 가로지르는 넓은 영역(과 그 옆에 나란히 놓인 영역)이 가로 띠를 이루고,
    띠 사이에서는 왼쪽 단부터(세 단도 같음). 넓은 띠 안과 한 단 안은 xy_cut."""
    heads = sorted((b for b in boxes if b.cls == "page-header"), key=lambda b: (b.bbox[1], b.bbox[0]))
    foots = sorted((b for b in boxes if b.cls == "page-footer"), key=lambda b: (b.bbox[1], b.bbox[0]))
    body = [b for b in boxes if b.cls not in ("page-header", "page-footer")]
    gut = gutters(body, W)
    wide = [b for b in body if any(b.bbox[0] < g0 - 5 and b.bbox[2] > g1 + 5 for g0, g1 in gut)]
    rest = [b for b in body if b not in wide]
    spans = merge_spans([(w.bbox[1], w.bbox[3]) for w in wide])
    side = [b for b in rest if sum(max(0.0, min(b.bbox[3], y1) - max(b.bbox[1], y0)) for y0, y1 in spans) >= 0.5 * (b.bbox[3] - b.bbox[1])]
    rest = [b for b in rest if b not in side]
    bands = [[[b for b in wide + side if b.bbox[1] >= y0 - 0.1 and b.bbox[3] <= y1 + 0.1], y0, y1]
             for y0, y1 in merge_spans([(b.bbox[1], b.bbox[3]) for b in wide + side])]
    out = []
    for k in range(len(bands) + 1):
        lo = (bands[k - 1][1] + bands[k - 1][2]) / 2 if k else -1e9
        hi = (bands[k][1] + bands[k][2]) / 2 if k < len(bands) else 1e9
        region = [b for b in rest if lo <= _yc(b) < hi]
        for col in range(len(gut) + 1):
            out += xy_cut([b for b in region if sum(_xc(b) >= (g0 + g1) / 2 for g0, g1 in gut) == col])
        if k < len(bands):
            out += xy_cut(bands[k][0])
    return heads + out + foots


def merge_spans(spans, tol=2.0):
    """세로 구간들 가운데 겹치는 것(tol 넘게)을 하나로."""
    out = []
    for y0, y1 in sorted(spans):
        if out and y0 < out[-1][1] - tol:
            out[-1][1] = max(out[-1][1], y1)
        else:
            out.append([y0, y1])
    return out


def gutters(body, W):
    """단 사이 빈 띠들 [(왼쪽 단 오른쪽 끝, 오른쪽 단 왼쪽 끝)]: 한 단짜리 글 영역(세 줄 이상, 쪽 폭의 0.55 미만)의 가로 그림자에서
    쪽 가운데쪽(0.15~0.85)의 빈 틈 가운데, 양쪽에 그런 글 영역이 있는 것."""
    cols = sorted((b for b in body if b.cls in FLOW and len(b.lines) >= 3 and b.bbox[2] - b.bbox[0] < 0.55 * W), key=lambda b: b.bbox[0])
    out = []
    end = None
    for b in cols:
        if end is not None and b.bbox[0] - end >= 4 and 0.15 * W < end and b.bbox[0] < 0.85 * W:
            out.append((end, b.bbox[0]))
        end = b.bbox[2] if end is None else max(end, b.bbox[2])
    return out


def xy_cut(boxes, tol=2.0):
    """한 단 안의 차례: 가로로 빈 틈(위아래)과 세로로 빈 틈(좌우) 가운데 더 넓은 틈에서 나눠(같으면 위아래) 위→아래 또는 왼쪽부터, 나눈 조각마다 다시.
    (첫 쪽 'ARTICLE INFO | ABSTRACT' 머리글 줄 아래 두 칸은 칸마다 위에서 아래로 읽는다)
    이웃한 글 영역은 줄 상자끼리 조금 겹치기도 해서 tol까지 겹친 것은 빈 틈으로 본다."""
    if len(boxes) <= 1:
        return list(boxes)
    best = None
    for lo, hi in ((1, 3), (0, 2)):
        parts, end, gap = [], None, 0.0
        for b in sorted(boxes, key=lambda b: (b.bbox[lo], b.bbox[hi])):
            if end is None or b.bbox[lo] >= end - tol:
                gap = gap if end is None else max(gap, b.bbox[lo] - end)
                parts.append([])
            parts[-1].append(b)
            end = b.bbox[hi] if end is None else max(end, b.bbox[hi])
        if len(parts) > 1 and (best is None or gap > best[0]):
            best = (gap, parts)
    if best:
        return [b for part in best[1] for b in xy_cut(part, tol)]
    return sorted(boxes, key=lambda b: (b.bbox[1], b.bbox[0]))
