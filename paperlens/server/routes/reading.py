"""논문 하나의 서재 표시: 꼭 읽을 논문(별표), 읽음 상태, 제목 고치기."""

from __future__ import annotations

from ... import i18n
from .. import state as shared  # set_paper_read 안의 state(읽음 상태)와 이름이 겹쳐서
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404

router = new_router()


@router.put("/api/papers/{pid}/must-read")
async def set_paper_must_read(pid: str, body: dict):
    """꼭 읽을 논문(별표): {"on": true|false}. 읽은 논문에 별표를 하면 안 읽음으로 돌린다"""
    paper = get_paper_or_404(pid)
    on = body.get("on")
    if not isinstance(on, bool):
        err(400, i18n.msg("paper.bad_must_read"))
    if on and paper["readState"] == "read":
        shared.storage.update_paper(pid, must_read=1, read_state="unread")
    else:
        shared.storage.update_paper(pid, must_read=int(on))
    return {"paper": shared.storage.get_paper(pid)}


@router.put("/api/papers/{pid}/read")
async def set_paper_read(pid: str, body: dict):
    get_paper_or_404(pid)
    state = body.get("state")
    if state not in ("unread", "reading", "read"):
        err(400, i18n.msg("paper.bad_read_state"))
    if state == "read":
        shared.storage.update_paper(pid, read_state=state, must_read=0)  # 다 읽으면 꼭 읽을 논문 표시는 지운다(안 읽음으로 돌려도 다시 생기지 않음)
    else:
        shared.storage.update_paper(pid, read_state=state)
    return {"paper": shared.storage.get_paper(pid)}


@router.put("/api/papers/{pid}/title")
async def set_paper_title(pid: str, body: dict):
    """분석기가 제목을 잘못 잡았을 때 직접 고친다. AI에 주는 제목(structure)도 같이 고치고, 다시 분석해도 지킨다"""
    paper = get_paper_or_404(pid)
    if paper["status"] == "analyzing":
        err(409, i18n.msg("paper.title_while_analyzing"))
    title = " ".join(str(body.get("title") or "").split())[:300]
    if not title:
        err(400, i18n.msg("paper.need_title"))
    s = shared.storage.load_structure(pid)
    if s:
        s["title"], s["titleEdited"] = title, True
        shared.storage.save_structure(pid, s)
    shared.storage.update_paper(pid, title=title)
    return {"paper": shared.storage.get_paper(pid)}
