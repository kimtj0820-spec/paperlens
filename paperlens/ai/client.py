"""AI 연결: 어느 AI를 쓰는지(구독·API 키·체험판)와 준비 확인, 오류 문구, 사용량·비용, 모델 목록.

- 모델과 effort는 항상 settings에서 읽는다(작업별로 다르게 지정 가능).
- 시험은 여기의 ensure_ready·get_client를 가짜로 바꾼다. 다른 파일은 이름을 복사해 오지 말고 늘 client.ensure_ready(…)처럼 부른다.
"""

from __future__ import annotations

import re
from typing import Any, Optional

import anthropic
from anthropic import AsyncAnthropic

from .. import config, secret_store
from ..i18n import msg as _msg
from . import cc_engine as cc
from . import gemini

# AI 연결 설정이 필요한 오류(API 키 없음, Claude Code 설치·로그인·구독 아님): 화면이 설정으로 안내한다
SETUP = cc.SETUP
TOO_LONG, REFUSED = cc.TOO_LONG, cc.REFUSED


def no_key_message() -> str:
    return _msg("ai.no_key", env=secret_store.ENV_NAME)


class AIError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류. code: 화면이 가려 볼 종류(SETUP 등, 없으면 "")"""

    def __init__(self, message: str, fatal: bool = False, code: str = ""):
        super().__init__(message)
        self.fatal = fatal
        self.code = code


_client_state: dict[str, Any] = {"key": None, "client": None}


def get_client() -> AsyncAnthropic:
    key, _src = secret_store.get_key()
    if not key:
        raise AIError(no_key_message(), fatal=True, code=SETUP)
    if _client_state["key"] != key or _client_state["client"] is None:
        _client_state["client"] = AsyncAnthropic(
            api_key=key,
            max_retries=3,
            timeout=600.0,
        )
        _client_state["key"] = key
    return _client_state["client"]


def reset_client() -> None:
    _client_state["key"] = None
    _client_state["client"] = None


def engine_of(settings: dict) -> str:
    """'claude_code'(구독, 기본) 또는 'api'(API 키). 웹 체험판(config.DEMO)은 늘 'gemini'(서버의 Gemini API 키).
    gemini는 구독과 같은 길(글로 주고받기, _llm)을 타므로 갈림길은 `!= "api"`로 본다."""
    if config.DEMO:
        return "gemini"
    return "api" if settings.get("engine") == "api" else "claude_code"


def _llm():
    """구독 길의 실행기: 웹 체험판은 Gemini API(gemini.py), 내 컴퓨터 앱은 Claude 구독(cc_engine.py). run·stream 모양이 같다"""
    return gemini if config.DEMO else cc


def ensure_ready(settings: dict) -> Optional[str]:
    """선택된 AI 연결 방식이 쓸 수 있는 상태인지 확인. Claude Code면 실행 파일 경로를 돌려준다."""
    engine = engine_of(settings)
    if engine == "api":
        get_client()
        return None
    if engine == "gemini":
        if not gemini.api_key():
            raise AIError(_msg("ai.demo.unavailable"), fatal=True)
        return ""
    return ensure_subscription(settings)


def ensure_subscription(settings: dict) -> str:
    """Claude Code(구독)를 쓸 수 있는지 확인하고 실행 파일 경로를 돌려준다(설정의 연결 방식과 상관없이)"""
    try:
        return cc.require_ready((settings.get("claudeCode") or {}).get("path", ""))
    except cc.CCError as e:
        raise AIError(str(e), fatal=True, code=e.code)


def _cc_err(e: Exception) -> AIError:
    if isinstance(e, AIError):
        return e
    if isinstance(e, (cc.CCError, gemini.GeminiError)):
        return AIError(str(e), fatal=e.fatal, code=e.code)
    if config.DEMO:
        return AIError(_msg("ai.api.other", detail=e))
    return AIError(_msg("ai.cc_failed", error=e))


_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


def _scrub(msg: str) -> str:
    return _KEY_RE.sub("sk-ant-***", msg or "")[:500]


def friendly_error(exc: BaseException, model: str = "") -> AIError:
    if isinstance(exc, AIError):
        return exc
    detail = ""
    try:
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            detail = (body.get("error") or {}).get("message") or ""
    except Exception:
        detail = ""
    detail = _scrub(detail or str(exc))
    if isinstance(exc, anthropic.AuthenticationError):
        return AIError(_msg("ai.api.auth"), fatal=True, code=SETUP)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return AIError(_msg("ai.api.permission", detail=detail), fatal=True)
    if isinstance(exc, anthropic.NotFoundError):
        return AIError(_msg("ai.api.not_found", model=model, detail=detail), fatal=True)
    if isinstance(exc, anthropic.RateLimitError):
        return AIError(_msg("ai.api.rate_limit"))
    if isinstance(exc, getattr(anthropic, "OverloadedError", ())) or getattr(exc, "status_code", 0) == 529:
        return AIError(_msg("ai.api.overloaded"))
    if isinstance(exc, anthropic.BadRequestError):
        low = detail.lower()
        if "credit" in low or "balance" in low or "billing" in low:
            return AIError(_msg("ai.api.credit", detail=detail), fatal=True)
        return AIError(_msg("ai.api.bad_request", detail=detail), fatal=True)
    if isinstance(exc, (anthropic.APITimeoutError,)):
        return AIError(_msg("ai.api.timeout"))
    if isinstance(exc, anthropic.APIConnectionError):
        return AIError(_msg("ai.api.connection"))
    if isinstance(exc, anthropic.APIStatusError):
        return AIError(_msg("ai.api.status", status=getattr(exc, "status_code", "?"), detail=detail))
    return AIError(_msg("ai.api.other", detail=detail))


# ---------------------------------------------------------------------------
# 사용량·비용
# ---------------------------------------------------------------------------


def _price_for(model: str, settings: dict) -> Optional[dict]:
    prices = settings.get("prices") or {}
    if model in prices:
        return prices[model]
    for k, v in prices.items():
        if model.startswith(k):
            return v
    return None


def usage_dict(u: Any, model: str, settings: dict) -> dict:
    if u is None:
        return {"input": 0, "output": 0, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0.0}
    inp = int(getattr(u, "input_tokens", 0) or 0)
    out = int(getattr(u, "output_tokens", 0) or 0)
    cw = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
    cr = int(getattr(u, "cache_read_input_tokens", 0) or 0)
    cw1h = 0
    cc = getattr(u, "cache_creation", None)
    if cc is not None:
        cw1h = int(getattr(cc, "ephemeral_1h_input_tokens", 0) or 0)
    cost = 0.0
    p = _price_for(model, settings)
    if p:
        mult = 1.0
        if model.startswith("claude-haiku-5-5") and (inp + cw + cr) > 100_000:
            mult = 5.0  # Haiku 5.5: 10만 토큰 초과 프롬프트는 높은 단가
        pin, pout, pcr = p["input"] * mult, p["output"] * mult, p.get("cacheRead", p["input"] * 0.1) * mult
        cost = (inp * pin + out * pout + (cw - cw1h) * pin * 1.25 + cw1h * pin * 2.0 + cr * pcr) / 1_000_000
    return {"input": inp, "output": out, "cacheWrite": cw, "cacheRead": cr, "costUsd": round(cost, 5)}


def output_config(settings: dict, task: str, schema: Optional[dict] = None) -> Optional[dict]:
    cfg: dict[str, Any] = {}
    effort = (settings.get("effort") or {}).get(task) or ""
    if effort:
        cfg["effort"] = effort
    if schema is not None:
        cfg["format"] = {"type": "json_schema", "schema": schema}
    return cfg or None


def _params(settings: dict, task: str, **kw) -> dict:
    schema = kw.pop("schema", None)
    params = dict(kw)
    params["model"] = settings["models"][task]
    oc = output_config(settings, task, schema)
    if oc:
        params["output_config"] = oc
    return params


def _cc_model(settings: dict, task: str) -> tuple[str, str]:
    return settings["models"].get(task) or "sonnet", (settings.get("effort") or {}).get(task) or ""


# ---------------------------------------------------------------------------
# 모델 목록 / 연결 확인
# ---------------------------------------------------------------------------


async def list_models(settings: Optional[dict] = None) -> list[dict]:
    if settings is not None and engine_of(settings) == "claude_code":
        return [dict(m, lifecycle="active") for m in cc.model_aliases()]
    cl = get_client()
    try:
        page = await cl.models.list(limit=100)
    except Exception as exc:
        raise friendly_error(exc)
    out = []
    for m in page.data:
        out.append(
            {
                "id": m.id,
                "name": getattr(m, "display_name", m.id),
                "lifecycle": getattr(m, "lifecycle", None),
                "createdAt": str(getattr(m, "created_at", "")),
            }
        )
    return out
