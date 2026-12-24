"""여러 논문의 요약을 엑셀 파일 하나로 내보낸다: 논문 하나가 한 줄, 요약 항목 하나가 한 칸.

시트 둘: '한눈에 보기'(짧은 항목만, 여러 편이 한 화면에 들어온다), '자세히'(요약 전체).
저장해 둔 요약만 쓰고 AI는 부르지 않는다. 요약이 없는 논문은 제목만 들어간다.
"""

from __future__ import annotations

import io
import re
from typing import Optional

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .. import i18n, langs

# 요약의 ## 제목(prompts.SUMMARY_SYSTEM)과 칸 넓이. 없는 제목의 글은 '기타' 칸으로 간다
SECTIONS = {
    "한 줄 요약": 50,
    "연구 질문": 50,
    "기존 연구의 한계": 70,
    "핵심 아이디어": 70,
    "방법론": 100,
    "주요 결과": 100,
    "한계점": 80,
    "핵심 용어": 80,
}
OVERVIEW = ("한 줄 요약", "연구 질문", "핵심 아이디어")  # '한눈에 보기' 시트에 넣는 항목
OVERVIEW_WIDTH = 56
OTHER = "기타"
MAX_CELL = 32000  # 엑셀 한 칸의 한계는 32,767자
NAVY = "1F3A6E"  # 화면의 강조색

_SEG_ITEM = r's\d+(?:\s*[:：]\s*["“”][^"“”\]\n]*["“”])?'  # 요약의 근거는 's12:"옮긴 글"'일 수 있다
_MARK_RE = re.compile(r"\s*\[\[\s*(c:\d+|" + _SEG_ITEM + r"(?:\s*[,，、;]\s*" + _SEG_ITEM + r")*)\s*\]\]")
_SUP_RE = re.compile(r"<sup>.*?</sup>")
_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_COMMA_RE = re.compile(r"\s+,")  # 윗글자(소속 표시)를 뺀 자리에 남는 쉼표 앞 빈칸


def _pages_text(mark: str, seg_pages: dict, citations: list) -> str:
    """[[s12,s15]]·[[c:3]] 근거 표시 → ' (p.3, p.5)'. 쪽을 모르면 뺀다"""
    if mark.startswith("c:"):
        pages = [c.get("page") for c in citations if c.get("n") == int(mark[2:])]
    else:
        pages = [seg_pages.get(s) for s in re.findall(r"s\d+", re.sub(r'["“”][^"“”]*["“”]', "", mark))]
    nums = sorted({p for p in pages if p})
    return f" ({', '.join(f'p.{p}' for p in nums)})" if nums else ""


def _clean_line(line: str, seg_pages: dict, citations: list) -> str:
    line = _MARK_RE.sub(lambda m: _pages_text(m.group(1), seg_pages, citations), line)
    line = line.replace("**", "").replace("`", "").rstrip()
    sub = re.match(r"#{3,}\s+(.*)", line)
    if sub:
        return f"[{sub.group(1).strip()}]"  # '[AI 관찰 (논문 외 판단)]'처럼 작은 제목을 남겨 논문 내용과 구별한다
    item = re.match(r"(\s*)[-*+]\s+(.*)", line)
    if item:
        return ("  – " if item.group(1) else "• ") + item.group(2)
    return line


def split_summary(summary: Optional[dict], seg_pages: dict) -> dict:
    """저장해 둔 요약을 ## 제목별 글로 나눈다. 맨 위 # 제목은 버린다."""
    if not summary:
        return {}
    citations = summary.get("citations") or []
    parts: dict[str, list[str]] = {}
    cur = OTHER
    for raw in (summary.get("markdown") or "").splitlines():
        head = re.match(r"(#{1,2})\s+(.*)", raw)
        if head:
            if len(head.group(1)) == 2:
                name = head.group(2).strip(" *")
                name = langs.HEADING_KEY.get(name, name)  # 다른 언어로 쓴 요약도 같은 칸으로
                cur = name if name in SECTIONS else OTHER
                if cur == OTHER:
                    parts.setdefault(OTHER, []).append(f"[{name}]")
            continue
        line = _clean_line(raw, seg_pages, citations)
        if line.strip():
            parts.setdefault(cur, []).append(line)
    return {k: "\n".join(v) for k, v in parts.items()}


def paper_row(paper: dict, summary: Optional[dict], structure: Optional[dict], folder: str) -> dict:
    """표의 한 줄에 들어갈 값"""
    segs = (structure or {}).get("segments") or []
    author = next((g for g in segs if g.get("kind") == "authors"), None)
    authors = _TAG_RE.sub("", _SUP_RE.sub("", author.get("text") or "")).strip() if author else ""
    seg_pages = {g.get("id"): g.get("page") for g in segs}
    return {
        "title": paper.get("title") or paper.get("filename") or "",
        "authors": _SPACE_COMMA_RE.sub(",", " ".join(authors.split()))[:300],
        "folder": folder,
        "pages": paper.get("pages") or None,
        "file": paper.get("sourceUrl") or paper.get("filename") or "",
        "summary": split_summary(summary, seg_pages),
    }


_FIXED = {"제목": "col_title", "저자": "col_authors", "폴더": "col_folder", "파일·출처": "col_file", "쪽수": "col_pages", OTHER: "col_other"}


def label(name: str) -> str:
    """칸 이름(안에서는 한국어 이름을 열쇠로 쓴다) → 화면 언어로 보일 머리글. 요약 항목은 그 언어의 요약 제목(langs.SUMMARY_HEADINGS)"""
    if name in SECTIONS:
        heads = langs.SUMMARY_HEADINGS.get(i18n.ui_lang()) or langs.SUMMARY_HEADINGS["ko"]
        return heads[langs.SUMMARY_HEADINGS["ko"].index(name)]
    return i18n.msg("export." + _FIXED[name]) if name in _FIXED else name


def _text(ws, row: int, col: int, value: str):
    cell = ws.cell(row, col)
    cell.value = ILLEGAL_CHARACTERS_RE.sub("", value or "")[:MAX_CELL]
    cell.data_type = "s"  # PDF에서 온 글이 '='로 시작해도 수식으로 실행되지 않고 글자로 남도록
    return cell


def _fill(ws, rows: list[dict], head: list[tuple[str, int]], size: int) -> None:
    for c, (name, width) in enumerate(head, 1):
        cell = _text(ws, 1, c, label(name))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c)].width = width

    body = Font(size=size)
    wrap = Alignment(vertical="top", wrap_text=True)
    for y, r in enumerate(rows, 2):
        values = {"제목": r["title"], "저자": r["authors"], "폴더": r["folder"], "파일·출처": r["file"], **r["summary"]}
        if not r["summary"]:
            values["한 줄 요약"] = i18n.msg("export.no_summary")
        for x, (name, _w) in enumerate(head, 1):
            if name == "쪽수":
                cell = ws.cell(y, x, r["pages"])
            else:
                cell = _text(ws, y, x, values.get(name, ""))
            cell.font = Font(size=size, bold=True) if name == "제목" else body
            cell.alignment = wrap

    ws.freeze_panes = "B2"  # 옆으로 넘겨도 제목, 내려도 머리글이 보이도록
    ws.auto_filter.ref = f"A1:{get_column_letter(len(head))}{max(len(rows) + 1, 2)}"


def build(rows: list[dict], with_folder: bool) -> bytes:
    """with_folder: 폴더 칸을 넣는다(고른 논문의 폴더가 여럿일 때)"""
    wb = Workbook()
    wb.properties.creator = "PaperLens"
    who: list[tuple[str, int]] = [("제목", 40), ("저자", 26)] + ([("폴더", 14)] if with_folder else [])

    overview = wb.active
    overview.title = i18n.msg("export.sheet_overview")
    _fill(overview, rows, who + [(s, OVERVIEW_WIDTH) for s in OVERVIEW], 10)

    sections = list(SECTIONS.items())
    if any(OTHER in r["summary"] for r in rows):
        sections.append((OTHER, 60))
    # 글자 크기 9: 엑셀의 줄 높이 한계(409pt)에 긴 칸(줄 33개쯤)도 들어가도록
    _fill(wb.create_sheet(i18n.msg("export.sheet_detail")), rows, who + [("쪽수", 7)] + sections + [("파일·출처", 30)], 9)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
