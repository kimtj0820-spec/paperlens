"""FastAPI 앱: 접속 허용 규칙, 압축, 오류 처리, 시작할 때 할 일, 주소 붙이기, 화면 파일."""

from __future__ import annotations

import asyncio
import logging
import mimetypes

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from .. import __version__, config, demo, feedback, i18n
from ..ai import cc_engine, client
from ..analysis import common, reanalyze
from ..library.storage import Storage
from . import analyze_jobs, errors, state
from .router import _WholeCharsRoute
from .routes import ask, chats, export, folders, jobs, marks, papers, pdf, reading, settings, suggestions, summaries, translations, update, vision
from .routes import feedback as feedback_routes

log = logging.getLogger("paperlens.server")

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
app.router.route_class = _WholeCharsRoute  # 아래의 @app.get·post보다 먼저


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


if config.DEMO:
    app.add_middleware(demo.BodyLimit)  # 먼저 넣은 것이 안쪽이다: 아래 local_only_guard를 지난 요청의 본문만 센다


@app.middleware("http")
async def local_only_guard(request: Request, call_next):
    """DNS 리바인딩·다른 사이트의 요청(CSRF)을 막는다. 이 PC 주소가 아니면 Tailscale로 들어온 내 계정의 기기만 받는다.
    서버는 여전히 127.0.0.1에만 열려 있고, tailscale serve가 내 Tailscale 기기의 요청만 이리로 넘겨 준다."""
    host = request.headers.get("host", "")
    rh = _remote["host"]
    if config.DEMO:  # 웹 체험판: 공개 주소, 방문자 쿠키, 열어 둔 API만, 남의 논문 막기(demo.check)
        blocked = demo.check(request, state.storage, state.jobs)
        if blocked:
            return blocked
        origins = demo.origins()
    elif host in allowed_hosts():
        # tailscale serve는 다른 기기가 보낸 Host를 그대로 넘긴다. 이 PC 주소로 꾸며 계정 확인을 건너뛰지 못하게, 중계를 거친 표시가 있으면 거절한다
        if "x-forwarded-for" in request.headers or "x-forwarded-host" in request.headers:
            return PlainTextResponse("Forbidden host", status_code=403)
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

# 오류 응답
app.add_exception_handler(errors.HTTPException, errors.http_exc)
app.add_exception_handler(client.AIError, errors.ai_exc)
app.add_exception_handler(feedback.FeedbackError, errors.feedback_exc)
app.add_exception_handler(demo.DemoLimit, errors.demo_limit_exc)


# ---------------------------------------------------------------------------
# 시작
# ---------------------------------------------------------------------------


@app.on_event("startup")
async def startup():
    config.ensure_dirs()
    state.storage = Storage()
    state.storage.sweep_leftovers()
    cc_engine.cleanup_prompts()
    load_remote()
    if _remote["host"]:
        print(f" 아이폰·아이패드: https://{_remote['host']}  (Tailscale, 내 계정의 기기만)")
    # 앱이 꺼져서 중단된 분석은 다시 시작.
    # 분석기가 개선되어 버전이 올라갔고 아직 번역이 없는 논문은 새 분석기로 다시 분석한다.
    # 번역이 있는 논문은 새로 분석해 보고, 이미 있는 번역이 하나도 버려지지 않을 때만 새 결과로 바꾼다.
    # 그렇지 않으면 문단과 번역은 그대로 두고 겹쳐 보기에 필요한 정보만 보충한다(start_layout_upgrade).
    for p in state.storage.list_papers():
        if p["status"] == "analyzing":
            analyze_jobs.start_analysis(p["id"])
        elif config.DEMO:
            continue  # 체험판: 분석기가 바뀌어도 방문자 논문은 다시 분석하지 않는다(며칠 뒤 지워진다)
        elif p["status"] == "ready" and (p.get("analysisVersion") or 0) < common.ANALYSIS_VERSION:
            if not state.storage.translation_langs(p["id"]):  # translatedSegments는 한국어 번역만 센다
                analyze_jobs.start_analysis(p["id"])
            else:
                try:
                    s = state.storage.load_structure(p["id"])
                except Exception:
                    s = None
                if s and (not reanalyze.has_layout(s) or int(s.get("upgradeTried") or 0) < common.ANALYSIS_VERSION):
                    analyze_jobs.start_layout_upgrade(p["id"])
    if config.DEMO:
        app.state.demo_cleanup = asyncio.create_task(_demo_cleanup())  # 참조를 쥐어 두어야 작업이 사라지지 않는다


async def _demo_cleanup():
    """웹 체험판: 오래 안 연 방문자 논문을 1분마다 지운다"""
    while True:
        try:
            for pid in demo.expired(state.storage):
                await papers.delete_paper(pid)
        except Exception:
            log.exception("demo cleanup failed")
        await asyncio.sleep(60)  # 짧게: Fly 일시 멈춤(suspend) 동안 이 시계가 멈출 수 있고, 깨어날 때는 startup이 다시 돌지 않는다


# ---------------------------------------------------------------------------
# 주소 붙이기(server/routes/)
# ---------------------------------------------------------------------------

# 먼저 붙인 주소가 먼저 맞는다: 이 차례를 바꾸지 않는다.
# include_router는 길을 묶음째 넣어(FastAPI 0.148) app.routes에 주소가 하나하나 보이지 않으므로 길을 그대로 옮겨 담는다
for part in (settings, papers, folders, reading, suggestions, chats, export, pdf, translations, marks, summaries, jobs, ask, feedback_routes, update, vision):
    app.router.routes.extend(part.router.routes)


# ---------------------------------------------------------------------------
# 화면(정적 파일)
# ---------------------------------------------------------------------------

# 웹 체험판의 공개 페이지: 주소 → 빌드가 찍어 둔 HTML(frontend/src/welcome/publicPages.ts의 목록과 같아야 한다. tests/test_demo.py가 견준다).
# "/"(index.html)와 여기 없는 주소(404)는 아래 _WebScreen이 맡는다
PAGES = {
    "/features": "features.html",
    "/feedback": "feedback.html",
    "/en": "en.html",
    "/en/features": "en-features.html",
    "/en/feedback": "en-feedback.html",
    "/about": "about.html",
    "/privacy": "privacy.html",
    "/terms": "terms.html",
}


class _WebScreen(StaticFiles):
    """웹 체험판: 브라우저로 연 없는 화면 주소에는 404 상태로 첫 화면을 보인다. API와 파일(이름에 점이 있음)은 그대로 404"""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as e:
            url = scope["path"]
            asked = "text/html" in Headers(scope=scope).get("accept", "")
            if e.status_code != 404 or not asked or url.startswith("/api/") or "." in url.rsplit("/", 1)[-1]:
                raise
            return FileResponse(config.STATIC_DIR / "index.html", status_code=404)


async def public_page(request: Request):
    path = request.url.path
    if path.endswith("/"):  # 같은 글이 두 주소에 있지 않게 끝의 /를 뗀 주소로
        q = request.url.query
        return RedirectResponse(path.rstrip("/") + (f"?{q}" if q else ""), status_code=301)
    return FileResponse(config.STATIC_DIR / PAGES[path])


if config.STATIC_DIR.exists():
    if config.DEMO:
        for path, name in PAGES.items():
            if (config.STATIC_DIR / name).is_file():  # 설치판 화면(static.zip)으로 켠 체험판에는 이 파일들이 없다(404)
                app.add_api_route(path, public_page, methods=["GET", "HEAD"], include_in_schema=False)
                app.add_api_route(path + "/", public_page, methods=["GET", "HEAD"], include_in_schema=False)

    app.mount("/", (_WebScreen if config.DEMO else StaticFiles)(directory=str(config.STATIC_DIR), html=True), name="static")
else:  # pragma: no cover

    @app.get("/")
    async def no_ui():
        return PlainTextResponse(i18n.msg("ui.no_static"))
