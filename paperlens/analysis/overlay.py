"""겹쳐 보기 정보: 블록의 글자 크기·색·줄 자리, 그림이나 선을 피한 자리, 글 속 수식의 자리."""

from __future__ import annotations

import collections
import re
from typing import Optional

from .common import Box
from .font_maps import FONT_BOLD, FONT_ITALIC, FONT_MONO, _strip_subset


def _box_font_stats(box: Box):
    sizes = collections.Counter()
    bold = italic = mono = total = 0
    for ln in box.lines:
        for sp in ln.spans:
            n = len(sp.text.strip())
            if not n:
                continue
            total += n
            sizes[round(sp.size, 1)] += n
            fname = _strip_subset(sp.font).lower()
            # 이름 끝의 -B·-I·-BI·-BO(AdvGulliv-I 등): 글꼴 정보에 굵게·기울임 표시가 없는 PDF의 기울임 소제목('3.2.1. …')
            if sp.flags & FONT_BOLD or "bold" in fname or "medi" in fname or re.search(r"cmbx|cmb\d|black|heavy|semibold|-(b|bd|bi|bo)$", fname):
                bold += n
            if sp.flags & FONT_ITALIC or "ital" in fname or "oblique" in fname or re.search(r"cmti|cmsl|-(i|it|bi|bo)$", fname):
                italic += n
            if sp.flags & FONT_MONO or re.search(r"cmtt|courier|mono|consol|inconsolata|menlo", fname):
                mono += n
    size = max(sizes.items(), key=lambda kv: kv[1])[0] if sizes else 0
    return {
        "size": size,
        "max": max(sizes) if sizes else 0,
        "bold": bold / total if total else 0,
        "italic": italic / total if total else 0,
        "mono": mono / total if total else 0,
        "chars": total,
    }


def _label_box(lay: dict, drawings: list) -> list | None:
    """첫 줄 앞머리 뒤에 깔린 이름표 상자(SAE 캡션의 색 상자 'FIGURE 1')의 영역. 겹쳐 보기 덮개는 기준선에서 글자 크기만큼
    위부터 덮는데 상자 윗끝이 꼭 그 자리라, 덮개 끝에 상자 끝이 가는 줄로 남았다(한 줄 캡션은 아래 끝도)"""
    tb, fs, bl = lay.get("tb"), lay.get("fs") or 0, lay.get("bl")
    if not tb or not fs or not bl:
        return None
    for r in drawings:
        h, w = r[3] - r[1], r[2] - r[0]
        if 0.8 * fs <= h <= 2.5 * fs and r[1] < bl < r[3] and abs(r[0] - tb[0]) <= 2 and 2 * fs <= w <= 0.5 * (tb[2] - tb[0]):
            return [round(r[0] - 0.3, 2), round(r[1] - 0.3, 2), round(r[2] + 0.3, 2), round(r[3] + 0.3, 2)]
    return None


def _cover_holes(lay: dict, drawings: list) -> list:
    """번역 덮개 자리(글자 영역, 첫 줄은 기준선에서 글자 크기만큼 위부터)에 바깥에서 걸쳐 들어온 벡터 그림 조각의 겹친 부분.
    겹쳐 보기는 이 자리를 덮지 않아 원문 그림이 비친다(캡션 줄까지 내려온 그림 꼬리표 'u₂ᴬ'의 아래 끝이 덮개에 가려지던 것).
    덮개 안에 통째로 든 조각(글자 밑줄 등)과 덮개를 크게 차지하는 조각(배경 상자·그림 테두리)은 뺀다."""
    tb, fs, bl = lay.get("tb"), lay.get("fs") or 0, lay.get("bl")
    if not tb or not drawings:
        return []
    c = (tb[0] - 1, max(tb[1] - 0.3, bl - fs) if bl else tb[1], tb[2] + 1, tb[3] + 1)  # (겹쳐 보기 덮개처럼 첫 줄은 기준선에서 글자 크기만큼 위부터)
    ca = max((c[2] - c[0]) * (c[3] - c[1]), 1e-3)
    out: list = []
    for r in drawings:
        if r[2] <= c[0] or r[0] >= c[2] or r[3] <= c[1] or r[1] >= c[3]:
            continue
        if not (r[1] < c[1] - 0.5 or r[3] > c[3] + 0.5):
            continue
        h = (max(r[0], c[0]), max(r[1], c[1]), min(r[2], c[2]), min(r[3], c[3]))
        if (h[2] - h[0]) * (h[3] - h[1]) > 0.15 * ca or h[2] - h[0] > 0.3 * (c[2] - c[0]) or h[2] - h[0] < 0.3 or h[3] - h[1] < 0.3:
            continue
        out.append([round(v, 1) for v in h])
        if len(out) >= 12:
            break
    return out


def _clear_rules(lay: dict, drawings: list) -> None:
    """덮개 아래(위) 끝에 걸친 가는 가로줄(SAE 캡션 아래 구분선)이 덮개보다 길면 덮개를 그 줄 앞에서 멈춘다.
    덮개(글자 영역 + 1pt)가 줄의 가운데만 가려 덮개 밖 줄 끝이 캡션 끝의 짧은 선('… δ = 0.4. —')으로 남던 것"""
    tb, fs = lay.get("tb"), lay.get("fs") or 0
    if not tb or not drawings or not fs:
        return
    last = tb[3] - 0.3 * fs  # 마지막 기준선(_block_layout이 그 아래 0.3배까지 잡았다)
    for r in drawings:
        if r[3] - r[1] < 1.5 and r[0] < tb[2] and r[2] > tb[0] and (r[0] < tb[0] - 1 or r[2] > tb[2] + 1):
            # (덮개는 글자 영역 아래로 0.8pt 더 넓다. 줄 두께의 반과 화면 확대 때 번지는 몫까지 띄운다: 덮개 끝이 줄에 살짝 걸리면
            #  덮개 밖 부분만 진하게 보여 캡션 끝의 짧은 선처럼 남았다)
            if tb[3] - 1.0 <= r[1] <= tb[3] + 1.5 and r[1] - 1.6 >= last + 0.1 * fs:
                tb[3] = round(r[1] - 1.6, 2)
            elif tb[3] - 1.0 <= r[1] <= tb[3] + 1.5 and r[0] >= tb[0] - 3 * fs and r[2] <= tb[2] + 3 * fs:
                # 줄이 끝줄 글자 꼬리에 너무 붙어 덮개를 그 앞에서 멈출 수 없으면, 덮개 밖으로 나온 줄 끝까지 덮는다(캡션 끝에 짧은 선으로 남던 것)
                lay.setdefault("ex", []).append([round(r[0] - 0.5, 2), round(r[1] - 1.0, 2), round(r[2] + 0.5, 2), round(r[3] + 1.0, 2)])
            elif tb[1] - 1.5 <= r[3] <= tb[1] + 1.0:
                tb[1] = round(r[3] + 0.1, 2)


def _drop_caps(bx: Box) -> list:
    """문단 첫 글자를 크게 쓴 장식 글자(드롭캡, SAE 논문의 3줄 높이 'U')의 조각들: 상자 왼쪽 끝의 알파벳 1~2자이고 본문의 2배 넘게 큰 것"""
    size = float((getattr(bx, "_fs", None) or _box_font_stats(bx))["size"] or 0)
    if not size or not bx.lines:
        return []
    left = min(ln.bbox[0] for ln in bx.lines)
    return [sp for ln in bx.lines for sp in ln.spans if (t := sp.text.strip()).isalpha() and len(t) <= 2 and sp.size >= 2 * size and sp.bbox[0] <= left + 1]


def _block_layout(bx: Box, caps: list = ()) -> dict:
    """겹쳐 보기(번역을 PDF의 같은 자리에 그리기)에 쓰는 블록 정보.

    fs: 주 글자 크기(pt), nl: 줄 수, lp: 줄 간격(기준선 사이, pt), al: 정렬(j 양쪽·l 왼쪽·c 가운데·r 오른쪽),
    ind: 첫 줄 들여쓰기(pt), b: 굵은 글씨, c: 글자 색(검정이 아니면), tb: 실제 글자가 차지한 영역, bl: 첫 줄 기준선(y, pt).
    caps: 같은 쪽 드롭캡들의 상자. 드롭캡 자체는 줄 높이·기준선에 넣지 않고(넣으면 번역 첫 줄이 셋째 줄 자리로 내려가고
    줄 수가 줄어 글자가 작아졌다), 드롭캡 옆이라 들어간 줄(아래 문단의 첫 줄 포함)은 들여쓰기로 보지 않는다.
    """
    fs = getattr(bx, "_fs", None) or _box_font_stats(bx)
    out: dict = {"fs": round(float(fs["size"] or 0), 1)}
    rows: list[list] = []  # [y0, y1, x0, x1, 기준선]
    colors = collections.Counter()
    own = _drop_caps(bx)
    own_ids = {id(sp) for sp in own}
    fs0 = float(fs["size"] or 10.0)
    for ln in sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])):
        spans = [sp for sp in ln.spans if sp.text.strip() and id(sp) not in own_ids]
        if not spans:
            continue
        n = sum(len(sp.text.strip()) for sp in spans)
        for sp in spans:
            colors[sp.color] += len(sp.text.strip())
        main = max(spans, key=lambda sp: (sp.size, len(sp.text)))
        y0, y1 = ln.bbox[1], ln.bbox[3]
        if any(id(sp) in own_ids for sp in ln.spans):
            y0, y1 = min(sp.bbox[1] for sp in spans), max(sp.bbox[3] for sp in spans)
        h = max(y1 - y0, 0.1)
        for r in rows[-2:]:
            ov = min(y1, r[1]) - max(y0, r[0])
            lim = min(h, max(r[1] - r[0], 0.1))
            # 큰 기호로 위로 늘어난 본문 크기 줄이 윗행과 겨우 반 겹치고 기준선이 반 글자 넘게 다르면 다른 행이다(두 줄이 한 행으로 세어져 줄 간격이 두 배가 되던 것)
            if ov < 0.75 * lim and main.size >= 0.9 * fs0 and abs(main.origin[1] - r[4]) > 0.5 * fs0:
                continue
            if ov >= 0.5 * lim:
                r[0], r[1] = min(r[0], y0), max(r[1], y1)
                r[2], r[3] = min(r[2], ln.bbox[0]), max(r[3], ln.bbox[2])
                # 행의 기준선은 처음 들어온 줄의 것이지만, 그 줄이 따로 뽑힌 큰 괄호(']')나 위첨자 같은 작은 조각이면(뒤에 들어온
                # 줄의 1/4도 안 되는 글자 수) 그 행의 긴 줄 것으로 바꾼다: 조각의 기준선을 쓰면 번역 첫 줄과 덮개가 위로 올라가
                # 윗문단의 마지막 줄을 가린다
                if n > r[6]:
                    r[6] = n
                    if r[5] < 0.25 * n:
                        r[4] = main.origin[1]
                break
        else:
            rows.append([y0, y1, ln.bbox[0], ln.bbox[2], main.origin[1], n, n])
    if not rows:
        return out
    size0 = float(fs["size"] or 0)
    for r in rows:
        for c in list(caps) + [sp.bbox for sp in own]:
            if c[0] < r[2] <= c[2] + 2 * size0 and min(r[1], c[3]) - max(r[0], c[1]) > 0.3 * (r[1] - r[0]):
                r[2] = min(r[2], c[0])
    tb = [min(r[2] for r in rows), min(r[0] for r in rows), max(r[3] for r in rows), max(r[1] for r in rows)]
    for sp in own:  # 덮개가 원문 드롭캡도 가리게
        tb = [min(tb[0], sp.bbox[0]), min(tb[1], sp.bbox[1]), tb[2], max(tb[3], sp.bbox[3])]
    # 줄 상자가 글자보다 낮게 잡히거나 기준선에서 끝나는 글꼴은 괄호·높은 글자의 끝, g·p·y 꼬리가 상자 밖으로 나가
    # 번역을 덮은 자리 위아래에 점처럼 남는다: 글자 영역을 첫 기준선 위 0.8배, 마지막 기준선 아래 0.3배(글자 크기)까지는 잡는다
    size = float(fs["size"] or 0)
    if size > 1:
        tb[1] = min(tb[1], rows[0][4] - 0.8 * size)
        tb[3] = max(tb[3], max(r[4] for r in rows) + 0.3 * size)
    # 첫 줄의 결합 악센트(잉크로 잰 윗변): 줄 상자보다 높이 솟은 겹친 악센트가 덮개 위로 비치지 않게
    acc = [sp.bbox[1] for ln in bx.lines if ln.bbox[1] < rows[0][1] for sp in ln.spans if any(0x300 <= ord(c) <= 0x36F for c in sp.text)]
    if acc:
        tb[1] = min(tb[1], min(acc))
    out["tb"] = [round(v, 2) for v in tb]
    out["bl"] = round(rows[0][4], 2)
    out["nl"] = len(rows)
    if fs["bold"] > 0.6:
        out["b"] = 1
    if colors:
        col = colors.most_common(1)[0][0]
        r_, g_, b_ = (col >> 16) & 255, (col >> 8) & 255, col & 255
        if max(r_, g_, b_) > 60:  # 검정에 가까운 색은 생략
            out["c"] = f"#{col & 0xFFFFFF:06x}"
    if len(rows) >= 2:
        pitches = sorted(b[4] - a[4] for a, b in zip(rows, rows[1:]) if b[4] - a[4] > 0)
        if pitches:
            out["lp"] = round(pitches[len(pitches) // 2], 2)
        W = max(tb[2] - tb[0], 1.0)
        tol = max(1.5, 0.025 * W)
        lefts = [r[2] - tb[0] for r in rows]
        rights = [tb[2] - r[3] for r in rows]
        body = rows[:-1]  # 마지막 줄은 짧을 수 있다
        # 한 블록 안에 문단 끝 줄(짧은 줄)이나 들여 쓴 첫 줄이 몇 개 섞여 있어도 되도록 대부분이면 인정한다
        full_right = sum(1 for r in body if tb[2] - r[3] <= tol)
        # 내어쓰기 목록('(2) The …' 다음 줄들이 번호만큼 들어감)은 둘째 줄부터의 왼쪽 끝을 기준으로 본다(오른쪽 정렬로 잘못 보던 것)
        # (두 줄짜리 가운데 정렬 제목·캡션은 둘째 줄만 들어가 보여 내어쓰기와 닮았으므로 셋째 줄이 있는 글 블록만)
        hang = min(lefts[1:]) if len(rows) >= 3 and bx.kind not in ("title", "heading", "caption") and lefts[0] <= tol < min(lefts[1:]) else 0.0
        flush_left = sum(1 for l in lefts[1:] if l - hang <= tol)
        if full_right >= max(1, 0.75 * len(body)) and flush_left >= 0.75 * len(lefts[1:]):
            out["al"] = "j"
        elif all(abs(l - r) <= 2 * tol for l, r in zip(lefts, rights)) and any(l > 2 * tol for l in lefts):
            out["al"] = "c"
        elif flush_left >= 0.75 * len(lefts[1:]):
            out["al"] = "l"
        elif all(r <= tol for r in rights):
            out["al"] = "r"
        # 첫 줄 들여쓰기(문단 첫머리)
        if lefts[0] > max(2.0, 0.6 * (fs["size"] or 10)) and all(l <= tol for l in lefts[1:]):
            out["ind"] = round(lefts[0], 1)
    return out


def _clip_under_rules(boxes: list, drawings: dict) -> list:
    """수식 조각 자리([쪽, x0, y0, x1, y1, 기준선, …])의 아래 끝을, 기준선 아래로 지나가는 조각보다 긴 가는 가로줄(SAE 캡션 아래 구분선) 위에서
    멈춘다. 그대로면 원문 그림으로 보이는 수식에 그 줄 토막이 딸려 와 번역 속 'δ = 0.1'에 밑줄이 그어졌다"""
    out = []
    for bx in boxes:
        if bx and len(bx) > 5:
            for r in drawings.get(bx[0]) or ():
                if r[3] - r[1] < 1.2 and r[0] < bx[1] - 2 and r[2] > bx[3] + 2 and bx[5] < r[1] < bx[4]:
                    bx = list(bx)
                    bx[4] = round(max(bx[5] + 0.5, r[1] - 0.9), 2)  # (줄 굵기의 반, 화면이 그림을 자를 때 더하는 0.2pt, 번짐까지)
        out.append(bx)
    return out


def _same_formula(b: list, c: list) -> bool:
    """두 수식 조각(원문 위치 [쪽, x0, y0, x1, y1, 기준선, 글자 크기])이 원문에서 한 식을 이루는가.
    거의 같은 자리를 차지하거나(악센트 줄이 따로 뽑힌 경우), 위아래로 맞닿아 쌓인 경우(첨자 줄, 모자 기호 등)."""
    if b[0] != c[0]:
        return False
    ix = min(b[3], c[3]) - max(b[1], c[1])
    iy = min(b[4], c[4]) - max(b[2], c[2])
    if ix <= 0 or iy <= 0:
        return False
    wb, wc = b[3] - b[1], c[3] - c[1]
    small = min(wb * (b[4] - b[2]), wc * (c[4] - c[2]))
    if small > 0 and ix * iy > 0.5 * small:
        return True
    big = max(b[6], c[6])
    stacked = min(b[6], c[6]) < 0.8 * big or abs(b[5] - c[5]) < 0.9 * big  # 첨자 줄이거나 같은 줄 높이 안
    return iy > 0.3 and ix > 0.25 * min(wb, wc) and stacked


def _group_math_boxes(mb: list, ub: Optional[list] = None) -> tuple[list, Optional[list]]:
    """수식 조각 위치 목록을 정리한다. 원문에서 한 식을 이루는 조각들(악센트·첨자 줄이 따로 추출된 경우 등)은
    하나로 묶어, 묶음 전체 영역을 모든 조각에 주고 대표(첫) 조각 번호를 적는다. 그런 식 위에 겹친 수식 밖 □도
    식에 흡수한다(표시하지 않음).
    결과: (항목 [쪽, x0, y0, x1, y1, 기준선, 글자 크기, 묶음 번호] 또는 None 목록,
           수식 밖 □ 목록 — 흡수된 □는 8번째 값이 -1)"""
    out: list = [None if b is None else list(b) + [i] for i, b in enumerate(mb)]
    changed = True
    while changed:
        changed = False
        for i, b in enumerate(out):
            if b is None or b[7] != i:
                continue
            for j in range(i + 1, len(out)):
                c = out[j]
                if c is None or c[7] != j or not _same_formula(b, c):
                    continue
                b[1], b[2], b[3], b[4] = min(b[1], c[1]), min(b[2], c[2]), max(b[3], c[3]), max(b[4], c[4])
                for k, d in enumerate(out):
                    if d is not None and (k == j or d[7] == j):
                        d[7] = i
                changed = True
    bare_out = None
    if ub is not None:
        bare_out = [None if b is None else list(b) + [0] for b in ub]
        for u in bare_out:
            if u is None:
                continue
            for i, b in enumerate(out):
                if b is not None and b[7] == i and _same_formula(b, u):
                    b[1], b[2], b[3], b[4] = min(b[1], u[1]), min(b[2], u[2]), max(b[3], u[3]), max(b[4], u[4])
                    u[7] = -1
                    break
    for i, b in enumerate(out):
        if b is not None and b[7] != i:
            b[1:5] = out[b[7]][1:5]
    rnd = lambda b: None if b is None else [b[0]] + [round(v, 2) for v in b[1:7]] + [b[7]]  # noqa: E731
    return [rnd(b) for b in out], (None if bare_out is None else [rnd(b) for b in bare_out])
