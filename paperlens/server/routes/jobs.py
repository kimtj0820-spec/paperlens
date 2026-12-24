"""작업 멈추기와 논문 한 편의 AI 사용량."""

from __future__ import annotations

from ... import i18n
from .. import state
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404

router = new_router()


@router.post("/api/jobs/{jid}/cancel")
async def cancel_job(jid: str):
    j = state.jobs.cancel(jid)
    if not j:
        err(404, i18n.msg("job.not_found"))
    return {"job": j.to_dict()}


@router.get("/api/papers/{pid}/usage")
async def paper_usage(pid: str):
    get_paper_or_404(pid)
    return state.storage.usage_summary(pid)
