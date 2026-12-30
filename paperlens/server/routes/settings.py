"""기본 정보·설정: 상태 확인, AI 연결, API 키, 전체 사용량, 자료 모두 지우기, 윈도우 파일 연결."""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

from fastapi import Request

from ... import __version__, config, demo, i18n, langs, secret_store, winassoc
from ...ai import cc_engine, client, gemini
from ...analysis import analyze
from .. import crops, state
from ..errors import err
from ..router import new_router

router = new_router()


@router.get("/api/health")
async def health():
    return {"ok": True, "app": "PaperLens", "version": __version__, "layout": analyze.layout_status()}


def engine_status(s: dict, refresh: bool = False) -> dict:
    if client.engine_of(s) == "gemini":  # 웹 체험판: 서버의 Gemini API 키
        return {"engine": "gemini", "ready": bool(gemini.api_key())}
    if client.engine_of(s) == "api":
        k = secret_store.key_status()
        return {"engine": "api", "ready": k["configured"], "key": k}
    st = cc_engine.status((s.get("claudeCode") or {}).get("path", ""), refresh=refresh)
    return {
        "engine": "claude_code",
        "ready": bool(st["installed"] and st["subscription"]),
        "claudeCode": st,
        "rateLimit": cc_engine.rate_summary(),
    }


def settings_view(refresh: bool = False) -> dict:
    s = config.load_settings()
    s["feedback"] = {"alias": s["feedback"].get("alias", "")}  # testerId는 비공개 글을 여는 열쇠라 화면에 보내지 않는다
    return {
        "settings": s,
        "outputLang": langs.output_lang(s),  # 'auto'를 푼 지금 출력 언어
        "engineStatus": engine_status(s, refresh),
        "engineDefaults": config.ENGINE_DEFAULTS,
        "key": secret_store.key_status(),
        "dataDir": "" if config.DEMO else str(config.DATA_DIR),  # 체험판: 서버 경로와 전체 자료 크기는 알리지 않는다
        "dataBytes": 0 if config.DEMO else state.storage.data_size(),
        "platform": platform.system(),
        "version": __version__,
        "installed": config.INSTALLED,
        "layout": analyze.layout_status(),  # 새 논문을 분석할 모델(분석 정보 탭의 '최신 모델로 다시 분석')
    }


@router.get("/api/demo")
async def demo_status():
    """웹 체험판의 한도와 쓴 양(화면의 체험판 띠). 내 컴퓨터 앱이면 {"demo": false}"""
    return demo.status(state.storage) if config.DEMO else {"demo": False}


@router.get("/api/settings")
async def get_settings(refresh: bool = False):
    return await asyncio.to_thread(settings_view, refresh)


@router.put("/api/settings")
async def put_settings(body: dict):
    allowed = {k: body[k] for k in ("engine", "claudeCode", "models", "effort", "translation", "prices", "uiLanguage", "outputLanguage", "updateCheck") if k in body}
    config.save_settings(allowed)
    if state.desktop:
        state.desktop.refresh()  # 트레이 글자도 새 화면 언어로
    return await asyncio.to_thread(settings_view, True)


@router.post("/api/engine/test")
async def test_engine():
    """실제로 아주 짧은 요청을 한 번 보내 연결을 확인한다(사용량은 극히 적음)."""
    s = config.load_settings()
    t0 = time.time()
    try:
        if client.engine_of(s) == "api":
            models = await client.list_models()
            return {"ok": True, "detail": i18n.msg("engine.api_ok", n=len(models)), "ms": int((time.time() - t0) * 1000)}
        exe = await asyncio.to_thread(client.ensure_ready, s)
        final = await cc_engine.run_final(exe, s["models"].get("qa") or "sonnet", "low", "Reply with exactly the two letters OK and nothing else.", "ping", timeout=180)
        parts = [i18n.msg("engine.reply", text=final["text"].strip()[:40]), i18n.msg("engine.model", model=final.get("model") or "?")]
        rl = final.get("rateLimit") or {}
        if rl:
            kinds = {k: i18n.msg(f"engine.limit.{k}") for k in ("five_hour", "seven_day", "seven_day_opus")}
            kind = kinds.get(str(rl.get("rateLimitType")), str(rl.get("rateLimitType") or i18n.msg("engine.limit.other")))
            states = {k: i18n.msg(f"engine.state.{k}") for k in ("allowed", "allowed_warning", "rejected")}
            state = states.get(str(rl.get("status")), str(rl.get("status") or "?"))
            parts.append(i18n.msg("engine.subscription", kind=kind, state=state))
            summ = cc_engine.rate_summary() or {}
            for key, label in (("fiveHour", i18n.msg("engine.window.five_hour")), ("sevenDay", i18n.msg("engine.window.seven_day"))):
                u = (summ.get(key) or {}).get("utilization")
                if isinstance(u, (int, float)):
                    parts.append(i18n.msg("engine.used", label=label, pct=round(u * 100)))
        if final.get("keySource") not in (None, "none"):
            parts.append(i18n.msg("engine.auth_source", source=final.get("keySource")))
        return {
            "ok": True,
            "detail": " · ".join(parts),
            "ms": int((time.time() - t0) * 1000),
            "usage": final["usage"],
            "rateLimit": cc_engine.rate_summary(),
        }
    except (client.AIError, cc_engine.CCError) as e:
        return {"ok": False, "detail": str(e), "ms": int((time.time() - t0) * 1000), **({"code": e.code} if e.code else {})}


@router.post("/api/settings/api-key")
async def save_api_key(body: dict):
    key = str(body.get("key") or "")
    try:
        secret_store.save_key(key)
    except secret_store.SecretError as e:
        err(400, str(e))
    finally:
        key = ""  # noqa: F841 - 메모리에서 빨리 버림
    client.reset_client()
    test = await _test_connection()
    return {"key": secret_store.key_status(), "test": test}


@router.delete("/api/settings/api-key")
async def delete_api_key():
    secret_store.delete_key()
    client.reset_client()
    return {"key": secret_store.key_status()}


async def _test_connection() -> dict:
    try:
        models = await client.list_models()
        return {"ok": True, "models": models}
    except client.AIError as e:
        return {"ok": False, "error": str(e)}


@router.get("/api/models")
async def models():
    s = config.load_settings()
    if client.engine_of(s) == "claude_code":
        return {"models": await client.list_models(s), "error": None}
    key, _ = secret_store.get_key()
    if not key:
        return {"models": [], "error": i18n.msg("settings.no_api_key")}
    t = await _test_connection()
    return {"models": t.get("models", []), "error": t.get("error")}


@router.get("/api/usage")
async def usage_all():
    return state.storage.usage_summary()


@router.delete("/api/data")
async def delete_all_data(includeKey: bool = False, includeSettings: bool = False):
    await state.jobs.stop(None)  # 도는 작업이 연 PDF를 놓고, 지운 뒤에 다시 저장하지 않게
    crops._docs.drop_all()
    state.storage.delete_all()
    cc_engine.delete_prompts()
    if includeKey:
        secret_store.delete_key()
        client.reset_client()
    if includeSettings and config.SETTINGS_PATH.exists():
        config.SETTINGS_PATH.unlink()
    return await asyncio.to_thread(settings_view)


# ---------------------------------------------------------------------------
# 파일 탐색기에서 PDF를 PaperLens로 열기(윈도우)
# ---------------------------------------------------------------------------


@router.get("/api/system/pdf-open")
async def pdf_open_status():
    try:
        return winassoc.status()
    except OSError as e:
        return {"supported": winassoc.SUPPORTED, "error": i18n.msg("system.registry_read_failed", error=e)}


@router.post("/api/system/pdf-open")
async def pdf_open_action(body: dict):
    action = str(body.get("action") or "")
    try:
        if action == "install":
            return winassoc.install()
        if action == "uninstall":
            return winassoc.uninstall()
        if action == "defaults":
            winassoc.open_default_apps()
            return winassoc.status()
    except RuntimeError as e:
        err(400, str(e))
    except OSError as e:
        err(500, i18n.msg("system.registry_write_failed", error=e))
    err(400, i18n.msg("system.unknown_action"))


# ---------------------------------------------------------------------------
# 설치판: 끄기, Claude Code 설치·로그인 창
# ---------------------------------------------------------------------------


def _this_pc_only(request: Request) -> None:
    """휴대폰(Tailscale)에서 온 요청은 거절한다. tailscale serve는 X-Forwarded-For를 붙이므로 Host를 이 PC 주소로 꾸며도 걸린다"""
    from ..main import allowed_hosts  # main이 이 파일을 불러오므로 여기서 부른다

    if request.headers.get("host", "") not in allowed_hosts() or "x-forwarded-for" in request.headers:
        err(403, i18n.msg("system.this_pc_only"))


@router.post("/api/system/quit")
async def quit_app(request: Request):
    """끄기를 시작하고 프로세스 번호를 돌려준다(desktop.py --quit이 그 프로세스가 끝날 때까지 기다린다)"""
    if not state.desktop:
        err(404, i18n.msg("system.installed_only"))
    _this_pc_only(request)
    if state.jobs.busy():
        err(409, i18n.msg("system.busy"))
    state.desktop.quit()
    return {"ok": True, "pid": os.getpid()}


@router.post("/api/system/claude-setup")
async def claude_setup_window(request: Request):
    if not config.INSTALLED:
        err(404, i18n.msg("system.installed_only"))
    _this_pc_only(request)
    # 명령은 고정이다. 요청에서 받은 값을 넣지 않는다
    subprocess.Popen([str(Path(sys.executable).with_name("python.exe")), "-m", "paperlens.claude_setup"], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    return {"ok": True}
