"""폴더(서재 정리). 폴더를 지워도 논문은 남고 '폴더 없음'으로 돌아간다."""

from __future__ import annotations

import sqlite3

from ... import i18n
from .. import state
from ..errors import err
from ..router import new_router
from ..state import _get_folder_or_404, get_paper_or_404

router = new_router()


def _folder_name(body: dict) -> str:
    name = " ".join(str(body.get("name") or "").split())[:60]
    if not name:
        err(400, i18n.msg("folder.need_name"))
    return name


@router.post("/api/folders")
async def add_folder(body: dict):
    """새 폴더: {"name": 이름, "parent": 폴더 번호(그 안에 만든다, 없거나 null이면 맨 위)}"""
    name = _folder_name(body)
    parent = body.get("parent")
    if parent is not None:
        _get_folder_or_404(parent)
    try:
        fid = state.storage.add_folder(name, parent)
    except sqlite3.IntegrityError:
        err(409, i18n.msg("folder.exists", name=name))
    return {"folder": state.storage.get_folder(fid), "folders": state.storage.list_folders()}


@router.put("/api/folders/order")
async def reorder_folders(body: dict):
    """폴더 차례 바꾸기: {"ids": [있는 폴더 번호 전부, 보일 차례로]}"""
    ids = body.get("ids")
    have = {f["id"] for f in state.storage.list_folders()}
    if not isinstance(ids, list) or any(not isinstance(i, int) or isinstance(i, bool) for i in ids) or len(set(ids)) != len(ids) or set(ids) != have:
        err(400, i18n.msg("folder.bad_order"))
    state.storage.reorder_folders(ids)
    return {"folders": state.storage.list_folders()}


@router.put("/api/folders/{fid}")
async def rename_folder(fid: int, body: dict):
    _get_folder_or_404(fid)
    name = _folder_name(body)
    try:
        state.storage.rename_folder(fid, name)
    except sqlite3.IntegrityError:
        err(409, i18n.msg("folder.exists", name=name))
    return {"folders": state.storage.list_folders()}


@router.put("/api/folders/{fid}/parent")
async def move_folder(fid: int, body: dict):
    """폴더 옮기기: {"parent": 폴더 번호 또는 null(맨 위)}. 새 부모 안의 맨 뒤로. 자기나 자기 하위 폴더 안으로는 못 옮긴다"""
    f = _get_folder_or_404(fid)
    if "parent" not in body:
        err(400, i18n.msg("folder.no_target"))
    parent = body["parent"]
    if parent is not None:
        _get_folder_or_404(parent)
        if parent in state.storage.folder_subtree(fid):
            err(400, i18n.msg("folder.into_self"))
    if parent != f["parentId"]:
        try:
            state.storage.move_folder(fid, parent)
        except sqlite3.IntegrityError:
            err(409, i18n.msg("folder.exists_at_target", name=f["name"]))
    return {"folders": state.storage.list_folders()}


@router.delete("/api/folders/{fid}")
async def delete_folder(fid: int):
    """폴더와 그 하위 폴더를 지운다(논문은 그 폴더들에서만 빠진다)"""
    _get_folder_or_404(fid)
    state.storage.delete_folder(fid)
    return {"folders": state.storage.list_folders()}


@router.put("/api/papers/{pid}/folders")
async def set_paper_folders(pid: str, body: dict):
    """논문이 든 폴더들: {"folders": [폴더 번호…]}(빈 목록은 '폴더 없음')"""
    get_paper_or_404(pid)
    fids = body.get("folders")
    if not isinstance(fids, list):
        err(400, i18n.msg("folder.bad_list"))
    for fid in fids:
        _get_folder_or_404(fid)
    state.storage.set_paper_folders(pid, list(dict.fromkeys(fids)))
    return {"paper": state.storage.get_paper(pid)}


@router.put("/api/papers/{pid}/folder")
async def set_paper_folder(pid: str, body: dict):
    """예전 화면의 '폴더로 옮기기': {"folder": 번호 또는 null}. 다른 폴더에서는 빠지고 이 폴더 하나에만 든다"""
    get_paper_or_404(pid)
    fid = body.get("folder")
    if fid is not None:
        _get_folder_or_404(fid)
    state.storage.set_paper_folders(pid, [fid] if fid is not None else [])
    return {"paper": state.storage.get_paper(pid)}
