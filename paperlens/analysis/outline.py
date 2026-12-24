"""목차 만들기(build_toc): PDF 책갈피나 문단의 제목에서."""

from __future__ import annotations

import re
from typing import Optional

import pymupdf

from .common import _norm_key
from .migrate import RUNIN_HEAD_RE  # 문단 첫머리 절 제목(번역 흠 검사와 같이 씀)
from .patterns import BACK_HEAD_RE


def build_toc(doc: pymupdf.Document, segments: list[dict]) -> list[dict]:
    toc = []
    try:
        outline = doc.get_toc(simple=True)
    except Exception:
        outline = []
    heads = [s for s in segments if s["kind"] in ("heading", "title")]

    if outline and len(outline) >= 2:
        for lvl, title, pg in outline:
            entry = {"title": title.strip(), "page": max(1, int(pg)), "level": int(lvl), "seg": None}
            nt = _norm_key(title)
            for h in heads:
                nh = _norm_key(h["plain"])
                # 절 이름이 논문 제목 안에 들어 있어도('Polynomial Chaos Expansion') 제목 문단으로 잇지 않는다
                if h["page"] in (pg, pg - 1, pg + 1) and nt and ((nt in nh and h["kind"] != "title") or nh in nt):
                    entry["seg"] = h["id"]
                    break
            toc.append(entry)
        # 책갈피가 절 제목이 아니라 문서 안 자리 이름이면('s1', 'l', 'n1', 'd1' …: JASA PDF) 쓰지 않고 아래처럼 제목 문단으로 만든다:
        # 제목 대부분이 세 글자 이하이거나, 제목 문단이 셋 넘게 있는데 어느 것과도 맞지 않을 때
        short = sum(1 for _lvl, title, _pg in outline if len(title.strip()) <= 3)
        if not (2 * short > len(outline) or (len(heads) > 3 and not any(e["seg"] for e in toc))):
            return toc
        toc = []
    # 문단 첫머리 절 제목('2.3.1. Methodology for … uncertainties. The …')도 넣는다: 번호의 윗자리('2.3')가 앞에 나온 절일 때만
    # (본문 목록의 '1.1. Compute …'는 넣지 않는다).
    # 번호 붙은 제목의 층은 번호 모양이 처음 나온 차례로 정한다(JASA: 'IV.' → 1, 'A.' → 2, '1.' → 3. 보통 논문: '2.' → 1, '2.3' → 2).
    # 레이아웃 모델의 층은 'A.' 아래의 '1.'을 1층으로 두기도 해 목차 들여쓰기가 거꾸로 되었다.
    # 번호 없는 뒷부분 제목('ACKNOWLEDGMENTS', 'Data availability', 'AUTHOR DECLARATIONS')은 1층이고, 대문자로만 쓴 뒷부분 제목 바로 아래의
    # 대문자만이 아닌 제목('Conflict of Interest')은 그 아래 2층이다(글자 크기로 정한 층은 마지막 절 아래 2층으로 들어갔다: JASA)
    styles: list[str] = []

    def level_of(s: dict) -> Optional[int]:
        """번호 붙은 제목의 층(번호가 없으면 None)"""
        t = s["plain"]
        m = re.match(r"^\s*(?:([IVX]+)|([A-Z])|(\d+(?:\.\d+)*))\.?\s", t)
        st = "" if not m else "roman" if m.group(1) else "upper" if m.group(2) else "arabic"
        if not st or (st != "arabic" and not re.match(r"^\s*[A-Z]+\.\s", t)):  # 글자 번호는 'A. …'·'IV. …'처럼 마침표가 있어야
            return None
        if st not in styles:
            styles.append(st)
        return styles.index(st) + 1 + (m.group(3).count(".") if st == "arabic" else 0)

    nums: set[str] = set()
    under_back = False  # 대문자로만 쓴 뒷부분 제목 바로 아래인가
    section = 1  # 지금 번호 붙은 절의 층
    for s in segments:
        if s["kind"] == "heading":
            t = s["plain"].strip()
            # 교재의 예제 제목('Example 3.1')은 그 예제가 든 절 한 층 아래, 풀이 제목('Solution')은 목차에 넣지 않는다
            # (글자 크기로 정한 층이라 절보다 바깥에 나오고 'Solution'이 여러 번 되풀이되었다)
            if re.match(r"^\s*solutions?\s*:?\s*$", t, re.I):
                continue
            if re.match(r"^\s*example\s+\d+(?:\.\d+)*\b", t, re.I):
                toc.append({"title": t[:120], "page": s["page"], "level": section + 1, "seg": s["id"]})
                continue
            level = level_of(s)
            if level is not None:
                under_back = False
                section = level
            else:
                caps = t.upper() == t and any(c.isalpha() for c in t)
                if under_back and not caps:
                    level = 2
                else:
                    back = bool(BACK_HEAD_RE.match(t) or re.match(r"^\s*author declarations?\s*$", t, re.I))
                    level = 1 if back else (s["level"] or 1)
                    under_back = back and caps
            toc.append({"title": t[:120], "page": s["page"], "level": level, "seg": s["id"]})
            m = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s", s["plain"])
            if m:
                nums.add(m.group(1))
        elif s["kind"] in ("text", "list"):
            m = RUNIN_HEAD_RE.match(s["plain"])
            if m and m.group(1).rsplit(".", 1)[0] in nums:
                nums.add(m.group(1))
                toc.append({"title": f"{m.group(1)}. {m.group(2)}"[:120], "page": s["page"], "level": level_of(s), "seg": s["id"]})
    return toc
