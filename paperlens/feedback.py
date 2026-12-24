"""피드백 게시판 백엔드 프록시 및 모델 개선용 메타데이터 수집기.

- 브라우저 CSP(connect-src 'self')를 훼손하지 않기 위해 로컬 FastAPI가 Supabase Edge Function으로 중계한다.
- 앱/분석기/프롬프트/모델 버전을 자동 수집하되, 논문 원문·번역 발췌·스크린샷은 사용자가 명시적으로 동의한 경우에만 보낸다.
- 진단 정보에 포함된 사용자 PC 경로·API 키·Tailscale 호스트는 전송 전에 마스킹한다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from . import __version__, config, i18n
from .ai import client, prompts
from .analysis import analyze, common

MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024  # 2MB
ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}
HTTP_TIMEOUT = 15

_WIN_USER_RE = re.compile(r"([A-Za-z]:\\Users\\)[^\\/\s\"']+", re.I)
_UNIX_USER_RE = re.compile(r"(/(?:Users|home)/)[^/\s\"']+")
_API_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")
_TS_HOST_RE = re.compile(r"\b[a-z0-9-]+\.[a-z0-9-]+\.ts\.net\b", re.I)
# 기본 익명 닉네임(언어마다 다름). 이 이름은 '내 닉네임'으로 기억하지 않는다
_ANON_ALIASES = {m["feedback.anon"] for m in i18n.MESSAGES.values()}


class FeedbackError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status
        self.message = message


def scrub_text(text: str) -> str:
    """진단 로그·오류 메시지에 섞일 수 있는 로컬 경로, API 키, Tailscale 주소를 가린다."""
    if not text:
        return ""
    s = _WIN_USER_RE.sub(r"\1<user>", text)
    s = _UNIX_USER_RE.sub(r"\1<user>", s)
    s = _API_KEY_RE.sub("sk-ant-<redacted>", s)
    s = _TS_HOST_RE.sub("<tailscale-host>", s)
    return s


def scrub_obj(v: Any) -> Any:
    if isinstance(v, str):
        return scrub_text(v)
    if isinstance(v, list):
        return [scrub_obj(x) for x in v]
    if isinstance(v, dict):
        return {str(k): scrub_obj(val) for k, val in v.items()}
    return v


def resolve_connection(settings: Optional[dict] = None) -> dict[str, Any]:
    """피드백 서버 주소·베타 코드를 settings.json과 환경변수에서 읽어 돌려준다."""
    s = settings if settings is not None else config.load_settings()
    fb = s.get("feedback") or {}
    env_url = (os.environ.get("PAPERLENS_FEEDBACK_URL") or "").strip().rstrip("/")
    env_code = (os.environ.get("PAPERLENS_FEEDBACK_BETA_CODE") or "").strip()
    url = str(fb.get("url") or "").strip().rstrip("/") or env_url
    beta_code = str(fb.get("betaCode") or "").strip() or env_code
    alias = str(fb.get("alias") or "").strip()
    if url and not (url.startswith("https://") or url.startswith("http://")):
        url = ""
    return {
        "url": url,
        "urlFromEnv": bool(not fb.get("url") and env_url),
        "betaCode": beta_code,
        "hasBetaCode": bool(beta_code),
        "betaCodeFromEnv": bool(not fb.get("betaCode") and env_code),
        "alias": alias,
        "configured": bool(url),
    }


def _task_for_feature(feature_type: Optional[str]) -> str:
    ft = (feature_type or "").strip()
    if ft in ("summary",):
        return "summary"
    if ft in ("qa_single", "qa_explain", "multichat"):
        return "qa"
    return "translate"


def paper_hash_of(paper_id: str) -> str:
    """논문 제목·원문 없이 동일 논문의 중복 제보를 묶기 위한 익명 해시."""
    return hashlib.sha256(f"{paper_id}:paperlens-fb-v1".encode("utf-8")).hexdigest()[:16]


def collect_context(
    storage,
    settings: Optional[dict] = None,
    paper_id: Optional[str] = None,
    seg_id: Optional[str] = None,
    feature_type: Optional[str] = None,
    view_mode: Optional[str] = None,
    page: Optional[int] = None,
) -> dict[str, Any]:
    """현재 앱·모델·프롬프트·레이아웃 컨텍스트를 수집한다.

    반환:
      autoMeta: 게시판 메타데이터에 자동 기록할 안전한 기술 정보(원문·제목 없음)
      excerptCandidate: 사용자가 opt-in 체크할 때만 보낼 발췌 후보(읽기 화면 퀵 제보용)
    """
    s = settings if settings is not None else config.load_settings()
    task = _task_for_feature(feature_type)
    engine = client.engine_of(s)
    models = s.get("models") or {}
    efforts = s.get("effort") or {}
    layout_stat = analyze.layout_status()

    auto_meta: dict[str, Any] = {
        "app_version": __version__,
        "build_id": (os.environ.get("PAPERLENS_BUILD_ID") or "").strip() or None,
        "ai_engine": engine,
        "llm_model": str(models.get(task) or "") or None,
        "llm_effort": str(efforts.get(task) or ""),
        "prompt_version": prompts.PROMPT_VERSION,
        "analysis_version": common.ANALYSIS_VERSION,
        "layout_engine": layout_stat.get("engine"),
        "layout_model": layout_stat.get("model"),
        "os_platform": f"{platform.system()} {platform.release()} ({platform.machine()})".strip(),
        "source_lang": "en",
        "target_lang": "ko",
        "feature_type": feature_type or None,
        "view_mode": view_mode or None,
        "segment_kind": None,
        "paper_hash": None,
    }
    excerpt: dict[str, Any] = {
        "source_text": "",
        "model_output": "",
        "context_before": "",
        "page": page,
        "layout_payload": None,
    }

    if paper_id and storage is not None:
        paper = storage.get_paper(paper_id)
        if paper:
            auto_meta["paper_hash"] = paper_hash_of(paper_id)
            st = storage.load_structure(paper_id) or {}
            lay = st.get("layout") if isinstance(st.get("layout"), dict) else {}
            if lay:
                auto_meta["layout_engine"] = lay.get("engine") or auto_meta["layout_engine"]
                auto_meta["layout_model"] = lay.get("model")
            elif st:
                auto_meta["layout_engine"] = "pymupdf"
                auto_meta["layout_model"] = None

            segs = st.get("segments") or []
            if seg_id:
                idx = next((i for i, sg in enumerate(segs) if sg.get("id") == seg_id), None)
                if idx is not None:
                    sg = segs[idx]
                    auto_meta["segment_kind"] = sg.get("kind")
                    excerpt["source_text"] = str(sg.get("text") or "")[:4000]
                    excerpt["page"] = sg.get("page")
                    if idx > 0:
                        excerpt["context_before"] = str(segs[idx - 1].get("text") or "")[:1500]
                    tr = (storage.get_translations(paper_id) or {}).get(seg_id)
                    if tr:
                        excerpt["model_output"] = str(tr.get("ko") or "")[:4000]
                        if tr.get("model"):
                            auto_meta["llm_model"] = tr["model"]

            target_page = excerpt["page"] or page
            if isinstance(target_page, int) and target_page >= 1:
                pages = st.get("pages") or []
                pinfo = pages[target_page - 1] if target_page <= len(pages) else {}
                blocks = [b for b in (st.get("blocks") or []) if b.get("page") == target_page]
                if blocks or pinfo:
                    excerpt["layout_payload"] = {
                        "page": target_page,
                        "w": pinfo.get("w"),
                        "h": pinfo.get("h"),
                        "blocks": blocks[:200],
                    }

    return {"autoMeta": auto_meta, "excerptCandidate": excerpt}


def _request(
    method: str,
    path: str,
    *,
    query: Optional[dict[str, Any]] = None,
    payload: Optional[dict[str, Any]] = None,
    settings: Optional[dict] = None,
) -> dict[str, Any]:
    conn = resolve_connection(settings)
    if not conn["configured"]:
        raise FeedbackError(i18n.msg("feedback.not_connected"), 503)

    url = conn["url"] + path
    if query:
        qs = urllib.parse.urlencode({k: v for k, v in query.items() if v is not None and v != ""})
        if qs:
            url = f"{url}?{qs}"

    tester_id = config.ensure_tester_id()
    headers = {
        "Accept": "application/json",
        "X-Tester-Id": tester_id,
    }
    if conn["betaCode"]:
        headers["X-Beta-Code"] = conn["betaCode"]

    data: Optional[bytes] = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", errors="replace")
            j = json.loads(raw) if raw else {}
            msg = str(j.get("error") or j.get("message") or i18n.msg("feedback.server_error", code=e.code))
        except Exception:
            msg = i18n.msg("feedback.server_error", code=e.code)
        raise FeedbackError(msg, e.code)
    except urllib.error.URLError as e:
        raise FeedbackError(i18n.msg("feedback.unreachable", error=scrub_text(str(e.reason))), 502)
    except TimeoutError:
        raise FeedbackError(i18n.msg("feedback.timeout"), 504)
    except Exception as e:
        raise FeedbackError(i18n.msg("feedback.request_failed", error=scrub_text(str(e))), 502)


def list_posts(params: dict[str, Any]) -> dict[str, Any]:
    return _request("GET", "/posts", query=params)


def get_post(post_id: str) -> dict[str, Any]:
    return _request("GET", f"/posts/{urllib.parse.quote(post_id, safe='')}")


def create_post(storage, body: dict[str, Any]) -> dict[str, Any]:
    s = config.load_settings()
    ctx = collect_context(
        storage,
        s,
        paper_id=body.get("paper_id"),
        seg_id=body.get("seg_id"),
        feature_type=body.get("feature_type"),
        view_mode=body.get("view_mode"),
    )["autoMeta"]

    # 클라이언트에서 전달한 값이 우선하되, 빠진 기술 컨텍스트는 서버에서 자동 보강
    merged: dict[str, Any] = {
        **ctx,
        "category": body.get("category"),
        "visibility": body.get("visibility") or "public",
        "title": body.get("title"),
        "description": body.get("description") or "",
        "author_alias": (body.get("author_alias") or (s.get("feedback") or {}).get("alias") or i18n.msg("feedback.anon")),
        "feature_type": body.get("feature_type") or ctx.get("feature_type"),
        "view_mode": body.get("view_mode") or ctx.get("view_mode"),
        "severity": body.get("severity"),
        "urgency": body.get("urgency"),
        "source_lang": body.get("source_lang") or "en",
        "target_lang": body.get("target_lang") or "ko",
        "academic_domain": body.get("academic_domain"),
        "rating": body.get("rating"),
        "sentiment": body.get("sentiment"),
        "issue_tags": body.get("issue_tags") or [],
        "segment_kind": body.get("segment_kind") or ctx.get("segment_kind"),
        "viewport": body.get("viewport"),
        "source_channel": "desktop_app",
        "consent_training": bool(body.get("consent_training")),
    }
    if body.get("llm_model"):
        merged["llm_model"] = body["llm_model"]

    priv = body.get("private_payload")
    if isinstance(priv, dict) and priv:
        clean_priv: dict[str, Any] = {}
        for k in ("source_text", "model_output", "user_correction", "context_before"):
            v = priv.get(k)
            if isinstance(v, str) and v.strip():
                clean_priv[k] = v.strip()[:8000]
        if isinstance(priv.get("layout_payload"), dict):
            clean_priv["layout_payload"] = priv["layout_payload"]
        if isinstance(priv.get("diagnostics"), dict):
            clean_priv["diagnostics"] = scrub_obj(priv["diagnostics"])
        if isinstance(priv.get("attachments"), list) and priv["attachments"]:
            clean_priv["attachments"] = priv["attachments"][:3]
        if clean_priv:
            merged["private_payload"] = clean_priv

    # 닉네임을 입력했으면 다음에도 편하게 쓰도록 로컬 설정에 기억
    alias = str(merged.get("author_alias") or "").strip()
    if alias and alias not in _ANON_ALIASES and alias != (s.get("feedback") or {}).get("alias"):
        config.save_settings({"feedback": {"alias": alias[:40]}})

    return _request("POST", "/posts", payload=merged, settings=s)


def toggle_vote(post_id: str) -> dict[str, Any]:
    return _request("POST", f"/posts/{urllib.parse.quote(post_id, safe='')}/vote", payload={})


def add_comment(post_id: str, body: dict[str, Any]) -> dict[str, Any]:
    s = config.load_settings()
    alias = str(body.get("author_alias") or (s.get("feedback") or {}).get("alias") or i18n.msg("feedback.anon")).strip()[:40]
    if alias and alias not in _ANON_ALIASES and alias != (s.get("feedback") or {}).get("alias"):
        config.save_settings({"feedback": {"alias": alias}})
    return _request(
        "POST",
        f"/posts/{urllib.parse.quote(post_id, safe='')}/comments",
        payload={"body": str(body.get("body") or "").strip()[:3000], "author_alias": alias},
        settings=s,
    )


def upload_attachment(data: bytes, mime: str, width: Optional[int] = None, height: Optional[int] = None) -> dict[str, Any]:
    if mime not in ALLOWED_IMAGE_MIMES:
        raise FeedbackError(i18n.msg("feedback.image_type"), 400)
    if not data or len(data) > MAX_ATTACHMENT_BYTES:
        raise FeedbackError(i18n.msg("feedback.image_size"), 400)
    b64 = base64.b64encode(data).decode("ascii")
    return _request(
        "POST",
        "/attachments",
        payload={"mime": mime, "data_base64": b64, "width": width, "height": height},
    )


def check_health() -> dict[str, Any]:
    return _request("GET", "/health")
