"""Vision LLM 모드: 글을 믿을 수 없는 쪽(스캔·글꼴 깨짐)을 쪽 그림에서 읽어 되살린다(약속: docs/private/vision-mode.md).

쪽마다 상자 조각을 만들고(analysis/restore) AI가 읽어(ai/vision) vision.json에 쪽마다 저장한 뒤, 다시 분석해 넣고 번역을 잇는다."""

from __future__ import annotations

import asyncio
import logging

from ... import i18n
from ...ai import client, vision
from ...analysis import layout_model, restore
from ...jobs import in_thread, wait_out
from ...library.storage import page_read
from .. import analyze_jobs, state
from ..common import lang_settings
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404, structure_for_ai_or_409
from . import translations

log = logging.getLogger("paperlens.server")

router = new_router()

GIVE_UP = vision.PARALLEL + 1  # 잇달아 이만큼 쪽이 실패하면 멈춘다(함께 도는 쪽은 한 번의 장애에 모두 실패할 수 있어 그보다 하나 많게)


class _Unreadable(client.AIError):
    """AI는 답했는데 그 쪽의 조각을 하나도 못 읽었다: 그 쪽만의 일이라 잇단 실패(장애)로 세지 않는다"""


def _load(pid: str) -> dict:
    try:
        return state.storage.load_vision(pid)
    except ValueError as e:  # 깨진 vision.json: 덮지 않고 알린다
        err(409, str(e))


def _no_model(structure: dict) -> bool:
    """이 논문을 분석할 내 모델 파일이 없는가. 없으면 읽어 둔 글을 넣을 수 없으므로 AI를 부르기 전에 막는다"""
    try:
        return not (layout_model.DIR / layout_model.info((structure.get("layout") or {}).get("model"))["file"]).is_file()
    except KeyError:  # 이 앱이 모르는 판
        return True


@router.get("/api/papers/{pid}/vision")
async def vision_status(pid: str):
    get_paper_or_404(pid)
    info = state.storage.vision_info(pid) or {"state": "none", "pages": [], "why": {}, "done": 0, "failed": 0}
    running = state.jobs.active(pid, "vision")
    return {**info, "estimate": vision.estimate(len(info["pages"]) - info["done"]), "job": running[0].to_dict() if running else None}


@router.post("/api/papers/{pid}/vision/decline")
async def decline_vision(pid: str, body: dict):
    get_paper_or_404(pid)
    if state.jobs.active(pid, "vision"):
        err(409, i18n.msg("vision.running"))
    if not state.storage.vision_info(pid):
        err(400, i18n.msg("vision.not_needed"))
    state.storage.save_vision(pid, {**_load(pid), "declined": bool(body.get("on"))})
    return {"ok": True}


@router.post("/api/papers/{pid}/vision")
async def start_vision(pid: str, body: dict):
    paper = get_paper_or_404(pid)
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(client.ensure_subscription, settings)  # 읽기는 설정의 연결 방식과 상관없이 늘 구독
    # 여기서부터 작업을 시작할 때까지 await를 두지 않는다
    if running := state.jobs.active(pid, "vision"):  # 다시 누른 것
        return {"job": running[0].to_dict()}
    structure = structure_for_ai_or_409(pid)
    if state.ai_busy(pid):
        err(409, i18n.msg("vision.ai_busy"))
    info = state.storage.vision_info(pid)
    if not info:
        err(400, i18n.msg("vision.not_needed"))
    pages = body.get("pages")
    if pages is None:
        pages = info["pages"]
    elif not (isinstance(pages, list) and pages and all(type(n) is int and n in info["pages"] for n in pages)):
        err(400, i18n.msg("vision.bad_pages"))
    if _no_model(structure):
        err(409, i18n.msg("analyze.no_model"))
    data = _load(pid)
    if data["declined"]:
        state.storage.save_vision(pid, {**data, "declined": False})
    model = (structure.get("layout") or {}).get("model")  # 다른 쪽과 같은 판의 모델로 상자를 찾는다
    return {"job": _start(paper["id"], sorted(set(pages)), info["why"], model, settings, bool(body.get("translate", True))).to_dict()}


def _start(pid: str, pages: list[int], why: dict, model, settings: dict, translate: bool):
    async def work(job):
        total = len(pages)
        saved = state.storage.load_vision(pid)["pages"]
        todo = [n for n in pages if not page_read(saved.get(str(n)))]  # 다 읽어 둔 것은 AI를 부르지 않는다
        done = total - len(todo)

        def step(n: int = 0):  # done은 읽은 쪽만(못 읽은 쪽은 세지 않는다)
            nonlocal done
            done += n
            job.progress(done, total, i18n.msg("vision.reading", done=done, total=total))

        step()
        await _read_pages(job, pid, todo, why, model, settings, step)

        job.progress(done, total, i18n.msg("vision.applying"))
        analysis = analyze_jobs.start_analysis(pid)
        # shield: 여기서 그만두어도 분석은 끝까지 한다(취소가 번지면 논문이 '분석 중'에 갇힌다)
        await asyncio.shield(analysis.task)
        if analysis.status == "cancelled":
            raise asyncio.CancelledError()
        if analysis.status == "error":
            raise RuntimeError(analysis.error)
        got = analysis.result or {}
        if got.get("skipped"):
            raise RuntimeError(i18n.msg("analyze.no_model"))

        saved = state.storage.load_vision(pid)["pages"]
        records = [saved[str(n)] for n in pages if str(n) in saved]
        # lost: 버려질 번역이 있어 새 결과를 쓰지 않았다. 화면이 묻고 다시 분석(force)한다. 번역은 여기서 멈추고,
        # wanted(번역까지 골랐는가)면 화면이 그 분석 뒤에 잇는다
        out = {"pages": len(records), "failed": sum(u["st"] == "bad" for r in records for u in r["units"]), "lost": got.get("lost", 0), "translate": None}
        if out["lost"]:
            out["wanted"] = translate
        if translate and not out["lost"]:
            structure = state.storage.load_structure(pid)
            if state.storage.source_lang(pid) != settings["_lang"] and any(s.get("translatable") for s in structure["segments"]):
                job.progress(done, total, i18n.msg("vision.translating"))
                out["translate"] = translations._start_translation(state.storage.get_paper(pid), structure, settings).id
        job.progress(done, total, i18n.msg("vision.done", n=len(records)))
        return out

    return state.jobs.start("vision", pid, i18n.msg("vision.title"), work)


async def _read_pages(job, pid: str, todo: list[int], why: dict, model, settings: dict, step) -> None:
    """vision.PARALLEL쪽씩 읽는다. 한도·로그인 오류거나 잇달아 실패하면 멈추고(저장한 쪽은 남는다), 한 쪽만의 실패는 넘어간다.
    하나도 못 읽었어도 전에 읽고 못 넣은 쪽(pending)이 있으면 분석으로 간다: 늘 못 읽히는 쪽 때문에 읽어 둔 글이 안 들어가지 않게"""
    sem = asyncio.Semaphore(vision.PARALLEL)
    streak, read, last, halt = 0, 0, None, False

    async def one(n: int):
        nonlocal streak, read, last, halt
        async with sem:
            if halt:  # 멈추기로 한 뒤 자리를 얻은 쪽은 시작하지 않는다
                return
            try:
                await _read_page(job, pid, n, why[str(n)], model, settings)
                streak, read = 0, read + 1
                step(1)
            except Exception as e:  # 취소(CancelledError)는 Exception이 아니라 그대로 올라간다
                last = e
                streak += not isinstance(e, _Unreadable)
                if getattr(e, "fatal", False) or streak >= GIVE_UP:
                    halt = True
                    raise
                log.warning("vision page %d of %s failed: %s", n, pid, e)

    tasks = [asyncio.create_task(one(n)) for n in todo]
    try:
        await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            t.cancel()
        await wait_out(tasks)
        raise
    if last and not read and not _load(pid)["pending"]:  # 하나도 못 읽고 넣을 것도 없으면 '완료'가 아니다
        raise last


async def _read_page(job, pid: str, n: int, why: str, model, settings: dict) -> None:
    path = str(state.storage.pdf_path(pid))
    # PyMuPDF는 여러 스레드에서 함께 쓸 수 없다: 쪽을 그리는 일은 분석과 같은 잠금으로 하나씩
    async with state._analysis_lock:
        got = await in_thread(restore.prepare_page, path, n - 1, why, 200, model)
    record = got["record"]
    units = [{**u, "bbox": record["boxes"][u["box"]][:4]} for u in record["units"]]
    texts, usages = await vision.read_page(units, got["images"], settings, pid)
    for usage, used in usages:
        job.add_usage(usage)
        await in_thread(state.storage.log_usage, pid, "vision", used, usage, usage.get("costUsd", 0.0))
    async with state._analysis_lock:
        record = await in_thread(restore.finish_page, path, n - 1, record, texts)
    states = {u["st"] for u in record["units"]}
    if "bad" in states and "ok" not in states:  # 하나도 못 읽은 쪽은 저장하지 않는다(빈 글로 분석에 넣지 않게)
        raise _Unreadable(i18n.msg("ai.empty"))
    # 읽고 고쳐 쓰기 사이에 await가 없다: 함께 도는 쪽이 서로 덮지 않는다
    data, key = state.storage.load_vision(pid), str(n)
    data["pages"][key] = _keep_read(data["pages"].get(key), record)
    state.storage.save_vision(pid, {**data, "model": vision.model_for(settings), "pending": sorted({*data["pending"], key}, key=int)})


def _keep_read(old: dict | None, new: dict) -> dict:
    """다시 읽은 쪽: 이번에 못 읽은 조각은 전에 읽어 둔 것을 지킨다. 상자가 달라졌으면(모델 판) 못 읽은 것이 적은 기록을 쓴다"""
    if not old:
        return new
    if old["boxes"] == new["boxes"]:
        before = {u["box"]: u for u in old["units"] if u["st"] != "bad"}
        return {**new, "units": [u if u["st"] == "ok" else before.get(u["box"], u) for u in new["units"]]}
    bad = lambda r: sum(u["st"] == "bad" for u in r["units"])  # noqa: E731
    return new if bad(new) < bad(old) else old
