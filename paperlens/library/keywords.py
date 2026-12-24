"""서재 목록에서 제목 밑에 보이는 논문 키워드. AI는 부르지 않는다.

찾는 차례: 1) 논문에 저자가 적은 키워드(분석기가 1~2쪽에서 kind='keywords'로 잡은 문단)
2) PDF 문서 정보의 Keywords 3) 저장해 둔 요약의 '## 핵심 용어'(논문에 키워드가 없을 때만).
1)·2)는 분석 결과가 바뀔 때만 다시 구하면 되므로 structure.meta.json에 적어 둔다(storage.list_papers).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path
from typing import Optional

import pymupdf

from .. import langs

log = logging.getLogger("paperlens.keywords")

MAX_KEYWORDS = 8
MAX_LEN = 60  # 이보다 긴 조각은 키워드가 아니라 문장이나 잘못 붙은 글로 본다

# 'Keywords:'·'Key words'·'Index Terms—' 머리말. 앞에 붙은 'A R T I C L E I N F O' 같은 글도 함께 버린다
_LEAD_RE = re.compile(r"^.*?\b(?:keywords?|key\s+words|index\s+terms)\b\s*[:.—–-]?\s*", re.I | re.S)
_SPLIT_RE = re.compile(r"\s*[;；,，·•]\s*")
_DOI_RE = re.compile(r"\b10\.\d{4,}/")
_TERMS_HEAD_RE = re.compile(r"^##\s+(?:" + "|".join(map(re.escape, langs.TERMS_HEADINGS)) + r")\s*$")  # 어느 언어의 요약이든
_BOLD_RE = re.compile(r"^\s*[-*+]\s+\*\*(.+?)\*\*")


def _clean(word: str) -> str:
    word = unicodedata.normalize("NFKC", word)
    return re.sub(r"\s+", " ", word).strip(" .:;,-–—")


def _pick(parts: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in parts:
        w = _clean(raw)
        # 'Number(s): 47.3' 같은 분류 번호, DOI, 너무 긴 조각은 뺀다
        if not w or ":" in w or _DOI_RE.search(w) or len(w) > MAX_LEN or not re.search(r"[^\W\d_]", w):
            continue
        if w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
        if len(out) >= MAX_KEYWORDS:
            break
    return out


def _from_lines(pdf_path: Path, boxes: list[tuple[int, list[float]]]) -> list[str]:
    """구분 기호 없이 한 줄에 하나씩 적힌 키워드: PDF에서 그 자리의 줄을 다시 읽는다.
    소문자로 시작하는 줄은 앞 키워드가 길어서 넘어온 줄로 보고 붙인다."""
    lines: list[str] = []
    try:
        with pymupdf.open(pdf_path) as doc:
            for page, bbox in boxes:
                if 1 <= page <= doc.page_count:
                    lines += doc[page - 1].get_text("text", clip=pymupdf.Rect(bbox)).splitlines()
    except Exception as exc:  # PDF를 못 읽어도 목록은 떠야 한다
        log.warning("키워드 줄을 읽지 못했습니다: %s", exc)
        return []
    words: list[str] = []
    for line in lines:
        line = _clean(line)
        if not line or _LEAD_RE.fullmatch(line) or re.fullmatch(r"(?:[A-Z]\s){3,}[A-Z]?(?:\s[A-Z])*", line):
            continue  # 'Keywords:' 머리말, 'A R T I C L E I N F O'
        if words and line[0].islower():
            words[-1] += " " + line
        else:
            words.append(line)
    return _pick(words)


def from_paper(structure: dict, pdf_path: Path) -> list[str]:
    """논문에 적힌 키워드. 없으면 PDF 문서 정보의 Keywords. 둘 다 없으면 []"""
    segs = [s for s in structure.get("segments", []) if s.get("kind") == "keywords" and (s.get("page") or 0) <= 2]
    if segs:
        text = _LEAD_RE.sub("", " ".join(s.get("text") or "" for s in segs), count=1)
        parts = _SPLIT_RE.split(text)
        if len(parts) > 1:
            return _pick(parts)
        blocks = {b.get("id"): b for b in structure.get("blocks", [])}
        boxes = [(b["page"], b["bbox"]) for s in segs for bid in s.get("blocks", []) if (b := blocks.get(bid)) and b.get("bbox")]
        words = _from_lines(pdf_path, boxes) if boxes else []
        if len(words) > 1:
            return words
        words = _pick(parts)  # 키워드가 하나뿐인 논문
        if words:
            return words
    try:
        with pymupdf.open(pdf_path) as doc:
            meta = (doc.metadata or {}).get("keywords") or ""
    except Exception:
        meta = ""
    return _pick(_SPLIT_RE.split(meta)) if meta.strip() else []


def _pattern(word: str) -> Optional[re.Pattern]:
    """키워드를 글에서 찾는 식. 'PCE (polynomial chaos expansion)'은 괄호 앞·속 어느 쪽이든,
    복수형('expansions')과 띄어쓰기·하이픈 차이('fluid–structure')는 같게 본다"""
    alts = []
    for name in re.split(r"\s*[()]\s*", word.lower()):
        toks = [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in re.findall(r"\w+", name)]
        if toks:
            alts.append(r"\b" + r"[\s\-–—]+".join(re.escape(t) + r"(?:e?s)?" for t in toks) + r"\b")
    return re.compile("|".join(alts)) if alts else None


def rank(words: list[str], structure: dict) -> list[str]:
    """서재 줄에는 두 줄만 보이므로 중요한 키워드부터: 제목에 나오는 것, 그다음 본문(참고문헌 빼고)에 자주 나오는 것.
    같으면 저자가 적은 차례"""
    segs = structure.get("segments", [])
    title = " ".join([structure.get("title") or ""] + [s.get("plain") or s.get("text") or "" for s in segs if s.get("kind") == "title"]).lower()
    body = " ".join(s.get("plain") or s.get("text") or "" for s in segs if s.get("kind") in ("abstract", "text", "heading")).lower()

    def key(item: tuple[int, str]) -> tuple[int, int, int]:
        i, w = item
        rx = _pattern(w)
        return (0 if rx and rx.search(title) else 1, -len(rx.findall(body)) if rx else 0, i)

    return [w for _, w in sorted(enumerate(words), key=key)]


def from_summary(summary: Optional[dict]) -> list[str]:
    """요약의 '## 핵심 용어' 아래 '- **용어**: 설명' 줄에서 굵은 글씨 부분만 모은다."""
    if not summary:
        return []
    terms: list[str] = []
    inside = False
    for line in (summary.get("markdown") or "").splitlines():
        if line.startswith("#"):
            inside = bool(_TERMS_HEAD_RE.match(line.strip()))
            continue
        m = _BOLD_RE.match(line) if inside else None
        if m:
            terms.append(m.group(1))
    return _pick(terms)
