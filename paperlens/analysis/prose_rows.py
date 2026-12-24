"""줄을 행으로 묶고, 그 행이 문장인지 따로 놓인 식인지 가리기."""

from __future__ import annotations

import re

from .common import _line_text
from .font_maps import _is_math_font
from .rich_text import _M_RE, assemble_line, plain_from_rich

_PROSE_TOKEN_RE = re.compile(r"[A-Za-z]+|[가-힣]+")
# 문장에 흔히 나오는 기능어(이런 낱말이 섞여 있어야 '문장'으로 본다)
_FUNC_WORDS = {
    "the", "of", "and", "is", "are", "where", "which", "that", "with", "for", "to", "in", "by", "as", "be", "this",
    "we", "it", "on", "an", "from", "at", "its", "or", "can", "has", "have", "was", "were", "these", "those", "their",
    "such", "then", "thus", "here", "there", "between", "into", "each", "not", "also", "when", "our", "us", "let",
    "since", "hence", "therefore", "so", "who", "whose", "while", "than", "both", "any", "some", "may", "will",
    "would", "should", "must", "been", "being", "they", "them", "one", "other", "only", "same", "very", "more",
    "most", "about", "after", "before", "under", "over", "through", "same", "but", "however", "because", "called",
    "follows", "following", "given", "obtain", "obtained", "defined", "denotes", "denote", "denoted", "represents",
}
# 수식에 낱말처럼 나오는 함수·연산 이름
_MATH_NAMES = {
    "log", "exp", "sin", "cos", "tan", "sec", "csc", "cot", "max", "min", "lim", "det", "sup", "inf", "arg", "argmin",
    "argmax", "mod", "tr", "trace", "diag", "sgn", "sign", "var", "cov", "erf", "erfc", "deg", "dim", "ker", "rank",
    "span", "sinh", "cosh", "tanh", "arcsin", "arccos", "arctan", "real", "imag", "vec", "vect", "rms", "std", "const",
    "grad", "div", "curl", "rot", "sinc", "floor", "ceil", "gcd", "lcm", "otherwise", "approx", "abs", "proj", "null",
}
_VOWEL_RE = re.compile(r"[aeiouy]", re.I)


def _rows_of(lines: list) -> list[list]:
    """줄을 행으로 묶는다(식과 식 번호처럼 같은 높이의 줄은 한 행)"""
    rows: list[list] = []
    for ln in sorted(lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])):
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        if rows:
            r0 = min(l.bbox[1] for l in rows[-1])
            r1 = max(l.bbox[3] for l in rows[-1])
            if min(ln.bbox[3], r1) - max(ln.bbox[1], r0) > 0.5 * min(h, r1 - r0):
                rows[-1].append(ln)
                continue
        rows.append([ln])
    return rows


def _row_prose_stats(lines: list) -> tuple[int, int, int, int]:
    """(기능어 수, 낱말 수, 낱말 글자 수, 공백 아닌 글자 수). 수식 글꼴의 글자는 낱말로 세지 않는다."""
    stop = words = pchars = nonsp = 0
    # 행의 본문 글자 크기: 그 크기 이상의 글자가 행의 1/4 넘게 되는 가장 큰 크기(첨자가 더 많은 식 행, 큰 ∑ 하나가 낀 문장 행 모두에서)
    sized = sorted(((sp.size, len(sp.text.strip())) for ln in lines for sp in ln.spans if sp.text.strip()), reverse=True)
    total, acc, main = sum(n for _z, n in sized), 0, 0.0
    for z, n in sized:
        acc += n
        if acc >= 0.25 * total:
            main = z
            break
    for ln in lines:
        for sp in ln.spans:
            nonsp += sum(1 for c in sp.text if not c.isspace())
            # 첨자로 쓴 이름표(f^int, H^Base)는 문장의 낱말이 아니다
            if _is_math_font(sp.font) or sp.size < 0.86 * main:
                continue
            for t in _PROSE_TOKEN_RE.findall(sp.text):
                lo = t.lower()
                if "가" <= t[0] <= "힣":
                    if len(t) < 2:
                        continue
                    stop += 1  # 한국어 낱말은 조사가 붙어 있어 낱말마다 문장의 증거로 센다
                elif lo in _FUNC_WORDS:
                    stop += 1
                elif lo in _MATH_NAMES or not _VOWEL_RE.search(t):
                    continue
                elif not ((t.islower() and len(t) >= 3) or (len(t) >= 4 and t[0].isupper() and t[1:].islower())):
                    continue
                words += 1
                pchars += len(t)
    return stop, words, pchars, nonsp


def _pure_words(row: list) -> bool:
    """낱말과 문장 부호뿐인 행('and', 'where:', 'weight.', 'for bilinear elements it becomes'): 수식 상자에 들어 있어도 글이다.
    기능어가 있거나 문장 부호로 끝나야 한다(함수 이름 'max', 변수 이름표만 있는 행은 아니다)."""
    text = " ".join(_line_text(l) for l in row).strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z ,.:;’'\-]*", text) or any(_is_math_font(sp.font) for l in row for sp in l.spans if sp.text.strip()):
        return False
    toks = [t.lower() for t in _PROSE_TOKEN_RE.findall(text)]
    return all(len(t) >= 2 and t not in _MATH_NAMES for t in toks) and (any(t in _FUNC_WORDS for t in toks) or text[-1] in ".:,;")


_RELATIONS = set("=≠<>≤≥≈≡≃≅∼∝≪≫∈⊂⊆→↦")
_EQNUM_TAIL_RE = re.compile(r"\((?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,3})*[a-z]?\)$")


def _row_chars(row: list) -> list:
    """행(줄 목록)의 공백 아닌 글자들 (글자, x0, x1, 글꼴 크기, 수식 글꼴인가) — x 순서"""
    out = []
    for ln in row:
        for sp in ln.spans:
            nonsp = [c for c in sp.text if not c.isspace()]
            if not nonsp:
                continue
            if sp.chars and len(sp.chars) == len(nonsp):
                xs = list(sp.chars)
            else:
                w = (sp.bbox[2] - sp.bbox[0]) / len(nonsp)
                xs = [(sp.bbox[0] + k * w, sp.bbox[0] + (k + 1) * w) for k in range(len(nonsp))]
            mf = _is_math_font(sp.font)
            out.extend((c, x[0], x[1], sp.size, mf) for c, x in zip(nonsp, xs))
    out.sort(key=lambda t: (t[1] + t[2]) / 2)
    return out


def _display_row(row: list, col_right: float) -> tuple[bool, bool]:
    """(번호 붙은 식 행인가, 낱말 없는 수식 행인가).
    번호 붙은 식 행: 오른쪽 끝(단의 오른쪽 끝 근처)에 떨어져 있는 '(13)' 같은 번호와, 거의 수식으로만 된 나머지."""
    chars = _row_chars(row)
    # 글자·숫자 없이 기호만 있는 행(따로 뽑힌 적분 기호·큰 괄호, 글자 정보 없는 □)은 수식 행이다
    if chars and not any(c[0].isalnum() for c in chars):
        return False, True
    if len(chars) < 2:
        return False, False
    stop, words, _pc, _ns = _row_prose_stats(row)
    rich, plain = assemble_line([sp for ln in row for sp in ln.spans])
    in_math = sum(len(plain_from_rich(m)) - plain_from_rich(m).count(" ") for m in _M_RE.findall(rich))
    letters = sum(1 for c in chars if c[0].isalpha())
    fs = max((c[3] for c in chars), default=10.0)
    joined = "".join(c[0] for c in chars)
    m = _EQNUM_TAIL_RE.search(joined)
    numbered = False
    if m and stop <= 1 and words <= 1:
        k = len(joined) - len(m.group(0))
        body = chars[:k]
        num = chars[k:]
        if len(body) >= 3:
            gap = num[0][1] - max(c[2] for c in body)
            near_right = num[-1][2] >= col_right - 2.5 * fs
            # 변수를 본문 글꼴(굵은 글씨 등)로 짠 논문은 수식 글꼴 글자가 적다: 낱말이 거의 없고(위에서 걸렀다) 등호·부등호가 있으면 식이다
            mathy = in_math >= 0.5 * len(body) or sum(1 for c in body if c[4]) >= 0.5 * len(body) or any(c[0] in _RELATIONS for c in body)
            numbered = gap >= 1.2 * fs and near_right and mathy
    math_only = stop == 0 and words == 0 and len(chars) >= 2 and (in_math >= 0.6 * len(chars) or (letters <= 1 and in_math > 0))
    return numbered, math_only
