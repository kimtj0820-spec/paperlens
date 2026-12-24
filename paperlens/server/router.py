"""주소를 모으는 라우터 만들기. 받은 JSON에서 깨진 글자를 버리는 처리가 모든 주소에 붙는다."""

from __future__ import annotations

import re

from fastapi import APIRouter, Request
from fastapi.routing import APIRoute

_HALF_CHAR_RE = re.compile(f"[{chr(0xD800)}-{chr(0xDFFF)}]")  # JSON을 읽을 때 온전한 짝은 한 글자가 되므로 남은 것은 모두 반쪽이다


def _whole_chars(v):
    if isinstance(v, str):
        return _HALF_CHAR_RE.sub("", v)
    if isinstance(v, list):
        return [_whole_chars(x) for x in v]
    if isinstance(v, dict):
        return {k: _whole_chars(x) for k, x in v.items()}
    return v


class _WholeCharsRequest(Request):
    async def json(self):
        return _whole_chars(await super().json())


class _WholeCharsRoute(APIRoute):
    """화면(JS)은 𝑃를 두 칸으로 세어 글을 자르다 반쪽을 보낼 수 있다. 반쪽은 UTF-8로 못 써서 저장·AI 호출이 멈추므로 받을 때 버린다"""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def whole(request: Request):
            return await handle(_WholeCharsRequest(request.scope, request.receive))

        return whole


def new_router() -> APIRouter:
    """routes/의 파일마다 하나씩. 라우터는 여기서만 만들어야 깨진 글자 처리가 빠지지 않는다"""
    return APIRouter(route_class=_WholeCharsRoute)
