"""식 상자 고치기: 글과 식이 섞인 상자 가르기, 글 줄 속 절댓값 세로줄 넣기."""

from __future__ import annotations

import re

from .common import Box, PageRaw, Span, _line_main, _line_size, _line_text, _union
from .patterns import EQNUM_LINE_RE, _EQNUM_ONLY_RE
from .prose_rows import _RELATIONS, _display_row, _pure_words, _row_prose_stats, _rows_of


def _split_formula_prose(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 수식과 그 앞뒤의 설명 문장을 한 '수식' 상자로 묶은 경우, 문장 행을 글 상자로 떼어 낸다.
    (예: 식 (17) 아래 'where i = 1, …, and ν is the transformed frequency axis …' 몇 줄이 수식으로 잡혀 번역되지 않던 문제)

    문장 행: 기능어(the, and, where…)와 보통 낱말이 충분하고, 글자의 상당 부분이 낱말이며, 단의 왼쪽 끝에서 시작한다
    (가운데에 놓인 수식 행과 구별). 잘못 떼면 수식이 번역 글자로 덮이므로 기준을 보수적으로 잡는다."""
    for pr in pages:
        texts = [b for b in pr.boxes if b.cls in ("text", "list-item") and b.lines]
        out: list[Box] = []
        for bx in pr.boxes:
            if bx.cls != "formula" or not bx.lines:
                out.append(bx)
                continue
            rows = _rows_of(bx.lines)
            stats = [_row_prose_stats(r) for r in rows]
            if len(rows) == 1:
                # 한 줄 전체가 문장(각주, 수식이 든 목록 항목)인데 수식으로 잡힌 것: 기능어와 낱말이 넉넉하면 글이다
                stop, words, pchars, nonsp = stats[0]
                if (stop >= 2 and words >= 6 and pchars >= 0.5 * max(nonsp, 1)) or _pure_words(rows[0]):
                    bx.cls = "text"
                out.append(bx)
                continue
            cand = [st[0] >= 1 and st[1] >= 3 and st[2] >= 0.35 * max(st[3], 1) for st in stats]
            # 'Where'로 시작하는 설명 행(낱말 사이 빈칸이 없어 'WhereY(1+2)OL=…istheinterface'로 뽑혀 낱말 수가 모자란 것)
            where = [st[0] >= 2 and bool(re.match(r"^\s*[Ww]here(?![a-z])", " ".join(_line_text(l) for l in r))) for st, r in zip(stats, rows)]
            if not any(cand) and not any(where) and not any(_pure_words(r) for r in rows):
                out.append(bx)
                continue
            # 단의 왼쪽 끝: 이 상자와 가로로 크게 겹치는 글 상자들의 왼쪽 끝(가운데값). 없으면 상자 왼쪽 끝.
            ov = [t.bbox[0] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
            col_left = sorted(ov)[len(ov) // 2] if ov else bx.bbox[0]
            prose = [False] * len(rows)
            i = 0
            while i < len(rows):
                if not cand[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < len(rows) and cand[j + 1]:
                    j += 1
                stop = sum(stats[k][0] for k in range(i, j + 1))
                words = sum(stats[k][1] for k in range(i, j + 1))
                frac = sum(stats[k][2] for k in range(i, j + 1)) / max(1, sum(stats[k][3] for k in range(i, j + 1)))
                left = 0
                for k in range(i, j + 1):
                    fs = max((sp.size for l in rows[k] for sp in l.spans), default=10.0)
                    if min(l.bbox[0] for l in rows[k]) - col_left <= max(2.5 * fs, 12.0):
                        left += 1
                if ((stop >= 2 and words >= 5 and frac >= 0.5) or (stop >= 1 and words >= 5 and frac >= 0.75)) and 2 * left >= j - i + 1:
                    for k in range(i, j + 1):
                        prose[k] = True
                i = j + 1
            # 단 왼쪽 끝에서 시작하는 'Where' 설명 행도 글이다
            for k, r in enumerate(rows):
                fs = max((sp.size for l in r for sp in l.spans), default=10.0)
                if not prose[k] and where[k] and min(l.bbox[0] for l in r) - col_left <= max(2.5 * fs, 12.0):
                    prose[k] = True
            # 식과 식 사이의 'and', 'where:'처럼 낱말뿐인 행은 문장 행이 따로 없어도 글이다(떼지 않으면 수식 그림 속에 영어로 남는다)
            prose = [f or _pure_words(r) for f, r in zip(prose, rows)]
            if not any(prose):
                out.append(bx)
                continue
            # 문단의 짧은 마지막 줄('derived as', 'H′, and H′ as'): 문장 행 바로 아래에 같은 줄 간격으로 이어지고 단 왼쪽 끝에서
            # 시작하는 행은 낱말이 적어도 그 문단의 줄이다(번호 붙은 식 행은 아니다). 떼지 않으면 그 줄만 수식 그림 속에 영어로 남는다
            rights = [t.bbox[2] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
            col_right = max(bx.bbox[2], sorted(rights)[len(rights) // 2] if rights else bx.bbox[2])
            base = [_line_main([sp for l in r for sp in l.spans]) for r in rows]
            for k in range(1, len(rows)):
                # (낱말 없는 짧은 줄도, 윗줄 문장이 끝나지 않았으면 그 문장의 끝이다: '… the inverse of the mass matrix' 다음 줄의 'M'. 기호뿐인 '∫ ∮ ∮'은 아니다)
                tail = stats[k][3] <= 3 and bool(re.search(r"[A-Za-z0-9]", "".join(sp.text for l in rows[k] for sp in l.spans))) and not re.search(r"[.:;!?]\s*$", "".join(sp.text for l in rows[k - 1] for sp in l.spans))
                if prose[k] or not prose[k - 1] or (stats[k][0] < 1 and stats[k][1] < 2 and not tail):
                    continue
                size = base[k - 1][0]
                pitch = base[k][1] - base[k - 1][1]
                usual = base[k - 1][1] - base[k - 2][1] if k >= 2 and prose[k - 2] else 1.45 * size
                if (
                    abs(base[k][0] - size) <= 0.05 * size
                    and 0 < pitch <= 1.25 * usual
                    and min(l.bbox[0] for l in rows[k]) - col_left <= 0.5 * size
                    and not _display_row(rows[k], col_right)[0]
                ):
                    prose[k] = True
            # 연속한 같은 종류의 행끼리 상자로(줄 순서는 원래 상자의 읽기 순서를 그대로 따른다)
            row_of = {id(l): k for k, r in enumerate(rows) for l in r}
            groups: list[tuple[bool, set]] = []
            for k in range(len(rows)):
                if groups and groups[-1][0] == prose[k]:
                    groups[-1][1].add(k)
                else:
                    groups.append((prose[k], {k}))
            for f, ks in groups:
                lines = [l for l in bx.lines if row_of.get(id(l)) in ks]
                if not lines:
                    continue
                nb = Box(page=bx.page, bbox=_union([l.bbox for l in lines]), cls="text" if f else "formula", lines=lines)
                if not f:
                    nb.table_md = bx.table_md
                out.append(nb)
        pr.boxes = out


def _split_text_display_math(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 번호 붙은 식(본문 사이에 따로 놓인 식 '… (13)')을 본문 상자로 잡거나 앞뒤 문단과 한 상자로 묶은 경우,
    식 행을 수식 상자로 떼어 낸다. 떼어 내지 않으면 식이 번역 문단 속 글자 사이에 끼어 작은 그림으로 들어간다.

    식 행: 행의 오른쪽 끝(단의 오른쪽 끝 근처)에 크게 떨어진 식 번호가 있고 나머지가 거의 수식인 행.
    그 바로 위아래에 붙은, 낱말 없이 수식만 있는 행(여러 줄 식)도 함께 뗀다. 상자 전체가 수식 행뿐이면 상자를 수식으로."""
    for pr in pages:
        texts = [b for b in pr.boxes if b.cls in ("text", "list-item") and b.lines]
        out: list[Box] = []
        pending: list[Box] = []  # 그림 영역에서 뗀 식: 읽는 순서에서 같은 단의 그 아래 첫 상자 앞에 넣는다
        for bx in pr.boxes:
            if bx.cls in ("picture", "table") and 0 < len(bx.lines) <= 120:
                # 그림·표로 잡힌 번호 붙은 식: 모든 행이 번호 붙은 식 행이거나 수식만 있는 행이면 수식이다(표는 번호 행이 둘 이상,
                # 한 행뿐인 표는 그 행이 번호 붙은 식 행이면: 'JY = M(…). (36)'이 표로 잡혀 'equation (36)' 링크가 안 되던 것)
                rows = _rows_of(bx.lines)
                info = [_display_row(r, bx.bbox[2]) for r in rows]
                stats = list(map(_row_prose_stats, rows))
                wordless = [st[0] == 0 and st[1] == 0 for st in stats]
                numbered = sum(n for n, _m in info)
                if len(bx.lines) <= 40 and numbered >= (2 if bx.cls == "table" and len(rows) > 1 else 1) and all(n or m or w for (n, m), w in zip(info, wordless)):
                    bx.cls = "formula"
                    bx.table_md = ""
                elif bx.cls == "table" and numbered >= 1 and sum(1 for st in stats if st[0] >= 2 and st[1] >= 5) >= 3:
                    # 식 번호 '(37)'과 'where: p is a vector of …' 같은 문장이 든 표는 본문이다(번역에서 통째로 빠지던 것)
                    bx.cls = "text"
                    bx.table_md = ""
                elif bx.cls == "picture" and (numbered or any(_EQNUM_ONLY_RE.match(" ".join(_line_text(l) for l in r)) for r in rows)):
                    # 그림 영역이 그 위·아래의 번호 붙은 식까지 넓게 잡힌 쪽(SIX BOUNDARY … 7·8·11쪽 식 (2.8)·(2.13)·(3.5)이 그림 글자로 묻혀
                    # 번역·대조 보기에서 빠지던 것): 번호 붙은 식 행과 위아래로 붙은 수식 행(등호가 있고 낱말이 둘 이하인 행도)을 수식 상자로 떼고,
                    # 식이 그림의 위나 아래 끝이면 그림 영역도 그 앞까지 줄인다
                    top = lambda k: min(l.bbox[1] for l in rows[k])  # noqa: E731
                    bot = lambda k: max(l.bbox[3] for l in rows[k])  # noqa: E731
                    rel = lambda k: any(c in _RELATIONS for l in rows[k] for sp in l.spans for c in sp.text)  # noqa: E731
                    mathrow = lambda k: info[k][1] or (rel(k) and stats[k][1] <= 2)  # noqa: E731
                    # 두 줄 식 사이에 번호만 따로 한 행으로 뽑힌 것('(2.13)'): 그림 오른쪽 끝에 있고 바로 위나 아래 행이 수식 행이면 번호 붙은 식
                    fs0 = max((sp.size for ln in bx.lines for sp in ln.spans), default=10.0)
                    eq = [
                        n or (
                            bool(_EQNUM_ONLY_RE.match(" ".join(_line_text(l) for l in rows[k])))
                            and max(l.bbox[2] for l in rows[k]) >= bx.bbox[2] - 2.5 * fs0
                            and ((k > 0 and mathrow(k - 1) and top(k) - bot(k - 1) <= fs0) or (k + 1 < len(rows) and mathrow(k + 1) and top(k + 1) - bot(k) <= fs0))
                        )
                        for k, (n, _m) in enumerate(info)
                    ]
                    fs = max((sp.size for k, r in enumerate(rows) if eq[k] for ln in r for sp in ln.spans), default=10.0)
                    changed = True
                    while changed:
                        changed = False
                        for k in range(len(rows)):
                            if not eq[k] and mathrow(k) and (
                                (k > 0 and eq[k - 1] and top(k) - bot(k - 1) <= 1.0 * fs) or (k + 1 < len(rows) and eq[k + 1] and top(k + 1) - bot(k) <= 1.0 * fs)
                            ):
                                eq[k] = changed = True
                    keep = [k for k in range(len(rows)) if not eq[k]]
                    if keep and any(eq):  # 번호 모양 행이 있어도 뗄 식이 없으면 그림 그대로(교재 장 PDF가 빈 forms로 멈추던 것)
                        groups: list[list[int]] = []
                        for k in range(len(rows)):
                            if eq[k]:
                                if groups and groups[-1][-1] == k - 1:
                                    groups[-1].append(k)
                                else:
                                    groups.append([k])
                        forms = [Box(page=bx.page, bbox=_union([l.bbox for k in g for l in rows[k]]), cls="formula", lines=[l for k in g for l in rows[k]]) for g in groups]
                        bx.lines = [l for k in keep for l in rows[k]]
                        kt, kb = min(top(k) for k in keep), max(bot(k) for k in keep)
                        x0, y0, x1, y1 = bx.bbox
                        if all(f.bbox[1] >= kb for f in forms):
                            bx.bbox = (x0, y0, x1, max(kb, min(y1, min(f.bbox[1] for f in forms) - 1)))
                        elif all(f.bbox[3] <= kt for f in forms):
                            bx.bbox = (x0, min(kt, max(y0, max(f.bbox[3] for f in forms) + 1)), x1, y1)
                        out.append(bx)
                        pending.extend(forms)
                        continue
                if bx.cls != "text":
                    out.append(bx)
                    continue
            if bx.cls != "text" or not bx.lines:
                out.append(bx)
                continue
            rows = _rows_of(bx.lines)
            ov = [t.bbox[2] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
            col_right = max(bx.bbox[2], sorted(ov)[len(ov) // 2] if ov else bx.bbox[2])
            info = [_display_row(r, col_right) for r in rows]
            eq = [n for n, _m in info]
            fs = max((sp.size for ln in bx.lines for sp in ln.spans), default=10.0)
            top = lambda k: min(l.bbox[1] for l in rows[k])  # noqa: E731
            bot = lambda k: max(l.bbox[3] for l in rows[k])  # noqa: E731
            # 번호 없이 따로 놓인 식: 낱말 없이 수식만 있고 등호가 든 행이 위아래 문장 줄과 줄 간격보다 눈에 띄게 떨어져 있다
            for k in range(len(rows)):
                if len(rows) > 1 and not eq[k] and info[k][1] and any(c in _RELATIONS for l in rows[k] for sp in l.spans for c in sp.text):
                    gaps = ([top(k) - bot(k - 1)] if k else []) + ([top(k + 1) - bot(k)] if k + 1 < len(rows) else [])
                    eq[k] = min(gaps) >= 0.6 * fs
            if not any(eq):
                # 번호 없이 따로 놓인 한 줄 식('E(t, x, y) = Ae^{iωf_L(t,x,y)},')이 제 상자로 잡힌 경우: 단의 왼쪽보다 들여 쓰고 폭이 좁으며,
                # 기능어 없이(낱말 하나까지) 등호·부등호가 있다. 본문으로 두면 다음 문단에 붙어 식이 글자 사이에 작게 들어간다
                lefts = [t.bbox[0] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
                col_left = min(bx.bbox[0], sorted(lefts)[len(lefts) // 2] if lefts else bx.bbox[0])
                stop, words, _pc, _ns = _row_prose_stats(rows[0])
                lone = (len(rows) == 1 and stop == 0 and words <= 1 and bx.bbox[0] >= col_left + 1.5 * fs
                        and bx.bbox[2] - bx.bbox[0] <= 0.6 * (col_right - col_left) and any(c in _RELATIONS for l in rows[0] for sp in l.spans for c in sp.text))
                if (all(mo for _n, mo in info) and len(rows) <= 6) or lone:
                    bx.cls = "formula"
                out.append(bx)
                continue
            # 번호 붙은 식 행 위아래로 붙어 있는 수식만 있는 행(여러 줄 식)
            changed = True
            while changed:
                changed = False
                for k in range(len(rows)):
                    if eq[k]:
                        continue
                    if not info[k][1]:
                        continue
                    near = (k > 0 and eq[k - 1] and top(k) - bot(k - 1) <= 1.0 * fs) or (k + 1 < len(rows) and eq[k + 1] and top(k + 1) - bot(k) <= 1.0 * fs)
                    if near:
                        eq[k] = True
                        changed = True
            row_of = {id(l): k for k, r in enumerate(rows) for l in r}
            groups: list[tuple[bool, set]] = []
            for k in range(len(rows)):
                if groups and groups[-1][0] == eq[k]:
                    groups[-1][1].add(k)
                else:
                    groups.append((eq[k], {k}))
            for f, ks in groups:
                lines = [l for l in bx.lines if row_of.get(id(l)) in ks]
                if not lines:
                    continue
                out.append(Box(page=bx.page, bbox=_union([l.bbox for l in lines]), cls="formula" if f else "text", lines=lines))
        for f in pending:
            col = [j for j, o in enumerate(out) if min(o.bbox[2], f.bbox[2]) > max(o.bbox[0], f.bbox[0]) and o.cls not in ("page-header", "page-footer")]
            below = [j for j in col if out[j].bbox[1] >= f.bbox[1] - 1]
            out.insert(below[0] if below else (col[-1] + 1 if col else len(out)), f)
        pr.boxes = out


def _split_formula_at_text(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 위아래 두 식과 그 사이의 글 한 줄을 한 '수식' 영역으로 크게 잡고, 그 글 줄만 따로 글 상자로 잡은 경우
    (식 (9) … 'Introducing the vector notations' … 식 (10)(11)), 수식 상자를 그 글 상자의 위와 아래로 나눈다.
    나누지 않으면 글 상자가 수식 상자 안에 들어가 읽는 순서에서 식이 글 사이에 오지 않고, 식 앞뒤의 문장 조각이 한 문단으로
    이어져 번역이 한쪽에 몰렸다."""
    for pr in pages:
        texts = [b for b in pr.boxes if b.cls in ("text", "list-item") and b.lines]
        out: list[Box] = []
        moves: list[tuple] = []
        used: set = set()
        for bx in pr.boxes:
            parts = [bx]
            between: list = []
            if bx.cls == "formula" and len(bx.lines) >= 2:
                inner = sorted(
                    (t for t in texts if bx.bbox[1] < t.bbox[1] and t.bbox[3] < bx.bbox[3]
                     and min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.3 * (t.bbox[2] - t.bbox[0])),
                    key=lambda t: t.bbox[1],
                )
                for t in inner:
                    if id(t) in used:
                        continue
                    last = parts[-1]
                    cy = lambda l: (l.bbox[1] + l.bbox[3]) / 2  # noqa: E731
                    up = [l for l in last.lines if cy(l) < t.bbox[1]]
                    down = [l for l in last.lines if cy(l) > t.bbox[3]]
                    # 글 줄과 같은 높이에 걸친 수식 줄이 있으면(식 번호, 글 줄 옆의 식) 나누지 않는다
                    if not up or not down or len(up) + len(down) != len(last.lines):
                        continue
                    parts[-1:] = [Box(page=bx.page, bbox=_union([l.bbox for l in ls]), cls="formula", lines=ls) for ls in (up, down)]
                    between.append(t)
                    used.add(id(t))
            out.extend(parts)
            if between:
                moves.append((parts, between))
        # 읽는 순서: 윗식 → 글 줄 → 아랫식 → 글 줄 → …
        for parts, between in moves:
            for x in parts[1:] + between:
                out.remove(x)
            seq = [x for pair in zip(between, parts[1:]) for x in pair]
            i = out.index(parts[0])
            out[i + 1 : i + 1] = seq
        pr.boxes = out


def _header_formulas(pages: list[PageRaw]) -> None:
    """머리말로 잡힌 본문 속 식을 수식으로 되돌린다(Acoustic response variability … 6쪽: 쪽 위쪽 가운데 식 'NR [dB] = excitation
    level [dB] − response level [dB] (1)'이 머리말이라 번역·대조 보기에서 빠지고, 문단이 'defined as'에서 다음 문단으로 넘어갔다).
    같은 쪽의 다른 머리말보다 아래, 본문 글 영역 아래에 있고 식 번호 '(n)'으로 끝나거나 '='가 있을 때만. 읽기 순서는 바로 위 글 영역 다음."""
    for pr in pages:
        for bx in list(pr.boxes):
            if bx.cls != "page-header" or not bx.lines:
                continue
            t = " ".join(_line_text(ln) for ln in bx.lines).strip()
            if not (EQNUM_LINE_RE.search(t) or "=" in t):
                continue
            heads = [o for o in pr.boxes if o is not bx and o.cls == "page-header" and o.bbox[3] <= bx.bbox[1]]
            prev = [o for o in pr.boxes if o.cls in ("text", "list-item") and o.bbox[3] <= bx.bbox[1] + 2 and min(o.bbox[2], bx.bbox[2]) > max(o.bbox[0], bx.bbox[0])]
            if not heads or not prev:
                continue
            bx.cls = "formula"
            pr.boxes.remove(bx)
            p = max(prev, key=lambda o: o.bbox[3])
            pr.boxes.insert(pr.boxes.index(p) + 1, bx)


def _insert_rule_bars(pages: list[PageRaw]) -> None:
    """글 속 절댓값·노름의 세로줄을 선으로 그린 PDF(MathType: '∑ₙ |v_O,n|²'의 '|'가 글자가 아니라 짧은 세로선)에서, 글 줄 안
    조각 사이에 짝으로 놓인 줄 높이만 한 세로선을 '|' 글자로 넣는다. 넣지 않으면 번역에 'v_O,n ²'만 남아 세로줄이 사라졌다.
    짝(80pt 안에 둘)이고 조각과 조각 사이(또는 줄 끝)에 있을 때만: 표의 칸 선은 글 상자가 아니라 표에 들어 있어 보지 않는다."""
    for pr in pages:
        vbars = [d for d in pr.drawings if d[2] - d[0] < 0.8 and d[3] - d[1] > 3]
        if not vbars:
            continue
        for bx in pr.boxes:
            if bx.cls not in ("text", "list-item"):
                continue
            for ln in bx.lines:
                spans = [sp for sp in ln.spans if sp.text.strip()]
                if len(spans) < 2:
                    continue
                size = _line_size(ln) or max(sp.size for sp in spans)  # 본문 글자 크기(큰 ∑ 하나에 끌리지 않게)
                h = ln.bbox[3] - ln.bbox[1]
                xs = sorted(
                    (d[0] + d[2]) / 2
                    for d in vbars
                    if ln.bbox[0] < d[0] < ln.bbox[2] and 0.6 * min(h, 1.6 * size) <= d[3] - d[1] <= 2.2 * size
                    and min(d[3], ln.bbox[3]) - max(d[1], ln.bbox[1]) >= 0.6 * (d[3] - d[1])
                )
                xs = [x for i, x in enumerate(xs) if (i and x - xs[i - 1] < 80) or (i + 1 < len(xs) and xs[i + 1] - x < 80)]
                if len(xs) < 2 or len(xs) % 2:
                    continue
                gaps = []
                for x in xs:
                    k = next((i for i in range(len(ln.spans) + 1) if (i == 0 or ln.spans[i - 1].bbox[2] <= x + 0.6) and (i == len(ln.spans) or ln.spans[i].bbox[0] >= x - 0.6)), None)
                    if k is None:
                        break
                    gaps.append((k, x))
                if len(gaps) != len(xs):
                    continue
                for k, x in reversed(gaps):
                    ref = ln.spans[min(k, len(ln.spans) - 1)]
                    base = max(spans, key=lambda s: (abs(s.size - size) < 0.5, len(s.text))).origin[1]
                    ln.spans.insert(k, Span(text="|", font=ref.font, size=size, flags=0, bbox=(x - 0.4, base - 0.75 * size, x + 0.4, base + 0.25 * size), origin=(x - 0.4, base), chars=((x - 0.4, x + 0.4),), color=ref.color))
