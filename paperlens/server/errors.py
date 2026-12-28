"""오류 응답: 화면에 보낼 오류를 만드는 err와, 오류를 응답으로 바꾸는 함수들(main.py가 앱에 등록한다)."""

from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from .. import demo, feedback
from ..ai import client


class CodedHTTPException(HTTPException):
    """화면이 글이 아니라 code로 가려 볼 오류(예: ai_setup = AI 연결 설정이 필요함)"""

    def __init__(self, status_code: int, detail: str, code: str = ""):
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


def err(status: int, msg: str, code: str = ""):
    raise CodedHTTPException(status, msg, code)


def _error_body(message, code: str = "") -> dict:
    """오류 응답: {"error": 글} 그리고 code가 있으면 "code" """
    return {"error": message, "code": code} if code else {"error": message}


async def http_exc(request: Request, exc: HTTPException):
    return JSONResponse(_error_body(exc.detail, getattr(exc, "code", "")), status_code=exc.status_code)


async def ai_exc(request: Request, exc: client.AIError):
    return JSONResponse(_error_body(str(exc), exc.code), status_code=400)


def _sse_error(e: Exception) -> dict:
    """AI 답 스트림의 오류 이벤트(code가 있으면 함께)"""
    code = getattr(e, "code", "")
    return {"type": "error", "message": str(e), **({"code": code} if code else {})}


async def feedback_exc(request: Request, exc: feedback.FeedbackError):
    return JSONResponse(_error_body(exc.message, exc.code), status_code=exc.status)


async def demo_limit_exc(request: Request, exc: demo.DemoLimit):
    return demo.limit_response(exc.kind)
