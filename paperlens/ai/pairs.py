"""형광펜 짝 찾기: 원문에 칠한 글과 번역에 칠한 글에서 서로 뜻이 같은 부분을 고르게 한다."""

from __future__ import annotations

import asyncio

from .. import langs
from . import cc_engine as cc
from . import client, prompts

PAIR_MODELS = {"claude_code": "sonnet", "api": "claude-sonnet-5-5"}  # 밑줄 짝 찾기는 Sonnet, 구독은 effort low(예전엔 Haiku. 폴더 제안 등 다른 쉬운 일은 그대로 Haiku)
# 원문으로 보면 쪽마다 번역 글에 칠한 표시들이 한꺼번에 물을 수 있어, 한 번에 둘까지만(Claude 앱을 여러 개 띄우지 않게)
_PAIR_SEM = asyncio.Semaphore(2)


async def _pair_call(storage, pid: str, system: str, user: str, settings: dict) -> str:
    model = PAIR_MODELS[client.engine_of(settings)]
    async with _PAIR_SEM:
        if client.engine_of(settings) == "claude_code":
            exe = await asyncio.to_thread(client.ensure_ready, settings)
            try:
                # 문단 하나에서 맞는 조각을 고르는 일이라 effort low로 충분(기본 effort면 밑줄이 옮겨 가는 데 오래 걸린다)
                text, usage, used = await cc.run(exe, model, "low", system, user, timeout=120, tag=pid)
            except Exception as e:
                raise client._cc_err(e)
            model, cost = used or model, 0.0
        else:
            try:
                resp = await client.get_client().messages.create(model=model, max_tokens=1000, system=system, messages=[{"role": "user", "content": user}])
            except Exception as exc:
                raise client.friendly_error(exc, model)
            usage = client.usage_dict(resp.usage, model, settings)
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            cost = usage["costUsd"]
    if usage:
        storage.log_usage(pid, "pair", model, usage, cost)
    return (text or "").strip().strip("\"'“”")


async def find_ko_pair(storage, pid: str, en: str, ko: str, excerpt: str, settings: dict) -> str:
    """원문 문단(en)에서 사용자가 고른 글(excerpt, 문단 밖까지 걸칠 수 있다)과 뜻이 같은 번역(ko)의 부분을 그대로 옮겨 적게 한다.
    겹쳐 보기에서 그 문단을 번역으로 덮으면 원문에 칠한 형광펜·밑줄과 '쉽게 설명'·질문·메모의 밑줄을 그 한글로 옮긴다. 못 찾으면 ''(부른 쪽이 번역에 정말 있는지 본다)"""
    return await _pair_call(storage, pid, prompts.get("KO_PAIR_SYSTEM", langs.output_lang(settings)), f"EN:\n{en}\n\nKO:\n{ko}\n\nEXCERPT:\n{excerpt[:4000]}", settings)


async def find_en_pair(storage, pid: str, en: str, ko: str, excerpt: str, settings: dict) -> str:
    """번역 문단(ko)에서 사용자가 고른 글(excerpt)과 뜻이 같은 원문(en: PDF에서 읽은 그 문단 글)의 부분을 그대로 옮겨 적게 한다.
    번역 글에 칠한 표시를 원문으로 볼 때 그 영어에 칠한다. 못 찾으면 ''(부른 쪽이 PDF 글에 정말 있는지 본다)"""
    return await _pair_call(storage, pid, prompts.get("EN_PAIR_SYSTEM", langs.output_lang(settings)), f"KO:\n{ko}\n\nEN:\n{en}\n\nEXCERPT:\n{excerpt[:4000]}", settings)
