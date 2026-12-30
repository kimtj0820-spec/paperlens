"""함께 쓰는 값(DB, 작업 목록, 잠금)과 서재에서 자료를 찾는 도우미. 값은 시작할 때 채워지므로 늘 state.storage처럼 모듈을 거쳐 읽는다."""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from typing import AsyncGenerator, Optional

from fastapi.responses import StreamingResponse

from .. import i18n
from ..jobs import JobManager
from ..library.storage import Storage
from .errors import err

SUMMARY_BATCH = "summary-batch"  # 요약 한꺼번에 만들기 작업은 특정 논문에 묶이지 않아 이 이름으로 찾는다
storage: Storage = None  # type: ignore[assignment]
jobs = JobManager()
desktop = None  # 설치판(paperlens/desktop.py)으로 켰을 때만 채워진다: quit(), refresh()
_analysis_lock = asyncio.Lock()
asking: Counter = Counter()  # 답을 받는 중인 질문 수(논문 번호마다). 작업(jobs)이 아니라서 따로 센다


def ai_busy(pid: str) -> bool:
    """문단 번호에 붙는 글(번역·요약·질문의 답)을 만드는 중인가. 그동안 분석은 문단 번호를 바꾸지 않는다.
    vision은 뺀다: 문단 번호를 쥐지 않고 끝에 분석을 시켜 기다리므로, 넣으면 서로 기다려 멈춘다"""
    return asking[pid] > 0 or any(j.kind not in ("analyze", "layout", "vision") for j in jobs.active(pid))


def cancel_other_langs(pid: str, kind: str, lang: str) -> None:
    """새 언어로 번역·요약을 시작할 때 옛 언어의 것을 그만두게 한다(한 것은 남는다). 저장이 언어마다 따로라 끝나기를 기다리지 않는다"""
    for j in jobs.active(pid, kind):
        if j.lang != lang:
            jobs.cancel(j.id)


class AnswerStream(StreamingResponse):
    """질문의 답. 답을 받아 저장할 때까지 이 논문들을 ai_busy로 둔다.
    조각을 보내는 중에 연결이 끊기면 Starlette는 stream을 닫지 않아(쓰레기 수집 때까지 남는다) 여기서 닫는다: stream은 yield에서
    GeneratorExit를 받으므로 받은 글을 거기서 저장한다. 그 뒤로 yield나 await를 하면 안 된다"""

    def __init__(self, pids: list[str], stream: AsyncGenerator[bytes, None]):
        super().__init__(stream, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        self.pids = pids

    async def __call__(self, scope, receive, send) -> None:
        asking.update(self.pids)
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                await self.body_iterator.aclose()
            finally:
                asking.subtract(self.pids)


def summary_any(pid: str, lang: str) -> Optional[dict]:
    """그 언어의 요약, 없으면 다른 언어의 요약(내보내기·키워드·여러 논문 대화의 자료)"""
    return storage.get_summary(pid, lang) or next((x for x in (storage.get_summary(pid, lg) for lg in storage.summary_langs(pid)) if x), None)


def get_paper_or_404(pid: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8,64}", pid or ""):
        err(404, i18n.msg("paper.not_found"))
    p = storage.get_paper(pid)
    if not p:
        err(404, i18n.msg("paper.not_found"))
    return p


def get_structure_or_409(pid: str) -> dict:
    s = storage.load_structure(pid)
    if not s:
        err(409, i18n.msg("paper.not_analyzed"))
    return s


def structure_for_ai_or_409(pid: str) -> dict:
    """문단 번호에 붙는 글을 만들기 시작할 때의 분석 결과. 분석이나 Vision 읽기(끝에 다시 분석한다)가 도는 중이면 번호가 곧 바뀔 수 있어 409.
    여기서부터 작업을 시작할 때까지 await를 두지 않는다(그 사이 분석이 시작되거나 결과를 바꾸지 않게)"""
    if jobs.active(pid, "vision"):
        err(409, i18n.msg("vision.running"))
    if jobs.active(pid, "analyze"):
        err(409, i18n.msg("paper.analyzing"))
    return get_structure_or_409(pid)


def _get_folder_or_404(fid: int) -> dict:
    if not isinstance(fid, int) or isinstance(fid, bool):
        err(400, i18n.msg("folder.bad_id"))
    f = storage.get_folder(fid)
    if not f:
        err(404, i18n.msg("folder.not_found"))
    return f


_abstract_cache: dict[str, tuple[str, str]] = {}  # 논문 번호 → (structure.json 수정 시각·크기, 앞부분 1500자)


def _abstract_start(pid: str, limit: int = 1500) -> str:
    """폴더 제안·관련 논문 찾기에 쓰는 논문 앞부분: 초록, 없으면 본문 첫 문단들.
    서재의 모든 논문을 볼 때가 있어, 분석 결과가 바뀌기 전까지는 메모리에 둔 것을 쓴다."""
    try:
        st = storage.structure_path(pid).stat()
        stamp = f"{st.st_mtime_ns}-{st.st_size}"
    except OSError:
        return ""
    got = _abstract_cache.get(pid)
    if not got or got[0] != stamp:
        segs = (storage.load_structure(pid) or {}).get("segments", [])
        picked = [s for s in segs if s.get("kind") == "abstract"] or [s for s in segs if s.get("kind") == "text"]
        text = " ".join(re.sub(r"<[^>]+>", "", s.get("plain") or s.get("text") or "") for s in picked)
        got = _abstract_cache[pid] = (stamp, re.sub(r"\s+", " ", text).strip()[:1500])
    return got[1][:limit]


def _papers_in(folder, lang: str = "ko") -> list[dict]:
    """서재에서 고른 범위의 논문: all, none(폴더 없음), star(꼭 읽을 논문), 폴더 번호(그 하위 폴더의 논문도)"""
    papers = storage.list_papers(lang)
    if folder == "all":
        return papers
    if folder == "none":
        return [p for p in papers if not p["folderIds"]]
    if folder == "star":
        return [p for p in papers if p["mustRead"]]
    _get_folder_or_404(folder)
    sub = storage.folder_subtree(folder)
    return [p for p in papers if sub.intersection(p["folderIds"])]
