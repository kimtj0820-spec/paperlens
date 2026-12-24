"""번역."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import Request

from ... import demo, i18n, langs
from ...ai import client, texts, translation
from .. import state
from ..common import lang_settings, out_lang
from ..router import new_router
from ..state import get_paper_or_404, get_structure_or_409

router = new_router()


@router.get("/api/papers/{pid}/translations")
async def get_translations(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    lg = out_lang(lang)
    s = state.storage.load_structure(pid)
    tr = state.storage.get_translations(pid, lg)
    items = {}
    stale = 0
    if s:
        segs = {seg["id"]: seg for seg in s["segments"] if seg.get("translatable")}
        hashes = {sid: texts.src_hash(seg) for sid, seg in segs.items()}
        for sid, t in tr.items():
            if sid in hashes:
                is_stale = t["hash"] != hashes[sid]
                stale += int(is_stale)
                items[sid] = {"ko": texts.shown_ko(segs[sid], t["ko"]), "model": t["model"], "at": t["at"], "stale": is_stale}
        total = len(hashes)
    else:
        total = 0
    running = [j.to_dict() for j in state.jobs.active(pid, "translate")]
    return {
        "items": items,
        "total": total,
        "translated": len(items) - stale,
        "job": running[0] if running else None,
        "lang": lg,
        "langs": state.storage.translation_langs(pid),  # 번역이 있는 언어들
    }


@router.post("/api/papers/{pid}/translate")
async def translate(pid: str, body: dict, request: Request):
    paper = get_paper_or_404(pid)
    s = get_structure_or_409(pid)
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(client.ensure_ready, settings)  # 로그인/키 확인
    # 도는 번역을 다시 누른 것(같은 작업을 돌려준다)과 하다 만 번역을 잇는 것은 세지 않는다
    free = state.jobs.active(pid, "translate") or (not body.get("force") and demo.resuming(state.storage, pid, langs.output_lang(settings)))
    event = None if free else demo.charge(state.storage, request, "translate")
    pages = body.get("pages")
    pages = [int(p) for p in pages] if isinstance(pages, list) and pages else None
    job = _start_translation(paper, s, settings, bool(body.get("force")), pages)
    demo.refund_if_failed(state.storage, job, event)
    return {"job": job.to_dict()}


def _start_translation(paper: dict, structure: dict, settings: dict, force: bool = False, pages: Optional[list[int]] = None):
    async def work(job):
        return await translation.run_translation(job, state.storage, paper, structure, settings, force=force, pages=pages)

    return state.jobs.start("translate", paper["id"], i18n.msg("translate.title"), work)


@router.delete("/api/papers/{pid}/translations")
async def clear_translations(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    state.jobs.cancel_paper(pid)
    state.storage.clear_translations(pid, out_lang(lang))
    return {"ok": True}
