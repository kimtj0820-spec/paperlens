"""요약: 한 편, 여러 편 한꺼번에(번역도 함께 할 수 있다)."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import Request

from ... import demo, i18n
from ...ai import client, summary
from .. import state
from ..common import _id_list, lang_settings, out_lang
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404, structure_for_ai_or_409, _papers_in
from . import translations

router = new_router()

BATCH_PARALLEL = 10  # 묶음 작업이 동시에 돌리는 논문 수(번역 한 편은 다시 translation.concurrency개씩 보낸다). 한도·요청 제한에 자주 걸리면 줄인다


@router.get("/api/papers/{pid}/summary")
async def get_summary(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    lg = out_lang(lang)
    running = [j.to_dict() for j in state.jobs.active(pid, "summary", lg)]
    return {"summary": state.storage.get_summary(pid, lg), "job": running[0] if running else None, "lang": lg, "langs": state.storage.summary_langs(pid)}


@router.post("/api/papers/{pid}/summary")
async def make_summary(pid: str, body: dict, request: Request):
    paper = get_paper_or_404(pid)
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(client.ensure_ready, settings)
    if not body.get("force"):
        existing = state.storage.get_summary(pid, settings["_lang"])
        if existing and existing.get("model") == settings["models"]["summary"]:
            return {"summary": existing, "job": None, "cached": True}
    s = structure_for_ai_or_409(pid)
    event = None if state.jobs.active(pid, "summary", settings["_lang"]) else demo.charge(state.storage, request, "summary")
    state.cancel_other_langs(pid, "summary", settings["_lang"])
    job = _start_summary(paper, s, settings)
    demo.refund_if_failed(state.storage, job, event)
    return {"job": job.to_dict()}


def _start_summary(paper: dict, structure: dict, settings: dict):
    async def work(job):
        return await summary.run_summary(job, state.storage, paper, structure, settings)

    return state.jobs.start("summary", paper["id"], i18n.msg("summary.title"), work, settings["_lang"])


@router.post("/api/summaries/batch")
async def make_summaries(body: dict):
    """서재에서 보고 있는 논문 중 요약이 없는 것을 차례로, BATCH_PARALLEL편씩 동시에 요약한다(folder: all, none, star, 폴더 번호. 또는 ids: 여러 논문 대화의 논문들).
    한 편마다 보통 요약 작업을 돌리므로 그 논문을 열면 진행이 보인다. 한도·로그인 오류이거나 BATCH_PARALLEL편보다 많이 잇달아 실패하면 멈추고, 만든 요약은 남는다.
    앱을 끄면 멈추며, 다시 누르면 아직 없는 논문만 이어서 만든다.
    translate(ids와 함께, 여러 편을 올린 직후): 분석 중인 논문은 끝나기를 기다려 요약하고 전체 번역도 한다(요약 차례가 앞)."""
    ids = body.get("ids")
    translate = bool(body.get("translate")) and isinstance(ids, list)
    settings = lang_settings(body.get("lang"))
    lang = settings["_lang"]
    if isinstance(ids, list):
        chosen = set(_id_list(ids))
        papers = [p for p in state.storage.list_papers(lang) if p["id"] in chosen]
    else:
        papers = _papers_in(body.get("folder", "all"), lang)
    if translate:  # 올린 차례(분석도 이 차례로 한다)대로 해야 분석 중인 논문을 기다리는 동안 뒤 논문이 막히지 않는다
        todo = sorted((p for p in papers if p["status"] in ("analyzing", "ready")), key=lambda p: ids.index(p["id"]))
    else:
        todo = [p for p in papers if p["status"] == "ready" and not p["hasSummary"]]
    if not todo:
        err(400, i18n.msg("batch.none"))
    if translate and state.jobs.active(state.SUMMARY_BATCH):
        err(409, i18n.msg("batch.busy"))
    await asyncio.to_thread(client.ensure_ready, settings)  # 로그인이 안 되어 있으면 시작 전에 알린다
    steps = [("summary", p) for p in todo] + ([("translate", p) for p in todo] if translate else [])

    async def work(job):
        done = {"summary": 0, "translate": 0}
        failed, skipped, skip = [], [], set()
        sem = asyncio.Semaphore(BATCH_PARALLEL)  # 앞 차례부터 자리를 얻으므로 요약이 번역보다 먼저 시작한다
        running: list[str] = []  # 지금 도는 것(진행 문구)
        finished, halt = 0, False
        lost = 0  # 연속으로 실패한 논문 수. 함께 도는 논문은 한 번의 장애에 모두 실패할 수 있으므로 그보다 많으면 멈춘다(처음 보는 한도 문구, 긴 장애)

        def show():
            job.progress(finished, len(steps), running[0] + (i18n.msg("batch.running_more", n=len(running) - 1) if len(running) > 1 else "") if running else "")

        async def step(kind, p):
            nonlocal finished, halt, lost
            async with sem:
                label = None
                try:
                    if halt or p["id"] in skip or (kind == "summary" and state.storage.get_summary(p["id"], lang)):  # 그 사이 화면에서 만들었다
                        return
                    # 방금 올렸거나 다시 분석하는 논문, Vision 읽기가 도는 논문은 끝나기를 기다린다. 이 뒤로 작업을 시작할 때까지 await가 없어야 한다
                    while (cur := state.storage.get_paper(p["id"])) and (cur["status"] == "analyzing" or state.jobs.active(p["id"], "analyze") or state.jobs.active(p["id"], "vision")):
                        await asyncio.sleep(1)
                    s = state.storage.load_structure(p["id"]) if cur and cur["status"] == "ready" else None
                    # 글을 읽을 수 없는 논문인데 Vision 모드를 쓸지 아직 안 골랐다: 실패로 치지 않고 까닭을 알리고 건너뛴다
                    if s and (state.storage.vision_info(p["id"]) or {}).get("state") == "ask":
                        if p["id"] not in skip:
                            skipped.append({"title": cur["title"], "error": i18n.msg("batch.needs_vision")})
                        skip.add(p["id"])
                        return
                    if s and kind == "translate" and state.storage.source_lang(p["id"]) == lang:  # 원문이 출력 언어와 같다: 번역하지 않는다
                        return
                    if not s:
                        if cur and p["id"] not in skip:  # 요약·번역 두 차례 중 한 번만 알린다
                            failed.append({"title": cur["title"], "error": cur.get("error") or i18n.msg("batch.no_analysis")})
                        skip.add(p["id"])
                        return
                    label = (i18n.msg("batch.prefix_" + kind) if translate else "") + (cur["title"] or cur["filename"] or "")
                    running.append(label)
                    show()
                    one = (translations._start_translation if kind == "translate" else _start_summary)(cur, s, settings)
                    await one.task
                    if one.status == "done":
                        lost = 0
                    elif one.status == "error" and one.error_code not in (client.REFUSED, client.TOO_LONG):  # 이 둘은 그 논문만의 일이다
                        lost += 1
                    if one.status == "done" and (one.result or {}).get("failed"):  # 번역하지 못한 문단이 있음: 몇 개가 왜인지 알린다
                        failed.append({"title": cur["title"], "error": one.message})
                    elif one.status == "done":
                        done[kind] += 1
                    elif one.status == "error":
                        if one.fatal or lost > BATCH_PARALLEL:
                            halt = True  # 자리를 비우는 사이 기다리던 차례가 시작하지 않게
                            if translate:
                                stopped = i18n.msg("batch.stopped_both", summary=done["summary"], translate=done["translate"], error=one.error)
                            else:
                                stopped = i18n.msg("batch.stopped", n=done["summary"], error=one.error)
                            raise client.AIError(stopped, code=one.error_code)
                        failed.append({"title": cur["title"], "error": (i18n.msg("batch.prefix_translate") if kind == "translate" else "") + (one.error or "")})
                finally:
                    finished += 1
                    if label:
                        running.remove(label)
                    show()

        tasks = [asyncio.create_task(step(kind, p)) for kind, p in steps]
        try:
            await asyncio.gather(*tasks)
        except BaseException:  # 한도 오류나 그만두기: 도는 것도 멈추고 남은 차례는 시작하지 않는다(만든 것은 남음)
            for t in tasks:
                t.cancel()
            raise
        job.progress(len(steps), len(steps), "")
        return {"made": done["summary"], "failed": failed, **({"translated": done["translate"]} if translate else {}), **({"skipped": skipped} if skipped else {})}

    # 화면은 제목 글 대신 kind로 가린다(요약만: summary-batch, 요약·번역: summary-translate-batch). 둘은 같은 paper_id(SUMMARY_BATCH)를 쓴다
    busy = state.jobs.active(state.SUMMARY_BATCH)
    if busy:  # 종류가 달라도 묶음 작업은 하나만(예전처럼 도는 것을 돌려준다)
        return {"job": busy[0].to_dict()}
    title = i18n.msg("batch.title_translate") if translate else i18n.msg("batch.title")
    batch_kind = "summary-translate-batch" if translate else "summary-batch"
    return {"job": state.jobs.start(batch_kind, state.SUMMARY_BATCH, title, work).to_dict()}
