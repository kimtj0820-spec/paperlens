"""새 버전 확인. 판단은 paperlens/updates.py."""

from __future__ import annotations

import asyncio

from ... import __version__, config, updates
from ..common import _https_context
from ..router import new_router

router = new_router()


@router.get("/api/update")
async def update_check(refresh: bool = False):
    """refresh는 설정의 '지금 확인' 단추: 자동 확인을 꺼 두었어도 확인한다"""
    enabled = bool(config.load_settings().get("updateCheck", True))
    found = None
    if not config.DEMO and (enabled or refresh):  # 체험판은 GitHub을 부르지 않는다
        found = await asyncio.to_thread(updates.latest_release, refresh, _https_context())
    return updates.view(found, enabled, __version__, config.INSTALLED)
