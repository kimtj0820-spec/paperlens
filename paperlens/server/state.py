"""함께 쓰는 값(DB, 작업 목록, 잠금)과 서재에서 자료를 찾는 도우미. 값은 시작할 때 채워지므로 늘 state.storage처럼 모듈을 거쳐 읽는다."""

from __future__ import annotations

import asyncio
import re
from typing import Optional

from .. import i18n
from ..jobs import JobManager
from ..library.storage import Storage
from .errors import err

SUMMARY_BATCH = "summary-batch"  # 요약 한꺼번에 만들기 작업은 특정 논문에 묶이지 않아 이 이름으로 찾는다
storage: Storage = None  # type: ignore[assignment]
jobs = JobManager()
desktop = None  # 설치판(paperlens/desktop.py)으로 켰을 때만 채워진다: quit(), refresh()
_analysis_lock = asyncio.Lock()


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
