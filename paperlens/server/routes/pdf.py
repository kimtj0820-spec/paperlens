"""논문 하나의 PDF: 원문, 번역본 PDF, 분석 결과(structure), 그림 조각."""

from __future__ import annotations

import asyncio
import logging

from fastapi.responses import FileResponse, JSONResponse, Response

from ... import i18n
from ...export import pdf_export
from .. import crops, state
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404, get_structure_or_409

log = logging.getLogger("paperlens.server")

router = new_router()


@router.get("/api/papers/{pid}/pdf")
async def get_pdf(pid: str):
    get_paper_or_404(pid)
    return FileResponse(state.storage.pdf_path(pid), media_type="application/pdf", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/api/papers/{pid}/export-pdf")
async def export_pdf(pid: str, body: dict):
    """번역본 PDF(겹쳐 보기 모양). 화면이 쪽마다 그린 상자·글자·수식 그림의 자리를 받아 원문 PDF 위에 그린다."""
    get_paper_or_404(pid)
    try:
        data = await asyncio.to_thread(pdf_export.build, state.storage.pdf_path(pid), body.get("pages"))
    except (ValueError, TypeError, KeyError):
        err(400, i18n.msg("export_pdf.bad_content"))
    except Exception as e:
        log.exception("PDF 내보내기 실패")
        err(500, i18n.msg("export_pdf.failed", error=e))
    return Response(data, media_type="application/pdf")


@router.get("/api/papers/{pid}/structure")
async def get_structure(pid: str):
    get_paper_or_404(pid)
    s = get_structure_or_409(pid)
    return JSONResponse(s)


@router.get("/api/papers/{pid}/crop")
async def crop(pid: str, page: int, x0: float, y0: float, x1: float, y1: float, dpi: int = 160, fit: bool = False):
    """fit: 노트의 그림·표. 자를 변에 그림이 걸치면 잘리지 않게 그 변을 옮긴다(_uncut)"""
    if pid != crops.SAMPLE_ID:
        get_paper_or_404(pid)
    elif not crops.SAMPLE_PDF.exists():
        err(404, i18n.msg("paper.not_found"))
    png = await asyncio.to_thread(crops.render_crop, pid, page, (x0, y0, x1, y1), dpi, fit=fit)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/papers/{pid}/mclip")
async def mclip(pid: str, page: int, x0: float, y0: float, x1: float, y1: float, dpi: int = 200):
    """글 속 수식 한 조각을 원문 그대로 그린 그림(겹쳐 보기·번역 칸에서 글자 대신 보여 준다)"""
    get_paper_or_404(pid)
    png = await asyncio.to_thread(crops.render_mclip, pid, page, (x0, y0, x1, y1), dpi)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=604800"})
