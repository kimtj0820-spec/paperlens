"""번역."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import Request

from ... import demo, i18n
from ...ai import client, texts, translation
from .. import state
from ..common import lang_settings, out_lang
from ..router import new_router
from ..state import get_paper_or_404, structure_for_ai_or_409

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
    running = [j.to_dict() for j in state.jobs.active(pid, "translate", lg)]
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
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(client.ensure_ready, settings)  # 로그인/키 확인
    s = structure_for_ai_or_409(pid)
    # 도는 번역을 다시 누른 것(같은 작업을 돌려준다)과 하다 만 번역을 잇는 것은 세지 않는다
    lang = settings["_lang"]
    free = state.jobs.active(pid, "translate", lang) or (not body.get("force") and demo.resuming(state.storage, pid, lang))
    event = None if free else demo.charge(state.storage, request, "translate")
    pages = body.get("pages")
    pages = [int(p) for p in pages] if isinstance(pages, list) and pages else None
    state.cancel_other_langs(pid, "translate", lang)
    job = _start_translation(paper, s, settings, bool(body.get("force")), pages)
    demo.refund_if_failed(state.storage, job, event)
    return {"job": job.to_dict()}


def _start_translation(paper: dict, structure: dict, settings: dict, force: bool = False, pages: Optional[list[int]] = None):
    async def work(job):
        return await translation.run_translation(job, state.storage, paper, structure, settings, force=force, pages=pages)

    return state.jobs.start("translate", paper["id"], i18n.msg("translate.title"), work, settings["_lang"])


@router.delete("/api/papers/{pid}/translations")
async def clear_translations(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    lg = out_lang(lang)
    await state.jobs.stop(pid, "translate", lang=lg)  # 도는 번역이 지운 뒤에 다시 저장하지 않게. 요약·분석, 다른 언어의 번역은 그대로 둔다
    state.storage.clear_translations(pid, lg)
    return {"ok": True}
