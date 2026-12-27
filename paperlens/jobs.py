"""오래 걸리는 작업(분석·번역·요약)의 진행 상태와 취소."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any, Awaitable, Callable, Optional

from .i18n import msg as _msg

log = logging.getLogger("paperlens.jobs")


class Job:
    def __init__(self, kind: str, paper_id: str, title: str):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.paper_id = paper_id
        self.title = title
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

    def active(self, paper_id: str, kind: Optional[str] = None) -> list[Job]:
        return [
            j
            for j in self.jobs.values()
            if j.paper_id == paper_id and j.status == "running" and (kind is None or j.kind == kind)
        ]

    def for_paper(self, paper_id: str) -> list[Job]:
        # 최근 10분 이내 작업 + 진행 중 작업
        now = time.time()
        return [
            j
            for j in self.jobs.values()
            if j.paper_id == paper_id and (j.status == "running" or now - j.updated < 600)
        ]

    def start(self, kind: str, paper_id: str, title: str, fn: Callable[[Job], Awaitable[Any]]) -> Job:
        running = self.active(paper_id, kind)
        if running:
            return running[0]
        job = Job(kind, paper_id, title)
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

    def cancel_paper(self, paper_id: str) -> None:
        for j in self.active(paper_id):
            self.cancel(j.id)

    def _gc(self) -> None:
        now = time.time()
        for jid in [k for k, j in self.jobs.items() if j.status != "running" and now - j.updated > 3600]:
            self.jobs.pop(jid, None)
