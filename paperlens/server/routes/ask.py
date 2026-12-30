"""논문 한 편의 대화: 고른 글·영역에 대한 질문, 쉽게 설명, 선택 번역."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Optional

from fastapi import Request

from ... import demo, i18n, segmarks
from ...ai import client, questions, texts
from ...analysis import migrate, rich_text
from .. import crops, state
from ..common import lang_settings, _sse
from ..errors import err, _sse_error
from ..router import new_router
from ..state import get_paper_or_404, structure_for_ai_or_409

log = logging.getLogger("paperlens.server")

router = new_router()


@router.get("/api/papers/{pid}/messages")
async def get_messages(pid: str):
    get_paper_or_404(pid)
    return {"messages": state.storage.get_messages(pid)}


@router.delete("/api/papers/{pid}/messages")
async def clear_messages(pid: str):
    get_paper_or_404(pid)
    state.storage.clear_messages(pid)
    return {"ok": True}


# ---------------------------------------------------------------------------
# □가 든 수식을 원문 그림에서 LaTeX로 읽기(쉽게 설명·질문하기·선택 번역 때 AI에게 함께 보낸다)
# ---------------------------------------------------------------------------

_mathtex_lock = threading.Lock()


def _mathtex_path(pid: str) -> Path:
    return state.storage.paper_dir(pid) / "mathtex.json"


def _mathtex_load(pid: str) -> dict:
    p = _mathtex_path(pid)
    with _mathtex_lock:
        try:
            return json.loads(p.read_text("utf-8")) if p.exists() else {}
        except Exception:
            return {}


def _mathtex_update(pid: str, new: dict) -> None:
    p = _mathtex_path(pid)
    with _mathtex_lock:
        try:
            cur = json.loads(p.read_text("utf-8")) if p.exists() else {}
        except Exception:
            cur = {}
        cur.update(new)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False), "utf-8")
        tmp.replace(p)


def _plain_piece(rich: str) -> str:
    return re.sub(r"\s+", " ", rich_text.plain_from_rich(rich)).strip()


def _math_targets(structure: dict, seg_ids: list, limit: int = 16) -> list[dict]:
    """고른 문단들에서 □(글자 정보가 없는 기호)가 든 수식 조각과 수식 밖 □의 원문 위치.
    원문에서 한 식으로 묶인 조각(같은 그림)은 대표 조각만 읽고 나머지는 secondary로 표시한다."""
    segs = {sg["id"]: sg for sg in structure.get("segments", [])}
    blocks = {b["id"]: b for b in structure.get("blocks", [])}
    out: list[dict] = []
    for sid in seg_ids:
        sg = segs.get(str(sid))
        if not sg:
            continue
        text = sg.get("text") or ""
        if sg.get("kind") == "formula":
            # 따로 선 수식은 식 전체를 한 그림으로 읽는다
            bl = blocks.get((sg.get("blocks") or [""])[0])
            if bl and "□" in text:
                out.append({"seg": sg["id"], "kind": "f", "idx": 0, "box": [bl["page"], *bl["bbox"]], "hint": _plain_piece(text)[:120], "secondary": False})
            continue
        pieces = migrate.M_RE.findall(text)
        mb = sg.get("mb") or []
        if pieces and len(mb) == len(pieces):
            for i, (c, b) in enumerate(zip(pieces, mb)):
                if not b or "□" not in c:
                    continue
                grp = b[7] if len(b) > 7 and isinstance(b[7], int) else i
                out.append({"seg": sg["id"], "kind": "m", "idx": i, "box": b, "hint": _plain_piece(c), "secondary": grp != i})
        ub = sg.get("ub") or []
        if ub and len(ub) == migrate.M_RE.sub("", text).count("□"):
            for j, b in enumerate(ub):
                if b:
                    out.append({"seg": sg["id"], "kind": "b", "idx": j, "box": b, "hint": "□", "secondary": False})
        if len(out) >= limit * 2:
            break
    for t in out:
        b = t["box"]
        t["key"] = ("F" if t["kind"] == "f" else "") + f"{b[0]}:{b[1]:.1f}:{b[2]:.1f}:{b[3]:.1f}:{b[4]:.1f}"
    # 대표 조각이 같은 그림을 쓰는 묶음 조각은 secondary
    prim = {t["key"] for t in out if t["kind"] == "m" and not t["secondary"]}
    for t in out:
        if t["kind"] == "m" and t["secondary"] and t["key"] not in prim:
            t["secondary"] = False  # 대표 조각이 없는 묶음이면 이 조각이 대표
            prim.add(t["key"])
    keys: list[str] = []
    for t in out:
        if t["key"] not in keys:
            keys.append(t["key"])
    keep = set(keys[:limit])
    return [t for t in out if t["key"] in keep]


def _render_math_target(pid: str, structure: dict, t: dict) -> bytes:
    b = t["box"]
    pinfo = structure["pages"][b[0] - 1]
    W, H = pinfo["w"], pinfo["h"]
    if t["kind"] == "f":
        x0, y0, x1, y1 = b[1] - 2, b[2] - 2, b[3] + 2, b[4] + 2
        dpi = int(max(200, min(400, 72 * 1400 / max(x1 - x0, 1))))
    else:
        x0, y0, x1, y1 = b[1] - 1.2, b[2] - 0.8, b[3] + 1.2, b[4] + 0.8
        dpi = int(max(300, min(800, 72 * 90 / max(y1 - y0, 4.0))))
    return crops.render_mclip(pid, b[0], (max(0, x0) / W, max(0, y0) / H, min(W, x1) / W, min(H, y1) / H), dpi)


@router.post("/api/papers/{pid}/ask")
async def ask(pid: str, body: dict, request: Request):
    paper = get_paper_or_404(pid)
    action = str(body.get("action") or "ask")
    if action not in ("ask", "explain", "translate", "region"):
        err(400, i18n.msg("ask.unknown_action"))
    sel = body.get("selection") or {}
    region = body.get("region") or {}
    question = str(body.get("question") or "").strip()[:4000]
    if action == "ask" and not question:
        err(400, i18n.msg("ask.need_question"))
    if action in ("explain", "translate") and not str(sel.get("text") or "").strip():
        err(400, i18n.msg("ask.select_text"))
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(client.ensure_ready, settings)  # 로그인/키 확인

    image_png: Optional[bytes] = None
    crop_url = None
    if action == "region":
        try:
            pg = int(region.get("page"))
            bb = [float(v) for v in region.get("bbox")]
        except Exception:
            err(400, i18n.msg("ask.bad_region"))
        image_png = await asyncio.to_thread(crops.render_crop, pid, pg, tuple(bb), 200, 1568)
    structure = structure_for_ai_or_409(pid)
    event = demo.charge(state.storage, request, "ask")
    if action == "region":
        crop_url = f"/api/papers/{pid}/crop?page={pg}&x0={bb[0]}&y0={bb[1]}&x1={bb[2]}&y1={bb[3]}&dpi=200"
        # 영역과 겹치는 세그먼트를 문맥으로
        sel = dict(sel)
        sel["page"] = pg
        sel["segIds"] = _segs_in_region(structure, pg, bb) or sel.get("segIds") or []
        body = dict(body)
        body["selection"] = sel

    model_task = "translate" if action == "translate" else "qa"
    quote = _answer_quote(pid, body.get("answerQuote")) if action in ("ask", "region") else None
    body = dict(body)
    body["answerQuote"] = quote
    display = question or (sel.get("text") or "").strip()[:2000]
    user_payload = {
        "selection": {"text": (sel.get("text") or "")[:6000], "page": sel.get("page"), "segIds": sel.get("segIds") or []},
        "question": question,
        "region": {"page": region.get("page"), "bbox": region.get("bbox")} if action == "region" else None,
        "cropUrl": crop_url,
        "answerQuote": {"text": quote["text"], "msg": quote["msg"]} if quote else None,
    }
    user_id = state.storage.add_message(pid, "user", action, display, user_payload)

    async def gen():
        md_parts: list[str] = []
        builder = None  # API 키 방식: 받은 글과 근거
        final = None
        error = None
        req = dict(body)
        try:
            yield _sse({"type": "start", "userMessageId": user_id, "model": settings["models"][model_task]})
            # □가 든 수식: 원문 그림에서 LaTeX로 읽어(한 번 읽은 것은 저장해 두고 다시 쓴다) AI에게 함께 보낸다
            if action in ("explain", "ask", "translate"):
                picked = [str(x) for x in (sel.get("segIds") or [])]
                _ctx, ctx_ids, _head = questions.selection_context(structure, picked)
                targets = _math_targets(structure, picked + [c for c in ctx_ids if c not in picked])
                if targets:
                    known = await asyncio.to_thread(_mathtex_load, pid)
                    todo, seen = [], set()
                    for t in targets:
                        if t["key"] not in known and t["key"] not in seen and not t["secondary"]:
                            seen.add(t["key"])
                            todo.append(t)
                    if todo:
                        yield _sse({"type": "status", "status": "math"})
                        try:
                            imgs = await asyncio.to_thread(lambda: [_render_math_target(pid, structure, t) for t in todo])
                            texs, usage, used_model = await questions.recognize_math_latex(imgs, [t["hint"] for t in todo], settings, pid)
                            if usage:
                                state.storage.log_usage(pid, "qa", used_model or settings["models"]["qa"], usage, usage.get("costUsd") or 0.0)
                            got = {t["key"]: tex for t, tex in zip(todo, texs) if tex is not None}  # 못 읽은 것("")도 적어 다시 묻지 않는다(다시 분석하면 storage.forget_empty)
                            if got:
                                known.update(got)
                                await asyncio.to_thread(_mathtex_update, pid, got)
                        except client.AIError as e:
                            log.warning("math recognition failed: %s", e)
                        except Exception:
                            log.exception("math recognition failed")
                    mt = [
                        {"seg": t["seg"], "kind": t["kind"], "idx": t["idx"], "hint": t["hint"], "tex": "" if t["secondary"] else known[t["key"]]}
                        for t in targets
                        if known.get(t["key"])
                    ]
                    if mt:
                        req["mathTex"] = mt
            if action == "translate":
                stream = questions.stream_selection_translate(state.storage, paper, structure, settings, req)
            else:
                stream = questions.stream_ask(state.storage, paper, structure, settings, req, image_png=image_png)
            async for ev in stream:
                if ev["type"] == "_final":
                    final = ev
                    continue
                if ev["type"] == "_builder":
                    builder = ev["builder"]
                    continue
                if ev["type"] == "text":
                    md_parts.append(ev["text"])
                yield _sse(ev)
            if final and not texts.strip_seg_markers(final.get("markdown") or "".join(md_parts)).strip():  # 근거 표시뿐인 것도 빈 답
                final = None
                raise client.AIError(i18n.msg("ai.empty"))
        except client.AIError as e:
            error, told = str(e), _sse_error(e)
        except (asyncio.CancelledError, GeneratorExit):
            # 사용자가 중단하거나 연결이 끊김: 부분 답변만 저장(GeneratorExit는 AnswerStream이 닫을 때. 여기서 yield·await 금지)
            partial = "".join(md_parts)
            stopped = i18n.msg("ask.stopped")
            state.storage.add_message(pid, "assistant", action, (partial + "\n\n> " + stopped) if partial else stopped, {"model": settings["models"][model_task], "stopped": True})
            raise
        except Exception as e:  # 예상 못 한 오류
            log.exception("ask failed")
            error = i18n.msg("ask.error", error=e)
            told = {"type": "error", "message": error}
        if final is not None:
            md = final.get("markdown") or "".join(md_parts)
            payload = {
                "citations": final.get("citations") or [],
                "model": final.get("model") or settings["models"][model_task],
                "engine": client.engine_of(settings),
                "usage": final.get("usage"),
                "stop": final.get("stop"),
                "cached": final.get("stop") == "cached",
            }
            mid = state.storage.add_message(pid, "assistant", action, md, payload)
            if final.get("llmText"):
                state.storage.update_message_payload(user_id, {"llmText": final["llmText"]})
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "action": action, "content": md, "payload": payload, "createdAt": time.time()}})
        elif error is not None:  # 저장부터 하고 알린다(알리다가 연결이 끊겨도 까닭이 남고 횟수를 돌려주게)
            demo.refund(state.storage, event)  # 체험판: 답을 못 받은 질문은 세지 않는다(멈춘 것은 센다)
            md = segmarks.cut_answer(builder.markdown() if builder else "".join(md_parts), error)
            payload = {"error": True, "model": settings["models"][model_task], "citations": builder.citations if builder else []}
            mid = state.storage.add_message(pid, "assistant", action, md, payload)
            yield _sse(told)
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "action": action, "content": md, "payload": payload, "createdAt": time.time()}})

    return state.AnswerStream([pid], gen())


ASK_ACTION_LABEL = {"ask": "질문", "explain": "쉽게 설명", "translate": "번역", "region": "영역 질문"}


def _answer_quote(pid: str, raw) -> Optional[dict]:
    """AI 답에서 고른 글을 인용해 다시 묻기: {"text", "msg"(그 답의 번호)}를 다듬는다. 그 답이 이 논문의 답이면
    어떤 질문의 답이었는지(asked)도 붙여 AI가 앞 대화가 길어도 무엇에 대한 답인지 알게 한다. 글이 없으면 None"""
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "").strip()[:4000]
    if not text:
        return None
    msg = raw.get("msg")
    msg = msg if isinstance(msg, int) and not isinstance(msg, bool) and msg > 0 else None
    asked = ""
    if msg:
        msgs = state.storage.get_messages(pid, limit=2000)
        at = next((i for i, m in enumerate(msgs) if m["id"] == msg and m["role"] == "assistant"), None)
        if at is None:
            msg = None
        elif at > 0 and msgs[at - 1]["role"] == "user":
            u = msgs[at - 1]
            asked = (u["payload"].get("question") or "").strip()
            if not asked:
                s = ((u["payload"].get("selection") or {}).get("text") or "").strip()
                what = ASK_ACTION_LABEL.get(u["action"], u["action"])
                asked = f"선택한 부분 '{s[:200]}' {what}" if s else what
    return {"text": text, "msg": msg, "asked": asked[:300]}


def _segs_in_region(structure: dict, page: int, nb: list[float]) -> list[str]:
    pinfo = structure["pages"][page - 1]
    W, H = pinfo["w"], pinfo["h"]
    rect = (nb[0] * W, nb[1] * H, nb[2] * W, nb[3] * H)
    out = []
    for b in structure["blocks"]:
        if b["page"] != page or not b.get("seg"):
            continue
        bb = b["bbox"]
        ix = max(0, min(rect[2], bb[2]) - max(rect[0], bb[0]))
        iy = max(0, min(rect[3], bb[3]) - max(rect[1], bb[1]))
        if ix * iy > 0 and b["seg"] not in out:
            out.append(b["seg"])
    if not out:
        # 영역 근처(위쪽) 가장 가까운 블록
        best, bd = None, 1e9
        for b in structure["blocks"]:
            if b["page"] != page or not b.get("seg"):
                continue
            d = abs(b["bbox"][1] - rect[1])
            if d < bd:
                best, bd = b, d
        if best:
            out.append(best["seg"])
    return out[:6]
