"""피드백 게시판. 체험판 모드(paperlens-ai.com)면 직접 저장하고(feedback_hub), 설치판이면 그 서버로 중계한다(feedback.relay)."""

from __future__ import annotations

import asyncio
import re
from typing import Optional

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import Response

from ... import config, demo, feedback, feedback_hub, i18n
from .. import state
from ..common import _https_context
from ..errors import err
from ..router import new_router

router = new_router()


async def _hub(request: Request, fn, *args):
    if not config.DEMO:  # 관리자 길: 설치판은 관리자 헤더를 넘기지 않는다
        err(403, i18n.msg("feedback.admin"), "feedback_admin")
    return await asyncio.to_thread(lambda: fn(feedback_hub.who(request), *args))


async def _relay(method: str, path: str, **kw):
    return await asyncio.to_thread(lambda: feedback.relay(method, path, context=_https_context(), **kw))


def _id(v: str) -> str:
    if not re.fullmatch(demo.U, v):
        err(404, i18n.msg("feedback.not_found"), "feedback_not_found")
    return v


@router.get("/api/feedback/config")
async def get_feedback_config(request: Request):
    if config.DEMO:
        return await _hub(request, feedback_hub.get_config)
    s = config.load_settings()
    ctx = await asyncio.to_thread(feedback.collect_context, state.storage, s)
    return {"configured": True, "alias": s["feedback"]["alias"], "context": ctx["autoMeta"], "adminEnabled": False}


@router.put("/api/feedback/config")
async def put_feedback_config(request: Request, body: dict):
    if "alias" in body:
        config.save_settings({"feedback": {"alias": str(body["alias"] or "").strip()[:40]}})
    return await get_feedback_config(request)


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
    request: Request,
    category: str = "",
    status: str = "",
    sort: str = "latest",
    q: str = "",
    mine: str = "",
    limit: int = 30,
    offset: int = 0,
):
    params = {"category": category, "status": status, "sort": sort, "q": q, "mine": mine, "limit": limit, "offset": offset}
    return await _hub(request, feedback_hub.list_posts, params) if config.DEMO else await _relay("GET", "posts", query=params)


@router.get("/api/feedback/posts/{post_id}")
async def get_feedback_post(request: Request, post_id: str):
    post_id = _id(post_id)
    return await _hub(request, feedback_hub.get_post, post_id) if config.DEMO else await _relay("GET", f"posts/{post_id}")


@router.post("/api/feedback/posts")
async def create_feedback_post(request: Request, body: dict):
    if config.DEMO:
        return await _hub(request, feedback_hub.create_post, body)
    return await _relay("POST", "posts", payload=await asyncio.to_thread(feedback.post_payload, state.storage, body))


@router.post("/api/feedback/posts/{post_id}/extra")
async def extend_feedback_post(request: Request, post_id: str, body: dict):
    post_id = _id(post_id)
    if config.DEMO:
        return await _hub(request, feedback_hub.add_extra, post_id, body)
    return await _relay("POST", f"posts/{post_id}/extra", payload=feedback.extra_payload(body))


@router.delete("/api/feedback/posts/{post_id}")
async def delete_feedback_post(request: Request, post_id: str):
    post_id = _id(post_id)
    return await _hub(request, feedback_hub.delete_post, post_id) if config.DEMO else await _relay("DELETE", f"posts/{post_id}")


@router.post("/api/feedback/posts/{post_id}/vote")
async def vote_feedback_post(request: Request, post_id: str):
    post_id = _id(post_id)
    return await _hub(request, feedback_hub.toggle_vote, post_id) if config.DEMO else await _relay("POST", f"posts/{post_id}/vote")


@router.post("/api/feedback/posts/{post_id}/comments")
async def add_feedback_comment(request: Request, post_id: str, body: dict):
    post_id = _id(post_id)
    if config.DEMO:
        return await _hub(request, feedback_hub.add_comment, post_id, body)
    return await _relay("POST", f"posts/{post_id}/comments", payload=await asyncio.to_thread(feedback.comment_payload, body))


@router.delete("/api/feedback/comments/{comment_id}")
async def delete_feedback_comment(request: Request, comment_id: str):
    comment_id = _id(comment_id)
    return await _hub(request, feedback_hub.delete_comment, comment_id) if config.DEMO else await _relay("DELETE", f"comments/{comment_id}")


@router.post("/api/feedback/attachments")
async def upload_feedback_attachment(
    request: Request,
    file: UploadFile = File(...),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
):
    data = await file.read(feedback.MAX_ATTACHMENT_BYTES + 1)
    if not data or len(data) > feedback.MAX_ATTACHMENT_BYTES:
        err(400, i18n.msg("feedback.image_size"), "feedback_image")
    if not feedback.image_mime(data):  # 보낸 쪽이 적은 종류는 믿지 않는다
        err(400, i18n.msg("feedback.image_type"), "feedback_image")
    if config.DEMO:
        return await _hub(request, feedback_hub.upload_attachment, data, width, height)
    return await _relay("POST", "attachments", image=(data, {"width": width, "height": height}))


@router.get("/api/feedback/attachments/{att_id}")
async def get_feedback_attachment(request: Request, att_id: str):
    att_id = _id(att_id)
    data = await _hub(request, feedback_hub.get_attachment, att_id) if config.DEMO else await _relay("GET", f"attachments/{att_id}")
    mime = feedback.image_mime(data) if isinstance(data, bytes) else ""
    if not mime:
        err(502, i18n.msg("feedback.down"), "feedback_down")
    return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store"})


# ---- 관리자(웹에서만. X-Admin-Secret) ----


@router.get("/api/feedback/admin")
async def check_feedback_admin(request: Request):
    return await _hub(request, feedback_hub.check_admin)


@router.patch("/api/feedback/posts/{post_id}")
async def update_feedback_post(request: Request, post_id: str, body: dict):
    return await _hub(request, feedback_hub.update_post, _id(post_id), body)


@router.get("/api/feedback/export")
async def export_feedback(request: Request):
    return await _hub(request, feedback_hub.export)
