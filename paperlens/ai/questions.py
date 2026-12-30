"""선택 영역 질문(스트리밍): 쉽게 설명, 질문하기, 영역 질문, 이어지는 대화, 고른 글 번역, 그림 속 수식 읽기. _cc_로 시작하는 것은 구독 길(체험판의 Gemini도)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
from typing import Any, AsyncIterator, Optional

from .. import langs
from ..i18n import msg as _msg
from . import api_stream, client, prompts, texts, translation


def selection_context(structure: dict, seg_ids: list[str], radius: int = 1, tex: Optional[dict] = None) -> tuple[str, list[str], str]:
    """선택된 세그먼트와 앞뒤 문단, 소속 절 제목을 모은다. tex: 문단별 □ 수식 풀이(tex_by_segment)"""
    segs = structure.get("segments", [])
    idx = {s["id"]: i for i, s in enumerate(segs)}
    picked = sorted({idx[s] for s in seg_ids if s in idx})
    if not picked:
        return "", [], ""
    lo = max(0, picked[0] - radius)
    hi = min(len(segs), picked[-1] + radius + 1)
    ctx_ids, parts = [], []
    for s in segs[lo:hi]:
        if s["kind"] in ("figure",):
            continue
        ctx_ids.append(s["id"])
        parts.append(f"[{s['kind']} p.{s['page']}] {texts.rich_to_llm(s['text'], (tex or {}).get(s['id']))[:3000]}")
    heading = ""
    for s in reversed(segs[: picked[0] + 1]):
        if s["kind"] == "heading":
            heading = s["plain"].strip()
            break
    return "\n\n".join(parts), ctx_ids, heading


_OCR_LINE_RE = re.compile(r"^\s*(\d+)\s*[\t:.)]\s*(.*?)\s*$")


def _parse_ocr_lines(text: str, n: int) -> list[Optional[str]]:
    """그림마다 LaTeX. 못 읽는다고 답한 것('?', 너무 긺)은 "", 답에 없거나 번호 뒤가 빈 그림은 None"""
    out: list[Optional[str]] = [None] * n
    for line in (text or "").splitlines():
        m = _OCR_LINE_RE.match(line)
        if not m:
            continue
        k = int(m.group(1)) - 1
        tex = m.group(2).strip().strip("`").strip()
        if tex.startswith("$") and tex.endswith("$"):
            tex = tex.strip("$").strip()
        if tex and 0 <= k < n:
            out[k] = tex if tex != "?" and len(tex) <= 400 else ""
    return out


async def recognize_math_latex(images_png: list[bytes], hints: list[str], settings: dict, pid: str = "") -> tuple[list[Optional[str]], Optional[dict], str]:
    """원문에서 잘라 낸 수식 그림들을 LaTeX로 읽는다. (_parse_ocr_lines의 목록, 사용량, 모델)"""
    n = len(images_png)
    if not n:
        return [], None, ""
    b64s = [base64.b64encode(b).decode("ascii") for b in images_png]
    user = (
        f"수식 그림 {n}개가 순서대로 붙어 있습니다. 그림마다 LaTeX 한 줄씩 적어 주세요.\n"
        "PDF에서 뽑은 글자(참고용, □는 글자 정보가 없는 기호):\n" + "\n".join(f"{i + 1}. {h}" for i, h in enumerate(hints))
    )
    if client.engine_of(settings) != "api":
        exe = await asyncio.to_thread(client.ensure_ready, settings)
        model, _effort = client._cc_model(settings, "qa")
        try:
            text, usage, used = await client._llm().run(exe, model, "low", prompts.MATH_OCR_SYSTEM, user, b64s, timeout=240, tag=pid)
        except Exception as e:
            raise client._cc_err(e)
        return _parse_ocr_lines(text, n), usage, used or model
    content: list = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b}} for b in b64s]
    content.append({"type": "text", "text": user})
    model = settings["models"]["qa"]
    params = {"model": model, "max_tokens": 2000, "system": prompts.MATH_OCR_SYSTEM, "messages": [{"role": "user", "content": content}]}
    try:
        resp = await client.get_client().messages.create(**params)
    except Exception as exc:
        raise client.friendly_error(exc, model)
    usage = client.usage_dict(resp.usage, model, settings)
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    return _parse_ocr_lines(text, n), usage, model


def cache_key(*parts: Any) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _lang_key(lang: str) -> tuple:
    """캐시 열쇠에 더할 언어: 한국어는 아무것도 더하지 않는다(예전 캐시를 그대로 쓰게)"""
    return () if lang == "ko" else ("lang", lang)


def _reusable(action: str, req: dict) -> bool:
    """저장해 둔 답을 쓰고 새 답을 저장해도 되나: '쉽게 설명'(고른 글, 질문 없는 영역)만. 질문의 답은 앞 대화와 인용한 답에 따라 달라진다"""
    asked = action == "region" and (req.get("question") or "").strip()
    follows = _history_ids(req) or (req.get("answerQuote") or {}).get("text")
    return action in ("explain", "region") and not (asked or follows or req.get("noCache"))


def answer_quote_block(req: dict, lang: str = "ko") -> str:
    """AI 답에서 고른 글을 인용해 다시 물을 때(server가 다듬은 req["answerQuote"]): 그 글과, 알면 어떤 질문의 답이었는지"""
    aq = req.get("answerQuote") or {}
    if not aq.get("text"):
        return ""
    head = texts._tag(lang, "quoted") + (texts._tag(lang, "quoted_from", asked=aq["asked"]) if aq.get("asked") else "")
    return f"{head}\n\"\"\"\n{aq['text']}\n\"\"\""


def build_user_turn(action: str, req: dict, ctx_text: str, heading: str, image_b64: Optional[str], lang: str = "ko") -> tuple[list, str]:
    """(API content 블록, 기록용 텍스트)"""
    sel = (req.get("selection") or {}).get("text", "").strip()
    page = (req.get("selection") or {}).get("page") or (req.get("region") or {}).get("page")
    q = (req.get("question") or "").strip()
    lines = []
    if heading:
        lines.append(f"{texts._tag(lang, 'section')} {heading}")
    if sel:
        lines.append(f"{texts._tag(lang, 'selected', page=page)}\n\"\"\"\n{sel[:6000]}\n\"\"\"")
    note = texts.math_tex_note(req, lang)
    if note:
        lines.append(note)
    if image_b64:
        lines.append(texts._tag(lang, "image", page=page))
    if ctx_text:
        lines.append(f"{texts._tag(lang, 'context')}\n{ctx_text}")
    aq = answer_quote_block(req, lang)
    if aq:
        lines.append(aq)
    if action == "explain":
        lines.append(f"{texts._tag(lang, 'request')} {prompts.get('EXPLAIN_INSTRUCTION', lang)}")
    elif action == "region":
        lines.append(f"{texts._tag(lang, 'request')} {q or prompts.get('REGION_DEFAULT_INSTRUCTION', lang)}")
    else:
        lines.append(f"{texts._tag(lang, 'question')} {q}")
    text = "\n\n".join(lines)
    content: list = []
    if image_b64:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image_b64}})
    content.append({"type": "text", "text": text})
    return content, text


async def stream_ask(
    storage,
    paper: dict,
    structure: dict,
    settings: dict,
    req: dict,
    image_png: Optional[bytes] = None,
) -> AsyncIterator[dict]:
    """선택 영역 '쉽게 설명' / '질문하기' / 영역 질문 / 이어지는 대화."""
    if client.engine_of(settings) != "api":
        async for ev in _cc_stream_ask(storage, paper, structure, settings, req, image_png):
            yield ev
        return
    action = req.get("action") or "ask"
    pid = paper["id"]
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=texts.tex_by_segment(req))
    image_b64 = base64.b64encode(image_png).decode("ascii") if image_png else None
    lang = langs.output_lang(settings)
    content, llm_text = build_user_turn(action, req, ctx_text, heading, image_b64, lang)

    docsegs = texts.doc_segments(structure, include_refs=True)
    title = structure.get("title") or paper.get("title") or ""
    model = settings["models"]["qa"]

    ck = None
    if _reusable(action, req):
        region = req.get("region") or {}
        ck = cache_key(
            "qa", action, model, settings["effort"].get("qa"), prompts.PROMPT_VERSION, pid,
            (req.get("selection") or {}).get("text", ""), ctx_ids, region.get("page"), region.get("bbox"), req.get("question") or "",
            req.get("mathTex") or [], *_lang_key(lang),
        )
        cached = storage.cache_get(ck)
        if cached:
            yield {"type": "cached"}
            yield {"type": "text", "text": texts.strip_cite_markers(cached["markdown"]), "block": 0}
            yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": cached["citations"], "llmText": llm_text}
            return

    # 대화 기록(최근 6번 주고받음. 질문 카드에서 이어 물으면 그 카드의 질문들만)
    history = []
    if req.get("withHistory", True):
        only = _history_ids(req)
        msgs = storage.get_messages(pid, limit=500 if only is not None else 24)
        pairs = []
        pending_user = None
        for m in msgs:
            if m["action"] == "translate":
                continue
            if m["role"] == "user":
                pending_user = m if only is None or m["id"] in only else None
            elif m["role"] == "assistant" and pending_user is not None:
                pairs.append((pending_user, m))
                pending_user = None
        for u_msg, a_msg in pairs[-6:]:
            u_text = u_msg["payload"].get("llmText") or u_msg["content"]
            a_text = texts.strip_cite_markers(a_msg["content"]) or texts._tag(lang, "no_answer")
            history.append({"role": "user", "content": u_text})
            history.append({"role": "assistant", "content": a_text})

    messages: list = []
    if docsegs:
        messages.append(
            {
                "role": "user",
                "content": [
                    texts.document_block(title, docsegs, ttl="1h"),
                    {"type": "text", "text": "위 문서는 내가 지금 읽고 있는 논문 전체입니다. 이어지는 질문에 답할 때 근거로 사용해 주세요."},
                ],
            }
        )
        messages.append({"role": "assistant", "content": "네, 논문 전체를 확인했습니다. 질문해 주세요."})
    messages.extend(history)
    messages.append({"role": "user", "content": content})

    params = client._params(settings, "qa", max_tokens=12000, system=prompts.get("QA_SYSTEM", lang), messages=messages)
    builder = api_stream.AnswerBuilder(docsegs)
    yield {"type": "_builder", "builder": builder}  # 도중에 끊겨도 ask.py가 받은 글과 근거를 남길 수 있게
    final = None
    async for ev in api_stream.stream_message(params, builder, settings):
        if ev["type"] == "_final":
            final = ev
            break
        yield ev
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "qa", model, usage, usage["costUsd"])
    md = builder.markdown()
    if texts.strip_cite_markers(md).strip() and final and final.get("stop") == "max_tokens":  # 글이 하나도 없으면 빈 답(ask.py가 오류로 알린다)
        md += "\n\n> " + _msg("ask.truncated")
    if ck and md.strip():
        storage.cache_put(ck, pid, {"markdown": md, "citations": builder.citations})
    yield {"type": "_final", "usage": usage, "stop": final.get("stop") if final else None, "markdown": md, "citations": builder.citations, "llmText": llm_text}


def _seltr_user(req: dict, sel: str, heading: str, ctx_text: str, terms: Optional[dict] = None, lang: str = "ko") -> str:
    """선택 부분 번역에 보내는 글. 두 연결 방식이 같은 글을 보낸다. terms: 논문의 내부 용어 목록(문단 번역과 같은 말을 쓰게, 선택한 글에 나오는 것만)"""
    user = ""
    if heading:
        user += f"{texts._tag(lang, 'section')} {heading}\n\n"
    used = translation.terms_for([{"text": sel}], terms)
    if used:
        user += texts._tag(lang, "terms") + "\n" + "\n".join(f"{en} => {ko}" for en, ko in used.items()) + "\n\n"
    if ctx_text:
        user += f"{texts._tag(lang, 'ctx_no_tr')}\n{ctx_text}\n\n"
    user += f"{texts._tag(lang, 'to_translate')}\n{sel[:6000]}"
    note = texts.math_tex_note(req, lang)
    if note:
        user += "\n\n" + note + "\n" + texts._tag(lang, "use_latex")
    return user


async def stream_selection_translate(storage, paper: dict, structure: dict, settings: dict, req: dict) -> AsyncIterator[dict]:
    if client.engine_of(settings) != "api":
        async for ev in _cc_stream_selection_translate(storage, paper, structure, settings, req):
            yield ev
        return
    pid = paper["id"]
    sel = (req.get("selection") or {}).get("text", "").strip()
    if not sel:
        raise client.AIError(_msg("ask.select_to_translate"))
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=texts.tex_by_segment(req))
    model = settings["models"]["translate"]
    lang = langs.output_lang(settings)
    terms = storage.paper_terms(pid, lang)
    ck = cache_key("seltr", model, settings["effort"].get("translate"), prompts.PROMPT_VERSION, pid, sel, ctx_ids, req.get("mathTex") or [], translation.terms_hash(terms), *_lang_key(lang))
    cached = storage.cache_get(ck)
    if cached:
        yield {"type": "cached"}
        yield {"type": "text", "text": cached["markdown"], "block": 0}
        yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": [], "llmText": sel}
        return
    system, user = prompts.get("SELECTION_TRANSLATE_SYSTEM", lang), _seltr_user(req, sel, heading, ctx_text, terms, lang)
    params = client._params(settings, "translate", max_tokens=6000, system=system, messages=[{"role": "user", "content": user}])
    builder = api_stream.AnswerBuilder([])
    final = None
    async for ev in api_stream.stream_message(params, builder, settings):
        if ev["type"] == "_final":
            final = ev
            break
        yield ev
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "translate", model, usage, usage["costUsd"])
    md = builder.markdown()
    if md.strip():
        storage.cache_put(ck, pid, {"markdown": md, "citations": []})
    yield {"type": "_final", "usage": usage, "stop": final.get("stop") if final else None, "markdown": md, "citations": [], "llmText": sel}


def _history_ids(req: dict) -> Optional[set]:
    """원문 위 질문 카드에서 이어 물을 때: 앞 대화로 넘길 질문(사용자 말) 번호들. 없으면 None(그 논문의 최근 대화)"""
    ids = req.get("historyIds")
    if not isinstance(ids, list):
        return None
    return {i for i in ids if isinstance(i, int)}


def _cc_history_text(storage, pid: str, max_pairs: int = 4, only: Optional[set] = None, lang: str = "ko") -> str:
    """앞 대화(참고용). only가 있으면 그 질문들과 그 답만(질문 카드의 대화), 없으면 그 논문의 최근 대화"""
    msgs = storage.get_messages(pid, limit=500 if only is not None else 24)
    pairs, pending = [], None
    for m in msgs:
        if m["action"] == "translate":
            continue
        if m["role"] == "user":
            pending = m if only is None or m["id"] in only else None
        elif m["role"] == "assistant" and pending is not None:
            if not m["payload"].get("error"):
                pairs.append((pending, m))
            pending = None
    if not pairs:
        return ""
    chunks = []
    for u, a in pairs[-max_pairs:]:
        q = (u["payload"].get("question") or "").strip()
        sel = ((u["payload"].get("selection") or {}).get("text") or "").strip()
        user, asst = texts._tag(lang, "user"), texts._tag(lang, "assistant")
        head = f"{user}: {q}" if q else f"{user}: " + texts._tag(lang, "about_sel", sel=sel[:200], action=u["action"])
        quoted = ((u["payload"].get("answerQuote") or {}).get("text") or "").strip()
        if quoted:
            head = f"{user}: " + texts._tag(lang, "quoting", quoted=quoted[:200]) + f" {q}"
        ans = texts.strip_seg_markers(a["content"])[:1500]
        chunks.append(f"{head}\n{asst}: {ans}")
    return texts._tag(lang, "history") + "\n" + "\n\n".join(chunks)


async def _cc_stream_ask(storage, paper: dict, structure: dict, settings: dict, req: dict, image_png: Optional[bytes]) -> AsyncIterator[dict]:
    action = req.get("action") or "ask"
    pid = paper["id"]
    exe = await asyncio.to_thread(client.ensure_ready, settings)
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=texts.tex_by_segment(req))
    image_b64 = base64.b64encode(image_png).decode("ascii") if image_png else None
    lang = langs.output_lang(settings)
    _content, llm_text = build_user_turn(action, req, ctx_text, heading, image_b64, lang)
    model, effort = client._cc_model(settings, "qa")

    ck = None
    if _reusable(action, req):
        region = req.get("region") or {}
        ck = cache_key(
            "cc-qa", action, model, effort, prompts.PROMPT_VERSION, pid,
            (req.get("selection") or {}).get("text", ""), ctx_ids, region.get("page"), region.get("bbox"), req.get("question") or "",
            req.get("mathTex") or [], *_lang_key(lang),
        )
        cached = storage.cache_get(ck)
        if cached:
            yield {"type": "cached"}
            yield {"type": "text", "text": cached["markdown"], "block": 0}
            yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": [], "llmText": llm_text}
            return

    paper_text, ids = texts.paper_with_ids(structure, include_refs=True)
    system = prompts.get("QA_CC_SYSTEM", lang) + "\n\n" + prompts.CITE_RULES + "\n\n" + paper_text
    history = _cc_history_text(storage, pid, only=_history_ids(req), lang=lang) if req.get("withHistory", True) else ""
    user_text = (history + "\n\n" if history else "") + llm_text
    final = None
    try:
        async for ev in client._llm().stream(exe, model, effort, system, user_text, [image_b64] if image_b64 else None, tag=pid):
            if ev["type"] == "_final":
                final = ev
                break
            if ev["type"] == "text":
                yield {"type": "text", "text": ev["text"], "block": 0}
            elif ev["type"] in ("status", "notice"):
                yield ev
    except Exception as e:
        raise client._cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "qa", model, usage, usage.get("costUsd", 0.0))
    md = texts.normalize_markers((final or {}).get("text") or "", ids)
    if ck and md.strip():
        storage.cache_put(ck, pid, {"markdown": md, "citations": []})
    yield {"type": "_final", "usage": usage, "stop": (final or {}).get("stop"), "markdown": md, "citations": [], "llmText": llm_text, "model": (final or {}).get("model")}


async def _cc_stream_selection_translate(storage, paper: dict, structure: dict, settings: dict, req: dict) -> AsyncIterator[dict]:
    pid = paper["id"]
    sel = (req.get("selection") or {}).get("text", "").strip()
    if not sel:
        raise client.AIError(_msg("ask.select_to_translate"))
    exe = await asyncio.to_thread(client.ensure_ready, settings)
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=texts.tex_by_segment(req))
    model, effort = client._cc_model(settings, "translate")
    lang = langs.output_lang(settings)
    terms = storage.paper_terms(pid, lang)
    ck = cache_key("cc-seltr", model, effort, prompts.PROMPT_VERSION, pid, sel, ctx_ids, req.get("mathTex") or [], translation.terms_hash(terms), *_lang_key(lang))
    cached = storage.cache_get(ck)
    if cached:
        yield {"type": "cached"}
        yield {"type": "text", "text": cached["markdown"], "block": 0}
        yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": [], "llmText": sel}
        return
    system, user = prompts.get("SELECTION_TRANSLATE_SYSTEM", lang), _seltr_user(req, sel, heading, ctx_text, terms, lang)
    final = None
    try:
        async for ev in client._llm().stream(exe, model, effort, system, user, tag=pid):
            if ev["type"] == "_final":
                final = ev
                break
            if ev["type"] == "text":
                yield {"type": "text", "text": ev["text"], "block": 0}
            elif ev["type"] in ("status", "notice"):
                yield ev
    except Exception as e:
        raise client._cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "translate", model, usage, usage.get("costUsd", 0.0))
    md = ((final or {}).get("text") or "").strip()
    if md:
        storage.cache_put(ck, pid, {"markdown": md, "citations": []})
    yield {"type": "_final", "usage": usage, "stop": (final or {}).get("stop"), "markdown": md, "citations": [], "llmText": sel, "model": (final or {}).get("model")}
