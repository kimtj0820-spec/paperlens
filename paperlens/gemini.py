"""웹 체험판(PAPERLENS_MODE=demo)의 AI: Google Gemini API(REST, streamGenerateContent). 내 컴퓨터 앱은 쓰지 않는다(Claude 구독, cc_engine.py).

run·stream이 cc_engine과 같은 모양이라 ai.py의 구독 길(글로 주고받기: 번역은 <<<s12>>> 나눔, 근거는 [[s12]] 표시)을 그대로 쓴다(ai._llm).
키는 환경 변수 GEMINI_API_KEY, 모델은 config.GEMINI_MODEL(GEMINI_MODEL). 비용은 config.GEMINI_PRICES로 세어 usage의 costUsd에 담는다
(usage_log에 쌓여 demo.over_budget의 하루·월 상한에 들어간다).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import AsyncIterator, Optional

import httpx2

from . import config
from .i18n import msg as _msg

log = logging.getLogger("paperlens.gemini")

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
MAX_OUTPUT = 32768  # 생각(thinking) 토큰 포함
# 설정의 effort → Gemini thinkingLevel. 빈 값은 모델 기본(Flash-Lite는 minimal)
LEVELS = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "HIGH", "max": "HIGH"}
RETRY_STATUS = (429, 500, 502, 503, 504)
RETRY_WAIT = 2.0  # 초, 두 번째는 두 배
STOPS = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens"}


class GeminiError(Exception):
    def __init__(self, message: str, fatal: bool = False, code: str = ""):
        super().__init__(message)
        self.fatal = fatal
        self.code = code


def api_key() -> str:
    return os.environ.get("GEMINI_API_KEY", "")


def price(model: str) -> dict:
    """단가(USD / 100만 토큰). 표에 없는 모델은 가장 비싼 단가로 센다(상한이 느슨해지지 않게)"""
    for k, v in config.GEMINI_PRICES.items():
        if model.startswith(k):
            return v
    return max(config.GEMINI_PRICES.values(), key=lambda p: p["output"])


def usage_of(meta: dict, model: str) -> dict:
    """usageMetadata → ai.usage_dict와 같은 꼴. input은 캐시에서 읽은 것을 뺀 입력, output은 생각 토큰 포함(값도 output 단가)"""
    prompt = int(meta.get("promptTokenCount") or 0)
    cached = int(meta.get("cachedContentTokenCount") or 0)
    out = int(meta.get("candidatesTokenCount") or 0) + int(meta.get("thoughtsTokenCount") or 0)
    p = price(model)
    cost = ((prompt - cached) * p["input"] + cached * p["cacheRead"] + out * p["output"]) / 1_000_000
    return {"input": prompt - cached, "output": out, "cacheWrite": 0, "cacheRead": cached, "costUsd": round(cost, 6)}


def body_of(model: str, effort: str, system_prompt: str, user_text: str, images_png_b64: Optional[list[str]] = None) -> dict:
    parts: list[dict] = [{"inlineData": {"mimeType": "image/png", "data": b}} for b in images_png_b64 or []]
    parts.append({"text": user_text})
    gen: dict = {"maxOutputTokens": MAX_OUTPUT}
    if effort in LEVELS and not model.startswith(("gemini-1", "gemini-2")):  # 2.x 이하는 thinkingLevel을 받지 않는다
        gen["thinkingConfig"] = {"thinkingLevel": LEVELS[effort]}
    return {"systemInstruction": {"parts": [{"text": system_prompt}]}, "contents": [{"role": "user", "parts": parts}], "generationConfig": gen}


def _client(timeout: float) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(timeout=httpx2.Timeout(min(timeout, 300), connect=20))


def _error(status: int, text: str) -> GeminiError:
    """방문자에게는 짧게, 자세한 것은 서버 기록에. 키·모델 문제는 방문자가 고칠 수 없다"""
    try:
        detail = (json.loads(text).get("error") or {}).get("message") or text
    except Exception:
        detail = text
    detail = str(detail)[:300]
    log.warning("Gemini API %s: %s", status, detail)
    if status in RETRY_STATUS:
        return GeminiError(_msg("ai.demo.busy"))
    if status in (401, 403, 404) or "api key" in detail.lower():
        return GeminiError(_msg("ai.demo.unavailable"), fatal=True)
    return GeminiError(_msg("ai.demo.error", status=status, detail=detail), fatal=True)


async def stream(
    exe: str,
    model: str,
    effort: str,
    system_prompt: str,
    user_text: str,
    images_png_b64: Optional[list[str]] = None,
    timeout: float = 900,
    tag: str = "",
) -> AsyncIterator[dict]:
    """Gemini 한 번 호출. 이벤트: status / text / _final(cc_engine.stream과 같은 꼴). exe·tag는 모양을 맞추려고 받기만 한다"""
    key = api_key()
    if not key:
        raise GeminiError(_msg("ai.demo.unavailable"), fatal=True)
    body = body_of(model, effort, system_prompt, user_text, images_png_b64)
    texts: list[str] = []
    meta: dict = {}
    finish = ""
    for attempt in range(3):
        try:
            async with _client(timeout) as cl, cl.stream("POST", URL.format(model=model), json=body, headers={"x-goog-api-key": key}) as r:
                if r.status_code != 200:
                    err = _error(r.status_code, (await r.aread()).decode("utf-8", "replace"))
                    if r.status_code in RETRY_STATUS and attempt < 2:
                        await asyncio.sleep(RETRY_WAIT * 2**attempt)
                        continue
                    raise err
                yield {"type": "status", "status": "writing"}
                async for line in r.aiter_lines():
                    try:
                        ev = json.loads(line[5:]) if line.startswith("data:") else None
                    except ValueError:
                        ev = None
                    if not isinstance(ev, dict):
                        continue
                    if ev.get("error"):
                        raise _error(int(ev["error"].get("code") or 500), json.dumps(ev))
                    block = (ev.get("promptFeedback") or {}).get("blockReason")
                    if block:
                        raise GeminiError(_msg("ai.demo.blocked", reason=block))
                    meta = ev.get("usageMetadata") or meta
                    for c in (ev.get("candidates") or [])[:1]:
                        for p in (c.get("content") or {}).get("parts") or []:
                            if p.get("text") and not p.get("thought"):
                                texts.append(p["text"])
                                yield {"type": "text", "text": p["text"]}
                        finish = c.get("finishReason") or finish
            break
        except (httpx2.TimeoutException, httpx2.TransportError) as e:
            log.warning("Gemini API connection: %s", e)
            if attempt < 2 and not texts:
                await asyncio.sleep(RETRY_WAIT * 2**attempt)
                continue
            raise GeminiError(_msg("ai.demo.busy"))
    if not texts and finish not in ("", "STOP", "MAX_TOKENS"):
        raise GeminiError(_msg("ai.demo.blocked", reason=finish))  # SAFETY, RECITATION 등으로 답이 막힘
    yield {"type": "_final", "text": "".join(texts), "usage": usage_of(meta, model), "model": model, "stop": STOPS.get(finish, finish.lower() or "end_turn")}


async def run(exe: str, model: str, effort: str, system_prompt: str, user_text: str, images_png_b64: Optional[list[str]] = None, timeout: float = 900, tag: str = "") -> tuple[str, dict, Optional[str]]:
    final = None
    async for ev in stream(exe, model, effort, system_prompt, user_text, images_png_b64, timeout, tag):
        if ev["type"] == "_final":
            final = ev
    return final["text"], final["usage"], final["model"]
