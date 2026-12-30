"""PDF 분석 작업: 새 논문 분석, 다시 분석, 이미 있는 번역을 새 문단으로 옮기기."""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Optional

from .. import i18n
from ..ai import texts
from ..analysis import analyze, common, migrate, reanalyze
from ..jobs import in_thread
from . import state

log = logging.getLogger("paperlens.server")


def start_analysis(pid: str, force: bool = False, latest: bool = False):
    """latest: 처음 쓴 모델·판 대신 지금 기본 모델로(예전 논문을 새 모델로 옮기기). force가 아니면 다시 번역할 문단이나
    버려질 번역이 있을 때 바꾸지 않고 개수만 돌려준다({"latest", "lost", "stale"})."""
    paper = state.storage.get_paper(pid)
    for j in state.jobs.active(pid, "layout"):  # 켤 때의 자동 갱신은 이 분석이 대신한다(함께 돌면 나중에 끝난 쪽이 앞의 결과를 덮는다)
        state.jobs.cancel(j.id)

    async def work(job):
        state.storage.update_paper(pid, status="analyzing", error=None)
        try:
            return await analyze_and_save(job)
        # 어디에서 멈추든(차례를 기다리다가, 분석 스레드에서, 저장하다가) '분석 중'으로 갇히지 않게 한다
        except (asyncio.CancelledError, common.AnalysisCancelled):
            if job.cancelled:  # 앱을 끄는 중이면 '분석 중'으로 남겨 다음에 켤 때 이어서 분석한다(main.startup)
                _give_up(pid, i18n.msg("analyze.cancelled"))
            raise asyncio.CancelledError()
        except ValueError as e:
            _give_up(pid, str(e))
            raise
        except Exception as e:
            log.exception("analysis failed")
            msg = i18n.msg("analyze.failed", error=e)
            _give_up(pid, msg)
            raise RuntimeError(msg)

    async def analyze_and_save(job):
        path = str(state.storage.pdf_path(pid))

        def progress(done, total):
            job.progress(done, total, i18n.msg("analyze.progress", done=done, total=total))

        async with state._analysis_lock:
            job.progress(0, 0, i18n.msg("analyze.preparing"))
            # 엔진은 이 논문을 처음 분석한 모델 그대로(새 논문은 기본 엔진, analyze.engine_for). latest면 새 논문처럼 기본 모델로
            restored = state.storage.restored_pages(pid)  # 그림에서 되살린 글: 다시 분석할 때마다 넣어야 남는다
            first_read = bool(restored and state.storage.load_vision(pid)["pending"])  # 새로 읽은 쪽을 처음 넣는 분석
            result = await _in_thread(job, lambda stop: analyze.analyze_for(path, None if latest else state.storage.load_structure(pid), progress, stop, restored))
        # 내 모델로 분석했던 논문인데 모델을 쓸 수 없음: 분석 결과·번역을 그대로 둔다.
        # 되살린 쪽이 있는데 옛 모델로 돌아간 결과(layout 기록이 없음)도 그 글이 빠진 것이라 쓰지 않는다
        if result is None or (restored and "layout" not in result):
            state.storage.update_paper(pid, status="ready", error=None)
            return {"skipped": "layout"}
        # 새 번역·요약·질문은 이 작업이 막지만(state.structure_for_ai_or_409), 앞서 시작된 것이 옛 번호로 저장하고 끝나기를 기다린다.
        # 이 뒤로 끝까지 await가 없어 그사이에 다른 것이 끼지 않는다
        while state.ai_busy(pid):
            await asyncio.sleep(0.2)
        old = state.storage.load_structure(pid)
        _keep_user_title(old, result)
        plan = None
        if old and old.get("segments"):
            # 다시 분석해서 문단 번호가 바뀌었으면 번역·요약·대화의 번호도 새 번호로 맞춘다.
            # 문단이 나뉘었거나(식이 떨어져 나옴) 수식 조각만 다시 묶인 문단의 번역은 새 문단에 옮겨 담는다.
            mapping = reanalyze.segment_mapping(old, result)
            plan = _plan_translations(pid, old, result, mapping)
            if first_read:
                _keep_as_previous(plan)
            lost = _lost_translations(pid, plan)
            if latest and not force and (lost or plan["stale"]):
                # 새 모델로 옮기기: 바꾸기 전에 다시 번역할 문단과 버려질 번역 수를 알리고, 사용자가 고르면 force로 다시 한다
                state.storage.update_paper(pid, status="ready", error=None)
                return {"latest": True, "lost": lost, "stale": plan["stale"]}
            if lost and not force:
                # 버려질 번역이 있으면 새 결과를 쓰지 않는다(문단·번역 그대로). 화면이 개수를 알려 주고, 사용자가 고르면 force로 다시 분석한다.
                log.info("re-analysis not applied for %s: %d translations would be lost", pid, lost)
                state.storage.update_paper(pid, status="ready", error=None)
                return {"lost": lost}
        _save(pid, result, plan)
        if restored:
            state.storage.vision_applied(pid, restored)
        state.storage.forget_empty(pid)
        title = result.get("title") or paper["title"]
        state.storage.update_paper(pid, status="ready", error=None, pages=result["pageCount"], title=title[:300], analysis_version=result["version"])
        job.progress(result["pageCount"], result["pageCount"], i18n.msg("analyze.done", seconds=result["stats"]["seconds"]))
        # stale: 원문이 달라져 '이전 번역'이 된 문단 수(화면이 알려 준다)
        return {"pages": result["pageCount"], "stale": plan["stale"] if plan else 0}

    return state.jobs.start("analyze", pid, i18n.msg("analyze.title"), work)


async def _in_thread(job, fn):
    """PDF를 여는 일을 스레드에서(fn은 그만둘지 묻는 함수를 받는다). 취소되어도 스레드가 PDF를 놓을 때까지 잠금을 쥔 채 기다린다:
    다음 분석과 겹치지 않고, 논문 지우기가 열린 파일에 막히지 않는다"""
    gone = threading.Event()  # 앱이 꺼질 때의 취소는 job.cancelled가 아니다
    return await in_thread(fn, lambda: gone.is_set() or job.cancelled, on_cancel=gone.set)


def _give_up(pid: str, error: str) -> None:
    """분석을 못 마쳤을 때: 전의 분석 결과가 있으면 그것으로 다시 쓸 수 있게, 처음 분석이면 오류로"""
    try:
        usable = bool(state.storage.load_structure(pid))
    except Exception:
        usable = False
    state.storage.update_paper(pid, status="ready" if usable else "error", error=None if usable else error)


def _save(pid: str, result: dict, plan: Optional[dict]) -> None:
    """새 분석 결과와, 바뀐 문단 번호로 옮긴 번역·요약·대화를 함께 저장한다(하나가 안 되면 둘 다 그대로)"""
    if plan and _needs_remap(plan):
        stats = state.storage.remap_segments(pid, plan["mapping"], plan["rows"], _remap_args(plan), structure=result)
        log.info("re-analysis remapped segment ids for %s: %s", pid, stats)
    else:
        state.storage.save_structure(pid, result)


def _keep_user_title(old: Optional[dict], new: dict) -> None:
    """사용자가 직접 고친 제목은 다시 분석해도 바꾸지 않는다"""
    if old and old.get("titleEdited"):
        new["title"], new["titleEdited"] = old["title"], True


def _plan_one(pid: str, old: dict, new: dict, mapping: dict, lang: str) -> dict:
    try:
        return migrate.plan(old, new, mapping, state.storage.get_translations(pid, lang), texts.src_hash)
    except Exception:
        log.exception("translation migration plan failed for %s (%s)", pid, lang)
        return {"mapping": mapping, "rows": {}, "kept": 0, "migrated": 0, "stale": 0, "lost": 1, "stale_ids": [], "lost_ids": []}


def _plan_translations(pid: str, old: dict, new: dict, mapping: dict) -> dict:
    """지금 번역을 새 분석 결과의 문단에 옮겨 담는 계획(migrate.plan). 실패하면 번호만 맞추는 계획.
    한국어 계획이 바탕이고(요약·대화·표시의 번호도 이것으로), 다른 언어 번역은 언어마다 따로 세워 by_lang에 둔다.
    kept·migrated·stale·lost는 모든 언어를 더한 수"""
    plan = _plan_one(pid, old, new, mapping, "ko")
    plan["by_lang"] = {}
    for lang in state.storage.translation_langs(pid):
        if lang != "ko":
            pl = _plan_one(pid, old, new, mapping, lang)
            plan["by_lang"][lang] = pl
            for k in ("kept", "migrated", "stale", "lost"):
                plan[k] = plan.get(k, 0) + pl.get(k, 0)
            plan["stale_ids"] = plan["stale_ids"] + [f"{lang}:{x}" for x in pl["stale_ids"]]
    return plan


def _keep_as_previous(plan: dict) -> None:
    """그림에서 읽은 글을 처음 넣을 때: 원문이 달라진 문단에 옮겨 담는 번역은 최신이 아니라 '이전 번역'(남은 문단 번역이 다시 한다)으로.
    깨진 글로 만든 번역이라 수식 표기만 바꿔 끼우면 '[7, 16]]' 같은 찌꺼기가 남는다. 글이 같은 문단의 번역(kept)은 rows에 없다"""
    for pl in [plan, *plan["by_lang"].values()]:
        for sid, (ko, h, model) in pl["rows"].items():
            if not h.startswith(migrate.STALE_PREFIX):  # (이미 '이전 번역'인 것은 세어져 있다)
                pl["rows"][sid] = (ko, "", model)  # 빈 해시는 어느 원문과도 안 맞는다
                plan["stale"] += 1


def _remap_args(plan: dict) -> dict:
    return {lang: (pl["mapping"], pl["rows"]) for lang, pl in (plan.get("by_lang") or {}).items()}


def _needs_remap(plan: dict) -> bool:
    return any(any(k != v for k, v in pl["mapping"].items()) or pl["rows"] for pl in [plan, *(plan.get("by_lang") or {}).values()])


def _lost_translations(pid: str, plan: dict) -> int:
    """이 계획대로 새 분석 결과로 바꾸면 버려지는 번역 수: 옮길 문단을 못 찾은 번역과, 새 문단 번호가 없는 번역('이전 번역' 포함). 모든 언어를 더한다"""
    n = 0
    for lang, pl in [("ko", plan), *(plan.get("by_lang") or {}).items()]:
        mp = pl["mapping"]
        # 일부러 버리는 번역(번역할 말이 없던 괄호 조각, 화면에 쓰이지 않던 행)은 세지 않는다
        n += len((set(pl["lost_ids"]) | {sid for sid in state.storage.get_translations(pid, lang) if sid in mp and not mp[sid]}) - set(pl.get("dropped_ids") or []))
    return n


def _translated_count(pid: str, struct: dict) -> int:
    segs = {sg["id"]: sg for sg in struct.get("segments", [])}
    return sum(
        1 for lang in state.storage.translation_langs(pid) for sid, t in state.storage.get_translations(pid, lang).items() if sid in segs and t["hash"] == texts.src_hash(segs[sid])
    )


def start_layout_upgrade(pid: str):
    """번역이 있는 논문을 새 분석기로 다시 분석해 본다.

    이미 있는 번역이 모두 그대로 쓰일 수 있으면(글이 같은 문단에 짝지어지면) 새 분석 결과로 바꾸고 번역·요약·대화의
    문단 번호를 새 번호로 고친다. 하나라도 버려지면('이전 번역' 포함) 문단 나누기와 번역은 그대로 두고, 겹쳐 보기용 블록 정보와
    글 속 수식의 원문 위치만 보충한다."""

    async def work(job):
        path = str(state.storage.pdf_path(pid))
        async with state._analysis_lock:
            job.progress(0, 0, i18n.msg("layout.progress"))
            restored = state.storage.restored_pages(pid)
            result = await _in_thread(job, lambda stop: analyze.analyze_for(path, state.storage.load_structure(pid), None, stop, restored))
        cur = state.storage.load_structure(pid)
        if result is None:  # 내 모델로 분석했던 논문인데 모델을 쓸 수 없음: 그대로 두고 다음에 켤 때 다시 해 본다
            return {"skipped": "layout"}
        if not cur:
            return {"matched": 0}
        # 번역·요약 같은 다른 작업이 진행 중이면 문단 번호를 바꾸지 않는다(다음에 앱을 켤 때 다시 해 본다)
        busy = state.ai_busy(pid)
        if not busy:
            mapping = reanalyze.segment_mapping(cur, result)
            # 번역이 하나도 버려지지 않고('이전 번역' 포함), 다시 번역해야 할 문단('이전 번역')이 아주 적을 때만 새 결과로 바꾼다.
            # 식이 문단에서 떨어져 나오거나 수식 조각이 다시 묶인 문단은 번역을 옮겨 담는다(migrate).
            plan = _plan_translations(pid, cur, result, mapping)
            lost = _lost_translations(pid, plan)
            if not lost and migrate.acceptable(plan, _translated_count(pid, cur)):
                _keep_user_title(cur, result)
                _save(pid, result, plan)
                if restored:
                    state.storage.vision_applied(pid, restored)
                # 서재 제목이 분석으로 정한 것 그대로였으면(사용자가 고치지 않음) 새 분석의 제목으로('2022-01-0951 Published …'가 붙던 SAE 제목)
                paper = state.storage.get_paper(pid) or {}
                retitle = {"title": result["title"][:300]} if result.get("title") and cur.get("title") and paper.get("title") == cur["title"] != result["title"] else {}
                state.storage.update_paper(pid, analysis_version=result["version"], pages=result["pageCount"], **retitle)
                job.progress(1, 1, i18n.msg("layout.done"))
                log.info(
                    "re-analysis adopted for %s (kept %d, moved %d, to retranslate %d: %s)",
                    pid, plan["kept"], plan["migrated"], plan["stale"], ",".join(plan["stale_ids"]),
                )
                return {"adopted": True, "stale": plan["stale"]}
            log.info("re-analysis not adopted for %s (lost %d, to retranslate %d)", pid, max(lost, plan["lost"]), plan["stale"])
        n = await _in_thread(job, lambda _: reanalyze.merge_layout(cur, result, path))
        if not busy:
            cur["upgradeTried"] = common.ANALYSIS_VERSION
        state.storage.save_structure(pid, cur)
        job.progress(1, 1, i18n.msg("layout.overlay_ready"))
        log.info("layout info merged for %s: %d blocks", pid, n)
        return {"matched": n}

    return state.jobs.start("layout", pid, i18n.msg("layout.title"), work)
