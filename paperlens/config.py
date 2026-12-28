"""경로와 설정(settings.json) 관리.

모델 이름은 이 파일의 기본값과 사용자의 settings.json에만 있다. 코드의 다른 곳에서는
항상 settings에서 읽어 쓴다.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from contextvars import ContextVar

from .paths import APP_DIR, DATA_DIR, INSTALLED, ROOT_DIR  # noqa: F401 - INSTALLED·ROOT_DIR는 다른 파일이 config에서 읽는다

PAPERS_DIR = DATA_DIR / "papers"
SETTINGS_PATH = DATA_DIR / "settings.json"
DB_PATH = DATA_DIR / "paperlens.db"
STATIC_DIR = APP_DIR / "static"

# 이 데이터 폴더를 전에 쓴 적이 있는가(앱을 켜면 DB를 만들기 전에 이 파일을 먼저 읽는다).
# 화면 언어를 정하지 않은 예전 설치는 한국어로 두고, 새 설치만 브라우저 언어를 따른다.
EXISTING_INSTALL = DB_PATH.exists()

# 화면 언어·AI 출력 언어. 화면 쪽 목록은 frontend/src/i18n/index.ts의 LANGS(둘을 같이 고친다)
LANGS = ("ko", "en")
# 체험판에서 지금 요청이 고른 언어 {"uiLanguage", "outputLanguage"}(demo.check가 넣는다). 그 요청이 시작한 작업에도 이어진다
REQ_LANG: ContextVar[dict] = ContextVar("pl_lang", default={})

PORT = int(os.environ.get("PAPERLENS_PORT", "8765"))

# 웹 체험판. 이 값이 없으면 내 컴퓨터 앱은 그대로 돈다(구독, 127.0.0.1, 기능 전부).
# 화면의 체험판 스위치(release.ts의 IS_WEB, 빌드할 때 VITE_PL_MODE=web)와 짝이다. 서버는 이 한 곳에서만 읽는다.
DEMO = os.environ.get("PAPERLENS_MODE") == "demo"

HOST = os.environ.get("PAPERLENS_HOST") or "127.0.0.1"  # 내 컴퓨터에서만 접속 가능(체험판 컨테이너만 0.0.0.0)
if HOST not in ("127.0.0.1", "::1", "localhost") and not DEMO:
    raise SystemExit("PAPERLENS_HOST는 체험판 모드(PAPERLENS_MODE=demo)에서만 바꿀 수 있습니다. 로그인이 없는 앱이라 밖에 열면 안 됩니다.")


def _env_num(name: str, default: float) -> float:
    return float(os.environ.get(name) or default)


# 체험판 값(모두 환경 변수로 바꿀 수 있다). 내 컴퓨터 앱에서는 쓰지 않는다
DEMO_HOSTS = [h.strip().lower() for h in os.environ.get("PAPERLENS_PUBLIC_HOSTS", "").split(",") if h.strip()]  # 비면 127.0.0.1:포트(로컬 시험)
DEMO_IP_HEADER = os.environ.get("PAPERLENS_DEMO_IP_HEADER", "").lower()  # 프록시가 넣는 진짜 IP 헤더(Fly.io: fly-client-ip). 비면 접속한 주소
# 체험판 AI는 Google Gemini API(ai/gemini.py, 키는 환경 변수 GEMINI_API_KEY). 번역·요약·질문 모두 이 모델 하나
GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
# USD / 100만 토큰. 공식 가격표(ai.google.dev/gemini-api/docs/pricing, 2026-12-21 확인, Standard 유료 등급).
# output은 생각(thinking) 토큰 포함, cacheRead는 암묵 캐시로 읽은 입력. 표에 없는 모델은 가장 비싼 단가로 센다(gemini.price)
GEMINI_PRICES = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50, "cacheRead": 0.03},
    "gemini-3.1-flash-lite": {"input": 0.25, "output": 1.50, "cacheRead": 0.025},
}
# 방문자 한 명: upload는 지금 가진 논문 수, 나머지는 30일 동안 쓴 횟수(ask = 질문·쉽게 설명·고른 글 번역·영역 질문)
DEMO_LIMITS = {k: int(_env_num(f"PAPERLENS_DEMO_LIMIT_{k.upper()}", v)) for k, v in {"upload": 1, "translate": 1, "summary": 1, "ask": 5}.items()}
DEMO_IP_FACTOR = int(_env_num("PAPERLENS_DEMO_IP_FACTOR", 3))  # IP 하나가 하루에 쓸 수 있는 양 = 방문자 한도 × 이 값(학교처럼 여럿이 한 IP를 쓴다)
DEMO_DAY_USD = _env_num("PAPERLENS_DEMO_DAY_USD", 0.75)  # 전체 AI 금액 상한: 최근 24시간
DEMO_MONTH_USD = _env_num("PAPERLENS_DEMO_MONTH_USD", 22)  # 최근 30일
DEMO_MAX_MB = int(_env_num("PAPERLENS_DEMO_MAX_MB", 20))
DEMO_MAX_PAGES = int(_env_num("PAPERLENS_DEMO_MAX_PAGES", 30))
DEMO_KEEP_HOURS = _env_num("PAPERLENS_DEMO_KEEP_HOURS", 72)  # 마지막으로 연 뒤 이만큼 지나면 지운다
DEMO_RPM = int(_env_num("PAPERLENS_DEMO_RPM", 600))  # IP 하나의 /api 요청 수(1분)
DEMO_FEEDBACK = os.environ.get("PAPERLENS_DEMO_FEEDBACK") == "1"  # 피드백 게시판 API를 열지(demo.ALLOW의 FEEDBACK 묶음)

# 피드백 게시판. 설치판은 이 주소로 중계한다(환경 변수는 시험할 때만)
FEEDBACK_URL = (os.environ.get("PAPERLENS_FEEDBACK_URL") or "https://paperlens-ai.com").strip().rstrip("/")
# 아래는 게시판 서버(체험판, feedback_hub.py)의 값
FEEDBACK_ADMIN = os.environ.get("PAPERLENS_FEEDBACK_ADMIN", "").strip()  # 관리자 키(16자 이상). 비면 관리자 기능 꺼짐. fly secrets로만 넣는다
FEEDBACK_ADMIN_TRIES = 10  # IP 하나가 하루에 틀릴 수 있는 횟수
FEEDBACK_DAY = {"post": 10, "extra": 20, "comment": 40, "vote": 100, "upload": 15}  # 한 사람이 하루(24시간)에 쓰는 횟수
FEEDBACK_IP_FACTOR = 4  # IP 하나 = 한 사람 × 이 값(연구실처럼 여럿이 한 IP를 쓴다)
FEEDBACK_DAY_TOTAL = {"post": 200, "extra": 400, "comment": 800, "vote": 4000, "upload": 200}  # 모두 합쳐. 번호·쿠키·IP를 바꿔 가며 쓰는 것을 막는다
FEEDBACK_LOOSE_MB = 50  # 올리고 아직 글에 붙이지 않은 이미지를 모두 합친 크기. 아래의 폴더 상한보다 작아야 한다
FEEDBACK_MAX_MB = 200  # feedback/ 폴더와 feedback.db 각각의 크기(볼륨은 논문과 함께 1GB)

# 작업 종류: 번역(문단), 요약, 질문(선택 영역/대화)
TASKS = ("translate", "summary", "qa")

# 작업별 기본 모델과 effort (AI 연결 방식별)
# - claude_code: Claude 구독(Claude Code CLI). 모델은 Claude Code의 별칭(sonnet/opus/haiku)을 쓴다.
# - api: Claude API 키. 2026-10-19 기준 공식 문서(platform.claude.com/docs/en/models/overview)의 모델 ID.
ENGINE_DEFAULTS = {
    "claude_code": {
        "models": {"translate": "sonnet", "summary": "opus", "qa": "sonnet"},
        "effort": {"translate": "low", "summary": "", "qa": "medium"},
    },
    "api": {
        "models": {
            "translate": "claude-sonnet-5-5",
            "summary": "claude-opus-5-5",
            "qa": "claude-sonnet-5-5",
        },
        "effort": {"translate": "low", "summary": "", "qa": "medium"},
    },
}

DEFAULT_SETTINGS = {
    # 기본은 Claude 구독(Claude Code). API 키 방식은 사용자가 직접 바꿀 때만 쓴다.
    "engine": "claude_code",
    "claudeCode": {"path": ""},
    "models": dict(ENGINE_DEFAULTS["claude_code"]["models"]),
    # 빈 문자열 = 모델 기본값. 허용 값: low, medium, high, xhigh, max
    "effort": dict(ENGINE_DEFAULTS["claude_code"]["effort"]),
    "translation": {
        "batchChars": 3200,  # 한 번의 요청에 넣는 원문 글자 수(대략)
        "concurrency": 3,  # 동시에 보내는 번역 요청 수
    },
    # USD / 100만 토큰. 공식 가격표(platform.claude.com/docs/en/about-claude/pricing, 2026-10-19 확인).
    # API 키 방식의 비용 '추정'에만 쓰인다(구독 방식은 별도 청구 없음).
    "prices": {
        "claude-fable-5-1": {"input": 10.0, "output": 50.0, "cacheRead": 0.25},
        "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cacheRead": 0.20},
        "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cacheRead": 0.10},
        "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cacheRead": 0.01},
    },
    # 아이폰·아이패드에서 열기(Tailscale). host: 이 PC의 Tailscale 주소(<pc이름>.<tailnet>.ts.net),
    # users: 들어올 수 있는 Tailscale 로그인 이름. 둘 중 하나라도 비면 꺼진다.
    # 화면(설정 API)에서는 바꿀 수 없고 settings.json에서만 바꾼다(앱을 다시 켜야 적용).
    "remote": {"host": "", "users": []},
    # 피드백 게시판. testerId는 이 설치의 익명 식별자(UUIDv4)로, 처음 쓸 때 한 번 만들어 보관한다. 내 비공개 글을 여는 열쇠라 화면에도 보내지 않는다.
    "feedback": {"testerId": "", "alias": ""},
    # 화면 언어. ''이면 아직 안 정함(화면이 처음 켤 때 브라우저 언어로 정해 저장한다)
    "uiLanguage": "",
    # 번역·요약·대화 답의 언어. 'auto' = 화면 언어와 같게
    "outputLanguage": "auto",
    # 켤 때 GitHub에 새 버전이 있는지 확인(paperlens/updates.py)
    "updateCheck": True,
}

ALLOWED_EFFORT = {"", "low", "medium", "high", "xhigh", "max"}

_lock = threading.Lock()


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict:
    ensure_dirs()
    with _lock:
        data = {}
        if SETTINGS_PATH.exists():
            try:
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        if "uiLanguage" not in data and EXISTING_INSTALL:
            data = {**data, "uiLanguage": "ko"}
    merged = _merge(DEFAULT_SETTINGS, data)
    if DEMO:  # 체험판: 서버의 Gemini API 키로 싼 모델만(설정을 바꾸는 API는 막혀 있다), 언어는 방문자가 고른 것
        merged = _merge(merged, {**REQ_LANG.get(), "engine": "gemini", "models": {t: GEMINI_MODEL for t in TASKS}, "remote": {"host": "", "users": []}})
    return merged


def save_settings(new: dict) -> dict:
    current = load_settings()
    merged = _merge(current, new)
    # 검증
    if merged.get("engine") not in ENGINE_DEFAULTS:
        merged["engine"] = "claude_code"
    cc = merged.get("claudeCode") or {}
    merged["claudeCode"] = {"path": str(cc.get("path") or "").strip()[:500]}
    for task in TASKS:
        m = str(merged["models"].get(task) or "").strip()
        if not m:
            m = ENGINE_DEFAULTS[merged["engine"]]["models"][task]
        merged["models"][task] = m[:100]
        e = str(merged["effort"].get(task) or "")
        merged["effort"][task] = e if e in ALLOWED_EFFORT else ""
    tr = merged["translation"]
    tr["batchChars"] = max(800, min(12000, int(tr.get("batchChars") or 3200)))
    tr["concurrency"] = max(1, min(8, int(tr.get("concurrency") or 3)))
    fb = merged.get("feedback") or {}
    tid = str(fb.get("testerId") or "").strip()[:64]
    if tid:
        try:
            tid = str(uuid.UUID(tid))
        except Exception:
            tid = ""
    merged["feedback"] = {"testerId": tid, "alias": str(fb.get("alias") or "").strip()[:40]}  # 옛 url·betaCode는 버린다
    if merged.get("uiLanguage") not in LANGS:
        merged["uiLanguage"] = current.get("uiLanguage") if current.get("uiLanguage") in LANGS else ""
    if merged.get("outputLanguage") not in (*LANGS, "auto"):
        merged["outputLanguage"] = "auto"
    merged["updateCheck"] = bool(merged.get("updateCheck", True))
    with _lock:
        tmp = SETTINGS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_PATH)
    return merged


def ensure_tester_id() -> str:
    """피드백 게시판용 익명 설치 식별자(UUIDv4)를 돌려준다. 없으면 만들어 settings.json에 저장한다."""
    s = load_settings()
    tid = str((s.get("feedback") or {}).get("testerId") or "").strip()
    if tid:
        try:
            return str(uuid.UUID(tid))
        except Exception:
            pass
    tid = str(uuid.uuid4())
    save_settings({"feedback": {"testerId": tid}})
    return tid
