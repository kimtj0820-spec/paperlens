"""여러 논문 대화(서재의 '여러 논문 대화' 탭). 늘 Claude 구독(Claude Code)으로 부른다."""

from __future__ import annotations

import asyncio
import re
from typing import AsyncIterator

from .. import langs
from ..i18n import msg as _msg
from . import cc_engine as cc
from . import client, prompts, texts

_MULTI_MARK_RE = re.compile(r"\[\[\s*((?:P\s*\d+\s*:\s*)?s\d+(?:\s*[,，、;]\s*(?:P\s*\d+\s*:\s*)?s\d+)*)\s*\]\]")
_MULTI_SINGLE_RE = re.compile(r"(?<!\[)\[\s*(P\s*\d+\s*:\s*s\d+(?:\s*[,，、;]\s*(?:P\s*\d+\s*:\s*)?s\d+)*)\s*\](?!\])")
_MULTI_ITEM_RE = re.compile(r"(?:P\s*(\d+)\s*:\s*)?(s\d+)")


def normalize_multi_markers(text: str, valid: dict[int, set]) -> str:
    """[[P2:s12,s15]] 근거 표시에서 대화에 없는 논문·문단 번호는 지우고 형식을 통일한다.
    [[P1:s3,P2:s4]]는 논문마다 [[P1:s3]][[P2:s4]]로 나누고, 논문 번호가 없는 [[s3]]은 논문이 하나뿐일 때만 살린다."""
    only = next(iter(valid)) if len(valid) == 1 else None

    def rep(m):
        groups: dict[int, list[str]] = {}
        cur = only
        for num, sid in _MULTI_ITEM_RE.findall(m.group(1)):
            if num:
                cur = int(num)
            if cur in valid and sid in valid[cur] and sid not in groups.setdefault(cur, []):
                groups[cur].append(sid)
        return "".join(f"[[P{n}:{','.join(ids[:4])}]]" for n, ids in groups.items() if ids)

    text = _MULTI_MARK_RE.sub(rep, text or "")
    return _MULTI_SINGLE_RE.sub(rep, text)


def strip_multi_markers(md: str) -> str:
    return _MULTI_MARK_RE.sub("", md or "")


def multi_history_text(messages: list[dict], max_pairs: int = 4, lang: str = "ko") -> str:
    """여러 논문 대화의 최근 주고받음(참고용)"""
    pairs, pending = [], None
    for m in messages:
        if m["role"] == "user":
            pending = m
        elif pending is not None:
            if not m["payload"].get("error"):
                pairs.append((pending, m))
            pending = None
    if not pairs:
        return ""
    user, asst = texts._tag(lang, "user"), texts._tag(lang, "assistant")
    chunks = [f"{user}: {u['content'].strip()[:1500]}\n{asst}: {strip_multi_markers(a['content'])[:1500]}" for u, a in pairs[-max_pairs:]]
    return texts._tag(lang, "history") + "\n" + "\n\n".join(chunks)


def multi_model(settings: dict) -> tuple[str, str]:
    """질문과 같은 모델·effort. API 키 방식으로 설정해 둔 사람도 이 기능은 구독으로 부르므로 Claude Code 기본값을 쓴다"""
    if client.engine_of(settings) == "claude_code":
        return client._cc_model(settings, "qa")
    from ..config import ENGINE_DEFAULTS

    d = ENGINE_DEFAULTS["claude_code"]
    return d["models"]["qa"], d["effort"]["qa"]


async def stream_multi_ask(storage, papers_text: str, valid: dict[int, set], user_text: str, settings: dict, tag: str) -> AsyncIterator[dict]:
    """여러 논문을 근거로 답한다. 이벤트: status / text / notice / _final(markdown: 근거 표시를 고친 답)"""
    exe = await asyncio.to_thread(client.ensure_subscription, settings)
    model, effort = multi_model(settings)
    system = prompts.get("MULTI_QA_CC_SYSTEM", langs.output_lang(settings)) + "\n\n" + prompts.MULTI_CITE_RULES + "\n\n" + papers_text
    final = None
    try:
        async for ev in cc.stream(exe, model, effort, system, user_text, tag=tag):
            if ev["type"] == "_final":
                final = ev
                break
            if ev["type"] == "text":
                yield {"type": "text", "text": ev["text"]}
            elif ev["type"] in ("status", "notice"):
                yield ev
    except Exception as e:
        raise client._cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage("", "chat", (final or {}).get("model") or model, usage, 0.0)  # 여러 논문에 걸친 질문이라 논문 하나에 붙이지 않는다
    md = normalize_multi_markers((final or {}).get("text") or "", valid)
    if md.strip() and (final or {}).get("stop") == "max_tokens":
        md += "\n\n> " + _msg("ask.truncated")
    yield {"type": "_final", "usage": usage, "stop": (final or {}).get("stop"), "markdown": md, "model": (final or {}).get("model") or model}
