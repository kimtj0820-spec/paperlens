"""서재 정리를 돕는 AI: 폴더 제안, 핵심 방법 이름·키워드·저자·연도."""

from __future__ import annotations

import asyncio
import re

import pymupdf

from ... import config, i18n
from ...ai import client, suggest
from .. import state
from ..common import _id_list
from ..errors import err
from ..router import new_router
from ..state import _abstract_start, get_paper_or_404

router = new_router()


def _paper_lines(p: dict, abstract: str) -> list[str]:
    lines = [f"Title: {p['title']}"]
    if p.get("keywords"):
        lines.append("Keywords: " + "; ".join(p["keywords"]))
    if abstract:
        lines.append("Abstract (start): " + abstract)
    return lines


def _folders_text(folders: list[dict], papers: list[dict], skip: set) -> str:
    """폴더마다 이름('부모 / 자식')과 바로 든 논문(12편까지) 제목·키워드. 제안을 받는 논문(skip)은 뺀다"""
    lines = ["<folders>"]
    for f in folders:
        name = f["path"].replace('"', "'")
        lines.append(f'<folder id="{f["id"]}" name="{name}">')
        inside = [p for p in papers if f["id"] in p["folderIds"] and p["id"] not in skip][:12]
        for p in inside:
            kw = f" (keywords: {', '.join(p['keywords'][:5])})" if p.get("keywords") else ""
            lines.append(f"- {(p['title'] or '')[:160]}{kw}")
        if not inside:
            lines.append("(no papers yet)")
        lines.append("</folder>")
    lines.append("</folders>")
    return "\n".join(lines)


def _folders_or_400() -> list[dict]:
    folders = state.storage.list_folders()
    if not folders:
        err(400, i18n.msg("folder.none_yet"))
    return folders


@router.post("/api/papers/{pid}/folder-suggestion")
async def suggest_paper_folder(pid: str):
    """PaperLens 제안: 있는 폴더 중 이 논문에 맞는 곳을 AI(가장 빠른 모델)가 고른다. 옮기지는 않는다."""
    get_paper_or_404(pid)
    folders = _folders_or_400()
    papers = state.storage.list_papers()
    me = next(p for p in papers if p["id"] == pid)
    abstract = await asyncio.to_thread(_abstract_start, pid)
    text = "<paper>\n" + "\n".join(_paper_lines(me, abstract)) + "\n</paper>\n\n" + _folders_text(folders, papers, {pid})
    try:
        return await suggest.suggest_folder(state.storage, pid, text, {f["id"] for f in folders}, config.load_settings())
    except client.AIError as e:
        err(502, str(e), e.code)


FOLDER_BATCH = 30  # 한 번에 AI에 묻는 논문 수(답이 길어져 너무 느려지지 않도록)


@router.post("/api/folder-suggestions")
async def suggest_folders(body: dict):
    """여러 논문(서재 '폴더 없음'의 논문들)의 폴더 제안을 한꺼번에. 30편씩 한 번에 묻는다. 옮기지는 않는다.
    결과 {"suggestions": {논문 번호: {"folder", "reason"}}}. 답이 빠진 논문은 들어 있지 않다."""
    chosen = set(_id_list(body.get("ids")))
    if not chosen:
        err(400, i18n.msg("folder.pick_papers"))
    folders = _folders_or_400()
    papers = state.storage.list_papers()
    targets = [p for p in papers if p["id"] in chosen]
    if not targets:
        err(404, i18n.msg("paper.not_found"))
    folders_text = _folders_text(folders, papers, chosen)
    valid = {f["id"] for f in folders}
    settings = config.load_settings()
    out: dict[str, dict] = {}
    for i in range(0, len(targets), FOLDER_BATCH):
        part = targets[i : i + FOLDER_BATCH]
        abstracts = await asyncio.to_thread(lambda: [_abstract_start(p["id"], 500) for p in part])
        blocks = [f'<paper n="{n}">\n' + "\n".join(_paper_lines(p, a)) + "\n</paper>" for n, (p, a) in enumerate(zip(part, abstracts), 1)]
        try:
            got = await suggest.suggest_folders(state.storage, "<papers>\n" + "\n".join(blocks) + "\n</papers>\n\n" + folders_text, len(part), valid, settings)
        except client.AIError as e:
            if not out:
                err(502, str(e), e.code)
            return {"suggestions": out, "error": i18n.msg("folder.suggest_stopped", n=len(out), error=e)}
        out.update({part[n - 1]["id"]: v for n, v in got.items()})
    return {"suggestions": out}


METHOD_BATCH = 30
_method_lock = asyncio.Lock()  # 창 두 개가 같은 논문을 함께 묻지 않도록


def _front_matter(pid: str) -> list[str]:
    """저자·연도를 찾을 글 줄들: 분석기가 찾은 1쪽 머리글·저자 문단, 1쪽 글 앞뒤(학술지·날짜·저작권), PDF 정보의 저자·서지.
    PDF에 저장된 글 차례가 화면과 달라 1쪽 글 앞부분에 저자가 없는 논문도 있어(예: Procedia), 분석 결과를 먼저 준다."""
    segs = (state.storage.load_structure(pid) or {}).get("segments", [])
    head = " | ".join(re.sub(r"<[^>]+>", "", g.get("plain") or "") for g in segs if g.get("page") == 1 and g.get("kind") in ("meta", "authors"))
    lines = [f"Page 1 header and author lines: {head[:900]}"] if head.strip() else []
    try:
        with pymupdf.open(state.storage.pdf_path(pid)) as doc:
            md = doc.metadata or {}
            t = re.sub(r"\s+", " ", doc[0].get_text()).strip() if doc.page_count else ""
    except Exception:
        return lines
    text = t if len(t) <= 1100 else t[:700] + " … " + t[-400:]
    info = "; ".join(f"{k}: {md[k][:200]}" for k in ("author", "subject") if md.get(k))
    return lines + [f"Page 1 text (start … end): {text}" + (f" [PDF info] {info}" if info else "")]


@router.post("/api/method-names")
async def name_methods(body: dict):
    """서재 줄(핵심 방법 이름 + AI가 고른 중요한 키워드 한두 개, 제목 아래 저자·연도)을 아직 없는 논문들에 만든다. 서재 화면이 열 때 부른다.
    가장 빠른 모델로 30편씩 한 번에. 결과 {"methods": {논문 번호: {"method", "keywords", "authors", "year"}}}. 이미 있는 값은 그대로 두고,
    AI가 없다고 한 것은 ""로 적어 다시 묻지 않는다."""
    chosen = set(_id_list(body.get("ids")))
    if not chosen:
        err(400, i18n.msg("paper.pick"))
    out: dict[str, dict] = {}
    async with _method_lock:
        targets = [
            p
            for p in state.storage.list_papers()
            if p["id"] in chosen and p["status"] == "ready" and (p["method"] is None or p["topKeywords"] is None or p["authors"] is None)
        ]
        settings = config.load_settings()
        for i in range(0, len(targets), METHOD_BATCH):
            part = targets[i : i + METHOD_BATCH]
            abstracts = await asyncio.to_thread(lambda: [_abstract_start(p["id"], 600) for p in part])
            fronts = await asyncio.to_thread(lambda: [_front_matter(p["id"]) for p in part])
            blocks = [
                f'<paper n="{n}">\n' + "\n".join(_paper_lines(p, a) + f) + "\n</paper>"
                for n, (p, a, f) in enumerate(zip(part, abstracts, fronts), 1)
            ]
            try:
                got = await suggest.name_methods(state.storage, "<papers>\n" + "\n".join(blocks) + "\n</papers>", len(part), settings)
            except client.AIError as e:
                if not out:
                    err(502, str(e), e.code)
                break
            for n, p in enumerate(part, 1):
                if n in got:  # 답에 빠진 논문은 적지 않아 다음에 서재를 열 때 다시 묻는다
                    have = {"method": p["method"], "keywords": p["topKeywords"], "authors": p["authors"], "year": p["year"]}
                    row = {k: got[n][k] if v is None else v for k, v in have.items()}
                    out[p["id"]] = row
                    state.storage.update_paper(p["id"], method=row["method"], top_keywords=row["keywords"], authors=row["authors"], pub_year=row["year"])
    return {"methods": out}
