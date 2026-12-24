"""웹 체험판(PAPERLENS_MODE=demo) 전용: 방문자 쿠키, 열어 두는 API, 한도, 오래된 자료 청소.

check·finish·status·expired는 config.DEMO일 때만 부르고,
charge는 어디서 불러도 된다(내 컴퓨터 앱에서는 아무 일도 하지 않는다).
"""

from __future__ import annotations

import functools
import hmac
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
    # 피드백 게시판(wt-feedback-board, 서버가 Supabase Edge Function으로 중계)이 들어올 자리. 켜기: PAPERLENS_DEMO_FEEDBACK=1
    # 연결할 때 지킬 것:
    # 1) 열 길: GET /api/feedback/config, 글 목록·읽기·쓰기, 공감, 댓글, 첨부. PUT /api/feedback/config는 열지 않는다(주소·베타 코드는 서버 환경 변수로만)
    # 2) testerId는 settings.json 하나를 모두가 쓰므로 방문자 쿠키(VISITOR)에서 만든 값으로 바꾼다
    # 3) 자동 진단 정보(feedback.collect_context)는 그 방문자의 논문만 보게 한다
    # 4) 글쓰기·첨부는 charge(storage, request, "feedback")로 센다(config.DEMO_LIMITS에 "feedback"을 더한다)
    "FEEDBACK": [],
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
    ip = request.headers.get(config.DEMO_IP_HEADER, "") if config.DEMO_IP_HEADER else ""
    ip = ip.split(",")[0].strip() or (request.client.host if request.client else "")
    return hmac.new(_salt(), ip.encode(), "sha256").hexdigest()[:24]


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
    if _too_fast(ip_key(request)):
        return limit_response("rate")
    method = "GET" if request.method == "HEAD" else request.method
    if not _ALLOW.fullmatch(f"{method} {path}"):
        return JSONResponse({"error": i18n.msg("demo.locked"), "code": "demo_locked"}, status_code=403)
    if method != "GET" and not request.headers.get("origin"):
        return JSONResponse({"error": "요청이 거부되었습니다(Origin 없음)."}, status_code=403)
    if int(request.headers.get("content-length") or 0) > (config.DEMO_MAX_MB + 1) * 2**20:
        return JSONResponse({"error": i18n.msg("demo.too_large", mb=config.DEMO_MAX_MB)}, status_code=413)
    pid = _paper_of(path, jobs)
    rows = storage.q("SELECT owner FROM papers WHERE id=?", (pid,)) if pid else []
    if rows and rows[0]["owner"] != vid:
        return JSONResponse({"error": i18n.msg("paper.not_found")}, status_code=404)  # 남의 논문은 있는지도 알리지 않는다
    return None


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
