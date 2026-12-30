"""논문: 서재 목록, 올리기, 주소로 가져오기, 읽던 자리, 지우기, 다시 분석."""

from __future__ import annotations

import asyncio
import re
import time
import urllib.parse
from pathlib import Path
from typing import Optional

import pymupdf
from fastapi import File, Form, Request, UploadFile

from ... import app_window, config, demo, i18n
from ...ai import cc_engine
from ...analysis import analyze
from ...library import journal
from .. import analyze_jobs, crops, fetch, state
from ..common import out_lang
from ..errors import err
from ..router import new_router
from ..state import get_paper_or_404

router = new_router()

MAX_PDF_BYTES = (config.DEMO_MAX_MB if config.DEMO else 200) * 1024 * 1024


def with_lang(p: dict, lang: str) -> dict:
    """논문에 출력 언어와 번역할 수 있는지(원문 언어가 출력 언어와 같으면 번역 기능을 숨긴다)"""
    p["sourceLang"] = p.get("sourceLang") or state.storage.source_lang(p["id"])
    p["outputLang"] = lang
    p["translatable"] = p["sourceLang"] != lang
    # 스캔·글꼴 깨진 논문에만 붙는 Vision LLM 모드의 상태(ask·declined·partial·done·few). 체험판에는 그 기능이 없다
    if not config.DEMO and (info := state.storage.vision_info(p["id"])):
        p["vision"] = info["state"]
    return p


@router.get("/api/papers")
async def list_papers(lang: Optional[str] = None):
    lg = out_lang(lang)
    papers = [with_lang(p, lg) for p in state.storage.list_papers(lg, demo.VISITOR.get() if config.DEMO else None)]
    # 학술지 이름·약어를 아직 안 찾은 논문(새로 올린 것, 이 칸이 생기기 전 논문): PDF에서 찾아 적어 둔다(AI 안 씀, 한 편에 수십 ms)
    for p in papers:
        if p["journalAbbr"] is None and p["status"] == "ready":
            p["journal"], p["journalAbbr"] = await asyncio.to_thread(journal.from_path, state.storage.pdf_path(p["id"]))
            state.storage.update_paper(p["id"], journal=p["journal"], journal_abbr=p["journalAbbr"])
    running = {}
    for j in state.jobs.jobs.values():
        if j.status == "running":
            running.setdefault(j.paper_id, []).append(j.to_dict())
    for p in papers:
        p["jobs"] = running.get(p["id"], [])
    batch = state.jobs.for_paper(state.SUMMARY_BATCH)  # 요약 한꺼번에 만들기: 도는 중이거나 방금 끝난 것
    if config.DEMO:  # 폴더·일괄 요약은 모두가 함께 쓰는 것이라 체험판에서는 보이지 않는다(그 API도 막혀 있다)
        return {"papers": papers, "folders": [], "batch": None}
    return {"papers": papers, "folders": state.storage.list_folders(), "batch": batch[-1].to_dict() if batch else None}


def _check_pdf_bytes(data: bytes):
    if len(data) > MAX_PDF_BYTES:
        err(413, i18n.msg("upload.too_large", mb=MAX_PDF_BYTES // 2**20))
    if b"%PDF" not in data[:1024]:
        err(400, i18n.msg("upload.not_pdf"))
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        enc = doc.needs_pass
        n = doc.page_count
        doc.close()
    except Exception:
        err(400, i18n.msg("upload.cannot_open"))
    if enc:
        err(400, i18n.msg("upload.encrypted"))
    if n == 0:
        err(400, i18n.msg("upload.no_pages"))
    if config.DEMO and n > config.DEMO_MAX_PAGES:
        err(413, i18n.msg("upload.demo_pages", limit=config.DEMO_MAX_PAGES, pages=n))


def _register(data: bytes, filename: str, source_url: str = "", owner: str = "") -> dict:
    _check_pdf_bytes(data)
    paper, created = state.storage.add_paper(data, filename, source_url, owner)
    job = None
    if created or paper["status"] == "error":
        job = analyze_jobs.start_analysis(paper["id"]).to_dict()
    return {"paper": state.storage.get_paper(paper["id"]), "created": created, "job": job}


@router.post("/api/papers")
async def upload_paper(request: Request, file: UploadFile = File(...), source_url: str = Form(""), open_in_app: str = Form(""), replace: str = Form("")):
    data = await file.read(MAX_PDF_BYTES + 1)
    name = Path(file.filename or "paper.pdf").name
    if config.DEMO:
        _check_pdf_bytes(data)  # 잘못된 파일은 한도에 세지 않는다
        # replace: '논문 교체'로 바꿀 내 논문. 새 파일을 받아들인 뒤에만 지운다. 남의 것이거나 없으면 보통 올리기로 본다(있는지도 알리지 않는다)
        if not demo.owns(state.storage, replace):
            replace = ""
        demo.charge(state.storage, request, "upload", replacing=bool(replace))
    out = _register(data, name, source_url=source_url, owner=demo.VISITOR.get())
    if config.DEMO and replace and replace != out["paper"]["id"]:  # 같은 파일로 바꾸면 번호가 같다: 지우지 않는다
        await delete_paper(replace)
    # 크롬 확장이 보낸 open_in_app=1: 크롬·엣지에 설치한 PaperLens 앱 창에서 연다. 앱이 없으면 opened=False라 확장이 탭으로 연다
    # 체험판에서는 서버 컴퓨터에 창을 띄우게 되므로 열지 않는다
    out["opened"] = open_in_app == "1" and not config.DEMO and app_window.open_url(f"http://{config.HOST}:{config.PORT}/#/paper/{out['paper']['id']}", browser_fallback=False)
    return out


def _normalize_url(url: str) -> str:
    url = url.strip()
    m = re.match(r"^https?://(www\.)?arxiv\.org/(abs|pdf)/([^?#]+?)(\.pdf)?/?$", url)
    if m:
        url = f"https://arxiv.org/pdf/{m.group(3)}"
    return fetch.ascii_url(url)


@router.post("/api/papers/import-url")
async def import_url(body: dict):
    try:
        url = _normalize_url(str(body.get("url") or ""))
        pu = urllib.parse.urlsplit(url)
    except ValueError:  # 도메인이나 포트가 잘못됨
        pu = None
    if not pu or pu.scheme not in ("http", "https") or not pu.hostname:
        err(400, i18n.msg("import.need_url"))
    try:
        data, final = await asyncio.to_thread(fetch.get, url, MAX_PDF_BYTES)
    except fetch.Blocked:
        err(400, i18n.msg("import.blocked_url"))
    except Exception as e:
        err(400, i18n.msg("import.download_failed", error=e))
    name = Path(urllib.parse.unquote(urllib.parse.urlsplit(final).path)).name or "paper"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return _register(data, name, source_url=url)


@router.get("/api/papers/{pid}")
async def get_paper(pid: str, lang: Optional[str] = None):
    lg = out_lang(lang)
    p = with_lang(get_paper_or_404(pid), lg)
    # 다른 출력 언어의 번역·요약은 뺀다: 읽기 화면은 도는 것이 있으면 시작 단추를 감춘다. 서재 목록에는 모두 보인다
    return {"paper": p, "jobs": [j.to_dict() for j in state.jobs.for_paper(pid) if j.lang in ("", lg)]}


@router.post("/api/papers/{pid}/opened")
async def paper_opened(pid: str):
    get_paper_or_404(pid)
    state.storage.update_paper(pid, opened_at=time.time())
    return {"ok": True}


@router.put("/api/papers/{pid}/position")
async def save_position(pid: str, body: dict):
    get_paper_or_404(pid)
    pos = {
        "page": int(body.get("page") or 1),
        "offset": float(body.get("offset") or 0),
        "scale": str(body.get("scale") or "page-width")[:20],
        "view": str(body.get("view") or "split")[:10],
        "seg": str(body.get("seg") or "")[:20],
        # 겹쳐 보기에서 '원문'으로 바꿔 둔 문단(PDF로 내보낼 때도 원문으로 둔다)
        "orig": [x[:20] for x in (body.get("orig") if isinstance(body.get("orig"), list) else [])[:5000] if isinstance(x, str)],
    }
    state.storage.update_paper(pid, position=pos)
    return {"ok": True}


@router.delete("/api/papers/{pid}")
async def delete_paper(pid: str):
    get_paper_or_404(pid)
    await state.jobs.stop(pid)
    crops._docs.drop(pid)
    # 이 논문이 든 여러 논문 대화는 남긴다(논문은 '지운 논문'으로 보인다). 논문 내용이 든 그 대화의 프롬프트 파일만 지운다
    for cid in state.storage.chats_with_paper(pid):
        cc_engine.delete_prompts(f"chat{cid}")
    state.storage.delete_paper(pid)
    cc_engine.delete_prompts(pid)
    return {"ok": True}


@router.post("/api/papers/{pid}/reanalyze")
async def reanalyze(pid: str, force: bool = False, latest: bool = False):
    get_paper_or_404(pid)
    if state.jobs.active(pid, "vision"):  # 읽기가 끝나면 그 작업이 다시 분석한다
        err(409, i18n.msg("vision.running"))
    if state.ai_busy(pid):  # 도는 번역이 옛 문단 번호로 저장해 엉뚱한 문단에 붙지 않게
        err(409, i18n.msg("analyze.ai_busy"))
    # 모델 파일이 없으면 analyze_for가 예전 모델로 분석해 버리므로 옮기기 전에 막는다
    # shortcut: 파일이 있는데 깨진 경우(sha256 다름)는 여기서 못 막아 예전 모델 결과가 나올 수 있음, 그런 일이 보이면 analyze_for에 latest를 넘겨 막기
    if latest and analyze.layout_status().get("ready") is False:
        err(409, i18n.msg("analyze.no_model"))
    return {"job": analyze_jobs.start_analysis(pid, force, latest).to_dict()}
