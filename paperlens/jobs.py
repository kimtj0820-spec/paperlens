"""오래 걸리는 작업(분석·번역·요약)의 진행 상태와 취소."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any, Awaitable, Callable, Optional

from .i18n import msg as _msg

log = logging.getLogger("paperlens.jobs")


async def in_thread(fn, *args, on_cancel: Optional[Callable[[], None]] = None):
    """막는 일(PDF 열기, DB 저장)을 스레드에서. 취소되어도 스레드가 끝난 뒤에 취소를 알린다: 작업이 끝났으면 뒤늦게 저장하거나
    파일을 열고 있는 것이 없다(지우기·분석과의 앞뒤가 지켜진다). on_cancel: 스레드에 그만두라고 알리는 함수.
    asyncio.to_thread라 요청의 언어(config.REQ_LANG)도 이어진다"""
    task = asyncio.ensure_future(asyncio.to_thread(fn, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        if on_cancel:
            on_cancel()
        await wait_out([task])
        task.cancelled() or task.exception()  # 스레드의 오류를 '아무도 안 받은 오류'로 적지 않게
        raise


async def wait_out(tasks: list) -> None:
    """취소를 알리는 중에, 맡긴 일이 모두 끝나기를 기다린다. 그사이 또 취소되어도(그만두기 뒤에 지우기) 기다린다"""
    while not all(t.done() for t in tasks):
        try:
            await asyncio.wait(tasks)
        except asyncio.CancelledError:
            pass


class Job:
    def __init__(self, kind: str, paper_id: str, title: str, lang: str = ""):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.paper_id = paper_id
        self.title = title
        self.lang = lang  # 번역·요약의 출력 언어. 언어와 상관없는 작업은 ""
        self.status = "running"  # running | done | error | cancelled
        self.done = 0
        self.total = 0
        self.message = ""
        self.partial: Any = None  # 진행 중 결과(요약 스트리밍 등)
        self.result: Any = None
        self.error: Optional[str] = None
        self.error_code = ""  # 오류의 종류(예: ai_setup = AI 연결 설정이 필요함). 화면은 글 대신 이것으로 가린다
        self.fatal = False  # 다시 해도 안 되는 오류(한도·로그인): 묶음 작업이 여기서 멈춘다
        self.usage = {"input": 0, "output": 0, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0.0}
        self.created = time.time()
        self.updated = time.time()
        self.task: Optional[asyncio.Task] = None
        self._cancel = False

    @property
    def cancelled(self) -> bool:
        return self._cancel

    def progress(self, done: int, total: int, message: str = "") -> None:
        self.done, self.total = done, total
        if message:
            self.message = message
        self.updated = time.time()

    def add_usage(self, u: dict) -> None:
        for k in ("input", "output", "cacheWrite", "cacheRead"):
            self.usage[k] += int(u.get(k, 0) or 0)
        self.usage["costUsd"] = round(self.usage["costUsd"] + float(u.get("costUsd", 0) or 0), 5)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "paperId": self.paper_id,
            "title": self.title,
            "lang": self.lang,
            "status": self.status,
            "done": self.done,
            "total": self.total,
            "message": self.message,
            "partial": self.partial,
            "result": self.result,
            "error": self.error,
            "errorCode": self.error_code,
            "usage": self.usage,
            "created": self.created,
            "updated": self.updated,
        }


class JobManager:
    def __init__(self):
        self.jobs: dict[str, Job] = {}

    def busy(self) -> bool:
        return any(j.status == "running" for j in list(self.jobs.values()))

    def active(self, paper_id: Optional[str], kind: Optional[str] = None, lang: Optional[str] = None) -> list[Job]:
        return [
            j
            for j in self.jobs.values()
            if (paper_id is None or j.paper_id == paper_id) and j.status == "running" and (kind is None or j.kind == kind) and (lang is None or j.lang == lang)
        ]

    def for_paper(self, paper_id: str) -> list[Job]:
        # 최근 10분 이내 작업 + 진행 중 작업
        now = time.time()
        return [
            j
            for j in self.jobs.values()
            if j.paper_id == paper_id and (j.status == "running" or now - j.updated < 600)
        ]

    def start(self, kind: str, paper_id: str, title: str, fn: Callable[[Job], Awaitable[Any]], lang: str = "") -> Job:
        running = self.active(paper_id, kind, lang)
        if running:
            return running[0]
        job = Job(kind, paper_id, title, lang)
        self.jobs[job.id] = job

        async def runner():
            try:
                job.result = await fn(job)
                if job.status == "running":
                    job.status = "cancelled" if job.cancelled else "done"
            except asyncio.CancelledError:
                job.status = "cancelled"
                job.message = _msg("job.cancelled")
            except Exception as exc:  # 사용자에게 보여 줄 오류 메시지
                log.exception("job %s failed", job.kind)
                job.status = "error"
                job.error = str(exc) or exc.__class__.__name__
                job.error_code = str(getattr(exc, "code", "") or "")
                job.fatal = bool(getattr(exc, "fatal", False))
            finally:
                job.updated = time.time()
                self._gc()

        job.task = asyncio.create_task(runner())
        job.task.add_done_callback(lambda _: setattr(job, "status", "cancelled") if job.status == "running" else None)  # 첫걸음 전에 취소되면 runner가 돌지 않는다
        return job

    def cancel(self, job_id: str) -> Optional[Job]:
        job = self.jobs.get(job_id)
        if not job:
            return None
        if job.status == "running":
            job._cancel = True
            job.message = _msg("job.cancelling")
            if job.task and not job.task.done():
                job.task.cancel()
        return job

    async def stop(self, paper_id: Optional[str], kind: Optional[str] = None, sec: float = 5, lang: Optional[str] = None) -> None:
        """이 논문의 작업(None이면 모든 논문, kind·lang을 주면 그것만)을 그만두게 하고, 정말 끝날 때까지 sec초 안에서 기다린다.
        기다리는 사이 새로 시작한 것도 그만두게 한다"""
        end = time.monotonic() + sec
        while (running := self.active(paper_id, kind, lang)) and (left := end - time.monotonic()) > 0:
            for j in running:
                self.cancel(j.id)
            await asyncio.wait([j.task for j in running], timeout=left)

    def _gc(self) -> None:
        now = time.time()
        for jid in [k for k, j in self.jobs.items() if j.status != "running" and now - j.updated > 3600]:
            self.jobs.pop(jid, None)
