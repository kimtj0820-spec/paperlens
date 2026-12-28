"""웹 체험판(PAPERLENS_MODE=demo) 전용: 방문자 쿠키, 열어 두는 API, 한도, 오래된 자료 청소.

check·finish·status·expired는 config.DEMO일 때만 부르고,
charge는 어디서 불러도 된다(내 컴퓨터 앱에서는 아무 일도 하지 않는다).
"""

from __future__ import annotations

import functools
import hmac
import ipaddress
import re
import secrets
import time
from contextvars import ContextVar
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from . import config, i18n

VISITOR: ContextVar[str] = ContextVar("pl_vid", default="")  # 지금 요청의 방문자. 내 컴퓨터 앱에서는 늘 ""
COOKIE = "pl_vid"
DAY = 86400
U = r"[0-9a-f-]{36}"  # 피드백 글·댓글·이미지 번호(UUID)
P = r"[0-9a-f]{8,64}"  # 논문 번호(server.state.get_paper_or_404와 같은 꼴)

# 체험판에서 열어 두는 API. 여기 없는 길은 모두 403('설치판에서 쓸 수 있어요'). "메서드 경로"를 정규식으로 통째로 맞춘다
# 여기를 바꾸면 기능 페이지(frontend/src/i18n/{ko,en}/features.ts)의 체험판 표시도 고친다
ALLOW = {
    "CORE": ["GET /api/(health|settings|demo)"],
    "PAPER": [
        "(GET|POST) /api/papers",
        f"(GET|DELETE) /api/papers/{P}",
        f"POST /api/papers/{P}/opened",
        f"PUT /api/papers/{P}/(position|note|title|read|must-read)",
        f"GET /api/papers/{P}/(pdf|structure|crop|mclip|translations|summary|messages|marks|reports|usage)",
        "GET /api/papers/sample/crop",  # 체험용 샘플 논문의 그림 자르기(번역 보기·노트, server.crops.SAMPLE_ID)
        f"DELETE /api/papers/{P}/(translations|messages)",
        f"POST /api/papers/{P}/marks",
        rf"(PUT|DELETE) /api/papers/{P}/marks/\d+",
        r"POST /api/jobs/\w+/cancel",
    ],
    "AI": [f"POST /api/papers/{P}/(translate|summary|ask)"],  # 각 길에서 charge()로 횟수를 센다
    # 피드백 게시판(feedback_hub.py). 켜기: PAPERLENS_DEMO_FEEDBACK=1
    # PUT /api/feedback/config(설치판의 별명)와 GET /api/feedback/context(설정·논문을 읽는다)는 열지 않는다.
    # 하루 횟수는 charge()가 아니라 feedback_hub._charge가 센다: charge는 AI 금액 상한이 차도 막는다. 관리자 길은 그 안에서 키를 본다
    "FEEDBACK": [
        "GET /api/feedback/(config|posts|admin|export)",
        "POST /api/feedback/(posts|attachments)",
        f"(GET|PATCH|DELETE) /api/feedback/posts/{U}",
        f"POST /api/feedback/posts/{U}/(vote|comments|extra)",
        f"DELETE /api/feedback/comments/{U}",
        f"GET /api/feedback/attachments/{U}",
    ],
}
_ALLOW = re.compile("|".join(f"(?:{r})" for g, rules in ALLOW.items() if g != "FEEDBACK" or config.DEMO_FEEDBACK for r in rules))

# 한도 글은 화면이 kind를 보고 화면 언어로 바꿔 보여 준다(dm.limit). 그래서 한국어만 둔다
MESSAGES = {
    "upload": "체험판에서는 논문 1편까지 올릴 수 있어요. 설치판은 제한이 없어요.",
    "translate": "체험판의 전체 번역을 다 썼어요. 설치판에서는 내 Claude 구독으로 계속 쓸 수 있어요.",
    "summary": "체험판의 요약을 다 썼어요. 설치판에서는 내 Claude 구독으로 계속 쓸 수 있어요.",
    "ask": "체험판의 질문 횟수를 다 썼어요. 설치판에서는 내 Claude 구독으로 계속 쓸 수 있어요.",
    "ip": "이 네트워크에서 오늘 쓸 수 있는 체험 횟수를 다 썼어요. 내일 다시 오시거나 설치판을 써 주세요.",
    "budget": "오늘 체험판 AI 사용량이 다 찼어요. 읽기는 계속할 수 있어요. 내일 다시 오시거나 설치판을 써 주세요.",
    "rate": "요청이 너무 잦아요. 잠시 뒤 다시 해 주세요.",
}


class DemoLimit(Exception):
    def __init__(self, kind: str):
        super().__init__(MESSAGES[kind])
        self.kind = kind


def limit_response(kind: str) -> JSONResponse:
    return JSONResponse({"error": MESSAGES[kind], "code": "demo_limit", "kind": kind}, status_code=429)


def hosts() -> set[str]:
    return set(config.DEMO_HOSTS) or {f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}


def origins() -> set[str]:
    return {f"{s}://{h}" for h in hosts() for s in ("https", "http")}


@functools.lru_cache(maxsize=1)
def _salt() -> bytes:
    """IP는 이 값으로 섞은 해시로만 적는다(DB에 IP가 남지 않게). 데이터 폴더에 한 번 만들어 둔다"""
    p = config.DATA_DIR / "demo_salt"
    if not p.exists():
        p.write_bytes(secrets.token_bytes(16))
    return p.read_bytes()


def ip_key(request: Request) -> str:
    """charge()의 IP. shortcut: Cloudflare를 거치면 여러 사람이 한 값을 나눠 쓴다, 바꾸려면 client_ip로(돈이 드는 한도라 사용자에게 묻는다)"""
    ip = request.headers.get(config.DEMO_IP_HEADER, "") if config.DEMO_IP_HEADER else ""
    ip = ip.split(",")[0].strip() or (request.client.host if request.client else "")
    return hmac.new(_salt(), ip.encode(), "sha256").hexdigest()[:24]


# https://www.cloudflare.com/ips-v4, ips-v6 (2026-12-28 확인, 마지막으로 바뀐 때는 2023-09-28)
_CLOUDFLARE = [
    ipaddress.ip_network(n)
    for n in (
        "173.245.48.0/20 103.21.244.0/22 103.22.200.0/22 103.31.4.0/22 141.101.64.0/18 108.162.192.0/18 190.93.240.0/20 188.114.96.0/20"
        " 197.234.240.0/22 198.41.128.0/17 162.158.0.0/15 104.16.0.0/13 104.24.0.0/14 172.64.0.0/13 131.0.72.0/22"
        " 2400:cb00::/32 2606:4700::/32 2803:f800::/32 2405:b500::/32 2405:8100::/32 2a06:98c0::/29 2c0f:f248::/32"
    ).split()
]


def client_ip(request: Request) -> str:
    """방문자의 IP. Fly의 fly-client-ip는 바로 앞의 주소라 Cloudflare를 거치면 Cloudflare의 것이다(Fly 문서).
    그때만 cf-connecting-ip를 믿는다: 곧장 fly.dev로 온 요청은 그 헤더를 마음대로 적을 수 있다.
    shortcut: 남의 Cloudflare Worker로 fly.dev를 부르면 여전히 꾸밀 수 있어 전체 하루 상한이 뒤를 받친다, 심해지면 Fly가 우리 Cloudflare의 인증서(Authenticated Origin Pulls)만 받게"""
    ip = request.headers.get(config.DEMO_IP_HEADER, "") if config.DEMO_IP_HEADER else ""
    ip = ip.strip() or (request.client.host if request.client else "")
    try:
        a = ipaddress.ip_address(ip)
        if any(a in n for n in _CLOUDFLARE):
            a = ipaddress.ip_address(request.headers.get("cf-connecting-ip", "").strip() or ip)
        a = getattr(a, "ipv4_mapped", None) or a  # ::ffff:1.2.3.4 꼴을 그대로 묶으면 IPv4 전체가 한 사람이 된다
    except ValueError:
        return ip
    return str(ipaddress.ip_network((a, 56), strict=False)) if a.version == 6 else str(a)  # IPv6는 한 집이 /56까지 통째로 받는다


_rate: dict = {"min": 0, "n": {}}


def _too_fast(ip: str) -> bool:
    # shortcut: 메모리에서 1분 단위로만 센다(서버 한 대·프로세스 하나 전제), 서버를 늘리면 프록시의 요청 제한으로
    m = int(time.time() // 60)
    if _rate["min"] != m:
        _rate.update(min=m, n={})
    _rate["n"][ip] = n = _rate["n"].get(ip, 0) + 1
    return n > config.DEMO_RPM


def _paper_of(path: str, jobs) -> str:
    """이 요청이 건드리는 논문 번호(없으면 "")"""
    if m := re.match(rf"/api/papers/({P})(?:/|$)", path):
        return m.group(1)
    if m := re.fullmatch(r"/api/jobs/(\w+)/cancel", path):
        j = jobs.jobs.get(m.group(1))
        return j.paper_id if j else ""
    return ""


def check(request: Request, storage, jobs) -> Optional[Response]:
    """local_only_guard에서 부른다. 막을 때는 응답을, 통과하면 None을 돌려준다(새 쿠키는 request.state에 두고 finish가 붙인다)"""
    if request.headers.get("host", "").lower() not in hosts():
        return PlainTextResponse("Forbidden host", status_code=403)
    path = request.url.path
    if not path.startswith("/api/"):
        return None
    vid = request.cookies.get(COOKIE, "")
    if not re.fullmatch(r"[0-9a-f]{32}", vid):
        vid = request.state.pl_new_vid = secrets.token_hex(16)
    VISITOR.set(vid)
    # 설정 하나를 방문자 모두가 쓰므로 언어는 요청마다 화면(i18n/index.ts의 langHeaders)이 보낸다. 없거나 모르는 값('auto' 포함)은 기본대로
    langs = {"uiLanguage": request.headers.get("x-pl-lang"), "outputLanguage": request.headers.get("x-pl-out")}
    config.REQ_LANG.set({k: v for k, v in langs.items() if v in config.LANGS})
    if _too_fast(hmac.new(_salt(), client_ip(request).encode(), "sha256").hexdigest()[:24]):
        return limit_response("rate")
    method = "GET" if request.method == "HEAD" else request.method
    if not _ALLOW.fullmatch(f"{method} {path}"):
        return JSONResponse({"error": i18n.msg("demo.locked"), "code": "demo_locked"}, status_code=403)
    if method != "GET" and not request.headers.get("origin"):
        return JSONResponse({"error": "요청이 거부되었습니다(Origin 없음)."}, status_code=403)
    if int(request.headers.get("content-length") or 0) > _body_max(path):
        return _too_big(path)
    pid = _paper_of(path, jobs)
    rows = storage.q("SELECT owner FROM papers WHERE id=?", (pid,)) if pid else []
    if rows and rows[0]["owner"] != vid:
        return JSONResponse({"error": i18n.msg("paper.not_found")}, status_code=404)  # 남의 논문은 있는지도 알리지 않는다
    return None


def _body_max(path: str) -> int:
    if not path.startswith("/api/feedback/"):
        return (config.DEMO_MAX_MB + 1) * 2**20
    return 3 * 2**20 if path == "/api/feedback/attachments" else 512 * 1024  # 이미지는 2MB까지, 글은 칸을 다 채워도 200KB쯤이다


def _too_big(path: str) -> Response:
    if not path.startswith("/api/feedback/"):
        return JSONResponse({"error": i18n.msg("demo.too_large", mb=config.DEMO_MAX_MB)}, status_code=413)
    if path == "/api/feedback/attachments":
        return JSONResponse({"error": i18n.msg("feedback.image_size"), "code": "feedback_image"}, status_code=413)
    return JSONResponse({"error": i18n.msg("feedback.body_size"), "code": "feedback_too_large"}, status_code=413)


class BodyLimit:
    """길이(Content-Length)를 안 적고 나눠 보내는(chunked) 본문: 받은 바이트를 세다가 상한을 넘으면 413으로 답하고 그만 읽는다.
    길이가 없다고 거절하지는 않는다(앞의 Cloudflare·Fly가 정상 요청도 그렇게 바꿀 수 있다). local_only_guard의 안쪽에 둔다"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        got, started, cut = 0, False, False

        async def count():
            nonlocal got, cut
            if cut:
                return {"type": "http.disconnect"}
            m = await receive()
            got += len(m.get("body") or b"")
            if got > _body_max(scope["path"]):
                cut = True
                if not started:
                    await _too_big(scope["path"])(scope, receive, send)
                return {"type": "http.disconnect"}  # 앱에는 끊긴 것으로 알린다. 그 뒤 앱이 만드는 답은 버린다
            return m

        async def reply(m):
            nonlocal started
            if not cut or started:
                started = True
                await send(m)

        await self.app(scope, count, reply)


def finish(request: Request, resp: Response) -> None:
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    if vid := getattr(request.state, "pl_new_vid", None):
        resp.set_cookie(COOKIE, vid, max_age=30 * DAY, httponly=True, secure=secure, samesite="lax")
    if request.url.path.startswith("/api/"):
        resp.headers["X-Robots-Tag"] = "noindex"  # API(방문자 논문·PDF)는 검색에 나오지 않게. 화면·안내 페이지는 광고 심사 봇이 읽어야 해서 뺀다


def owned(storage, vid: str) -> int:
    """올린 논문 수"""
    return storage.q("SELECT COUNT(*) n FROM papers WHERE owner=?", (vid,))[0]["n"]


def _count(storage, by_ip: bool, who: str, kind: str, since: float) -> int:
    col = "ip" if by_ip else "visitor"
    return storage.q(f"SELECT COUNT(*) n FROM demo_events WHERE {col}=? AND kind=? AND at>=?", (who, kind, since))[0]["n"]


def spent(storage, since: float) -> float:
    """그동안 쓴 AI 금액(USD). 체험판은 논문을 지워도 usage_log를 남긴다(storage.delete_paper).
    금액은 부를 때마다 gemini.usage_of가 config.GEMINI_PRICES(쓰는 Gemini 모델의 단가)로 센 값이다"""
    return storage.q("SELECT COALESCE(SUM(cost_usd), 0) s FROM usage_log WHERE created_at>=?", (since,))[0]["s"]


def over_budget(storage) -> bool:
    now = time.time()
    return spent(storage, now - DAY) >= config.DEMO_DAY_USD or spent(storage, now - 30 * DAY) >= config.DEMO_MONTH_USD


def charge(storage, request: Request, kind: str) -> Optional[int]:
    """한도를 확인하고 한 번 쓴 것으로 적는다(돌려줄 때 쓰는 기록 번호를 돌려준다). 넘으면 DemoLimit(server가 429로 바꾼다)."""
    if not config.DEMO:
        return None
    # shortcut: 시작할 때만 금액을 보므로 이미 도는 번역은 상한을 조금 넘길 수 있다, Google AI Studio의 지출 한도가 뒤를 받친다
    if kind != "upload" and over_budget(storage):
        raise DemoLimit("budget")
    now, vid, ip = time.time(), VISITOR.get(), ip_key(request)
    lim = config.DEMO_LIMITS[kind]
    used = owned(storage, vid) if kind == "upload" else _count(storage, False, vid, kind, now - 30 * DAY)
    if used >= lim:
        raise DemoLimit(kind)
    if _count(storage, True, ip, kind, now - DAY) >= lim * config.DEMO_IP_FACTOR:
        raise DemoLimit("ip")
    return storage.x("INSERT INTO demo_events (visitor, ip, kind, at) VALUES (?,?,?,?)", (vid, ip, kind, now))


def resuming(storage, pid: str, lang: str) -> bool:
    """하다 만 번역을 잇는 것은 횟수에 세지 않는다(탭을 닫아 서버가 꺼졌거나 취소한 뒤에도 끝까지 할 수 있게). 금액 상한은 그대로 본다"""
    if not config.DEMO or not storage.get_translations(pid, lang):
        return False
    if over_budget(storage):
        raise DemoLimit("budget")
    return True


def refund(storage, event: Optional[int]) -> None:
    """AI 오류로 실패한 한 번을 돌려준다(방문자 탓이 아니므로). 쓴 금액(usage_log)은 그대로 전체 상한에 센다"""
    if event:
        storage.x("DELETE FROM demo_events WHERE rowid=?", (event,))


def refund_if_failed(storage, job, event: Optional[int]) -> None:
    """번역·요약 작업이 오류로 끝나거나 일부 문단을 못 하고 끝나면 돌려준다(그래야 '남은 문단 번역'을 다시 누를 수 있다).
    방문자가 취소한 것은 돌려주지 않는다"""
    if not event or not job.task:
        return

    def done(_):
        if job.status == "error" or (job.status == "done" and isinstance(job.result, dict) and job.result.get("failed")):
            refund(storage, event)

    job.task.add_done_callback(done)


def status(storage) -> dict:
    """화면의 체험판 띠가 쓰는 한도와 쓴 양"""
    vid, since = VISITOR.get(), time.time() - 30 * DAY
    used = {k: owned(storage, vid) if k == "upload" else _count(storage, False, vid, k, since) for k in config.DEMO_LIMITS}
    return {
        "demo": True,
        "limits": config.DEMO_LIMITS,
        "used": used,
        "aiOpen": not over_budget(storage),
        "keepHours": config.DEMO_KEEP_HOURS,
        "maxMb": config.DEMO_MAX_MB,
        "maxPages": config.DEMO_MAX_PAGES,
    }


def expired(storage) -> list[str]:
    """지울 방문자 논문(마지막으로 연 뒤 DEMO_KEEP_HOURS가 지남). 한 달 넘은 한도 기록도 여기서 지운다"""
    now = time.time()
    storage.x("DELETE FROM demo_events WHERE at<?", (now - 31 * DAY,))
    rows = storage.q("SELECT id FROM papers WHERE owner<>'' AND COALESCE(opened_at, added_at)<?", (now - config.DEMO_KEEP_HOURS * 3600,))
    return [r["id"] for r in rows]
