"""분석기가 바뀌어 문단 나누기·글 속 수식 조각이 달라졌을 때, 이미 있는 번역을 새 분석 결과의 문단에 옮겨 담는다.

- 문단 속에 섞여 있던 번호 붙은 식(… (13))이 따로 수식 문단으로 떨어져 나오면, 번역문도 그 식 조각을 기준으로
  잘라 앞뒤 글 문단에 나눠 담는다(식 앞뒤에서 문장이 끝나고 다시 시작하는 경우만).
- 같은 자리의 글 문단에서 수식 조각만 다시 묶였으면(괄호 조각이 합쳐지거나, 순서가 엉켰던 조각이 한 식으로 모임)
  번역문의 <m> 조각을 새 조각으로 바꿔 쓴다.
- 영어 글은 그대로이고 첨자 순서(N^s_d → N_d^s)나 조각 경계처럼 수식 표기만 달라졌으면, 원문에서 바뀐 부분을
  번역문에서 똑같이 찾아 고친다(번역문에 수식·첨자는 원문 모양 그대로 들어 있으므로).
- 깔끔하게 옮길 수 없으면 예전 번역을 그대로 두되 '이전 번역'으로 표시해, 그 문단만 다시 번역하게 한다.

원문 위치(mb: <m> 조각마다 [쪽, x0, y0, x1, y1, …], ub: 수식 밖 □마다 같은 형식)를 써서 예전 조각이 새 문단·새 조각
어디에 들어갔는지 판단한다."""

from __future__ import annotations

import collections
import re
from typing import Callable, Optional

M_RE = re.compile(r"<m>(.*?)</m>", re.S)
_HANGUL = re.compile(r"[가-힣]")
_EQNUM = re.compile(r"\(\s*(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,3})*[a-z]?\s*\)")
_WS = re.compile(r"\s+")
_DELIM_MARKS = set("⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭⎰⎱⎸⎹˙¨ˆ˜¯`´ˇ˘˚˝¸□ ")

STALE_PREFIX = "stale:"
# 문단 앞의 'Abstract' 머리글(엘스비어의 'A B S T R A C T')과 그 번역('초록' 등)
ABSTRACT_LEAD_RE = re.compile(r"^\s*(a\s?b\s?s\s?t\s?r\s?a\s?c\s?t)\b[\s:.—–-]*", re.I)
# 문단 첫머리의 절 제목: '2.3.1. Methodology for … uncertainties. The …'(두 단계 넘는 번호, 대문자로 시작해 마침표로 끝나는 제목).
# 분석기(목차)와 번역 흠 검사가 같이 쓴다
RUNIN_HEAD_RE = re.compile(r"^\s*(\d+(?:\.\d+)+)\.?\s+([A-Z][^.]{2,150}?)\.(?:\s|$)")
KO_ABSTRACT_RE = re.compile(r"^\s*(?:<b>\s*)?(?:초록|요약|개요)(?:\s*</b>)?(?=[\s:.：—–-]|$)[\s:.：—–-]*")


_SOFT_HYPHEN = re.compile(r"\u00ad\s*")
# \ubd84\uc11d\uae30\uac00 \ubb38\ub2e8 \ub05d\uc5d0\uc11c \ub5bc\ub294 \uc800\uc791\uad8c(\u00b7DOI) \uc904\uc758 \uc2dc\uc791(pdf_analyze.PUB_TAIL_RE\uc640 \uac19\uc740 \ubaa8\uc591)
_PUB_TAIL = re.compile(r"(?:DOI:\s*\S+\s+)?(?:copyright\s*(?:\u00a9|\u25a1)?|\u00a9|\u25a1)\s*(?:19|20)\d\d\b", re.I)


def _norm(s: str) -> str:
    return _WS.sub("", s or "")


# 수식 조각 안팎을 오갈 수 있는 괄호·문장부호(분석기가 '{…}'의 닫는 괄호를 수식 밖에 두었다가 안으로 넣는 경우 등)
_MOVABLE = set("()[]{},.;:")


def _strip_movable(s: str) -> str:
    """비교용: 괄호·문장부호와 줄 끝 하이픈('poly- nomial'이 'polynomial'로 이어지는 차이)을 뺀다"""
    return "".join(c for c in s if c not in _MOVABLE and c != "-")


def _tokens(rich: str) -> list:
    """[('m', 내용) | ('t', 글)] — <m> 조각과 그 밖의 글"""
    out = []
    pos = 0
    for m in M_RE.finditer(rich or ""):
        if m.start() > pos:
            out.append(("t", rich[pos : m.start()]))
        out.append(("m", m.group(1)))
        pos = m.end()
    if pos < len(rich or ""):
        out.append(("t", rich[pos:]))
    return out


def _outside(rich: str) -> str:
    return M_RE.sub(" ", rich or "")


def _inside(rect, box, tol: float = 2.0) -> bool:
    """조각 위치(rect: [쪽, x0, y0, x1, y1, …])의 가운데가 블록(box: (쪽, [x0, y0, x1, y1]))안에 있는가"""
    if rect is None or rect[0] != box[0]:
        return False
    cx = (rect[1] + rect[3]) / 2
    cy = (rect[2] + rect[4]) / 2
    b = box[1]
    return b[0] - tol <= cx <= b[2] + tol and b[1] - tol <= cy <= b[3] + tol


def _contains(outer, inner, tol: float = 1.5) -> float:
    """inner 조각이 outer 조각에 얼마나 들어가 있는가(0~1, 넓이 비율). 쪽이 다르면 0."""
    if outer is None or inner is None or outer[0] != inner[0]:
        return 0.0
    x0 = max(outer[1] - tol, inner[1])
    y0 = max(outer[2] - tol, inner[2])
    x1 = min(outer[3] + tol, inner[3])
    y1 = min(outer[4] + tol, inner[4])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    area = max((inner[3] - inner[1]) * (inner[4] - inner[2]), 1e-6)
    return min(1.0, (x1 - x0) * (y1 - y0) / area)


def _substantial(content: str) -> bool:
    return any(ch.isalnum() and ch not in _DELIM_MARKS for ch in re.sub(r"</?(sup|sub)>", "", content))


def _attached_left(text: str, i: int) -> bool:
    """text[i] 바로 앞 글자가 한글·영숫자에 붙어 있는가(조각을 지우면 말이 끊긴다)"""
    return i > 0 and (bool(_HANGUL.match(text[i - 1])) or text[i - 1].isalnum())


def _attached_right(text: str, j: int) -> bool:
    return j < len(text) and (bool(_HANGUL.match(text[j])) or text[j].isalnum())


def _tidy(s: str) -> str:
    """조각을 지운 자리의 겹친 공백·문장부호 앞 공백 정리(<m> 조각 안은 건드리지 않는다)"""
    out = []
    for kind, val in _tokens(s):
        if kind == "m":
            out.append(f"<m>{val}</m>")
            continue
        val = re.sub(r"[ \t]{2,}", " ", val)
        val = re.sub(r" +([,.;:)\]])", r"\1", val)
        val = re.sub(r"([(\[]) +", r"\1", val)
        out.append(val)
    res = "".join(out)
    res = re.sub(r"(</m>) {2,}", r"\1 ", res)
    return res.strip()


def _piece_slots(kt: list, old_p: list) -> Optional[dict]:
    """번역문의 조각 ↔ 예전 조각(내용으로, 같은 내용이면 나오는 순서대로). {예전 조각 번호: kt의 자리}, 짝이 안 맞으면 None"""
    ko_pieces = [(kk, _norm(t[1])) for kk, t in enumerate(kt) if t[0] == "m"]
    if sorted(c for _k, c in ko_pieces) != sorted(_norm(p) for p in old_p):
        return None
    used: set = set()
    at: dict = {}
    for kk, c in ko_pieces:
        i = next((i for i in range(len(old_p)) if i not in used and _norm(old_p[i]) == c), None)
        if i is None:
            return None
        used.add(i)
        at[i] = kk
    return at


# ---------------------------------------------------------------------------
# 같은 문단에서 수식 조각만 다시 묶인 경우
# ---------------------------------------------------------------------------


def regroup(old_text: str, old_mb: list, old_ub: Optional[list], new_text: str, new_mb: Optional[list], ko: str) -> Optional[str]:
    """예전 글(old_text, 조각 위치 old_mb·old_ub)의 번역 ko를 새 글(new_text, new_mb)에 맞게 고쳐 쓴다.
    수식 밖 글이 그대로이고 예전 조각이 모두 새 조각 안에 들어가며, 번역문에서 조각을 바꿔도 말이 끊기지 않을 때만.
    안 되면 None."""
    old_text = _SOFT_HYPHEN.sub("", old_text)
    if _norm(old_text) == _norm(new_text):
        return ko
    old_p = M_RE.findall(old_text)
    new_p = M_RE.findall(new_text)
    if len(old_p) != len(old_mb or []) or len(new_p) != len(new_mb or []):
        return None
    if any(r is None for r in old_mb or []) or any(r is None for r in new_mb or []):
        return None
    # 수식 밖 글(공백·□·괄호·문장부호 빼고)이 같아야 한다. 괄호·문장부호는 수식 안으로 들어갔을 수 있다('{…}'의 '}').
    old_out = _norm(_outside(old_text)).replace("□", "")
    new_out = _norm(_outside(new_text)).replace("□", "")
    if _strip_movable(old_out) != _strip_movable(new_out):
        return None
    moved = collections.Counter(c for c in old_out if c in _MOVABLE) - collections.Counter(c for c in new_out if c in _MOVABLE)
    if collections.Counter(c for c in new_out if c in _MOVABLE) - collections.Counter(c for c in old_out if c in _MOVABLE):
        return None  # 수식에서 글로 나온 문자는 번역문에 없다
    # 예전 조각 → 새 조각: 먼저 같은 자리의 같은 내용끼리, 나머지는 예전 조각이 대부분 들어가는 새 조각
    owner: list = [None] * len(old_p)
    taken: set = set()
    for i, r in enumerate(old_mb):
        for j, q in enumerate(new_mb):
            if j not in taken and _norm(new_p[j]) == _norm(old_p[i]) and _contains(q, r) > 0.6:
                owner[i] = j
                taken.add(j)
                break
    for i, r in enumerate(old_mb):
        if owner[i] is not None:
            continue
        best, best_v = None, 0.6
        for j, q in enumerate(new_mb):
            v = _contains(q, r)
            if v > best_v + 1e-6 or (best is not None and abs(v - best_v) <= 1e-6 and best in taken and j not in taken):
                best, best_v = j, v
        if best is None:
            return None
        owner[i] = best
    groups: dict = {}
    for i, j in enumerate(owner):
        groups.setdefault(j, []).append(i)
    if set(groups) != set(range(len(new_p))):
        return None  # 예전 조각이 없는 새 조각(번역문에 없는 수식)
    primary = {j: next((i for i in olds if _substantial(old_p[i])), olds[0]) for j, olds in groups.items()}
    # 대표 조각들의 순서가 새 조각 순서와 같아야 한다
    if [owner[i] for i in sorted(primary.values())] != list(range(len(new_p))):
        return None
    kt = _tokens(ko)
    at = _piece_slots(kt, old_p)
    if at is None:
        return None
    # 흡수될 수식 밖 □(예전 □ 자리가 새 조각 안에 들어감)
    old_bare = _outside(old_text).count("□")
    new_bare = _outside(new_text).count("□")
    drop_bare: set = set()
    if new_bare != old_bare:
        if new_bare > old_bare or not old_ub or len(old_ub) != old_bare:
            return None
        drop_bare = {x for x, u in enumerate(old_ub) if u is not None and any(_contains(q, u) > 0.5 for q in new_mb)}
        if len(drop_bare) != old_bare - new_bare:
            return None
    if sum(t[1].count("□") for t in kt if t[0] == "t") != old_bare:
        return None
    # 토큰마다 바꿀 내용
    repl: dict = {}  # 토큰 번호 → 새 문자열('' = 지움)
    removed_pieces: list = []  # 따로 지우는 조각(말에 붙어 있으면 안 됨)
    for j, olds in groups.items():
        ks = sorted(at[i] for i in olds)
        new_tok = f"<m>{new_p[j]}</m>"
        if len(ks) == 1:
            repl[ks[0]] = new_tok
            continue
        inner = range(ks[0], ks[-1] + 1)
        others = [kk for kk in inner if kt[kk][0] == "m" and kk not in ks]
        between = "".join(kt[kk][1] for kk in inner if kt[kk][0] == "t")
        if not others and not re.search(r"[가-힣A-Za-z0-9]", between):
            # 번역문에서도 붙어 있다 → 그 사이까지 한 조각으로
            repl[ks[0]] = new_tok
            for kk in inner:
                if kk != ks[0]:
                    repl[kk] = ""
            continue
        repl[at[primary[j]]] = new_tok
        for i in olds:
            if i != primary[j]:
                repl[at[i]] = ""
                removed_pieces.append(at[i])
    # 결과 만들기(수식 밖 □는 순서 번호로 흡수 여부를 본다)
    out: list = []
    flat_pos: dict = {}
    bare_no = 0
    pos = 0
    flat = "".join(f"<m>{t[1]}</m>" if t[0] == "m" else t[1] for t in kt)
    for kk, t in enumerate(kt):
        orig = f"<m>{t[1]}</m>" if t[0] == "m" else t[1]
        flat_pos[kk] = (pos, pos + len(orig))
        pos += len(orig)
        if t[0] == "t":
            cnt = t[1].count("□")
            if kk in repl:  # 한 조각으로 합친 사이의 글: 그 안의 □는 모두 흡수된 것이어야 한다
                if any((bare_no + x) not in drop_bare for x in range(cnt)):
                    return None
                bare_no += cnt
                out.append(repl[kk])
                continue
            buf = []
            for ch in t[1]:
                if ch == "□":
                    if bare_no in drop_bare:
                        bare_no += 1
                        continue
                    bare_no += 1
                buf.append(ch)
            out.append("".join(buf))
        else:
            out.append(repl.get(kk, orig))
    for kk in removed_pieces:
        a, b = flat_pos[kk]
        if _attached_left(flat, a) or _attached_right(flat, b):
            return None
    res = "".join(out)
    # 수식 안으로 들어간 괄호·문장부호: 번역문에서 수식 바로 앞뒤에 붙어 있는 것을 지운다
    for ch, n in moved.items():
        for _ in range(n):
            m = re.search(r"</m>" + re.escape(ch), res) or re.search(re.escape(ch) + r"<m>", res)
            if not m:
                return None
            k = m.start() + 4 if m.group(0).startswith("</m>") else m.start()
            res = res[:k] + res[k + 1 :]
    res = _tidy(res)
    if _outside(res).count("□") != new_bare:
        return None
    return res


# ---------------------------------------------------------------------------
# 같은 문단에서 수식·첨자 표기만 달라진 경우(첨자 순서, 조각 경계 등): 원문에서 바뀐 부분을 번역문에도 그대로 고친다
# ---------------------------------------------------------------------------

_TOK_RE = re.compile(r"</?(?:m|sub|sup)>|[A-Za-z]+|\d+|\S", re.S)


def _toks(text: str) -> list:
    """공백을 뺀 토큰들: (글자, <m> 안인가, 시작 위치, 끝 위치)"""
    out = []
    inside = False
    for m in _TOK_RE.finditer(text or ""):
        t = m.group(0)
        if t == "<m>":
            inside = True
        out.append((t, inside or t == "</m>", m.start(), m.end()))
        if t == "</m>":
            inside = False
    return out


def _prose_word(tok) -> bool:
    """수식 밖의 영어 단어(번역문에는 남아 있지 않다)"""
    return not tok[1] and len(tok[0]) >= 3 and tok[0].isalpha()


def _frag_re(toks: list) -> "re.Pattern":
    """토큰 조각을 찾는 패턴(토큰 사이 공백은 있어도 없어도 된다). 앞뒤가 영숫자 토큰이면 단어 중간에서 시작·끝나지 않게."""
    body = r"\s*".join(re.escape(t[0]) for t in toks)
    if toks and toks[0][0][0].isalnum():
        body = r"(?<![A-Za-z0-9])" + body
    if toks and toks[-1][0][-1].isalnum():
        body = body + r"(?![A-Za-z0-9])"
    return re.compile(body)


def _transfer_spans(old_text, new_text, ko, ot, nt, hunks, first) -> Optional[list]:
    """transfer의 핵심: 원문에서 달라진 조각들을 번역문에서 찾아 (시작, 끝, 바꿀 글) 목록으로. 못 찾으면 None.
    긴 조각부터 자리를 차지하고(큰 조각 안에 든 작은 조각과 헷갈리지 않게), 같은 모양이 원문의 바뀌지 않는 곳에도
    있으면 앞뒤 토큰을 붙여(first 쪽부터) 구별한다."""

    def grow(h) -> bool:
        order = ("left", "right") if first == "left" else ("right", "left")
        for side in order:
            if side == "left" and h[0] > h[4]:
                h[0] -= 1
                h[2] -= 1
                return True
            if side == "right" and h[1] < h[5]:
                h[1] += 1
                h[3] += 1
                return True
        return False

    # 삽입만 있는 곳은 앞뒤 토큰을 붙잡는다
    for h in hunks:
        if h[0] == h[1]:
            if h[0] > h[4] and h[1] < h[5]:
                h[0] -= 1
                h[2] -= 1
                h[1] += 1
                h[3] += 1
            elif not grow(h):
                return None
    key = lambda h: ("".join(t[0] for t in ot[h[0] : h[1]]), "".join(t[0] for t in nt[h[2] : h[3]]))
    span_of = lambda h: (ot[h[0]][2], ot[h[1] - 1][3])

    def free(matches, claimed):
        return [m for m in matches if not any(m.start() < b and a < m.end() for a, b in claimed)]

    for _ in range(12):
        groups: dict = {}
        for h in hunks:
            groups.setdefault(key(h), []).append(h)
        order = sorted(groups, key=lambda k: -len(k[0]))
        claimed: list = []
        bad = []
        olds = collections.Counter(k[0] for k in groups)
        for k in order:
            hs = groups[k]
            ms = free(list(_frag_re(ot[hs[0][0] : hs[0][1]]).finditer(old_text)), claimed)
            if olds[k[0]] > 1 or sorted((m.start(), m.end()) for m in ms) != sorted(span_of(h) for h in hs):
                bad.extend(hs)
                continue
            claimed.extend((m.start(), m.end()) for m in ms)
        if not bad:
            break
        for h in bad:
            if not grow(h):
                return None
    else:
        return None
    # 번역문에서도 같은 순서로 찾는다(원문에서 바뀐 횟수와 똑같이 나와야 한다)
    spans = []
    claimed = []
    for k in order:
        hs = groups[k]
        h = hs[0]
        ms = free(list(_frag_re(ot[h[0] : h[1]]).finditer(ko)), claimed)
        if len(ms) != len(hs):
            return None
        rep = new_text[nt[h[2]][2] : nt[h[3] - 1][3]] if h[3] > h[2] else ""
        for m in ms:
            spans.append((m.start(), m.end(), rep))
            claimed.append((m.start(), m.end()))
    spans.sort()
    if any(spans[x][1] > spans[x + 1][0] for x in range(len(spans) - 1)):
        return None
    return spans


def transfer(old_text: str, new_text: str, ko: str) -> Optional[str]:
    """예전 원문 → 새 원문의 차이가 수식·첨자 표기뿐이면(번역문에도 같은 모양으로 들어 있는 부분), 번역문에서 같은 곳을
    같은 방식으로 고쳐 쓴다(공백 차이는 무시). 영어 단어가 달라졌거나 번역문에서 그 부분을 정확히 찾을 수 없으면 None.

    영어 단어(수식 밖 세 글자 이상)를 기준점으로 두 원문을 맞춰 보고, 단어 사이 구간에서 달라진 부분만 고친다."""
    import difflib

    old_text = _SOFT_HYPHEN.sub("", old_text)  # (줄 끝 소프트 하이픈으로 나뉜 낱말을 새 분석기는 잇는다: 'in(U+00AD) dustry' → 'industry')
    ot = _toks(old_text)
    nt = _toks(new_text)
    # 문단 끝에 잘못 붙어 있던 조각(식 번호 '(4)', 큰 괄호 조각 '(')이나 저작권 줄('Copyright © 2015 John Wiley & Sons, Ltd.',
    # 번역에도 원문 그대로 남아 있다)만 빠졌으면 번역문의 끝에서도 그 조각을 뺀다
    if 0 < len(nt) < len(ot) and [t[0] for t in ot[: len(nt)]] == [t[0] for t in nt]:
        tail = ot[len(nt) :]
        pub = bool(_PUB_TAIL.match(old_text[tail[0][2] :]))
        if (pub or not any(t[1] or _prose_word(t) for t in tail)) and not _HANGUL.search("".join(t[0] for t in tail)):
            m = re.search(r"\s*" + r"\s*".join(re.escape(t[0]) for t in tail) + r"\s*$", ko)
            if m and m.start() > 0:
                return ko[: m.start()]
    ow = [i for i, t in enumerate(ot) if _prose_word(t)]
    nw = [j for j, t in enumerate(nt) if _prose_word(t)]
    sm = difflib.SequenceMatcher(None, [ot[i][0] for i in ow], [nt[j][0] for j in nw], autojunk=False)
    anchors = []  # 영어 단어(또는 줄 끝 하이픈으로 갈렸던 단어 묶음)의 토큰 범위: (예전 시작, 끝, 새 시작, 끝)
    for tag, a1, a2, b1, b2 in sm.get_opcodes():
        if tag == "equal":
            anchors.extend((ow[a1 + k], ow[a1 + k] + 1, nw[b1 + k], nw[b1 + k] + 1) for k in range(a2 - a1))
            continue
        if a1 == a2 or b1 == b2:
            return None  # 영어 단어가 생기거나 사라짐 → 다시 번역
        os_, oe, ns_, ne = ow[a1], ow[a2 - 1] + 1, nw[b1], nw[b2 - 1] + 1
        joined_o = "".join(t[0] for t in ot[os_:oe] if t[0] != "-")
        joined_n = "".join(t[0] for t in nt[ns_:ne] if t[0] != "-")
        if joined_o != joined_n or not all(t[0].isalpha() or t[0] == "-" for t in ot[os_:oe] + nt[ns_:ne]):
            return None
        anchors.append((os_, oe, ns_, ne))
    bounds = [(0, 0, 0, 0)] + anchors + [(len(ot), len(ot), len(nt), len(nt))]
    hunks = []  # [예전 시작, 끝, 새 시작, 끝, 구간 처음, 구간 끝]
    for p, q in zip(bounds, bounds[1:]):
        o = ot[p[1] : q[0]]
        n = nt[p[3] : q[2]]
        if [t[0] for t in o] == [t[0] for t in n]:
            continue
        a = 0
        while a < len(o) and a < len(n) and o[a][0] == n[a][0]:
            a += 1
        b = 0
        while b < len(o) - a and b < len(n) - a and o[-1 - b][0] == n[-1 - b][0]:
            b += 1
        hunks.append([p[1] + a, q[0] - b, p[3] + a, q[2] - b, p[1], q[0]])
    if not hunks:
        return ko
    pieces = lambda t: collections.Counter(_norm(p) for p in M_RE.findall(t))  # noqa: E731
    # 번역할 때 이미 새 원문처럼 조각을 나눠 쓴 번역(수식 조각이 새 원문과 똑같다)은 그대로 쓴다.
    # 조각 경계만 옮겨진 것이 아니라 글 자체가 달라졌으면(문단 끝에 붙어 있던 식 번호 '(4)'가 빠진 것 등) 번역문에서도 고쳐야 한다
    untagged = lambda toks: [t[0] for t in toks if t[0] not in ("<m>", "</m>")]  # noqa: E731
    if untagged(ot) == untagged(nt) and pieces(ko) == pieces(new_text) and _outside(ko).count("□") == _outside(new_text).count("□"):
        return ko
    for first in ("left", "right"):
        spans = _transfer_spans(old_text, new_text, ko, ot, nt, [h[:] for h in hunks], first)
        if spans is not None:
            break
    else:
        return None
    out = []
    pos = 0
    for a, b, rep in spans:
        head = ko[pos:a]
        if not rep and head.endswith(" ") and b < len(ko) and _HANGUL.match(ko[b]):
            head = head[:-1]  # 지운 조각 뒤에 붙어 있던 조사는 앞 낱말에 붙인다
        out.append(head)
        out.append(rep)
        pos = b
    out.append(ko[pos:])
    res = re.sub(r"(?<=\S) {2,}(?=\S)", " ", "".join(out))
    res = re.sub(r"\s+</m>", "</m>", res)  # 조각 끝을 옮기고 남은 조각 안 공백('σ) </m> [27]')
    # 확인: 한글은 그대로, 수식 조각은 새 원문과 같은 것들(예전 번역이 원문과 달랐던 조각 — 번역하며 빠뜨리거나
    # 조각 안을 옮겨 쓴 것 — 은 그 차이 그대로만 남는다), 수식 밖 □ 개수도 같다
    if _HANGUL.findall(res) != _HANGUL.findall(ko):
        return None
    if pieces(res) - pieces(new_text) != pieces(ko) - pieces(old_text) or pieces(new_text) - pieces(res) != pieces(old_text) - pieces(ko):
        return None
    if _outside(res).count("□") != _outside(new_text).count("□"):
        return None
    if res.count("<m>") != res.count("</m>") or re.search(r"<m>(?:(?!</m>).)*<m>", res, re.S):
        return None
    return res if ko.endswith(" ") else res.rstrip(" ")


# ---------------------------------------------------------------------------
# 한 문단이 [글, 식, 글 …]로 나뉜 경우
# ---------------------------------------------------------------------------


def _blocks_of(seg: dict, bmap: dict) -> list:
    return [(bmap[b]["page"], bmap[b]["bbox"]) for b in seg.get("blocks", []) if b in bmap]


def split_run(old_seg: dict, run: list, nbmap: dict, ko: str) -> Optional[dict]:
    """old_seg가 새 분석에서 run(글·수식 문단들, 읽기 순서)으로 나뉘었을 때 번역 ko를 글 문단마다 나눈다.
    결과: {새 글 문단 ID: (번역, 새 글에 그대로 맞는가)} — 깔끔하게 나눌 수 없으면 None."""
    old_text = old_seg.get("text") or ""
    old_p = M_RE.findall(old_text)
    old_mb = old_seg.get("mb")
    if not old_p or not old_mb or len(old_mb) != len(old_p) or any(r is None for r in old_mb):
        return None
    old_ub = old_seg.get("ub")
    nbare = _outside(old_text).count("□")
    if nbare and (not old_ub or len(old_ub) != nbare):
        old_ub = None
    is_f = [s.get("kind") == "formula" for s in run]
    # 글 문단 자리: 식과 식 사이마다 글 문단은 많아야 하나
    slots: list = [[]]
    for i, f in enumerate(is_f):
        if f:
            slots.append([])
        else:
            slots[-1].append(i)
    if any(len(sl) > 1 for sl in slots):
        return None
    regions = [_blocks_of(s, nbmap) for s in run]

    def home(rect):
        if rect is None:
            return None
        hits = [k for k, bl in enumerate(regions) if any(_inside(rect, b) for b in bl)]
        return hits[0] if len(hits) == 1 else None

    p_home = [home(r) for r in old_mb]
    if any(h is None for h in p_home):
        return None
    u_home = [home(u) for u in old_ub] if old_ub else []

    def tail_num(s):
        t = s.get("text") or ""
        last = t.rfind("</m>")
        m = _EQNUM.search(t[last + 4 :] if last >= 0 else t)
        return m.group(0) if m else None

    def num_pat(num):
        inner = re.sub(r"\s+", "", num)[1:-1]
        return r"\(\s*" + re.escape(inner) + r"\s*\)"

    # 예전 글: 글자마다 어느 새 문단 몫인가(조각·□는 원문 위치로, 나머지 글은 앞뒤 조각으로)
    seq: list = []
    owner: list = []
    pi = ui = 0
    for kind, val in _tokens(old_text):
        if kind == "m":
            seq.append(f"<m>{val}</m>")
            owner.append(p_home[pi])
            pi += 1
            continue
        for ch in val:
            seq.append(ch)
            if ch == "□" and old_ub is not None:
                owner.append(u_home[ui] if ui < len(u_home) else None)
                ui += 1
            else:
                if ch == "□":
                    ui += 1
                owner.append(None)
    n = len(seq)
    k = 0
    while k < n:
        if owner[k] is not None:
            k += 1
            continue
        a = k
        while k < n and owner[k] is None:
            k += 1
        b = k
        left = owner[a - 1] if a > 0 else None
        right = owner[b] if b < n else None
        if left is not None and left == right:
            # 같은 문단의 두 조각 사이
            for x in range(a, b):
                owner[x] = left
            continue
        if left is not None and is_f[left]:
            chunk = "".join(seq[a:b])
            num = tail_num(run[left])
            m = re.match(r"[\s,.;:]*" + num_pat(num) + r"[\s,.;:]*", chunk) if num else re.match(r"[\s,.;:]*", chunk)
            if not m:
                return None
            # 글자 단위 seq와 chunk 길이가 같다(조각 없는 구간)
            for x in range(a, a + m.end()):
                owner[x] = left
            a += m.end()
        if right is not None and is_f[right]:
            j = b
            while j > a and seq[j - 1].isspace():
                j -= 1
            for x in range(j, b):
                owner[x] = right
            b = j
        if a >= b:
            continue
        if left is not None and not is_f[left]:
            fill = left
        elif right is not None and not is_f[right]:
            fill = right
        else:
            lo = left if left is not None else -1
            hi = right if right is not None else len(run)
            cands = [i for i in range(lo + 1, hi) if not is_f[i]]
            if len(cands) != 1:
                if "".join(seq[a:b]).strip():
                    return None
                fill = left if left is not None else right
            else:
                fill = cands[0]
        for x in range(a, b):
            owner[x] = fill
    order: list = []
    for o in owner:
        if not order or order[-1] != o:
            order.append(o)
    if order != sorted(set(order)):
        return None
    old_part = {i: "".join(seq[x] for x in range(n) if owner[x] == i) for i in range(len(run))}

    # 번역문에서 식이 차지하는 자리
    kt = _tokens(ko)
    flat = "".join(f"<m>{t[1]}</m>" if t[0] == "m" else t[1] for t in kt)
    starts = []
    pos = 0
    for t in kt:
        starts.append(pos)
        pos += len(f"<m>{t[1]}</m>") if t[0] == "m" else len(t[1])
    at = _piece_slots(kt, old_p)
    if at is None:
        return None
    cuts = []
    for fi in range(len(run)):
        if not is_f[fi]:
            continue
        mine = [i for i in range(len(old_p)) if p_home[i] == fi]
        if not mine:
            return None
        ks = sorted(at[i] for i in mine)
        for kk in range(ks[0], ks[-1] + 1):
            t = kt[kk]
            if t[0] == "m" and kk not in ks:
                return None
            if t[0] == "t" and re.search(r"[가-힣A-Za-z]", t[1]):
                return None
        a = starts[ks[0]]
        b = starts[ks[-1]] + len(f"<m>{kt[ks[-1]][1]}</m>")
        if _attached_left(flat, a):
            return None
        owns_bare = any(h == fi for h in u_home)
        while a > 0 and (flat[a - 1] == " " or (flat[a - 1] == "□" and owns_bare)):
            a -= 1
        num = tail_num(run[fi])
        if num:
            m = re.match(r"[\s,.;:]*" + num_pat(num), flat[b:])
            if not m:
                return None
            b += m.end()
        else:
            b += re.match(r"[,.;:]*", flat[b:]).end()
        if _attached_right(flat, b):
            return None
        cuts.append((a, b))
    if any(cuts[x][1] > cuts[x + 1][0] for x in range(len(cuts) - 1)):
        return None
    gaps = []
    prev = 0
    for a, b in cuts:
        gaps.append(flat[prev:a])
        prev = b
    gaps.append(flat[prev:])
    out: dict = {}
    for sl, gap in zip(slots, gaps):
        has = bool(_HANGUL.search(gap) or M_RE.search(gap) or re.search(r"[A-Za-z]{2,}", gap))
        if not sl:
            if has:
                return None
            continue
        i = sl[0]
        if not has:
            if re.search(r"[A-Za-z]{2,}", _outside(old_part.get(i, ""))) or M_RE.search(old_part.get(i, "")):
                return None
            continue
        s = run[i]
        piece = _tidy(gap)
        new_text = s.get("text") or ""
        if _norm(new_text) == _norm(old_part[i]):
            out[s["id"]] = (piece, True)
            continue
        sub_idx = [x for x in range(len(old_p)) if p_home[x] == i]
        sub_mb = [old_mb[x] for x in sub_idx]
        sub_ub = [old_ub[x] for x in range(len(old_ub)) if u_home[x] == i] if old_ub else None
        fixed = regroup(old_part[i], sub_mb, sub_ub, new_text, s.get("mb"), piece)
        if fixed is None:
            fixed = transfer(old_part[i], new_text, piece)
        out[s["id"]] = (fixed, True) if fixed is not None else (piece, False)
    return out


# ---------------------------------------------------------------------------
# 전체
# ---------------------------------------------------------------------------


_SENT_END = re.compile(r"(?<=[.!?])\s+")


def split_sentences(old_text: str, parts: list, ko: str) -> Optional[list]:
    """예전 문단이 새 분석에서 글 문단 여럿으로 나뉘기만 했을 때(초록 안의 두 문단 등) 번역을 문장 수대로 나눈다.
    원문 문단들의 문장 수 합이 번역의 문장 수와 같을 때만(약어 'et al.' 등으로 어긋나면 None)."""
    if len(parts) < 2 or _norm("".join(parts)) != _norm(old_text):
        return None
    counts = [len(_SENT_END.split(p.strip())) for p in parts]
    sents = _SENT_END.split(ko.strip())
    if sum(counts) != len(sents):
        return None
    out, i = [], 0
    for c in counts:
        out.append(" ".join(sents[i : i + c]))
        i += c
    return out


def _math_only(text: str) -> bool:
    return not re.search(r"[A-Za-z]{2,}", _outside(text))


_PROSE_WORD = re.compile(r"[A-Za-z]{3,}|[가-힣]{2,}")
_LABEL_RE = re.compile(r"(?:Table|Tab\.|Fig\.?|Figure|Algorithm)\s*\S{1,6}\.?", re.I)
_SENTENCE_END = re.compile(r"[.!?:;]['\")\]’”]*$")


def _has_prose(text: str) -> bool:
    """번역할 말이 든 글인가(괄호·기호 조각, 식 한 줄은 아니다)"""
    return len(_PROSE_WORD.findall(re.sub(r"</?(?:sub|sup)>", "", _outside(text)))) >= 2


def plan(old: dict, new: dict, mapping: dict, trans: dict, src_hash: Callable[[dict], str]) -> dict:
    """예전 번역(trans: {문단 ID: {'ko', 'hash', 'model'?}})을 새 분석 결과로 옮기는 계획.
    결과: {'mapping': 예전 ID → 새 ID(고친 것), 'rows': {새 ID: (번역, 원문 해시)}, 'kept', 'migrated', 'stale', 'lost',
          'stale_ids', 'lost_ids'}"""
    oseg = {s["id"]: s for s in old.get("segments", [])}
    nseg = {s["id"]: s for s in new.get("segments", [])}
    norder = {s["id"]: i for i, s in enumerate(new.get("segments", []))}
    obmap = {b["id"]: b for b in old.get("blocks", [])}
    nbmap = {b["id"]: b for b in new.get("blocks", [])}
    # 새 블록 → 그 블록을 담은 예전 블록
    def inside_old(nb, ob):
        """새 블록의 넓이 80% 넘게 예전 블록 안에 있는가(새 분석에서 위아래로 조금 넓어질 수 있다)"""
        if nb["page"] != ob["page"]:
            return False
        a, b = nb["bbox"], ob["bbox"]
        iw = min(a[2], b[2]) - max(a[0], b[0])
        ih = min(a[3], b[3]) - max(a[1], b[1])
        if iw <= 0 or ih <= 0:
            return False
        area = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
        return iw * ih >= 0.8 * area

    mapping = dict(mapping)
    rows: dict = {}
    res = {"kept": 0, "migrated": 0, "stale": 0, "lost": 0, "stale_ids": [], "lost_ids": [], "dropped": 0, "dropped_ids": []}
    taken: set = set()
    oorder = {s["id"]: i for i, s in enumerate(old.get("segments", []))}
    nb_by_page: dict = collections.defaultdict(list)
    for b in new.get("blocks", []):
        nb_by_page[b["page"]].append(b)
    HIDDEN = ("header", "footer", "margin", "reference", "meta", "keywords", "authors", "symbols", "index")
    pending: dict = collections.defaultdict(list)  # 새 글 문단 → 그 안으로 합쳐진 예전 문단들

    def landing(o):
        """예전 문단의 블록들이 새 분석에서 간 곳: (글 문단별 넓이, 숨는 곳(머리말·참고문헌 등) 넓이, 수식·그림·표 넓이, 못 찾은 넓이)"""
        homes: collections.Counter = collections.Counter()
        hidden = shown = missing = figure = 0.0
        for bid in o.get("blocks", []):
            ob = obmap.get(bid)
            if not ob:
                continue
            a = ob["bbox"]
            area = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
            hit = False
            for nb in nb_by_page[ob["page"]]:
                b = nb["bbox"]
                iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                if iw <= 0 or ih <= 0:
                    continue
                inter = iw * ih
                if inter < 0.6 * area and inter < 0.6 * max((b[2] - b[0]) * (b[3] - b[1]), 1e-6):
                    continue
                hit = True
                s = nseg.get(nb.get("seg") or "")
                if s is not None and s.get("translatable"):
                    homes[s["id"]] += inter
                elif s is None or s.get("kind") in HIDDEN or nb.get("kind") in HIDDEN:
                    hidden += inter
                else:
                    shown += inter
                    if nb.get("kind") == "figure":
                        figure += inter
            if not hit:
                missing += area
        return homes, hidden, shown, missing, figure

    def rescue(sid, o, fresh: bool = True) -> bool:
        """제 자리를 못 찾은 번역: 번역할 말이 없던 조각이면 버리고, 다른 글 문단에 합쳐졌으면 그 문단의 '이전 번역'으로 넘긴다.
        머리말·참고문헌처럼 번역하지 않는 곳, 그림 속 글(이름표·범례, 2026-11 사용자 '그림에 든 글자는 번역하지 말 것')이 됐으면 버린다.
        말이 든 글이 수식·표 자리가 됐으면 구하지 못한 것이다(False)."""
        homes, hidden, shown, missing, figure = landing(o)
        if homes:
            home = homes.most_common(1)[0][0]
            mapping[sid] = home
            if fresh:
                pending[home].append(sid)
            return True
        if not _has_prose(o.get("text") or "") or (hidden + figure > 0 and hidden + figure >= 0.7 * (hidden + shown + missing)):
            res["dropped"] += 1
            res["dropped_ids"].append(sid)
            return True
        return False

    for sid, t in trans.items():
        o = oseg.get(sid)
        if not o or not o.get("translatable"):
            res["dropped_ids"].append(sid)  # 화면에 쓰이지 않던 번역 행(없는 문단, 번역하지 않는 문단)
            continue
        if t.get("hash") != src_hash(o):
            # 이미 '이전 번역'인 행은 그대로 옮겨진다. 제 문단이 없어졌으면 합쳐진 글 문단으로 보낸다
            if not mapping.get(sid):
                rescue(sid, o, fresh=False)
            continue
        nid = mapping.get(sid)
        n = nseg.get(nid) if nid else None
        if n is not None and src_hash(n) == t["hash"] and nid not in taken:
            taken.add(nid)
            res["kept"] += 1
            continue
        # 예전 문단 자리에서 나온 새 문단들
        oblocks = [obmap[b] for b in o.get("blocks", []) if b in obmap]
        run_ids = []
        for s in new.get("segments", []):
            bl = [nbmap[b] for b in s.get("blocks", []) if b in nbmap]
            if bl and all(any(inside_old(nb, ob) for ob in oblocks) for nb in bl):
                run_ids.append(s["id"])
        run_ids.sort(key=lambda x: norder[x])
        run = [nseg[x] for x in run_ids]
        texts = [s for s in run if s.get("translatable")]
        # 새 분석기가 번역하지 않기로 한 문단(출판 정보·키워드·기호 목록·목차)은 번역을 버려도 된다
        if n is not None and n.get("kind") in ("meta", "keywords", "symbols", "index") and not n.get("translatable"):
            res["dropped"] += 1
            continue
        if not texts:
            # 수식이 된 문단(원래 수식뿐이던 글) → 번역을 버려도 된다
            if run and all(s.get("kind") == "formula" for s in run) and _math_only(o.get("text") or ""):
                res["dropped"] += 1
                res["dropped_ids"].append(sid)
                if run_ids:
                    mapping[sid] = run_ids[0]
                continue
            if rescue(sid, o):
                continue
            res["lost"] += 1
            res["lost_ids"].append(sid)
            continue
        model = t.get("model") or ""
        # 문단 앞에 붙어 있던 'Abstract' 머리글이 소제목으로 떨어져 나갔으면(새 분석기) 번역 앞의 '초록'만 떼어 나눠 담는다
        lead = ABSTRACT_LEAD_RE.match(o.get("text") or "")
        if (
            lead
            and len(run) == 2
            and run[0].get("kind") == "heading"
            and ABSTRACT_LEAD_RE.match(run[0].get("text") or "")
            and _norm(o["text"][lead.end() :]) == _norm(run[1].get("text"))
            and not taken & {run[0]["id"], run[1]["id"]}
        ):
            k = KO_ABSTRACT_RE.match(t["ko"])
            end = k.end() if k else 0
            rows[run[0]["id"]] = (t["ko"][:end].strip(" :.：—–-") or run[0]["text"], src_hash(run[0]), model)
            rows[run[1]["id"]] = (t["ko"][end:], src_hash(run[1]), model)
            mapping[sid] = run[1]["id"]
            taken |= {run[0]["id"], run[1]["id"]}
            res["migrated"] += 1
            continue
        if len(run) == 1:
            s = run[0]
            if s["id"] in taken:
                if rescue(sid, o):
                    continue
                res["lost"] += 1
                res["lost_ids"].append(sid)
                continue
            fixed = regroup(o.get("text") or "", o.get("mb") or [], o.get("ub"), s.get("text") or "", s.get("mb"), t["ko"]) if o.get("mb") else None
            if fixed is None:
                fixed = transfer(o.get("text") or "", s.get("text") or "", t["ko"])
            mapping[sid] = s["id"]
            taken.add(s["id"])
            if fixed is not None:
                rows[s["id"]] = (fixed, src_hash(s), model)
                res["migrated"] += 1
            else:
                rows[s["id"]] = (t["ko"], STALE_PREFIX + t["hash"], model)
                res["stale"] += 1
                res["stale_ids"].append(s["id"])
            continue
        if any(s["id"] in taken for s in texts):
            if rescue(sid, o):
                continue
            res["lost"] += 1
            res["lost_ids"].append(sid)
            continue
        parts = split_run(o, run, nbmap, t["ko"])
        if parts is None and len(run) == len(texts):
            ko_parts = split_sentences(o.get("text") or "", [s.get("text") or "" for s in texts], t["ko"])
            parts = {s["id"]: (k, True) for s, k in zip(texts, ko_parts)} if ko_parts else None
        mapping[sid] = texts[0]["id"]
        if parts is None:
            # 나눌 수 없으면 첫 글 문단에 통째로(이전 번역) — 나머지 글 문단은 새로 번역
            rows[texts[0]["id"]] = (t["ko"], STALE_PREFIX + t["hash"], model)
            taken.add(texts[0]["id"])
            res["stale"] += 1
            res["stale_ids"].append(texts[0]["id"])
            continue
        for s in texts:
            taken.add(s["id"])
            if s["id"] not in parts:
                continue
            ko_part, fresh = parts[s["id"]]
            if fresh:
                rows[s["id"]] = (ko_part, src_hash(s), model)
                res["migrated"] += 1
            else:
                rows[s["id"]] = (ko_part, STALE_PREFIX + t["hash"], model)
                res["stale"] += 1
                res["stale_ids"].append(s["id"])
    # 다른 문단과 합쳐진 문단들(읽기 순서가 바로잡혀 이어진 문단, 'Table 2' 이름표 + 설명): 예전 번역을 차례대로 이어 새 문단에 담는다.
    # 이름표나 끝난 문장 뒤에 이어 붙은 것이고 원문이 그대로면 온전한 번역, 문장 중간에서 이어진 것이면 '이전 번역'(다시 번역)
    for home, sids in pending.items():
        sids.sort(key=lambda x: oorder.get(x, 0))
        n = nseg[home]
        ko = " ".join(trans[x]["ko"].strip() for x in sids)
        model = trans[sids[0]].get("model") or ""
        if home in taken:
            if home in rows and rows[home][1].startswith(STALE_PREFIX):
                first = min((k for k, v in mapping.items() if v == home and k in oorder and k not in sids), key=lambda x: oorder[x], default=None)
                before = first is not None and oorder[first] > oorder[sids[0]]
                rows[home] = ((ko + " " + rows[home][0]) if before else (rows[home][0] + " " + ko), rows[home][1], rows[home][2])
            res["dropped"] += len(sids)
            res["dropped_ids"] += sids
            continue
        parts = [oseg[x].get("text") or "" for x in sids]
        whole = _norm(" ".join(parts)) == _norm(n.get("text") or "")
        joined_ok = all(_LABEL_RE.fullmatch(_outside(p).strip()) or _SENTENCE_END.search(_outside(p).strip()) for p in parts[:-1])
        taken.add(home)
        if whole and joined_ok:
            rows[home] = (ko, src_hash(n), model)
            res["migrated"] += 1
        else:
            rows[home] = (ko, STALE_PREFIX + trans[sids[0]]["hash"], model)
            res["stale"] += 1
            res["stale_ids"].append(home)
    res["mapping"] = mapping
    res["rows"] = rows
    return res


def acceptable(res: dict, translated: int) -> bool:
    """새 분석 결과로 바꿔도 되는가: 버려지는 번역이 없고, 다시 번역할 문단이 아주 적을 때"""
    return res["lost"] == 0 and res["stale"] <= max(4, int(0.05 * max(translated, 1)))
