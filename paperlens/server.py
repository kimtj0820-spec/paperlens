"""PaperLens 로컬 서버 (FastAPI). 127.0.0.1에서만 열린다."""

from __future__ import annotations

import asyncio
import collections
import difflib
import hashlib
import json
import logging
import mimetypes
import platform
import re
import sqlite3
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

import pymupdf
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from . import __version__, ai, app_window, cc_engine, chats, config, demo, feedback, i18n, journal, keywords, langs, migrate, pdf_analyze, md_export, pdf_export, secret_store, winassoc, xlsx_export
from .jobs import JobManager
from .storage import PAINT_KINDS, Storage

log = logging.getLogger("paperlens.server")

MAX_PDF_BYTES = (config.DEMO_MAX_MB if config.DEMO else 200) * 1024 * 1024
SUMMARY_BATCH = "summary-batch"  # 요약 한꺼번에 만들기 작업은 특정 논문에 묶이지 않아 이 이름으로 찾는다
BATCH_PARALLEL = 10  # 묶음 작업이 동시에 돌리는 논문 수(번역 한 편은 다시 translation.concurrency개씩 보낸다). 한도·요청 제한에 자주 걸리면 줄인다

# 화면 파일의 종류(Content-Type). 파이썬은 윈도우 레지스트리의 값을 따르는데, 다른 프로그램이 .mjs·.js를
# text/plain 등으로 바꿔 둔 PC가 있다. 그러면 브라우저가 pdf.js 부품 실행을 거부한다
# ('Setting up fake worker failed: Failed to fetch dynamically imported module'). 그래서 직접 정해 둔다.
STATIC_TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".wasm": "application/wasm",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".txt": "text/plain",
    ".xml": "application/xml",
}


def fix_mime_types() -> None:
    for ext, kind in STATIC_TYPES.items():
        mimetypes.add_type(kind, ext)  # 레지스트리를 먼저 읽고 그 위에 덮어쓴다


fix_mime_types()

app = FastAPI(title="PaperLens", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

_HALF_CHAR_RE = re.compile(f"[{chr(0xD800)}-{chr(0xDFFF)}]")  # JSON을 읽을 때 온전한 짝은 한 글자가 되므로 남은 것은 모두 반쪽이다


def _whole_chars(v):
    if isinstance(v, str):
        return _HALF_CHAR_RE.sub("", v)
    if isinstance(v, list):
        return [_whole_chars(x) for x in v]
    if isinstance(v, dict):
        return {k: _whole_chars(x) for k, x in v.items()}
    return v


class _WholeCharsRequest(Request):
    async def json(self):
        return _whole_chars(await super().json())


class _WholeCharsRoute(APIRoute):
    """화면(JS)은 𝑃를 두 칸으로 세어 글을 자르다 반쪽을 보낼 수 있다. 반쪽은 UTF-8로 못 써서 저장·AI 호출이 멈추므로 받을 때 버린다"""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def whole(request: Request):
            return await handle(_WholeCharsRequest(request.scope, request.receive))

        return whole


app.router.route_class = _WholeCharsRoute  # 아래의 @app.get·post보다 먼저
storage: Storage = None  # type: ignore[assignment]
jobs = JobManager()
_analysis_lock = asyncio.Lock()


def allowed_hosts() -> set[str]:
    p = config.PORT
    return {f"127.0.0.1:{p}", f"localhost:{p}", f"[::1]:{p}"}


# 아이폰·아이패드에서 열기(Tailscale): 앱을 켤 때 settings.json의 remote에서 읽는다. 기본은 꺼짐.
_remote: dict = {"host": "", "users": set()}


def load_remote() -> None:
    r = config.load_settings().get("remote") or {}
    host = str(r.get("host") or "").strip().lower().rstrip(".")
    users = {str(u).strip().lower() for u in (r.get("users") or []) if str(u).strip()}
    # Tailscale 주소(….ts.net)와 들어올 계정이 둘 다 있을 때만 켠다
    on = host.endswith(".ts.net") and bool(users)
    _remote.update(host=host if on else "", users=users if on else set())


@app.middleware("http")
async def local_only_guard(request: Request, call_next):
    """DNS 리바인딩·다른 사이트의 요청(CSRF)을 막는다. 이 PC 주소가 아니면 Tailscale로 들어온 내 계정의 기기만 받는다.
    서버는 여전히 127.0.0.1에만 열려 있고, tailscale serve가 내 Tailscale 기기의 요청만 이리로 넘겨 준다."""
    host = request.headers.get("host", "")
    rh = _remote["host"]
    if config.DEMO:  # 웹 체험판: 공개 주소, 방문자 쿠키, 열어 둔 API만, 남의 논문 막기(demo.check)
        blocked = demo.check(request, storage, jobs)
        if blocked:
            return blocked
        origins = demo.origins()
    elif host in allowed_hosts():
        origins = {f"http://{h}" for h in allowed_hosts()}
    elif rh and host in (rh, f"{rh}:443"):
        # tailscale serve가 붙여 주는 로그인 이름(기기 주인의 Tailscale 계정)
        if request.headers.get("tailscale-user-login", "").strip().lower() not in _remote["users"]:
            return PlainTextResponse("Forbidden user", status_code=403)
        origins = {f"https://{rh}"}
    else:
        return PlainTextResponse("Forbidden host", status_code=403)
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-paperlens") != "1":
            return JSONResponse({"error": i18n.msg("guard.no_header")}, status_code=403)
        origin = request.headers.get("origin")
        # 크롬 확장 'PaperLens로 열기'(browser-extension/)는 이 PC 주소로 PDF 올리기만 허용한다. 웹사이트는 Origin을 chrome-extension://으로 꾸밀 수 없다
        ext_upload = (origin or "").startswith("chrome-extension://") and host in allowed_hosts() and request.url.path == "/api/papers" and request.method == "POST"
        if origin and origin not in origins and not ext_upload:
            return JSONResponse({"error": i18n.msg("guard.cross_site")}, status_code=403)
    resp = await call_next(request)
    if config.DEMO:
        demo.finish(request, resp)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'wasm-unsafe-eval'"
        + (" https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js" if config.DEMO else "")
        + "; worker-src 'self' blob:; connect-src 'self'; font-src 'self' data:; "
        "object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    # 화면의 첫 파일(index.html)은 매번 새로 확인하게 한다: 앱을 업데이트한 뒤 예전 화면이 남지 않도록
    # (assets/의 파일은 이름에 내용 해시가 들어 있어 오래 보관해도 된다. 휴대폰에서 열 때마다 다시 받지 않도록 명시한다)
    if resp.headers.get("content-type", "").startswith("text/html") and "cache-control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-cache"
    elif resp.status_code == 200 and request.url.path.startswith("/assets/"):
        resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    elif resp.status_code == 200 and request.url.path.startswith("/pdfjs/"):
        resp.headers["Cache-Control"] = "private, max-age=604800"
    return resp


# 휴대폰은 Tailscale 중계를 거치면 느리므로 글(JS·CSS·JSON)은 압축해 보낸다.
# PDF는 빼고(pdf.js가 파일 크기를 보고 나눠 받는다), 나눠 보내는 응답(206)·AI 답 스트림·그림·글꼴은 Starlette가 이미 뺀다.
app.add_middleware(GZipMiddleware, minimum_size=1000, exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, "application/pdf"))


class CodedHTTPException(HTTPException):
    """화면이 글이 아니라 code로 가려 볼 오류(예: ai_setup = AI 연결 설정이 필요함)"""

    def __init__(self, status_code: int, detail: str, code: str = ""):
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


def err(status: int, msg: str, code: str = ""):
    raise CodedHTTPException(status, msg, code)


def _error_body(message, code: str = "") -> dict:
    """오류 응답: {"error": 글} 그리고 code가 있으면 "code" """
    return {"error": message, "code": code} if code else {"error": message}


@app.exception_handler(HTTPException)
async def http_exc(request: Request, exc: HTTPException):
    return JSONResponse(_error_body(exc.detail, getattr(exc, "code", "")), status_code=exc.status_code)


@app.exception_handler(ai.AIError)
async def ai_exc(request: Request, exc: ai.AIError):
    return JSONResponse(_error_body(str(exc), exc.code), status_code=400)


def _sse_error(e: Exception) -> dict:
    """AI 답 스트림의 오류 이벤트(code가 있으면 함께)"""
    code = getattr(e, "code", "")
    return {"type": "error", "message": str(e), **({"code": code} if code else {})}


def out_lang(lang: Optional[str] = None) -> str:
    """요청의 ?lang=(언어 목록에 있을 때), 없으면 설정의 출력 언어(langs.output_lang)"""
    return lang if lang in config.LANGS else langs.output_lang(config.load_settings())


def lang_settings(lang: Optional[str] = None) -> dict:
    """AI 작업에 넘길 설정: 이번 작업의 출력 언어를 _lang에 고정한다(작업 도중 설정을 바꿔도 시작한 언어로 저장)"""
    s = config.load_settings()
    return dict(s, _lang=lang if lang in config.LANGS else langs.output_lang(s))


def summary_any(pid: str, lang: str) -> Optional[dict]:
    """그 언어의 요약, 없으면 다른 언어의 요약(내보내기·키워드·여러 논문 대화의 자료)"""
    return storage.get_summary(pid, lang) or next((x for x in (storage.get_summary(pid, lg) for lg in storage.summary_langs(pid)) if x), None)


def with_lang(p: dict, lang: str) -> dict:
    """논문에 출력 언어와 번역할 수 있는지(원문 언어가 출력 언어와 같으면 번역 기능을 숨긴다)"""
    p["sourceLang"] = p.get("sourceLang") or storage.source_lang(p["id"])
    p["outputLang"] = lang
    p["translatable"] = p["sourceLang"] != lang
    return p


@app.exception_handler(feedback.FeedbackError)
async def feedback_exc(request: Request, exc: feedback.FeedbackError):
    return JSONResponse({"error": exc.message}, status_code=exc.status)


@app.exception_handler(demo.DemoLimit)
async def demo_limit_exc(request: Request, exc: demo.DemoLimit):
    return demo.limit_response(exc.kind)


def get_paper_or_404(pid: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8,64}", pid or ""):
        err(404, i18n.msg("paper.not_found"))
    p = storage.get_paper(pid)
    if not p:
        err(404, i18n.msg("paper.not_found"))
    return p


def get_structure_or_409(pid: str) -> dict:
    s = storage.load_structure(pid)
    if not s:
        err(409, i18n.msg("paper.not_analyzed"))
    return s


# ---------------------------------------------------------------------------
# 시작
# ---------------------------------------------------------------------------


@app.on_event("startup")
async def startup():
    global storage
    config.ensure_dirs()
    storage = Storage()
    cc_engine.cleanup_prompts()
    load_remote()
    if _remote["host"]:
        print(f" 아이폰·아이패드: https://{_remote['host']}  (Tailscale, 내 계정의 기기만)")
    # 앱이 꺼져서 중단된 분석은 다시 시작.
    # 분석기가 개선되어 버전이 올라갔고 아직 번역이 없는 논문은 새 분석기로 다시 분석한다.
    # 번역이 있는 논문은 새로 분석해 보고, 이미 있는 번역이 하나도 버려지지 않을 때만 새 결과로 바꾼다.
    # 그렇지 않으면 문단과 번역은 그대로 두고 겹쳐 보기에 필요한 정보만 보충한다(start_layout_upgrade).
    for p in storage.list_papers():
        if p["status"] == "analyzing":
            start_analysis(p["id"])
        elif config.DEMO:
            continue  # 체험판: 분석기가 바뀌어도 방문자 논문은 다시 분석하지 않는다(며칠 뒤 지워진다)
        elif p["status"] == "ready" and (p.get("analysisVersion") or 0) < pdf_analyze.ANALYSIS_VERSION:
            if not p.get("translatedSegments"):
                start_analysis(p["id"])
            else:
                try:
                    s = storage.load_structure(p["id"])
                except Exception:
                    s = None
                if s and (not pdf_analyze.has_layout(s) or int(s.get("upgradeTried") or 0) < pdf_analyze.ANALYSIS_VERSION):
                    start_layout_upgrade(p["id"])
    if config.DEMO:
        app.state.demo_cleanup = asyncio.create_task(_demo_cleanup())  # 참조를 쥐어 두어야 작업이 사라지지 않는다


async def _demo_cleanup():
    """웹 체험판: 오래 안 연 방문자 논문을 한 시간마다 지운다"""
    while True:
        try:
            for pid in demo.expired(storage):
                await delete_paper(pid)
        except Exception:
            log.exception("demo cleanup failed")
        await asyncio.sleep(3600)


# ---------------------------------------------------------------------------
# 분석 작업
# ---------------------------------------------------------------------------


def start_analysis(pid: str, force: bool = False, latest: bool = False):
    """latest: 처음 쓴 모델·판 대신 지금 기본 모델로(예전 논문을 새 모델로 옮기기). force가 아니면 다시 번역할 문단이나
    버려질 번역이 있을 때 바꾸지 않고 개수만 돌려준다({"latest", "lost", "stale"})."""
    paper = storage.get_paper(pid)

    async def work(job):
        storage.update_paper(pid, status="analyzing", error=None)
        path = str(storage.pdf_path(pid))
        loop = asyncio.get_running_loop()

        def progress(done, total):
            job.progress(done, total, i18n.msg("analyze.progress", done=done, total=total))

        async with _analysis_lock:
            job.progress(0, 0, i18n.msg("analyze.preparing"))
            try:
                # 엔진은 이 논문을 처음 분석한 모델 그대로(새 논문은 기본 엔진, pdf_analyze.engine_for). latest면 새 논문처럼 기본 모델로
                result = await loop.run_in_executor(None, lambda: pdf_analyze.analyze_for(path, None if latest else storage.load_structure(pid), progress, lambda: job.cancelled))
            except pdf_analyze.AnalysisCancelled:
                storage.update_paper(pid, status="error", error=i18n.msg("analyze.cancelled"))
                raise asyncio.CancelledError()
            except ValueError as e:
                storage.update_paper(pid, status="error", error=str(e))
                raise
            except Exception as e:
                log.exception("analysis failed")
                storage.update_paper(pid, status="error", error=i18n.msg("analyze.failed", error=e))
                raise RuntimeError(i18n.msg("analyze.failed", error=e))
        if result is None:  # 내 모델로 분석했던 논문인데 모델을 쓸 수 없음: 분석 결과·번역을 그대로 둔다
            storage.update_paper(pid, status="ready", error=None)
            return {"skipped": "layout"}
        old = storage.load_structure(pid)
        _keep_user_title(old, result)
        plan = None
        if old and old.get("segments"):
            # 다시 분석해서 문단 번호가 바뀌었으면 번역·요약·대화의 번호도 새 번호로 맞춘다.
            # 문단이 나뉘었거나(식이 떨어져 나옴) 수식 조각만 다시 묶인 문단의 번역은 새 문단에 옮겨 담는다.
            mapping = pdf_analyze.segment_mapping(old, result)
            plan = _plan_translations(pid, old, result, mapping)
            lost = _lost_translations(pid, plan)
            if latest and not force and (lost or plan["stale"]):
                # 새 모델로 옮기기: 바꾸기 전에 다시 번역할 문단과 버려질 번역 수를 알리고, 사용자가 고르면 force로 다시 한다
                storage.update_paper(pid, status="ready", error=None)
                return {"latest": True, "lost": lost, "stale": plan["stale"]}
            if lost and not force:
                # 버려질 번역이 있으면 새 결과를 쓰지 않는다(문단·번역 그대로). 화면이 개수를 알려 주고, 사용자가 고르면 force로 다시 분석한다.
                log.info("re-analysis not applied for %s: %d translations would be lost", pid, lost)
                storage.update_paper(pid, status="ready", error=None)
                return {"lost": lost}
        storage.save_structure(pid, result)
        if plan and _needs_remap(plan):
            stats = storage.remap_segments(pid, plan["mapping"], plan["rows"], _remap_args(plan))
            log.info("re-analysis remapped segment ids for %s: %s", pid, stats)
        title = result.get("title") or paper["title"]
        storage.update_paper(pid, status="ready", error=None, pages=result["pageCount"], title=title[:300], analysis_version=result["version"])
        job.progress(result["pageCount"], result["pageCount"], i18n.msg("analyze.done", seconds=result["stats"]["seconds"]))
        # stale: 원문이 달라져 '이전 번역'이 된 문단 수(화면이 알려 준다)
        return {"pages": result["pageCount"], "stale": plan["stale"] if plan else 0}

    return jobs.start("analyze", pid, i18n.msg("analyze.title"), work)


def _keep_user_title(old: Optional[dict], new: dict) -> None:
    """사용자가 직접 고친 제목은 다시 분석해도 바꾸지 않는다"""
    if old and old.get("titleEdited"):
        new["title"], new["titleEdited"] = old["title"], True


def _plan_one(pid: str, old: dict, new: dict, mapping: dict, lang: str) -> dict:
    try:
        return migrate.plan(old, new, mapping, storage.get_translations(pid, lang), ai.src_hash)
    except Exception:
        log.exception("translation migration plan failed for %s (%s)", pid, lang)
        return {"mapping": mapping, "rows": {}, "kept": 0, "migrated": 0, "stale": 0, "lost": 1, "stale_ids": [], "lost_ids": []}


def _plan_translations(pid: str, old: dict, new: dict, mapping: dict) -> dict:
    """지금 번역을 새 분석 결과의 문단에 옮겨 담는 계획(migrate.plan). 실패하면 번호만 맞추는 계획.
    한국어 계획이 바탕이고(요약·대화·표시의 번호도 이것으로), 다른 언어 번역은 언어마다 따로 세워 by_lang에 둔다.
    kept·migrated·stale·lost는 모든 언어를 더한 수"""
    plan = _plan_one(pid, old, new, mapping, "ko")
    plan["by_lang"] = {}
    for lang in storage.translation_langs(pid):
        if lang != "ko":
            pl = _plan_one(pid, old, new, mapping, lang)
            plan["by_lang"][lang] = pl
            for k in ("kept", "migrated", "stale", "lost"):
                plan[k] = plan.get(k, 0) + pl.get(k, 0)
            plan["stale_ids"] = plan["stale_ids"] + [f"{lang}:{x}" for x in pl["stale_ids"]]
    return plan


def _remap_args(plan: dict) -> dict:
    return {lang: (pl["mapping"], pl["rows"]) for lang, pl in (plan.get("by_lang") or {}).items()}


def _needs_remap(plan: dict) -> bool:
    return any(any(k != v for k, v in pl["mapping"].items()) or pl["rows"] for pl in [plan, *(plan.get("by_lang") or {}).values()])


def _lost_translations(pid: str, plan: dict) -> int:
    """이 계획대로 새 분석 결과로 바꾸면 버려지는 번역 수: 옮길 문단을 못 찾은 번역과, 새 문단 번호가 없는 번역('이전 번역' 포함). 모든 언어를 더한다"""
    n = 0
    for lang, pl in [("ko", plan), *(plan.get("by_lang") or {}).items()]:
        mp = pl["mapping"]
        # 일부러 버리는 번역(번역할 말이 없던 괄호 조각, 화면에 쓰이지 않던 행)은 세지 않는다
        n += len((set(pl["lost_ids"]) | {sid for sid in storage.get_translations(pid, lang) if sid in mp and not mp[sid]}) - set(pl.get("dropped_ids") or []))
    return n


def _translated_count(pid: str, struct: dict) -> int:
    segs = {sg["id"]: sg for sg in struct.get("segments", [])}
    return sum(
        1 for lang in storage.translation_langs(pid) for sid, t in storage.get_translations(pid, lang).items() if sid in segs and t["hash"] == ai.src_hash(segs[sid])
    )


def start_layout_upgrade(pid: str):
    """번역이 있는 논문을 새 분석기로 다시 분석해 본다.

    이미 있는 번역이 모두 그대로 쓰일 수 있으면(글이 같은 문단에 짝지어지면) 새 분석 결과로 바꾸고 번역·요약·대화의
    문단 번호를 새 번호로 고친다. 하나라도 버려지면('이전 번역' 포함) 문단 나누기와 번역은 그대로 두고, 겹쳐 보기용 블록 정보와
    글 속 수식의 원문 위치만 보충한다."""

    async def work(job):
        path = str(storage.pdf_path(pid))
        loop = asyncio.get_running_loop()
        async with _analysis_lock:
            job.progress(0, 0, i18n.msg("layout.progress"))
            result = await loop.run_in_executor(None, lambda: pdf_analyze.analyze_for(path, storage.load_structure(pid), None, lambda: job.cancelled))
        cur = storage.load_structure(pid)
        if result is None:  # 내 모델로 분석했던 논문인데 모델을 쓸 수 없음: 그대로 두고 다음에 켤 때 다시 해 본다
            return {"skipped": "layout"}
        if not cur:
            return {"matched": 0}
        # 번역·요약 같은 다른 작업이 진행 중이면 문단 번호를 바꾸지 않는다(다음에 앱을 켤 때 다시 해 본다)
        busy = [j for j in jobs.active(pid) if j.kind != "layout"]
        if not busy:
            mapping = pdf_analyze.segment_mapping(cur, result)
            # 번역이 하나도 버려지지 않고('이전 번역' 포함), 다시 번역해야 할 문단('이전 번역')이 아주 적을 때만 새 결과로 바꾼다.
            # 식이 문단에서 떨어져 나오거나 수식 조각이 다시 묶인 문단은 번역을 옮겨 담는다(migrate).
            plan = _plan_translations(pid, cur, result, mapping)
            lost = _lost_translations(pid, plan)
            if not lost and migrate.acceptable(plan, _translated_count(pid, cur)):
                _keep_user_title(cur, result)
                storage.save_structure(pid, result)
                if _needs_remap(plan):
                    stats = storage.remap_segments(pid, plan["mapping"], plan["rows"], _remap_args(plan))
                    log.info("upgrade remapped segment ids for %s: %s", pid, stats)
                # 서재 제목이 분석으로 정한 것 그대로였으면(사용자가 고치지 않음) 새 분석의 제목으로('2022-01-0951 Published …'가 붙던 SAE 제목)
                paper = storage.get_paper(pid) or {}
                retitle = {"title": result["title"][:300]} if result.get("title") and cur.get("title") and paper.get("title") == cur["title"] != result["title"] else {}
                storage.update_paper(pid, analysis_version=result["version"], pages=result["pageCount"], **retitle)
                job.progress(1, 1, i18n.msg("layout.done"))
                log.info(
                    "re-analysis adopted for %s (kept %d, moved %d, to retranslate %d: %s)",
                    pid, plan["kept"], plan["migrated"], plan["stale"], ",".join(plan["stale_ids"]),
                )
                return {"adopted": True, "stale": plan["stale"]}
            log.info("re-analysis not adopted for %s (lost %d, to retranslate %d)", pid, max(lost, plan["lost"]), plan["stale"])
        n = await loop.run_in_executor(None, lambda: pdf_analyze.merge_layout(cur, result, path))
        if not busy:
            cur["upgradeTried"] = pdf_analyze.ANALYSIS_VERSION
        storage.save_structure(pid, cur)
        job.progress(1, 1, i18n.msg("layout.overlay_ready"))
        log.info("layout info merged for %s: %d blocks", pid, n)
        return {"matched": n}

    return jobs.start("layout", pid, i18n.msg("layout.title"), work)


# ---------------------------------------------------------------------------
# 기본 정보·설정
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def health():
    return {"ok": True, "app": "PaperLens", "version": __version__, "layout": pdf_analyze.layout_status()}


def engine_status(s: dict, refresh: bool = False) -> dict:
    if ai.engine_of(s) == "gemini":  # 웹 체험판: 서버의 Gemini API 키
        return {"engine": "gemini", "ready": bool(ai.gemini.api_key())}
    if ai.engine_of(s) == "api":
        k = secret_store.key_status()
        return {"engine": "api", "ready": k["configured"], "key": k}
    st = cc_engine.status((s.get("claudeCode") or {}).get("path", ""), refresh=refresh)
    return {
        "engine": "claude_code",
        "ready": bool(st["installed"] and st["subscription"]),
        "claudeCode": st,
        "rateLimit": cc_engine.rate_summary(),
    }


def settings_view(refresh: bool = False) -> dict:
    s = config.load_settings()
    return {
        "settings": s,
        "outputLang": langs.output_lang(s),  # 'auto'를 푼 지금 출력 언어
        "engineStatus": engine_status(s, refresh),
        "engineDefaults": config.ENGINE_DEFAULTS,
        "key": secret_store.key_status(),
        "dataDir": "" if config.DEMO else str(config.DATA_DIR),  # 체험판: 서버 경로와 전체 자료 크기는 알리지 않는다
        "dataBytes": 0 if config.DEMO else storage.data_size(),
        "platform": platform.system(),
        "version": __version__,
        "layout": pdf_analyze.layout_status(),  # 새 논문을 분석할 모델(분석 정보 탭의 '최신 모델로 다시 분석')
    }


@app.get("/api/demo")
async def demo_status():
    """웹 체험판의 한도와 쓴 양(화면의 체험판 띠). 내 컴퓨터 앱이면 {"demo": false}"""
    return demo.status(storage) if config.DEMO else {"demo": False}


@app.get("/api/settings")
async def get_settings(refresh: bool = False):
    return await asyncio.to_thread(settings_view, refresh)


@app.put("/api/settings")
async def put_settings(body: dict):
    allowed = {k: body[k] for k in ("engine", "claudeCode", "models", "effort", "translation", "prices", "uiLanguage", "outputLanguage") if k in body}
    config.save_settings(allowed)
    return await asyncio.to_thread(settings_view, True)


@app.post("/api/engine/test")
async def test_engine():
    """실제로 아주 짧은 요청을 한 번 보내 연결을 확인한다(사용량은 극히 적음)."""
    s = config.load_settings()
    t0 = time.time()
    try:
        if ai.engine_of(s) == "api":
            models = await ai.list_models()
            return {"ok": True, "detail": i18n.msg("engine.api_ok", n=len(models)), "ms": int((time.time() - t0) * 1000)}
        exe = await asyncio.to_thread(ai.ensure_ready, s)
        final = await cc_engine.run_final(exe, s["models"].get("qa") or "sonnet", "low", "Reply with exactly the two letters OK and nothing else.", "ping", timeout=180)
        parts = [i18n.msg("engine.reply", text=final["text"].strip()[:40]), i18n.msg("engine.model", model=final.get("model") or "?")]
        rl = final.get("rateLimit") or {}
        if rl:
            kinds = {k: i18n.msg(f"engine.limit.{k}") for k in ("five_hour", "seven_day", "seven_day_opus")}
            kind = kinds.get(str(rl.get("rateLimitType")), str(rl.get("rateLimitType") or i18n.msg("engine.limit.other")))
            states = {k: i18n.msg(f"engine.state.{k}") for k in ("allowed", "allowed_warning", "rejected")}
            state = states.get(str(rl.get("status")), str(rl.get("status") or "?"))
            parts.append(i18n.msg("engine.subscription", kind=kind, state=state))
            summ = cc_engine.rate_summary() or {}
            for key, label in (("fiveHour", i18n.msg("engine.window.five_hour")), ("sevenDay", i18n.msg("engine.window.seven_day"))):
                u = (summ.get(key) or {}).get("utilization")
                if isinstance(u, (int, float)):
                    parts.append(i18n.msg("engine.used", label=label, pct=round(u * 100)))
        if final.get("keySource") not in (None, "none"):
            parts.append(i18n.msg("engine.auth_source", source=final.get("keySource")))
        return {
            "ok": True,
            "detail": " · ".join(parts),
            "ms": int((time.time() - t0) * 1000),
            "usage": final["usage"],
            "rateLimit": cc_engine.rate_summary(),
        }
    except (ai.AIError, cc_engine.CCError) as e:
        return {"ok": False, "detail": str(e), "ms": int((time.time() - t0) * 1000), **({"code": e.code} if e.code else {})}


@app.post("/api/settings/api-key")
async def save_api_key(body: dict):
    key = str(body.get("key") or "")
    try:
        secret_store.save_key(key)
    except secret_store.SecretError as e:
        err(400, str(e))
    finally:
        key = ""  # noqa: F841 - 메모리에서 빨리 버림
    ai.reset_client()
    test = await _test_connection()
    return {"key": secret_store.key_status(), "test": test}


@app.delete("/api/settings/api-key")
async def delete_api_key():
    secret_store.delete_key()
    ai.reset_client()
    return {"key": secret_store.key_status()}


async def _test_connection() -> dict:
    try:
        models = await ai.list_models()
        return {"ok": True, "models": models}
    except ai.AIError as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/models")
async def models():
    s = config.load_settings()
    if ai.engine_of(s) == "claude_code":
        return {"models": await ai.list_models(s), "error": None}
    key, _ = secret_store.get_key()
    if not key:
        return {"models": [], "error": i18n.msg("settings.no_api_key")}
    t = await _test_connection()
    return {"models": t.get("models", []), "error": t.get("error")}


@app.get("/api/usage")
async def usage_all():
    return storage.usage_summary()


@app.delete("/api/data")
async def delete_all_data(includeKey: bool = False, includeSettings: bool = False):
    for j in list(jobs.jobs.values()):
        jobs.cancel(j.id)
    _docs.drop_all()
    storage.delete_all()
    cc_engine.delete_prompts()
    if includeKey:
        secret_store.delete_key()
        ai.reset_client()
    if includeSettings and config.SETTINGS_PATH.exists():
        config.SETTINGS_PATH.unlink()
    return settings_view()


# ---------------------------------------------------------------------------
# 파일 탐색기에서 PDF를 PaperLens로 열기(윈도우)
# ---------------------------------------------------------------------------


@app.get("/api/system/pdf-open")
async def pdf_open_status():
    try:
        return winassoc.status()
    except OSError as e:
        return {"supported": winassoc.SUPPORTED, "error": i18n.msg("system.registry_read_failed", error=e)}


@app.post("/api/system/pdf-open")
async def pdf_open_action(body: dict):
    action = str(body.get("action") or "")
    try:
        if action == "install":
            return winassoc.install()
        if action == "uninstall":
            return winassoc.uninstall()
        if action == "defaults":
            winassoc.open_default_apps()
            return winassoc.status()
    except RuntimeError as e:
        err(400, str(e))
    except OSError as e:
        err(500, i18n.msg("system.registry_write_failed", error=e))
    err(400, i18n.msg("system.unknown_action"))


# ---------------------------------------------------------------------------
# 논문
# ---------------------------------------------------------------------------


@app.get("/api/papers")
async def list_papers(lang: Optional[str] = None):
    lg = out_lang(lang)
    papers = [with_lang(p, lg) for p in storage.list_papers(lg, demo.VISITOR.get() if config.DEMO else None)]
    # 학술지 이름·약어를 아직 안 찾은 논문(새로 올린 것, 이 칸이 생기기 전 논문): PDF에서 찾아 적어 둔다(AI 안 씀, 한 편에 수십 ms)
    for p in papers:
        if p["journalAbbr"] is None and p["status"] == "ready":
            p["journal"], p["journalAbbr"] = await asyncio.to_thread(journal.from_path, storage.pdf_path(p["id"]))
            storage.update_paper(p["id"], journal=p["journal"], journal_abbr=p["journalAbbr"])
    running = {}
    for j in jobs.jobs.values():
        if j.status == "running":
            running.setdefault(j.paper_id, []).append(j.to_dict())
    for p in papers:
        p["jobs"] = running.get(p["id"], [])
    batch = jobs.for_paper(SUMMARY_BATCH)  # 요약 한꺼번에 만들기: 도는 중이거나 방금 끝난 것
    if config.DEMO:  # 폴더·일괄 요약은 모두가 함께 쓰는 것이라 체험판에서는 보이지 않는다(그 API도 막혀 있다)
        return {"papers": papers, "folders": [], "batch": None}
    return {"papers": papers, "folders": storage.list_folders(), "batch": batch[-1].to_dict() if batch else None}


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
    paper, created = storage.add_paper(data, filename, source_url, owner)
    job = None
    if created or paper["status"] == "error":
        job = start_analysis(paper["id"]).to_dict()
    return {"paper": storage.get_paper(paper["id"]), "created": created, "job": job}


@app.post("/api/papers")
async def upload_paper(request: Request, file: UploadFile = File(...), source_url: str = Form(""), open_in_app: str = Form("")):
    data = await file.read(MAX_PDF_BYTES + 1)
    name = Path(file.filename or "paper.pdf").name
    if config.DEMO:
        _check_pdf_bytes(data)  # 잘못된 파일은 한도에 세지 않는다
        demo.charge(storage, request, "upload")
    out = _register(data, name, source_url=source_url, owner=demo.VISITOR.get())
    # 크롬 확장이 보낸 open_in_app=1: 크롬·엣지에 설치한 PaperLens 앱 창에서 연다. 앱이 없으면 opened=False라 확장이 탭으로 연다
    # 체험판에서는 서버 컴퓨터에 창을 띄우게 되므로 열지 않는다
    out["opened"] = open_in_app == "1" and not config.DEMO and app_window.open_url(f"http://{config.HOST}:{config.PORT}/#/paper/{out['paper']['id']}", browser_fallback=False)
    return out


def _https_context():
    """맥의 python.org 파이썬은 맥의 인증서 목록을 쓰지 않아('Install Certificates'를 따로 실행해야 함) https 내려받기가
    CERTIFICATE_VERIFY_FAILED로 실패한다. 맥에서는 truststore로 맥 키체인의 인증서를 쓴다. 윈도우는 그대로."""
    if sys.platform != "darwin":
        return None
    try:
        import ssl

        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return None


def _normalize_url(url: str) -> str:
    url = url.strip()
    m = re.match(r"^https?://(www\.)?arxiv\.org/(abs|pdf)/([^?#]+?)(\.pdf)?/?$", url)
    if m:
        return f"https://arxiv.org/pdf/{m.group(3)}"
    return url


@app.post("/api/papers/import-url")
async def import_url(body: dict):
    url = _normalize_url(str(body.get("url") or ""))
    pu = urllib.parse.urlparse(url)
    if pu.scheme not in ("http", "https") or not pu.netloc:
        err(400, i18n.msg("import.need_url"))
    host = (pu.hostname or "").lower()
    if host in ("localhost",) or host.startswith("127.") or host.startswith("0.") or host == "::1":
        err(400, i18n.msg("import.blocked_url"))

    def fetch():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PaperLens local paper reader)"})
        with urllib.request.urlopen(req, timeout=60, context=_https_context()) as r:
            data = r.read(MAX_PDF_BYTES + 1)
            final = r.geturl()
        return data, final

    try:
        data, final = await asyncio.to_thread(fetch)
    except Exception as e:
        err(400, i18n.msg("import.download_failed", error=e))
    name = Path(urllib.parse.urlparse(final).path).name or "paper"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return _register(data, name, source_url=url)


@app.get("/api/papers/{pid}")
async def get_paper(pid: str, lang: Optional[str] = None):
    p = with_lang(get_paper_or_404(pid), out_lang(lang))
    return {"paper": p, "jobs": [j.to_dict() for j in jobs.for_paper(pid)]}


@app.post("/api/papers/{pid}/opened")
async def paper_opened(pid: str):
    get_paper_or_404(pid)
    storage.update_paper(pid, opened_at=time.time())
    return {"ok": True}


@app.put("/api/papers/{pid}/position")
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
    storage.update_paper(pid, position=pos)
    return {"ok": True}


@app.delete("/api/papers/{pid}")
async def delete_paper(pid: str):
    get_paper_or_404(pid)
    jobs.cancel_paper(pid)
    await asyncio.sleep(0.05)
    _docs.drop(pid)
    # 이 논문이 든 여러 논문 대화는 남긴다(논문은 '지운 논문'으로 보인다). 논문 내용이 든 그 대화의 프롬프트 파일만 지운다
    for cid in storage.chats_with_paper(pid):
        cc_engine.delete_prompts(f"chat{cid}")
    storage.delete_paper(pid)
    cc_engine.delete_prompts(pid)
    return {"ok": True}


@app.post("/api/papers/{pid}/reanalyze")
async def reanalyze(pid: str, force: bool = False, latest: bool = False):
    get_paper_or_404(pid)
    # 모델 파일이 없으면 analyze_for가 예전 모델로 분석해 버리므로 옮기기 전에 막는다
    # shortcut: 파일이 있는데 깨진 경우(sha256 다름)는 여기서 못 막아 예전 모델 결과가 나올 수 있음, 그런 일이 보이면 analyze_for에 latest를 넘겨 막기
    if latest and pdf_analyze.layout_status().get("ready") is False:
        err(409, i18n.msg("analyze.no_model"))
    return {"job": start_analysis(pid, force, latest).to_dict()}


# ---------------------------------------------------------------------------
# 폴더(서재 정리). 폴더를 지워도 논문은 남고 '폴더 없음'으로 돌아간다.
# ---------------------------------------------------------------------------


def _folder_name(body: dict) -> str:
    name = " ".join(str(body.get("name") or "").split())[:60]
    if not name:
        err(400, i18n.msg("folder.need_name"))
    return name


def _get_folder_or_404(fid: int) -> dict:
    if not isinstance(fid, int) or isinstance(fid, bool):
        err(400, i18n.msg("folder.bad_id"))
    f = storage.get_folder(fid)
    if not f:
        err(404, i18n.msg("folder.not_found"))
    return f


@app.post("/api/folders")
async def add_folder(body: dict):
    """새 폴더: {"name": 이름, "parent": 폴더 번호(그 안에 만든다, 없거나 null이면 맨 위)}"""
    name = _folder_name(body)
    parent = body.get("parent")
    if parent is not None:
        _get_folder_or_404(parent)
    try:
        fid = storage.add_folder(name, parent)
    except sqlite3.IntegrityError:
        err(409, i18n.msg("folder.exists", name=name))
    return {"folder": storage.get_folder(fid), "folders": storage.list_folders()}


@app.put("/api/folders/order")
async def reorder_folders(body: dict):
    """폴더 차례 바꾸기: {"ids": [있는 폴더 번호 전부, 보일 차례로]}"""
    ids = body.get("ids")
    have = {f["id"] for f in storage.list_folders()}
    if not isinstance(ids, list) or any(not isinstance(i, int) or isinstance(i, bool) for i in ids) or len(set(ids)) != len(ids) or set(ids) != have:
        err(400, i18n.msg("folder.bad_order"))
    storage.reorder_folders(ids)
    return {"folders": storage.list_folders()}


@app.put("/api/folders/{fid}")
async def rename_folder(fid: int, body: dict):
    _get_folder_or_404(fid)
    name = _folder_name(body)
    try:
        storage.rename_folder(fid, name)
    except sqlite3.IntegrityError:
        err(409, i18n.msg("folder.exists", name=name))
    return {"folders": storage.list_folders()}


@app.put("/api/folders/{fid}/parent")
async def move_folder(fid: int, body: dict):
    """폴더 옮기기: {"parent": 폴더 번호 또는 null(맨 위)}. 새 부모 안의 맨 뒤로. 자기나 자기 하위 폴더 안으로는 못 옮긴다"""
    f = _get_folder_or_404(fid)
    if "parent" not in body:
        err(400, i18n.msg("folder.no_target"))
    parent = body["parent"]
    if parent is not None:
        _get_folder_or_404(parent)
        if parent in storage.folder_subtree(fid):
            err(400, i18n.msg("folder.into_self"))
    if parent != f["parentId"]:
        try:
            storage.move_folder(fid, parent)
        except sqlite3.IntegrityError:
            err(409, i18n.msg("folder.exists_at_target", name=f["name"]))
    return {"folders": storage.list_folders()}


@app.delete("/api/folders/{fid}")
async def delete_folder(fid: int):
    """폴더와 그 하위 폴더를 지운다(논문은 그 폴더들에서만 빠진다)"""
    _get_folder_or_404(fid)
    storage.delete_folder(fid)
    return {"folders": storage.list_folders()}


@app.put("/api/papers/{pid}/folders")
async def set_paper_folders(pid: str, body: dict):
    """논문이 든 폴더들: {"folders": [폴더 번호…]}(빈 목록은 '폴더 없음')"""
    get_paper_or_404(pid)
    fids = body.get("folders")
    if not isinstance(fids, list):
        err(400, i18n.msg("folder.bad_list"))
    for fid in fids:
        _get_folder_or_404(fid)
    storage.set_paper_folders(pid, list(dict.fromkeys(fids)))
    return {"paper": storage.get_paper(pid)}


@app.put("/api/papers/{pid}/folder")
async def set_paper_folder(pid: str, body: dict):
    """예전 화면의 '폴더로 옮기기': {"folder": 번호 또는 null}. 다른 폴더에서는 빠지고 이 폴더 하나에만 든다"""
    get_paper_or_404(pid)
    fid = body.get("folder")
    if fid is not None:
        _get_folder_or_404(fid)
    storage.set_paper_folders(pid, [fid] if fid is not None else [])
    return {"paper": storage.get_paper(pid)}


@app.put("/api/papers/{pid}/must-read")
async def set_paper_must_read(pid: str, body: dict):
    """꼭 읽을 논문(별표): {"on": true|false}. 읽은 논문에 별표를 하면 안 읽음으로 돌린다"""
    paper = get_paper_or_404(pid)
    on = body.get("on")
    if not isinstance(on, bool):
        err(400, i18n.msg("paper.bad_must_read"))
    if on and paper["readState"] == "read":
        storage.update_paper(pid, must_read=1, read_state="unread")
    else:
        storage.update_paper(pid, must_read=int(on))
    return {"paper": storage.get_paper(pid)}


@app.put("/api/papers/{pid}/read")
async def set_paper_read(pid: str, body: dict):
    get_paper_or_404(pid)
    state = body.get("state")
    if state not in ("unread", "reading", "read"):
        err(400, i18n.msg("paper.bad_read_state"))
    if state == "read":
        storage.update_paper(pid, read_state=state, must_read=0)  # 다 읽으면 꼭 읽을 논문 표시는 지운다(안 읽음으로 돌려도 다시 생기지 않음)
    else:
        storage.update_paper(pid, read_state=state)
    return {"paper": storage.get_paper(pid)}


@app.put("/api/papers/{pid}/title")
async def set_paper_title(pid: str, body: dict):
    """분석기가 제목을 잘못 잡았을 때 직접 고친다. AI에 주는 제목(structure)도 같이 고치고, 다시 분석해도 지킨다"""
    paper = get_paper_or_404(pid)
    if paper["status"] == "analyzing":
        err(409, i18n.msg("paper.title_while_analyzing"))
    title = " ".join(str(body.get("title") or "").split())[:300]
    if not title:
        err(400, i18n.msg("paper.need_title"))
    s = storage.load_structure(pid)
    if s:
        s["title"], s["titleEdited"] = title, True
        storage.save_structure(pid, s)
    storage.update_paper(pid, title=title)
    return {"paper": storage.get_paper(pid)}


_abstract_cache: dict[str, tuple[str, str]] = {}  # 논문 번호 → (structure.json 수정 시각·크기, 앞부분 1500자)


def _abstract_start(pid: str, limit: int = 1500) -> str:
    """폴더 제안·관련 논문 찾기에 쓰는 논문 앞부분: 초록, 없으면 본문 첫 문단들.
    서재의 모든 논문을 볼 때가 있어, 분석 결과가 바뀌기 전까지는 메모리에 둔 것을 쓴다."""
    try:
        st = storage.structure_path(pid).stat()
        stamp = f"{st.st_mtime_ns}-{st.st_size}"
    except OSError:
        return ""
    got = _abstract_cache.get(pid)
    if not got or got[0] != stamp:
        segs = (storage.load_structure(pid) or {}).get("segments", [])
        picked = [s for s in segs if s.get("kind") == "abstract"] or [s for s in segs if s.get("kind") == "text"]
        text = " ".join(re.sub(r"<[^>]+>", "", s.get("plain") or s.get("text") or "") for s in picked)
        got = _abstract_cache[pid] = (stamp, re.sub(r"\s+", " ", text).strip()[:1500])
    return got[1][:limit]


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
    folders = storage.list_folders()
    if not folders:
        err(400, i18n.msg("folder.none_yet"))
    return folders


@app.post("/api/papers/{pid}/folder-suggestion")
async def suggest_paper_folder(pid: str):
    """PaperLens 제안: 있는 폴더 중 이 논문에 맞는 곳을 AI(가장 빠른 모델)가 고른다. 옮기지는 않는다."""
    get_paper_or_404(pid)
    folders = _folders_or_400()
    papers = storage.list_papers()
    me = next(p for p in papers if p["id"] == pid)
    abstract = await asyncio.to_thread(_abstract_start, pid)
    text = "<paper>\n" + "\n".join(_paper_lines(me, abstract)) + "\n</paper>\n\n" + _folders_text(folders, papers, {pid})
    try:
        return await ai.suggest_folder(storage, pid, text, {f["id"] for f in folders}, config.load_settings())
    except ai.AIError as e:
        err(502, str(e), e.code)


FOLDER_BATCH = 30  # 한 번에 AI에 묻는 논문 수(답이 길어져 너무 느려지지 않도록)


@app.post("/api/folder-suggestions")
async def suggest_folders(body: dict):
    """여러 논문(서재 '폴더 없음'의 논문들)의 폴더 제안을 한꺼번에. 30편씩 한 번에 묻는다. 옮기지는 않는다.
    결과 {"suggestions": {논문 번호: {"folder", "reason"}}}. 답이 빠진 논문은 들어 있지 않다."""
    chosen = set(_id_list(body.get("ids")))
    if not chosen:
        err(400, i18n.msg("folder.pick_papers"))
    folders = _folders_or_400()
    papers = storage.list_papers()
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
            got = await ai.suggest_folders(storage, "<papers>\n" + "\n".join(blocks) + "\n</papers>\n\n" + folders_text, len(part), valid, settings)
        except ai.AIError as e:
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
    segs = (storage.load_structure(pid) or {}).get("segments", [])
    head = " | ".join(re.sub(r"<[^>]+>", "", g.get("plain") or "") for g in segs if g.get("page") == 1 and g.get("kind") in ("meta", "authors"))
    lines = [f"Page 1 header and author lines: {head[:900]}"] if head.strip() else []
    try:
        with pymupdf.open(storage.pdf_path(pid)) as doc:
            md = doc.metadata or {}
            t = re.sub(r"\s+", " ", doc[0].get_text()).strip() if doc.page_count else ""
    except Exception:
        return lines
    text = t if len(t) <= 1100 else t[:700] + " … " + t[-400:]
    info = "; ".join(f"{k}: {md[k][:200]}" for k in ("author", "subject") if md.get(k))
    return lines + [f"Page 1 text (start … end): {text}" + (f" [PDF info] {info}" if info else "")]


@app.post("/api/method-names")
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
            for p in storage.list_papers()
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
                got = await ai.name_methods(storage, "<papers>\n" + "\n".join(blocks) + "\n</papers>", len(part), settings)
            except ai.AIError as e:
                if not out:
                    err(502, str(e), e.code)
                break
            for n, p in enumerate(part, 1):
                if n in got:  # 답에 빠진 논문은 적지 않아 다음에 서재를 열 때 다시 묻는다
                    have = {"method": p["method"], "keywords": p["topKeywords"], "authors": p["authors"], "year": p["year"]}
                    row = {k: got[n][k] if v is None else v for k, v in have.items()}
                    out[p["id"]] = row
                    storage.update_paper(p["id"], method=row["method"], top_keywords=row["keywords"], authors=row["authors"], pub_year=row["year"])
    return {"methods": out}


# ---------------------------------------------------------------------------
# 여러 논문 대화(서재의 '여러 논문 대화' 탭): 폴더 하나나 고른 논문들을 근거로 묻고 답한다
# ---------------------------------------------------------------------------


def _auto_chat_title(ch: dict) -> str:
    live = [p for p in ch["papers"] if not p["removed"]]
    folder = storage.get_folder(ch["folderId"]) if ch["folderId"] else None
    # 폴더 이름('부모 / 자식')은 대화의 논문이 모두 그 폴더(하위 폴더 포함)에 있을 때만 쓴다(다른 폴더의 논문을 더하면 논문 제목으로)
    sub = storage.folder_subtree(folder["id"]) if folder else set()
    if folder and not all(sub.intersection((storage.get_paper(p["id"]) or {}).get("folderIds", [])) for p in live if not p["missing"]):
        folder = None
    return chats.make_title([p["title"] for p in live], folder["path"] if folder else "")


def _fresh_title(ch: dict) -> dict:
    """논문 제목으로 지은 이름은 논문이 바뀌거나 분석이 끝나 제목이 바뀌면 다시 짓는다(사용자가 지은 이름은 그대로)"""
    if ch["titleAuto"]:
        t = _auto_chat_title(ch)
        if t != ch["title"]:
            storage.update_chat(ch["id"], t, True)
            ch["title"] = t
    return ch


def _get_chat_or_404(cid: int) -> dict:
    ch = storage.get_chat(cid)
    if not ch:
        err(404, i18n.msg("chat.not_found"))
    return _fresh_title(ch)


def _id_list(v) -> list[str]:
    return list(dict.fromkeys(x for x in v if isinstance(x, str))) if isinstance(v, list) else []


@app.get("/api/chats")
async def list_chats():
    return {"chats": [_fresh_title(ch) for ch in storage.list_chats()]}


@app.post("/api/chats")
async def add_chat(body: dict):
    """새 대화: {"folder": 폴더 번호} 이면 그 폴더의 논문 전부, {"papers": [논문 번호…]} 이면 고른 논문들(고른 차례로)"""
    folder = body.get("folder")
    if folder is not None:
        _get_folder_or_404(folder)
    if "papers" in body:
        if not isinstance(body["papers"], list):
            err(400, i18n.msg("chat.bad_papers"))
        picked = [p for pid in _id_list(body["papers"]) if re.fullmatch(r"[0-9a-f]{8,64}", pid) and (p := storage.get_paper(pid))]
    elif folder is not None:
        picked = _papers_in(folder)
    else:
        err(400, i18n.msg("chat.pick_source"))
    if not picked:
        err(400, i18n.msg("chat.no_papers"))
    if len(picked) > chats.MAX_PAPERS:
        err(400, i18n.msg("chat.too_many_start", max=chats.MAX_PAPERS, n=len(picked)))
    title = " ".join(str(body.get("title") or "").split())[:80]
    cid = storage.add_chat(title or i18n.msg("chat.new_title"), not title, folder, [(p["id"], p["title"] or "") for p in picked])
    return {"chat": _get_chat_or_404(cid)}


@app.get("/api/chats/{cid}")
async def get_chat(cid: int):
    ch = _get_chat_or_404(cid)
    return {"chat": ch, "messages": storage.get_chat_messages(cid)}


@app.put("/api/chats/{cid}")
async def rename_chat(cid: int, body: dict):
    """이름 바꾸기. 빈 이름이면 다시 논문 제목으로 짓는다"""
    ch = _get_chat_or_404(cid)
    title = " ".join(str(body.get("title") or "").split())[:80]
    storage.update_chat(cid, title or _auto_chat_title(ch), not title)
    return {"chat": _get_chat_or_404(cid)}


@app.put("/api/chats/{cid}/papers")
async def chat_papers(cid: int, body: dict):
    """대화에 논문을 더하거나 뺀다: {"add": [...], "remove": [...]}. 뺀 논문의 예전 답 근거 표시는 그대로 남는다"""
    ch = _get_chat_or_404(cid)
    add = [(pid, p["title"] or "") for pid in _id_list(body.get("add")) if re.fullmatch(r"[0-9a-f]{8,64}", pid) and (p := storage.get_paper(pid))]
    remove = set(_id_list(body.get("remove")))
    live = {p["id"] for p in ch["papers"] if not p["removed"]} | {pid for pid, _ in add}
    live -= remove
    if not live:
        err(400, i18n.msg("chat.need_one"))
    if len(live) > chats.MAX_PAPERS:
        err(400, i18n.msg("chat.too_many", max=chats.MAX_PAPERS))
    storage.set_chat_papers(cid, add, remove)
    cc_engine.delete_prompts(f"chat{cid}")  # 논문이 바뀌면 예전 자료 파일은 다시 쓰지 않는다
    return {"chat": _get_chat_or_404(cid)}


@app.delete("/api/chats/{cid}")
async def delete_chat(cid: int):
    _get_chat_or_404(cid)
    storage.delete_chat(cid)
    cc_engine.delete_prompts(f"chat{cid}")
    return {"ok": True}


def _chat_materials(papers: list[dict], lang: str = "ko") -> list[dict]:
    """대화의 논문들(분석이 끝난 것)의 자료(chats.paper_material). 논문 키워드가 없으면 요약의 핵심 용어"""
    out = []
    for p in papers:
        s = storage.load_structure(p["id"])
        if not s:
            continue
        summary = summary_any(p["id"], lang)
        kw = storage.paper_keywords(p["id"]) or keywords.from_summary(summary)
        row = storage.get_paper(p["id"]) or {}
        paper = {"id": p["id"], "title": p["title"], "keywords": kw, "authors": row.get("authors"), "year": row.get("year")}
        out.append(chats.paper_material(p["n"], paper, s, summary, ai.rich_to_llm))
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


@app.post("/api/chats/{cid}/ask")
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
    await asyncio.to_thread(ai.ensure_subscription, settings)  # 로그인이 안 되어 있으면 시작 전에 알린다
    model, _effort = ai.multi_model(settings)
    if body.get("retry"):  # '다시 보내기': 마지막 둘이 이 질문과 실패한 답이면 그 둘을 지우고 다시 묻는다(질문이 겹쳐 쌓이지 않게)
        last = storage.get_chat_messages(cid, limit=2)
        if len(last) == 2 and last[0]["role"] == "user" and last[0]["content"] == question and last[1]["role"] == "assistant" and last[1]["payload"].get("error"):
            storage.delete_chat_messages(cid, [m["id"] for m in last])
    lang = langs.output_lang(settings)
    history = ai.multi_history_text(storage.get_chat_messages(cid, limit=24), lang=lang)
    user_id = storage.add_chat_message(cid, "user", question, {})

    async def gen():
        parts: list[str] = []
        final = None
        error = None
        info: list[dict] = []
        try:
            mats = await asyncio.to_thread(_chat_materials, ready, lang)
            text, info = chats.build_context(mats)
            skipped = [p["n"] for p in live if p["n"] not in {m["n"] for m in mats}]
            yield _sse({"type": "start", "userMessageId": user_id, "model": model, "context": info, "skipped": skipped, "pages": {str(m["n"]): m["pages"] for m in mats}})
            user_text = (history + "\n\n" if history else "") + f"{ai._tag(lang, 'question')} {question}"
            async for ev in ai.stream_multi_ask(storage, text, {m["n"]: m["ids"] for m in mats}, user_text, settings, f"chat{cid}"):
                if ev["type"] == "_final":
                    final = ev
                    final["cites"] = _chat_cites(ev["markdown"], mats)
                    continue
                if ev["type"] == "text":
                    parts.append(ev["text"])
                yield _sse(ev)
        except ai.AIError as e:
            error = str(e)
            yield _sse(_sse_error(e))
        except asyncio.CancelledError:
            partial = "".join(parts)
            stopped = i18n.msg("ask.stopped")
            storage.add_chat_message(cid, "assistant", (partial + "\n\n> " + stopped) if partial else stopped, {"model": model, "stopped": True, "context": info})
            raise
        except Exception as e:  # 예상 못 한 오류
            log.exception("chat ask failed")
            error = i18n.msg("ask.error", error=e)
            yield _sse({"type": "error", "message": error})
        if final is not None:
            md = final.get("markdown") or "".join(parts)
            payload = {"model": final.get("model") or model, "engine": "claude_code", "usage": final.get("usage"), "stop": final.get("stop"), "context": info, "cites": final["cites"]}
            mid = storage.add_chat_message(cid, "assistant", md, payload)
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "content": md, "payload": payload, "createdAt": time.time()}})
        elif error:
            mid = storage.add_chat_message(cid, "assistant", f"⚠️ {error}", {"error": True, "model": model})
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "content": f"⚠️ {error}", "payload": {"error": True}, "createdAt": time.time()}})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/chats/{cid}/related")
async def chat_related(cid: int):
    """서재 안에서 대화의 논문들과 관련된 다른 논문(제목·키워드·초록의 낱말이 겹치는 정도, AI 없음)과 바깥 검색에 쓸 검색어"""
    ch = _get_chat_or_404(cid)
    library = {p["id"]: p for p in storage.list_papers()}
    chosen = [library[p["id"]] for p in ch["papers"] if not p["removed"] and p["id"] in library]  # 대화 차례(검색어도 이 차례로)
    inside = {p["id"] for p in ch["papers"] if not p["removed"]}
    others = [p for p in library.values() if p["id"] not in inside and p["status"] == "ready"]
    abstracts = await asyncio.to_thread(lambda: {p["id"]: _abstract_start(p["id"]) for p in chosen + others})
    return {"library": chats.related_in_library(chosen, others, abstracts), "query": chats.suggest_query(chosen)}


@app.post("/api/related/search")
async def related_search(body: dict):
    """바깥 학술 검색(OpenAlex, 무료·키 없음). 사용자가 '찾기'를 누를 때만 이 검색어를 보낸다"""
    query = " ".join(str(body.get("query") or "").split())[:500]
    if not query:
        err(400, i18n.msg("search.need_query"))
    try:
        results = await asyncio.to_thread(chats.openalex_search, query, storage.list_papers(), _https_context())
    except chats.SearchError as e:
        err(502, str(e))
    return {"results": results, "source": "OpenAlex"}


# ---------------------------------------------------------------------------
# 여러 논문의 요약을 엑셀·Markdown으로
# ---------------------------------------------------------------------------

EXPORT_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "md": "text/markdown; charset=utf-8",
}


def _summary_file(papers: list[dict], with_folder: bool, fmt: str) -> bytes:
    """두 형식 모두 같은 줄 값(xlsx_export.paper_row)으로 만든다. 요약은 지금 출력 언어의 것, 없으면 다른 언어의 것"""
    names = {f["id"]: f["path"] for f in storage.list_folders()}
    lang = out_lang()
    rows = [
        xlsx_export.paper_row(p, summary_any(p["id"], lang), storage.load_structure(p["id"]), ", ".join(names[f] for f in p["folderIds"] if f in names))
        for p in papers
    ]
    return (md_export if fmt == "md" else xlsx_export).build(rows, with_folder)


def _papers_in(folder, lang: str = "ko") -> list[dict]:
    """서재에서 고른 범위의 논문: all, none(폴더 없음), star(꼭 읽을 논문), 폴더 번호(그 하위 폴더의 논문도)"""
    papers = storage.list_papers(lang)
    if folder == "all":
        return papers
    if folder == "none":
        return [p for p in papers if not p["folderIds"]]
    if folder == "star":
        return [p for p in papers if p["mustRead"]]
    _get_folder_or_404(folder)
    sub = storage.folder_subtree(folder)
    return [p for p in papers if sub.intersection(p["folderIds"])]


@app.post("/api/export/summaries")
async def export_summaries(body: dict):
    """서재에서 고른 논문들(ids)의 저장된 요약을 파일 하나로. format: xlsx(기본)|md. AI는 부르지 않는다. 논문 차례는 서재 목록 차례다."""
    fmt = body.get("format", "xlsx")
    if fmt not in ("xlsx", "md"):
        err(400, i18n.msg("export.bad_format"))
    chosen = set(_id_list(body.get("ids")))
    if not chosen:
        err(400, i18n.msg("export.pick_papers"))
    papers = [p for p in storage.list_papers() if p["id"] in chosen]
    if not papers:
        err(404, i18n.msg("paper.not_found"))
    data = await asyncio.to_thread(_summary_file, papers, len({tuple(p["folderIds"]) for p in papers}) > 1, fmt)
    return Response(data, media_type=EXPORT_TYPES[fmt])


@app.get("/api/papers/{pid}/pdf")
async def get_pdf(pid: str):
    get_paper_or_404(pid)
    return FileResponse(storage.pdf_path(pid), media_type="application/pdf", headers={"Cache-Control": "private, max-age=3600"})


@app.post("/api/papers/{pid}/export-pdf")
async def export_pdf(pid: str, body: dict):
    """번역본 PDF(겹쳐 보기 모양). 화면이 쪽마다 그린 상자·글자·수식 그림의 자리를 받아 원문 PDF 위에 그린다."""
    get_paper_or_404(pid)
    try:
        data = await asyncio.to_thread(pdf_export.build, storage.pdf_path(pid), body.get("pages"))
    except (ValueError, TypeError, KeyError):
        err(400, i18n.msg("export_pdf.bad_content"))
    except Exception as e:
        log.exception("PDF 내보내기 실패")
        err(500, i18n.msg("export_pdf.failed", error=e))
    return Response(data, media_type="application/pdf")


@app.get("/api/papers/{pid}/structure")
async def get_structure(pid: str):
    get_paper_or_404(pid)
    s = get_structure_or_409(pid)
    return JSONResponse(s)


@app.get("/api/papers/{pid}/crop")
async def crop(pid: str, page: int, x0: float, y0: float, x1: float, y1: float, dpi: int = 160, fit: bool = False):
    """fit: 노트의 그림·표. 자를 변에 그림이 걸치면 잘리지 않게 그 변을 옮긴다(_uncut)"""
    if pid != SAMPLE_ID:
        get_paper_or_404(pid)
    elif not SAMPLE_PDF.exists():
        err(404, i18n.msg("paper.not_found"))
    png = await asyncio.to_thread(render_crop, pid, page, (x0, y0, x1, y1), dpi, fit=fit)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


_INK = bytes(255 if v < 205 else 0 for v in range(256))  # 흰 종이·옅은 바탕은 0, 글자·선은 255


def _uncut(pg: "pymupdf.Page", rect: "pymupdf.Rect") -> "pymupdf.Rect":
    """분석 블록이 그림보다 좁은 PDF: 자를 변을 글자·선이 가로지르면 빈 띠가 나오는 데까지 그 변을 넓힌다.
    위·아래에 조금 걸친 글 줄은 남의 것(앞 문단, 다음 그림의 캡션)이라 안쪽 빈 띠까지 도로 줄인다."""
    z = 2  # pt마다 화소
    reach = (140, 60, 140, 60)  # 왼·위·오른·아래로 넓히는 한도(pt)
    area = pymupdf.Rect(rect.x0 - reach[0], rect.y0 - reach[1], rect.x1 + reach[2], rect.y1 + reach[3]) & pg.rect
    if max(area.width, area.height) > 2000:
        return rect  # 포스터처럼 큰 쪽은 살피는 그림이 수십 MB라 그대로 자른다
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=area, colorspace=pymupdf.csGRAY, alpha=False)
    ink, w, h, stride = pix.samples.translate(_INK), pix.width, pix.height, pix.stride
    origin = (pix.x, pix.y, pix.x, pix.y)
    edge = [round(v * z) - o for v, o in zip(rect, origin)]
    start = list(edge)

    def band(side: int, at: int) -> bytes:
        left, top, right, bottom = (max(0, v) for v in edge)
        if side % 2:
            return ink[at * stride + left : at * stride + min(right, w)]
        return ink[top * stride + at : min(bottom, h) * stride + at : stride]

    def blank(side: int, step: int, limit: int) -> Optional[int]:
        at, run, need = edge[side], 0, 3 if side % 2 else 6  # 빈 띠: 위·아래 1.5pt, 옆 3pt(단 사이보다 좁게)
        for _ in range(limit):
            at += step
            if not 0 <= at < (h if side % 2 else w):
                break
            run = 0 if 255 in band(side, at) else run + 1
            if run >= need:
                return at
        return None

    for _ in range(2):  # 옆을 넓히면 위·아래에 새로 걸치는 것이 있다
        for side, step in enumerate((-1, -1, 1, 1)):
            at = edge[side]
            if not 1 <= at < (h if side % 2 else w) - 1:
                continue
            if not any(a & b & c for a, b, c in zip(band(side, at - 1), band(side, at), band(side, at + 1))):
                continue  # 가로지르는 것 없음
            to = None
            if side % 2:
                to = blank(side, step, 4 * z)  # 바로 끝나는 것(표의 맨 아래 선)은 넣고
                if to is None:
                    to = blank(side, -step, min(12 * z, (edge[3] - edge[1]) // 3))  # 조금 걸친 남의 줄은 뺀다(낮은 영역이 없어지지 않게)
            if to is None:
                to = blank(side, step, reach[side] * z)
            if to is not None:
                edge[side] = to
    return pymupdf.Rect([v if a == b else (a + o) / z for v, a, b, o in zip(rect, edge, start, origin)]) & pg.rect


class _DocCache:
    """작은 그림(그림·표 잘라 내기, 글 속 수식 그림)을 많이 만들 때 PDF를 매번 새로 열지 않도록 최근 몇 개를 열어 둔다.
    PyMuPDF 문서는 여러 스레드가 동시에 쓰면 안 되므로 잠금 안에서만 쓴다."""

    def __init__(self, size: int = 3):
        self.size = size
        self.docs: "collections.OrderedDict[str, dict]" = collections.OrderedDict()
        self.lock = threading.Lock()

    def _get(self, pid: str) -> dict:
        ent = self.docs.get(pid)
        if ent is None:
            ent = {"doc": pymupdf.open(str(SAMPLE_PDF if pid == SAMPLE_ID else storage.pdf_path(pid))), "pages": {}}
            self.docs[pid] = ent
            while len(self.docs) > self.size:
                _, old = self.docs.popitem(last=False)
                try:
                    old["doc"].close()
                except Exception:
                    pass
        self.docs.move_to_end(pid)
        return ent

    def render(self, pid: str, page: int, nb: tuple, dpi: int, max_side: int, fit: bool = False) -> bytes:
        x0, y0, x1, y1 = nb
        with self.lock:
            ent = self._get(pid)
            doc = ent["doc"]
            if page < 1 or page > doc.page_count:
                err(400, i18n.msg("crop.bad_page"))
            pg = ent["pages"].get(page)
            if pg is None:
                pg = doc.load_page(page - 1)
                try:
                    pg.remove_rotation()
                except Exception:
                    pass
                ent["pages"][page] = pg
                if len(ent["pages"]) > 12:
                    ent["pages"].pop(next(iter(ent["pages"])))
            W, H = pg.rect.width, pg.rect.height
            rect = pymupdf.Rect(x0 * W, y0 * H, x1 * W, y1 * H)
            if fit:
                rect = _uncut(pg, rect)
            scale = dpi / 72.0
            longest = max(rect.width, rect.height) * scale
            if longest > max_side:
                scale = max_side / max(rect.width, rect.height)
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect, alpha=False)
            return pix.tobytes("png")

    def drop(self, pid: str) -> None:
        with self.lock:
            ent = self.docs.pop(pid, None)
            if ent:
                try:
                    ent["doc"].close()
                except Exception:
                    pass

    def drop_all(self) -> None:
        with self.lock:
            for ent in self.docs.values():
                try:
                    ent["doc"].close()
                except Exception:
                    pass
            self.docs.clear()


_docs = _DocCache()
# 화면의 체험용 샘플 논문(frontend/src/release.ts의 SAMPLE_PAPER_ID): DB에 없고 PDF는 화면 파일에 있다.
# 글·번역은 화면이 들고 있고, 서버는 번역 보기·노트의 그림 자르기(crop)만 해 준다
SAMPLE_ID = "sample"
SAMPLE_PDF = config.STATIC_DIR / "sample" / "kan.pdf"


def render_crop(pid: str, page: int, nb: tuple, dpi: int = 160, max_side: int = 1800, fit: bool = False) -> bytes:
    """정규화 좌표(0~1) 영역을 PNG로. 디스크에 캐시. fit이면 잘리는 변을 옮겨서(_uncut)."""
    x0, y0, x1, y1 = [min(1.0, max(0.0, float(v))) for v in nb]
    if x1 - x0 < 0.002 or y1 - y0 < 0.002:
        err(400, i18n.msg("crop.too_small"))
    dpi = max(50, min(300, int(dpi)))
    if pid == SAMPLE_ID:  # 샘플은 data에 아무것도 남기지 않는다
        return _docs.render(pid, page, (x0, y0, x1, y1), dpi, max_side, fit)
    key = hashlib.sha1(f"{page}:{x0:.4f}:{y0:.4f}:{x1:.4f}:{y1:.4f}:{dpi}:{max_side}{':fit' if fit else ''}".encode()).hexdigest()[:20]
    cdir = storage.paper_dir(pid) / "crops"
    cdir.mkdir(exist_ok=True)
    cp = cdir / f"{key}.png"
    if cp.exists():
        return cp.read_bytes()
    png = _docs.render(pid, page, (x0, y0, x1, y1), dpi, max_side, fit)
    cp.write_bytes(png)
    return png


# 글 속 수식 그림: 작고 많으며 확대 비율마다 해상도가 달라 디스크 대신 메모리에 잠시 둔다
_mclip_cache: "collections.OrderedDict[str, bytes]" = collections.OrderedDict()
_mclip_bytes = 0
_mclip_lock = threading.Lock()


def render_mclip(pid: str, page: int, nb: tuple, dpi: int) -> bytes:
    global _mclip_bytes
    x0, y0, x1, y1 = [min(1.0, max(0.0, float(v))) for v in nb]
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        err(400, i18n.msg("crop.too_small"))
    dpi = max(72, min(800, int(dpi)))
    key = f"{pid}:{page}:{x0:.4f}:{y0:.4f}:{x1:.4f}:{y1:.4f}:{dpi}"
    with _mclip_lock:
        png = _mclip_cache.get(key)
        if png is not None:
            _mclip_cache.move_to_end(key)
            return png
    png = _docs.render(pid, page, (x0, y0, x1, y1), dpi, 1600)
    with _mclip_lock:
        _mclip_cache[key] = png
        _mclip_bytes += len(png)
        while _mclip_bytes > 48 * 1024 * 1024 and _mclip_cache:
            _, old = _mclip_cache.popitem(last=False)
            _mclip_bytes -= len(old)
    return png


@app.get("/api/papers/{pid}/mclip")
async def mclip(pid: str, page: int, x0: float, y0: float, x1: float, y1: float, dpi: int = 200):
    """글 속 수식 한 조각을 원문 그대로 그린 그림(겹쳐 보기·번역 칸에서 글자 대신 보여 준다)"""
    get_paper_or_404(pid)
    png = await asyncio.to_thread(render_mclip, pid, page, (x0, y0, x1, y1), dpi)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=604800"})


# ---------------------------------------------------------------------------
# 번역
# ---------------------------------------------------------------------------


@app.get("/api/papers/{pid}/translations")
async def get_translations(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    lg = out_lang(lang)
    s = storage.load_structure(pid)
    tr = storage.get_translations(pid, lg)
    items = {}
    stale = 0
    if s:
        segs = {seg["id"]: seg for seg in s["segments"] if seg.get("translatable")}
        hashes = {sid: ai.src_hash(seg) for sid, seg in segs.items()}
        for sid, t in tr.items():
            if sid in hashes:
                is_stale = t["hash"] != hashes[sid]
                stale += int(is_stale)
                items[sid] = {"ko": ai.shown_ko(segs[sid], t["ko"]), "model": t["model"], "at": t["at"], "stale": is_stale}
        total = len(hashes)
    else:
        total = 0
    running = [j.to_dict() for j in jobs.active(pid, "translate")]
    return {
        "items": items,
        "total": total,
        "translated": len(items) - stale,
        "job": running[0] if running else None,
        "lang": lg,
        "langs": storage.translation_langs(pid),  # 번역이 있는 언어들
    }


@app.post("/api/papers/{pid}/translate")
async def translate(pid: str, body: dict, request: Request):
    paper = get_paper_or_404(pid)
    s = get_structure_or_409(pid)
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(ai.ensure_ready, settings)  # 로그인/키 확인
    # 도는 번역을 다시 누른 것은 세지 않는다(같은 작업을 돌려준다)
    event = None if jobs.active(pid, "translate") else demo.charge(storage, request, "translate")
    pages = body.get("pages")
    pages = [int(p) for p in pages] if isinstance(pages, list) and pages else None
    job = _start_translation(paper, s, settings, bool(body.get("force")), pages)
    demo.refund_if_failed(storage, job, event)
    return {"job": job.to_dict()}


def _start_translation(paper: dict, structure: dict, settings: dict, force: bool = False, pages: Optional[list[int]] = None):
    async def work(job):
        return await ai.run_translation(job, storage, paper, structure, settings, force=force, pages=pages)

    return jobs.start("translate", paper["id"], i18n.msg("translate.title"), work)


@app.delete("/api/papers/{pid}/translations")
async def clear_translations(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    jobs.cancel_paper(pid)
    storage.clear_translations(pid, out_lang(lang))
    return {"ok": True}


# ---------------------------------------------------------------------------
# 형광펜·포스트잇 메모·노트(AI를 쓰지 않는다. 논문을 지우면 함께 지워진다)
# ---------------------------------------------------------------------------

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
    m = storage.get_mark(pid, mid)
    if not m:
        err(404, i18n.msg("mark.not_found"))
    return m


@app.get("/api/papers/{pid}/marks")
async def get_marks(pid: str):
    get_paper_or_404(pid)
    return {"marks": storage.list_marks(pid), "note": storage.get_note(pid)}


@app.post("/api/papers/{pid}/marks")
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
        if not storage.q("SELECT 1 FROM messages WHERE id=? AND paper_id=? AND role='user'", (msg, pid)):
            err(400, i18n.msg("mark.question_not_found"))
        anchor["msg"] = msg
    mid = storage.add_mark(pid, kind, fields, anchor, str(body.get("quote") or "")[:4000])
    return {"mark": storage.get_mark(pid, mid)}


@app.put("/api/papers/{pid}/marks/{mid}")
async def update_mark(pid: str, mid: int, body: dict):
    """색·메모 내용·자리(메모를 끌어 옮김)·접기를 바꾼다. 칠한 자리는 바꾸지 않는다(지우고 다시 칠한다)"""
    paper = get_paper_or_404(pid)
    m = _mark_or_404(pid, mid)
    fields = _mark_fields(body, paper["pages"], new=False)
    if m["kind"] in PAINT_KINDS:
        fields.pop("folded", None)
    if fields:
        storage.update_mark(mid, fields)
    return {"mark": storage.get_mark(pid, mid)}


def _segs_under(structure: dict, rects: list) -> list[dict]:
    """원문에서 고른 글의 네모들([쪽, x0, y0, x1, y1], 쪽 비율)의 가운데가 든 본문 블록의 문단들(문단 차례대로).
    머리말·꼬리말·여백 블록은 뺀다(frontend/src/marks.ts의 SKIP_KINDS)"""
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


@app.post("/api/papers/{pid}/marks/{mid}/ko-pair")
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
    tr = storage.get_translations(pid, lang)
    todo = [(s, tr[s["id"]]["ko"]) for s in _segs_under(structure, m["rects"]) if (tr.get(s["id"]) or {}).get("ko")]
    settings = dict(config.load_settings(), _lang=lang)
    try:
        got = await asyncio.gather(*(ai.find_ko_pair(storage, pid, s.get("plain") or "", ai.visible_ko(s, ko, True), m["quote"], settings) for s, ko in todo))
    except ai.AIError as e:
        err(502, str(e), e.code)
    parts = []
    for (s, ko), phrase in zip(todo, got):
        q = ai.KO_SKIP_RE.sub("", phrase)
        # 화면은 수식 그림 속에 숨겨 둔 수식 글자까지 글로 읽는다. 그래도 못 찾으면 수식 뺀 글에서
        for math_text in (True, False):
            flat = ai.flat_index(ai.visible_ko(s, ko, math_text))[0]
            k = flat.find(q) if q else -1
            if k >= 0:
                parts.append({"seg": s["id"], "q": q[:4000], "pre": flat[max(0, k - ai.KO_PRE_LEN) : k]})
                break
    storage.update_mark(mid, {"koPair": parts, "koPairLang": lang})
    return {"mark": storage.get_mark(pid, mid)}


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


@app.post("/api/papers/{pid}/marks/{mid}/en-pair")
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
    tr = storage.get_translations(pid, lang)
    segs = {s["id"]: s for s in structure.get("segments") or []}
    sids = [s for s in dict.fromkeys(k["seg"] for k in m["ko"]) if s in segs and (tr.get(s) or {}).get("ko")]
    cache: dict = {}
    with pymupdf.open(storage.pdf_path(pid)) as doc:
        words = {s: _seg_words(doc, structure, s, cache) for s in sids}
        sizes = {p: (doc[p - 1].rect.width, doc[p - 1].rect.height) for p in cache}
    todo = [s for s in sids if words[s]]
    settings = dict(config.load_settings(), _lang=lang)
    try:
        got = await asyncio.gather(*(ai.find_en_pair(storage, pid, " ".join(w[5] for w in words[s]), ai.visible_ko(segs[s], tr[s]["ko"], True), m["quote"], settings) for s in todo))
    except ai.AIError as e:
        err(502, str(e), e.code)
    storage.update_mark(mid, {"enPair": [r for s, phrase in zip(todo, got) for r in _phrase_rects(words[s], phrase, sizes)]})
    return {"mark": storage.get_mark(pid, mid)}


@app.delete("/api/papers/{pid}/marks/{mid}")
async def delete_mark(pid: str, mid: int):
    get_paper_or_404(pid)
    _mark_or_404(pid, mid)
    storage.delete_mark(mid)
    return {"ok": True}


@app.get("/api/papers/{pid}/reports")
async def get_reports(pid: str):
    get_paper_or_404(pid)
    return {"reports": storage.list_reports(pid)}


@app.post("/api/papers/{pid}/reports")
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
    structure = storage.load_structure(pid)
    lay = (structure or {}).get("layout") or {}
    engine = lay.get("engine", "pymupdf") if structure else None
    blocks = [b for b in (structure or {}).get("blocks", []) if b.get("page") == page]
    rid = storage.add_report(pid, page, bbox, str(body.get("note") or "").strip()[:2000], engine, lay.get("model"), blocks)
    return {"report": next(r for r in storage.list_reports(pid) if r["id"] == rid)}


@app.delete("/api/papers/{pid}/reports/{rid}")
async def delete_report(pid: str, rid: int):
    get_paper_or_404(pid)
    if not storage.delete_report(pid, rid):
        err(404, i18n.msg("report.not_found"))
    return {"ok": True}


@app.put("/api/papers/{pid}/note")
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
        cur = storage.get_note(pid)  # 저장까지 await가 없어 그사이에 다른 요청이 끼지 않는다
        if cur["updatedAt"] != body["base"]:
            if cur["by"] != by or cur["content"] not in (content, body.get("over")):
                err(409, i18n.msg("note.conflict"))
            if cur["content"] == content:
                return {"note": cur}  # 이미 저장된 글: 다시 적어 시각이 바뀌면 먼저 받은 답이 낡은 것이 된다
    storage.save_note(pid, content, by)
    return {"note": storage.get_note(pid)}


# ---------------------------------------------------------------------------
# 요약
# ---------------------------------------------------------------------------


@app.get("/api/papers/{pid}/summary")
async def get_summary(pid: str, lang: Optional[str] = None):
    get_paper_or_404(pid)
    lg = out_lang(lang)
    running = [j.to_dict() for j in jobs.active(pid, "summary")]
    return {"summary": storage.get_summary(pid, lg), "job": running[0] if running else None, "lang": lg, "langs": storage.summary_langs(pid)}


@app.post("/api/papers/{pid}/summary")
async def make_summary(pid: str, body: dict, request: Request):
    paper = get_paper_or_404(pid)
    s = get_structure_or_409(pid)
    settings = lang_settings(body.get("lang"))
    await asyncio.to_thread(ai.ensure_ready, settings)
    if not body.get("force"):
        existing = storage.get_summary(pid, settings["_lang"])
        if existing and existing.get("model") == settings["models"]["summary"]:
            return {"summary": existing, "job": None, "cached": True}
    event = None if jobs.active(pid, "summary") else demo.charge(storage, request, "summary")
    job = _start_summary(paper, s, settings)
    demo.refund_if_failed(storage, job, event)
    return {"job": job.to_dict()}


def _start_summary(paper: dict, structure: dict, settings: dict):
    async def work(job):
        return await ai.run_summary(job, storage, paper, structure, settings)

    return jobs.start("summary", paper["id"], i18n.msg("summary.title"), work)


@app.post("/api/summaries/batch")
async def make_summaries(body: dict):
    """서재에서 보고 있는 논문 중 요약이 없는 것을 차례로, BATCH_PARALLEL편씩 동시에 요약한다(folder: all, none, star, 폴더 번호. 또는 ids: 여러 논문 대화의 논문들).
    한 편마다 보통 요약 작업을 돌리므로 그 논문을 열면 진행이 보인다. 한도·로그인 오류면 멈추고, 만든 요약은 남는다.
    앱을 끄면 멈추며, 다시 누르면 아직 없는 논문만 이어서 만든다.
    translate(ids와 함께, 여러 편을 올린 직후): 분석 중인 논문은 끝나기를 기다려 요약하고 전체 번역도 한다(요약 차례가 앞)."""
    ids = body.get("ids")
    translate = bool(body.get("translate")) and isinstance(ids, list)
    settings = lang_settings(body.get("lang"))
    lang = settings["_lang"]
    if isinstance(ids, list):
        chosen = set(_id_list(ids))
        papers = [p for p in storage.list_papers(lang) if p["id"] in chosen]
    else:
        papers = _papers_in(body.get("folder", "all"), lang)
    if translate:  # 올린 차례(분석도 이 차례로 한다)대로 해야 분석 중인 논문을 기다리는 동안 뒤 논문이 막히지 않는다
        todo = sorted((p for p in papers if p["status"] in ("analyzing", "ready")), key=lambda p: ids.index(p["id"]))
    else:
        todo = [p for p in papers if p["status"] == "ready" and not p["hasSummary"]]
    if not todo:
        err(400, i18n.msg("batch.none"))
    if translate and jobs.active(SUMMARY_BATCH):
        err(409, i18n.msg("batch.busy"))
    await asyncio.to_thread(ai.ensure_ready, settings)  # 로그인이 안 되어 있으면 시작 전에 알린다
    steps = [("summary", p) for p in todo] + ([("translate", p) for p in todo] if translate else [])

    async def work(job):
        done = {"summary": 0, "translate": 0}
        failed, skip = [], set()
        sem = asyncio.Semaphore(BATCH_PARALLEL)  # 앞 차례부터 자리를 얻으므로 요약이 번역보다 먼저 시작한다
        running: list[str] = []  # 지금 도는 것(진행 문구)
        finished, halt = 0, False

        def show():
            job.progress(finished, len(steps), running[0] + (i18n.msg("batch.running_more", n=len(running) - 1) if len(running) > 1 else "") if running else "")

        async def step(kind, p):
            nonlocal finished, halt
            async with sem:
                label = None
                try:
                    if halt or p["id"] in skip or (kind == "summary" and storage.get_summary(p["id"], lang)):  # 그 사이 화면에서 만들었다
                        return
                    while (cur := storage.get_paper(p["id"])) and cur["status"] == "analyzing":  # 방금 올린 논문은 분석이 끝나기를 기다린다
                        await asyncio.sleep(1)
                    s = storage.load_structure(p["id"]) if cur and cur["status"] == "ready" else None
                    if s and kind == "translate" and storage.source_lang(p["id"]) == lang:  # 원문이 출력 언어와 같다: 번역하지 않는다
                        return
                    if not s:
                        if cur and p["id"] not in skip:  # 요약·번역 두 차례 중 한 번만 알린다
                            failed.append({"title": cur["title"], "error": cur.get("error") or i18n.msg("batch.no_analysis")})
                        skip.add(p["id"])
                        return
                    label = (i18n.msg("batch.prefix_" + kind) if translate else "") + (cur["title"] or cur["filename"] or "")
                    running.append(label)
                    show()
                    one = (_start_translation if kind == "translate" else _start_summary)(cur, s, settings)
                    await one.task
                    if one.status == "done":
                        done[kind] += 1
                    elif one.status == "error":
                        if one.fatal:
                            halt = True  # 자리를 비우는 사이 기다리던 차례가 시작하지 않게
                            if translate:
                                stopped = i18n.msg("batch.stopped_both", summary=done["summary"], translate=done["translate"], error=one.error)
                            else:
                                stopped = i18n.msg("batch.stopped", n=done["summary"], error=one.error)
                            raise ai.AIError(stopped, code=one.error_code)
                        failed.append({"title": cur["title"], "error": (i18n.msg("batch.prefix_translate") if kind == "translate" else "") + (one.error or "")})
                finally:
                    finished += 1
                    if label:
                        running.remove(label)
                    show()

        tasks = [asyncio.create_task(step(kind, p)) for kind, p in steps]
        try:
            await asyncio.gather(*tasks)
        except BaseException:  # 한도 오류나 그만두기: 도는 것도 멈추고 남은 차례는 시작하지 않는다(만든 것은 남음)
            for t in tasks:
                t.cancel()
            raise
        job.progress(len(steps), len(steps), "")
        return {"made": done["summary"], "failed": failed, **({"translated": done["translate"]} if translate else {})}

    # 화면은 제목 글 대신 kind로 가린다(요약만: summary-batch, 요약·번역: summary-translate-batch). 둘은 같은 paper_id(SUMMARY_BATCH)를 쓴다
    busy = jobs.active(SUMMARY_BATCH)
    if busy:  # 종류가 달라도 묶음 작업은 하나만(예전처럼 도는 것을 돌려준다)
        return {"job": busy[0].to_dict()}
    title = i18n.msg("batch.title_translate") if translate else i18n.msg("batch.title")
    batch_kind = "summary-translate-batch" if translate else "summary-batch"
    return {"job": jobs.start(batch_kind, SUMMARY_BATCH, title, work).to_dict()}


# ---------------------------------------------------------------------------
# 작업
# ---------------------------------------------------------------------------


@app.post("/api/jobs/{jid}/cancel")
async def cancel_job(jid: str):
    j = jobs.cancel(jid)
    if not j:
        err(404, i18n.msg("job.not_found"))
    return {"job": j.to_dict()}


@app.get("/api/papers/{pid}/usage")
async def paper_usage(pid: str):
    get_paper_or_404(pid)
    return storage.usage_summary(pid)


# ---------------------------------------------------------------------------
# 대화(선택 영역 질문)
# ---------------------------------------------------------------------------


@app.get("/api/papers/{pid}/messages")
async def get_messages(pid: str):
    get_paper_or_404(pid)
    return {"messages": storage.get_messages(pid)}


@app.delete("/api/papers/{pid}/messages")
async def clear_messages(pid: str):
    get_paper_or_404(pid)
    storage.clear_messages(pid)
    return {"ok": True}


def _sse(obj: dict) -> bytes:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8")


# ---------------------------------------------------------------------------
# □가 든 수식을 원문 그림에서 LaTeX로 읽기(쉽게 설명·질문하기·선택 번역 때 AI에게 함께 보낸다)
# ---------------------------------------------------------------------------

_mathtex_lock = threading.Lock()


def _mathtex_path(pid: str) -> Path:
    return storage.paper_dir(pid) / "mathtex.json"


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
    return re.sub(r"\s+", " ", pdf_analyze.plain_from_rich(rich)).strip()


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
    return render_mclip(pid, b[0], (max(0, x0) / W, max(0, y0) / H, min(W, x1) / W, min(H, y1) / H), dpi)


@app.post("/api/papers/{pid}/ask")
async def ask(pid: str, body: dict, request: Request):
    paper = get_paper_or_404(pid)
    structure = get_structure_or_409(pid)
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
    await asyncio.to_thread(ai.ensure_ready, settings)  # 로그인/키 확인
    event = demo.charge(storage, request, "ask")

    image_png: Optional[bytes] = None
    crop_url = None
    if action == "region":
        try:
            pg = int(region.get("page"))
            bb = [float(v) for v in region.get("bbox")]
        except Exception:
            err(400, i18n.msg("ask.bad_region"))
        image_png = await asyncio.to_thread(render_crop, pid, pg, tuple(bb), 200, 1568)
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
    user_id = storage.add_message(pid, "user", action, display, user_payload)

    async def gen():
        md_parts: list[str] = []
        final = None
        error = None
        req = dict(body)
        try:
            yield _sse({"type": "start", "userMessageId": user_id, "model": settings["models"][model_task]})
            # □가 든 수식: 원문 그림에서 LaTeX로 읽어(한 번 읽은 것은 저장해 두고 다시 쓴다) AI에게 함께 보낸다
            if action in ("explain", "ask", "translate"):
                picked = [str(x) for x in (sel.get("segIds") or [])]
                _ctx, ctx_ids, _head = ai.selection_context(structure, picked)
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
                            texs, usage, used_model = await ai.recognize_math_latex(imgs, [t["hint"] for t in todo], settings, pid)
                            if usage:
                                storage.log_usage(pid, "qa", used_model or settings["models"]["qa"], usage, usage.get("costUsd") or 0.0)
                            got = {t["key"]: tex for t, tex in zip(todo, texs) if tex}
                            if got:
                                known.update(got)
                                await asyncio.to_thread(_mathtex_update, pid, got)
                        except ai.AIError as e:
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
                stream = ai.stream_selection_translate(storage, paper, structure, settings, req)
            else:
                stream = ai.stream_ask(storage, paper, structure, settings, req, image_png=image_png)
            async for ev in stream:
                if ev["type"] == "_final":
                    final = ev
                    continue
                if ev["type"] == "text":
                    md_parts.append(ev["text"])
                yield _sse(ev)
        except ai.AIError as e:
            error = str(e)
            yield _sse(_sse_error(e))
        except asyncio.CancelledError:
            # 사용자가 중단: 부분 답변만 저장
            partial = "".join(md_parts)
            stopped = i18n.msg("ask.stopped")
            storage.add_message(pid, "assistant", action, (partial + "\n\n> " + stopped) if partial else stopped, {"model": settings["models"][model_task], "stopped": True})
            raise
        except Exception as e:  # 예상 못 한 오류
            log.exception("ask failed")
            error = i18n.msg("ask.error", error=e)
            yield _sse({"type": "error", "message": error})
        if final is not None:
            md = final.get("markdown") or "".join(md_parts)
            payload = {
                "citations": final.get("citations") or [],
                "model": final.get("model") or settings["models"][model_task],
                "engine": ai.engine_of(settings),
                "usage": final.get("usage"),
                "stop": final.get("stop"),
                "cached": final.get("stop") == "cached",
            }
            mid = storage.add_message(pid, "assistant", action, md, payload)
            if final.get("llmText"):
                storage.update_message_payload(user_id, {"llmText": final["llmText"]})
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "action": action, "content": md, "payload": payload, "createdAt": time.time()}})
        elif error:
            demo.refund(storage, event)  # 체험판: 답을 못 받은 질문은 세지 않는다(멈춘 것은 센다)
            mid = storage.add_message(pid, "assistant", action, f"⚠️ {error}", {"error": True, "model": settings["models"][model_task]})
            yield _sse({"type": "done", "message": {"id": mid, "role": "assistant", "action": action, "content": f"⚠️ {error}", "payload": {"error": True}, "createdAt": time.time()}})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
        msgs = storage.get_messages(pid, limit=2000)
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


# ---------------------------------------------------------------------------
# 피드백 게시판 프록시 (Supabase Edge Function 중계 · CSP connect-src 'self' 유지)
# ---------------------------------------------------------------------------


@app.get("/api/feedback/config")
async def get_feedback_config():
    s = config.load_settings()
    conn = feedback.resolve_connection(s)
    tid = config.ensure_tester_id()
    ctx = feedback.collect_context(storage, s)["autoMeta"]
    return {
        "configured": conn["configured"],
        "url": conn["url"],
        "urlFromEnv": conn["urlFromEnv"],
        "hasBetaCode": conn["hasBetaCode"],
        "betaCodeFromEnv": conn["betaCodeFromEnv"],
        "alias": conn["alias"],
        "testerId": tid,
        "context": ctx,
    }


@app.put("/api/feedback/config")
async def put_feedback_config(body: dict):
    patch: dict = {}
    if "url" in body:
        url = str(body.get("url") or "").strip().rstrip("/")
        if url and not (url.startswith("https://") or url.startswith("http://")):
            err(400, "피드백 서버 주소는 https:// 또는 http://로 시작해야 합니다.")
        patch["url"] = url
    if "betaCode" in body:
        patch["betaCode"] = str(body.get("betaCode") or "").strip()[:120]
    if "alias" in body:
        patch["alias"] = str(body.get("alias") or "").strip()[:40]
    if patch:
        config.save_settings({"feedback": patch})
    return await get_feedback_config()


@app.post("/api/feedback/test")
async def test_feedback_connection():
    res = await asyncio.to_thread(feedback.check_health)
    return {"ok": True, **res}


@app.get("/api/feedback/context")
async def get_feedback_context(
    paper_id: Optional[str] = None,
    seg_id: Optional[str] = None,
    feature_type: Optional[str] = None,
    view_mode: Optional[str] = None,
    page: Optional[int] = None,
):
    return await asyncio.to_thread(
        feedback.collect_context,
        storage,
        None,
        paper_id,
        seg_id,
        feature_type,
        view_mode,
        page,
    )


@app.get("/api/feedback/posts")
async def list_feedback_posts(
    category: str = "",
    status: str = "",
    sort: str = "latest",
    q: str = "",
    mine: str = "",
    limit: int = 30,
    offset: int = 0,
):
    params = {"category": category, "status": status, "sort": sort, "q": q, "mine": mine, "limit": limit, "offset": offset}
    return await asyncio.to_thread(feedback.list_posts, params)


@app.get("/api/feedback/posts/{post_id}")
async def get_feedback_post(post_id: str):
    return await asyncio.to_thread(feedback.get_post, post_id)


@app.post("/api/feedback/posts")
async def create_feedback_post(body: dict):
    return await asyncio.to_thread(feedback.create_post, storage, body)


@app.post("/api/feedback/posts/{post_id}/vote")
async def vote_feedback_post(post_id: str):
    return await asyncio.to_thread(feedback.toggle_vote, post_id)


@app.post("/api/feedback/posts/{post_id}/comments")
async def add_feedback_comment(post_id: str, body: dict):
    return await asyncio.to_thread(feedback.add_comment, post_id, body)


@app.post("/api/feedback/attachments")
async def upload_feedback_attachment(
    file: UploadFile = File(...),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
):
    data = await file.read(feedback.MAX_ATTACHMENT_BYTES + 1)
    if len(data) > feedback.MAX_ATTACHMENT_BYTES:
        err(400, i18n.msg("feedback.image_size"))
    mime = (file.content_type or "").split(";")[0].strip().lower()
    return await asyncio.to_thread(feedback.upload_attachment, data, mime, width, height)


# ---------------------------------------------------------------------------
# 화면(정적 파일)
# ---------------------------------------------------------------------------

if config.STATIC_DIR.exists():
    if config.DEMO:
        # 웹 체험판의 안내 페이지: 주소로 바로 열거나 새로 고쳐도 화면(index.html)을 준다. 어느 페이지인지는 화면이 주소를 보고 고른다(frontend/src/InfoPage.tsx)
        @app.api_route("/privacy", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route("/terms", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route("/about", methods=["GET", "HEAD"], include_in_schema=False)
        async def info_page():
            return FileResponse(config.STATIC_DIR / "index.html")

    app.mount("/", StaticFiles(directory=str(config.STATIC_DIR), html=True), name="static")
else:  # pragma: no cover

    @app.get("/")
    async def no_ui():
        return PlainTextResponse(i18n.msg("ui.no_static"))
