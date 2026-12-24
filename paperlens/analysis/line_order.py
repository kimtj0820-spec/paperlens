"""뽑은 줄 조각을 읽는 차례로 늘어놓고 붙이기(_arrange): 첨자, 큰 괄호, 악센트, 분수."""

from __future__ import annotations

import collections
import re
from typing import Optional

from .common import BRACKET_MARKS, Line, Span, _ACCENT_SOLO, _line_main, _line_size, _line_text, _union


def _merge_script_lines(lines: list) -> list:
    """작은 글씨의 위/아래 첨자가 따로 떨어진 '줄'로 추출된 경우(ℝ^N의 N, x⁽¹⁾의 (1) 등) 같은 높이의
    본문 줄에 붙인다. 붙이지 않으면 첨자가 줄 맨 앞이나 뒤로 가서 읽기 순서가 깨진다."""
    if len(lines) < 2:
        return lines
    sizes = {id(ln): _line_size(ln) for ln in lines}
    # 문단 첫 글자를 크게 쓴 줄(드롭 캡, SAE 논문의 42.9pt 'I')은 본문 줄로 보지 않는다. 기준으로 삼으면
    # 옆의 본문 줄(10pt) 서너 개가 모두 첨자로 붙어 낱말이 뒤섞인다. 상자 왼쪽 끝의 알파벳 1~2자이고 본문의 2배 넘게 클 때만.
    wsz = collections.Counter()
    for ln in lines:
        wsz[sizes[id(ln)]] += len("".join(sp.text for sp in ln.spans).strip())
    body = max(wsz.items(), key=lambda kv: kv[1])[0]
    left = min(ln.bbox[0] for ln in lines)
    caps = set()
    for ln in lines:
        t = "".join(sp.text for sp in ln.spans).strip()
        if t.isalpha() and len(t) <= 2 and sizes[id(ln)] >= 2 * body and ln.bbox[0] <= left + 1:
            caps.add(id(ln))
        # 괄호만 든 조각('( )', 12.6pt)도 기준으로 삼지 않는다: 본문(10pt) 두 줄이 모두 그 첨자로 붙어 낱말이 번갈아 섞였다
        # ('It can be easily shown …' + 'of PDFs that ∫𝒩(f)df = N.' → 'of ItPDFscan bethat …')
        elif t and all(c in BRACKET_MARKS or c in "□" or c.isspace() for c in t) and sizes[id(ln)] > body:
            caps.add(id(ln))
    top = max((v for k, v in sizes.items() if k not in caps), default=0)
    if not top:
        return lines
    mains = [ln for ln in lines if sizes[id(ln)] >= 0.95 * top and id(ln) not in caps]
    main_ids = {id(ln) for ln in mains}
    main_chars = {
        id(m): [xx for sp in m.spans if sp.text.strip() and sp.size >= 0.95 * top for xx in (sp.chars or ((sp.bbox[0], sp.bbox[2]),))]
        for m in mains
    }
    attach: dict[int, list] = collections.defaultdict(list)
    attached: set[int] = set()
    for ln in lines:
        s = sizes[id(ln)]
        if id(ln) in main_ids or not s or s > 0.86 * top:
            continue
        chars = len("".join(sp.text for sp in ln.spans).strip())
        if not chars or chars > 60:
            continue
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        cx = (ln.bbox[0] + ln.bbox[2]) / 2
        pieces = [pc for sp in ln.spans for pc in _split_words(sp) if pc.text.strip()]
        best, best_key = None, None
        for m in mains:
            ov = min(ln.bbox[3], m.bbox[3]) - max(ln.bbox[1], m.bbox[1])
            if ov <= 0.35 * h:
                continue
            # 첨자 조각이 본문 글자 위에 겹쳐 있으면 첨자가 아니라 위아래 다른 줄의 글자다
            bad = 0
            for pc in pieces:
                w = max(pc.bbox[2] - pc.bbox[0], 0.1)
                if any(min(pc.bbox[2], x1) - max(pc.bbox[0], x0) > max(1.2, 0.4 * w) for (x0, x1) in main_chars[id(m)]):
                    bad += 1
            if pieces and bad > 0.3 * len(pieces):
                continue
            inside = m.bbox[0] - 1 <= cx <= m.bbox[2] + 1
            hgap = 0.0 if inside else min(abs(cx - m.bbox[0]), abs(cx - m.bbox[2]))
            key = (0 if inside else 1, hgap, -ov)
            if best_key is None or key < best_key:
                best, best_key = m, key
        if best is not None:
            attach[id(best)].append(ln)
            attached.add(id(ln))
    # 첨자의 첨자(ψ_{α_i}의 i처럼 첨자 아래·위에 더 작게 붙은 글자)는 본문 줄과 거의 겹치지 않아 위에서 붙지 않는다.
    # 이미 붙은(또는 본문 줄 안의) 첨자 글자에 닿아 있으면 그 줄에 붙인다. 그대로 두면 다음 줄로 밀려 엉뚱한 자리에 끼어든다.
    for _ in range(2):
        for ln in lines:
            s = sizes[id(ln)]
            if id(ln) in main_ids or id(ln) in attached or not s or s > 0.86 * top:
                continue
            txt = "".join(sp.text for sp in ln.spans).strip()
            if not txt or len(txt) > 12:
                continue
            h = max(ln.bbox[3] - ln.bbox[1], 0.1)
            best = None
            for m in mains:
                for a in [m] + attach.get(id(m), []):
                    for sp in a.spans:
                        if not sp.text.strip() or sp.size > 0.86 * top:
                            continue
                        ov = min(ln.bbox[3], sp.bbox[3]) - max(ln.bbox[1], sp.bbox[1])
                        gap = max(sp.bbox[0] - ln.bbox[2], ln.bbox[0] - sp.bbox[2], 0.0)
                        if ov > 0.35 * h and gap <= 1.5:
                            best = m
                            break
                    if best is not None:
                        break
                if best is not None:
                    break
            if best is not None:
                attach[id(best)].append(ln)
                attached.add(id(ln))
    if not attached:
        return lines
    result = []
    for ln in lines:
        if id(ln) in attached:
            continue
        add = attach.get(id(ln))
        if not add:
            result.append(ln)
            continue
        # 본문 줄은 단어 조각으로 나누고, 첨자 조각을 x 위치에 맞춰 끼워 넣는다(Aᵀ A, x⁽¹⁾, x⁽²⁾ …)
        pieces = [pc for sp in ln.spans for pc in _split_words(sp)]
        extras = sorted((pc for a in add for sp in a.spans for pc in _split_words(sp) if pc.text.strip()), key=lambda pc: pc.bbox[0])
        for ex in extras:
            at = next((i for i, pc in enumerate(pieces) if (pc.bbox[0] + pc.bbox[2]) / 2 >= ex.bbox[0]), len(pieces))
            pieces.insert(at, ex)
        result.append(Line(bbox=_union([ln.bbox] + [a.bbox for a in add]), spans=pieces, dir=ln.dir))
    return result


def _split_words(sp: Span) -> list:
    """span을 단어/공백 조각으로 나눈다. 글자 위치(chars)가 있으면 정확한 x를 쓴다."""
    parts = [p for p in re.split(r"(\s+)", sp.text) if p]
    if len(parts) <= 1:
        return [sp]
    words = [p for p in parts if not p.isspace()]
    xs = list(sp.chars)
    exact = bool(xs) and sum(len(w) for w in words) == len(xs)
    out: list[Span] = []
    total = max(len(sp.text), 1)
    pos = ci = 0
    for part in parts:
        cs: tuple = ()
        if exact and not part.isspace():
            a, b = xs[ci][0], xs[ci + len(part) - 1][1]
            cs = tuple(xs[ci : ci + len(part)])
            ci += len(part)
        else:
            a = sp.bbox[0] + (sp.bbox[2] - sp.bbox[0]) * pos / total
            b = sp.bbox[0] + (sp.bbox[2] - sp.bbox[0]) * (pos + len(part)) / total
        pos += len(part)
        out.append(Span(part, sp.font, sp.size, sp.flags, (a, sp.bbox[1], b, sp.bbox[3]), sp.origin, color=sp.color, cxs=cs))
    if exact:
        # 공백 조각은 앞뒤 단어 사이로
        for i, pc in enumerate(out):
            if pc.text.isspace():
                a = out[i - 1].bbox[2] if i > 0 else sp.bbox[0]
                b = out[i + 1].bbox[0] if i + 1 < len(out) else sp.bbox[2]
                out[i] = Span(pc.text, pc.font, pc.size, pc.flags, (a, pc.bbox[1], max(a, b), pc.bbox[3]), pc.origin, color=pc.color)
    return out


# 글자 위·아래에 얹히는 표시(악센트·점·물결, 글자 정보 없는 확장 글꼴 기호): 아래 글자와 가로로 겹쳐도
# '다른 줄'의 증거가 아니다(q̇의 점, 𝑴̂의 모자가 따로 뽑혀 식이 줄 끝으로 밀려나던 문제).
_MARK_CHARS = set("˙¨ˆ˜¯`´ˇ˘˚˝¸")


def _is_mark(ch: str, sp: Optional[Span] = None) -> bool:
    """악센트 표시인가. 글자 정보 없는 기호(□)는 키가 보통 글자 정도일 때만(큰 ∑·괄호 같은 확장 글꼴 기호는 아니다)."""
    o = ord(ch)
    if ch in _MARK_CHARS or 0x0300 <= o < 0x0370 or 0x20D0 <= o < 0x2100:
        return True
    if o == 0xFFFD or 0xE000 <= o <= 0xF8FF:
        return sp is None or (sp.bbox[3] - sp.bbox[1]) <= 1.6 * max(sp.size, 1.0)
    return False


def _line_char_xs(ln: Line, min_size: float = 0.0) -> list:
    out: list = []
    for sp in ln.spans:
        if not sp.text.strip() or sp.size < min_size:
            continue
        nonsp = [c for c in sp.text if not c.isspace()]
        if sp.chars and len(sp.chars) == len(nonsp):
            out.extend(xx for c, xx in zip(nonsp, sp.chars) if not _is_mark(c, sp))
        elif sp.chars:
            out.extend(sp.chars)
        elif not all(_is_mark(c, sp) for c in nonsp):
            out.append((sp.bbox[0], sp.bbox[2]))
    return out


# 큰 괄호·묶음 기호의 조각(위·가운데·아래): 이항계수 (M+p 위 p)처럼 두 줄 높이의 괄호는 조각마다 따로 뽑힌다
_DELIM_PIECES = set("⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭⎰⎱⎸⎹")


def _stack_delimiters(lines: list) -> list:
    """큰 괄호의 조각들이 각각 따로 '줄'로 뽑히면 위쪽 조각(⎛ ⎞)이 윗줄로 가서 식이 둘로 나뉘고 그림도 잘린다.
    같은 x에 위아래로 이어진 괄호 조각 줄들을 한 줄로 합친다(합친 줄은 식이 놓인 줄과 같은 행으로 들어간다)."""
    def pure(ln: Line) -> bool:
        t = "".join(sp.text for sp in ln.spans)
        nonsp = [c for c in t if not c.isspace()]
        return bool(nonsp) and all(c in _DELIM_PIECES for c in nonsp)

    frag = [i for i, ln in enumerate(lines) if pure(ln)]
    if len(frag) < 2:
        return lines
    parent = {i: i for i in frag}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a_i, i in enumerate(frag):
        a = lines[i].bbox
        for j in frag[a_i + 1 :]:
            b = lines[j].bbox
            if abs(a[0] - b[0]) > 1.2 or abs(a[2] - b[2]) > 1.2:
                continue
            gap = max(a[1], b[1]) - min(a[3], b[3])  # 음수면 겹침
            if gap <= 2.0:
                parent[find(j)] = find(i)
    groups: dict = collections.defaultdict(list)
    for i in frag:
        groups[find(i)].append(i)
    merged: dict = {}
    drop: set = set()
    for root, members in groups.items():
        if len(members) < 2:
            continue
        members.sort(key=lambda k: lines[k].bbox[1])
        spans = [sp for k in members for sp in lines[k].spans]
        merged[members[0]] = Line(bbox=_union([lines[k].bbox for k in members]), spans=spans, dir=lines[members[0]].dir)
        drop.update(members[1:])
    return [merged.get(i, ln) for i, ln in enumerate(lines) if i not in drop]


def _chars_overlap_x(a: Line, b: Line, body: float = 0.0) -> bool:
    """두 줄의 본문 크기 글자들이 가로로 실제로 겹치는지(글자 상자 기준, 좁은 쪽 폭의 40% 넘게).
    위·아래 첨자는 같은 x에 겹쳐 쓰이므로(Iˢ_d) 작은 글자는 비교하지 않는다. body: 영역의 본문 글자 크기
    (첨자가 많이 붙어 줄의 대표 크기가 첨자 크기가 된 줄끼리도 첨자를 비교하지 않도록)."""
    if min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0]) <= 0:
        return False
    min_size = 0.9 * max(_line_size(a), _line_size(b), body)
    bx = _line_char_xs(b, min_size)
    for x0, x1 in _line_char_xs(a, min_size):
        for y0, y1 in bx:
            ov = min(x1, y1) - max(x0, y0)
            if ov > 0.4 * max(0.5, min(x1 - x0, y1 - y0)):
                return True
    return False


def _seat_accent(pc: Span, mark: Span) -> Optional[Span]:
    """악센트를 조각 pc 안에서 가로로 겹치는 글자 바로 앞에 끼운 조각(겹치는 글자가 없거나 글자 위치를 모르면 None)"""
    xs = pc.cxs or pc.chars
    t = pc.text
    if len(xs) != len(t) or any(c.isspace() for c in t):
        return None
    cx = (mark.bbox[0] + mark.bbox[2]) / 2
    k = next((i for i, (x0, x1) in enumerate(xs) if x0 - 0.3 <= cx <= x1 + 0.3 and t[i].isalpha()), None)
    if k is None:
        return None
    xs = tuple(xs[:k]) + ((mark.bbox[0], mark.bbox[2]),) + tuple(xs[k:])
    return Span(t[:k] + mark.text.strip() + t[k:], pc.font, pc.size, pc.flags, _union([pc.bbox, mark.bbox]), pc.origin, chars=xs if pc.chars else (), color=pc.color, cxs=xs if pc.cxs else ())


def _merge_pieces(a: Line, b: Line) -> list:
    """같은 행의 두 줄을 단어 조각 단위로 x 위치에 맞게 섞는다(COV(𝒴)처럼 사이에 끼는 기호를 제자리에).
    각 줄 안의 순서는 그대로 둔다."""
    pa = [pc for sp in a.spans for pc in _split_words(sp)]
    pb = [pc for sp in b.spans for pc in _split_words(sp)]
    out: list = []
    i = j = 0
    while i < len(pa) and j < len(pb):
        # 글자 위에 얹힌 악센트(ˆ, ¯, ¨)는 조각 안의 제 글자 바로 앞에 끼운다: 조각의 가운데 x로만 견주면 글자 뒤로 가서
        # 다음 낱말의 첫 글자와 합쳐지거나('v̂ the' → 'vt̂he') 합쳐지지 못한다('Mq̈' → 'Mq¨')
        ma, mb = (pc.text.strip() in _ACCENT_SOLO for pc in (pa[i], pb[j]))
        if ma != mb:
            seated = _seat_accent(pb[j], pa[i]) if ma else _seat_accent(pa[i], pb[j])
            if seated is not None:
                if ma:
                    pb[j] = seated
                    i += 1
                else:
                    pa[i] = seated
                    j += 1
                continue
        ca = (pa[i].bbox[0] + pa[i].bbox[2]) / 2
        cb = (pb[j].bbox[0] + pb[j].bbox[2]) / 2
        if ca <= cb:
            out.append(pa[i])
            i += 1
        else:
            out.append(pb[j])
            j += 1
    return out + pa[i:] + pb[j:]


def _mark_line(ln: Line) -> bool:
    """악센트·글자 정보 없는 기호 몇 개(와 거기 붙은 작은 첨자 글자)만 든 줄인가"""
    top = max((sp.size for sp in ln.spans if sp.text.strip()), default=0.0)
    chars = [(c, sp) for sp in ln.spans for c in sp.text if not c.isspace()]
    marks = [c for c, sp in chars if _is_mark(c, sp)]
    others = [sp.size for c, sp in chars if not _is_mark(c, sp)]
    return 0 < len(marks) <= 4 and len(others) <= 6 and all(z < 0.75 * top for z in others)


def _accent_lines(lines: list) -> list:
    """악센트 줄: 본문 크기 글자가 모두 표시·□이고, 바로 아래(또는 위)의 글자에 가로로 겹쳐 얹힌 줄.
    (옆에 따로 선 큰 괄호처럼 겹치는 글자가 없거나 훨씬 큰 것은 아니다)"""
    out = []
    for c in lines:
        if not _mark_line(c):
            continue
        cx0, cx1 = c.bbox[0], c.bbox[2]
        w = max(cx1 - cx0, 0.5)
        h = max(c.bbox[3] - c.bbox[1], 0.1)
        cy = (c.bbox[1] + c.bbox[3]) / 2
        for l in lines:
            if l is c:
                continue
            lh = max(l.bbox[3] - l.bbox[1], 0.1)
            if h > 1.3 * lh:
                continue
            ov = min(l.bbox[3], c.bbox[3]) - max(l.bbox[1], c.bbox[1])
            ly = (l.bbox[1] + l.bbox[3]) / 2
            if ov <= 0.2 * h or abs(ly - cy) <= 0.08 * h:
                continue
            xs = [xx for sp in l.spans if sp.text.strip() for xx in (sp.chars or ((sp.bbox[0], sp.bbox[2]),))]
            if any(min(x1, cx1) - max(x0, cx0) > 0.3 * min(w, max(x1 - x0, 0.5)) for x0, x1 in xs):
                out.append(c)
                break
    return out


def _bracket_line(ln: Line) -> bool:
    """큰 괄호 한 글자에 작은 첨자 몇 글자만 붙은 줄(']ᵀ'): 괄호만 있는 줄처럼 붙어 있는 글자의 행에 붙인다
    (따로 행이 되면 윗줄 끝으로 가서 'q, ]ᵀ where q = [q₁ᵀ q₂ᵀ .'처럼 식이 갈렸다)"""
    top = max((sp.size for sp in ln.spans if sp.text.strip()), default=0.0)
    big = "".join(sp.text for sp in ln.spans if sp.size >= 0.8 * top).replace(" ", "")
    small = "".join(sp.text for sp in ln.spans if sp.size < 0.8 * top).replace(" ", "")
    return len(big) == 1 and big in BRACKET_MARKS and 1 <= len(small) <= 3


def _order_lines(lines: list) -> list:
    """영역 안의 줄을 읽기 순서로: 세로로 반 이상 겹치는 줄은 같은 행으로 보고 왼쪽부터 잇는다.

    MuPDF는 첨자 때문에 한 줄을 여러 '줄'로 나누기도 하는데(…of AᵀA | and AAᵀ are equal), 높이 중심만으로
    정렬하면 뒤쪽 조각이 앞으로 오는 일이 생긴다. 같은 행의 조각은 하나의 줄로 합쳐 조립한다."""
    if len(lines) < 2:
        return lines
    rows: list[list] = []  # [기준 줄 y0, 기준 줄 y1, [lines]] — 기준 줄(처음 들어온 줄)의 높이로만 비교한다
    # 악센트·글자 정보 없는 기호만 든 줄(모자 기호, 필기체 □ 등)은 위로 솟아 있어 행의 기준이 되면 같은 행의
    # 글자가 다른 행으로 밀려난다. 보통 줄로 행을 먼저 만들고, 이런 줄은 나중에 가장 많이 겹치는 행에 붙인다.
    marks = _accent_lines(lines)
    # 따로 뽑힌 기호 한두 글자('{', '=', '(')도 마찬가지다: 확장 글꼴의 괄호는 글자 상자가 제 줄보다 위로 치우쳐 있어 먼저
    # 처리하면 윗줄에 붙는다('… inputs 𝒳' 다음 줄의 '= {x(1), …}'에서 '{'가 윗줄 맨 앞으로 가 '{In application …'이 되던 것)
    seen = {id(ln) for ln in marks}
    for ln in lines:
        t = "".join(sp.text for sp in ln.spans).replace(" ", "")
        if id(ln) not in seen and ((1 <= len(t) <= 2 and not any(c.isalnum() for c in t)) or _bracket_line(ln)):
            marks.append(ln)
    if len(marks) == len(lines):
        marks = []
    mark_ids = {id(ln) for ln in marks}
    # 영역의 본문 글자 크기(글자 수가 가장 많은 크기)
    wsz = collections.Counter()
    for ln in lines:
        for sp in ln.spans:
            n = len(sp.text.strip())
            if n:
                wsz[round(sp.size, 1)] += n
    body = max(wsz.items(), key=lambda kv: (kv[1], kv[0]))[0] if wsz else 0.0
    plain = sorted((l for l in lines if id(l) not in mark_ids), key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
    mid_h = sorted(l.bbox[3] - l.bbox[1] for l in plain)[len(plain) // 2] if plain else 0.0
    for k, ln in enumerate(plain):
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        # 큰 기호(확장 글꼴의 ⟨⟩, 괄호) 때문에 위로 늘어난 조각은 윗행과 반쯤 겹쳐도, 기준선이 같은 다음 줄의 행이다
        # ('basis functions ⟨Ψᵢ²(ξ)⟩.'의 ⟨Ψ²(ξ)⟩ 조각이 윗줄 'squared gPC coefficients' 뒤로 가던 것)
        lsz, lb = _line_main(ln.spans)
        later = 0.86 * body <= lsz < 1.5 * body and h >= 1.25 * mid_h and any(abs(_line_main(o.spans)[1] - lb) < 0.15 * lsz for o in plain[k + 1 : k + 4])
        for row in reversed(rows[-3:]):
            ov = min(ln.bbox[3], row[1]) - max(ln.bbox[1], row[0])
            if ov < 0.5 * min(h, max(row[1] - row[0], 0.1)):
                continue
            if later and all(abs((m := _line_main(o.spans))[0] - lsz) < 0.2 * lsz and abs(m[1] - lb) > 0.3 * lsz for o in row[2]):
                continue
            # 같은 행의 다른 조각과 글자가 가로로 겹치면 다른 줄이다(첫 글자를 크게 쓴 문단 등)
            if any(_chars_overlap_x(ln, o, body) for o in row[2]):
                continue
            row[2].append(ln)
            break
        else:
            above = next((row for row in reversed(rows[-3:]) if _under_numerator(ln, row[2], body, plain[k + 1 : k + 4])), None)
            if above is not None:
                above[2].append(ln)
            else:
                rows.append([ln.bbox[1], ln.bbox[3], [ln]])
    # 높은 괄호·위첨자 조각(']ᵀ')이 먼저 들어와 행의 기준이 되면, 같은 줄의 나머지 조각은 그 낮은 기준과 덜 겹쳐 다른 행으로 떨어진다
    # (한 줄의 수식이 두 토막으로 갈려 글자 순서가 뒤섞인다): 행 전체 높이끼리 서로 반 넘게 겹치고 글자가 가로로 겹치지 않는 이웃 행은 합친다
    k = 0
    while k + 1 < len(rows):
        a, b = rows[k][2], rows[k + 1][2]
        a0, a1, b0, b1 = min(l.bbox[1] for l in a), max(l.bbox[3] for l in a), min(l.bbox[1] for l in b), max(l.bbox[3] for l in b)
        # (기준선이 같은 줄끼리도 한 행이다: 두 줄로 쌓인 벡터 'q = [q_s; q_f]'의 윗행 조각이 기준이 되어 'q ='가 떨어져 나가던 것)
        same_base = any(abs(_line_main(x.spans)[1] - _line_main(y.spans)[1]) < 0.6 for x in a for y in b)
        if (same_base or min(a1, b1) - max(a0, b0) >= 0.5 * max(a1 - a0, b1 - b0, 0.1)) and not any(_chars_overlap_x(x, y, body) for x in a for y in b):
            a.extend(b)
            rows.pop(k + 1)
        else:
            k += 1
    for ln in sorted(marks, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])):
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        best, best_r = None, 0.0
        is_brk = _line_text(ln) in BRACKET_MARKS or _bracket_line(ln)
        is_op = _line_text(ln).strip() in ("+", "−", "-", "=", "×", "±", "∓", "·", "<", ">", "≤", "≥", "≈")
        for row in rows:
            ov = min(ln.bbox[3], row[1]) - max(ln.bbox[1], row[0])
            r = ov / min(h, max(row[1] - row[0], 0.1))
            # 따로 뽑힌 본문 크기 연산 기호는, 기준 줄(처음 들어온 줄)이 작은 첨자 조각이면 본문 크기 줄들의 높이로도 잰다
            # (위첨자 '⁽¹⁾'가 기준이 되어 'Y⁽¹⁾ + Y⁽²⁾'의 '+'가 그 행과 덜 겹쳐 줄 끝으로 밀리던 것. 괄호·쉼표는 첨자 행의 것일 수 있어 그대로)
            if is_op and _line_size(ln) >= 0.86 * body > _line_size(row[2][0]) and (big := [l.bbox for l in row[2] if _line_size(l) >= 0.86 * body]):
                r0, r1 = min(b[1] for b in big), max(b[3] for b in big)
                r = max(r, (min(ln.bbox[3], r1) - max(ln.bbox[1], r0)) / min(h, max(r1 - r0, 0.1)))
            # 괄호가 그 행의 글자에 바로 붙어 있으면 조금만 겹쳐도 그 행이다(큰 대괄호 '[Ū_k(x, y) − 1.5σ_U, …]'의 글자 상자는 위로 치우쳐 덜 겹친다)
            touching = is_brk and any(abs(l.bbox[0] - ln.bbox[2]) < 1.0 or abs(ln.bbox[0] - l.bbox[2]) < 1.0 for l in row[2])
            if r <= (0.0 if touching else 0.3) or r <= best_r:
                continue
            # 행의 글자들과 가로로 너무 멀면(다른 단) 붙이지 않는다
            size = max((sp.size for l in row[2] for sp in l.spans), default=10.0)
            x0 = min(l.bbox[0] for l in row[2])
            x1 = max(l.bbox[2] for l in row[2])
            if ln.bbox[0] > x1 + 3.0 * size or ln.bbox[2] < x0 - 3.0 * size:
                continue
            # 괄호는 그 행의 글자와 가로로 겹치면 그 행이 아니다: 큰 괄호의 글자 상자는 그림보다 위로 치우쳐 윗줄과 더 겹친다
            # ('… orthogonal basis.' 아랫줄의 'ξ̂ = {ξ̂₁, …}'에서 '{'·'}'가 윗줄로 가던 것). 악센트는 글자 위에 얹히므로 보지 않는다
            if is_brk and any(_chars_overlap_x(ln, o, body) for o in row[2]):
                continue
            best, best_r = row, r
        if best is not None:
            best[2].append(ln)
        else:
            rows.append([ln.bbox[1], ln.bbox[3], [ln]])
    rows.sort(key=lambda r: ((r[0] + r[1]) / 2, min(l.bbox[0] for l in r[2])))
    out = []
    for _, _, rl in rows:
        rl.sort(key=lambda l: l.bbox[0])
        if len(rl) == 1:
            out.append(rl[0])
            continue
        # 같은 행이라도 사이가 크게 벌어져 있으면(표의 칸 등) 따로 둔다
        size = max((sp.size for l in rl for sp in l.spans), default=10.0)
        cur = rl[0]
        for nxt in rl[1:]:
            if nxt.bbox[0] - cur.bbox[2] < 3.0 * size and abs(nxt.dir[0] - cur.dir[0]) < 0.1:
                cur = Line(bbox=_union([cur.bbox, nxt.bbox]), spans=_merge_pieces(cur, nxt), dir=cur.dir)
            else:
                out.append(cur)
                cur = nxt
        out.append(cur)
    return out


def _arrange(lines: list) -> list:
    """원래 줄(raw)을 영역의 줄로: 괄호 쌓기·첨자 줄 합치기·읽는 차례"""
    return _order_lines(_merge_script_lines(_stack_delimiters(list(lines))))


def _under_numerator(ln: Line, row: list, body: float, nxt: list) -> bool:
    """문장 속 분수·이항계수의 아랫단: 짧은 조각 줄이 본문 기준선보다 내려가 있고, 바로 위에 기준선보다 올라간 글자들(윗단)이
    가로로 겹쳐 있다('∂Ŷ / ∂p_i', '(d+p over p)'). 윗행과 세로로 덜 겹쳐 따로 행이 되면 다음 줄 앞이나 문단 끝에 붙어 윗단만 남는다.
    다음 줄과 반 넘게 겹치는 조각(다음 줄의 위첨자)은 아니다"""
    t = _line_text(ln)
    if not t or len(t) > 12 or re.search(r"[A-Za-z]{3}", t):
        return False
    w, h = max(ln.bbox[2] - ln.bbox[0], 0.1), ln.bbox[3] - ln.bbox[1]
    if any(min(ln.bbox[3], o.bbox[3]) - max(ln.bbox[1], o.bbox[1]) >= 0.5 * min(h, o.bbox[3] - o.bbox[1]) for o in nxt):
        return False
    base = _line_main(max(row, key=lambda l: len(_line_text(l))).spans)[1]
    if _line_main(ln.spans)[1] <= base + 0.2 * body:
        return False
    above = sorted((sp.bbox[0], sp.bbox[2]) for l in row for sp in l.spans
                   if sp.text.strip() and sp.origin[1] < base - 0.2 * body and -0.5 * sp.size <= ln.bbox[1] - sp.bbox[3] <= h)
    runs: list = []
    for a, b in above:
        if runs and a - runs[-1][1] < 0.5:
            runs[-1][1] = max(runs[-1][1], b)
        else:
            runs.append([a, b])
    return any(min(b, ln.bbox[2]) - max(a, ln.bbox[0]) >= 0.6 * w for a, b in runs)
