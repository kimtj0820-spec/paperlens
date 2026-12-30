"""요약(근거 인용). _cc_run_summary는 구독 길(체험판의 Gemini도).

- API 키 방식은 논문 전체를 '사용자 정의 문서(custom content)'로 보내고 인용(citations)을 켜서,
  답변의 근거가 어느 문단(=원문 위치)인지 받아 온다. 문서 블록은 프롬프트 캐시로 재사용한다(질문도 같다).
"""

from __future__ import annotations

import asyncio

from .. import config, langs
from ..i18n import msg as _msg
from . import api_stream, client, prompts, texts


def _no_text() -> str:
    return _msg("summary.no_text" if config.DEMO else "summary.no_text_vision")  # 체험판에는 Vision 모드가 없다


async def run_summary(job, storage, paper: dict, structure: dict, settings: dict) -> dict:
    if client.engine_of(settings) != "api":
        return await _cc_run_summary(job, storage, paper, structure, settings)
    pid = paper["id"]
    docsegs = texts.doc_segments(structure, include_refs=False)
    if not docsegs:
        raise client.AIError(_no_text())
    title = structure.get("title") or paper.get("title") or ""
    lang = langs.output_lang(settings)
    params = client._params(
        settings,
        "summary",
        max_tokens=24000,
        system=prompts.get("SUMMARY_SYSTEM", lang),
        messages=[
            {
                "role": "user",
                "content": [
                    texts.document_block(title, docsegs, ttl="5m"),
                    {"type": "text", "text": texts._tag(lang, "summarize")},
                ],
            }
        ],
    )
    builder = api_stream.AnswerBuilder(docsegs)
    job.progress(0, 1, _msg("summary.reading"))
    usage = None
    stop = None
    chars = 0
    async for ev in api_stream.stream_message(params, builder, settings):
        if ev["type"] == "status" and ev["status"] == "thinking":
            job.message = _msg("summary.thinking")
        elif ev["type"] in ("text", "cite"):
            chars += len(ev.get("text", ""))
            job.message = _msg("summary.writing_n", n=chars)
            job.partial = {"markdown": builder.markdown(), "citations": builder.citations}
        elif ev["type"] == "_final":
            usage, stop = ev["usage"], ev["stop"]
    if usage:
        job.add_usage(usage)
        storage.log_usage(pid, "summary", params["model"], usage, usage["costUsd"])
    content = {
        "markdown": builder.markdown(),
        "citations": builder.citations,
        "stopReason": stop,
        "promptVersion": prompts.PROMPT_VERSION,
        "usage": usage,
    }
    if not texts.strip_seg_markers(content["markdown"]).strip():  # 있던 요약을 빈 글(근거 표시뿐인 것도)로 덮지 않는다
        raise client.AIError(_msg("ai.empty"))
    if stop == "max_tokens":
        content["markdown"] += "\n\n> " + _msg("summary.truncated")
    storage.save_summary(pid, params["model"], content, lang)
    job.partial = None
    job.progress(1, 1, _msg("summary.done"))
    return {"ok": True}


async def _cc_run_summary(job, storage, paper: dict, structure: dict, settings: dict) -> dict:
    pid = paper["id"]
    exe = await asyncio.to_thread(client.ensure_ready, settings)
    paper_text, ids = texts.paper_with_ids(structure, include_refs=False)
    if not ids:
        raise client.AIError(_no_text())
    model, effort = client._cc_model(settings, "summary")
    lang = langs.output_lang(settings)
    system = prompts.get("SUMMARY_CC_SYSTEM", lang) + "\n\n" + prompts.SUMMARY_CITE_RULES + "\n\n" + paper_text
    job.progress(0, 1, _msg("summary.reading"))
    acc: list[str] = []
    final = None
    try:
        async for ev in client._llm().stream(exe, model, effort, system, texts._tag(lang, "summarize"), tag=pid):
            if ev["type"] == "status":
                job.message = _msg("summary.thinking") if ev["status"] == "thinking" else (_msg("summary.retrying") if ev["status"] == "retry" else _msg("summary.writing"))
            elif ev["type"] == "text":
                acc.append(ev["text"])
                n = sum(len(x) for x in acc)
                job.message = _msg("summary.writing_n", n=n)
                job.partial = {"markdown": "".join(acc), "citations": []}
            elif ev["type"] == "_final":
                final = ev
    except Exception as e:
        raise client._cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        job.add_usage(usage)
        storage.log_usage(pid, "summary", model, usage, usage.get("costUsd", 0.0))  # 구독은 늘 0
    md = texts.normalize_markers((final or {}).get("text") or "".join(acc), ids)
    if not texts.strip_seg_markers(md).strip():
        raise client.AIError(_msg("ai.empty"))
    content = {"markdown": md, "citations": [], "stopReason": (final or {}).get("stop"), "promptVersion": prompts.PROMPT_VERSION, "usage": usage, "engine": client.engine_of(settings)}
    storage.save_summary(pid, (final or {}).get("model") or model, content, lang)
    job.partial = None
    job.progress(1, 1, _msg("summary.done"))
    return {"ok": True}
