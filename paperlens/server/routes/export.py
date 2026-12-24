"""여러 논문의 요약을 엑셀·Markdown으로."""

from __future__ import annotations

import asyncio

from fastapi.responses import Response

from ... import i18n
from ...export import md_export, xlsx_export
from .. import state
from ..common import _id_list, out_lang
from ..errors import err
from ..router import new_router
from ..state import summary_any

router = new_router()

EXPORT_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "md": "text/markdown; charset=utf-8",
}


def _summary_file(papers: list[dict], with_folder: bool, fmt: str) -> bytes:
    """두 형식 모두 같은 줄 값(xlsx_export.paper_row)으로 만든다. 요약은 지금 출력 언어의 것, 없으면 다른 언어의 것"""
    names = {f["id"]: f["path"] for f in state.storage.list_folders()}
    lang = out_lang()
    rows = [
        xlsx_export.paper_row(p, summary_any(p["id"], lang), state.storage.load_structure(p["id"]), ", ".join(names[f] for f in p["folderIds"] if f in names))
        for p in papers
    ]
    return (md_export if fmt == "md" else xlsx_export).build(rows, with_folder)


@router.post("/api/export/summaries")
async def export_summaries(body: dict):
    """서재에서 고른 논문들(ids)의 저장된 요약을 파일 하나로. format: xlsx(기본)|md. AI는 부르지 않는다. 논문 차례는 서재 목록 차례다."""
    fmt = body.get("format", "xlsx")
    if fmt not in ("xlsx", "md"):
        err(400, i18n.msg("export.bad_format"))
    chosen = set(_id_list(body.get("ids")))
    if not chosen:
        err(400, i18n.msg("export.pick_papers"))
    papers = [p for p in state.storage.list_papers() if p["id"] in chosen]
    if not papers:
        err(404, i18n.msg("paper.not_found"))
    data = await asyncio.to_thread(_summary_file, papers, len({tuple(p["folderIds"]) for p in papers}) > 1, fmt)
    return Response(data, media_type=EXPORT_TYPES[fmt])
