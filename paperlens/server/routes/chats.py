"""여러 논문 대화(서재의 '여러 논문 대화' 탭): 폴더 하나나 고른 논문들을 근거로 묻고 답한다. 관련 논문 찾기도."""

from __future__ import annotations

import asyncio
import logging
import re
import time

from ... import config, i18n, langs, segmarks
from ...ai import cc_engine, client, multi_chat, texts
from ...library import chats, keywords
from .. import state
from ..common import _https_context, _id_list, _sse
from ..errors import err, _sse_error
from ..router import new_router
from ..state import _abstract_start, _get_folder_or_404, _papers_in, summary_any

log = logging.getLogger("paperlens.server")

router = new_router()


def _auto_chat_title(ch: dict) -> str:
    live = [p for p in ch["papers"] if not p["removed"]]
    folder = state.storage.get_folder(ch["folderId"]) if ch["folderId"] else None
    # 폴더 이름('부모 / 자식')은 대화의 논문이 모두 그 폴더(하위 폴더 포함)에 있을 때만 쓴다(다른 폴더의 논문을 더하면 논문 제목으로)
    sub = state.storage.folder_subtree(folder["id"]) if folder else set()
    if folder and not all(sub.intersection((state.storage.get_paper(p["id"]) or {}).get("folderIds", [])) for p in live if not p["missing"]):
        folder = None
    return chats.make_title([p["title"] for p in live], folder["path"] if folder else "")


def _fresh_title(ch: dict) -> dict:
    """논문 제목으로 지은 이름은 논문이 바뀌거나 분석이 끝나 제목이 바뀌면 다시 짓는다(사용자가 지은 이름은 그대로)"""
    if ch["titleAuto"]:
        t = _auto_chat_title(ch)
        if t != ch["title"]:
            state.storage.update_chat(ch["id"], t, True)
            ch["title"] = t
    return ch


def _get_chat_or_404(cid: int) -> dict:
    ch = state.storage.get_chat(cid)
    if not ch:
        err(404, i18n.msg("chat.not_found"))
    return _fresh_title(ch)


@router.get("/api/chats")
async def list_chats():
    return {"chats": [_fresh_title(ch) for ch in state.storage.list_chats()]}


@router.post("/api/chats")
async def add_chat(body: dict):
    """새 대화: {"folder": 폴더 번호} 이면 그 폴더의 논문 전부, {"papers": [논문 번호…]} 이면 고른 논문들(고른 차례로)"""
    folder = body.get("folder")
    if folder is not None:
        _get_folder_or_404(folder)
    if "papers" in body:
        if not isinstance(body["papers"], list):
            err(400, i18n.msg("chat.bad_papers"))
        picked = [p for pid in _id_list(body["papers"]) if re.fullmatch(r"[0-9a-f]{8,64}", pid) and (p := state.storage.get_paper(pid))]
    elif folder is not None:
        picked = _papers_in(folder)
    else:
        err(400, i18n.msg("chat.pick_source"))
    if not picked:
        err(400, i18n.msg("chat.no_papers"))
    if len(picked) > chats.MAX_PAPERS:
        err(400, i18n.msg("chat.too_many_start", max=chats.MAX_PAPERS, n=len(picked)))
    title = " ".join(str(body.get("title") or "").split())[:80]
    cid = state.storage.add_chat(title or i18n.msg("chat.new_title"), not title, folder, [(p["id"], p["title"] or "") for p in picked])
    return {"chat": _get_chat_or_404(cid)}


@router.get("/api/chats/{cid}")
async def get_chat(cid: int):
    ch = _get_chat_or_404(cid)
    return {"chat": ch, "messages": state.storage.get_chat_messages(cid)}


@router.put("/api/chats/{cid}")
async def rename_chat(cid: int, body: dict):
    """이름 바꾸기. 빈 이름이면 다시 논문 제목으로 짓는다"""
    ch = _get_chat_or_404(cid)
    title = " ".join(str(body.get("title") or "").split())[:80]
    state.storage.update_chat(cid, title or _auto_chat_title(ch), not title)
    return {"chat": _get_chat_or_404(cid)}


@router.put("/api/chats/{cid}/papers")
async def chat_papers(cid: int, body: dict):
    """대화에 논문을 더하거나 뺀다: {"add": [...], "remove": [...]}. 뺀 논문의 예전 답 근거 표시는 그대로 남는다"""
    ch = _get_chat_or_404(cid)
    add = [(pid, p["title"] or "") for pid in _id_list(body.get("add")) if re.fullmatch(r"[0-9a-f]{8,64}", pid) and (p := state.storage.get_paper(pid))]
    remove = set(_id_list(body.get("remove")))
    live = {p["id"] for p in ch["papers"] if not p["removed"]} | {pid for pid, _ in add}
    live -= remove
    if not live:
        err(400, i18n.msg("chat.need_one"))
    if len(live) > chats.MAX_PAPERS:
        err(400, i18n.msg("chat.too_many", max=chats.MAX_PAPERS))
    state.storage.set_chat_papers(cid, add, remove)
    cc_engine.delete_prompts(f"chat{cid}")  # 논문이 바뀌면 예전 자료 파일은 다시 쓰지 않는다
    return {"chat": _get_chat_or_404(cid)}


@router.delete("/api/chats/{cid}")
async def delete_chat(cid: int):
    _get_chat_or_404(cid)
    state.storage.delete_chat(cid)
    cc_engine.delete_prompts(f"chat{cid}")
    return {"ok": True}


def _chat_materials(papers: list[dict], lang: str = "ko") -> list[dict]:
    """대화의 논문들(분석이 끝난 것)의 자료(chats.paper_material). 논문 키워드가 없으면 요약의 핵심 용어"""
    out = []
    for p in papers:
        s = state.storage.load_structure(p["id"])
        if not s:
            continue
        summary = summary_any(p["id"], lang)
        kw = state.storage.paper_keywords(p["id"]) or keywords.from_summary(summary)
        row = state.storage.get_paper(p["id"]) or {}
        paper = {"id": p["id"], "title": p["title"], "keywords": kw, "authors": row.get("authors"), "year": row.get("year")}
        out.append(chats.paper_material(p["n"], paper, s, summary, texts.rich_to_llm))
    return out


_CHAT_CITE_RE = re.compile(r"\[\[P(\d+):(s\d+(?:,s\d+)*)\]\]")


def _chat_cites(md: str, mats: list[dict]) -> dict:
    """답에 붙은 근거 표시마다 쪽 번호와 문단 앞부분: {"2:s12": [쪽, 글]} (논문을 지운 뒤에도 보이도록 답과 함께 저장)"""
    by_n = {str(m["n"]): m for m in mats}
    out = {}
    for n, ids in _CHAT_CITE_RE.findall(md or ""):
        m = by_n.get(n)
        for sid in ids.split(",") if m else []:
            if sid in m["pages"]:
                out[f"{n}:{sid}"] = [m["pages"][sid], m["plain"].get(sid, "")]
    return out


@router.post("/api/chats/{cid}/ask")
async def chat_ask(cid: int, body: dict):
    """여러 논문을 근거로 답한다(스트리밍). 논문마다 저장된 요약·키워드와 길이 한도 안의 본문을 보낸다(chats.build_context)."""
    ch = _get_chat_or_404(cid)
    question = str(body.get("question") or "").strip()[:4000]
    if not question:
        err(400, i18n.msg("ask.need_question"))
    live = [p for p in ch["papers"] if not p["removed"] and not p["missing"]]
    ready = [p for p in live if p["status"] == "ready"]
    if not ready:
        err(400, i18n.msg("chat.none_ready"))
    settings = config.load_settings()
    await asyncio.to_thread(client.ensure_subscription, settings)  # 로그인이 안 되어 있으면 시작 전에 알린다
    model, _effort = multi_chat.multi_model(settings)
    if body.get("retry"):  # '다시 보내기': 마지막이 이 질문과 실패했거나 끊긴 답(또는 답 없는 이 질문)이면 지우고 다시 묻는다(질문이 겹쳐 쌓이지 않게)
        last = state.storage.get_chat_messages(cid, limit=2)
        if last and last[-1]["role"] == "user":
            last = last[-1:]
        elif last and not (last[-1]["payload"].get("error") or last[-1]["payload"].get("stopped")):
            last = []
        if last and last[0]["role"] == "user" and last[0]["content"] == question:
            state.storage.delete_chat_messages(cid, [m["id"] for m in last])
    lang = langs.output_lang(settings)
    history = multi_chat.multi_history_text(state.storage.get_chat_messages(cid, limit=24), lang=lang)
    user_id = state.storage.add_chat_message(cid, "user", question, {})

    async def gen():
        parts: list[str] = []
        final = None
        error = None
        info: list[dict] = []
        mats: list[dict] = []
        try:
            mats = await asyncio.to_thread(_chat_materials, ready, lang)
            text, info = chats.build_context(mats)
            skipped = [p["n"] for p in live if p["n"] not in {m["n"] for m in mats}]
            yield _sse({"type": "start", "userMessageId": user_id, "model": model, "context": info, "skipped": skipped, "pages": {str(m["n"]): m["pages"] for m in mats}})
            user_text = (history + "\n\n" if history else "") + f"{texts._tag(lang, 'question')} {question}"
            async for ev in multi_chat.stream_multi_ask(state.storage, text, {m["n"]: m["ids"] for m in mats}, user_text, settings, f"chat{cid}"):
                if ev["type"] == "_final":
                    final = ev
                    final["cites"] = _chat_cites(ev["markdown"], mats)
                    continue
                if ev["type"] == "text":
                    parts.append(ev["text"])
                yield _sse(ev)
            if final and not (final.get("markdown") or "".join(parts)).strip():
                final = None
                raise client.AIError(i18n.msg("ai.empty"))
        except client.AIError as e:
            error, told = str(e), _sse_error(e)
        except (asyncio.CancelledError, GeneratorExit):  # 멈춤, 연결 끊김(AnswerStream이 닫음). 여기서 yield·await 금지
            partial = "".join(parts)
            stopped = i18n.msg("ask.stopped")
            state.storage.add_chat_message(cid, "assistant", (partial + "\n\n> " + stopped) if partial else stopped, {"model": model, "stopped": True, "context": info})
            raise
        except Exception as e:  # 예상 못 한 오류
            log.exception("chat ask failed")
            error = i18n.msg("ask.error", error=e)
            told = {"type": "error", "message": error}
        if final is not None:
            md = final.get("markdown") or "".join(parts)
            payload = {"model": final.get("model") or model, "engine": "claude_code", "usage": final.get("usage"), "stop": final.get("stop"), "context": info, "cites": final["cites"]}
            mid = state.storage.add_chat_message(cid, "assistant", md, payload)
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "content": md, "payload": payload, "createdAt": time.time()}})
        elif error is not None:  # 저장부터 하고 알린다(ask.py와 같다)
            md = segmarks.cut_answer(multi_chat.normalize_multi_markers("".join(parts), {m["n"]: m["ids"] for m in mats}), error)
            payload = {"error": True, "model": model, "context": info, "cites": _chat_cites(md, mats)}
            mid = state.storage.add_chat_message(cid, "assistant", md, payload)
            yield _sse(told)
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "content": md, "payload": payload, "createdAt": time.time()}})

    return state.AnswerStream([p["id"] for p in ready], gen())


@router.get("/api/chats/{cid}/related")
async def chat_related(cid: int):
    """서재 안에서 대화의 논문들과 관련된 다른 논문(제목·키워드·초록의 낱말이 겹치는 정도, AI 없음)과 바깥 검색에 쓸 검색어"""
    ch = _get_chat_or_404(cid)
    library = {p["id"]: p for p in state.storage.list_papers()}
    chosen = [library[p["id"]] for p in ch["papers"] if not p["removed"] and p["id"] in library]  # 대화 차례(검색어도 이 차례로)
    inside = {p["id"] for p in ch["papers"] if not p["removed"]}
    others = [p for p in library.values() if p["id"] not in inside and p["status"] == "ready"]
    abstracts = await asyncio.to_thread(lambda: {p["id"]: _abstract_start(p["id"]) for p in chosen + others})
    return {"library": chats.related_in_library(chosen, others, abstracts), "query": chats.suggest_query(chosen)}


@router.post("/api/related/search")
async def related_search(body: dict):
    """바깥 학술 검색(OpenAlex, 무료·키 없음). 사용자가 '찾기'를 누를 때만 이 검색어를 보낸다"""
    query = " ".join(str(body.get("query") or "").split())[:500]
    if not query:
        err(400, i18n.msg("search.need_query"))
    try:
        results = await asyncio.to_thread(chats.openalex_search, query, state.storage.list_papers(), _https_context())
    except chats.SearchError as e:
        err(502, str(e))
    return {"results": results, "source": "OpenAlex"}
