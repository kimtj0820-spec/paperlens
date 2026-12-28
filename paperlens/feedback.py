"""설치판의 피드백 게시판 중계와 모델 개선용 메타데이터 수집기.

- 글은 paperlens-ai.com에 있다(그 서버의 feedback_hub.py). 브라우저 CSP(connect-src 'self')를 지키려고 이 PC의 서버가 중계한다.
- 앱/분석기/프롬프트/모델 버전을 자동 수집하되, 논문 원문·번역 발췌·스크린샷은 사용자가 명시적으로 동의한 경우에만 보낸다.
- 진단 정보에 포함된 사용자 PC 경로·API 키·Tailscale 호스트는 전송 전에 마스킹한다.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import platform
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Optional

from . import __version__, config, i18n
from .ai import client, prompts
from .analysis import analyze, common

log = logging.getLogger("paperlens.feedback")

MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024  # 2MB
HTTP_TIMEOUT = 15

_WIN_USER_RE = re.compile(r"([A-Za-z]:\\Users\\)[^\\/\s\"']+", re.I)
_UNIX_USER_RE = re.compile(r"(/(?:Users|home)/)[^/\s\"']+")
_API_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")
_TS_HOST_RE = re.compile(r"\b[a-z0-9-]+\.[a-z0-9-]+\.ts\.net\b", re.I)
# 기본 익명 닉네임(언어마다 다름). 이 이름은 '내 닉네임'으로 기억하지 않는다
_ANON_ALIASES = {m["feedback.anon"] for m in i18n.MESSAGES.values()}


class FeedbackError(Exception):
    def __init__(self, message: str, status: int, code: str):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # 옮겨 간 주소로 번호(X-Tester-Id)를 넘기지 않는다


def relay(method: str, path: str, *, query: Optional[dict[str, Any]] = None, payload: Optional[dict[str, Any]] = None, image: Optional[tuple[bytes, dict]] = None, context=None) -> Any:
    """paperlens-ai.com의 게시판(feedback_hub.py)에 보내고 답(JSON, 이미지는 바이트)을 돌려준다. 실패하면 FeedbackError(상태 코드와 code는 server/README.md의 표)"""
    url = f"{config.FEEDBACK_URL}/api/feedback/{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    headers = {
        "User-Agent": f"PaperLens/{__version__}",  # 기본값 Python-urllib은 Cloudflare가 403으로 막는다
        "X-PaperLens": "1",
        "Origin": config.FEEDBACK_URL,
        "X-Tester-Id": config.ensure_tester_id(),
        "x-pl-lang": i18n.ui_lang(),
    }
    data: Optional[bytes] = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    elif image:
        raw, fields = image
        cut = uuid.uuid4().hex
        parts = [f'--{cut}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items() if v is not None]
        head = f'--{cut}\r\nContent-Disposition: form-data; name="file"; filename="image"\r\nContent-Type: {image_mime(raw)}\r\n\r\n'.encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={cut}"
        data = b"".join(parts) + head + raw + f"\r\n--{cut}--\r\n".encode()
    elif method != "GET":
        data = b""

    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=HTTP_TIMEOUT) as resp:
            body = resp.read()
            return json.loads(body) if resp.headers.get_content_type() == "application/json" else body
    except urllib.error.HTTPError as e:
        try:
            got = json.loads(e.read())
            code, text = str(got["code"]), str(got["error"])
        except Exception:  # 게시판이 만든 오류가 아니다(Cloudflare·Fly의 HTML 등)
            code = text = ""
        if code.startswith("feedback_"):
            raise FeedbackError(text, e.code, code)
        if e.code == 429:
            raise FeedbackError(i18n.msg("feedback.busy"), 429, "feedback_busy")
        log.warning("feedback server answered %s", e.code)
        raise FeedbackError(i18n.msg("feedback.down"), 502, "feedback_down")
    except (OSError, http.client.HTTPException, ValueError) as e:  # URLError·TimeoutError도 OSError
        if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
            raise FeedbackError(i18n.msg("feedback.timeout"), 504, "feedback_timeout")
        log.warning("feedback server unreachable: %s", scrub_text(str(e)))
        raise FeedbackError(i18n.msg("feedback.unreachable"), 502, "feedback_unreachable")


def image_mime(data: bytes) -> str:
    """파일 앞 바이트로 본 이미지 종류. PNG·JPEG·WebP가 아니면 "" """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def post_payload(storage, body: dict[str, Any]) -> dict[str, Any]:
    """화면이 보낸 글에 버전·모델 정보를 붙이고 PC 경로·키를 가린다"""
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
        "consent_training": bool(body.get("consent_training")),
    }
    if body.get("llm_model"):
        merged["llm_model"] = body["llm_model"]

    if priv := _clean_private(body.get("private_payload")):
        merged["private_payload"] = priv

    _remember_alias(str(merged["author_alias"]).strip())
    return merged


def _clean_private(priv: Any) -> dict[str, Any]:
    if not isinstance(priv, dict):
        return {}
    out: dict[str, Any] = {}
    for k in ("source_text", "model_output", "user_correction", "context_before"):
        v = priv.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()[:8000]
    if isinstance(priv.get("layout_payload"), dict):
        out["layout_payload"] = priv["layout_payload"]
    if isinstance(priv.get("diagnostics"), dict):
        out["diagnostics"] = scrub_obj(priv["diagnostics"])
    if isinstance(priv.get("attachments"), list) and priv["attachments"]:
        out["attachments"] = priv["attachments"][:3]
    return out


def extra_payload(body: dict[str, Any]) -> dict[str, Any]:
    """올린 글에 보탤 것. 화면이 보낸 다른 값(논문 번호 등)은 넘기지 않는다"""
    out = {k: body[k] for k in ("description", "feature_type", "issue_tags", "severity", "consent_training") if k in body}
    return out | {"private_payload": _clean_private(body.get("private_payload"))}


def comment_payload(body: dict[str, Any]) -> dict[str, Any]:
    alias = str(body.get("author_alias") or (config.load_settings().get("feedback") or {}).get("alias") or i18n.msg("feedback.anon")).strip()[:40]
    _remember_alias(alias)
    return {"body": body.get("body"), "author_alias": alias}


def _remember_alias(alias: str) -> None:
    """닉네임을 입력했으면 다음에도 편하게 쓰도록 이 컴퓨터의 설정에 기억"""
    if alias and alias not in _ANON_ALIASES and alias != (config.load_settings().get("feedback") or {}).get("alias"):
        config.save_settings({"feedback": {"alias": alias[:40]}})
