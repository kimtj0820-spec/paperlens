"""피드백 게시판 프록시 (Supabase Edge Function 중계 · CSP connect-src 'self' 유지)."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import File, Form, UploadFile

from ... import config, feedback, i18n
from .. import state
from ..errors import err
from ..router import new_router

router = new_router()


@router.get("/api/feedback/config")
async def get_feedback_config():
    s = config.load_settings()
    conn = feedback.resolve_connection(s)
    tid = config.ensure_tester_id()
    ctx = feedback.collect_context(state.storage, s)["autoMeta"]
    return {
        "configured": conn["configured"],
        "url": conn["url"],
        "urlFromEnv": conn["urlFromEnv"],
        "hasBetaCode": conn["hasBetaCode"],
        "betaCodeFromEnv": conn["betaCodeFromEnv"],
        "alias": conn["alias"],
        "testerId": tid,
        "context": ctx,
    }


@router.put("/api/feedback/config")
async def put_feedback_config(body: dict):
    patch: dict = {}
    if "url" in body:
        url = str(body.get("url") or "").strip().rstrip("/")
        if url and not (url.startswith("https://") or url.startswith("http://")):
            err(400, "피드백 서버 주소는 https:// 또는 http://로 시작해야 합니다.")
        patch["url"] = url
    if "betaCode" in body:
        patch["betaCode"] = str(body.get("betaCode") or "").strip()[:120]
    if "alias" in body:
        patch["alias"] = str(body.get("alias") or "").strip()[:40]
    if patch:
        config.save_settings({"feedback": patch})
    return await get_feedback_config()


@router.post("/api/feedback/test")
async def test_feedback_connection():
    res = await asyncio.to_thread(feedback.check_health)
    return {"ok": True, **res}


@router.get("/api/feedback/context")
async def get_feedback_context(
    paper_id: Optional[str] = None,
    seg_id: Optional[str] = None,
    feature_type: Optional[str] = None,
    view_mode: Optional[str] = None,
    page: Optional[int] = None,
):
    return await asyncio.to_thread(
        feedback.collect_context,
        state.storage,
        None,
        paper_id,
        seg_id,
        feature_type,
        view_mode,
        page,
    )


@router.get("/api/feedback/posts")
async def list_feedback_posts(
    category: str = "",
    status: str = "",
    sort: str = "latest",
    q: str = "",
    mine: str = "",
    limit: int = 30,
    offset: int = 0,
):
    params = {"category": category, "status": status, "sort": sort, "q": q, "mine": mine, "limit": limit, "offset": offset}
    return await asyncio.to_thread(feedback.list_posts, params)


@router.get("/api/feedback/posts/{post_id}")
async def get_feedback_post(post_id: str):
    return await asyncio.to_thread(feedback.get_post, post_id)


@router.post("/api/feedback/posts")
async def create_feedback_post(body: dict):
    return await asyncio.to_thread(feedback.create_post, state.storage, body)


@router.post("/api/feedback/posts/{post_id}/vote")
async def vote_feedback_post(post_id: str):
    return await asyncio.to_thread(feedback.toggle_vote, post_id)


@router.post("/api/feedback/posts/{post_id}/comments")
async def add_feedback_comment(post_id: str, body: dict):
    return await asyncio.to_thread(feedback.add_comment, post_id, body)


@router.post("/api/feedback/attachments")
async def upload_feedback_attachment(
    file: UploadFile = File(...),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
):
    data = await file.read(feedback.MAX_ATTACHMENT_BYTES + 1)
    if len(data) > feedback.MAX_ATTACHMENT_BYTES:
        err(400, i18n.msg("feedback.image_size"))
    mime = (file.content_type or "").split(";")[0].strip().lower()
    return await asyncio.to_thread(feedback.upload_attachment, data, mime, width, height)
