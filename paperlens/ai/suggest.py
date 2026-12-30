"""서재용: 폴더 제안, 핵심 방법 이름·키워드·저자. 늘 Claude 구독(Claude Code)으로 부른다."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Optional

from .. import langs
from ..i18n import msg as _msg
from . import cc_engine as cc
from . import client, prompts

FOLDER_MODEL = "haiku"  # 폴더 고르기는 쉬운 일이라 가장 빠른 모델로(몇 초 안에 답이 오도록)


def _as_int(v: Any) -> Optional[int]:
    if isinstance(v, str) and v.strip().isdigit():
        return int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _folder_answer(got: dict, valid: set) -> dict:
    """AI 답 하나 → {"folder": 있는 폴더 번호 또는 None, "reason": 짧은 이유}. 없는 폴더를 지어내면 None"""
    fid = _as_int(got.get("folder"))
    return {"folder": fid if fid in valid else None, "reason": str(got.get("reason") or "").strip()[:300]}


async def _folder_call(system: str, user_text: str, settings: dict, timeout: float) -> tuple[Optional[dict], dict, str]:
    try:
        exe = await asyncio.to_thread(cc.require_ready, (settings.get("claudeCode") or {}).get("path", ""))
        text, usage, model = await cc.run(exe, FOLDER_MODEL, "", system, user_text, timeout=timeout)
    except Exception as e:
        raise client._cc_err(e)
    return cc._parse_json_obj(text), usage, model or FOLDER_MODEL


async def suggest_folder(storage, pid: str, user_text: str, valid: set, settings: dict) -> dict:
    """서재 폴더 제안: 있는 폴더 중 하나(또는 맞는 폴더 없음)와 짧은 이유. Claude 구독(Claude Code)으로만 부른다."""
    got, usage, model = await _folder_call(prompts.get("FOLDER_SYSTEM", langs.output_lang(settings)), user_text, settings, 120)
    if usage:
        storage.log_usage(pid, "folder", model, usage, 0.0)
    if not got:
        raise client.AIError(_msg("folder.suggest_unreadable"))
    return _folder_answer(got, valid)


async def suggest_folders(storage, user_text: str, n: int, valid: set, settings: dict) -> dict[int, dict]:
    """논문 n편의 폴더 제안을 한 번에: {논문 차례 번호(1부터): {"folder", "reason"}}. 답이 빠진 논문은 들어 있지 않다."""
    got, usage, model = await _folder_call(prompts.get("FOLDERS_SYSTEM", langs.output_lang(settings)), user_text, settings, 300)
    if usage:
        storage.log_usage("", "folder", model, usage, 0.0)  # 여러 논문을 한 번에 물었으므로 논문 하나에 붙이지 않는다
    items = (got or {}).get("suggestions")
    if not isinstance(items, list):
        raise client.AIError(_msg("folder.suggest_unreadable"))
    out: dict[int, dict] = {}
    for it in items:
        k = _as_int(it.get("paper")) if isinstance(it, dict) else None
        if k is not None and 1 <= k <= n and k not in out:
            out[k] = _folder_answer(it, valid)
    return out


def _short_name(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip(" \"'“”.")[:60]  # 따옴표·마침표를 붙여 오기도 한다


async def name_methods(storage, user_text: str, n: int, settings: dict) -> dict[int, dict]:
    """논문 n편의 핵심 방법 이름과 중요한 키워드 한두 개, 저자·출판 연도를 한 번에(폴더 제안과 같은 가장 빠른 모델):
    {논문 차례 번호(1부터): {"method": 이름(뚜렷하지 않으면 ""), "keywords": [0~2개, 방법 이름과 겹치지 않게], "authors": "이름, 이름"(못 찾으면 ""), "year": "2021"(못 찾으면 "")}}"""
    got, usage, model = await _folder_call(prompts.get("METHODS_SYSTEM", langs.output_lang(settings)), user_text, settings, 300)
    if usage:
        storage.log_usage("", "method", model, usage, 0.0)
    items = (got or {}).get("methods")
    if not isinstance(items, list):
        raise client.AIError(_msg("methods.unreadable"))
    out: dict[int, dict] = {}
    for it in items:
        k = _as_int(it.get("paper")) if isinstance(it, dict) else None
        if k is not None and 1 <= k <= n and k not in out:
            method = _short_name(it.get("method"))
            picks: list[str] = []
            for w in map(_short_name, it.get("keywords") if isinstance(it.get("keywords"), list) else []):
                if w and w.lower() not in [x.lower() for x in [method, *picks]]:
                    picks.append(w)
            authors = re.sub(r"\s+", " ", str(it.get("authors") or "")).strip(" ,;")[:300]
            year = re.fullmatch(r"(19|20)\d\d", str(it.get("year") or "").strip())
            out[k] = {"method": method, "keywords": picks[:2], "authors": authors, "year": year.group(0) if year else ""}
    return out
