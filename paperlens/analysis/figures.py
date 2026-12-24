"""그림·표·캡션 상자 고치기: 캡션 떼기, 붙은 표·그림 나누기, 그림 속 이름표, 그림 영역 맞추기."""

from __future__ import annotations

import re
import statistics

from .columns import _gutters
from .common import Box, Line, PageRaw, _area, _body_size, _inter, _line_size, _line_text, _union
from .font_maps import FONT_BOLD
from .line_order import _arrange
from .paragraphs import _indent_paragraphs
from .patterns import CAPTION_RE, CAPTION_SENTENCE_RE, EQNUM_END_RE, EQNUM_LINE_RE, HEADING_NUM_RE, HIDDEN_KINDS, _EQNUM_ONLY_RE
from .prose_rows import _row_prose_stats, _rows_of


def _split_caption_tails(pages: list[PageRaw]) -> None:
    """캡션 영역 끝에 붙어 잡힌 본문 줄을 떼어 낸다(A framework for the propagation … 25쪽: Fig. 18 캡션 영역이 바로 아래 본문 한 줄
    'blocked force TPA procedure. …'까지 감싸, 앞 쪽에서 끊긴 문장의 끝이 캡션에 붙어 번역되었다).
    캡션 첫 줄보다 큰 본문 크기 글자이고, 캡션 줄 간격보다 넓게 떨어진 끝 줄들을 글 영역으로 떼어 캡션 바로 뒤에 둔다
    (그러면 앞 쪽에서 끊긴 문단에 이어진다)."""
    body = _body_size([bx for pr in pages for bx in pr.boxes])
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            out.append(bx)
            if bx.cls != "caption" or len(bx.lines) < 2:
                continue
            rows = sorted(bx.lines, key=lambda ln: ((ln.bbox[1] + ln.bbox[3]) / 2, ln.bbox[0]))
            cap = _line_size(rows[0])
            k = len(rows)
            while k > 1 and _line_size(rows[k - 1]) >= cap + 0.8 and abs(_line_size(rows[k - 1]) - body) < 0.5:
                k -= 1
            if k == len(rows) or rows[k].bbox[1] - rows[k - 1].bbox[3] <= cap:
                continue
            tail = rows[k:]
            bx.lines = [ln for ln in bx.lines if all(ln is not t for t in tail)]
            bx.raw = [ln for ln in bx.raw if ln.bbox[1] < tail[0].bbox[1] - 0.5]
            bx.bbox = _union([ln.bbox for ln in bx.lines])
            out.append(Box(page=bx.page, bbox=_union([ln.bbox for ln in tail]), cls="text", lines=tail, raw=list(tail)))
        pr.boxes = out


def _split_merged_tables(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 그림·캡션·표 여럿을 한 '표' 영역으로 묶은 것을 나눈다(Global sensitivity analysis … 12쪽: 왼쪽 단의 Fig. 3
    아래쪽·캡션·Table 5 캡션·표와 오른쪽 단의 Table 6이 한 표 영역이라, 두 캡션이 번역되지 않고 'Fig. 3a'·'Table 5' 링크가 끊겼다).
    - 두 단 쪽에서 단 사이 빈 띠를 가로지르는 표 영역의 줄이 모두 빈 띠 왼쪽 아니면 오른쪽에 있으면 단별로 나눈다.
    - 영역(나눈 단) 안에서 캡션 이름표('Fig. 3.', 'Table 5')로 시작하는 한 줄(칸으로 나뉜 표의 행이 아님)과, 바로 이어지는 같은 크기 줄은
      캡션으로 떼고, 그림 캡션 바로 위 조각은 그림(바로 위에 붙은 그림 영역이 있으면 그 영역을 넓힌다), 나머지 조각은 표로 둔다.
    캡션 줄이 없으면(진짜 넓은 표일 수 있다) 그대로 두고, 단 하나짜리 표 영역은 맨 위가 아닌 곳에 캡션 줄이 있을 때만 나눈다
    (맨 위의 표 캡션은 _split_float_captions가 뗀다). 정리한 표 줄(bx.lines)은 두 단의 같은 높이 칸을 한 줄로 합쳐 두어 원래 줄(raw)로 나눈다."""
    own, common = _gutters(pages)

    def cap_runs(rows: list) -> list:
        """행(같은 높이의 줄 조각들) 목록에서 캡션 행 묶음들. 행은 조각 사이가 8pt 넘게 벌어지지 않은 한 줄(표의 칸들이 아님)이어야 한다"""
        line = lambda row: all(b.bbox[0] - a.bbox[2] <= 8 for a, b in zip(row, row[1:]))  # noqa: E731
        text = lambda row: " ".join(_line_text(ln) for ln in row).strip()  # noqa: E731
        runs, i = [], 0
        while i < len(rows):
            row = rows[i]
            size = _line_size(row[0])
            t = text(row)
            if line(row) and CAPTION_RE.match(t) and not CAPTION_SENTENCE_RE.match(t):
                run = [row]
                for nxt in rows[i + 1 :]:
                    if (line(nxt) and min(ln.bbox[1] for ln in nxt) - max(ln.bbox[3] for ln in run[-1]) <= 0.5 * size
                            and abs(_line_size(nxt[0]) - size) < 0.5 and nxt[0].bbox[0] >= row[0].bbox[0] - 2):
                        run.append(nxt)
                    else:
                        break
                if sum(len(text(r)) for r in run) >= 12:
                    runs.append([ln for r in run for ln in r])
                    i += len(run)
                    continue
            i += 1
        return runs

    for pr, mine in zip(pages, own):
        W = pr.width
        out: list[Box] = []
        for bx in pr.boxes:
            raw = bx.raw or bx.lines
            if bx.cls != "table" or len(raw) < 2:
                out.append(bx)
                continue
            cols = [(list(raw), bx.bbox)]
            for g0, g1 in [mine] if mine else common:
                if not (bx.bbox[0] < g0 - 0.1 * W and bx.bbox[2] > g1 + 0.1 * W):
                    continue
                left = [ln for ln in raw if ln.bbox[2] <= g0 + 2]
                right = [ln for ln in raw if ln.bbox[0] >= g1 - 2]
                if left and right and len(left) + len(right) == len(raw):
                    lx1 = max(g0, max(ln.bbox[2] for ln in left))
                    rx0 = min(g1, min(ln.bbox[0] for ln in right))
                    cols = [(left, (bx.bbox[0], bx.bbox[1], lx1, bx.bbox[3])), (right, (rx0, bx.bbox[1], bx.bbox[2], bx.bbox[3]))]
                    break
            plans = [([sorted(r, key=lambda ln: ln.bbox[0]) for r in _rows_of(lines)], rect) for lines, rect in cols]
            runs = [cap_runs(rows) for rows, _rect in plans]
            if not any(runs) or (len(cols) == 1 and not any(all(r[0] is not ln for ln in plans[0][0][0]) for r in runs[0])):
                out.append(bx)
                continue
            for (rows, rect), col_runs in zip(plans, runs):
                y, rest = rect[1], [ln for row in rows for ln in row]
                for run in col_runs:
                    top = min(ln.bbox[1] for ln in run)
                    above = [ln for ln in rest if (ln.bbox[1] + ln.bbox[3]) / 2 < top]
                    rest = [ln for ln in rest if all(ln is not a for a in above) and all(ln is not r for r in run)]
                    fig = re.match(r"\s*(fig|figure|그림|scheme|chart|plate)", _line_text(run[0]), re.I)
                    if above or (fig and top - y > 10):
                        part = (rect[0], y, rect[2], top - 1)
                        # 그림 캡션 바로 위 조각은 그림: 바로 위에 붙은 그림 영역(그림의 위쪽만 잡힌 것)이 있으면 그 영역을 넓힌다
                        pic = next((o for o in out + pr.boxes if fig and o.cls == "picture" and abs(o.bbox[3] - y) <= 6
                                    and min(o.bbox[2], part[2]) - max(o.bbox[0], part[0]) > 0.5 * min(o.bbox[2] - o.bbox[0], part[2] - part[0])), None)
                        if pic is not None:
                            pic.bbox = _union([pic.bbox, part])
                            pic.raw = pic.raw + above
                            pic.lines = _arrange(pic.raw)
                        else:
                            out.append(Box(page=bx.page, bbox=part, cls="picture" if fig else "table", lines=_arrange(above), raw=list(above)))
                    out.append(Box(page=bx.page, bbox=_union([ln.bbox for ln in run]), cls="caption", lines=_arrange(run), raw=list(run)))
                    y = max(ln.bbox[3] for ln in run) + 1
                if rest:
                    out.append(Box(page=bx.page, bbox=(rect[0], y, rect[2], rect[3]), cls="table", lines=_arrange(rest), raw=list(rest)))
        pr.boxes = out


def _split_float_captions(pages: list[PageRaw]) -> None:
    """그림·표 영역에 묻힌 캡션을 떼어 낸다(떼지 않으면 캡션이 번역되지 않는다).
    - 글자 줄뿐인 작은 '그림' 영역이 'Fig. 20. …'으로 시작하면 캡션이다.
    - '표' 영역의 맨 위 줄이 'Table III. …'으로 시작하면, 줄 간격이 벌어지기 전까지의 줄이 캡션이다."""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            if bx.cls not in ("picture", "table") or not bx.lines:
                out.append(bx)
                continue
            lines = sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
            first = _line_text(lines[0])
            fs = max((sp.size for sp in lines[0].spans), default=10.0)
            if bx.cls == "picture" and len(lines) > 4:
                # 그림 속 글자(축 이름 등) 아래에 캡션이 함께 잡힌 그림 영역: 맨 아래에서 'Figure 3. …'으로 시작해 끝까지 줄 간격이
                # 고르게 이어지는 줄들을 캡션으로 뗀다
                k = next((i for i in range(len(lines) - 1, max(len(lines) - 6, 0), -1) if CAPTION_RE.match(_line_text(lines[i])) and len(_line_text(lines[i])) >= 12), None)
                if k is not None:
                    tail = lines[k:]
                    size = _line_size(tail[0])
                    even = all(b.bbox[1] - a.bbox[3] <= 0.5 * size and abs(_line_size(b) - size) < 0.5 for a, b in zip(tail, tail[1:]))
                    above = max((l.bbox[3] for l in lines[:k]), default=tail[0].bbox[1])
                    if even and above <= tail[0].bbox[1] + 0.3 * size and not CAPTION_SENTENCE_RE.match(_line_text(tail[0])):
                        bx.lines = [l for l in bx.lines if not any(l is t for t in tail)]
                        bx.bbox = (bx.bbox[0], bx.bbox[1], bx.bbox[2], min(bx.bbox[3], tail[0].bbox[1]))
                        out.append(bx)
                        out.append(Box(page=bx.page, bbox=_union([l.bbox for l in tail]), cls="caption", lines=tail))
                        continue
            if bx.cls == "picture" and len(lines) > 4:
                # 그림 영역 가운데에 묻힌 캡션('FIG. 17. Graph of …' 아래에 다른 식·그래프 글자가 더 잡힌 큰 영역): 캡션 줄과 바로 이어지는
                # 같은 크기 줄들이 한 줄을 통째로 차지하면(같은 높이에 다른 글자가 없음) 캡션으로 뗀다
                k = next((i for i, l in enumerate(lines) if i and CAPTION_RE.match(_line_text(l)) and len(_line_text(l)) >= 12 and not CAPTION_SENTENCE_RE.match(_line_text(l))), None)
                if k is not None:
                    size = _line_size(lines[k])
                    cap = [lines[k]]
                    for l in lines[k + 1:]:
                        if l.bbox[1] - cap[-1].bbox[3] <= 0.5 * size and abs(_line_size(l) - size) < 0.5 and l.bbox[1] > cap[-1].bbox[1] + 0.5 * size and l.bbox[0] >= cap[0].bbox[0] - 2:
                            cap.append(l)
                        else:
                            break
                    x0, x1 = min(l.bbox[0] for l in cap), max(l.bbox[2] for l in cap)
                    alone = not any(
                        all(l is not c for c in cap) and min(l.bbox[2], x1) > max(l.bbox[0], x0) and min(l.bbox[3], c.bbox[3]) - max(l.bbox[1], c.bbox[1]) > 0.3 * size
                        for l in lines for c in cap
                    )
                    # (캡션 말고도 문장 줄이 있는 그림 영역은 _split_text_pictures가 통째로 나눈다)
                    prose = [l for l in lines if all(l is not c for c in cap) and (lambda st: st[0] >= 1 and st[1] >= 4)(_row_prose_stats([l]))]
                    if alone and not prose and sum(len(_line_text(c)) for c in cap) >= 20:
                        bx.lines = [l for l in bx.lines if all(l is not c for c in cap)]
                        out.append(bx)
                        out.append(Box(page=bx.page, bbox=_union([l.bbox for l in cap]), cls="caption", lines=cap))
                        continue
            if not CAPTION_RE.match(first) or len(first) < 12:
                out.append(bx)
                continue
            if bx.cls == "picture":
                if len(lines) <= 4 and bx.bbox[3] - bx.bbox[1] <= 6 * fs:
                    bx.cls = "caption"
                out.append(bx)
                continue
            if not re.match(r"\s*(table|tab\.|표)", first, re.I):
                out.append(bx)
                continue
            n = 1
            while n < len(lines) and lines[n].bbox[1] - lines[n - 1].bbox[3] <= 0.5 * fs and abs(_line_size(lines[n]) - _line_size(lines[0])) < 0.5:
                n += 1
            if n >= len(lines):
                out.append(bx)
                continue
            head, rest = lines[:n], lines[n:]
            out.append(Box(page=bx.page, bbox=_union([l.bbox for l in head]), cls="caption", lines=head))
            bx.lines = [l for l in bx.lines if not any(l is h for h in head)]
            bx.bbox = (bx.bbox[0], min(l.bbox[1] for l in rest), bx.bbox[2], bx.bbox[3])
            out.append(bx)
        pr.boxes = out


def _split_table_over_figure(pages: list[PageRaw]) -> None:
    """표 영역이 바로 밑 그림까지 덮은 것(Bayesian NVH metamodels … 13쪽: Table 2 상자가 Figure 10 그래프까지): 영역 바로 아래가 그림
    캡션이고, 칸으로 나뉜 표 줄 뒤의 넓은 틈에서 표 가로줄이 아닌 선 그림(40pt 넘게 높은 것이 있음)이 시작하면 거기부터는 그림이다.
    선 그림이 없으면(표 주석, 넓은 행) 그대로 둔다."""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            out.append(bx)
            raw = bx.raw or bx.lines
            if bx.cls != "table" or len(raw) < 3 or not pr.drawings:
                continue
            x0, y0, x1, y1 = bx.bbox
            cap = next((c for c in pr.boxes if c.cls not in ("table", "picture") and c.lines and -4 <= c.bbox[1] - y1 <= 20
                        and min(c.bbox[2], x1) > max(c.bbox[0], x0) and CAPTION_RE.match(_line_text(c.lines[0]))
                        and re.match(r"\s*(fig|figure|그림)", _line_text(c.lines[0]), re.I)
                        and not CAPTION_SENTENCE_RE.match(_line_text(c.lines[0]))), None)
            if cap is None:
                continue
            rows = _rows_of(raw)
            for k in range(2, len(rows)):
                last = max(ln.bbox[3] for ln in rows[k - 1])
                below = min(ln.bbox[1] for ln in rows[k])
                if below - last <= 2.5 * _line_size(rows[k - 1][0]) or not any(len(r) > 1 for r in rows[:k]):
                    continue
                rule = lambda d: d[3] - d[1] < 2 and d[2] - d[0] >= 0.8 * (x1 - x0)  # noqa: E731
                under = [d for d in pr.drawings if d[1] >= last and d[3] <= cap.bbox[1] + 2]
                art = [d for d in under if not rule(d) and d[0] < x1 and d[2] > x0]
                if not any(d[3] - d[1] >= 40 for d in art) or min(d[1] for d in art) >= below:
                    continue
                top = min(d[1] for d in art)
                left, right = min(d[0] for d in art), max(d[2] for d in art)
                art += [d for d in under if d[1] >= top and d[0] < right + 20 and d[2] > left - 20]  # 표보다 넓은 그림의 눈금
                upper, lower = [ln for r in rows[:k] for ln in r], [ln for r in rows[k:] for ln in r]
                end = max([last] + [d[3] for d in under if rule(d) and d[3] < top - 2 and d[0] < x1 and d[2] > x0])
                bx.bbox = (x0, y0, x1, end + 1)
                bx.raw, bx.lines = upper, _arrange(upper)
                fig = Box(page=bx.page, bbox=_union([tuple(d) for d in art] + [ln.bbox for ln in lower]), cls="picture", raw=lower)
                fig.lines = _arrange(lower)
                out.append(fig)
                break
        pr.boxes = out


def _figure_labels(pages: list[PageRaw], body: float) -> None:
    """그림 속 이름표·범례가 글·제목으로 잡힌 것(Uncertainty optimization … Fig. 9의 신경망 좌우 이름, Fig. 11의 ①~⑩ 범례): 번역되어
    겹쳐 보기에서 그림을 덮고, 범례는 앞 쪽에서 끊긴 문단에 이어 붙었다. 2쪽부터, 그림 캡션에서 위로 같은 단에 이어진 블록이
    그림 블록과 '본문과 크기가 6% 넘게 다른 여섯 행 이하 글(제목은 본문보다 작은 것만)'뿐일 때, 그 글은 너머에 그림 블록이 있거나
    쪽 맨 위까지 그림뿐이면 그림이다. 그 글은 가장 가까운 그림 블록에 합치고(따로 두면 번역 칸에 조각 그림이 하나씩 나왔다),
    그 블록은 그 글과, 거기 닿은 선 그림까지 넓힌다(신경망 원이 이름표보다 위에서 시작)."""
    def label(b: Box) -> bool:
        size = (getattr(b, "_fs", None) or {}).get("size") or 0
        if b.kind not in ("text", "list", "heading", "orphan") or not size or not b.lines or len(_rows_of(b.lines)) > 6 or CAPTION_RE.match(b._plain.strip()):
            return False
        return size < body * 0.94 if b.kind == "heading" else abs(size / body - 1) > 0.06

    for pr in pages:
        for cap in list(pr.boxes):
            t = getattr(cap, "_plain", "").strip()
            if cap.page < 2 or cap.kind != "caption" or not CAPTION_RE.match(t) or not re.match(r"\s*(fig|figure|그림)", t, re.I):
                continue
            cx = (cap.bbox[0] + cap.bbox[2]) / 2
            col = min((b for b in pr.boxes if b.kind == "text" and b.bbox[0] <= cx <= b.bbox[2]), key=lambda b: b.bbox[2] - b.bbox[0], default=cap)
            x0, x1 = min(cap.bbox[0], col.bbox[0]), max(cap.bbox[2], col.bbox[2])
            # (쪽 맨 위 8% 띠의 글은 머리글로 잡히지 않은 저자 이름 등이라 지나간다)
            chain = sorted((b for b in pr.boxes if b is not cap and b.kind not in HIDDEN_KINDS and b.bbox[3] > 0.08 * pr.height and b.bbox[3] <= cap.bbox[1] + 4 and b.bbox[0] < x1 and b.bbox[2] > x0), key=lambda b: -b.bbox[3])
            found, pending, pic, top = [], [], None, True
            for b in chain:
                if b.kind == "figure":
                    found += pending
                    pending = []
                    pic = pic or b
                elif label(b):
                    pending.append(b)
                else:
                    top = False
                    break
            if top and pic is not None:
                found += pending
            if not found:
                continue
            box = _union([pic.bbox] + [b.bbox for b in found])
            pic.raw = list(pic.raw or pic.lines) + [ln for b in found for ln in (b.raw or b.lines)]
            pic.lines = list(pic.lines) + [ln for b in found for ln in b.lines]
            pic._plain = " ".join(x for x in [getattr(pic, "_plain", "")] + [b._plain for b in found] if x)  # type: ignore[attr-defined]
            pr.boxes = [b for b in pr.boxes if all(b is not f for f in found)]
            for _ in range(20):
                grown = _union([box] + [d for d in pr.drawings if d[3] <= cap.bbox[1] + 2 and d[0] < box[2] + 2 and d[2] > box[0] - 2 and d[1] < box[3] + 2 and d[3] > box[1] - 2])
                if grown == box:
                    break
                box = grown
            pic.bbox = box


def _figure_images(pr: PageRaw) -> list:
    """쪽의 그림 이미지 영역들. 쪽 대부분을 덮는 이미지(스캔·배경)와 좁은 이미지(로고)는 빼고, 쪽 글자 대부분이 이미지 안에
    있으면(조각 이미지 위에 글자 인식 결과를 얹은 스캔한 쪽) 빈 목록이다."""
    W, H = pr.width, pr.height
    ims = [im for im in pr.images if (im[2] - im[0]) * (im[3] - im[1]) < 0.6 * W * H and im[2] - im[0] > 0.2 * W]
    if not ims:
        return []
    n_all = sum(len(_line_text(l)) for l in pr.lines)
    n_in = sum(len(_line_text(l)) for l in pr.lines if _inside_any(l.bbox, ims))
    return [] if n_in > 0.5 * max(n_all, 1) else ims


def _inside_any(b, ims: list, pad: float = 2.0) -> bool:
    return any(b[0] >= im[0] - pad and b[2] <= im[2] + pad and b[1] >= im[1] - pad and b[3] <= im[3] + pad for im in ims)


def _figure_notes(pages: list[PageRaw]) -> None:
    """그림 영역 바로 아래, 번호 캡션('Figure 14.1 …') 바로 위에 낀 번호 없는 '캡션' 영역은 그림 속 설명 글(화살표로 가리키는 풀이)이다:
    레이아웃 모델이 캡션으로 잡아 번역 문단이 되었다(교재 Figure 14.1의 'Joints between overlapping nodes …'). 그림 영역에 합친다."""
    first = lambda b: _line_text(min(b.lines, key=lambda l: (l.bbox[1], l.bbox[0]))).strip()  # noqa: E731
    head = lambda b: b.lines and bool(CAPTION_RE.match(first(b))) and not CAPTION_SENTENCE_RE.match(first(b))  # noqa: E731
    for pr in pages:
        merged: list = []
        for bx in pr.boxes:
            # (작은 그림 캡션 '(a) K=5, vehicle body-type: Sedan'은 캡션 그대로)
            if bx.cls != "caption" or not bx.lines or head(bx) or re.match(r"\(?[a-z]\)\s", first(bx)):
                continue
            size = statistics.median(_line_size(ln) for ln in bx.lines)
            ovl = lambda b: min(b[2], bx.bbox[2]) - max(b[0], bx.bbox[0]) > 0  # noqa: E731
            cap = any(c is not bx and c.cls in ("caption", "text") and head(c) and ovl(c.bbox) and -2 <= c.bbox[1] - bx.bbox[3] <= 2 * size for c in pr.boxes)
            pic = next((p for p in pr.boxes if p.cls == "picture" and not getattr(p, "label", False) and ovl(p.bbox) and -2 <= bx.bbox[1] - p.bbox[3] <= 2 * size), None)
            if not (cap and pic):
                continue
            pic.lines = list(pic.lines) + list(bx.lines)
            pic.raw = list(pic.raw or []) + list(bx.raw or bx.lines)
            pic.bbox = _union([pic.bbox, bx.bbox])
            merged.append(bx)
        if merged:
            pr.boxes = [b for b in pr.boxes if not any(b is m for m in merged)]


def _caption_figures(pages: list[PageRaw]) -> None:
    """그림 캡션('Figure 7.10 …') 위에 그림 영역이 없으면 만든다(Wiley 교재: 레이아웃 모델이 선 그림만 있는 그림을 못 잡거나 수식으로 잡아,
    번역 보기에 그림이 없고 눈금·범례 글이 번역 문단이 되어 그림 위에 칠해졌다).
    - 캡션 바로 위(40pt 안)에 그림·표 영역이 있으면 그대로 둔다. 식 번호 없는 수식 영역이 붙어 있으면 그것을 그림으로 바꾼다.
    - 아니면 캡션 위로 가장 가까운 본문 글(세 줄 넘음)·제목·다른 캡션까지의 빈자리에 있는 선 그림·이미지를 묶어 그림 영역으로 만든다
      (높이 30pt 넘을 때만). 그 안에 든 짧은 글 영역(여섯 줄 이하)은 그림 속 글(이름표)로 둔다.
    - 캡션 위에 그림 조각이 없으면 캡션 아래 빈자리(다음 본문·제목·캡션까지)에서 찾는다(캡션이 그림 위에 오는 SAE 논문)."""
    for pr in pages:
        # (아직 본문으로 잡힌 네 줄 이하의 'FIGURE 1 …' 글도 캡션 후보)
        first = lambda b: _line_text(min(b.lines, key=lambda l: (l.bbox[1], l.bbox[0])))  # noqa: E731
        cap_like = lambda b: b.lines and (b.cls == "caption" or (b.cls == "text" and len(b.lines) <= 4 and bool(CAPTION_RE.match(first(b)))))  # noqa: E731
        claimed: list = []  # 캡션 아래 찾기로 만든 그림(위 캡션의 그림이라 아래 캡션의 '바로 위 그림'으로 치지 않는다)
        # 그림 이미지 위에 얹힌 번호 없는 '캡션'은 그림 속 이름표다(교재 Figure 14.19의 'Conventional hull  Advanced double hull':
        # 캡션 위 그림 찾기가 그 줄에서 멈춰 이미지 한 장인 그림이 통째로 빠졌다)
        noted = lambda b: b.cls == "caption" and b.lines and not CAPTION_RE.match(first(b)) and _inside_any(b.bbox, pr.images)  # noqa: E731
        for cap in [b for b in pr.boxes if cap_like(b) and re.match(r"\s*(fig\.?|figure)\s*\d", first(b), re.I)]:
            t = _line_text(min(cap.lines, key=lambda l: (l.bbox[1], l.bbox[0])))
            if not re.match(r"\s*(fig\.?|figure)\s*\d", t, re.I) or CAPTION_SENTENCE_RE.match(t):
                continue
            over = lambda b: min(b[2], cap.bbox[2]) - max(b[0], cap.bbox[0]) > 0.3 * min(b[2] - b[0], cap.bbox[2] - cap.bbox[0])  # noqa: E731
            near = [b for b in pr.boxes if b is not cap and over(b.bbox) and -2 <= cap.bbox[1] - b.bbox[3] <= 40 and not any(b is c for c in claimed)]
            if any(b.cls in ("picture", "table") for b in near):
                continue
            eq = next((b for b in near if b.cls == "formula" and not any(EQNUM_LINE_RE.search(_line_text(l)) for l in b.lines)), None)
            if eq is not None:
                eq.cls = "picture"
                continue
            if any(b.cls == "formula" for b in near):
                continue
            stop_box = lambda b: b is not cap and over(b.bbox) and not noted(b) and (  # noqa: E731
                (b.cls in ("text", "list-item") and len(b.lines) > 3) or b.cls in ("section-header", "caption", "title", "formula", "table", "picture") or cap_like(b))
            top = max((b.bbox[3] for b in pr.boxes if stop_box(b) and b.bbox[3] <= cap.bbox[1] + 1), default=0.0)
            art = [r for r in pr.drawings + pr.images if r[1] >= max(top, 0) - 1 and r[3] <= cap.bbox[1] + 1 and r[0] >= 0 and r[2] <= pr.width and _area(r) > 0 and over(r)]
            below = False
            if not art or _union(art)[3] - _union(art)[1] < 30:
                # 캡션이 그림 위에 오는 논문(SAE 'FIGURE 1 …' 아래 사진): 캡션 아래 빈자리(바로 아래 40pt 안에 그림·표 영역이 없을 때)
                if any(b.cls in ("picture", "table") and over(b.bbox) and -2 <= b.bbox[1] - cap.bbox[3] <= 40 for b in pr.boxes):
                    continue
                bottom = min((b.bbox[1] for b in pr.boxes if stop_box(b) and b.bbox[1] >= cap.bbox[3] - 1), default=pr.height)
                art = [r for r in pr.drawings + pr.images if r[1] >= cap.bbox[3] - 1 and r[3] <= bottom + 1 and r[0] >= 0 and r[2] <= pr.width and _area(r) > 0 and over(r)]
                below = True
            if not art:
                continue
            u = _union(art)
            # (그 자리에 이미 그림·표 영역이 있으면(조각 그림들) 만들지 않는다)
            if u[3] - u[1] < 30 or any(b.cls in ("picture", "table") and _inter(b.bbox, u) > 0.2 * min(_area(b.bbox), _area(u)) for b in pr.boxes):
                continue
            # (캡션 모양 글과 세로 글(워터마크)은 그림 글로 두지 않는다)
            inner = [b for b in pr.boxes if b is not cap and (b.cls in ("text", "list-item", "section-header", "orphan") or noted(b)) and len(b.lines) <= 6
                     and _inter(b.bbox, u) >= 0.8 * _area(b.bbox) and (noted(b) or not cap_like(b)) and not all(abs(l.dir[0]) < 0.5 for l in b.lines)]
            # (안의 짧은 글은 그 그림의 글자로 합친다: 따로 두면 번역 칸에 이름표만 든 조각 그림이 하나 더 나온다)
            pic = Box(page=cap.page, bbox=_union([u] + [b.bbox for b in inner]), cls="picture",
                      lines=[ln for b in inner for ln in b.lines], raw=[ln for b in inner for ln in (b.raw or b.lines)])
            pr.boxes = [b for b in pr.boxes if not any(b is i for i in inner)]
            pr.boxes.insert(pr.boxes.index(cap) + (1 if below else 0), pic)
            if below:
                claimed.append(pic)


def _block_labels(pages: list[PageRaw]) -> None:
    """그림·표 영역 안에 통째로(90% 넘게) 든 짧은 글 영역(세 줄 이하, 80자 이하: 눈금·축 이름·표 칸 글)은 그림 속 글로 둔다.
    레이아웃 모델이 따로 잡아 번역 문단이 되어 표·그림 위에 칠해졌다(Wiley 교재 Table 3.1의 줄, Figure 9.2 이름표).
    캡션 이름표('Figure 3. …')로 시작하는 글은 그대로 둔다."""
    for pr in pages:
        figs = [b.bbox for b in pr.boxes if b.cls in ("picture", "table") and not getattr(b, "label", False)]
        if not figs:
            continue
        for bx in pr.boxes:
            if bx.cls not in ("text", "list-item", "section-header", "orphan") or not bx.lines or len(bx.lines) > 3:
                continue
            # (세로 글(사진 옆 '© SAE International' 표기)은 그림 글이 아니라 여백이다)
            if all(abs(l.dir[0]) < 0.5 for l in bx.lines):
                continue
            t = " ".join(_line_text(l) for l in bx.lines).strip()
            if len(t) > 80 or (CAPTION_RE.match(t) and not CAPTION_SENTENCE_RE.match(t)):
                continue
            # (기능어가 든 문장 조각은 본문이다: 본문까지 넓게 잡힌 그림 영역 안의 'The interpolation functions ϕ are')
            stop, words, _pc, _ns = _row_prose_stats(bx.lines)
            if stop >= 1 and words >= 3:
                continue
            if any(_inter(bx.bbox, f) >= 0.9 * _area(bx.bbox) for f in figs):
                bx.cls = "picture"
                bx.label = True  # type: ignore[attr-defined]


def _image_labels(pages: list[PageRaw]) -> None:
    """그림 이미지 위에 글자로 얹힌 이름표(흐름도 상자의 글, 범례)를 그림으로 둔다. 레이아웃 모델이 본문으로 잡으면 번역되어
    그림을 덮고, 앞 쪽에서 끊긴 문단이 그 글로 이어지기도 했다. 'Fig. 3. …'으로 시작하는 캡션은 그대로 둔다."""
    for pr in pages:
        ims = _figure_images(pr)
        if not ims:
            continue
        inside = lambda b: _inside_any(b, ims)  # noqa: E731
        for bx in pr.boxes:
            if bx.cls not in ("text", "list-item", "section-header", "orphan") or not bx.lines:
                continue
            first = _line_text(min(bx.lines, key=lambda l: (l.bbox[1], l.bbox[0])))
            x0, y0, x1, y1 = bx.bbox
            if not CAPTION_RE.match(first) and inside(bx.bbox):
                bx.cls = "picture"
                bx.label = True  # type: ignore[attr-defined]


def _split_text_pictures(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 본문을 통째로 '그림'으로 잡은 영역을 글 영역으로 되돌린다(그대로 두면 그 쪽의 문단이 번역되지 않는다).
    그림 속 글자는 짧은 이름표뿐이지만(축 이름, 범례), 본문은 기능어가 든 긴 줄이 이어진다. 본문 크기의 줄을 세로로 이어진
    묶음으로 나눠, 문장 줄이 든 묶음만 글 영역으로 뗀다: 줄 간격이 벌어진 곳과 번호 붙은 굵은 소제목에서 나누고, 들여쓰기로 문단을 나눈다.
    남은 줄(이름표)만 그림에 두고 그림 영역은 그 줄들의 자리로 줄인다(남은 줄이 없으면 영역을 없앤다)."""
    body = _body_size([bx for pr in pages for bx in pr.boxes])

    def is_prose(ln: Line) -> bool:
        # 작은 그림 이름 '(a) Geometry of the model'은 그림에 딸린 글자로 둔다(그림 속 글자는 번역하지 않는다)
        if re.match(r"\(?[a-z]\)\s", _line_text(ln)):
            return False
        stop, words, pchars, nonsp = _row_prose_stats([ln])
        return stop >= 1 and words >= 4 and pchars >= 0.5 * max(nonsp, 1)

    def is_heading(row: list) -> bool:
        spans = [sp for ln in row for sp in ln.spans if sp.text.strip()]
        n = sum(len(sp.text.strip()) for sp in spans)
        bold = sum(len(sp.text.strip()) for sp in spans if sp.flags & FONT_BOLD or re.search(r"bold|cmbx|-bd|black|heavy", sp.font, re.I))
        return bool(spans) and bold >= 0.6 * n and bool(HEADING_NUM_RE.match(" ".join(_line_text(ln) for ln in row)))

    for pr in pages:
        out: list[Box] = []
        swallowed: list[tuple] = []  # 본문을 삼켰던 그림 영역들(나누기 전의 자리)
        ims = _figure_images(pr)
        for bx in pr.boxes:
            # 실제 그림 이미지와 겹치는 그림 영역(흐름도 상자의 글이 이미지 위에 얹힌 것)은 글이 문장 같아도 그림이다
            x0, y0, x1, y1 = bx.bbox
            on_image = any(max(0.0, min(x1, im[2]) - max(x0, im[0])) * max(0.0, min(y1, im[3]) - max(y0, im[1])) >= 0.6 * max((x1 - x0) * (y1 - y0), 1.0) for im in ims)
            big = [ln for ln in bx.lines if _line_size(ln) >= 0.8 * body] if bx.cls == "picture" and not getattr(bx, "label", False) and not on_image else []
            if sum(1 for ln in big if is_prose(ln)) < (1 if len(bx.lines) <= 2 else 2):
                out.append(bx)
                continue
            swallowed.append(bx.bbox)
            rows = _rows_of(big)
            top = lambda r: min(l.bbox[1] for l in r)  # noqa: E731
            bot = lambda r: max(l.bbox[3] for l in r)  # noqa: E731
            steps = sorted(top(b) - top(a) for a, b in zip(rows, rows[1:]) if top(b) > top(a))
            pitch = steps[len(steps) // 4] if steps else 1.3 * body  # 보통 줄 간격(아래쪽 값: 문단·식 사이 간격에 끌려가지 않게)
            groups: list[list] = []  # 세로로 이어진 행 묶음(문단 하나 또는 식 하나)
            for r in rows:
                near = groups and top(r) - top(groups[-1][-1]) <= 1.3 * pitch and not is_heading(r) and not is_heading(groups[-1][-1])
                if near:
                    groups[-1].append(r)
                else:
                    groups.append([r])
            # 문장 줄이 든 묶음과, 그런 묶음들 사이에 낀 묶음(문단 사이의 식·소제목)만 글로 뗀다
            # (한 행뿐인 묶음은 문장 끝 부호가 있거나 열 낱말 넘을 때만: 그림 제목 'Noise reduction at driver’s ear (from engine source)'를
            #  문장으로 보면 그 아래 그림의 이름표까지 글로 떼어졌다)
            #  (소문자로 시작하는 문장 조각 'for bilinear elements it becomes'는 문장이다)
            one = lambda g, t=None: (lambda t: re.search(r"[.:;?]$", t) or re.match(r"[a-z]", t) or len(t.split()) >= 10)(" ".join(_line_text(l) for l in g[0]).strip())  # noqa: E731
            has = [any(is_prose(l) for r in g for l in r) and (len(g) > 1 or bool(one(g))) for g in groups]
            first, last = (has.index(True), len(has) - 1 - has[::-1].index(True)) if any(has) else (0, -1)
            taken: list = []
            for k, g in enumerate(groups):
                if not (first <= k <= last):
                    continue
                lines = [l for r in g for l in r]
                taken += lines
                cls = "section-header" if len(g) == 1 and is_heading(g[0]) else "text"
                nb = Box(page=bx.page, bbox=_union([l.bbox for l in lines]), cls=cls, lines=lines)
                out.extend(_indent_paragraphs(nb) if cls == "text" else [nb])
            rest = [l for l in bx.lines if not any(l is t for t in taken)]
            # 쪽 가장자리의 세로 글(내려받은 곳 표기 등)과 쪽 맨 위·아래 띠(8%)의 머리말·쪽 번호 줄은 그림이 아니다: 남기면 그림 영역이
            # 쪽 끝부터 본문 아래까지 커진다(뒤에서 여백·머리말이 된다)
            band = lambda l: "page-header" if l.bbox[3] < 0.08 * pr.height else "page-footer" if l.bbox[1] > 0.92 * pr.height else ""  # noqa: E731
            edge = [l for l in rest if _edge_vertical(l, pr.width) or band(l)]
            if edge:
                # (줄이 모두 그런 줄이면 상자째: 머리말 한 줄만 '그림'으로 잡힌 것)
                rest = [l for l in rest if not any(l is e for e in edge)]
                for l in edge:
                    out.append(Box(page=bx.page, bbox=l.bbox, cls=band(l) or "text", lines=[l]))
            if rest:
                # 남은 줄에 닿은 글자 없는 그림 조각(선 그림·이미지)까지 넓힌다: 줄만 모으면 그림 윗부분의 상자 그림이 영역에서 빠졌다
                # (교재 Figure 6.7 (a)). 떨어진 조각(머리 영역의 로고)이나 다른 글 영역에 걸친 조각(배경 띠)은 넣지 않는다
                gx0, gy0, gx1, gy1 = bx.bbox
                busy = [l.bbox for l in taken] + [b.bbox for b in pr.boxes if b is not bx and b.cls != "picture"]
                art = [
                    r for r in list(pr.drawings) + list(ims)
                    if gx0 <= (r[0] + r[2]) / 2 <= gx1 and gy0 <= (r[1] + r[3]) / 2 <= gy1 and not any(_inter(r, t) > 0 for t in busy) and _area(r) < 0.9 * _area(bx.bbox)
                ]
                box = _union([l.bbox for l in rest])
                for _ in range(50):
                    touch = [r for r in art if r[0] <= box[2] + 6 and r[2] >= box[0] - 6 and r[1] <= box[3] + 6 and r[3] >= box[1] - 6]
                    grown = _union([box] + touch)
                    if grown == box:
                        break
                    box = grown
                bx.lines = rest
                bx.bbox = box
                out.append(bx)
        # 그 그림 영역 안에 있던 영역들(떼어 낸 글, 모델이 따로 잡은 식·캡션·목록)은 차례가 뒤섞여 있다: 한 영역 안이므로 위에서 아래로 놓는다
        for x0, y0, x1, y1 in swallowed:
            idx = [
                i for i, b in enumerate(out)
                if b.cls not in ("page-header", "page-footer") and y0 <= (b.bbox[1] + b.bbox[3]) / 2 <= y1 and min(b.bbox[2], x1) > max(b.bbox[0], x0)
                and not (b.lines and all(_edge_vertical(l, pr.width) for l in b.lines))
            ]
            for i, b in zip(idx, sorted((out[i] for i in idx), key=lambda b: b.bbox[1])):
                out[i] = b
        pr.boxes = out


def _edge_vertical(ln: Line, width: float) -> bool:
    """쪽 가장자리의 세로 글 줄인가: 가장자리 12% 안의 세로 줄, 또는 쪽 끝(5%)에 닿은 세로 방향 줄(돌린 글의 줄 영역은 가로로 넓게
    나오기도 한다: SIX BOUNDARY … 'J. Comp. Acous.' [0, 244, 478, 494]). 행으로 묶은 줄은 방향 정보가 없어 모양으로도 본다"""
    vertical = abs(ln.dir[0]) < 0.5
    tall = ln.bbox[3] - ln.bbox[1] > 2 * (ln.bbox[2] - ln.bbox[0])
    if (vertical or tall) and (ln.bbox[2] < 0.12 * width or ln.bbox[0] > 0.88 * width):
        return True
    return vertical and (ln.bbox[0] < 0.05 * width or ln.bbox[2] > 0.95 * width)


def _fit_pictures(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 그림 영역을 캡션·본문·식까지 크게 잡은 것(교재 Figure 8.1: 그림 아래 캡션과 'where T0 …' 문단, 식 (8.4)까지)을
    그림 내용의 자리로 줄인다. 그림 영역 안에 따로 잡힌 문장 글·캡션·제목 영역이 있을 때만, 그 영역들과 겹치지 않는 그림 글자·선 그림·
    이미지를 모은 자리로(그 영역들 위아래로 떨어진 그림 조각은 그 영역들보다 위에 있는 쪽만 남긴다).
    그림 안의 문장 아닌 글(눈금 '100 1 000 10 000', 축 이름, 그림으로 그린 표의 칸 글)은 그림 글로 그 그림에 합친다(번역 문단이 되어
    그림을 덮었고, 따로 두면 번역 칸에 조각 그림이 하나씩 나온다). 맨 위 문장·캡션 영역보다 위에 있는 것만('6.4.3 Random Response'
    같은 그 아래 제목은 본문 쪽)."""
    for pr in pages:
        merged: list = []
        for bx in list(pr.boxes):
            if bx.cls != "picture" or getattr(bx, "label", False) or any(bx is m for m in merged):
                continue
            # (그림보다 넓은 캡션도: 위아래로 그림 영역 안에 있고 가로로 절반 넘게 겹치면 안에 든 것)
            inner = lambda b, a=bx.bbox: _inter(b, a) >= 0.7 * max(_area(b), 1e-6) or (  # noqa: E731
                b[1] >= a[1] - 1 and b[3] <= a[3] + 1 and min(b[2], a[2]) - max(b[0], a[0]) >= 0.5 * max(b[2] - b[0], 1e-6))
            others = [
                o for o in pr.boxes
                if o is not bx and o.cls in ("text", "caption", "section-header", "list-item", "footnote", "formula", "orphan") and inner(o.bbox)
            ]
            # 줄이는 근거(문장 영역): 번호 캡션, 번호 제목, 마침표로 끝나는 문장이 든 글. 그림 속 긴 이름표('Sound quality annoyance of TRS
            # noise at driver’s seat': Uncertainty optimization … Fig. 9)는 기능어가 있어도 문장이 아니다
            def is_prose(o: Box) -> bool:
                t = " ".join(_line_text(l) for l in o.lines).strip()
                if o.cls == "caption" or CAPTION_RE.match(t):
                    return bool(CAPTION_RE.match(t)) and not CAPTION_SENTENCE_RE.match(t)
                if o.cls == "section-header":
                    return bool(HEADING_NUM_RE.match(t))
                st = _row_prose_stats(o.lines)
                # (문장 끝이 없어도 쪽 너비 절반 넘게 넓은 글 줄이면 본문: 그림 이름표는 좁다. 같은 행의 왼쪽·오른쪽 이름표가 한 줄로
                #  묶인 것은 사이가 크게 벌어져 있어 넓어도 본문이 아니다: Uncertainty optimization … Fig. 9)
                def gappy(ln: Line) -> bool:
                    sps = sorted((sp for sp in ln.spans if sp.text.strip()), key=lambda sp: sp.bbox[0])
                    return any(b.bbox[0] - a.bbox[2] > 2.5 * max(a.size, 1.0) for a, b in zip(sps, sps[1:]))

                wide = any(ln.bbox[2] - ln.bbox[0] >= 0.5 * pr.width for ln in o.lines) and not any(gappy(ln) for ln in o.lines)
                return o.cls != "formula" and st[0] >= 2 and st[1] >= 6 and (wide or bool(re.search(r"[a-z)\]]{2}[.?!](\s|$)", t)))

            # 이름표 줄과 캡션 첫 줄이 한 영역으로 묶인 것('(e) (d) Figure 6.8 Structural‐…')은 캡션 줄부터 뗀다
            for o in list(others):
                if o.cls not in ("text", "list-item", "orphan") or len(o.lines) < 2:
                    continue
                rows = sorted(o.lines, key=lambda l: (l.bbox[1], l.bbox[0]))
                k = next((i for i, l in enumerate(rows) if i and CAPTION_RE.match(_line_text(l).strip())), None)
                if k is None:
                    continue
                cut = rows[k].bbox[1] - 1
                head = Box(page=o.page, bbox=_union([l.bbox for l in rows[k:]]), cls="caption", lines=rows[k:])
                head.raw = [l for l in (o.raw or o.lines) if (l.bbox[1] + l.bbox[3]) / 2 >= cut]
                o.raw = [l for l in (o.raw or o.lines) if (l.bbox[1] + l.bbox[3]) / 2 < cut]
                o.lines = rows[:k]
                o.bbox = _union([l.bbox for l in o.lines])
                pr.boxes.insert(pr.boxes.index(o) + 1, head)
                others.append(head)

            prose = [o for o in others if is_prose(o)]
            top = min((o.bbox[1] for o in prose), default=1e9)
            labels = []
            for o in others:
                t = " ".join(_line_text(l) for l in o.lines).strip()
                kind_ok = o.cls in ("text", "list-item", "orphan") or (o.cls == "caption" and bool(CAPTION_SENTENCE_RE.match(t)))
                if kind_ok and o.lines and len(t) <= 300 and not is_prose(o) and (o.bbox[1] + o.bbox[3]) / 2 < top:
                    stop, words, _pc, _ns = _row_prose_stats(o.lines)
                    if stop < max(2, 0.1 * words):
                        labels.append(o)
            others = [o for o in others if not any(o is lb for lb in labels)]
            if prose:
                _fit_picture(pr, bx, others, top)
            if labels:
                bx.lines = list(bx.lines) + [ln for o in labels for ln in o.lines]
                bx.raw = list(bx.raw or []) + [ln for o in labels for ln in (o.raw or o.lines)]
                bx.bbox = _union([bx.bbox] + [o.bbox for o in labels])
                merged += labels
        if merged:
            pr.boxes = [b for b in pr.boxes if not any(b is m for m in merged)]


def _fit_picture(pr: PageRaw, bx: Box, others: list, top: float) -> None:
    """_fit_pictures: 그림 영역을 안에 든 다른 영역(others)과 겹치지 않는 그림 글자·선 그림·이미지의 자리로(맨 위 문장·캡션 영역(top)보다
    위쪽만). 그 아래 다른 영역들 사이에 남은 그림 줄(그림·캡션·표를 한 그림으로 잡은 쪽의 표 몸통: SIX BOUNDARY … Table 4)은 따로 떼어,
    바로 위 캡션이 'Table N'이면 표, 아니면(다른 영역과 겹치지 않는 그림 조각일 때) 그림 영역으로 둔다(그대로 두면 표·그림이 앞 그림 속에
    숨어 번역 보기에서 사라진다)."""
    x0, y0, x1, y1 = bx.bbox
    block = [o.bbox for o in others]
    free = lambda r: not any(_inter(r, b) > 0.3 * max(_area(r), 1e-6) for b in block)  # noqa: E731
    # (쪽 가장자리의 세로 글(내려받은 곳 표기)은 그림 내용이 아니다)
    edge = lambda ln: _edge_vertical(ln, pr.width)  # noqa: E731
    lines = [ln for ln in bx.lines if free(ln.bbox) and not edge(ln)]
    art = [r for r in list(pr.drawings) + list(pr.images) if x0 - 1 <= (r[0] + r[2]) / 2 <= x1 + 1 and y0 - 1 <= (r[1] + r[3]) / 2 <= y1 + 1 and free(r) and _area(r) < 0.9 * _area(bx.bbox)]
    up = lambda r: (r[1] + r[3]) / 2 < top  # noqa: E731
    content = [ln.bbox for ln in lines if up(ln.bbox)] + [r for r in art if up(r)]
    if not content:
        content = [ln.bbox for ln in lines] + art
        low_lines, low_art = [], []
    else:
        low_lines = [ln for ln in lines if not up(ln.bbox)]
        low_art = [r for r in art if not up(r)]
    nb = _union(content)
    if not nb:
        return
    if not art:
        # 그림 조각이 하나도 안 잡히는 그림(PDF 이미지 목록에 없는 그림: SIX BOUNDARY … Fig. 12)은 이름표만으로는 그림 자리를 모른다:
        # 원래 영역을 맨 위 문장·캡션 영역 바로 위까지만 둔다(쪽 끝에 닿은 가로 범위는 이름표 자리 둘레로)
        lx0 = x0 if x0 > 0.05 * pr.width else max(x0, nb[0] - 15)
        lx1 = x1 if x1 < 0.95 * pr.width else min(x1, nb[2] + 15)
        nb = (lx0, y0, lx1, max(nb[3], min(y1, top - 2)))
    nb = (max(nb[0], x0), max(nb[1], y0), min(nb[2], x1), min(nb[3], y1))
    if not (nb[2] - nb[0] > 5 and nb[3] - nb[1] > 5 and _area(nb) < 0.95 * _area(bx.bbox)):
        return
    bx.bbox = nb
    # (줄이 적어도 큰 그림 조각(사진)이 있으면 뗀다: 캡션이 그림 위에 오는 SAE 논문의 'FIGURE 3' 사진)
    big = [r for r in low_art if r[2] - r[0] >= 30 and r[3] - r[1] >= 30]
    if len(low_lines) < 3 and not big:
        return
    lb = _union([ln.bbox for ln in low_lines] + [r for r in low_art if not low_lines or r[1] >= min(l.bbox[1] for l in low_lines) - 2])
    cap_text = lambda o: " ".join(_line_text(l) for l in o.lines).strip()  # noqa: E731
    cap = max((o for o in others if o.bbox[3] <= lb[1] + 4 and CAPTION_RE.match(cap_text(o))), key=lambda o: o.bbox[3], default=None)
    is_table = cap is not None and re.match(r"\s*(table|tab\.)\s*[0-9IVX]", cap_text(cap), re.I)
    # (표가 아니면 다른 영역과 겹치지 않을 때만: 식 번호가 든 줄은 수식(교재 식 (8.4)가 그림 줄로만 잡혀 숨던 것), 아니면 그림 조각이
    #  있을 때 그림(캡션 사이에 낀 두 번째 그림))
    is_eq = not is_table and any(EQNUM_END_RE.search(_line_text(l)) or _EQNUM_ONLY_RE.match(_line_text(l)) for l in low_lines)
    if not is_table and (not (is_eq or low_art) or any(_inter(lb, b.bbox) > 0.1 * _area(lb) for b in pr.boxes if b is not bx)):
        return
    bx.lines = [ln for ln in bx.lines if not any(ln is l for l in low_lines)]
    if bx.raw:
        bx.raw = [ln for ln in bx.raw if not any(ln is l for l in low_lines)]
    nbx = Box(page=bx.page, bbox=lb, cls="table" if is_table else "formula" if is_eq else "picture", lines=low_lines)
    nbx.raw = list(low_lines)
    # 읽기 차례: 표는 제 캡션 바로 뒤, 식·그림은 같은 단에서 그 아래 첫 영역 앞
    if is_table and cap in pr.boxes:
        at = pr.boxes.index(cap) + 1
    else:
        col = [(i, b) for i, b in enumerate(pr.boxes) if b is not bx and b.cls not in ("page-header", "page-footer") and min(b.bbox[2], lb[2]) > max(b.bbox[0], lb[0])]
        below = [i for i, b in col if b.bbox[1] >= lb[1] - 2]
        above = [i for i, b in col if b.bbox[3] <= lb[1] + 2]
        at = min(below) if below else max(above) + 1 if above else pr.boxes.index(bx) + 1
    pr.boxes.insert(at, nbx)
