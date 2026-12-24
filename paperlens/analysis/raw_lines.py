"""PDF 한 쪽에서 글자와 줄을 뽑기(_raw_lines): 악센트·윗줄·선으로 그린 기호를 되살린다."""

from __future__ import annotations

import re
import dataclasses
import unicodedata
from typing import Optional

import pymupdf

from .common import BRACKET_MARKS, DRAWN_GLYPH, EXTRACT_FLAGS, Line, Span, _area, _union
from .font_maps import FONT_CHAR_MAPS, _blind_fonts, _cut_math_glyphs, _map_font_chars, _named_glyphs, _strip_subset, _tex_glyphs

_COMBINING_ACCENT = {"\u0302": "ˆ", "\u0303": "˜", "\u0304": "¯", "\u0305": "¯", "\u0307": "˙", "\u0308": "¨", "\u030c": "ˇ", "\u0306": "˘"}


def _leading_accents(spans: list) -> list:
    """글자 앞에 따로 적힌 결합 악센트(유니코드 수식 글꼴: 폭 없는 '̂' + 빈칸 + '𝐘')를 뒤 글자 바로 앞의 악센트 글자로 바꾼다.
    그대로 두면 악센트의 자리가 앞 낱말 끝이라, 수식 그림이 앞 낱말의 쉼표·쌍점 끝을 물고(그림 앞의 점) 악센트는 그림에서 빠진다."""
    out = list(spans)
    i = 0
    while i < len(out):
        t = out[i].text.strip()
        k = next((j for j in range(i + 1, len(out)) if out[j].text.strip()), None)
        if len(t) == 1 and t in _COMBINING_ACCENT and k is not None and out[k].text.strip()[:1].isalpha():
            sp, nx = out.pop(i), out[k - 1]
            x0, x1 = nx.chars[0] if nx.chars else (nx.bbox[0], nx.bbox[0] + 0.5 * nx.size)
            bb = (x0 - 0.3, sp.bbox[1], x0 + 0.4 * (x1 - x0), sp.bbox[3])
            acc = Span(text=_COMBINING_ACCENT[t], font=sp.font, size=sp.size, flags=sp.flags, bbox=bb, origin=(bb[0], sp.origin[1]), chars=((bb[0], bb[2]),), color=sp.color)
            if nx.text[:1].isspace():
                # 뒤 조각이 빈칸으로 시작하면(' 𝐩') 빈칸은 악센트 앞에 둔다
                out[k - 1 : k] = [
                    Span(text=" ", font=nx.font, size=nx.size, flags=nx.flags, bbox=(sp.bbox[0], nx.bbox[1], bb[0], nx.bbox[3]), origin=nx.origin, color=nx.color),
                    acc,
                    Span(text=nx.text.lstrip(), font=nx.font, size=nx.size, flags=nx.flags, bbox=(x0, nx.bbox[1], nx.bbox[2], nx.bbox[3]), origin=nx.origin, chars=nx.chars, color=nx.color),
                ]
                i = k + 1
            else:
                out.insert(k - 1, acc)
                i = k
        i += 1
    return out


def _drop_fake_spaces(spans: list) -> list:
    """앞뒤 글자 사이에 틈이 없는데 끼어 있는 빈칸 조각을 뺀다. 글자를 뽑을 때 쓰라고 넣어 둔 빈칸(엘스비어의 'dummy-space')이
    좁은 틈마다 들어가 뒤 글자와 겹쳐 있는 PDF가 있다: 숫자 '1000'이 '10 0 0', 인용 '[48,49]'가 '[4 8,4 9]'로 뽑혔다."""
    out: list = []
    for i, sp in enumerate(spans):
        if not sp.text.strip() and out and i + 1 < len(spans):
            prev, nx = out[-1], spans[i + 1]
            if prev.text.strip() and nx.text.strip() and not prev.text[-1:].isspace() and not nx.text[:1].isspace():
                px1 = prev.chars[-1][1] if prev.chars else prev.bbox[2]
                nx0 = nx.chars[0][0] if nx.chars else nx.bbox[0]
                if nx0 - px1 < 0.12 * max(prev.size, nx.size) and nx0 < (sp.bbox[0] + sp.bbox[2]) / 2:
                    continue
        out.append(sp)
    return out


def _trailing_marks(spans: list) -> list:
    """결합 기호만 든 조각을 가로로 더 많이 겹친 옆 글자 뒤에 붙인다: 앞 글자(행렬 이름 밑줄 'M̲'), 뒤 글자(벡터 화살표가 글자보다
    앞에 찍힌 'x⃗'). 따로 두면 그 기호만 수식 그림이 되어 그 그림이 옆 글자까지 물어 글자가 두 번 보이거나('[MM'), '~x'로 남는다"""
    # 조각 끝에 붙어 나온 폭 없는 결합 기호(' ∂/∂⃗' 다음 'n')는 따로 떼어 아래에서 자리로 판단한다
    split: list = []
    for sp in spans:
        t = sp.text.rstrip()
        if len(t) >= 2 and unicodedata.combining(t[-1]) and not unicodedata.combining(t[-2]) and sp.chars and len(sp.chars) == len(sp.text.replace(" ", "")):
            x = sp.chars[-1][0]
            if sp.chars[-1][1] - x < 0.5:
                split.append(dataclasses.replace(sp, text=t[:-1], bbox=(sp.bbox[0], sp.bbox[1], x, sp.bbox[3]), chars=sp.chars[:-1]))
                split.append(dataclasses.replace(sp, text=t[-1], bbox=(x, sp.bbox[1], x, sp.bbox[3]), chars=(sp.chars[-1],)))
                continue
        split.append(sp)
    spans = split
    out: list = []
    pend = None
    ov = lambda a, b: min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0])  # noqa: E731
    for k, sp in enumerate(spans):
        t = sp.text.strip()
        if t and all(unicodedata.combining(c) for c in t):
            w = max(sp.bbox[2] - sp.bbox[0], 0.1)
            pv = out[-1] if out and out[-1].text.strip() else None
            nx = next((o for o in spans[k + 1 :] if o.text.strip()), None)  # (사이의 빈칸 조각은 건너뛴다: 'vector n⃗')
            op = ov(pv, sp) if pv is not None else 0.0
            on = ov(nx, sp) if nx is not None else 0.0
            if w < 0.5:  # 폭 없는 결합 기호(TeX ec): 놓인 자리의 글자. 다음 글자 첫머리에 있으면 그 글자의 것
                on = w if nx is not None and nx.bbox[0] - 0.45 * sp.size <= sp.bbox[0] <= nx.bbox[2] - 0.3 else 0.0
                op = w if pv is not None and pv.bbox[0] + 0.3 <= sp.bbox[0] < pv.bbox[2] - 0.3 else 0.0
                # (앞 낱말 끝과 다음 글자 사이 빈칸에 찍혔으면 다음 글자의 것: 'if' ⃗ 'y'의 y⃗)
                if not op and not on and nx is not None and pv is not None and pv.bbox[2] - 0.3 <= sp.bbox[0] <= nx.bbox[0] and nx.bbox[0] - sp.bbox[0] < 0.8 * sp.size:
                    on = w
            if max(op, on) >= 0.5 * w:
                if op >= on:
                    out[-1] = dataclasses.replace(pv, text=pv.text.rstrip() + t, bbox=_union([pv.bbox, sp.bbox]), chars=(pv.chars + sp.chars[: len(t)]) if pv.chars else pv.chars)
                else:
                    pend = sp
                continue
        if pend is not None and sp.text.strip():
            m = pend.text.strip()
            j = len(sp.text) - len(sp.text.lstrip()) + 1
            chars = (sp.chars[:1] + pend.chars[: len(m)] + sp.chars[1:]) if sp.chars and pend.chars else sp.chars
            # (상자의 가로는 그대로: 앞 낱말과의 빈칸이 사라지지 않게. 위는 악센트까지: 겹친 악센트의 물결표가 수식 그림에서 잘렸다)
            sp = dataclasses.replace(sp, text=sp.text[:j] + m + sp.text[j:], chars=chars, bbox=(sp.bbox[0], min(sp.bbox[1], pend.bbox[1]), sp.bbox[2], sp.bbox[3]))
            pend = None
        out.append(sp)
    if pend is not None:
        out.append(pend)
    return out


def _x_order(spans: list) -> list:
    """한 줄의 조각을 PDF에 적힌 순서대로 두되, 앞 조각보다 통째로 왼쪽에 있는 조각은 제 x 자리로 옮긴다.
    수식의 '{', '=', '(' 같은 글자를 줄 맨 앞이나 맨 뒤에 따로 적어 둔 PDF가 있다('{In application … X x(1), …} … [6]. = ='):
    그대로 읽으면 문단 앞뒤에 괄호·등호가 떨어져 나오고 식에서는 빠진다. 위아래로 쌓인 첨자·분수처럼 가로로 겹치는 조각은
    그대로 둔다(뒤따르는 공백 조각은 앞 조각과 함께 움직인다)."""
    groups: list[list] = []
    for sp in spans:
        if groups and not sp.text.strip():
            groups[-1].append(sp)
        else:
            groups.append([sp])
    out: list[list] = []
    for g in groups:
        prev = out[-1][0] if out else None
        if prev is not None and g[0].text.strip() and prev.text.strip() and g[0].bbox[2] <= prev.bbox[0] + 0.5:
            k = next((i for i, o in enumerate(out) if o[0].text.strip() and o[0].bbox[0] > g[0].bbox[0]), len(out))
            out.insert(k, g)
        else:
            out.append(g)
    return [sp for g in out for sp in g]


def _raw_lines(page: pymupdf.Page) -> tuple[list[Line], list[tuple]]:
    tp = page.get_textpage(flags=EXTRACT_FLAGS)
    # 글자 단위 정보(rawdict)를 쓴다: span의 origin은 첫 글자 기준인데, 아래 첨자 바로 뒤 span은
    # 첫 글자(공백)가 첨자 기준선에 놓여 있는 경우가 많아 본문 기준선을 잘못 알려 준다.
    # 그래서 공백이 아닌 첫 글자의 기준선을 span의 기준선으로 쓴다.
    d = tp.extractRAWDICT()
    # 글자 정보가 없는 기호는 U+FFFD로만 나와 어떤 기호인지 알 수 없다. 그 글꼴의 글자표에 제어 문자 번호(Mathematical Pi의
    # 괄호 '\x01' 등)가 있으면, 이 쪽만 글자 번호를 살려 한 번 더 뽑아 같은 자리의 번호를 쓴다.
    # (글꼴 자체의 배열을 쓰는 Mathematical Pi만: Elsevier의 Adv… 글꼴은 같은 번호가 논문마다 다른 기호라 넣지 않는다)
    named = _named_glyphs(page)
    blind = _blind_fonts(page)
    cut = _cut_math_glyphs(page)
    tex = _tex_glyphs(page)

    def named_for(font: str, table: dict = named) -> dict:
        # (글자 정보의 글꼴 이름은 앞 24자에서 잘린다: 'Universal-GreekwithMathP'는 'Universal-GreekwithMathPi')
        f = _strip_subset(font)
        return table.get(f) or next((v for k, v in table.items() if len(f) >= 12 and k.startswith(f)), {})

    def ctrl_map(font: str) -> bool:
        return bool(named_for(font)) or any(k < " " for k in FONT_CHAR_MAPS.get(_strip_subset(font), {}))

    codes: dict = {}
    tcodes: dict = {}  # TeX \uc790\ub9ac \uae00\uaf34(tex)\uc758 \uae00\uc790 \ubc88\ud638(32 \uc774\uc0c1\ub3c4)
    ufonts = {s.get("font", "") for b in d["blocks"] for l in b.get("lines", []) for s in l.get("spans", []) for c in s.get("chars") or [] if c.get("c") == "\ufffd"}
    need = any(ctrl_map(f) for f in ufonts)
    if need or any(named_for(f, tex) for f in ufonts):
        d2 = page.get_textpage(flags=EXTRACT_FLAGS | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE).extractRAWDICT()
        for b in d2["blocks"]:
            for l in b.get("lines", []):
                for s in l.get("spans", []):
                    for c in s.get("chars") or []:
                        if need and c.get("c", " ") < " ":
                            codes[(s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1))] = c["c"]
                        if c.get("c") and named_for(s.get("font", ""), tex):
                            tcodes[(s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1))] = ord(c["c"][0])
    # 큰 괄호(TeX 확장 글꼴 CMEX의 '{', 'Maths Extension'의 '[')는 글꼴이 알려 주는 상자가 실제 그림의 위쪽 일부뿐이다: 수식 그림이
    # 괄호 위쪽만 잘라 갈고리처럼 보이고, 줄을 고를 때 윗줄에 붙는다. 괄호(글자 정보 없는 기호 포함)만 든 조각은 글자 모양으로 잰
    # 상자를 한 번 더 뽑아, 실제 그림이 상자 밖으로 크게 나가면 그 상자를 쓴다
    def delim(s: dict) -> bool:
        t = "".join(c.get("c", "") for c in s.get("chars") or []).strip()
        return bool(t) and all(ch in BRACKET_MARKS or ch == "�" for ch in t)

    exact: dict = {}
    if any(delim(s) for b in d["blocks"] for l in b.get("lines", []) for s in l.get("spans", [])):
        d3 = page.get_textpage(flags=EXTRACT_FLAGS | pymupdf.TEXT_ACCURATE_BBOXES).extractRAWDICT()
        for b in d3["blocks"]:
            for l in b.get("lines", []):
                for s in l.get("spans", []):
                    for c in s.get("chars") or []:
                        exact[(s.get("font"), round(c["origin"][0], 1), round(c["origin"][1], 1))] = c["bbox"]
    lines: list[Line] = []
    images: list[tuple] = []
    for b in d["blocks"]:
        if b.get("type") == 1:
            images.append(tuple(b["bbox"]))
            continue
        for l in b.get("lines", []):
            spans = []
            lbox = tuple(l["bbox"])
            for s in l.get("spans", []):
                chars = s.get("chars") or []
                # InDesign의 '여기까지 들여쓰기' 문자(U+0007)는 글자가 아니다: □로 보이던 것(그 글꼴이 이 번호를 쓰면 그대로)
                if any(c.get("c") == "\x07" for c in chars) and not (named_for(s.get("font", "")).get("\x07") or FONT_CHAR_MAPS.get(_strip_subset(s.get("font", "")), {}).get("\x07")):
                    chars = [c for c in chars if c.get("c") != "\x07"]
                    if not chars:
                        continue
                sbox = tuple(s.get("bbox"))
                if exact and delim(s):
                    got = [exact.get((s.get("font"), round(c["origin"][0], 1), round(c["origin"][1], 1))) for c in chars if not c.get("c", " ").isspace()]
                    size = float(s.get("size", 0) or 0)
                    if got and all(got):
                        y0, y1 = min(g[1] for g in got), max(g[3] for g in got)
                        if y1 > sbox[3] + 0.15 * size or y0 < sbox[1] - 0.15 * size:
                            sbox = (sbox[0], y0, sbox[2], y1)
                            lbox = (lbox[0], min(lbox[1], y0) if len(l["spans"]) > 1 else y0, lbox[2], max(lbox[3], y1) if len(l["spans"]) > 1 else y1)
                tx = named_for(s.get("font", ""), tex) if tcodes else {}
                if tx:
                    # TeX 자리로 읽은 글자. 이음 글자는 낱말 안에서만, MuPDF가 ﬁ를 풀 때처럼 글자 수만큼 나누고 상자도 가로로 똑같이 나눈다
                    out = []
                    for i, c in enumerate(chars):
                        u = tx.get(tcodes.get((s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1)))) if c.get("c") == "�" else None
                        if u and len(u) > 1 and not any(0 <= j < len(chars) and re.fullmatch(r"[A-Za-z]", chars[j].get("c", "")) for j in (i - 1, i + 1)):
                            u = None
                        if not u:
                            out.append(c)
                            continue
                        x0, y0, x1, y1 = c["bbox"]
                        w = (x1 - x0) / len(u)
                        out += [{**c, "c": ch, "bbox": (x0 + k * w, y0, x0 + (k + 1) * w, y1)} for k, ch in enumerate(u)]
                    chars = out
                if chars and codes:
                    key = lambda c: (s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1))  # noqa: E731
                    t = "".join(codes.get(key(c), "\ufffd") if c.get("c") == "\ufffd" else c.get("c", "") for c in chars)
                else:
                    t = "".join(c.get("c", "") for c in chars) if chars else s.get("text", "")
                nf = named_for(s.get("font", ""))
                if nf:
                    t = "".join(nf.get(c, c) for c in t)
                fix = named_for(s.get("font", ""), cut)
                if fix:
                    t = "".join(fix.get(c, c) for c in t)
                t = _map_font_chars(t, s.get("font", ""))
                if _strip_subset(s.get("font", "")) in blind:
                    t = "".join(c if c.isspace() else "□" for c in t)
                if not t:
                    continue
                size_ = float(s.get("size", 0) or 0)
                if size_ > 1 and any(0x300 <= ord(c) <= 0x36F for c in t) and sbox[2] - sbox[0] < 0.3 * size_:
                    # 폭 없는 결합 악센트(겹친 악센트 f̃̄): 글꼴이 알려 주는 상자가 실제 악센트보다 낮아(물결표가 3pt 위) 수식 그림이
                    # 악센트를 자르고 덮개 위로 원문 악센트가 비쳤다. 그 자리(악센트가 얹히는 다음 글자 쪽)를 그려 잉크 윗변을 잰다
                    top = _ink_top(page, sbox[0] - 0.1 * size_, sbox[0] + 1.2 * size_, sbox[1] + 0.4 * size_, sbox[3] - 1.6 * size_, 0.3 * size_)
                    if top is not None and top < sbox[1]:
                        sbox = (sbox[0], top, sbox[2], sbox[3])
                first = next((c for c in chars if not c.get("c", " ").isspace()), None)
                if first is not None:
                    origin = tuple(first["origin"])
                else:
                    origin = tuple(s.get("origin", (s["bbox"][0], s["bbox"][3])))
                spans.append(
                    Span(
                        text=t,
                        font=s.get("font", ""),
                        size=float(s.get("size", 0) or 0),
                        flags=int(s.get("flags", 0) or 0),
                        bbox=sbox,
                        origin=origin,
                        chars=tuple((c["bbox"][0], c["bbox"][2]) for c in chars if not c.get("c", " ").isspace()),
                        color=int(s.get("color", 0) or 0),
                    )
                )
            if not spans or not "".join(sp.text for sp in spans).strip():
                continue
            lines.append(Line(bbox=lbox, spans=_trailing_marks(_x_order(_leading_accents(_drop_fake_spaces(spans)))), dir=tuple(l.get("dir", (1, 0)))))
    lines = _drop_radical_bars(lines)
    _drawn_glyphs(page, lines)
    # 선으로 그린 윗줄은 글꼴의 악센트 글자(¯)가 얹힌 것처럼 다룬다: 그 자리에 '¯' 한 글자짜리 줄을 만들어 넣으면
    # 악센트 줄 처리(_accent_lines)가 아래 글자 앞에 붙이고, 글자와 합쳐진다(¯k → k̄)
    # (아래 글자의 글꼴·크기·기준선을 따른다. 자리는 그 글자의 왼쪽 앞부분으로 잡아 줄을 합칠 때 늘 글자 앞에 놓이게 한다:
    #  기울임 글자 위의 막대는 오른쪽으로 치우쳐 있어 막대 자리 그대로 두면 글자 뒤에 붙는다)
    for (_bx0, by0, _bx1, _by1), sp, _under, base, (ux0, ux1) in _overbars(page, lines):
        bb = (ux0 - 0.3, by0 - 0.5, ux0 + 0.4 * (ux1 - ux0), by0 + 0.5 * sp.size)
        lines.append(Line(bbox=bb, spans=[Span(text="¯", font=sp.font, size=sp.size, flags=sp.flags, bbox=bb, origin=(bb[0], base), chars=((bb[0], bb[2]),), color=sp.color)]))
    # 선으로 그린 밑줄(공칭값 x̲, k̲: Wiley IJNME)은 그 글자 바로 뒤에 결합 밑줄(̲)을 넣는다. 빠지면 'x̲'가 그냥 'x'가 되어
    # 'X의 평균값은 x'처럼 변수와 공칭값이 구별되지 않았다
    # (같은 조각에 붙여 'x̲' 한 수식 조각이 되게 한다: 따로 두면 밑줄만 그림이 되어 x 옆에 떨어져 보인다)
    for sp, _ln in _underbars(page, lines):
        tail = len(sp.text) - len(sp.text.rstrip())
        sp.text = sp.text[: len(sp.text) - tail] + "̲" + sp.text[len(sp.text) - tail :]
        sp.chars = tuple(sp.chars) + (sp.chars[-1],)
        if sp.cxs:
            sp.cxs = tuple(sp.cxs) + (sp.cxs[-1],)
    try:
        for info in page.get_image_info():
            bb = tuple(info.get("bbox", ()))
            if len(bb) == 4 and _area(bb) > 0:
                images.append(bb)
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        pass
    return lines, images


def _overbars(page: pymupdf.Page, lines: list) -> list:
    """글자 위에 벡터(가는 가로 막대)로 그린 윗줄: [(막대 영역, 그 아래 글자가 든 줄, 아래 글자들)].
    글꼴의 악센트 글자(¯)가 아니라 선으로 그린 평균 기호(k̄, Ū)는 글자 정보에 없어 'k는 k의 평균'처럼 뜻이 사라진다.
    윗줄: 막대가 글자 기준선 위 0.45~1.15배(글자 크기)에 있고, 막대 너비가 아래 글자들의 너비와 거의 같다.
    분수의 가로줄(막대 바로 아래에 본문 기준선이 있거나 막대 위에 분자가 얹혀 있다)·근호의 윗줄(왼쪽에 √)·표의 괘선은 아니다."""
    try:
        rects = [d.get("rect") for d in page.get_cdrawings()]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return []
    bars = [r for r in rects if r and r[3] - r[1] <= 1.2 and 1.5 <= r[2] - r[0] <= 150]
    if not bars or len(bars) > 400:
        return []
    # (글자, x0, x1, 기준선, 크기, 줄)
    chars = []
    for ln in lines:
        for sp in ln.spans:
            nonsp = [c for c in sp.text if not c.isspace()]
            if len(sp.chars) != len(nonsp):
                continue
            chars.extend((c, x0, x1, sp.origin[1], sp.size, ln, sp) for c, (x0, x1) in zip(nonsp, sp.chars))
    out = []
    for bx0, by0, bx1, by1 in bars:
        by = (by0 + by1) / 2
        near = [c for c in chars if c[2] > bx0 - 3 * c[4] and c[1] < bx1 + 3 * c[4] and abs(c[3] - by) < 2.5 * c[4]]
        under = [c for c in near if bx0 - 0.6 <= (c[1] + c[2]) / 2 <= bx1 + 0.6 and 0.45 * c[4] <= c[3] - by <= 1.15 * c[4]]
        # (식 전체에 걸친 긴 윗줄 'ū(x, y, ζ)'도 받는다. 글자들이 막대 너비의 반은 채워야 한다: 표의 괘선 아래에 드문드문 놓인 글자가 아니다)
        if not under or len(under) > 24 or not under[0][0].isalpha() or sum(c[2] - c[1] for c in under) < 0.5 * (bx1 - bx0):
            continue
        if len(under) > 6 and re.search(r"[A-Za-z]{4,}", "".join(c[0] for c in sorted(under, key=lambda c: c[1]))):
            continue  # 낱말 위에 걸친 긴 줄은 윗줄이 아니다(그림 테두리·표의 줄 아래의 본문 줄)
        size = max(c[4] for c in under)
        base = max(c[3] for c in under)
        under = [c for c in under if c[4] >= 0.95 * size and abs(c[3] - base) < 0.1 * size]
        if not under or bx0 < min(c[1] for c in under) - 0.25 * size or bx1 > max(c[2] for c in under) + 0.25 * size:
            continue
        # 분수: 막대 바로 아래(0.35배 안)에 기준선을 둔 본문 크기 글자가 옆에 있다(막대가 수식 축에 놓임)
        if any(-0.1 * c[4] < c[3] - by < 0.4 * c[4] and c[4] >= 0.8 * size for c in near):
            continue
        # 분수: 막대 위에 짧은 줄(분자)이 얹혀 있다
        if any(0 < by - c[3] < 0.6 * size and bx0 - 0.6 <= (c[1] + c[2]) / 2 <= bx1 + 0.6 and c[5].bbox[2] - c[5].bbox[0] <= (bx1 - bx0) + 2 * size for c in near):
            continue
        # 근호: 막대 왼쪽 끝에 √(또는 글자 정보 없는 기호)가 붙어 있다
        if any(c[0] in "√∛□\ufffd" and -0.6 * size <= bx0 - c[2] <= 0.3 * size and abs(c[3] - base) < 1.2 * size for c in near):
            continue
        first = min(under, key=lambda c: c[1])
        out.append(((bx0, by0, bx1, by1), first[6], "".join(c[0] for c in under), base, (first[1], first[2])))
    return out


def _underbars(page: pymupdf.Page, lines: list) -> list:
    """글자 아래 벡터(가는 가로 막대)로 그린 밑줄이 붙은 한 글자 기호: [(그 글자로 끝나는 조각, 줄)].
    막대가 기준선 아래 0.03~0.4배(글자 크기)에 있고, 그 위의 글자가 알파벳·그리스 문자 한 글자(조각의 끝 글자)이며
    막대 너비가 그 글자 너비와 거의 같다. 링크 밑줄('Table 7')처럼 여러 글자에 걸친 줄은 아니다."""
    try:
        rects = [d.get("rect") for d in page.get_cdrawings()]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return []
    bars = [r for r in rects if r and r[3] - r[1] <= 1.2 and 1.5 <= r[2] - r[0] <= 20]
    if not bars or len(bars) > 400:
        return []
    out, seen = [], set()
    for ln in lines:
        for sp in ln.spans:
            nonsp = [c for c in sp.text if not c.isspace()]
            if not nonsp or len(sp.chars) != len(nonsp) or not nonsp[-1].isalpha() or id(sp) in seen:
                continue
            x0, x1 = sp.chars[-1]
            w = x1 - x0
            for bx0, by0, bx1, by1 in bars:
                dy = (by0 + by1) / 2 - sp.origin[1]
                if 0.03 * sp.size <= dy <= 0.4 * sp.size and abs(bx0 - x0) <= 0.35 * w + 0.5 and abs(bx1 - x1) <= 0.35 * w + 0.5 and bx1 - bx0 <= 1.6 * w + 1:
                    # 옆 글자까지 밑줄이 이어지면(링크·강조 밑줄) 아니다
                    if len(nonsp) >= 2 and sp.chars[-2][1] > bx0 - 0.3:
                        continue
                    # 분수의 분자(글 속 'ω/c'의 ω: 줄 기준선보다 올라가 있고 막대 아래에 분모가 있다)는 아니다
                    main = max((o for o in ln.spans if o.text.strip()), key=lambda o: len(o.text.strip()))
                    if main.origin[1] - sp.origin[1] > 0.3 * sp.size:
                        continue
                    out.append((sp, ln))
                    seen.add(id(sp))
                    break
    return out


def _drawn_glyphs(page: pymupdf.Page, lines: list) -> None:
    """글자 대신 채운 선 그림으로 그린 수식 기호(∂, ∇, ρ, ω, 큰 괄호 …: Wiley 교재 'Engineering Vibroacoustic Analysis')를 그 줄에
    글자 정보 없는 기호(□) 조각으로 넣는다. 글자 정보에 없어 'where ∂/∂n is'가 'where / n is'로 뽑히고 번역에서 기호가 사라졌다.
    □는 화면이 원문 그림으로 보여 준다. 글리프 모양: 채운 도형, 조각 5개 넘음, 폭 1.5~14pt, 높이 3~16pt, 그 자리에 글자가 없고,
    글 줄의 높이 안(가운데가 줄 상자 안)에 있으며 줄 글자 크기의 2.2배를 넘지 않는다. 줄 밖에 홀로 있는 것은 넣지 않는다(그림 속 도형)."""
    try:
        drs = page.get_cdrawings()
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return
    cands = [(tuple(d["rect"]), d.get("fill")) for d in drs if "f" in (d.get("type") or "") and len(d.get("items") or ()) > 5
             and 1.5 <= d["rect"][2] - d["rect"][0] <= 14
             and (3 <= d["rect"][3] - d["rect"][1] <= 16 or 1.5 <= d["rect"][3] - d["rect"][1] < 3 <= d["rect"][2] - d["rect"][0])]  # (납작한 '=': 폭 3pt 넘고 높이 1.5~3pt)
    if not cands:
        return
    occupied = [(x0, sp.bbox[1], x1, sp.bbox[3]) for ln in lines for sp in ln.spans for x0, x1 in sp.chars]
    for g, fill in cands:
        gx, gy = (g[0] + g[2]) / 2, (g[1] + g[3]) / 2
        gw, gh = g[2] - g[0], g[3] - g[1]
        if any(min(g[2], o[2]) - max(g[0], o[0]) > 0.3 * gw and min(g[3], o[3]) - max(g[1], o[1]) > 0.3 * gh for o in occupied):
            continue
        best = None
        for ln in lines:
            sps = [sp for sp in ln.spans if sp.text.strip() and sp.size > 0]
            if not sps or abs(ln.dir[0]) < 0.5 or not (ln.bbox[1] <= gy <= ln.bbox[3]):
                continue
            size = max(sp.size for sp in sps)
            if gh > 2.2 * size or not (ln.bbox[0] - 1.5 * size <= gx <= ln.bbox[2] + 1.5 * size):
                continue
            # 글자와 같은 색으로 칠한 것만(ORCID·Open Access·CrossMark 아이콘, 그래프 범례 표시는 회색·색깔이다)
            col = max(sps, key=lambda sp: len(sp.text.strip())).color
            rgb = ((col >> 16) & 255, (col >> 8) & 255, col & 255)
            if not fill or any(abs(f * 255 - c) > 20 for f, c in zip(fill, rgb)):
                continue
            d = abs(gy - (ln.bbox[1] + ln.bbox[3]) / 2)
            if best is None or d < best[0]:
                best = (d, ln)
        if best is None:
            continue
        ln = best[1]
        out, done = [], False
        for sp in ln.spans:
            if done:
                out.append(sp)
                continue
            if sp.bbox[0] >= gx:  # 이 조각 앞
                out += [_glyph_span(sp, g), sp]
                done = True
                continue
            if not sp.chars or sp.chars[-1][1] <= gx:  # 이 조각 뒤(다음 조각에서 정한다)
                out.append(sp)
                continue
            # 이 조각 안에 들어간다: 기호 앞 글자 수만큼에서 나눈다(뒤따르는 공백은 앞 조각에)
            k = sum(1 for x0, x1 in sp.chars if (x0 + x1) / 2 < gx)
            i, seen = 0, 0
            while i < len(sp.text) and seen < k:
                seen += not sp.text[i].isspace()
                i += 1
            while i < len(sp.text) and sp.text[i].isspace():
                i += 1
            left, right = sp.text[:i], sp.text[i:]
            if left:
                out.append(dataclasses.replace(sp, text=left, chars=sp.chars[:k], bbox=(sp.bbox[0], sp.bbox[1], max(sp.chars[k - 1][1] if k else sp.bbox[0], sp.bbox[0]), sp.bbox[3]), cxs=()))
            out.append(_glyph_span(sp, g))
            if right:
                rx = sp.chars[k][0] if k < len(sp.chars) else g[2]
                out.append(dataclasses.replace(sp, text=right, chars=sp.chars[k:], bbox=(rx, sp.bbox[1], sp.bbox[2], sp.bbox[3]), origin=(rx, sp.origin[1]), cxs=()))
            done = True
        if not done:
            out.append(_glyph_span(ln.spans[-1], g))
        ln.spans = out
        ln.bbox = _union([ln.bbox, g])
        occupied.append(g)


def _glyph_span(ref: Span, g: tuple) -> Span:
    """선 그림 기호 g를 글자 정보 없는 기호(□) 한 글자 조각으로(글꼴·크기·기준선은 옆 조각 ref를 따른다)"""
    return Span(text="□", font=ref.font, size=ref.size, flags=ref.flags | DRAWN_GLYPH, bbox=tuple(g), origin=(g[0], ref.origin[1]), chars=((g[0], g[2]),), color=ref.color)


def _drop_radical_bars(lines: list) -> list:
    """근호의 윗줄을 뺀다: 확장 글꼴(Elsevier AdvP4C4E46 등)은 √ 위 가로줄을 아주 좁은 조각 글자('f', '#')를 이어 그려,
    글자로 두면 'ff] ff] ff'가 찍히고 √와 근호 안 글자가 다른 줄로 갈린다. √ 오른쪽 끝에서 이어지는, 글자 폭이 0.22배(글자 크기)
    이하인 조각만 뺀다(근호 안의 보통 글자는 그보다 넓다)."""
    roots = [sp.bbox for ln in lines for sp in ln.spans if sp.text.strip() == "√"]
    if not roots:
        return lines
    narrow = lambda sp: bool(sp.text.strip()) and len(sp.chars) == len(sp.text.replace(" ", "")) and all(x1 - x0 <= 0.22 * sp.size for x0, x1 in sp.chars)  # noqa: E731
    ends = [[r[2], r] for r in roots]
    drop = set()
    for sp in sorted((sp for ln in lines for sp in ln.spans if narrow(sp)), key=lambda sp: sp.bbox[0]):
        for e in ends:
            r = e[1]
            ov = min(sp.bbox[3], r[3]) - max(sp.bbox[1], r[1])
            if abs(sp.bbox[0] - e[0]) <= 1.0 and ov >= 0.5 * min(sp.bbox[3] - sp.bbox[1], r[3] - r[1]):
                drop.add(id(sp))
                e[0] = max(e[0], sp.bbox[2])
                break
    if not drop:
        return lines
    out = []
    for ln in lines:
        keep = [sp for sp in ln.spans if id(sp) not in drop]
        if len(keep) == len(ln.spans):
            out.append(ln)
        elif keep and "".join(sp.text for sp in keep).strip():
            out.append(Line(bbox=_union([sp.bbox for sp in keep]), spans=keep, dir=ln.dir))
    return out


def _ink_top(page, x0: float, x1: float, ybot: float, ylim: float, gap: float) -> Optional[float]:
    """쪽의 [x0, x1] 띠에서 ybot부터 위로 잉크가 이어진 맨 윗줄의 y(빈 줄이 gap 넘게 이어지면 멈춘다, ylim 위로는 보지 않는다)."""
    z = 6.0
    try:
        pix = page.get_pixmap(clip=pymupdf.Rect(x0, ylim, x1, ybot), matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
    except Exception:
        return None
    w, h, smp = pix.width, pix.height, pix.samples
    top = None
    blank = 0
    for y in range(h - 1, -1, -1):
        if min(smp[y * w : (y + 1) * w], default=255) < 140:
            top = y
            blank = 0
        elif top is not None:
            blank += 1
            if blank / z > gap:
                break
    return None if top is None else ylim + top / z
