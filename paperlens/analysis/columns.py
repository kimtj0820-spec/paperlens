"""단과 읽기 순서: 단 사이 빈 띠 찾기, 두 단에 걸친 상자 나누기, 떨어진 조각 줄을 제 상자에 넣기."""

from __future__ import annotations

import collections
import re
import statistics
from typing import Optional

from .common import Box, Line, _inter, _line_text, _union
from .line_order import _arrange
from .patterns import EQNUM_LINE_RE, TERMINAL_RE, _EQNUM_ONLY_RE
from .prose_rows import _display_row, _row_prose_stats


def _is_fragment(ln: Line) -> bool:
    """글자 몇 개뿐인 줄: 큰 괄호·적분 기호의 조각('(', '⎡', '∫', 글자 정보 없는 □)이나 따로 놓인 식 번호 '(4)'"""
    t = _line_text(ln)
    core = re.sub(r"\s+", "", t)
    return bool(core) and ((len(core) <= 4 and not re.search(r"[A-Za-z가-힣]{2}", core)) or bool(_EQNUM_ONLY_RE.match(t)))


def _place_fragments(orphans: list, boxes: list, W: float) -> list:
    """어느 영역에도 반 넘게 들지 못한 조각 줄을 제 영역에 넣는다(남은 줄을 돌려준다).

    큰 괄호·적분 기호는 글꼴이 알려 주는 글자 상자가 실제 그림보다 위에 있고, 레이아웃 모델의 영역은 그림에 꼭 맞아서
    조각이 영역 밖으로 반 넘게 나간다. 그대로 두면 '('·'⎤' 같은 조각이 따로 문단이 되거나 앞 문단 끝에 붙는다.
    조각은 걸쳐 있는 영역 중 수식 영역(없으면 가장 많이 걸친 영역)에 넣고, 걸친 곳이 없으면 바로 옆·위아래에 닿은 수식 영역에 넣는다.
    식 번호는 같은 높이의 수식 영역(같은 단)에 넣는다."""
    rest = []
    for ln in orphans:
        if not _is_fragment(ln):
            rest.append(ln)
            continue
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        fs = max((sp.size for sp in ln.spans), default=10.0)
        hit = [(_inter(ln.bbox, bx.bbox), bx) for bx in boxes if _inter(ln.bbox, bx.bbox) > 0]
        formulas = [x for x in hit if x[1].cls == "formula"]
        best = max(formulas or hit, key=lambda x: x[0])[1] if hit else None
        if best is None:
            number = bool(_EQNUM_ONLY_RE.match(_line_text(ln)))
            near = None
            for bx in boxes:
                if bx.cls != "formula":
                    continue
                vov = min(ln.bbox[3], bx.bbox[3]) - max(ln.bbox[1], bx.bbox[1])
                hgap = max(bx.bbox[0] - ln.bbox[2], ln.bbox[0] - bx.bbox[2], 0.0)
                vgap = max(bx.bbox[1] - ln.bbox[3], ln.bbox[1] - bx.bbox[3], 0.0)
                beside = vov >= 0.5 * min(h, bx.bbox[3] - bx.bbox[1]) and hgap <= (0.5 * W if number else 2.0 * fs)
                touching = hgap == 0.0 and vgap <= 0.5 * fs and not number
                if (beside or touching) and (near is None or hgap + vgap < near[0]):
                    near = (hgap + vgap, bx)
            best = near[1] if near else None
        if best is None:
            rest.append(ln)
        else:
            best.lines.append(ln)
    return rest


def _join_formula_numbers(boxes: list, W: float) -> None:
    """식 번호만 든 수식 영역('(4)')을 같은 높이의 왼쪽 수식 영역에 합친다. 레이아웃 모델이 식과 번호를 따로 잡으면
    식에는 번호가 없고 번호는 빈 수식이 되어, 본문의 'Eq. (4)'가 갈 곳을 찾지 못한다."""
    # 쪽 맨 위의 식은 번호가 머리말로 잡히기도 한다: 번호만 든 영역은 종류와 상관없이, 같은 높이 왼쪽에 식이 있으면 그 식의 번호다
    for nb in [b for b in boxes if b.cls not in ("picture", "table") and b.lines and all(_EQNUM_ONLY_RE.match(_line_text(l)) for l in b.lines)]:
        h = max(nb.bbox[3] - nb.bbox[1], 0.1)
        best = None
        for bx in boxes:
            if bx is nb or bx.cls != "formula" or not bx.lines or bx.bbox[0] >= nb.bbox[0]:
                continue
            vov = min(nb.bbox[3], bx.bbox[3]) - max(nb.bbox[1], bx.bbox[1])
            gap = nb.bbox[0] - bx.bbox[2]
            if vov < 0.5 * min(h, bx.bbox[3] - bx.bbox[1]) or (best is not None and gap >= best[0]):
                continue
            # 식과 번호 사이에 다른 글 영역이 끼어 있으면(두 단 쪽에서 옆 단의 식) 그 식의 번호가 아니다
            between = [
                o for o in boxes
                if o is not bx and o is not nb and o.lines and o.bbox[0] >= bx.bbox[2] - 2 and o.bbox[2] <= nb.bbox[0] + 2
                and min(nb.bbox[3], o.bbox[3]) - max(nb.bbox[1], o.bbox[1]) > 0
            ]
            if not between:
                best = (gap, bx)
        if best is None:
            # 식이 글 영역의 한 줄로 잡힌 경우: 같은 높이의 줄이 있는 글 영역에 번호를 넣는다(그 행이 번호 붙은 식으로 떼어진다)
            for bx in boxes:
                if bx.cls != "text" or bx.bbox[0] >= nb.bbox[0] or nb.bbox[0] - bx.bbox[2] > 0.5 * W:
                    continue
                rows = [l for l in bx.lines if min(nb.bbox[3], l.bbox[3]) - max(nb.bbox[1], l.bbox[1]) >= 0.5 * min(h, l.bbox[3] - l.bbox[1]) and l.bbox[2] <= nb.bbox[0]]
                # 그 줄이 번호를 붙였을 때 번호 붙은 식 행이 될 때만(보통 글 줄 옆의 번호는 아니다)
                if rows and _display_row(rows + nb.lines, nb.bbox[2])[0] and (best is None or nb.bbox[0] - bx.bbox[2] < best[0]):
                    best = (nb.bbox[0] - bx.bbox[2], bx)
        if best is None:
            continue
        bx = best[1]
        bx.lines += nb.lines
        bx.bbox = _union([bx.bbox, nb.bbox])
        boxes.remove(nb)


def _join_row_tails(boxes: list) -> None:
    """한 줄이 두 영역으로 갈려 잡힌 것을 잇는다: 한 줄짜리 글 영역이 왼쪽 글 영역의 어느 줄과 같은 높이에서 바로 이어지면
    (사이가 글자 크기의 0.6배 안, 단 사이 간격보다 좁다) 그 줄의 뒷부분이다. 따로 두면 뒷부분이 문단 끝에 가서 붙는다."""
    for tail in [b for b in boxes if b.cls == "text" and len(b.lines) == 1]:
        ln = tail.lines[0]
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        fs = max((sp.size for sp in ln.spans), default=10.0)
        for bx in boxes:
            if bx is tail or bx.cls != "text" or len(bx.lines) < 2:
                continue
            head = [
                l for l in bx.lines
                if min(ln.bbox[3], l.bbox[3]) - max(ln.bbox[1], l.bbox[1]) >= 0.7 * min(h, l.bbox[3] - l.bbox[1])
                and l.bbox[0] < ln.bbox[0] and -1.5 * fs <= ln.bbox[0] - l.bbox[2] <= 0.6 * fs
            ]
            if head:
                bx.lines.append(ln)
                bx.bbox = _union([bx.bbox, ln.bbox])
                boxes.remove(tail)
                break


def _page_gutter(pr) -> Optional[tuple]:
    """두 단 쪽의 단 사이 빈 띠 (왼쪽 단 오른쪽 끝, 오른쪽 단 왼쪽 끝): 한 단짜리 글 영역(세 줄 이상)들에서 구한다. 없으면 None"""
    mid = pr.width / 2
    lefts, rights = [], []
    for b in pr.boxes:
        if b.cls in ("text", "list-item") and len(b.lines) >= 3 and b.bbox[2] - b.bbox[0] < 0.55 * pr.width:
            if b.bbox[2] <= mid + 0.03 * pr.width and b.bbox[0] + b.bbox[2] < 2 * mid:
                lefts.append(b.bbox[2])
            elif b.bbox[0] >= mid - 0.03 * pr.width and b.bbox[0] + b.bbox[2] > 2 * mid:
                rights.append(b.bbox[0])
    if not lefts or not rights:
        return None
    g0, g1 = statistics.median(lefts), statistics.median(rights)
    return (g0, g1) if g1 - g0 >= 4 else None


def _gutters(pages: list) -> tuple[list, list]:
    """쪽마다의 단 사이 빈 띠(없으면 None)와, 여러 쪽에서 흔한 빈 띠들(많은 차례): 빈 띠가 없는 쪽은 흔한 것을 쓴다"""
    own = [_page_gutter(pr) for pr in pages]
    seen = collections.Counter((round(g[0]), round(g[1])) for g in own if g)
    return own, [g for g, _n in seen.most_common()]


def _split_cross_column(pages: list) -> None:
    """두 단 논문에서 두 단에 걸쳐 잡힌 영역(왼쪽 단의 식 + 오른쪽 단의 문단)을 단별로 나눈다. 그대로 두면 같은 높이의
    왼쪽 식 줄과 오른쪽 글 줄이 한 행으로 섞이고, 문단이 수식 그림 속에 영어로 남는다.
    단 사이 빈 띠는 그 쪽의 한 단짜리 글 영역들에서 구하고, 그 쪽에 없으면 같은 문서의 다른 쪽 것을 쓴다(홀·짝수 쪽은 여백이 다를 수 있다).
    영역의 모든 줄이 빈 띠의 왼쪽 아니면 오른쪽에 온전히 있고, 어느 한쪽에 문장 줄이 있을 때만 나눈다
    (두 단에 걸친 줄이 하나라도 있거나 쪽 폭 전체를 쓰는 식이면 그대로)."""
    own, common = _gutters(pages)
    if not common:
        return
    for pr, mine in zip(pages, own):
        W = pr.width
        out: list = []
        new: list = []
        changed = False
        for bx in pr.boxes:
            parts = None
            if bx.cls not in ("picture", "table", "page-header", "page-footer") and len(bx.raw) >= 2:
                for g0, g1 in ([mine] if mine else common):
                    if not (bx.bbox[0] < g0 - 0.1 * W and bx.bbox[2] > g1 + 0.1 * W):
                        continue
                    left = [ln for ln in bx.raw if ln.bbox[2] <= g0 + 2]
                    right = [ln for ln in bx.raw if ln.bbox[0] >= g1 - 2]
                    # 문장 줄이 없어도 양쪽에 저마다 식 번호가 있으면 두 단의 서로 다른 식이다(왼쪽 식 (28)과 오른쪽 식 (34)가 한 수식 영역으로
                    # 잡혀 오른쪽 식 위아래의 문장 조각이 한 문단으로 이어지고 번역이 줄 수대로 문장 가운데서 잘리던 것)
                    # (한쪽 식의 나머지 줄이 같은 단 바로 아래의 다른 수식 영역으로 잡혔으면 그 영역의 번호까지 본다)
                    def numbered(part):
                        u = _union([ln.bbox for ln in part])
                        near = [o for o in pr.boxes if o is not bx and o.cls == "formula" and o.raw
                                and (o.bbox[2] <= g0 + 2 or o.bbox[0] >= g1 - 2) == (u[2] <= g0 + 2 or u[0] >= g1 - 2)
                                and min(o.bbox[2], u[2]) > max(o.bbox[0], u[0]) and -2 <= o.bbox[1] - u[3] <= 12]
                        return any(EQNUM_LINE_RE.match(" ".join(sp.text for sp in ln.spans).strip()) for ln in part + [l for o in near for l in o.raw])
                    if left and right and len(left) + len(right) == len(bx.raw) and (
                        any(_row_prose_stats([ln])[1] >= 3 for ln in bx.raw) or (bx.cls == "formula" and numbered(left) and numbered(right))
                    ):
                        parts = (left, right)
                        break
            if parts is None:
                out.append(bx)
                continue
            for part in parts:
                nb = Box(page=bx.page, bbox=_union([ln.bbox for ln in part]), cls=bx.cls, level=bx.level, raw=part)
                nb.lines = _arrange(part)
                out.append(nb)
                new.append(nb)
            changed = True
        if changed:
            # 나눈 조각은 제 단 안에서 높이 차례 자리로(모델은 넓은 영역의 자리에 두었다: 오른쪽 단의 식이 그 위 문단보다 앞에 오면
            # 식 위아래의 문장 조각이 한 문단으로 이어진다)
            for nb in new:
                cy = (nb.bbox[1] + nb.bbox[3]) / 2
                same = [o for o in out if o is not nb and o.cls not in ("page-header", "page-footer")
                        and min(o.bbox[2], nb.bbox[2]) - max(o.bbox[0], nb.bbox[0]) > 0.5 * min(o.bbox[2] - o.bbox[0], nb.bbox[2] - nb.bbox[0])
                        and o.bbox[2] - o.bbox[0] < 0.6 * W]
                below = [o for o in same if (o.bbox[1] + o.bbox[3]) / 2 > cy]
                if below:
                    out.remove(nb)
                    out.insert(min(out.index(o) for o in below), nb)
            _fix_column_order(out, W)
            pr.boxes = out


def _fix_column_order(boxes: list, W: float) -> None:
    """두 단 쪽의 읽기 순서 바로잡기: 레이아웃 모델이 왼쪽 단의 아래쪽 영역을 오른쪽 단 뒤로 보내는 일이 있다
    (왼쪽 단 맨 아래에서 시작한 문단이 오른쪽 단 위로 이어지지 못하고, 절 순서도 뒤바뀐다).

    세 가지 차례를 견준다. (가) 모델이 준 차례, (나) 두 단에 걸친 '글'(한 단짜리 제목·초록 등)이 가르는 띠마다 왼쪽 단 → 오른쪽 단
    (두 단에 걸친 그림·표·알고리즘 상자는 띠를 가르지 않는다: 글은 그 위아래로 왼쪽 단을 다 읽고 오른쪽 단으로 간다),
    (다) 두 단에 걸친 모든 영역이 가르는 띠마다 왼쪽 → 오른쪽.
    이어지는 본문 영역 사이의 이음매를 본다: 끝나지 않은 문장 뒤에 소문자로 시작하는 글이 오면 잘 이어진 것(+1),
    끝나지 않은 문장 뒤에 소제목·대문자 시작이 오거나 끝난 문장 뒤에 소문자 시작이 오면 끊긴 것(−1).
    점수가 가장 높은 차례를 쓰고, 같으면 (나), (다), (가) 순이다. 단 안의 차례와 넓은 영역·머리말의 자리는 모델이 준 그대로 둔다."""
    mid = W / 2
    TEXT = ("text", "list-item", "orphan", "section-header", "title")

    def side(bx: Box) -> str:
        if bx.cls in ("page-header", "page-footer"):
            return ""
        x0, _y0, x1, _y1 = bx.bbox
        if x0 <= mid - 0.15 * W and x1 >= mid + 0.15 * W:
            return "W"
        if x1 - x0 < 0.55 * W and x1 <= mid + 0.03 * W and x0 + x1 < 2 * mid:
            return "L"
        if x1 - x0 < 0.55 * W and x0 >= mid - 0.03 * W and x0 + x1 > 2 * mid:
            return "R"
        return ""

    def ends(bx: Box):
        lines = sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
        return _line_text(lines[0]), _line_text(lines[-1])

    def seam(a: Box, b: Box) -> int:
        if "formula" in (a.cls, b.cls):
            return 0
        done = a.cls in ("section-header", "title") or bool(TERMINAL_RE.search(ends(a)[1]))
        head = b.cls in ("section-header", "title")
        lower = not head and bool(re.match(r"[a-z(,;]", ends(b)[0]))
        if done:
            return -1 if lower else 0  # 끝난 문장 뒤의 새 문장·소제목은 어느 차례에서나 있을 수 있어 증거가 아니다
        # 한글은 대소문자가 없다: 끝나지 않은 문장 뒤 한글로 시작하는 글은 이어짐('… 조건수는 K = 13' | '까지 8.9로 유지되다가 …')
        return 1 if lower or (not head and re.match(r"[가-힣]", ends(b)[0])) else -1

    def score(order: list) -> int:
        flow = [bx for bx in order if bx.lines and (bx.cls in TEXT or bx.cls == "formula") and side(bx)]
        return sum(seam(x, y) for x, y in zip(flow, flow[1:]))

    sides = [side(b) for b in boxes]
    # 오른쪽 단 글의 왼쪽 끝을 넘어 들어간 '왼쪽' 영역은 두 단에 걸친 것이다: 쪽 아래 넓은 표(TABLE IV와 Step 줄들)의 이름표·첫 줄이
    # 짧아 왼쪽 단으로 보이면, 오른쪽 단 맨 위 글(앞 쪽에서 이어지는 문장)이 표 줄들 사이로 끼어 앞 문장과 잇지 못한다
    rx0 = min((b.bbox[0] for b, sd in zip(boxes, sides) if sd == "R" and b.cls in TEXT and len(b.lines) >= 3), default=None)
    if rx0 is not None:
        sides = ["W" if sd == "L" and b.bbox[2] > rx0 + 2 else sd for b, sd in zip(boxes, sides)]

    def arrange(cut_boxes: list) -> list:
        cuts = sorted((b.bbox[1] + b.bbox[3]) / 2 for b in cut_boxes)
        out = list(boxes)
        bands: dict = collections.defaultdict(list)
        for i, (b, sd) in enumerate(zip(boxes, sides)):
            if sd in ("L", "R"):
                y = (b.bbox[1] + b.bbox[3]) / 2
                bands[sum(1 for c in cuts if c < y)].append(i)
        for idxs in bands.values():
            left = [i for i in idxs if sides[i] == "L"]
            right = [i for i in idxs if sides[i] == "R"]
            # 두 단 글이 실제로 있는 띠만(양쪽에 글 줄이 세 줄 이상)
            if min(sum(len(boxes[i].lines) for i in left), sum(len(boxes[i].lines) for i in right)) < 3 or max(left) < min(right):
                continue
            for slot, i in zip(idxs, left + right):
                out[slot] = boxes[i]
        return out

    wide = [b for b, sd in zip(boxes, sides) if sd == "W"]
    by_text = arrange([b for b in wide if b.cls in TEXT and b.lines])
    by_all = arrange(wide)
    best = max((by_text, by_all, list(boxes)), key=score)  # 점수가 같으면 앞의 것
    boxes[:] = best
