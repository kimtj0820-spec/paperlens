"""줄을 글로 조립하기: 수식(<m>)·첨자(<sup>/<sub>) 표시, 글 속 수식의 자리, 줄 끝 하이픈."""

from __future__ import annotations

import collections
import difflib
import re
import unicodedata
from typing import Optional

from .common import BRACKET_MARKS, Box, DRAWN_GLYPH, Span, _ACCENT_SOLO, _line_main
from .font_maps import FONT_CHAR_MAPS, FONT_SUPERSCRIPT, _is_math_font, _map_math_letters, _pua_box, _strip_subset

MATH_CHARS = set(
    "∑∏∐∫∬∭∮∂∇∞≤≥≦≧≪≫≠≈≡≢∼≃≅≍∝±∓×÷⋅∘∗⋆√∛∈∉∋∌⊂⊃⊆⊇⊊⊋∪∩⋃⋂∧∨¬∀∃∄∅→←↔⇒⇐⇔↦↪⟶⟹⊕⊖⊗⊙⊥∥∠′″‖"
    "⌊⌋⌈⌉⟨⟩ℝℕℤℚℂℙ𝔼ℓ∆ΔΣΠΩΓΘΛΞΦΨ∖ℏ⊤⊢⊨≺≻⪯⪰∣∤⊎⊓⊔⊑⊒"
    "αβγδεϵζηθϑικλμνξπϖρϱσςτυφϕχψω"
    "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭‖‾χ"
)
MATH_JOIN_RE = re.compile(r"^[\s0-9()\[\]{}=+\-−–,.;:/|<>!'′*^_~]+$")
BULLETS = set("•●○◦▪▫■□◆◇►▶‣⁃∙·–—-*")


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# 2단계: 텍스트 조립 (수식/첨자 표시, 하이픈 처리)
# ---------------------------------------------------------------------------


def _script_of(sp: Span, main_size: float, main_base: float) -> str:
    """위/아래 첨자 판정. 글자 크기와 기준선 위치를 우선한다.

    MuPDF의 superscript 표시(flags)는 '앞 글자보다 기준선이 높다'는 뜻이라서, 아래 첨자(Λ_d) 바로 뒤에
    오는 보통 크기의 본문 단어에도 붙는다. 그래서 보통 크기 글자는 실제로 기준선이 올라가 있을 때만
    위 첨자로 본다."""
    if (sp.bbox[3] - sp.bbox[1]) > 1.6 * max(main_size, 1.0):
        return ""  # 문단 첫 글자를 크게 쓴 장식 글자(드롭캡)는 첨자가 아니다
    raised = sp.origin[1] < main_base - 0.12 * main_size
    lowered = sp.origin[1] > main_base + 0.08 * main_size
    if sp.size < 0.86 * main_size:
        if raised:
            return "sup"
        if lowered:
            return "sub"
        if sp.flags & FONT_SUPERSCRIPT:
            return "sup"
        return ""
    if (sp.flags & FONT_SUPERSCRIPT) and raised:
        return "sup"
    return ""


NOT_MATH_TOKENS = {"§", "¶", "†", "‡", "•", "·", "∗", "*", "©", "®", "™"}
MATHY_EXTRA = set("()[]{}=+-−,.0123456789'′ ")
MATH_WORDS = {
    "log", "ln", "exp", "max", "min", "sup", "inf", "lim", "sin", "cos", "tan", "det", "tr", "arg",
    "argmax", "argmin", "mod", "pr", "var", "cov", "dim", "rank", "diag", "sgn", "sign", "softmax",
    "relu", "tanh", "sigmoid", "deg", "gcd", "ker", "im", "span", "poly", "polylog", "o", "e", "d",
}


def _is_mathy_text(t: str) -> bool:
    s = "".join(c for c in t.strip() if c not in _ACCENT_SOLO)  # 글자 앞에 끼운 악센트(¯α)는 판단에서 뺀다
    if not s or s in NOT_MATH_TOKENS:
        return False
    if not any(c in MATH_CHARS for c in s):
        return False
    return all((c in MATH_CHARS) or (c in MATHY_EXTRA) or c.isspace() for c in s) and len(s) <= 12


ACCENT_MAP = {
    "´": "́", "`": "̀", "¨": "̈", "ˆ": "̂", "˜": "̃", "¸": "̧",
    "˚": "̊", "ˇ": "̌", "˘": "̆", "¯": "̄", "˙": "̇", "˝": "̋",
}
_ACCENT_BEFORE_RE = re.compile(r"(?:<sup>)?([´`¨ˆ˜˚ˇ˘¯˙˝])(?:</sup>)?\s?([A-Za-zıȷ])")
_CEDILLA_AFTER_RE = re.compile(r"([cCsStT])\s?[¸‚]")  # ('Sec‚gin': 아래 따옴표 모양으로 찍힌 세디유도)
# 참고문헌 번호 '[7]', '[2,17]', '[3–5]'(뒤 문장부호는 붙어도 됨)와, 그 앞 수식이 이것으로 끝나면 구간 '[1, 2]'로 보는 연산자
_CITE_RE = re.compile(r"^\[[1-9]\d{0,2}(?:\s*[,–-]\s*[1-9]\d{0,2})*\][.,;:)]*$")
_CITE_AFTER_OP = set("=∈∉⊂⊆⊃⊇<>≤≥≪≫+−-×⋅·∙*/,;:([{|→↦≈≡∼")
_CITE_DASHES = {"–", "—", "-", "‐", "‑"}  # 번호 범위의 대시(수식 글꼴로 들어 있기도 하다)
_CLOSE_FOR = {")": "(", "]": "[", "}": "{"}
_OPEN_FOR = {"(": ")", "[": "]", "{": "}"}


def _compose(letter: str, accent: str) -> str:
    base = {"ı": "i", "ȷ": "j"}.get(letter, letter)
    return unicodedata.normalize("NFC", base + ACCENT_MAP[accent])


def fix_text(s: str) -> str:
    """TeX식 분리 악센트(´e → é), 부정 기호(̸= → ≠) 등을 정리한다."""
    s = _ACCENT_BEFORE_RE.sub(lambda m: _compose(m.group(2), m.group(1)), s)
    s = _CEDILLA_AFTER_RE.sub(lambda m: _compose(m.group(1), "¸"), s)
    s = re.sub(r"̸\s?=", "≠", s)
    s = re.sub(r"̸\s?∈", "∉", s)
    s = re.sub(r"̸\s?≡", "≢", s)
    s = re.sub(r"̸\s?⊂", "⊄", s)
    s = s.replace("̸", "")
    # 낱말 안에서 모음 앞에 낀 글자 정보 없는 기호는 그 모음의 악센트다('Lo□eve', 'Poincar□e'). 어떤 악센트인지 알 수 없어 뺀다
    # (그대로 두면 번역이 'Loèeve'처럼 악센트 글자를 하나 더 만든다)
    s = re.sub(r"(?<=[A-Za-z]{2})□(?=[aeiou][a-z])|(?<=[a-z]{2})□(?=[aeiou]\b)", "", s)
    # 줄 끝 소프트 하이픈(U+00AD)으로 나뉜 낱말은 잇는다('in\u00ad dustry', 'Percep\u00ad tron')
    # (줄 끝의 소프트 하이픈은 남겨 두고 줄을 이을 때 뺀다: assemble_box_text)
    s = re.sub(r"(?<=[A-Za-z])\u00ad\s*(?=[a-z])", "", s)
    s = re.sub(r"\u00ad(?!\s*$)", "", s)
    return s


def _balance_math(body: str) -> tuple[str, str, str]:
    lead = trail = ""
    while body and body[-1] in _CLOSE_FOR and body.count(body[-1]) > body.count(_CLOSE_FOR[body[-1]]):
        trail = body[-1] + trail
        body = body[:-1].rstrip()
    while body and body[0] in _OPEN_FOR and body.count(body[0]) > body.count(_OPEN_FOR[body[0]]):
        lead += body[0]
        body = body[1:].lstrip()
    m = re.search(r"([,.;:]+|[-–])$", body)
    if m and not body.endswith("...") and not re.search(r"&(?:lt|gt|amp);$", body):
        trail = m.group(1) + trail
        body = body[: -len(m.group(1))].rstrip()
    # 앞에 붙은 쉼표('<m>, 106–121</m>')는 밖으로: 수식은 쉼표로 시작하지 않는다
    m = re.match(r"[,;]\s*", body)
    if m and lead == "":
        lead, body = m.group(0), body[m.end() :]
    return lead, body, trail


_M_RE = re.compile(r"<m>(.*?)</m>", re.S)
_GREEK_GLUE_RE = re.compile(r"([ΓΔΘΛΞΠΣΦΨΩαβγδεϵζηθϑικλμνξπϖρϱσςτυφϕχψω∆∇∂])(?=[a-z]{2,})")


_SPACE_OPEN_RE = re.compile(r"<m>((?:(?!</m>).)+?)(\s[(\[{])</m>")
_OPEN_TAIL_RE = re.compile(r"<m>((?:(?!</m>).)*?[(\[{])</m>(\s?)([A-Za-z0-9·]{1,2})\s?([)\]}])")


def _absorb_brackets(s: str) -> str:
    """'<m>f(x</m>)' → '<m>f(x)</m>', '(<m>x)</m>' → '<m>(x)</m>' 처럼 괄호 짝을 수식 안으로 맞춘다."""
    # 여는 괄호로 끝난 수식 뒤의 한두 글자와 닫는 괄호('<m>σ(</m> f)')도 수식 안으로: 그대로 두면 수식 그림 'σ('와 글자 'f)'로 갈린다
    s = _OPEN_TAIL_RE.sub(lambda m: f"<m>{m.group(1)}{m.group(3)}{m.group(4)}</m>" if _OPEN_FOR[m.group(1)[-1]] == m.group(4) else m.group(0), s)
    # 그러고도 빈칸 뒤 짝 없이 끝에 남은 여는 괄호('(N/m) <m>∣ (</m>N s/m)')는 밖으로
    s = _SPACE_OPEN_RE.sub(lambda m: f"<m>{m.group(1)}</m>{m.group(2)}" if m.group(1).count(m.group(2)[-1]) >= m.group(1).count(_OPEN_FOR[m.group(2)[-1]]) else m.group(0), s)
    for _ in range(3):
        changed = False

        def fix(m):
            nonlocal changed
            inner = m.group(1)
            after = s_ref[m.end() : m.end() + 1]
            before = s_ref[m.start() - 1 : m.start()] if m.start() > 0 else ""
            res = m.group(0)
            for o, c in (("(", ")"), ("[", "]"), ("{", "}")):
                if inner.count(o) > inner.count(c) and after == c:
                    res = f"<m>{inner}{c}</m>\x00"
                    changed = True
                    break
                if inner.count(c) > inner.count(o) and before == o:
                    res = f"\x01<m>{o}{inner}</m>"
                    changed = True
                    break
            return res

        s_ref = s
        s2 = _M_RE.sub(fix, s)
        # \x00: 바로 뒤 닫는 괄호 제거, \x01: 바로 앞 여는 괄호 제거
        s2 = re.sub(r"\x00[)\]}]", "", s2)
        s2 = re.sub(r"[(\[{]\x01", "", s2)
        s2 = s2.replace("\x00", "").replace("\x01", "")
        s = s2
        if not changed:
            break
    return s


def assemble_line(spans: list[Span]) -> tuple[str, str]:
    """한 줄을 (마크업 텍스트, 일반 텍스트)로 조립한다.

    마크업: <m>문장 속 수식</m>, <sup>위첨자</sup>, <sub>아래첨자</sub>. 나머지는 HTML 이스케이프.
    """
    rich, plain, _, _, _ = assemble_line_ex(spans)
    return rich, plain


def _char_boxes(sp: Span, t: str) -> list:
    """조각 글 t의 공백이 아닌 글자마다 (글자, x0, y0, x1, y1). 글자 위치가 있으면 정확한 값을 쓴다."""
    n = sum(1 for c in t if not c.isspace())
    if not n:
        return []
    y0, y1 = sp.bbox[1], sp.bbox[3]
    if y1 - y0 < 0.8 * sp.size and sp.origin[1] - y0 > 0.3 * sp.size:
        # PDF에 높이를 낮게 적은 글꼴(NewTXMI 0.45배: θ 윗부분이 잘린다)은 보통 글자 높이까지. 기준선이 상자 위 끝인 큰 기호 글꼴(CMEX)은 빼고
        y0, y1 = min(y0, sp.origin[1] - 0.75 * sp.size), max(y1, sp.origin[1] + 0.25 * sp.size)
    exact = sp.cxs if len(sp.cxs) == n else (sp.chars if len(sp.chars) == n else None)
    if exact:
        out = []
        it = iter(exact)
        for c in t:
            if c.isspace():
                continue
            a, b = next(it)
            out.append((c, a, y0, b, y1))
        return out
    total = max(len(t), 1)
    x0, x1 = sp.bbox[0], sp.bbox[2]
    out = []
    for i, c in enumerate(t):
        if c.isspace():
            continue
        out.append((c, x0 + (x1 - x0) * i / total, y0, x0 + (x1 - x0) * (i + 1) / total, y1))
    return out


_RICH_TOKEN_RE = re.compile(r"<(/?)(m|sup|sub)>|&lt;|&gt;|&amp;|[\s\S]")


def _math_hits(rich: str, seq_chars: list, repair: bool = False) -> tuple[list, list]:
    """마크업의 <m>…</m> 조각마다(그리고 수식 밖 □마다) 대응하는 원문 글자들의 번호(seq_chars 안의 위치) 목록.

    조립 과정에서 괄호·문장부호가 수식 안팎으로 옮겨지거나 악센트가 합쳐지므로, 화면 글자 순서와
    원래 글자 순서를 맞춰 본다(difflib).
    repair=True: 순서가 뒤바뀌어(예: T의 위·아래 첨자가 섞여 추출됨) 하나도 맞춰지지 않은 조각은 앞뒤에 맞춰진
    글자 근처에서, 그래도 없으면 어디에도 맞춰지지 않은 글자들 중에서 같은 글자를 찾는다(예전 분석 결과용)."""
    rich_chars: list[str] = []
    rich_piece: list[int] = []
    piece = -1
    bare = 0
    in_m = False
    for m in _RICH_TOKEN_RE.finditer(rich):
        tok = m.group(0)
        if m.group(2):
            if m.group(2) == "m":
                if m.group(1):
                    in_m = False
                else:
                    in_m = True
                    piece += 1
            continue
        ch = {"&lt;": "<", "&gt;": ">", "&amp;": "&"}.get(tok, tok)
        if ch.isspace():
            continue
        rich_chars.append(ch)
        if in_m:
            rich_piece.append(piece)
        elif ch == "□":
            rich_piece.append(-2 - bare)  # 수식 밖의 □: -2, -3, …
            bare += 1
        else:
            rich_piece.append(-1)
    hits: list = [[] for _ in range(piece + 1)]
    bare_hits: list = [[] for _ in range(bare)]
    if (piece < 0 and not bare) or not seq_chars:
        return hits, bare_hits
    sm = difflib.SequenceMatcher(None, rich_chars, list(seq_chars), autojunk=False)
    mapped: dict = {}  # 마크업 글자 번호 → 원문 글자 번호들(repair용)
    for tag, a0, a1, b0, b1 in sm.get_opcodes():
        if tag in ("insert", "delete"):
            continue
        for k in range(a0, a1):
            p = rich_piece[k]
            if p == -1 and not repair:
                continue
            if tag == "equal" or (a1 - a0) == (b1 - b0):
                idxs = [b0 + (k - a0)]
            else:
                lo = b0 + (k - a0) * (b1 - b0) // (a1 - a0)
                hi = b0 + (k - a0 + 1) * (b1 - b0) // (a1 - a0)
                idxs = list(range(lo, max(hi, lo + 1)))
            if repair:
                mapped[k] = idxs
            if p != -1:
                (hits[p] if p >= 0 else bare_hits[-2 - p]).extend(idxs)
    if repair:
        _repair_hits(rich_chars, rich_piece, list(seq_chars), mapped, hits, bare_hits)
    return hits, bare_hits


def _repair_hits(rich_chars: list, rich_piece: list, seq: list, mapped: dict, hits: list, bare_hits: list) -> None:
    """_math_hits의 repair: 맞춰진 글자가 하나도 없는 조각의 글자를 찾는다."""
    taken = {j for idxs in mapped.values() for j in idxs}
    n = len(seq)
    for target, sign in ((hits, 1), (bare_hits, -1)):
        for q, h in enumerate(target):
            if h:
                continue
            code = q if sign == 1 else -2 - q
            ks = [k for k, p in enumerate(rich_piece) if p == code]
            if not ks:
                continue
            chars = [rich_chars[k] for k in ks]
            before = [j for k in range(ks[0] - 1, -1, -1) if k in mapped for j in mapped[k]][:1]
            after = [j for k in range(ks[-1] + 1, len(rich_chars)) if k in mapped for j in mapped[k]][:1]
            a = before[0] if before else -1
            b = after[0] if after else n
            mid = (a + b) / 2
            # 1) 앞뒤에 맞춰진 글자 근처(약간 넘는 범위까지)에서 같은 글자
            lo, hi = max(0, min(a, b) - 8), min(n, max(a, b) + 9)
            found: list = []
            for ch in chars:
                cands = [j for j in range(lo, hi) if seq[j] == ch and j not in taken and j not in found]
                if cands:
                    found.append(min(cands, key=lambda j: abs(j - mid)))
            if len(found) * 2 < len(chars):
                found = []
            # 2) 그래도 없으면(2글자 이상인 조각만) 맞춰지지 않은 글자들이 이어진 곳에서 같은 글자 줄을 찾는다
            if not found and len(chars) >= 2:
                want = "".join(chars)
                best = None
                j = 0
                while j < n:
                    if j in taken:
                        j += 1
                        continue
                    run = []
                    while j < n and j not in taken:
                        run.append(j)
                        j += 1
                    txt = "".join(seq[i] for i in run)
                    pos = txt.find(want)
                    while pos >= 0:
                        start = run[pos]
                        if best is None or abs(start - mid) < abs(best - mid):
                            best = start
                        pos = txt.find(want, pos + 1)
                if best is not None:
                    found = list(range(best, best + len(chars)))
            if found:
                target[q] = sorted(found)
                taken.update(found)


# 글자 상자(글꼴 정보로 정한 높이)보다 실제 모양이 훨씬 큰 기호들(근호·합·적분 등)
_TALL_MATH = set("√∛∜∑∏∐∫∬∭∮∯∰⋃⋂⋁⋀⨁⨂⨀")


def _extend_tall(b: list, chars, base: Optional[float], size: Optional[float]) -> None:
    """근호(√)처럼 글자 상자보다 크게 그려지는 기호가 든 조각은 그림이 잘리지 않도록 줄 높이만큼 넓힌다
    (위아래 줄을 물지 않게 하는 것은 그다음의 _clamp_to_rows가 맡는다)."""
    if base is None or not size:
        return
    chars = list(chars)
    if any(c in _TALL_MATH for c in chars):
        b[1] = min(b[1], base - 0.9 * size)
        b[3] = max(b[3], base + 0.25 * size)
    # 글자 위에 얹힌 악센트(R̂의 모자, M̃의 물결, k̄의 윗줄)는 글자 상자 위에 그려진다: 줄 상자가 낮은 글꼴에서는 그림이 악센트 없이 잘린다
    if any(c in _ACCENT_SOLO or 0x0300 <= ord(c) < 0x0370 or 0x20D0 <= ord(c) <= 0x20FF or (c.isalpha() and len(unicodedata.normalize("NFD", c)) > 1) for c in chars):
        b[1] = min(b[1], base - 1.15 * size)  # 대문자 위의 물결(M̃)은 기준선 위 1.0배를 넘는다. 윗줄을 물지 않게 하는 것은 _clamp_to_rows


def _math_boxes(rich: str, char_seq: list, base: Optional[float] = None, size: Optional[float] = None) -> tuple[list, list]:
    """줄의 마크업에서 <m>…</m> 조각마다 원문 위치(x0, y0, x1, y1)를 찾는다(못 찾으면 None).
    수식 밖에 홀로 있는 □(글자 정보가 없는 기호)의 위치도 순서대로 따로 돌려준다."""
    hits, bare_hits = _math_hits(rich, [c[0] for c in char_seq])
    pieces = [plain_from_rich(m) for m in _M_RE.findall(rich)]

    def union(idxs, text=""):
        b = None
        for j in idxs:
            _, x0, y0, x1, y1 = char_seq[j][:5]
            b = [x0, y0, x1, y1] if b is None else [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
        if b is not None:
            _extend_tall(b, [char_seq[j][0] for j in idxs] + list(text), base, size)
            # 조각 바로 뒤에 붙은 문장 부호(원문 문장의 쉼표·마침표)는 그림에 넣지 않는다: 글자 상자가 조금 겹쳐 있어 그림 끝에
            # 쉼표 조각이 찍힌다('N > 1,인 경우'). 화면에서 그림을 자를 때 옆으로 넓히는 0.3pt(mathimg.ts의 PAD_X)만큼 더 뺀다
            inside = set(idxs)
            for j, c in enumerate(char_seq):
                if j not in inside and c[0] in ",.;:" and b[2] - 1.0 <= c[1] <= b[2] + 0.6 and c[2] > b[2]:
                    b[2] = min(b[2], c[1] - 0.3)
        return b

    return [union(h, pieces[i] if i < len(pieces) else "") for i, h in enumerate(hits)], [union(h) for h in bare_hits]


_MATH_WORD_RE = re.compile(r"<(/?)m>|\s+|[^<\s]+|<")
# 화면(accents.ts)과 같은 규칙: 한 글자 기호와 첨자 사이의 빈칸(N <sup>s</sup> <sub>d</sub>)은 붙여서 한 낱말로 본다
_JOIN_SCRIPT_RES = [
    (re.compile(r"(^|[^A-Za-zΑ-ω])([A-Za-zΑ-ω][̀-ͯ]?) (?=<su[bp]>)"), r"\1\2"),
    (re.compile(r"(^|[^A-Za-zΑ-ω])([A-Za-zΑ-ω][̀-ͯ]?) (?=<m>\s*<su[bp]>)"), r"\1\2"),
    (re.compile(r"(</su[bp]>) (?=<su[bp]>)"), r"\1"),
]


def _math_words(rich: str) -> tuple[str, list]:
    """줄 마크업에서 수식이 든 낱말마다 통째로 <m>…</m>로 감싼 마크업과, 낱말마다 열쇠(빈칸을 뺀 글).

    낱말은 빈칸으로 나뉜 한 덩어리다(수식 조각 안의 빈칸은 낱말 안). 수식 조각(<m>)이 든 낱말, 또는 첨자가 붙은
    짧은 변수(n<sub>s</sub>, C<sup>T</sup>)를 고른다. 끝의 문장부호(, . ; :)는 뺀다. 화면에서 이런 낱말을
    원문 그림 하나로 보여 준다(수식이 일부만 <m>로 잡혀 글자와 그림이 섞이고 줄 끝에서 갈라지던 것)."""
    for rx, rep in _JOIN_SCRIPT_RES:
        rich = rx.sub(rep, rich)
    parts, cur, depth = [], "", 0
    for tok in _MATH_WORD_RE.finditer(rich):
        t = tok.group(0)
        if tok.group(1) is not None:
            depth = max(0, depth + (-1 if tok.group(1) else 1))
        if t.isspace() and depth == 0:
            parts += [cur, t]
            cur = ""
        else:
            cur += t
    parts.append(cur)
    out, keys = [], []
    for w in parts:
        m = re.search(r"[,.;:]+$", w)
        core, trail = (w[: m.start()], m.group(0)) if m else (w, "")
        base_txt = plain_from_rich(re.sub(r"<(su[bp])>[\s\S]*?</\1>", "", core)).strip()
        if core.strip() and ("<m>" in core or (re.search(r"<su[bp]>", core) and len(base_txt) <= 3 and re.search(r"[^\W\d_]", base_txt))):
            body = re.sub(r"</?m>", "", core)
            out.append(f"<m>{body}</m>{trail}")
            keys.append(re.sub(r"\s+", "", plain_from_rich(body)))
        else:
            out.append(w)
    return "".join(out), keys


def assemble_line_ex(spans: list[Span]) -> tuple[str, str, list, list, list]:
    """assemble_line과 같고, <m> 조각마다 원문 위치 [x0, y0, x1, y1, 기준선, 글자 크기](또는 None)와
    수식 밖 □마다 같은 형식의 위치, 수식이 든 낱말마다 [x0, y0, x1, y1, 기준선, 글자 크기, 열쇠](_math_words)도 돌려준다."""
    if not spans:
        return "", "", [], [], []
    rich, pl, char_seq, main_base, main_size = _assemble_line_core(spans)
    boxes: list = []
    bare: list = []
    words: list = []
    if "<m>" in rich or "□" in rich:
        mb, ub = _math_boxes(rich, char_seq, main_base, main_size)
        boxes = [None if b is None else [b[0], b[1], b[2], b[3], main_base, main_size] for b in mb]
        bare = [None if b is None else [b[0], b[1], b[2], b[3], main_base, main_size] for b in ub]
    if "<m>" in rich or "<su" in rich:
        wide, keys = _math_words(rich)
        if keys:
            wb, _ = _math_boxes(wide, char_seq, main_base, main_size)
            words = [[b[0], b[1], b[2], b[3], main_base, main_size, k] for b, k in zip(wb, keys) if b is not None and k]
    words += _bold_letters(spans, main_size, main_base)
    return rich, pl, boxes, bare, words


_BOLD_FONT_RE = re.compile(r"(Bold|Medi|Semibold|Demi|Black|Heavy|-b$|-bi$|BoldItal)", re.I)


def _bold_letters(spans: list, main_size: float, main_base: float) -> list:
    """본문 줄 속 굵은 한 글자 변수('R is the coupling matrix'의 굵은 기울임 R)의 원문 위치 [x0, y0, x1, y1, 기준선, 크기, 글자].
    번역 글꼴은 보통 굵기라 굵은 행렬·벡터 이름이 보통 글자가 된다: 화면이 그 글자를 원문 그림으로 보여 준다(원문 글은 그대로).
    줄의 글자 대부분이 굵으면(제목·굵은 문단) 고르지 않는다."""
    bold = lambda sp: bool(sp.flags & 16) or bool(_BOLD_FONT_RE.search(_strip_subset(sp.font)))  # noqa: E731
    total = sum(len(sp.text.strip()) for sp in spans)
    nbold = sum(len(sp.text.strip()) for sp in spans if bold(sp))
    if not total or nbold > 0.3 * total:
        return []
    out = []
    for k, sp in enumerate(spans):
        t = sp.text.strip()
        if len(t) != 1 or not re.match(r"[A-Za-zΑ-Ωα-ω]", t) or not bold(sp) or _is_math_font(sp.font) or sp.size < 0.85 * main_size:
            continue
        # 낱말 속 한 글자가 아니다(앞뒤 조각이 빈칸·문장 부호로 떨어져 있다)
        prv = spans[k - 1].text if k else " "
        nxt = spans[k + 1].text if k + 1 < len(spans) else " "
        if re.search(r"[A-Za-z]$", prv) or re.match(r"[A-Za-z]", nxt):
            continue
        out.append([sp.bbox[0], sp.bbox[1], sp.bbox[2], sp.bbox[3], main_base, main_size, t])
    return out


def _tall_bracket(sp: Span, main_size: float, main_font: str) -> bool:
    """수식·확장 글꼴의 큰 괄호(본문 글꼴이 아니고 글자 상자가 본문 글자의 1.3배 넘게 높은 것). 본문 글꼴의 괄호는 아니다
    (줄 상자가 높은 글꼴의 인용 번호 '[1]'·'(Huber, 1964)'·'Table 1 (continued)'까지 수식이 되던 것)"""
    f = _strip_subset(sp.font)
    special = _is_math_font(sp.font) or f in FONT_CHAR_MAPS or "ext" in f.lower()
    return special and f != main_font and sp.bbox[3] - sp.bbox[1] >= 1.3 * max(main_size, 1)


def _assemble_line_core(spans: list[Span]) -> tuple[str, str, list, float, float]:
    """한 줄 조립: (마크업 텍스트, 일반 텍스트, 원래 순서의 글자 위치 [(글자, x0, y0, x1, y1)…], 기준선, 글자 크기)"""
    main_size, main_base = _line_main(spans)
    # 긴 span은 단어 단위로 나눈다(본문 글꼴 span 안에 'Φ(' 같은 수식 조각이 섞여 있는 경우)
    pieces: list[Span] = []
    for sp in spans:
        # 'Ωis' 처럼 그리스 문자와 영어 단어가 붙어 추출된 경우 띄어 준다
        txt = _GREEK_GLUE_RE.sub(r"\1 ", sp.text)
        if txt != sp.text:
            sp = Span(txt, sp.font, sp.size, sp.flags, sp.bbox, sp.origin, cxs=sp.cxs or sp.chars)
        # (숫자 뒤 쉼표도 따로: 'P > 300, 𝒟(P)'의 '300,'이 한 조각이면 문장 쉼표로 알아보지 못해 두 수식이 한 조각이 되었다.
        #  낱말 앞 여는 괄호도 따로: '(30 × 3 min)'의 '(30'이 문장 괄호로 빠질 때 30까지 함께 빠졌다)
        parts = [p for p in re.split(r"(\s+|(?<=\d),(?=\s|$))|(?<=\s[(\[{])(?=\S)", sp.text) if p]
        if len(parts) <= 1:
            pieces.append(sp)
            continue
        total = max(len(sp.text), 1)
        x0, x1 = sp.bbox[0], sp.bbox[2]
        exact = sp.cxs or sp.chars
        if len(exact) != sum(1 for c in sp.text if not c.isspace()):
            exact = ()
        pos = ci = 0
        for part in parts:
            a = x0 + (x1 - x0) * pos / total
            pos += len(part)
            b = x0 + (x1 - x0) * pos / total
            k = sum(1 for c in part if not c.isspace())
            cs = tuple(exact[ci : ci + k]) if exact else ()
            ci += k
            pieces.append(Span(part, sp.font, sp.size, sp.flags, (a, sp.bbox[1], b, sp.bbox[3]), sp.origin, cxs=cs))
    spans = pieces
    fc = collections.Counter()
    for sp in spans:
        fc[_strip_subset(sp.font)] += len(sp.text.strip())
    main_font = fc.most_common(1)[0][0] if fc else ""
    toks = []
    char_seq: list = []
    prev_x1 = None
    for i, sp in enumerate(spans):
        t = sp.text.replace("�", "□")  # 문자 정보가 없는 기호
        # 글자 사이 간격이 넓은데 공백 문자가 없으면 공백을 넣는다
        if prev_x1 is not None and toks and t and not t[0].isspace() and not toks[-1]["t"][-1:].isspace():
            gap = sp.bbox[0] - prev_x1
            if gap > 0.18 * max(main_size, 1):
                toks.append({"t": " ", "core": False, "script": "", "math": False, "bb": None, "size": main_size})
        prev_x1 = sp.bbox[2]
        script = _script_of(sp, main_size, main_base)
        core = False
        stripped = t.strip()
        if stripped and not (stripped in BULLETS and i == 0) and stripped not in NOT_MATH_TOKENS:
            core = _is_math_font(sp.font) or _is_mathy_text(t) or bool(sp.flags & DRAWN_GLYPH) or (bool(script) and set(stripped) <= {"□"}) or any(0x20D0 <= ord(c) <= 0x20FF or c == "̲" for c in t)
            # 본문 글자보다 훨씬 높은 괄호(확장 글꼴의 큰 괄호 ']ᵀ')는 수식이다: 글자로 두면 번역 글꼴의 작은 괄호가 되어 짝인 큰 '['와 어긋난다
            tall = len(stripped) == 1 and stripped in BRACKET_MARKS and _tall_bracket(sp, main_size, main_font)
            core = core or tall
            # (첨자에 홀로 든 글자 정보 없는 기호(별표 h₊)는 수식이다: 수식 밖 □ 그림은 첨자 크기로 한 번 더 줄어 점처럼 보인다)
            # (벡터 화살표 x⃗·밑줄 M̲이 붙은 글자도 수식이다: 번역 글꼴에 그 결합 기호가 없어 □로 보인다)
        if core:
            t = _map_math_letters(t, sp.font).replace("�", "□")
        t = _pua_box(t)
        cs0 = len(char_seq)
        char_seq.extend(_char_boxes(sp, t))
        toks.append({"t": t, "core": core, "script": script, "math": core, "bb": sp.bbox, "size": sp.size, "base": sp.origin[1], "font": sp.font, "it": bool(sp.flags & 2) or bool(re.search(r"Ital|Obli", sp.font)), "cs": (cs0, len(char_seq)), "tall": core and stripped in BRACKET_MARKS and _tall_bracket(sp, main_size, main_font)})

    n = len(toks)
    # 뒤에 얹힐 글자 없이 홀로 선 악센트('an overbar (¯) denotes')는 수식으로: 글자로 두면 번역 글꼴에서 '¯'가 보이지 않아 '( )'가 된다
    for k, tk in enumerate(toks):
        if tk["core"] or tk["t"].strip() not in _ACCENT_SOLO or not tk["bb"]:
            continue
        nx = next((o for o in toks[k + 1 :] if o["t"].strip()), None)
        if nx is None or not nx["t"].strip()[0].isalpha():
            tk["core"] = tk["math"] = True
    # 위아래로 쌓인 글자(문장 속 분수·이항계수 '(d+p over p)'): 본문 기준선보다 올라간 글자 무리와 내려간 글자 무리가 가로로 겹치면
    # 둘 다 수식이다(본문 글꼴의 'd', 'p'가 글자로 남으면 수식 그림이 괄호와 '+'만 잘라 보인다). 위아래 첨자(f₂ᶦⁿᵗ)는 아니다
    def offset_runs(sign: int) -> list:
        idx = sorted((k for k, tk in enumerate(toks) if tk["bb"] and tk["t"].strip() and not tk["script"] and sign * (tk["base"] - main_base) > 0.25 * main_size),
                     key=lambda k: toks[k]["bb"][0])
        runs: list = []
        for k in idx:
            if runs and toks[k]["bb"][0] - runs[-1][1] < 0.3 * main_size:
                runs[-1][1] = max(runs[-1][1], toks[k]["bb"][2])
                runs[-1][2].append(k)
            else:
                runs.append([toks[k]["bb"][0], toks[k]["bb"][2], [k]])
        return runs

    for up in offset_runs(-1):
        for down in offset_runs(1):
            if min(up[1], down[1]) - max(up[0], down[0]) > 0:
                for k in up[2] + down[2]:
                    toks[k]["core"] = toks[k]["math"] = True
    # 수식 글꼴의 괄호·숫자만 든 조각이 산문 속에 있으면 수식이 아니다(AIP Mathematical Pi는 본문의 괄호와 연도도 수식 글꼴로 찍는다:
    # '(Ohayon and Soize, 1998; Lighthill, 1978)', 'Panneton, R. (2001). “Energy'). 수식으로 두면 연도·번호가 수식 조각으로 들어가 인용 링크가 걸리지 않는다.
    # 괄호 안쪽(여는 괄호는 오른쪽, 닫는 괄호는 왼쪽, 숫자나 '(2001)'은 양쪽)을 짝 괄호나 줄 끝까지 보아 네 글자 넘는 낱말이 있으면 산문이다.
    # 안쪽에 수식이 있거나 짝 괄호가 수식이면 그대로 두고('[0, 1]', '{30, 50}'), 둘 다 아니면 바깥쪽으로 수식이 먼저인지('d = {30') 낱말이 먼저인지('R. (2004)') 본다(줄이 바뀌어 'Hills' 없이 'et al., 2004). Concerning'만 보이기도 한다).
    # 다른 괄호·숫자 조각은 건너뛰고 본다('June 2008)'의 2008)
    brk = lambda tk: bool(tk["t"].strip()) and all(c in "()[]{}.,;: 0123456789–" for c in tk["t"]) and any(c in "()[]{}0123456789" for c in tk["t"])  # noqa: E731

    def side(i: int, step: int) -> tuple:  # (수식을 만났나(짝 괄호가 수식으로 남았나), 산문 낱말이 있나)
        opens, closes = ("([{", ")]}") if step > 0 else (")]}", "([{")
        depth, got, j, pair = 0, [], i + step, False
        while 0 <= j < n:
            o = toks[j]
            if o["core"] and not brk(o):
                return True, False
            for c in o["t"][::step]:
                if c in closes and not depth:
                    j, pair = n, step < 0 and o["core"]  # 짝 괄호: 여기까지(앞에서 정한 '{30'이 수식이면 '}'도. 뒤 짝은 아직 정하지 않았다)
                    break
                depth += (c in opens) - (c in closes)
                got.append(c if not brk(o) and not o["script"] else " ")  # 첨자(Y_Cbc)는 산문이 아니다
            got.append(" ")
            j += step if j < n else 0
        words = re.findall(r"[^\W\d_]{4,}", "".join(got[::step]))
        return pair, any(w.lower() not in MATH_WORDS for w in words)

    for i, tk in enumerate(toks):
        if tk["core"] and not tk["script"] and brk(tk) and not tk.get("tall"):
            st = tk["t"].strip()
            ins = [1] if st[0] in "([{" and st[-1] not in ")]}" else [-1] if st[-1] in ")]}" and st[0] not in "([{" else [-1, 1]
            looks = [side(i, d) for d in ins]
            if not any(m for m, _ in looks) and (any(p for _, p in looks) or (len(ins) == 1 and side(i, -ins[0])[1])):
                tk["core"] = tk["math"] = False
    # 글자 정보 없는 기호(□)가 바로 옆 글자와 가로로 반 넘게 겹치면 그 글자에 얹힌 악센트다('where Ã is'의 □와 A): 둘을 한 수식
    # 조각으로 둔다. 따로 두면 악센트만 그림으로 잘려 'Ā A'처럼 보인다
    for i, tk in enumerate(toks):
        if not (tk["t"].strip() and set(tk["t"].strip()) <= {"□"} and tk.get("bb")):
            continue
        w = max(tk["bb"][2] - tk["bb"][0], 0.1)
        # (낱말 속 악센트 'Poincar□e'는 아니다: □나 그 글자의 바깥쪽에 글자가 붙어 있다)
        alpha_end = lambda k, last: 0 <= k < n and not toks[k]["script"] and bool(toks[k]["t"]) and not toks[k]["t"][-1 if last else 0].isspace() and toks[k]["t"].strip()[-1 if last else 0:][:1].isalpha()  # noqa: E731
        for j in (i + 1, i - 1):
            o = toks[j] if 0 <= j < n else None
            d = j - i
            if alpha_end(i - d, d > 0) or alpha_end(j + d, d < 0):
                continue
            if o and o.get("bb") and re.fullmatch(r"[A-Za-zΑ-ω]", o["t"].strip()) and min(tk["bb"][2], o["bb"][2]) - max(tk["bb"][0], o["bb"][0]) >= 0.5 * w:
                o["core"] = o["math"] = tk["core"] = tk["math"] = True
                break
    # 악센트가 얹힌 한 글자 변수(k̄, M̃, R̂)는 수식이다: 글자로 두면 번역 글꼴에서 악센트가 글자 옆에 찍히고(k¯), 악센트만 따로
    # 수식 조각이 되면 번역 때 엉뚱한 글자로 옮겨 간다. 낱말 속 글자의 악센트(Poincaré, Müller)는 아니다(앞뒤에 글자가 붙어 있다)
    # (첨자는 낱말의 이어짐이 아니다: λ̄_i의 i)
    glued = lambda j, end: 0 <= j < n and not toks[j]["script"] and bool(toks[j]["t"].strip()) and toks[j]["t"].strip()[-1 if end else 0].isalpha()  # noqa: E731
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if len(s_) == 1 and s_ in _ACCENT_SOLO:
            k = next((j for j in range(i + 1, min(i + 3, n)) if toks[j]["t"].strip()), None)
            nx = toks[k]["t"].strip() if k is not None else ""
            # (글자 정보 없는 기호 □와 이미 악센트가 붙은 글자 ū도: '¯□_i' = λ̄_i, '¨ū')
            if nx and (nx[0].isalpha() or nx[0] == "□") and not nx[1:2].isalpha() and not glued(i - 1, True) and not glued(k + 1, False):
                for j in range(i, k + 1):
                    toks[j]["math"] = True
        elif len(s_) >= 2 and s_[0] in _ACCENT_SOLO and s_[1].isalpha() and not s_[2:3].isalpha() and not glued(i - 1, True) and not glued(i + 1, False):
            tk["math"] = True
    def prose_comma(i: int) -> bool:
        """본문 글꼴의 쉼표 뒤에 빈칸이 오고, 앞의 수식이 연 괄호 안이 아니다(TeX 수식 속 쉼표는 수식 글꼴).
        닫는 괄호가 붙은 쉼표·마침표('W(ξ), λ', 'α(ζ), κ̄'의 '),')도: 두 수식이 한 조각으로 묶여 번역이 나눠 쓴 조각과 짝이 없었다"""
        s = toks[i]["t"].strip()
        # ('(K̄, M): Φ'의 '):'도)
        if not re.fullmatch(r",|\d*[)\]}]+[,.;:]", s) or _is_math_font(toks[i].get("font") or "") or not (i + 1 < n and not toks[i + 1]["t"].strip()):
            return False
        # 숫자 뒤 쉼표는 뒤에 새 식이 올 때만('P > 300, 𝒟(P) is', 'ν = 0.3, ρ = 7754.8': 관계 기호나 함수 꼴). 값 목록 '= 0, π', '{1, 2, …}'은 한 수식
        if s == "," and i and not toks[i - 1]["script"] and re.search(r"\d$", toks[i - 1]["t"].strip()):  # (']0, 1200]', 'π/2, π'도. 첨자 'τ₁₁, τ₁₂'는 아님)
            # 낱말 바로 뒤의 숫자('Equation 13.23, {â}')는 글이다
            pw = next((o["t"].strip() for o in reversed(toks[: i - 1]) if o["t"].strip()), "")
            if re.fullmatch(r"\d+(?:\.\d+)*", toks[i - 1]["t"].strip()) and re.fullmatch(r"[A-Za-z]{2,}\.?", pw) and pw.rstrip(".").lower() not in MATH_WORDS:
                return True
            # 다음이 숫자·줄임표·수식 글자가 아니면 글('N_d = 1, (b)')
            nt = next((o for o in toks[i + 1 :] if o["t"].strip()), None)
            if not (nt and (nt["core"] or re.match(r"[\d.…⋯]", nt["t"].strip()))):
                return True
            c = "".join(o["t"] for o in toks[i + 1 :]).split()[:2] + ["", ""]
            if not (re.search(r"[=<>≤≥≈∈]", c[0] + c[1][:1]) or re.match(r"\S*[^\W\d_]\(", c[0])):
                return False
        depth, j = -sum(c in ")]}" for c in s), i - 1
        while j >= 0 and (toks[j]["math"] or not toks[j]["t"].strip()):
            for c in toks[j]["t"]:
                depth += (c in "([{") - (c in ")]}")
            j -= 1
        return depth < 0 if s[0].isdigit() else depth <= 0  # ('Eq. (13), β'의 '13),': 짝이 수식 밖이면 글. '(1, 2),'의 '2),'는 수식)

    def prose_open(i: int) -> bool:
        """빈칸 뒤 본문 글꼴의 여는 괄호인데, 짝 괄호를 만나기 전에 수식이 아닌 낱말이 온다('Ψ_j (Ghanem and Spanos 1991)',
        '0.66 (∽30−40% different from true values)', '𝐘ᴬᴶᴮ (45 were omitted'): 문장 괄호다. 수식에 붙이면 번역이 떼어 쓴 조각과 짝이 없었다.
        줄 끝까지 짝도 낱말도 없으면 다음 줄로 이어진 식이라 그대로 둔다. 다만 관계식이 숫자로 끝난 뒤의 괄호('c = 0.66 (∽30−40%' 줄 바꿈
        'different …)')는 덧붙인 말이다"""
        s = toks[i]["t"].strip()
        depth = sum(c in "([{" for c in s) - sum(c in ")]}" for c in s)
        if not s or s[0] not in "([{" or depth <= 0 or _is_math_font(toks[i].get("font") or "") or not (i and not toks[i - 1]["t"].strip()):
            return False
        for o in toks[i + 1 :]:
            t = o["t"]
            if "□" in t:
                return False  # 글자 정보 없는 기호가 짝 괄호일 수 있다('ω ∈ [100, 2000□ Hz')
            if t.strip() and not o["math"] and any(w.lower() not in MATH_WORDS for w in re.findall(r"[A-Za-z]{2,}", t)):  # ('(0.5 × COV_ρ)'의 COV는 수식 낱말)
                return True
            depth += sum(c in "([{" for c in t) - sum(c in ")]}" for c in t)
            if depth <= 0:
                return False
        k = i - 2
        while k >= 0 and (toks[k]["math"] or not toks[k]["t"].strip()):
            k -= 1
        left = "".join(o["t"] for o in toks[k + 1 : i - 1])
        return bool(re.search(r"\d$", left.rstrip()) and re.search(r"[=<>≤≥≈]", left))

    def stop_after(i: int) -> bool:
        """앞 수식이 빈칸 앞에서 ':'·';'·마침표로 끝났다('N_d = 1: (a)', 'N_d = 40. (a) GMR'): 그 뒤는 글이다.
        띄어 찍은 점 줄임표('. . .')와 띄어 찍은 소수('0. 12')는 아니다"""
        k = i - 1
        while k >= 0 and not toks[k]["t"].strip():
            k -= 1
        lt = toks[k]["t"].strip() if 0 <= k < i - 1 else ""
        return len(lt) > 1 and lt[-1] in ".:;" and not lt.endswith("..") and not toks[k]["script"] and not (lt[-1] == "." and toks[i]["t"].strip()[:1].isdigit())

    # 수식 덩어리 확장: 수식 사이에 낀 짧은 연산자/숫자, 수식에 붙은 첨자
    drawn = any(sp.flags & DRAWN_GLYPH for sp in spans)
    for _ in range(3):  # (숫자 뒤 쉼표가 따로 떨어져 '1, 2]'가 한 번 더 걸린다)
        for i, tk in enumerate(toks):
            if tk["math"] or not tk["t"].strip():
                continue
            left = next((toks[j] for j in range(i - 1, -1, -1) if toks[j]["t"].strip()), None)
            right = next((toks[j] for j in range(i + 1, n) if toks[j]["t"].strip()), None)
            lm = bool(left and left["math"])
            rm = bool(right and right["math"])
            s = tk["t"].strip()
            if (lm or rm) and tk["script"]:
                tk["math"] = True
            elif lm and rm and (MATH_JOIN_RE.match(s) or s.lower().strip(".,()") in MATH_WORDS) and not prose_comma(i) and not prose_open(i) and not stop_after(i):
                tk["math"] = True
            elif (lm or rm) and MATH_JOIN_RE.match(s) and len(s) <= 6 and (any(c in "=+−<>|^()[]{}" or c.isdigit() or (drawn and c == "/") for c in s) or (s == "," and left and left["t"].strip()[-1:].isdigit())) and not prose_comma(i) and not prose_open(i) and not stop_after(i):
                tk["math"] = True
            # 선 그림 기호(□)가 든 줄에서 수식에 붙은 기울인 한 글자 변수('p (x, t) = ρc u'의 p·x·t·u): 글로 두면 번역 글꼴로 보이고 기호만 그림이 된다
            elif drawn and (lm or rm) and tk["it"] and re.fullmatch(r"[A-Za-z],?", s):  # ('ρ(r, t)'의 'r,')
                tk["math"] = True
    # 위아래로 겹친 첨자(I_d^f의 d와 f)는 함께 둔다: 한쪽만 수식 조각에 들어가면 그 그림이 다른 쪽 글자까지 물어
    # 같은 글자가 두 번 보인다
    for i, tk in enumerate(toks):
        if tk["math"] or not tk["script"] or not tk["t"].strip() or not tk.get("bb"):
            continue
        for j in (i + 1, i - 1, i + 2, i - 2):
            if not (0 <= j < n):
                continue
            o = toks[j]
            if not (o["math"] and o["script"] and o["script"] != tk["script"] and o.get("bb") and o["t"].strip()):
                continue
            a, b = tk["bb"], o["bb"]
            if min(a[2], b[2]) - max(a[0], b[0]) > 0.3 * max(min(a[2] - a[0], b[2] - b[0]), 0.1):
                tk["math"] = True
                break
    # 참고문헌 번호('𝐊ᵀ [7]', 'ℝⁿˣᵏ [2,17,19,33]', 대시만 수식 글꼴인 'literature [15–26]')는 수식에서 뺀다: 수식 조각에 들면 링크가 되지 않는다.
    # 앞 수식이 연산자로 끝나면('x ∈ [1, 2]', '= [0, 1]') 구간이라 그대로 둔다
    for i, tk in enumerate(toks):
        # (수식 글꼴의 대괄호로 찍은 인용 'instance [13–19]).'도: 대괄호만 수식 글꼴이면 인용이다)
        # (대괄호는 글로 정해졌는데 안의 범위 '20–26'만 수식으로 잡힌 인용도: 시작 대괄호가 수식이 아니어도 본다)
        if (tk["core"] and tk["t"].strip() != "[") or not tk["t"].startswith("[") or (i > 0 and toks[i - 1]["t"].strip()):
            continue
        prev = toks[i - 2] if i >= 2 else None
        if prev and prev["math"] and (not prev["t"].strip() or prev["t"].strip()[-1] in _CITE_AFTER_OP):
            continue
        j, s = i, ""
        while j < n and (not toks[j]["core"] or toks[j]["t"].strip() in _CITE_DASHES or toks[j]["t"].strip() in ("[", "]") or re.fullmatch(r"\d+[–—‐‑-]\d+,?", toks[j]["t"].strip())) and "]" not in s and len(s) < 40:
            s += toks[j]["t"]
            j += 1
        # (대괄호가 수식 글꼴이면 번호 하나나 범위만: '[20,70] Hz', '[1, 2]' 같은 구간은 그대로 수식)
        # (번호가 셋 넘거나 범위가 섞인 목록 '[9, 13, 16, 20–26]'도 인용: 구간은 두 수뿐이다)
        if _CITE_RE.match(s) and (not any(toks[k]["core"] for k in range(i, j)) or re.fullmatch(r"\[\s*\d+(?:\s*[–-]\s*\d+)?\s*\]", s)
                                  or len(re.findall(r"\d+", s)) >= 3 or (re.search(r"\d\s*[–-]\s*\d", s) and "," in s)):
            for k in range(i, j):
                toks[k]["math"] = False
    # 인용을 수식에서 뺀 뒤 홀로 남은, 수식에 붙어서만 수식이 된 본문 글꼴 문장부호(']' 뒤의 ').')는 글로 되돌린다
    # (붙어 있던 문장 괄호·번호 무리 ']) (2)'도 통째로: 수식 글꼴 글자가 하나도 없는 수식 무리는 수식이 아니다)
    i = 0
    while i < n:
        if not toks[i]["math"] or not toks[i]["t"].strip():
            i += 1
            continue
        j, run = i, []
        while j < n and (toks[j]["math"] or (not toks[j]["t"].strip() and any(o["math"] for o in toks[j + 1 : j + 2]))):
            if toks[j]["t"].strip():
                run.append(toks[j])
            j += 1
        if not any(o["core"] for o in run) and all(MATH_JOIN_RE.match(o["t"]) and not o["script"] for o in run):
            for o in run:
                o["math"] = False
        i = j
    # 본문 글꼴의 식 참조 번호('Eq. (1),', 'Eqs. (13)–(16)')는 바로 뒤에 수식이 와도 글이다: 번호까지 한 수식 그림이 되어
    # 뒤의 굵은 M_f가 작고 가늘게 보였다. 수식 글꼴로 찍힌 번호는 그대로 둔다
    for i, tk in enumerate(toks):
        if not tk["math"] or not tk["t"].lstrip().startswith("("):
            continue
        prev = next((o["t"] for o in reversed(toks[:i]) if o["t"].strip()), "")
        if not re.search(r"\b(?:Eqs?|Equations?)\.?\s*$", prev):
            continue
        j, s, end = i, "", None
        while j < n and len(s) < 24 and (toks[j]["t"].strip() or j == i):
            s += toks[j]["t"]
            j += 1
            if re.fullmatch(r"\s*\(\d+(?:\.\d+)?[a-z]?\)(?:\s*[–\-—]\s*\(\d+(?:\.\d+)?[a-z]?\))?[.,;:]?\s*", s):
                end = j  # 가장 긴 것('(13)–(16)')
        if end and all(not toks[k]["core"] for k in range(i, end)):
            for k in range(i, end):
                toks[k]["math"] = False
    # 결합 악센트로 시작하는 수식 조각(넓은 물결 Ỹ의 '̃'이 위첨자로 뽑혀 'Y<m>̃_OE</m>')은 바로 앞 한 글자를 함께 넣는다:
    # 수식 그림이 악센트 아래의 Y까지 물어 번역에 'YỸ_OE'처럼 Y가 두 번 보였다
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if tk["math"] and s_ and 0x300 <= ord(s_[0]) <= 0x36F and i and not toks[i - 1]["math"]:
            p = toks[i - 1]["t"]
            if p.strip() and len(p.strip()) <= 2 and p.strip()[-1].isalpha() and not p[-1:].isspace():
                toks[i - 1]["math"] = True
    # 공백 토큰이 수식 사이에 있으면 수식에 포함
    for i, tk in enumerate(toks):
        if not tk["t"].strip() and 0 < i < n - 1 and toks[i - 1]["math"] and toks[i + 1]["math"]:
            tk["math"] = True
    # 바로 뒤 수식 글자 위에 얹힌 악센트(본문 글꼴의 ¯, 선으로 그린 윗줄)는 그 수식 조각에 넣는다: 밖에 두면 '¯'만 글자로 남고
    # 수식 그림은 윗줄 없이 잘린다
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if tk["math"] or len(s_) != 1 or s_ not in _ACCENT_SOLO or not tk.get("bb"):
            continue
        k = next((j for j in range(i + 1, n) if toks[j]["t"].strip()), None)
        if k is not None and toks[k]["math"] and toks[k].get("bb") and tk["bb"][0] < toks[k]["bb"][2] and tk["bb"][2] > toks[k]["bb"][0]:
            for j in range(i, k):
                toks[j]["math"] = True
    # 바로 뒤 (수식 밖) 글자 위에 얹힌 악센트(M̃의 ˜)는 앞 수식 조각에서 떼어 따로 둔다: '<m>Ξ^T ˜</m>M'처럼 붙으면
    # 수식 그림이 M까지 물어 M이 두 번 보이고, 따로 두면 번역문에서 M̃로 합쳐 보여 준다.
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if not (tk["math"] and len(s_) == 1 and s_ in _ACCENT_SOLO and tk.get("bb")):
            continue
        k = next((j for j in range(i + 1, n) if toks[j]["t"].strip()), None)
        if k is None or toks[k]["math"] or not toks[k].get("bb") or not re.match(r"[A-Za-zΑ-ω]", toks[k]["t"].strip()):
            continue
        cx = (tk["bb"][0] + tk["bb"][2]) / 2
        lx0 = toks[k]["bb"][0]
        fs = toks[k].get("size") or main_size
        if lx0 - 0.3 * fs <= cx <= lx0 + 0.9 * fs:
            tk["solo"] = True

    regrouped = False
    # 위아래로 쌓인 첨자(Φ_det^(i), D_{j−1}^(i))는 가로 위치대로 읽으면 위첨자와 아래첨자 글자가 섞인다('Φ(ⁱdet)'):
    # 위첨자 무리와 아래첨자 무리가 가로로 겹치며 번갈아 나오면 아래첨자를 모두 앞에, 위첨자를 모두 뒤에 둔다
    i = 0
    while i < n:
        if not (toks[i]["script"] and toks[i]["t"].strip()):
            i += 1
            continue
        j = i
        idx: list = []
        while j < n and ((toks[j]["script"] and toks[j]["t"].strip()) or (not toks[j]["t"].strip() and j + 1 < n and toks[j + 1]["script"] and toks[j + 1]["t"].strip())):
            if toks[j]["t"].strip():
                idx.append(j)
            j += 1
        ups = [k for k in idx if toks[k]["script"] == "sup"]
        downs = [k for k in idx if toks[k]["script"] == "sub"]
        if ups and downs and not (max(ups) < min(downs) or max(downs) < min(ups)) and all(toks[k]["bb"] for k in idx) and len({toks[k]["math"] for k in idx}) == 1:
            span_ = lambda ks: (min(toks[k]["bb"][0] for k in ks), max(toks[k]["bb"][2] for k in ks))  # noqa: E731
            (u0, u1), (d0, d1) = span_(ups), span_(downs)
            if min(u1, d1) - max(u0, d0) > 0:
                new = [toks[k] for k in downs] + [toks[k] for k in ups]
                toks[i:j] = new
                n = len(toks)
                i += len(new)
                regrouped = True
                continue
        i = max(j, i + 1)
    if regrouped:
        # 원문 글자 위치 목록도 같은 차례로(수식 그림 자리를 글자 차례로 맞춰 찾는다: 섞인 채면 끝 첨자 '1'이 그림에서 빠졌다)
        old_seq = char_seq
        char_seq = [c for tk in toks if tk.get("cs") for c in old_seq[tk["cs"][0] : tk["cs"][1]]]

    out: list[str] = []
    plain: list[str] = []
    i = 0
    while i < n:
        tk = toks[i]
        if tk["math"]:
            j = i
            parts = []
            while j < n and toks[j]["math"]:
                if toks[j].get("solo") and any(q["t"].strip() for q in parts):
                    break  # 뒤 글자의 악센트는 다음 조각으로
                parts.append(toks[j])
                j += 1
                if parts[-1].get("solo"):
                    break
            inner = []
            for k, p in enumerate(parts):
                if p["script"] and p["t"].strip():
                    inner.append(f"<{p['script']}>{_escape(p['t'].strip())}</{p['script']}>")
                elif not p["t"].strip() and p["script"]:
                    # 같은 첨자 사이의 공백(σ_i j)은 버려서 하나로 잇고(σ_ij), 그 밖의 공백은 그대로 둔다
                    prev_s = next((q["script"] for q in reversed(parts[:k]) if q["t"].strip()), None)
                    next_s = next((q["script"] for q in parts[k + 1 :] if q["t"].strip()), None)
                    if not (prev_s == p["script"] and next_s == p["script"]):
                        inner.append(_escape(p["t"]))
                else:
                    inner.append(_escape(p["t"]))
            body = "".join(inner).replace("</sup><sup>", "").replace("</sub><sub>", "")
            lead_ws = re.match(r"^\s*", body).group(0)
            trail_ws = re.search(r"\s*$", body).group(0)
            lead_p, core_body, trail_p = _balance_math(body.strip())
            if core_body:
                out.append(f"{lead_ws}{lead_p}<m>{core_body}</m>{trail_p}{trail_ws}")
            else:
                out.append(f"{lead_ws}{lead_p}{trail_p}{trail_ws}")
            plain.append("".join(p["t"] for p in parts))
            i = j
            continue
        if tk["script"] and tk["t"].strip():
            out.append(f"<{tk['script']}>{_escape(tk['t'].strip())}</{tk['script']}>")
            plain.append(tk["t"].strip())
        else:
            out.append(_escape(tk["t"]))
            plain.append(tk["t"])
        i += 1
    s = "".join(out)
    s = s.replace("</sup><sup>", "").replace("</sub><sub>", "")
    s = _absorb_brackets(s)
    rich = fix_text(re.sub(r"[ \t]+", " ", s).strip())
    pl = fix_text(re.sub(r"\s+", " ", "".join(plain)).strip())
    return rich, pl, char_seq, main_base, main_size


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]+[A-Za-z]")


class Dehyphenator:
    def __init__(self):
        self.words = collections.Counter()
        self.hyph = collections.Counter()

    def feed(self, text: str):
        for w in _WORD_RE.findall(text):
            lw = w.lower()
            if "-" in lw:
                self.hyph[lw] += 1
            else:
                self.words[lw] += 1

    def join(self, left: str, right: str) -> str:
        """left가 '-'로 끝날 때 다음 줄과 합친다."""
        mL = re.search(r"([A-Za-z]+)-$", left)
        mR = re.match(r"([a-z][A-Za-z]*)", right)
        if not mL or not mR:
            return left + right
        a, b = mL.group(1).lower(), mR.group(1).lower()
        if self.hyph.get(f"{a}-{b}", 0) > self.words.get(a + b, 0):
            return left + right  # 원래 하이픈이 있는 복합어
        return left[:-1] + right


def assemble_box_text(box: Box, dh: Dehyphenator, line_text=assemble_line_ex) -> tuple[str, str]:
    """line_text: 줄 하나를 조립하는 함수(그림에서 읽은 줄은 표시가 이미 붙어 있어 restore.line_text)"""
    rich_parts: list[str] = []
    plain_parts: list[str] = []
    math: list = []
    bare: list = []
    words: list = []
    for ln in box.lines:
        r, p, mb, ub, mw = line_text(ln.spans)
        if not p:
            continue
        rich_parts.append(r)
        plain_parts.append(p)
        math.extend(mb)
        bare.extend(ub)
        words.extend(mw)
    box._math = math  # type: ignore[attr-defined]  # 글 속 <m> 조각 순서대로 원문 위치
    box._bare = bare  # type: ignore[attr-defined]  # 수식 밖 □ 순서대로 원문 위치
    box._words = words  # type: ignore[attr-defined]  # 수식이 든 낱말의 원문 위치와 열쇠

    def join(parts):
        acc = ""
        for part in parts:
            if not acc:
                acc = part
            elif re.search(r"[A-Za-z]-$", acc) and re.match(r"[a-z]", part):
                acc = dh.join(acc, part)
            elif re.search(r"[A-Za-z]-$", acc) and re.match(r"[A-Z][a-z]", part):
                acc = acc + part  # \uc904 \ub05d \ud558\uc774\ud508 \ub4a4 \ub300\ubb38\uc790 \ub0b1\ub9d0\uc740 \ud558\uc774\ud508\uc774 \uc788\ub294 \uc774\ub984\u00b7\ubcf5\ud569\uc5b4('Baydoun-' + 'Hidding', 'non-' + 'Gaussian')
            elif re.search(r"[A-Za-z]\u00ad\s*$", acc) and re.match(r"[a-z]", part):
                acc = re.sub(r"\u00ad\s*$", "", acc) + part  # 줄 끝 소프트 하이픈: 낱말이 나뉜 것
            else:
                acc = acc + " " + part
        return acc.replace("\u00ad", "")

    return join(rich_parts), join(plain_parts)


def _grow_math_to_drawings(boxes: list, drawings: dict) -> None:
    """수식 그림 영역 바로 옆에 붙은, 글자 높이만 한 좁은 벡터 그림 조각(선으로 그린 꺾쇠 ⟨ ⟩·근호 등)을 그 영역에 넣는다.
    글자가 아니라 글자 정보에 없어서 수식 그림이 꺾쇠를 빼고 'Ψ²(ξ)'만 잘랐다(원문은 ⟨Ψ²(ξ)⟩)."""
    for bx in boxes:
        rects = drawings.get(bx.page) or []
        if not rects:
            continue
        for b in (getattr(bx, "_math", None) or []) + (getattr(bx, "_words", None) or []):
            if b is None:
                continue
            base, size = b[4], b[5]
            if not size:
                continue
            changed = True
            while changed:
                changed = False
                for r in rects:
                    w, h = r[2] - r[0], r[3] - r[1]
                    if not (w <= 0.6 * size and 0.3 * size <= h <= 2.5 * size and r[1] >= base - 1.4 * size and r[3] <= base + 0.7 * size):
                        continue
                    if r[0] >= b[0] - 0.2 and r[2] <= b[2] + 0.2:
                        continue
                    gap = r[0] - b[2] if r[0] >= b[2] - 0.2 else b[0] - r[2]
                    if -0.5 <= gap <= 0.35 * size and min(r[3], b[3]) - max(r[1], b[1]) > 0.3 * h:
                        b[0], b[1], b[2], b[3] = min(b[0], r[0]), min(b[1], r[1]), max(b[2], r[2]), max(b[3], r[3])
                        changed = True


def _clamp_math_boxes(boxes: list) -> None:
    """수식 그림 영역이 위아래 줄의 글자를 물지 않도록, 같은 쪽의 다른 줄 사이로 자른다.
    윗줄 글자의 아래 끝(기준선 + 0.28em: g·p·y의 꼬리)과 아랫줄 글자의 위 끝(기준선 - 0.76em) 사이."""
    by_page: dict = {}
    for bx in boxes:
        for ln in bx.lines:
            if not any(sp.text.strip() for sp in ln.spans):
                continue
            size, base = _line_main(ln.spans)
            by_page.setdefault(bx.page, []).append((ln.bbox[0], ln.bbox[2], base, size))
    for bx in boxes:
        rows = by_page.get(bx.page, [])
        for b in (getattr(bx, "_math", None) or []) + (getattr(bx, "_bare", None) or []) + (getattr(bx, "_words", None) or []):
            if b is not None:
                _clamp_to_rows(b, rows)


def _clamp_to_rows(b: list, rows: list) -> None:
    """b = [x0, y0, x1, y1, 기준선, 글자 크기]를 rows(같은 쪽 줄들의 (x0, x1, 기준선, 글자 크기)) 사이로 자른다."""
    x0, y0, x1, y1, base, size = b[:6]
    above = [r for r in rows if r[2] < base - 0.6 * size and min(r[1], x1) - max(r[0], x0) > 0]
    below = [r for r in rows if r[2] > base + 0.6 * size and min(r[1], x1) - max(r[0], x0) > 0]
    # 0.2: 화면에서 그림을 자를 때 위아래로 조금 넓히는 여백(mathimg.ts의 PAD_Y)
    if above:
        prev = max(above, key=lambda r: r[2])
        b[1] = max(y0, min(prev[2] + 0.28 * prev[3] + 0.2, base - 0.5 * size))
    if below:
        nxt = min(below, key=lambda r: r[2])
        b[3] = min(y1, max(nxt[2] - 0.76 * nxt[3] - 0.2, base + 0.08 * size))


def plain_from_rich(rich: str) -> str:
    s = re.sub(r"</?(m|sup|sub)>", "", rich)
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
