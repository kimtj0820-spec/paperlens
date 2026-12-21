"""논문의 학술지 이름을 PDF에서 AI 없이 찾는다(서재 검색용).

차례: PDF 속 XMP의 prism:publicationName → 1쪽 'Contents lists available at ScienceDirect <이름> journal homepage'
→ 1쪽 머리·꼬리와 2·3쪽 머리글·바닥글의 서지 줄('<이름> 53 (2021) 101344' 꼴) → SAE 번호 → PDF 정보 subject의 약어.
확실하지 않으면 ""(잘못된 이름을 붙이느니 비워 둔다)."""

from __future__ import annotations

import re
from collections import Counter

import pymupdf

# 학술지 이름: 대문자로 시작하는 낱말·약어(J., Am.)와 사이의 작은 낱말. 숫자는 없다.
_WORD = r"(?:[A-Z][A-Za-z'’\-]*\.?|of|and|for|in|on|the|with|&|de|la|der|und)"
_NAME = rf"(?P<name>[A-Z][A-Za-z'’\-]*\.?(?: {_WORD}){{0,11}})"
_YEAR = r"(?:19|20)\d\d"
# 서지 줄 꼴(줄 처음부터, 또는 '저자 et al. / ' 뒤)
_CITES = [
    rf"{_NAME},? \d+ \({_YEAR}\) \d",  # Journal of Sound and Vibration 483 (2020) 115425
    rf"{_NAME},? Vol\. ?\d+,? No\. ?\d+",  # Journal of Computational Acoustics, Vol. 10, No. 1 (2002)
    rf"{_NAME} \({_YEAR}\) \d+\(\d+\)",  # Journal of Sound and Vibration (1982) 80(2), 247-266
    rf"{_NAME},? {_YEAR}, \d+, \d+$",  # Acoustics 2026, 8, 31 (MDPI)
    rf"{_NAME}, {_YEAR}, \d+\(\d+\)",  # J. Eng. Mech., 2015, 141(4): 04014145 (ASCE)
    rf"{_NAME} \d+ \(\d+\), [A-Z][a-z]+ {_YEAR}",  # J. Acoust. Soc. Am. 158 (1), July 2025
]
_CITE_RES = [re.compile(r"^(?:.{1,80}? / )?" + c) for c in _CITES]
# 대문자로만 쓴 이름 줄: INTERNATIONAL JOURNAL FOR NUMERICAL METHODS IN ENGINEERING (뒤에 권·쪽이 붙기도)
_CAPS = re.compile(r"^(?P<name>(?:[A-Z]+ )*JOURNAL(?: [A-Z&]+)+?)(?: \d+, \d+, pp\..*)?$")
_SMALL = {"of", "and", "for", "in", "on", "the", "with", "de", "la", "der", "und"}
_NOT_NAME = re.compile(r"^(?:Fig|Figure|Table|Eq|Equation|Section|Vol|No|Page|Received|Accepted|Published|Available|Copyright|Downloaded)\b", re.I)


def _clean(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip(" ,;:")
    if not name or len(name) < 4 or len(name) > 120 or _NOT_NAME.match(name) or re.search(r"\d", name) or name.split()[-1] in _SMALL:
        return ""
    return name


def _title_case(caps: str) -> str:
    words = caps.lower().split()
    return " ".join(w if i and w in _SMALL else w.capitalize() for i, w in enumerate(words))


_ALLCAPS = re.compile(r"^[A-Z&]+(?: [A-Z&]+)*$")
_GOES_ON = re.compile(rf"^(?:Vol\.|\d+ \({_YEAR}\)|\d+, \d+, pp\.)")


def _lines(page) -> list[str]:
    """쪽의 글 줄. 여러 줄로 나뉜 이름(대문자 줄들, 다음 줄이 'Vol. 32'·'57, 1, pp.'로 이어짐)은 한 줄로 붙인다."""
    out: list[str] = []
    for ln in page.get_text().splitlines():
        ln = re.sub(r"\s+", " ", ln).strip()
        if not ln:
            continue
        if out and ((_ALLCAPS.match(ln) and _ALLCAPS.match(out[-1])) or _GOES_ON.match(ln)):
            out[-1] += " " + ln
        else:
            out.append(ln)
    return out


def _cite_names(lines: list[str]) -> list[str]:
    out = []
    for ln in lines:
        for rx in _CITE_RES:
            m = rx.match(ln)
            if m and (n := _clean(m["name"])):
                out.append(n)
                break
        else:
            m = _CAPS.match(ln)
            if m and (n := _clean(_title_case(m["name"]))):
                out.append(n)
    return out


def _name(doc: pymupdf.Document) -> str:
    xmp = doc.get_xml_metadata() or ""
    m = re.search(r"<prism:publicationName>\s*([^<]+?)\s*</prism:publicationName>|prism:publicationName=\"([^\"]+)\"", xmp)
    if m and (n := _clean(m[1] or m[2])):
        return n
    if not doc.page_count:
        return ""
    first = _lines(doc[0])
    m = re.search(r"Contents lists available at ScienceDirect (.+?) journal homepage", " ".join(first[:12]))
    if m and (n := _clean(m[1])):
        return n
    # 1쪽은 머리 12줄·꼬리 8줄, 2·3쪽은 머리글·바닥글(4줄씩). 본문 참고문헌을 잘못 잡지 않도록 1쪽 밖의 것은 두 쪽에 나와야 쓴다.
    on_first = _cite_names(first[:12] + first[-8:])
    if on_first:
        return Counter(on_first).most_common(1)[0][0]
    later = Counter()
    for i in range(1, min(3, doc.page_count)):
        ls = _lines(doc[i])
        later.update(set(_cite_names(ls[:4] + ls[-4:])))
    if later and (best := later.most_common(1)[0])[1] >= 2:
        return best[0]
    if first and re.fullmatch(r"\d{4}-01-\d{4}", first[0]) and any(ln.startswith("Published ") for ln in first[1:3]):
        return "SAE Technical Paper"
    # PDF 정보의 약어 꼴: 'J. Acoust. Soc. Am..2025.158:84'
    m = re.match(rf"^(.+?\.?)\.{_YEAR}\.\d+:\S+$", (doc.metadata or {}).get("subject") or "")
    return _clean(m[1]) if m else ""


def _short(abbr: str, full: str) -> bool:
    """abbr가 full의 약어인가: 작은 낱말을 뺀 낱말 수가 같고, 낱말마다 첫 글자가 같고 글자가 차례로 들어 있음(Engng ⊂ Engineering).
    한 글자 낱말은 절반 미만(저자 이름 머리글자 'A. A.'를 막는다), 하나는 실제로 줄어 있어야 한다."""
    a = [w.strip(".").lower() for w in abbr.split()]
    f = [w.lower() for w in full.split() if w.lower() not in _SMALL]
    if len(a) < 2 or len(a) != len(f) or 2 * sum(len(w) == 1 for w in a) >= len(a) or a == f:
        return False
    def inside(x: str, y: str) -> bool:
        it = iter(y)
        return all(ch in it for ch in x)
    return all(x and x[0] == y[0] and inside(x, y) for x, y in zip(a, f))


def _phrases(text: str, n: int):
    """글에서 대문자로 시작하는 낱말 n개(사이의 of·and 같은 작은 낱말은 셈하지 않음)로 된 구절들"""
    toks = [t.strip(",;:()") for t in text.split()]
    for i, t in enumerate(toks):
        if not t[:1].isupper():
            continue
        got, j = 0, i
        while j < len(toks) and got < n:
            w = toks[j]
            if w.lower() in _SMALL and got:
                j += 1
                continue
            if not w[:1].isupper():
                break
            got += 1
            j += 1
        if got == n and toks[j - 1].lower() not in _SMALL:
            yield " ".join(toks[i:j])


def _other_form(doc: pymupdf.Document, name: str) -> str:
    """앞 세 쪽 글에서 학술지 이름의 다른 꼴을 찾는다: 풀네임이면 약어(Int. J. Numer. Meth. Engng), 약어면 풀네임. 가장 많이 나온 것"""
    text = re.sub(r"\s+", " ", " ".join(doc[i].get_text() for i in range(min(3, doc.page_count))))
    is_abbr = "." in name
    n = len(name.split()) if is_abbr else sum(w.lower() not in _SMALL for w in name.split())
    if is_abbr:  # 풀네임 뒤의 문장 끝 마침표는 뗀다
        found = Counter(q for p in _phrases(text, n) if "." not in (q := p.rstrip(".")) and _short(name, q))
    else:
        found = Counter(p for p in _phrases(text, n) if _short(p, name))
    return _clean(found.most_common(1)[0][0]) if found else ""


def from_pdf(doc: pymupdf.Document) -> tuple[str, str]:
    """(학술지 이름, 논문에 함께 적힌 약어). 이름이 약어로만 잡혔고 논문에 풀네임이 있으면 (풀네임, 약어)."""
    name = _name(doc)
    other = _other_form(doc, name) if name and doc.page_count else ""
    return (other, name) if other and "." in name else (name, other)


def from_path(path) -> tuple[str, str]:
    try:
        with pymupdf.open(path) as doc:
            return from_pdf(doc)
    except Exception:
        return "", ""
