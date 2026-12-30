"""형광펜·포스트잇 메모·레이아웃 신고·노트. AI는 형광펜의 짝 글 찾기(ko-pair·en-pair)에만 쓴다. 논문을 지우면 함께 지워진다."""

from __future__ import annotations

import asyncio
import difflib
import re
import unicodedata
from typing import Optional

import pymupdf

from ... import config, i18n
from ...ai import client, pairs, texts
from ...library.storage import PAINT_KINDS
from .. import state
from ..common import out_lang
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404, get_structure_or_409

router = new_router()

MARK_COLORS = ("yellow", "green", "blue", "pink")  # 형광펜·밑줄·메모가 같은 색 목록을 쓴다


def _ratio(v) -> float:
    """쪽 크기에 대한 비율(0~1)"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        f = float("nan")
    if f != f:
        err(400, i18n.msg("mark.bad_position"))
    return round(min(1.0, max(0.0, f)), 5)


def _page_no(v, pages: int) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= (pages or 10000):
        err(400, i18n.msg("mark.bad_page"))
    return v


def _mark_fields(body: dict, pages: int, new: bool) -> dict:
    """새로 만들 때는 모든 칸을, 고칠 때는 보낸 칸만"""
    out: dict = {}
    if new or "color" in body:
        color = body.get("color") or "yellow"
        if color not in MARK_COLORS:
            err(400, i18n.msg("mark.bad_color"))
        out["color"] = color
    if new or "page" in body:
        out["page"] = _page_no(body.get("page"), pages)
    for k in ("x", "y"):
        if new or k in body:
            out[k] = _ratio(body.get(k, 0))
    if new or "seg" in body:
        seg = body.get("seg")
        out["seg"] = seg[:20] if isinstance(seg, str) and seg else None
    if new or "note" in body:
        out["note"] = str(body.get("note") or "")[:20000]
    if "folded" in body:
        out["folded"] = bool(body["folded"])
    return out


def _mark_or_404(pid: str, mid: int) -> dict:
    m = state.storage.get_mark(pid, mid)
    if not m:
        err(404, i18n.msg("mark.not_found"))
    return m


@router.get("/api/papers/{pid}/marks")
async def get_marks(pid: str):
    get_paper_or_404(pid)
    return {"marks": state.storage.list_marks(pid), "note": state.storage.get_note(pid)}


@router.post("/api/papers/{pid}/marks")
async def add_mark(pid: str, body: dict):
    """형광펜(kind=hl)·밑줄(kind=ul): 원문 PDF에 칠한 네모들(rects) 또는 번역 글에 칠한 조각들(ko). 밑줄은 칠하는 모양만 다르다.
    메모(kind=memo): 쪽 위 자리(page, x, y). 글을 골라 붙였으면 그 글의 rects 또는 ko도(화면이 메모와 그 글을 점선으로 잇는다).
    질문 표시(kind=ask): 글을 골라 한 질문을 그 글 옆에 메모처럼 보인다. note는 질문, msg는 그 질문(대화의 사용자 말) 번호"""
    paper = get_paper_or_404(pid)
    kind = body.get("kind")
    if kind not in (*PAINT_KINDS, "memo", "ask"):
        err(400, i18n.msg("mark.bad_kind"))
    fields = _mark_fields(body, paper["pages"], new=True)
    anchor: dict = {}
    rects, ko = body.get("rects"), body.get("ko")
    if isinstance(rects, list) and rects:
        clean = []
        for r in rects[:400]:
            if not isinstance(r, list) or len(r) != 5:
                err(400, i18n.msg("mark.bad_rects"))
            x0, y0, x1, y1 = (_ratio(v) for v in r[1:])
            if x1 > x0 and y1 > y0:
                clean.append([_page_no(r[0], paper["pages"]), x0, y0, x1, y1])
        if not clean:
            err(400, i18n.msg("mark.no_rects"))
        anchor["rects"] = clean
    elif isinstance(ko, list) and ko:
        parts = []
        for k in ko[:50]:
            seg, q = (k.get("seg"), k.get("q")) if isinstance(k, dict) else (None, None)
            if not isinstance(seg, str) or not seg or not isinstance(q, str) or not q.strip():
                err(400, i18n.msg("mark.bad_text"))
            parts.append({"seg": seg[:20], "q": q[:4000], "pre": str(k.get("pre") or "")[:40]})
        anchor["ko"] = parts
        lang = out_lang(body.get("lang"))
        if lang != "ko":  # 번역 글의 언어(없으면 한국어)
            anchor["lang"] = lang
    elif kind in PAINT_KINDS:
        err(400, i18n.msg("mark.no_rects"))
    if kind not in PAINT_KINDS and fields.get("folded"):
        anchor["folded"] = True
    if kind == "ask":
        try:
            msg = int(body.get("msg"))
        except (TypeError, ValueError):
            err(400, i18n.msg("mark.bad_question_id"))
        if not state.storage.q("SELECT 1 FROM messages WHERE id=? AND paper_id=? AND role='user'", (msg, pid)):
            err(400, i18n.msg("mark.question_not_found"))
        anchor["msg"] = msg
    mid = state.storage.add_mark(pid, kind, fields, anchor, str(body.get("quote") or "")[:4000])
    return {"mark": state.storage.get_mark(pid, mid)}


@router.put("/api/papers/{pid}/marks/{mid}")
async def update_mark(pid: str, mid: int, body: dict):
    """색·메모 내용·자리(메모를 끌어 옮김)·접기를 바꾼다. 칠한 자리는 바꾸지 않는다(지우고 다시 칠한다)"""
    paper = get_paper_or_404(pid)
    m = _mark_or_404(pid, mid)
    fields = _mark_fields(body, paper["pages"], new=False)
    if m["kind"] in PAINT_KINDS:
        fields.pop("folded", None)
    if fields:
        state.storage.update_mark(mid, fields)
    return {"mark": state.storage.get_mark(pid, mid)}


def _segs_under(structure: dict, rects: list) -> list[dict]:
    """원문에서 고른 글의 네모들([쪽, x0, y0, x1, y1], 쪽 비율)의 가운데가 든 본문 블록의 문단들(문단 차례대로).
    머리말·꼬리말·여백 블록은 뺀다(frontend/src/reader/marks/marks.ts의 SKIP_KINDS)"""
    pages = structure.get("pages") or []
    hit = set()
    for p, x0, y0, x1, y1 in rects:
        dims = pages[p - 1] if 0 < p <= len(pages) else None
        if not dims:
            continue
        cx, cy = (x0 + x1) / 2 * dims["w"], (y0 + y1) / 2 * dims["h"]
        for b in structure.get("blocks") or []:
            bx0, by0, bx1, by1 = b["bbox"]
            if b.get("page") == p and b.get("seg") and b.get("kind") not in ("header", "footer", "margin") and bx0 - 2 <= cx <= bx1 + 2 and by0 - 2 <= cy <= by1 + 2:
                hit.add(b["seg"])
    return [s for s in structure.get("segments") or [] if s["id"] in hit]


@router.post("/api/papers/{pid}/marks/{mid}/ko-pair")
async def mark_ko_pair(pid: str, mid: int, lang: Optional[str] = None):
    """원문 PDF에서 글을 고른 표시(형광펜·밑줄, 글을 골라 붙인 메모·질문): 그 글과 뜻이 같은 번역 글을 AI(가장 빠른 모델)로 찾아 표시에 저장한다(koPair).
    겹쳐 보기에서 그 문단을 번역으로 덮으면 화면이 형광펜·밑줄을 그 한글로 옮긴다. 찾은 글이 지금 번역에 정말 있을 때만 남긴다
    (번역 글 조각 {seg, q: 빈칸 뺀 글, pre: 앞 16글자}, 화면에 보이는 글 기준. 번역이 없는 문단은 묻지 않는다)"""
    get_paper_or_404(pid)
    m = _mark_or_404(pid, mid)
    if not m.get("rects") or not m["quote"].strip():
        err(400, i18n.msg("mark.not_from_original"))
    structure = get_structure_or_409(pid)
    lang = out_lang(lang)
    tr = state.storage.get_translations(pid, lang)
    todo = [(s, tr[s["id"]]["ko"]) for s in _segs_under(structure, m["rects"]) if (tr.get(s["id"]) or {}).get("ko")]
    settings = dict(config.load_settings(), _lang=lang)
    try:
        got = await asyncio.gather(*(pairs.find_ko_pair(state.storage, pid, s.get("plain") or "", texts.visible_ko(s, ko, True), m["quote"], settings) for s, ko in todo))
    except client.AIError as e:
        err(502, str(e), e.code)
    now = state.storage.get_translations(pid, lang)
    if any((now.get(s["id"]) or {}).get("ko") != ko for s, ko in todo):  # 기다리는 사이 다시 분석(번호가 밀림)했거나 다시 번역함: 저장하지 않는다
        return {"mark": state.storage.get_mark(pid, mid)}
    parts = []
    for (s, ko), phrase in zip(todo, got):
        q = texts.KO_SKIP_RE.sub("", phrase)
        # 화면은 수식 그림 속에 숨겨 둔 수식 글자까지 글로 읽는다. 그래도 못 찾으면 수식 뺀 글에서
        for math_text in (True, False):
            flat = texts.flat_index(texts.visible_ko(s, ko, math_text))[0]
            k = flat.find(q) if q else -1
            if k >= 0:
                parts.append({"seg": s["id"], "q": q[:4000], "pre": flat[max(0, k - texts.KO_PRE_LEN) : k]})
                break
    state.storage.update_mark(mid, {"koPair": parts, "koPairLang": lang})
    return {"mark": state.storage.get_mark(pid, mid)}


def _seg_words(doc, structure: dict, sid: str, cache: dict) -> list[tuple]:
    """문단 블록들 안의 PDF 낱말(블록 차례대로): (쪽, x0, y0, x1, y1, 글, 블록 번호, 줄 번호). 낱말 가운데가 블록 안(±2pt)인 것.
    cache: 쪽 → 그 쪽 낱말(여러 문단이 한 쪽을 다시 읽지 않게)"""
    out, seen = [], set()
    for b in structure.get("blocks") or []:
        p = b.get("page") or 0
        if b.get("seg") != sid or not 0 < p <= len(doc):
            continue
        if p not in cache:
            cache[p] = doc[p - 1].get_text("words")
        x0, y0, x1, y1 = b["bbox"]
        for w in cache[p]:
            if (p, *w[5:8]) not in seen and x0 - 2 <= (w[0] + w[2]) / 2 <= x1 + 2 and y0 - 2 <= (w[1] + w[3]) / 2 <= y1 + 2:
                seen.add((p, *w[5:8]))
                out.append((p, *w[:7]))
    return out


_PAIR_SKIP = re.compile(r"[\s­‐‑-]")


def _pair_norm(s: str) -> str:
    """구절 찾기용 글: 빈칸·하이픈(줄 끝에서 나뉜 낱말)을 빼고 글자 모양(합자 ﬁ, 수학 글자 𝐾)과 대소문자를 맞춘다"""
    return _PAIR_SKIP.sub("", unicodedata.normalize("NFKC", s)).casefold()


def _phrase_rects(words: list, phrase: str, sizes: dict) -> list[list]:
    """PDF 낱말들(_seg_words)에서 그 구절이 든 낱말을 찾아 줄마다 네모([쪽, x0, y0, x1, y1], 쪽 비율). 통째로 없으면
    (AI가 'result'를 'results'로 고쳐 적음, 수식 글자가 다르게 읽힘) 가장 긴 같은 부분과 같은 대각선의 같은 부분들로 잇고,
    구절의 75% 넘게 맞을 때만 쓴다. 못 찾으면 []"""
    q = _pair_norm(phrase)
    owner: list[int] = []
    text = ""
    for i, w in enumerate(words):
        n = _pair_norm(w[5])
        text += n
        owner += [i] * len(n)
    if not q:
        return []
    k = text.find(q)
    if k >= 0:
        a, b = k, k + len(q)
    else:
        got = [m for m in difflib.SequenceMatcher(None, text, q, autojunk=False).get_matching_blocks() if m.size >= 3]
        top = max(got, key=lambda m: m.size, default=None)
        got = [m for m in got if top and abs((m.a - m.b) - (top.a - top.b)) <= 0.2 * len(q) + 10]
        if sum(m.size for m in got) <= 0.75 * len(q):
            return []
        a, b = min(m.a for m in got), max(m.a + m.size for m in got)
    lines: dict[tuple, list] = {}
    for i in sorted(set(owner[a:b])):
        p, x0, y0, x1, y1, _, blk, ln = words[i]
        r = lines.setdefault((p, blk, ln), [x0, y0, x1, y1])
        r[:] = [min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)]
    return [[p, *(round(min(1, max(0, v)) * 1e5) / 1e5 for v in (x0 / sizes[p][0], y0 / sizes[p][1], x1 / sizes[p][0], y1 / sizes[p][1]))] for (p, _, _), (x0, y0, x1, y1) in lines.items()]


@router.post("/api/papers/{pid}/marks/{mid}/en-pair")
async def mark_en_pair(pid: str, mid: int):
    """번역 글에서 고른 표시(형광펜·밑줄, 글을 골라 붙인 메모·질문): 그 글과 뜻이 같은 원문 구절을 AI(가장 빠른 모델)로 찾고, PDF에서
    그 구절이 든 낱말의 줄마다 네모(쪽 비율)를 표시에 저장한다(enPair). 화면은 원문으로 볼 때('원문'으로 둔 문단, 원문 보기) 그 영어에 칠한다.
    AI에는 PDF에서 읽은 그 문단 글을 주어 받은 구절을 그대로 찾는다. 원문은 바뀌지 않아 화면은 한 번 찾으면(못 찾아 []여도) 다시 묻지 않는다"""
    get_paper_or_404(pid)
    m = _mark_or_404(pid, mid)
    if not m.get("ko") or not m["quote"].strip():
        err(400, i18n.msg("mark.not_from_translation"))
    structure = get_structure_or_409(pid)
    lang = m.get("lang") or "ko"
    tr = state.storage.get_translations(pid, lang)
    segs = {s["id"]: s for s in structure.get("segments") or []}
    sids = [s for s in dict.fromkeys(k["seg"] for k in m["ko"]) if s in segs and (tr.get(s) or {}).get("ko")]
    cache: dict = {}
    with pymupdf.open(state.storage.pdf_path(pid)) as doc:
        words = {s: _seg_words(doc, structure, s, cache) for s in sids}
        sizes = {p: (doc[p - 1].rect.width, doc[p - 1].rect.height) for p in cache}
    todo = [s for s in sids if words[s]]
    settings = dict(config.load_settings(), _lang=lang)
    try:
        got = await asyncio.gather(*(pairs.find_en_pair(state.storage, pid, " ".join(w[5] for w in words[s]), texts.visible_ko(segs[s], tr[s]["ko"], True), m["quote"], settings) for s in todo))
    except client.AIError as e:
        err(502, str(e), e.code)
    state.storage.update_mark(mid, {"enPair": [r for s, phrase in zip(todo, got) for r in _phrase_rects(words[s], phrase, sizes)]})
    return {"mark": state.storage.get_mark(pid, mid)}


@router.delete("/api/papers/{pid}/marks/{mid}")
async def delete_mark(pid: str, mid: int):
    get_paper_or_404(pid)
    _mark_or_404(pid, mid)
    state.storage.delete_mark(mid)
    return {"ok": True}


@router.get("/api/papers/{pid}/reports")
async def get_reports(pid: str):
    get_paper_or_404(pid)
    return {"reports": state.storage.list_reports(pid)}


@router.post("/api/papers/{pid}/reports")
async def add_report(pid: str, body: dict):
    """레이아웃이 이상한 곳 신고: 쪽(page)과 고른 영역(bbox, 쪽 비율), 한 줄 메모(note, 비워도 됨).
    그때의 엔진·모델 판과 그 쪽의 블록을 함께 적는다(나중에 다시 분석해도 신고한 때의 결과가 남게)"""
    paper = get_paper_or_404(pid)
    page = _page_no(body.get("page"), paper["pages"])
    bb = body.get("bbox")
    if not isinstance(bb, list) or len(bb) != 4:
        err(400, i18n.msg("report.bad_area"))
    bbox = [_ratio(v) for v in bb]
    if not (bbox[2] > bbox[0] and bbox[3] > bbox[1]):
        err(400, i18n.msg("report.bad_area"))
    structure = state.storage.load_structure(pid)
    lay = (structure or {}).get("layout") or {}
    engine = lay.get("engine", "pymupdf") if structure else None
    blocks = [b for b in (structure or {}).get("blocks", []) if b.get("page") == page]
    rid = state.storage.add_report(pid, page, bbox, str(body.get("note") or "").strip()[:2000], engine, lay.get("model"), blocks)
    return {"report": next(r for r in state.storage.list_reports(pid) if r["id"] == rid)}


@router.delete("/api/papers/{pid}/reports/{rid}")
async def delete_report(pid: str, rid: int):
    get_paper_or_404(pid)
    if not state.storage.delete_report(pid, rid):
        err(404, i18n.msg("report.not_found"))
    return {"ok": True}


@router.put("/api/papers/{pid}/note")
async def save_note(pid: str, body: dict):
    """base(이 글이 바탕으로 삼은 저장본의 시각)를 보내면, 그새 다른 창·기기에서 저장된 글은 덮지 않고 409.
    바탕이 낡아도 되는 것은 지금 글을 쓴 이(by)가 나이고 그 글이 보낸 글이나 내 앞 요청의 글(over)일 때뿐이다(남이 내 줄을 지워
    글이 같아진 것을 내 글로 바꿔 적지 않게). base가 없으면(예전 화면) 그대로 저장한다."""
    get_paper_or_404(pid)
    content = body.get("content")
    if not isinstance(content, str):
        err(400, i18n.msg("note.bad_format"))
    if len(content) > 200000:
        err(400, i18n.msg("note.too_long"))
    by = str(body.get("by") or "")[:40] or None
    if "base" in body:
        cur = state.storage.get_note(pid)  # 저장까지 await가 없어 그사이에 다른 요청이 끼지 않는다
        if cur["updatedAt"] != body["base"]:
            if cur["by"] != by or cur["content"] not in (content, body.get("over")):
                err(409, i18n.msg("note.conflict"))
            if cur["content"] == content:
                return {"note": cur}  # 이미 저장된 글: 다시 적어 시각이 바뀌면 먼저 받은 답이 낡은 것이 된다
    state.storage.save_note(pid, content, by)
    return {"note": state.storage.get_note(pid)}
