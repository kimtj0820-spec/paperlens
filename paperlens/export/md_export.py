"""여러 논문의 요약을 Markdown 파일 하나로 내보낸다: 논문마다 제목 → 서지 정보 → 요약 항목.

엑셀(xlsx_export)과 같은 줄 값(paper_row)을 쓴다. 저장해 둔 요약만 쓰고 AI는 부르지 않는다.
"""

from __future__ import annotations

import re
from datetime import date

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from .. import i18n
from .xlsx_export import OTHER, SECTIONS, label

_SUB_RE = re.compile(r"\[([^\[\]]+)\]")  # 엑셀 칸의 작은 제목 '[AI 관찰 (논문 외 판단)]'
_LIST_RE = re.compile(r"\s*(?:-|\d+[.)])\s")
_ESC_RE = re.compile(r"([\\`*_\[\]<>])")


def _esc(s: str) -> str:
    """PDF에서 온 글(제목·저자)이 Markdown 꾸밈으로 읽히지 않게"""
    return _ESC_RE.sub(r"\\\1", " ".join(str(s).split()))


def _md_line(line: str) -> str:
    """엑셀 칸의 한 줄(• 항목, – 아래 항목, [작은 제목]) → Markdown 한 줄"""
    sub = _SUB_RE.fullmatch(line)
    if sub:
        return f"#### {sub.group(1)}"
    if line.startswith("• "):
        return "- " + line[2:]
    if line.startswith("  – "):
        return "  - " + line[4:]
    return line


def _section(text: str) -> str:
    """줄마다 빈 줄을 띄워 문단으로 남긴다. 목록 항목끼리는 붙여 한 목록으로"""
    out: list[str] = []
    was_item = False
    for line in map(_md_line, text.splitlines()):
        item = bool(_LIST_RE.match(line))
        if out:
            out.append("\n" if item and was_item else "\n\n")
        out.append(line)
        was_item = item
    return "".join(out)


def build(rows: list[dict], with_folder: bool) -> bytes:
    """with_folder: 서지 정보에 폴더를 넣는다(고른 논문의 폴더가 여럿일 때)"""
    parts = [f"# {i18n.msg('export.md_title')}\n\n" + i18n.msg("export.md_lede", n=len(rows), date=date.today().isoformat())]
    if len(rows) > 1:
        parts.append("\n".join(f"{i}. {_esc(r['title'])}" for i, r in enumerate(rows, 1)))
    for i, r in enumerate(rows, 1):
        info = [(label("저자"), _esc(r["authors"]))]
        if with_folder:
            info.append((label("폴더"), _esc(r["folder"])))
        info.append((label("쪽수"), str(r["pages"] or "")))
        src = r["file"]
        info.append((label("파일·출처"), f"<{src}>" if re.match(r"https?://\S+$", src) else src and f"`{src.replace('`', '')}`"))
        parts.append(f"---\n\n## {i}. {_esc(r['title'])}")
        parts.append("\n".join(f"- {k}: {v}" for k, v in info if v))
        if not r["summary"]:
            parts.append(i18n.msg("export.no_summary"))
        for name in [*SECTIONS, OTHER]:
            if r["summary"].get(name):
                parts.append(f"### {label(name)}\n\n{_section(r['summary'][name])}")
    text = "\n\n".join(p for p in parts if p) + "\n"
    return ILLEGAL_CHARACTERS_RE.sub("", text).encode("utf-8")
