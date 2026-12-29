"""새 버전 확인과 설치. 판단과 받기는 paperlens/updates.py."""

from __future__ import annotations

import asyncio

from fastapi import Request

from ... import __version__, config, i18n, updates
from .. import state
from ..common import _https_context
from ..errors import err
from ..router import new_router
from .settings import _this_pc_only

router = new_router()


@router.get("/api/update")
async def update_check(refresh: bool = False):
    """refresh는 설정의 '지금 확인' 단추: 자동 확인을 꺼 두었어도 확인한다"""
    enabled = bool(config.load_settings().get("updateCheck", True))
    found = None
    if not config.DEMO and (enabled or refresh):  # 체험판은 GitHub을 부르지 않는다
        found = await asyncio.to_thread(updates.latest_release, refresh, _https_context())
    return updates.view(found, enabled, __version__, config.INSTALLED, bool(state.desktop))


@router.get("/api/update/install")
async def install_status():
    return updates.install_view()


@router.post("/api/update/install")
async def install_update(request: Request):
    """새 버전을 받아 설치한다. 요청에서 받는 값은 없다: 주소와 버전은 서버가 GitHub에서 다시 읽는다"""
    if not state.desktop:
        err(404, i18n.msg("system.installed_only"))
    _this_pc_only(request)
    if updates.installing():
        return updates.install_view()
    if state.jobs.busy():
        err(409, i18n.msg("update.busy"))
    found = await asyncio.to_thread(updates.latest_release, True, _https_context())
    if not found:
        err(409, i18n.msg("update.check_failed"))
    if not updates.installable(found, __version__):
        err(409, i18n.msg("update.none"))
    return updates.start_install(found, state.jobs.busy, _https_context())
