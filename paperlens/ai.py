"""Claude API 호출: 번역(문단 묶음), 요약(근거 인용), 선택 영역 질문(스트리밍).

- 모델과 effort는 항상 settings에서 읽는다(작업별로 다르게 지정 가능).
- 구조화 출력(output_config.format)으로 번역 JSON을 받는다.
- 요약·질문은 논문 전체를 '사용자 정의 문서(custom content)'로 보내고 인용(citations)을 켜서,
  답변의 근거가 어느 문단(=원문 위치)인지 받아 온다. 문서 블록은 프롬프트 캐시로 재사용한다.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import json
import logging
import re
import unicodedata
from typing import Any, AsyncIterator, Optional

import anthropic
from anthropic import AsyncAnthropic

from . import cc_engine as cc
from . import config, gemini, langs, prompts, secret_store
from .i18n import msg as _msg
from .migrate import ABSTRACT_LEAD_RE, KO_ABSTRACT_RE, RUNIN_HEAD_RE

log = logging.getLogger("paperlens.ai")

# AI 연결 설정이 필요한 오류(API 키 없음, Claude Code 설치·로그인·구독 아님): 화면이 설정으로 안내한다
SETUP = cc.SETUP


def no_key_message() -> str:
    return _msg("ai.no_key", env=secret_store.ENV_NAME)


class AIError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류. code: 화면이 가려 볼 종류(SETUP 등, 없으면 "")"""

    def __init__(self, message: str, fatal: bool = False, code: str = ""):
        super().__init__(message)
        self.fatal = fatal
        self.code = code


_client_state: dict[str, Any] = {"key": None, "client": None}


def get_client() -> AsyncAnthropic:
    key, _src = secret_store.get_key()
    if not key:
        raise AIError(no_key_message(), fatal=True, code=SETUP)
    if _client_state["key"] != key or _client_state["client"] is None:
        _client_state["client"] = AsyncAnthropic(
            api_key=key,
            max_retries=3,
            timeout=600.0,
        )
        _client_state["key"] = key
    return _client_state["client"]


def reset_client() -> None:
    _client_state["key"] = None
    _client_state["client"] = None


def engine_of(settings: dict) -> str:
    """'claude_code'(구독, 기본) 또는 'api'(API 키). 웹 체험판(config.DEMO)은 늘 'gemini'(서버의 Gemini API 키).
    gemini는 구독과 같은 길(글로 주고받기, _llm)을 타므로 갈림길은 `!= "api"`로 본다."""
    if config.DEMO:
        return "gemini"
    return "api" if settings.get("engine") == "api" else "claude_code"


def _llm():
    """구독 길의 실행기: 웹 체험판은 Gemini API(gemini.py), 내 컴퓨터 앱은 Claude 구독(cc_engine.py). run·stream 모양이 같다"""
    return gemini if config.DEMO else cc


def ensure_ready(settings: dict) -> Optional[str]:
    """선택된 AI 연결 방식이 쓸 수 있는 상태인지 확인. Claude Code면 실행 파일 경로를 돌려준다."""
    engine = engine_of(settings)
    if engine == "api":
        get_client()
        return None
    if engine == "gemini":
        if not gemini.api_key():
            raise AIError(_msg("ai.demo.unavailable"), fatal=True)
        return ""
    return ensure_subscription(settings)


def _cc_err(e: Exception) -> AIError:
    if isinstance(e, AIError):
        return e
    if isinstance(e, (cc.CCError, gemini.GeminiError)):
        return AIError(str(e), fatal=e.fatal, code=e.code)
    if config.DEMO:
        return AIError(_msg("ai.api.other", detail=e))
    return AIError(_msg("ai.cc_failed", error=e))


_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


def _scrub(msg: str) -> str:
    return _KEY_RE.sub("sk-ant-***", msg or "")[:500]


def friendly_error(exc: BaseException, model: str = "") -> AIError:
    if isinstance(exc, AIError):
        return exc
    detail = ""
    try:
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            detail = (body.get("error") or {}).get("message") or ""
    except Exception:
        detail = ""
    detail = _scrub(detail or str(exc))
    if isinstance(exc, anthropic.AuthenticationError):
        return AIError(_msg("ai.api.auth"), fatal=True, code=SETUP)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return AIError(_msg("ai.api.permission", detail=detail), fatal=True)
    if isinstance(exc, anthropic.NotFoundError):
        return AIError(_msg("ai.api.not_found", model=model, detail=detail), fatal=True)
    if isinstance(exc, anthropic.RateLimitError):
        return AIError(_msg("ai.api.rate_limit"))
    if isinstance(exc, getattr(anthropic, "OverloadedError", ())) or getattr(exc, "status_code", 0) == 529:
        return AIError(_msg("ai.api.overloaded"))
    if isinstance(exc, anthropic.BadRequestError):
        low = detail.lower()
        if "credit" in low or "balance" in low or "billing" in low:
            return AIError(_msg("ai.api.credit", detail=detail), fatal=True)
        return AIError(_msg("ai.api.bad_request", detail=detail), fatal=True)
    if isinstance(exc, (anthropic.APITimeoutError,)):
        return AIError(_msg("ai.api.timeout"))
    if isinstance(exc, anthropic.APIConnectionError):
        return AIError(_msg("ai.api.connection"))
    if isinstance(exc, anthropic.APIStatusError):
        return AIError(_msg("ai.api.status", status=getattr(exc, "status_code", "?"), detail=detail))
    return AIError(_msg("ai.api.other", detail=detail))


# ---------------------------------------------------------------------------
# 사용량·비용
# ---------------------------------------------------------------------------


def _price_for(model: str, settings: dict) -> Optional[dict]:
    prices = settings.get("prices") or {}
    if model in prices:
        return prices[model]
    for k, v in prices.items():
        if model.startswith(k):
            return v
    return None


def usage_dict(u: Any, model: str, settings: dict) -> dict:
    if u is None:
        return {"input": 0, "output": 0, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0.0}
    inp = int(getattr(u, "input_tokens", 0) or 0)
    out = int(getattr(u, "output_tokens", 0) or 0)
    cw = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
    cr = int(getattr(u, "cache_read_input_tokens", 0) or 0)
    cw1h = 0
    cc = getattr(u, "cache_creation", None)
    if cc is not None:
        cw1h = int(getattr(cc, "ephemeral_1h_input_tokens", 0) or 0)
    cost = 0.0
    p = _price_for(model, settings)
    if p:
        mult = 1.0
        if model.startswith("claude-haiku-5-5") and (inp + cw + cr) > 100_000:
            mult = 5.0  # Haiku 5.5: 10만 토큰 초과 프롬프트는 높은 단가
        pin, pout, pcr = p["input"] * mult, p["output"] * mult, p.get("cacheRead", p["input"] * 0.1) * mult
        cost = (inp * pin + out * pout + (cw - cw1h) * pin * 1.25 + cw1h * pin * 2.0 + cr * pcr) / 1_000_000
    return {"input": inp, "output": out, "cacheWrite": cw, "cacheRead": cr, "costUsd": round(cost, 5)}


def output_config(settings: dict, task: str, schema: Optional[dict] = None) -> Optional[dict]:
    cfg: dict[str, Any] = {}
    effort = (settings.get("effort") or {}).get(task) or ""
    if effort:
        cfg["effort"] = effort
    if schema is not None:
        cfg["format"] = {"type": "json_schema", "schema": schema}
    return cfg or None


def _params(settings: dict, task: str, **kw) -> dict:
    schema = kw.pop("schema", None)
    params = dict(kw)
    params["model"] = settings["models"][task]
    oc = output_config(settings, task, schema)
    if oc:
        params["output_config"] = oc
    return params


# ---------------------------------------------------------------------------
# 텍스트 변환
# ---------------------------------------------------------------------------


def rich_to_llm(rich: str, tex: Optional[dict] = None) -> str:
    """분석기의 마크업을 AI가 읽기 쉬운 형태로: <m>x<sub>i</sub></m> → $x_{i}$

    tex: 원문 그림에서 읽은 LaTeX {"m": {수식 조각 번호: LaTeX}, "b": {수식 밖 □ 번호: LaTeX}} — 있으면 그것으로 바꾼다."""
    if (tex or {}).get("f"):
        return f"$${tex['f']}$$"  # 식 전체를 원문 그림에서 읽은 것
    tm = (tex or {}).get("m") or {}
    tb = (tex or {}).get("b") or {}
    out: list[str] = []
    mi = bi = 0
    for part in re.split(r"(<m>.*?</m>)", rich or "", flags=re.S):
        if part.startswith("<m>") and part.endswith("</m>"):
            if mi in tm:
                # 원문에서 앞 조각과 한 식으로 묶여 이미 그 LaTeX에 들어간 조각은 빈 문자열
                if tm[mi]:
                    out.append(f"${tm[mi]}$")
            else:
                inner = part[3:-4]
                inner = re.sub(r"<sup>(.*?)</sup>", r"^{\1}", inner)
                inner = re.sub(r"<sub>(.*?)</sub>", r"_{\1}", inner)
                out.append(f"${inner}$")
            mi += 1
            continue
        if tb and "□" in part:
            pieces = part.split("□")
            buf = pieces[0]
            for rest in pieces[1:]:
                buf += f"${tb[bi]}$" if bi in tb else "□"
                bi += 1
                buf += rest
            part = buf
        else:
            bi += part.count("□")
        out.append(part)
    s = "".join(out)
    s = re.sub(r"<sup>(.*?)</sup>", r"^{\1}", s)
    s = re.sub(r"<sub>(.*?)</sub>", r"_{\1}", s)
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def tex_by_segment(req: dict) -> dict:
    """요청에 붙은 □ 수식 풀이(mathTex 목록)를 문단별 {"m": {번호: LaTeX}, "b": {번호: LaTeX}}로"""
    out: dict = {}
    for t in req.get("mathTex") or []:
        try:
            d = out.setdefault(str(t["seg"]), {"m": {}, "b": {}})
            if t.get("kind") == "f":
                d["f"] = str(t["tex"])
            else:
                d["m" if t.get("kind") == "m" else "b"][int(t["idx"])] = str(t["tex"])
        except Exception:
            continue
    return out


def math_tex_note(req: dict, lang: str = "ko") -> str:
    """AI에게 보낼 □ 기호 풀이 목록"""
    items = req.get("mathTex") or []
    if not items:
        return ""
    lines, seen = [], set()
    for t in items:
        if not t.get("tex"):
            continue
        hint = re.sub(r"\s+", " ", str(t.get("hint") or "□")).strip()
        if t.get("kind") == "f":
            hint = ("(따로 선 식) " if lang == "ko" else "(display equation) ") + (hint[:60] + "…" if len(hint) > 60 else hint)
        key = (hint, t.get("tex"))
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"- {hint} → ${t.get('tex')}$")
    if not lines:
        return ""
    if lang != "ko":
        return (
            "[□ symbols] LaTeX read from the original image for equations whose symbols had no character information in the PDF (extracted as □). "
            "Read the □ in the selection and context as these (already substituted in the context).\n" + "\n".join(lines[:20])
        )
    return (
        "[□ 기호 풀이] PDF에 글자 정보가 없어 □로 추출된 기호가 든 수식을 원문 그림에서 읽은 LaTeX입니다. "
        "선택한 글과 문맥의 □는 이것으로 읽어 주세요(문맥에는 이미 바꿔 넣었습니다).\n" + "\n".join(lines[:20])
    )


def src_hash(seg: dict) -> str:
    return hashlib.sha1((seg.get("kind", "") + "|" + seg.get("text", "")).encode("utf-8")).hexdigest()[:16]


_STRAY_TAG_RE = re.compile(r"</?(?:i|b|em|strong)>")


def shown_ko(seg: dict, ko: str) -> str:
    """화면에 보일 번역(사용자 요청). 제목·절 제목은 원문 그대로(번역은 해 두어 문단 수·맥락은 그대로).
    문단 앞에 붙은 'Abstract'(엘스비어의 'A B S T R A C T')는 '초록'으로 옮긴 것을 원문 말로 되돌린다.
    모델이 허용 밖 꾸밈 태그('<i>m</i>번째')를 넣은 것은 태그만 뺀다(화면에 글자로 보인다)."""
    if seg.get("kind") in ("title", "heading"):
        return seg.get("text") or ko
    ko = _STRAY_TAG_RE.sub("", ko)
    m = ABSTRACT_LEAD_RE.match(seg.get("plain") or "")
    k = KO_ABSTRACT_RE.match(ko) if m else None
    return re.sub(r"\s", "", m.group(1)) + " " + ko[k.end():] if k else ko


KO_SKIP_RE = re.compile("[\\s­​-‍⁠﻿]")  # frontend/src/marks.ts의 SKIP과 같게(빈칸·보이지 않는 글자)
KO_PRE_LEN = 16  # marks.ts의 PRE_LEN과 같게(번역 글 조각의 앞 글)


def visible_ko(seg: dict, ko: str, math_text: bool = False) -> str:
    """화면에 글자로 보이는 번역(꼬리표는 내용만). math_text가 아니면 수식을 뺀다(원문 수식 그림으로 보이는 수식).
    원문 수식 그림과 짝을 못 찾은 수식('(1.–6.)')이나 그림 속에 숨겨 둔 수식 글자까지 보려면 math_text"""
    t = shown_ko(seg, ko)
    if not math_text:
        t = re.sub(r"<m>.*?</m>", " ", t, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", t))


def flat_index(text: str) -> tuple[str, list[int]]:
    """빈칸을 뺀 글과, 그 글자마다 원래 글의 자리(marks.ts가 번역 글 조각을 찾는 글)"""
    chars, idx = [], []
    for i, c in enumerate(text):
        if not KO_SKIP_RE.match(c):
            chars.append(c)
            idx.append(i)
    return "".join(chars), idx


def doc_segments(structure: dict, include_refs: bool = True) -> list[dict]:
    """인용 가능한 문서 블록(= 화면의 세그먼트) 목록."""
    out = []
    for s in structure.get("segments", []):
        kind = s["kind"]
        if kind in ("figure",):
            continue
        if kind == "reference" and not include_refs:
            continue
        if kind == "table":
            body = s.get("table_md") or s.get("plain") or ""
            text = f"[표 (p.{s['page']})]\n{body}".strip()
        elif kind == "formula":
            text = f"[수식 (p.{s['page']})] {rich_to_llm(s.get('text', ''))}"
        elif kind in ("heading", "title"):
            text = ("#" * max(1, min(4, s.get("level") or 1)) + " " if kind == "heading" else "# ") + rich_to_llm(s.get("text", ""))
        else:
            text = rich_to_llm(s.get("text", ""))
        text = text.strip()
        if not text or len(text) < 2:
            continue
        out.append({"seg": s["id"], "page": s["page"], "text": text[:20000]})
    return out


def document_block(title: str, docsegs: list[dict], ttl: str = "1h") -> dict:
    return {
        "type": "document",
        "source": {"type": "content", "content": [{"type": "text", "text": d["text"]} for d in docsegs]},
        "title": (title or "논문")[:250],
        "context": "사용자가 읽고 있는 논문 전체(PDF에서 추출, 읽기 순서). 수식은 $...$로 근사 표기됨.",
        "citations": {"enabled": True},
        "cache_control": {"type": "ephemeral", "ttl": ttl},
    }


# ---------------------------------------------------------------------------
# 모델 목록 / 연결 확인
# ---------------------------------------------------------------------------


async def list_models(settings: Optional[dict] = None) -> list[dict]:
    if settings is not None and engine_of(settings) == "claude_code":
        return [dict(m, lifecycle="active") for m in cc.model_aliases()]
    cl = get_client()
    try:
        page = await cl.models.list(limit=100)
    except Exception as exc:
        raise friendly_error(exc)
    out = []
    for m in page.data:
        out.append(
            {
                "id": m.id,
                "name": getattr(m, "display_name", m.id),
                "lifecycle": getattr(m, "lifecycle", None),
                "createdAt": str(getattr(m, "created_at", "")),
            }
        )
    return out


# ---------------------------------------------------------------------------
# 번역
# ---------------------------------------------------------------------------


class BatchTooLong(Exception):
    pass


def translate_system(settings: dict) -> str:
    lang = langs.output_lang(settings)
    if engine_of(settings) != "api":
        return prompts.get("TRANSLATE_RULES", lang) + "\n\n" + prompts.get("CC_TRANSLATE_OUTPUT", lang)
    return prompts.get("TRANSLATE_SYSTEM", lang)


def terms_for(segs: list[dict], terms: Optional[dict]) -> dict[str, str]:
    """내부 용어 목록 가운데 이 묶음의 글에 나오는 것만(지시문을 짧게). 앞쪽 낱말 경계만 봐서 복수형('blocked forces')도 걸린다"""
    if not terms:
        return {}
    text = " ".join(re.sub(r"<m>.*?</m>|<[^>]+>", " ", s["text"], flags=re.S) for s in segs).lower()
    return {en: ko for en, ko in terms.items() if re.search(r"(?<![a-z0-9])" + re.escape(en.lower()), text)}


def translate_user_text(segs: list[dict], prev_context: str, title: str, terms: Optional[dict] = None) -> str:
    seg_xml = "\n".join(f'<seg id="{s["id"]}" type="{s["kind"]}">{s["text"]}</seg>' for s in segs)
    user = f"<paper_title>{title}</paper_title>\n"
    used = terms_for(segs, terms)
    if used:
        user += "<terms>\n" + "\n".join(f"{en} => {ko}" for en, ko in used.items()) + "\n</terms>\n"
    if prev_context:
        user += f"<previous_context>\n{prev_context}\n</previous_context>\n"
    user += f"<segments>\n{seg_xml}\n</segments>"
    return user


_COLOR_ONLINE_RE = re.compile(r"\s*\(\s*(?:colou?r online|컬러 온라인판?|온라인(?:판)? 컬러(?:판)?)\s*\)", re.I)


def drop_color_online(ko: str) -> str:
    """캡션의 '(Color online)' 표시(인쇄판에서만 뜻이 있다)는 번역문에서 뺀다(2026-11-15 사용자 요청). 지시문에도 적었지만 모델이 옮겨 적은 것까지"""
    return _COLOR_ONLINE_RE.sub("", ko).strip()


async def translate_batch(
    segs: list[dict], prev_context: str, title: str, system_text: str, settings: dict, terms: Optional[dict] = None
) -> tuple[dict[str, str], dict]:
    if engine_of(settings) != "api":
        return await _cc_translate_batch(segs, prev_context, title, system_text, settings, terms)
    user = translate_user_text(segs, prev_context, title, terms)
    src_len = sum(len(s["text"]) for s in segs)
    params = _params(
        settings,
        "translate",
        max_tokens=min(32000, 6000 + src_len * 2),
        system=[{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        schema=prompts.TRANSLATE_SCHEMA,
    )
    cl = get_client()
    try:
        resp = await cl.messages.create(**params)
    except Exception as exc:
        raise friendly_error(exc, params["model"])
    usage = usage_dict(resp.usage, params["model"], settings)
    if resp.stop_reason == "refusal":
        raise AIError(_msg("translate.refused"))
    if resp.stop_reason == "max_tokens":
        raise BatchTooLong()
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(text)
    except Exception:
        raise AIError(_msg("translate.bad_json"))
    wanted = {s["id"] for s in segs}
    out = {}
    for it in data.get("items", []):
        sid = str(it.get("id", "")).strip()
        ko = str(it.get("ko", "")).strip()
        if sid in wanted and ko:
            out[sid] = ko
    return out, usage


def make_batches(segs: list[dict], max_chars: int) -> list[list[dict]]:
    batches: list[list[dict]] = []
    cur: list[dict] = []
    size = 0
    for s in segs:
        n = len(s["text"])
        new_section = s["kind"] == "heading" and size > max_chars * 0.5
        if cur and (size + n > max_chars or len(cur) >= 24 or new_section):
            batches.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += n
    if cur:
        batches.append(cur)
    return batches


_CJK_RE = re.compile("[\u3040-\u30ff\u4e00-\u9fff]")


def stray_cjk(seg: dict, ko: str) -> bool:
    """한국어 번역에 원문에 없는 한자·가나가 섞였는가(모델이 가끔 '규則', '固有진동수'처럼 쓴다)"""
    return bool(_CJK_RE.search(ko or "")) and not _CJK_RE.search(seg.get("text") or "")


_NOTE_RE = re.compile(r"\(\s*(?:원문|역자\s?주|역주|옮긴이)")
_EN_RUN_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*(?:,? [A-Za-z][A-Za-z'’\-]*){3,}")
_EN_FUNC = {"the", "of", "by", "is", "are", "and", "to", "in", "for", "with", "on", "that", "this", "we", "as", "be", "was", "were", "from", "at", "an", "a"}


def left_english(seg: dict, ko: str) -> bool:
    """원문의 영어 구절(기능어가 든 네 낱말 이상)이 번역에 그대로 남았는가('출처' 문장만 'Source: Created by the authors.'로 둔 캡션).
    괄호 안에 덧붙인 원어와 따옴표 안의 제목, 수식은 보지 않는다."""
    plain = re.sub(r"<m>.*?</m>|<[^>]+>|\([^()]*\)|[“\"][^”\"]*[”\"]", " ", ko or "", flags=re.S)
    src = " ".join(re.sub(r"<[^>]+>", "", seg.get("text") or "").split())
    return any(_EN_FUNC & set(re.findall(r"[a-z]+", m.group(0).lower())) and m.group(0) in src for m in _EN_RUN_RE.finditer(" ".join(plain.split())))


# 번역 대신 들어간 AI 메모·정정('(번역 생략)', 'Hmm, let me restate …', '아래가 올바른 s190 번역입니다', '(이 줄은 무시하십시오 …)'):
# 원문에 없는 문단 번호('s123')나 묶음 번역을 두고 하는 말
_MEMO_RE = re.compile(
    r"\bs\d{1,4}\b|\b(?:wait|hmm|let me|i need to)\b|번역(?:은|을|이)?\s*(?:생략|누락)|(?:위|아래|다음)(?:의)?\s*번역"
    r"|이하 수정|정정합니다|검토 필요|무시하십시오|이어서 번역|별도로 번역|번역되어야",
    re.I,
)


def rejected(seg: dict, ko: str, lang: str = "ko") -> bool:
    """저장하면 안 되는 번역인가(묶음 번역에서 모델이 항목을 밀려 적거나 메모를 남긴 것: 교재를 haiku로 번역할 때 나왔다).
    - 번역 대신 메모: 원문에 없는 문단 번호·'세그먼트'·'Wait'·'(번역 생략)' 같은 말, 괄호·대괄호로만 된 번역, 원문이 300자 넘는데 0.2배보다 짧은 번역
    - 제목 번역에 다음 문단이 들어감: 제목 번역이 원문보다 2.5배 넘게 길다"""
    src = " ".join(re.sub(r"<[^>]+>", "", seg.get("text") or "").split())
    ko_plain = " ".join(re.sub(r"<[^>]+>", "", ko or "").split())
    if not ko_plain:
        return False
    m = _MEMO_RE.search(ko_plain)
    if m and m.group(0).lower() not in src.lower():
        return True
    # (괄호 하나로 통째 감싼 번역: '(3) 품질 … (예: …)'처럼 앞 괄호가 중간에 닫히는 목록 항목은 아니다)
    wrapped = lambda t: bool(re.fullmatch(r"\((?:[^()]|\([^()]*\))*\)|\[(?:[^\[\]]|\[[^\[\]]*\])*\]", t))  # noqa: E731
    if wrapped(ko_plain) and not wrapped(src):
        return True
    if len(src) > 300 and len(ko_plain) < 0.2 * len(src):
        return True
    if seg.get("kind") not in ("heading", "title"):
        return False
    # 번호 붙은 제목의 번역에 그 번호가 없음('1.4 Choosing Numerical Methods' → '표 1.1 진동음향 해석 방법들의 …')
    num = re.match(r"(\d+(?:\.\d+)+)\b", src)
    if num and not re.search(r"(?<![\d.])" + re.escape(num.group(1)) + r"(?![\d.]*\d)", ko_plain):
        return True
    # (한국어가 아닌 출력은 원문(한국어 등)보다 글자가 훨씬 길다)
    return len(ko_plain) > (2.5 if lang == "ko" else 4) * len(src) + 10


_SIG_RE = re.compile(r"\d+(?:\.\d+)*|[A-Za-z]{3,}")


def _sig(text: str) -> set:
    """번역이 어느 원문의 것인지 가늠하는 표시: 숫자('15.2', '3')와 세 글자 넘는 라틴 낱말(소문자로)"""
    return {t.lower() for t in _SIG_RE.findall(re.sub(r"<[^>]+>", " ", text or ""))}


def misplaced(segs: list, kos: dict) -> set:
    """번역이 다른 문단 것으로 밀린 문단(segs는 읽는 차례, kos: 문단 ID → 번역). 번역의 숫자·라틴 낱말이 셋 넘고, 앞뒤 두 문단 안의
    이웃 원문과 맞는 비율이 자기 원문과 맞는 비율보다 0.34 넘게 높고 0.5 이상이며, 자기 원문에 없는 그 이웃의 숫자(그림·식 번호 등)가
    번역에 있을 때(Figure 15.1 캡션에 '그림 15.2 …'가 든 것). 제대로 된 번역은 숫자가 다 자기 원문에 있어 걸리지 않는다
    (약어를 풀어 쓴 'CB' → 'Craig–Bampton'처럼 이웃의 낱말만 맞는 것도 아니다)"""
    # (번역에 숫자·라틴 낱말이 한두 개뿐이면: 자기 원문과는 하나도 안 맞고 이웃과는 다 맞으며, 맞는 것이 점 붙은·두 자리 넘는 숫자이거나 둘 넘고,
    #  번역 길이도 이웃 원문 쪽이 이 논문의 보통 길이 비율에 더 가까울 때)
    import math

    out = set()
    sigs = [_sig(s.get("text") or "") for s in segs]
    plain = lambda t: len(" ".join(re.sub(r"<[^>]+>", " ", t or "").split()))  # noqa: E731
    ratios = sorted(plain(kos[s["id"]]) / plain(s.get("text")) for s in segs if kos.get(s["id"]) and plain(s.get("text")) >= 40)
    rmed = ratios[len(ratios) // 2] if ratios else 0.6
    off = lambda ko, src: abs(math.log(max(plain(ko), 1) / max(plain(src), 1) / rmed))  # noqa: E731
    for i, s in enumerate(segs):
        ko = kos.get(s["id"])
        t = _sig(ko) if ko else set()
        if not t:
            continue
        own = len(t & sigs[i]) / len(t)
        # 이웃 하나, 또는 붙은 이웃 둘을 합친 것(제목과 그 아래 문단이 한 번역으로 밀려 든 것: '1.3.5 향후 발전 방향\n\n계속 개발되고 …')
        #  여러 칸 밀리기도 해서 붙은 둘은 네 문단 안까지 보되, 자기 원문에 없는 점 붙은 번호('1.3.5')가 맞을 때만
        near_sets = [(j, sigs[j], False) for j in range(max(0, i - 2), min(len(segs), i + 3)) if j != i]
        if len(t) >= 5:
            near_sets += [(j, sigs[j] | sigs[j + 1], True) for j in range(max(0, i - 4), min(len(segs), i + 5) - 1) if i not in (j, j + 1)]
        for j, sig_j, pair in near_sets:
            hit = t & sig_j
            near = len(hit) / len(t)
            if pair:
                bad = near >= 0.5 and near > own + 0.34 and any(x[0].isdigit() and "." in x for x in hit - sigs[i])
            elif len(t) >= 3:
                bad = near >= 0.5 and near > own + 0.34 and any(x[0].isdigit() for x in hit - sigs[i])
            else:
                # (점 붙은 번호 '15.2'가 이웃 것이면 그것만으로, 아니면 둘 넘게 맞고 길이도 이웃 쪽이 맞을 때)
                bad = own == 0 and near == 1 and (
                    any("." in x for x in hit) or ((len(hit) >= 2 or any(len(x) >= 2 and x.isdigit() for x in hit)) and off(ko, segs[j].get("text")) + 0.4 < off(ko, s.get("text")))
                )
            if bad:
                out.add(s["id"])
                break
    return out


def flawed(seg: dict, ko: str, lang: str = "ko") -> bool:
    """다시 번역해야 할 흠이 있는 번역인가: 한자가 섞였거나, 입력의 꼬리표(</seg>)가 따라 들어갔거나, 번역자 주석('(원문 수식 … 그대로)')을
    달았거나, 한글 낱말 한가운데에 영문자가 끼어든 것('높Know하기'), 저장하면 안 되는 번역(rejected).
    lang: 번역 언어. 한국어 전용 점검(한글·원문 그대로·영어 제목)은 ko일 때만, 한자·가나 점검은 ja·zh가 아닐 때만"""
    ko = ko or ""
    if (lang not in ("ja", "zh") and stray_cjk(seg, ko)) or re.search(r"</?seg\b", ko) or _NOTE_RE.search(re.sub(r"<m>.*?</m>", "□", ko, flags=re.S)):
        return True
    if rejected(seg, ko, lang):
        return True
    # 키릴 문자('формулation'), LaTeX 표기('A^{-1}', 'w_{□}'), 원문을 화살표로 되풀이('Figure 2.8 Typical … → Figure 2.8 전형적인 …')
    src_raw = seg.get("text") or ""
    if (re.search(r"[Ѐ-ӿ]", ko) and not re.search(r"[Ѐ-ӿ]", src_raw)) or (re.search(r"[_^]\{", ko) and not re.search(r"[_^]\{", src_raw)):
        return True
    if "→" in ko and "→" not in src_raw and re.search(r"(?:[A-Za-z]{2,}\W+){3,}[A-Za-z]*\W*→", re.sub(r"<m>.*?</m>", " ", ko, flags=re.S)):
        return True
    # 수식 꼬리표가 깨짐: 열고 닫는 수가 다르거나 빈 수식(한글이 수식 그림 자리로 들어가거나 수식이 글자로 새어 나온다)
    if ko.count("<m>") != ko.count("</m>") or re.search(r"<m>\s*</m>", ko):
        return True
    # 원문의 □(글자 정보 없는 기호)가 번역에서 빠짐: 화면은 수식 밖 □ 수가 같을 때만 원문 그림과 짝짓는다($…$로 풀어 쓴 번역은 뺌)
    if "□" in src_raw and "$" not in ko:
        out = lambda t: re.sub(r"<m>.*?</m>", " ", t, flags=re.S).count("□")
        if out(src_raw) != out(ko) or src_raw.count("□") > ko.count("□"):
            return True
        # □가 든 수식 조각을 바꿔 씀(괄호를 빼거나 앞 글자를 끌어넣음): 원문 조각과 짝지어지지 않아 화면에 □가 글자로 보인다
        key = lambda t: re.sub(r"\s+", "", unicodedata.normalize("NFKC", re.sub(r"\s+", "", t)))  # noqa: E731  (화면 mathimg.norm과 같게)
        srcm = {key(x) for x in re.findall(r"<m>(.*?)</m>", src_raw, flags=re.S)}
        if any("□" in x and key(x) not in srcm for x in re.findall(r"<m>(.*?)</m>", ko, flags=re.S)):
            return True
    if lang != "ko":
        return False
    # 대괄호 인용 안에 한글을 넣음('[20 참조]': 인용 링크가 안 된다)
    if re.search(r"\[\d+(?:\s*[,–-]\s*\d+)*\s*[가-힣]", ko):
        return True
    src = " ".join(re.sub(r"<[^>]+>", "", seg.get("text") or "").split())
    ko_plain = " ".join(re.sub(r"<[^>]+>", "", ko).split())
    # 캡션·본문 문단을 번역하지 않고 원문 그대로 둠('Fig. 1. Example 1: Sub structured clamped beam.'). 이름·약어 목록
    # ('BIW - Body In White', 'gPC - generalized polynomial chaos')과 짧은 이름표('Table 1')는 원문 그대로가 맞다
    if seg.get("kind") in ("caption", "text", "list", "abstract") and ko_plain == src:
        bare = re.sub(r"<m>.*?</m>", " ", seg.get("text") or "", flags=re.S)
        if len(re.findall(r"[A-Za-z]{2,}", bare)) > 4 and len(re.findall(r"\b[a-z][a-z'’\-]+\b", bare)) >= 3 and (seg.get("kind") == "caption" or re.search(r"[.!?]$", src)):
            return True
    # 문단 첫머리 절 제목('2.3.1. Methodology for … uncertainties.')을 영어 그대로 둠(같은 논문의 다른 절 제목은 번역됨).
    # 기능어 없는 제목('3.2.1. Latin Hypercube sampling.')은 방법 이름이라 영어 그대로가 맞다(흠으로 보면 '남은 문단 번역' 때마다 다시 번역)
    m = RUNIN_HEAD_RE.match(src)
    if m and len(m.group(2).split()) >= 3 and m.group(2) in ko_plain and _EN_FUNC & set(m.group(2).lower().split()):
        return True
    # 한글 낱말이 영문자로 끊김: '높Know하기', '틸de'(틸드). 대문자 약어 앞('형TPA')은 보지 않는다
    return bool(re.search(r"[가-힣][A-Za-z]{2,}[가-힣]|[가-힣][a-z]{2,}(?![A-Za-z])", re.sub(r"<m>.*?</m>|<[^>]+>", " ", ko, flags=re.S)))


TERMS_MAX_CHARS = 150_000  # 용어를 고를 때 읽히는 본문 길이(긴 논문은 앞부분만: 용어는 대개 앞에서 다 나온다)
_TERM_LINE_RE = re.compile(r"^\s*(?:[-*•]\s*)?(.+?)\s*(?:=>|→|->)\s*(.+?)\s*$")


def parse_terms(text: str, lang: str = "ko") -> dict[str, str]:
    """'English term => 한국어' 줄들 → dict(영어 낱말이 든 줄만, 같은 용어는 처음 것).
    한국어가 아닌 출력은 원문이 한국어 등일 수 있어 왼쪽에 아무 글자 둘이면 된다"""
    out: dict[str, str] = {}
    seen: set[str] = set()
    for line in (text or "").splitlines():
        m = _TERM_LINE_RE.match(line)
        if not m:
            continue
        en, ko = m.group(1).strip(" `\"'*"), m.group(2).strip(" `\"'*")
        if en and ko and len(en) <= 80 and len(ko) <= 80 and re.search(r"[A-Za-z]{2}" if lang == "ko" else r"[^\W\d_]{2}", en) and en.lower() not in seen:
            out[en] = ko
            seen.add(en.lower())
    return out


def terms_hash(terms: dict) -> str:
    """번역에 쓴 용어 목록의 표시(translations.glossary_hash 칸): 용어 목록 없이 한 번역은 빈 값"""
    return hashlib.sha1(json.dumps(terms, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] if terms else ""


async def ensure_terms(job, storage, paper: dict, structure: dict, settings: dict) -> dict[str, str]:
    """번역 용어를 맞추는 내부 용어 목록: 논문마다 처음 번역할 때 한 번 만들어 terms.json에 둔다(구독으로, 화면에는 안 보임).
    만들지 못하면 빈 목록으로 번역을 그대로 한다."""
    pid = paper["id"]
    lang = langs.output_lang(settings)
    terms = storage.paper_terms(pid, lang)
    if terms:
        return terms
    title = structure.get("title") or paper.get("title") or ""
    body = "\n\n".join(rich_to_llm(s["text"]) for s in structure.get("segments", []) if s.get("translatable"))[:TERMS_MAX_CHARS]
    # 틀린 용어 하나가 모든 문단에 퍼지므로 요약과 같은 큰 모델로(논문마다 한 번뿐이다)
    if engine_of(settings) != "api":
        model, effort = _cc_model(settings, "summary")
    else:
        from .config import ENGINE_DEFAULTS

        model, effort = ENGINE_DEFAULTS["claude_code"]["models"]["summary"], ENGINE_DEFAULTS["claude_code"]["effort"]["summary"]
    job.progress(0, 0, _msg("translate.terms"))
    user = f"<paper_title>{title}</paper_title>\n<paper>\n{body}\n</paper>"
    system = prompts.get("TERMS_SYSTEM", lang)
    try:
        exe = ensure_ready(settings) if config.DEMO else ensure_subscription(settings)  # 체험판은 Gemini, 아니면 늘 구독
        text, usage, _ = await _llm().run(exe, model, effort, system, user, tag=pid)
    except Exception as e:  # 용어 목록은 번역을 돕기만 한다: 실패해도 번역은 한다
        log.warning("terms failed: %s", e)
        return {}
    if usage:
        job.add_usage(usage)
        storage.log_usage(pid, "translate", model, usage, usage.get("costUsd", 0.0))
    terms = parse_terms(text, lang)
    if terms:
        storage.save_paper_terms(pid, terms, lang)
    return terms


async def run_translation(job, storage, paper: dict, structure: dict, settings: dict, force: bool = False, pages: Optional[list[int]] = None) -> dict:
    pid = paper["id"]
    settings = dict(settings, _pid=pid)  # Claude Code 프롬프트 파일에 논문 ID 표시용
    all_segs = structure.get("segments", [])
    segs = [s for s in all_segs if s.get("translatable")]
    if pages:
        ps = set(pages)
        segs = [s for s in segs if s["page"] in ps]
    lang = langs.output_lang(settings)
    existing = storage.get_translations(pid, lang)
    if force:
        todo = segs
    else:
        # 흠이 있는 번역(한자가 섞임, 꼬리표가 남음, 메모, 다른 문단 것으로 밀림)도 다시 번역한다
        shifted = misplaced([s for s in all_segs if s.get("translatable")], {k: v["ko"] for k, v in existing.items()})
        todo = [s for s in segs if not existing.get(s["id"]) or existing[s["id"]]["hash"] != src_hash(s) or flawed(s, existing[s["id"]]["ko"], lang) or s["id"] in shifted]
    if not todo:
        job.progress(len(segs), len(segs), _msg("translate.already"))
        return {"translated": 0, "failed": 0, "skipped": len(segs)}

    title = structure.get("title") or paper.get("title") or ""
    ensure_ready(settings)  # 키/로그인이 없으면 여기서 바로 안내
    system_text = translate_system(settings)
    terms = await ensure_terms(job, storage, paper, structure, settings)
    th = terms_hash(terms)

    order = {s["id"]: i for i, s in enumerate(all_segs)}
    translatable_order = [s for s in all_segs if s.get("translatable")]
    pos_in_tr = {s["id"]: i for i, s in enumerate(translatable_order)}

    def prev_ctx(batch):
        i = pos_in_tr.get(batch[0]["id"], 0)
        prev = translatable_order[max(0, i - 2) : i]
        return "\n\n".join(rich_to_llm(p["text"])[:1500] for p in prev)

    batches = make_batches(sorted(todo, key=lambda s: order[s["id"]]), settings["translation"]["batchChars"])
    total = len(todo)
    done = 0
    failed: list[str] = []
    model = settings["models"]["translate"]
    job.progress(0, total, _msg("translate.progress", done=0, total=total))

    async def do_batch(batch: list[dict], depth: int = 0):
        nonlocal done
        if job.cancelled:
            return
        try:
            res, u = await translate_batch(batch, prev_ctx(batch), title, system_text, settings, terms)
        except BatchTooLong:
            if len(batch) > 1 and depth < 3:
                mid = len(batch) // 2
                await do_batch(batch[:mid], depth + 1)
                await do_batch(batch[mid:], depth + 1)
                return
            res, u = {}, None
        except AIError as e:
            if e.fatal:
                raise
            log.warning("batch failed: %s", e)
            res, u = {}, None
        if u:
            job.add_usage(u)
            storage.log_usage(pid, "translate", model, u, u["costUsd"])
        missing = [s for s in batch if s["id"] not in res]
        if missing and depth == 0 and len(missing) < len(batch) and not job.cancelled:
            # 일부 누락 → 누락분만 한 번 더
            try:
                res2, u2 = await translate_batch(missing, prev_ctx(missing), title, system_text, settings, terms)
                res.update(res2)
                job.add_usage(u2)
                storage.log_usage(pid, "translate", model, u2, u2["costUsd"])
            except AIError as e:
                if e.fatal:
                    raise
        shifted = misplaced(batch, res)
        suspect = lambda s, ko: flawed(s, ko, lang) or (lang == "ko" and left_english(s, ko))  # noqa: E731
        odd = [s for s in batch if suspect(s, res.get(s["id"], "")) or s["id"] in shifted]
        if odd and depth == 0 and not job.cancelled:
            # 한자가 섞였거나 영어 구절·번역자 주석이 남은 문단만 한 번 더(깨끗하게 나온 것만 바꾼다)
            try:
                res2, u2 = await translate_batch(odd, prev_ctx(odd), title, system_text, settings, terms)
                res.update({s["id"]: res2[s["id"]] for s in odd if s["id"] in res2 and not suspect(s, res2[s["id"]])})
                job.add_usage(u2)
                storage.log_usage(pid, "translate", model, u2, u2["costUsd"])
            except AIError as e:
                if e.fatal:
                    raise
        # 다시 해도 메모이거나 다른 문단 것인 번역은 저장하지 않는다(빠진 문단으로 남아 '남은 문단 번역' 때 다시)
        shifted = misplaced(batch, res)
        for s in batch:
            if s["id"] in res and (rejected(s, res[s["id"]], lang) or s["id"] in shifted):
                del res[s["id"]]
        rows = [(s["id"], src_hash(s), drop_color_online(res[s["id"]]), model, th) for s in batch if s["id"] in res]
        if rows:
            storage.save_translations(pid, rows, lang)
        for s in batch:
            if s["id"] not in res:
                failed.append(s["id"])
        done += len(batch)
        job.progress(done, total, _msg("translate.progress", done=done, total=total))

    # 첫 묶음은 혼자 보내 프롬프트 캐시를 만든 다음, 나머지를 동시에 보낸다
    await do_batch(batches[0])
    sem = asyncio.Semaphore(settings["translation"]["concurrency"])

    async def guarded(b):
        async with sem:
            await do_batch(b)

    tasks = [asyncio.create_task(guarded(b)) for b in batches[1:]]
    try:
        if tasks:
            await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            t.cancel()
        raise
    msg = _msg("translate.done", n=total - len(failed))
    if failed:
        msg += _msg("translate.done_failed", n=len(failed))
    job.progress(total, total, msg)
    return {"translated": total - len(failed), "failed": len(failed), "skipped": len(segs) - total}


# ---------------------------------------------------------------------------
# 스트리밍(요약·질문) 공통: 텍스트 블록 + 인용 → 마크다운 + 인용 목록
# ---------------------------------------------------------------------------


class AnswerBuilder:
    def __init__(self, docsegs: list[dict]):
        self.docsegs = docsegs
        self.blocks: list[dict] = []  # {"text":..., "cites":[n...]}
        self.citations: list[dict] = []  # {"n", "seg", "page", "quote"}
        self._by_seg: dict[str, int] = {}

    def start_block(self):
        self.blocks.append({"text": "", "cites": []})

    def add_text(self, t: str):
        if not self.blocks:
            self.start_block()
        self.blocks[-1]["text"] += t

    def add_citation(self, c: Any) -> Optional[dict]:
        ctype = getattr(c, "type", None) or (c.get("type") if isinstance(c, dict) else None)
        if ctype != "content_block_location":
            return None
        start = getattr(c, "start_block_index", None)
        end = getattr(c, "end_block_index", None)
        quote = getattr(c, "cited_text", "") or ""
        if start is None:
            return None
        end = end if end and end > start else start + 1
        out = None
        for idx in range(start, min(end, start + 3)):
            if idx < 0 or idx >= len(self.docsegs):
                continue
            d = self.docsegs[idx]
            n = self._by_seg.get(d["seg"])
            if n is None:
                n = len(self.citations) + 1
                self._by_seg[d["seg"]] = n
                self.citations.append({"n": n, "seg": d["seg"], "page": d["page"], "quote": (quote or d["text"])[:600]})
            if not self.blocks:
                self.start_block()
            if n not in self.blocks[-1]["cites"]:
                self.blocks[-1]["cites"].append(n)
            out = self.citations[n - 1]
        return out

    def markdown(self) -> str:
        parts = []
        for b in self.blocks:
            t = b["text"]
            if b["cites"]:
                stripped = t.rstrip()
                tail = t[len(stripped) :]
                t = stripped + "".join(f"[[c:{n}]]" for n in b["cites"]) + tail
            parts.append(t)
        return "".join(parts)


def strip_cite_markers(md: str) -> str:
    return re.sub(r"\[\[c:\d+\]\]", "", md or "")


async def stream_message(params: dict, builder: AnswerBuilder, settings: dict) -> AsyncIterator[dict]:
    """Claude 스트리밍 → 화면용 이벤트. 마지막에 {'type':'_final', 'usage':..., 'stop':...}."""
    cl = get_client()
    model = params["model"]
    try:
        async with cl.messages.stream(**params) as stream:
            async for ev in stream:
                et = getattr(ev, "type", "")
                if et == "content_block_start":
                    cb = ev.content_block
                    if cb.type == "thinking" or cb.type == "redacted_thinking":
                        yield {"type": "status", "status": "thinking"}
                    elif cb.type == "text":
                        builder.start_block()
                        yield {"type": "status", "status": "writing"}
                elif et == "text":
                    builder.add_text(ev.text)
                    yield {"type": "text", "text": ev.text, "block": len(builder.blocks) - 1}
                elif et == "citation":
                    c = builder.add_citation(ev.citation)
                    if c:
                        yield {"type": "cite", "citation": c, "block": len(builder.blocks) - 1}
            final = await stream.get_final_message()
    except AIError:
        raise
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise friendly_error(exc, model)
    usage = usage_dict(final.usage, model, settings)
    yield {"type": "_final", "usage": usage, "stop": final.stop_reason}


# ---------------------------------------------------------------------------
# 요약
# ---------------------------------------------------------------------------


async def run_summary(job, storage, paper: dict, structure: dict, settings: dict) -> dict:
    if engine_of(settings) != "api":
        return await _cc_run_summary(job, storage, paper, structure, settings)
    pid = paper["id"]
    docsegs = doc_segments(structure, include_refs=False)
    if not docsegs:
        raise AIError(_msg("summary.no_text"))
    title = structure.get("title") or paper.get("title") or ""
    lang = langs.output_lang(settings)
    params = _params(
        settings,
        "summary",
        max_tokens=24000,
        system=prompts.get("SUMMARY_SYSTEM", lang),
        messages=[
            {
                "role": "user",
                "content": [
                    document_block(title, docsegs, ttl="5m"),
                    {"type": "text", "text": _tag(lang, "summarize")},
                ],
            }
        ],
    )
    builder = AnswerBuilder(docsegs)
    job.progress(0, 1, _msg("summary.reading"))
    usage = None
    stop = None
    chars = 0
    async for ev in stream_message(params, builder, settings):
        if ev["type"] == "status" and ev["status"] == "thinking":
            job.message = _msg("summary.thinking")
        elif ev["type"] in ("text", "cite"):
            chars += len(ev.get("text", ""))
            job.message = _msg("summary.writing_n", n=chars)
            job.partial = {"markdown": builder.markdown(), "citations": builder.citations}
        elif ev["type"] == "_final":
            usage, stop = ev["usage"], ev["stop"]
    if usage:
        job.add_usage(usage)
        storage.log_usage(pid, "summary", params["model"], usage, usage["costUsd"])
    content = {
        "markdown": builder.markdown(),
        "citations": builder.citations,
        "stopReason": stop,
        "promptVersion": prompts.PROMPT_VERSION,
        "usage": usage,
    }
    if stop == "max_tokens":
        content["markdown"] += "\n\n> " + _msg("summary.truncated")
    storage.save_summary(pid, params["model"], content, lang)
    job.partial = None
    job.progress(1, 1, _msg("summary.done"))
    return {"ok": True}


# ---------------------------------------------------------------------------
# 선택 영역 질문
# ---------------------------------------------------------------------------


def selection_context(structure: dict, seg_ids: list[str], radius: int = 1, tex: Optional[dict] = None) -> tuple[str, list[str], str]:
    """선택된 세그먼트와 앞뒤 문단, 소속 절 제목을 모은다. tex: 문단별 □ 수식 풀이(tex_by_segment)"""
    segs = structure.get("segments", [])
    idx = {s["id"]: i for i, s in enumerate(segs)}
    picked = sorted({idx[s] for s in seg_ids if s in idx})
    if not picked:
        return "", [], ""
    lo = max(0, picked[0] - radius)
    hi = min(len(segs), picked[-1] + radius + 1)
    ctx_ids, parts = [], []
    for s in segs[lo:hi]:
        if s["kind"] in ("figure",):
            continue
        ctx_ids.append(s["id"])
        parts.append(f"[{s['kind']} p.{s['page']}] {rich_to_llm(s['text'], (tex or {}).get(s['id']))[:3000]}")
    heading = ""
    for s in reversed(segs[: picked[0] + 1]):
        if s["kind"] == "heading":
            heading = s["plain"].strip()
            break
    return "\n\n".join(parts), ctx_ids, heading


_OCR_LINE_RE = re.compile(r"^\s*(\d+)\s*[\t:.)]\s*(.+?)\s*$")


def _parse_ocr_lines(text: str, n: int) -> list[str]:
    out = [""] * n
    for line in (text or "").splitlines():
        m = _OCR_LINE_RE.match(line)
        if not m:
            continue
        k = int(m.group(1)) - 1
        tex = m.group(2).strip().strip("`").strip()
        if tex.startswith("$") and tex.endswith("$"):
            tex = tex.strip("$").strip()
        if 0 <= k < n and tex and tex != "?" and len(tex) <= 400:
            out[k] = tex
    return out


async def recognize_math_latex(images_png: list[bytes], hints: list[str], settings: dict, pid: str = "") -> tuple[list[str], Optional[dict], str]:
    """원문에서 잘라 낸 수식 그림들을 LaTeX로 읽는다. (그림마다 LaTeX(못 읽으면 ''), 사용량, 모델)"""
    n = len(images_png)
    if not n:
        return [], None, ""
    b64s = [base64.b64encode(b).decode("ascii") for b in images_png]
    user = (
        f"수식 그림 {n}개가 순서대로 붙어 있습니다. 그림마다 LaTeX 한 줄씩 적어 주세요.\n"
        "PDF에서 뽑은 글자(참고용, □는 글자 정보가 없는 기호):\n" + "\n".join(f"{i + 1}. {h}" for i, h in enumerate(hints))
    )
    if engine_of(settings) != "api":
        exe = ensure_ready(settings)
        model, _effort = _cc_model(settings, "qa")
        try:
            text, usage, used = await _llm().run(exe, model, "low", prompts.MATH_OCR_SYSTEM, user, b64s, timeout=240, tag=pid)
        except Exception as e:
            raise _cc_err(e)
        return _parse_ocr_lines(text, n), usage, used or model
    content: list = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b}} for b in b64s]
    content.append({"type": "text", "text": user})
    model = settings["models"]["qa"]
    params = {"model": model, "max_tokens": 2000, "system": prompts.MATH_OCR_SYSTEM, "messages": [{"role": "user", "content": content}]}
    try:
        resp = await get_client().messages.create(**params)
    except Exception as exc:
        raise friendly_error(exc, model)
    usage = usage_dict(resp.usage, model, settings)
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    return _parse_ocr_lines(text, n), usage, model


def cache_key(*parts: Any) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _lang_key(lang: str) -> tuple:
    """캐시 열쇠에 더할 언어: 한국어는 아무것도 더하지 않는다(예전 캐시를 그대로 쓰게)"""
    return () if lang == "ko" else ("lang", lang)


# AI에게 보내는 꼬리표. 한국어는 예전 글 그대로(캐시·답이 같게), 다른 언어는 영어로
_TAGS = {
    "ko": {
        "section": "[현재 절]", "selected": "[선택한 원문 (p.{page})]", "image": "[첨부 이미지] 논문 {page}쪽에서 사용자가 지정한 영역입니다.",
        "context": "[주변 문맥]", "request": "[요청]", "question": "[질문]", "quoted": "[인용한 앞 답변 부분]", "quoted_from": " (앞 질문 '{asked}'에 대한 답에서)",
        "terms": "[용어]", "ctx_no_tr": "[주변 문맥 — 번역하지 말 것]", "to_translate": "[번역할 선택 부분]", "use_latex": "번역문에서는 □ 대신 이 LaTeX($…$)를 쓰세요.",
        "history": "[이전 대화 — 참고용]", "user": "사용자", "assistant": "어시스턴트", "about_sel": "(선택한 부분 '{sel}'에 대해 {action})",
        "quoting": "(앞 답변 중 '{quoted}' 부분을 인용)", "no_answer": "(답변 없음)",
        "summarize": "이 논문을 지시한 형식에 따라 한국어로 요약해 주세요.",
        "translate_all": "위 세그먼트를 지시한 형식(<<<ID>>> 다음 줄에 번역)으로 빠짐없이 번역하세요.",
    },
    "en": {
        "section": "[Current section]", "selected": "[Selected text (p.{page})]", "image": "[Attached image] A region the user marked on page {page} of the paper.",
        "context": "[Surrounding context]", "request": "[Request]", "question": "[Question]", "quoted": "[Quoted part of an earlier answer]",
        "quoted_from": " (from the answer to the earlier question '{asked}')",
        "terms": "[Terms]", "ctx_no_tr": "[Surrounding context — do not translate]", "to_translate": "[Selected passage to translate]",
        "use_latex": "In the translation, write this LaTeX ($…$) instead of □.",
        "history": "[Earlier conversation — for reference]", "user": "User", "assistant": "Assistant", "about_sel": "({action} about the selected part '{sel}')",
        "quoting": "(quoting '{quoted}' from an earlier answer)", "no_answer": "(no answer)",
        "summarize": "Summarize this paper in English following the specified format.",
        "translate_all": "Translate every segment above in the specified format (<<<ID>>>, then the translation on the next line).",
    },
}


def _tag(lang: str, key: str, **kw) -> str:
    t = (_TAGS.get(lang) or _TAGS["en"])[key]
    return t.format(**kw) if kw else t


def answer_quote_block(req: dict, lang: str = "ko") -> str:
    """AI 답에서 고른 글을 인용해 다시 물을 때(server가 다듬은 req["answerQuote"]): 그 글과, 알면 어떤 질문의 답이었는지"""
    aq = req.get("answerQuote") or {}
    if not aq.get("text"):
        return ""
    head = _tag(lang, "quoted") + (_tag(lang, "quoted_from", asked=aq["asked"]) if aq.get("asked") else "")
    return f"{head}\n\"\"\"\n{aq['text']}\n\"\"\""


def build_user_turn(action: str, req: dict, ctx_text: str, heading: str, image_b64: Optional[str], lang: str = "ko") -> tuple[list, str]:
    """(API content 블록, 기록용 텍스트)"""
    sel = (req.get("selection") or {}).get("text", "").strip()
    page = (req.get("selection") or {}).get("page") or (req.get("region") or {}).get("page")
    q = (req.get("question") or "").strip()
    lines = []
    if heading:
        lines.append(f"{_tag(lang, 'section')} {heading}")
    if sel:
        lines.append(f"{_tag(lang, 'selected', page=page)}\n\"\"\"\n{sel[:6000]}\n\"\"\"")
    note = math_tex_note(req, lang)
    if note:
        lines.append(note)
    if image_b64:
        lines.append(_tag(lang, "image", page=page))
    if ctx_text:
        lines.append(f"{_tag(lang, 'context')}\n{ctx_text}")
    aq = answer_quote_block(req, lang)
    if aq:
        lines.append(aq)
    if action == "explain":
        lines.append(f"{_tag(lang, 'request')} {prompts.get('EXPLAIN_INSTRUCTION', lang)}")
    elif action == "region":
        lines.append(f"{_tag(lang, 'request')} {q or prompts.get('REGION_DEFAULT_INSTRUCTION', lang)}")
    else:
        lines.append(f"{_tag(lang, 'question')} {q}")
    text = "\n\n".join(lines)
    content: list = []
    if image_b64:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image_b64}})
    content.append({"type": "text", "text": text})
    return content, text


async def stream_ask(
    storage,
    paper: dict,
    structure: dict,
    settings: dict,
    req: dict,
    image_png: Optional[bytes] = None,
) -> AsyncIterator[dict]:
    """선택 영역 '쉽게 설명' / '질문하기' / 영역 질문 / 이어지는 대화."""
    if engine_of(settings) != "api":
        async for ev in _cc_stream_ask(storage, paper, structure, settings, req, image_png):
            yield ev
        return
    action = req.get("action") or "ask"
    pid = paper["id"]
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=tex_by_segment(req))
    image_b64 = base64.b64encode(image_png).decode("ascii") if image_png else None
    lang = langs.output_lang(settings)
    content, llm_text = build_user_turn(action, req, ctx_text, heading, image_b64, lang)

    docsegs = doc_segments(structure, include_refs=True)
    title = structure.get("title") or paper.get("title") or ""
    model = settings["models"]["qa"]

    ck = None
    if action in ("explain", "region") and not req.get("noCache"):
        region = req.get("region") or {}
        ck = cache_key(
            "qa", action, model, settings["effort"].get("qa"), prompts.PROMPT_VERSION, pid,
            (req.get("selection") or {}).get("text", ""), ctx_ids, region.get("page"), region.get("bbox"), req.get("question") or "",
            req.get("mathTex") or [], *_lang_key(lang),
        )
        cached = storage.cache_get(ck)
        if cached:
            yield {"type": "cached"}
            yield {"type": "text", "text": strip_cite_markers(cached["markdown"]), "block": 0}
            yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": cached["citations"], "llmText": llm_text}
            return

    # 대화 기록(최근 6번 주고받음. 질문 카드에서 이어 물으면 그 카드의 질문들만)
    history = []
    if req.get("withHistory", True):
        only = _history_ids(req)
        msgs = storage.get_messages(pid, limit=500 if only is not None else 24)
        pairs = []
        pending_user = None
        for m in msgs:
            if m["action"] == "translate":
                continue
            if m["role"] == "user":
                pending_user = m if only is None or m["id"] in only else None
            elif m["role"] == "assistant" and pending_user is not None:
                pairs.append((pending_user, m))
                pending_user = None
        for u_msg, a_msg in pairs[-6:]:
            u_text = u_msg["payload"].get("llmText") or u_msg["content"]
            a_text = strip_cite_markers(a_msg["content"]) or _tag(lang, "no_answer")
            history.append({"role": "user", "content": u_text})
            history.append({"role": "assistant", "content": a_text})

    messages: list = []
    if docsegs:
        messages.append(
            {
                "role": "user",
                "content": [
                    document_block(title, docsegs, ttl="1h"),
                    {"type": "text", "text": "위 문서는 내가 지금 읽고 있는 논문 전체입니다. 이어지는 질문에 답할 때 근거로 사용해 주세요."},
                ],
            }
        )
        messages.append({"role": "assistant", "content": "네, 논문 전체를 확인했습니다. 질문해 주세요."})
    messages.extend(history)
    messages.append({"role": "user", "content": content})

    params = _params(settings, "qa", max_tokens=12000, system=prompts.get("QA_SYSTEM", lang), messages=messages)
    builder = AnswerBuilder(docsegs)
    final = None
    async for ev in stream_message(params, builder, settings):
        if ev["type"] == "_final":
            final = ev
            break
        yield ev
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "qa", model, usage, usage["costUsd"])
    md = builder.markdown()
    if final and final.get("stop") == "max_tokens":
        md += "\n\n> " + _msg("ask.truncated")
    if ck and md.strip():
        storage.cache_put(ck, pid, {"markdown": md, "citations": builder.citations})
    yield {"type": "_final", "usage": usage, "stop": final.get("stop") if final else None, "markdown": md, "citations": builder.citations, "llmText": llm_text}


def _seltr_user(req: dict, sel: str, heading: str, ctx_text: str, terms: Optional[dict] = None, lang: str = "ko") -> str:
    """선택 부분 번역에 보내는 글. 두 연결 방식이 같은 글을 보낸다. terms: 논문의 내부 용어 목록(문단 번역과 같은 말을 쓰게, 선택한 글에 나오는 것만)"""
    user = ""
    if heading:
        user += f"{_tag(lang, 'section')} {heading}\n\n"
    used = terms_for([{"text": sel}], terms)
    if used:
        user += _tag(lang, "terms") + "\n" + "\n".join(f"{en} => {ko}" for en, ko in used.items()) + "\n\n"
    if ctx_text:
        user += f"{_tag(lang, 'ctx_no_tr')}\n{ctx_text}\n\n"
    user += f"{_tag(lang, 'to_translate')}\n{sel[:6000]}"
    note = math_tex_note(req, lang)
    if note:
        user += "\n\n" + note + "\n" + _tag(lang, "use_latex")
    return user


async def stream_selection_translate(storage, paper: dict, structure: dict, settings: dict, req: dict) -> AsyncIterator[dict]:
    if engine_of(settings) != "api":
        async for ev in _cc_stream_selection_translate(storage, paper, structure, settings, req):
            yield ev
        return
    pid = paper["id"]
    sel = (req.get("selection") or {}).get("text", "").strip()
    if not sel:
        raise AIError(_msg("ask.select_to_translate"))
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=tex_by_segment(req))
    model = settings["models"]["translate"]
    lang = langs.output_lang(settings)
    terms = storage.paper_terms(pid, lang)
    ck = cache_key("seltr", model, settings["effort"].get("translate"), prompts.PROMPT_VERSION, pid, sel, ctx_ids, req.get("mathTex") or [], terms_hash(terms), *_lang_key(lang))
    cached = storage.cache_get(ck)
    if cached:
        yield {"type": "cached"}
        yield {"type": "text", "text": cached["markdown"], "block": 0}
        yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": [], "llmText": sel}
        return
    system, user = prompts.get("SELECTION_TRANSLATE_SYSTEM", lang), _seltr_user(req, sel, heading, ctx_text, terms, lang)
    params = _params(settings, "translate", max_tokens=6000, system=system, messages=[{"role": "user", "content": user}])
    builder = AnswerBuilder([])
    final = None
    async for ev in stream_message(params, builder, settings):
        if ev["type"] == "_final":
            final = ev
            break
        yield ev
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "translate", model, usage, usage["costUsd"])
    md = builder.markdown()
    if md.strip():
        storage.cache_put(ck, pid, {"markdown": md, "citations": []})
    yield {"type": "_final", "usage": usage, "stop": final.get("stop") if final else None, "markdown": md, "citations": [], "llmText": sel}


# ===========================================================================
# Claude 구독(Claude Code) 엔진 구현
# ===========================================================================

# 근거 하나: 's12' 또는 요약의 's12:"그 문장에서 옮긴 짧은 글"'
_SEG_ITEM = r's\d+(?:\s*[:：]\s*["“”][^"“”\]\n]*["“”])?'
_ITEM_RE = re.compile(r'(s\d+)(?:\s*[:：]\s*["“”]([^"“”\]\n]*)["“”])?')
_MARK_RE = re.compile(r"\[\[\s*(" + _SEG_ITEM + r"(?:\s*[,，、;]\s*" + _SEG_ITEM + r")*)\s*\]\]")
_SINGLE_MARK_RE = re.compile(r"(?<!\[)\[\s*(s\d+(?:\s*,\s*s\d+)*)\s*\](?!\])")


def normalize_markers(text: str, valid: set) -> str:
    """[[s12,s15]]·[[s12:"…"]] 근거 표시에서 논문에 없는 번호는 지우고 형식을 통일한다(옮긴 글은 그대로 둔다)."""

    def rep(m):
        keep: list[tuple[str, str]] = []
        for i, q in _ITEM_RE.findall(m.group(1)):
            if i in valid and all(i != k for k, _ in keep):
                keep.append((i, q.strip()[:200]))
        return "[[" + ",".join(f'{i}:"{q}"' if q else i for i, q in keep[:4]) + "]]" if keep else ""

    text = _MARK_RE.sub(rep, text or "")
    text = _SINGLE_MARK_RE.sub(rep, text)
    return text


def strip_seg_markers(md: str) -> str:
    return _MARK_RE.sub("", strip_cite_markers(md or ""))


_KIND_TAG = {
    "caption": "[캡션] ",
    "footnote": "[각주] ",
    "authors": "[저자] ",
    "reference": "[참고문헌] ",
    "abstract": "",
    "list": "",
}


def paper_with_ids(structure: dict, include_refs: bool = True, max_chars: int = 700_000) -> tuple[str, set]:
    """논문 전체를 문단 번호([s12])가 붙은 텍스트로."""
    lines, ids = [], set()
    for s in structure.get("segments", []):
        kind = s["kind"]
        if kind == "figure" or (kind == "reference" and not include_refs):
            continue
        if kind == "table":
            t = "[표] " + (s.get("table_md") or s.get("plain") or "")
        elif kind == "formula":
            t = "[수식] " + rich_to_llm(s.get("text", ""))
        elif kind == "heading":
            t = "#" * max(1, min(4, s.get("level") or 1)) + " " + rich_to_llm(s.get("text", ""))
        elif kind == "title":
            t = "# " + rich_to_llm(s.get("text", ""))
        else:
            t = _KIND_TAG.get(kind, "") + rich_to_llm(s.get("text", ""))
        t = re.sub(r"\s+\n", "\n", t).strip()
        if len(t) < 2:
            continue
        lines.append(f"[{s['id']}] {t}")
        ids.add(s["id"])
    body = "\n".join(lines)
    if len(body) > max_chars:
        body = body[:max_chars] + "\n…(논문이 너무 길어 뒷부분은 생략됨)"
    title = (structure.get("title") or "").replace('"', "'")
    return f'<paper title="{title}">\n{body}\n</paper>', ids


def _cc_model(settings: dict, task: str) -> tuple[str, str]:
    return settings["models"].get(task) or "sonnet", (settings.get("effort") or {}).get(task) or ""


_TR_SPLIT_RE = re.compile(r"^\s*<<<\s*(s\d+)\s*>>>\s*$", re.M)


_SEG_TAG_RE = re.compile(r"</?seg\b[^>]*>")


def parse_delimited(text: str, wanted: set) -> dict[str, str]:
    text = re.sub(r"^```[a-zA-Z]*\s*$", "", text or "", flags=re.M)
    parts = _TR_SPLIT_RE.split(text)
    out: dict[str, str] = {}
    for i in range(1, len(parts) - 1, 2):
        # 모델이 입력의 꼬리표를 따라 적기도 한다('…번역.</seg>')
        sid, body = parts[i], _SEG_TAG_RE.sub("", parts[i + 1]).strip()
        if sid in wanted and body and sid not in out:
            out[sid] = body
    return out


async def _cc_translate_batch(segs: list[dict], prev_context: str, title: str, system_text: str, settings: dict, terms: Optional[dict] = None) -> tuple[dict[str, str], dict]:
    exe = ensure_ready(settings)
    model, effort = _cc_model(settings, "translate")
    user = translate_user_text(segs, prev_context, title, terms) + "\n\n" + _tag(langs.output_lang(settings), "translate_all")
    try:
        text, usage, _ = await _llm().run(exe, model, effort, system_text, user, tag=settings.get("_pid", ""))
    except Exception as e:
        raise _cc_err(e)
    return parse_delimited(text, {s["id"] for s in segs}), usage


async def _cc_run_summary(job, storage, paper: dict, structure: dict, settings: dict) -> dict:
    pid = paper["id"]
    exe = ensure_ready(settings)
    paper_text, ids = paper_with_ids(structure, include_refs=False)
    if not ids:
        raise AIError(_msg("summary.no_text"))
    model, effort = _cc_model(settings, "summary")
    lang = langs.output_lang(settings)
    system = prompts.get("SUMMARY_CC_SYSTEM", lang) + "\n\n" + prompts.SUMMARY_CITE_RULES + "\n\n" + paper_text
    job.progress(0, 1, _msg("summary.reading"))
    acc: list[str] = []
    final = None
    try:
        async for ev in _llm().stream(exe, model, effort, system, _tag(lang, "summarize"), tag=pid):
            if ev["type"] == "status":
                job.message = _msg("summary.thinking") if ev["status"] == "thinking" else (_msg("summary.retrying") if ev["status"] == "retry" else _msg("summary.writing"))
            elif ev["type"] == "text":
                acc.append(ev["text"])
                n = sum(len(x) for x in acc)
                job.message = _msg("summary.writing_n", n=n)
                job.partial = {"markdown": "".join(acc), "citations": []}
            elif ev["type"] == "_final":
                final = ev
    except Exception as e:
        raise _cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        job.add_usage(usage)
        storage.log_usage(pid, "summary", model, usage, usage.get("costUsd", 0.0))  # 구독은 늘 0
    md = normalize_markers((final or {}).get("text") or "".join(acc), ids)
    content = {"markdown": md, "citations": [], "stopReason": (final or {}).get("stop"), "promptVersion": prompts.PROMPT_VERSION, "usage": usage, "engine": engine_of(settings)}
    storage.save_summary(pid, (final or {}).get("model") or model, content, lang)
    job.partial = None
    job.progress(1, 1, _msg("summary.done"))
    return {"ok": True}


def _history_ids(req: dict) -> Optional[set]:
    """원문 위 질문 카드에서 이어 물을 때: 앞 대화로 넘길 질문(사용자 말) 번호들. 없으면 None(그 논문의 최근 대화)"""
    ids = req.get("historyIds")
    if not isinstance(ids, list):
        return None
    return {i for i in ids if isinstance(i, int)}


def _cc_history_text(storage, pid: str, max_pairs: int = 4, only: Optional[set] = None, lang: str = "ko") -> str:
    """앞 대화(참고용). only가 있으면 그 질문들과 그 답만(질문 카드의 대화), 없으면 그 논문의 최근 대화"""
    msgs = storage.get_messages(pid, limit=500 if only is not None else 24)
    pairs, pending = [], None
    for m in msgs:
        if m["action"] == "translate":
            continue
        if m["role"] == "user":
            pending = m if only is None or m["id"] in only else None
        elif m["role"] == "assistant" and pending is not None:
            if not m["payload"].get("error"):
                pairs.append((pending, m))
            pending = None
    if not pairs:
        return ""
    chunks = []
    for u, a in pairs[-max_pairs:]:
        q = (u["payload"].get("question") or "").strip()
        sel = ((u["payload"].get("selection") or {}).get("text") or "").strip()
        user, asst = _tag(lang, "user"), _tag(lang, "assistant")
        head = f"{user}: {q}" if q else f"{user}: " + _tag(lang, "about_sel", sel=sel[:200], action=u["action"])
        quoted = ((u["payload"].get("answerQuote") or {}).get("text") or "").strip()
        if quoted:
            head = f"{user}: " + _tag(lang, "quoting", quoted=quoted[:200]) + f" {q}"
        ans = strip_seg_markers(a["content"])[:1500]
        chunks.append(f"{head}\n{asst}: {ans}")
    return _tag(lang, "history") + "\n" + "\n\n".join(chunks)


async def _cc_stream_ask(storage, paper: dict, structure: dict, settings: dict, req: dict, image_png: Optional[bytes]) -> AsyncIterator[dict]:
    action = req.get("action") or "ask"
    pid = paper["id"]
    exe = ensure_ready(settings)
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=tex_by_segment(req))
    image_b64 = base64.b64encode(image_png).decode("ascii") if image_png else None
    lang = langs.output_lang(settings)
    _content, llm_text = build_user_turn(action, req, ctx_text, heading, image_b64, lang)
    model, effort = _cc_model(settings, "qa")

    ck = None
    if action in ("explain", "region") and not req.get("noCache"):
        region = req.get("region") or {}
        ck = cache_key(
            "cc-qa", action, model, effort, prompts.PROMPT_VERSION, pid,
            (req.get("selection") or {}).get("text", ""), ctx_ids, region.get("page"), region.get("bbox"), req.get("question") or "",
            req.get("mathTex") or [], *_lang_key(lang),
        )
        cached = storage.cache_get(ck)
        if cached:
            yield {"type": "cached"}
            yield {"type": "text", "text": cached["markdown"], "block": 0}
            yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": [], "llmText": llm_text}
            return

    paper_text, ids = paper_with_ids(structure, include_refs=True)
    system = prompts.get("QA_CC_SYSTEM", lang) + "\n\n" + prompts.CITE_RULES + "\n\n" + paper_text
    history = _cc_history_text(storage, pid, only=_history_ids(req), lang=lang) if req.get("withHistory", True) else ""
    user_text = (history + "\n\n" if history else "") + llm_text
    final = None
    try:
        async for ev in _llm().stream(exe, model, effort, system, user_text, [image_b64] if image_b64 else None, tag=pid):
            if ev["type"] == "_final":
                final = ev
                break
            if ev["type"] == "text":
                yield {"type": "text", "text": ev["text"], "block": 0}
            elif ev["type"] in ("status", "notice"):
                yield ev
    except Exception as e:
        raise _cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "qa", model, usage, usage.get("costUsd", 0.0))
    md = normalize_markers((final or {}).get("text") or "", ids)
    if ck and md.strip():
        storage.cache_put(ck, pid, {"markdown": md, "citations": []})
    yield {"type": "_final", "usage": usage, "stop": (final or {}).get("stop"), "markdown": md, "citations": [], "llmText": llm_text, "model": (final or {}).get("model")}


async def _cc_stream_selection_translate(storage, paper: dict, structure: dict, settings: dict, req: dict) -> AsyncIterator[dict]:
    pid = paper["id"]
    sel = (req.get("selection") or {}).get("text", "").strip()
    if not sel:
        raise AIError(_msg("ask.select_to_translate"))
    exe = ensure_ready(settings)
    seg_ids = list((req.get("selection") or {}).get("segIds") or [])
    ctx_text, ctx_ids, heading = selection_context(structure, seg_ids, tex=tex_by_segment(req))
    model, effort = _cc_model(settings, "translate")
    lang = langs.output_lang(settings)
    terms = storage.paper_terms(pid, lang)
    ck = cache_key("cc-seltr", model, effort, prompts.PROMPT_VERSION, pid, sel, ctx_ids, req.get("mathTex") or [], terms_hash(terms), *_lang_key(lang))
    cached = storage.cache_get(ck)
    if cached:
        yield {"type": "cached"}
        yield {"type": "text", "text": cached["markdown"], "block": 0}
        yield {"type": "_final", "usage": None, "stop": "cached", "markdown": cached["markdown"], "citations": [], "llmText": sel}
        return
    system, user = prompts.get("SELECTION_TRANSLATE_SYSTEM", lang), _seltr_user(req, sel, heading, ctx_text, terms, lang)
    final = None
    try:
        async for ev in _llm().stream(exe, model, effort, system, user, tag=pid):
            if ev["type"] == "_final":
                final = ev
                break
            if ev["type"] == "text":
                yield {"type": "text", "text": ev["text"], "block": 0}
            elif ev["type"] in ("status", "notice"):
                yield ev
    except Exception as e:
        raise _cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage(pid, "translate", model, usage, usage.get("costUsd", 0.0))
    md = ((final or {}).get("text") or "").strip()
    if md:
        storage.cache_put(ck, pid, {"markdown": md, "citations": []})
    yield {"type": "_final", "usage": usage, "stop": (final or {}).get("stop"), "markdown": md, "citations": [], "llmText": sel, "model": (final or {}).get("model")}


# ---------------------------------------------------------------------------
# 여러 논문 대화(서재의 '여러 논문 대화' 탭). 늘 Claude 구독(Claude Code)으로 부른다
# ---------------------------------------------------------------------------

_MULTI_MARK_RE = re.compile(r"\[\[\s*((?:P\s*\d+\s*:\s*)?s\d+(?:\s*[,，、;]\s*(?:P\s*\d+\s*:\s*)?s\d+)*)\s*\]\]")
_MULTI_SINGLE_RE = re.compile(r"(?<!\[)\[\s*(P\s*\d+\s*:\s*s\d+(?:\s*[,，、;]\s*(?:P\s*\d+\s*:\s*)?s\d+)*)\s*\](?!\])")
_MULTI_ITEM_RE = re.compile(r"(?:P\s*(\d+)\s*:\s*)?(s\d+)")


def normalize_multi_markers(text: str, valid: dict[int, set]) -> str:
    """[[P2:s12,s15]] 근거 표시에서 대화에 없는 논문·문단 번호는 지우고 형식을 통일한다.
    [[P1:s3,P2:s4]]는 논문마다 [[P1:s3]][[P2:s4]]로 나누고, 논문 번호가 없는 [[s3]]은 논문이 하나뿐일 때만 살린다."""
    only = next(iter(valid)) if len(valid) == 1 else None

    def rep(m):
        groups: dict[int, list[str]] = {}
        cur = only
        for num, sid in _MULTI_ITEM_RE.findall(m.group(1)):
            if num:
                cur = int(num)
            if cur in valid and sid in valid[cur] and sid not in groups.setdefault(cur, []):
                groups[cur].append(sid)
        return "".join(f"[[P{n}:{','.join(ids[:4])}]]" for n, ids in groups.items() if ids)

    text = _MULTI_MARK_RE.sub(rep, text or "")
    return _MULTI_SINGLE_RE.sub(rep, text)


def strip_multi_markers(md: str) -> str:
    return _MULTI_MARK_RE.sub("", md or "")


def multi_history_text(messages: list[dict], max_pairs: int = 4, lang: str = "ko") -> str:
    """여러 논문 대화의 최근 주고받음(참고용)"""
    pairs, pending = [], None
    for m in messages:
        if m["role"] == "user":
            pending = m
        elif pending is not None:
            if not m["payload"].get("error"):
                pairs.append((pending, m))
            pending = None
    if not pairs:
        return ""
    user, asst = _tag(lang, "user"), _tag(lang, "assistant")
    chunks = [f"{user}: {u['content'].strip()[:1500]}\n{asst}: {strip_multi_markers(a['content'])[:1500]}" for u, a in pairs[-max_pairs:]]
    return _tag(lang, "history") + "\n" + "\n\n".join(chunks)


def multi_model(settings: dict) -> tuple[str, str]:
    """질문과 같은 모델·effort. API 키 방식으로 설정해 둔 사람도 이 기능은 구독으로 부르므로 Claude Code 기본값을 쓴다"""
    if engine_of(settings) == "claude_code":
        return _cc_model(settings, "qa")
    from .config import ENGINE_DEFAULTS

    d = ENGINE_DEFAULTS["claude_code"]
    return d["models"]["qa"], d["effort"]["qa"]


def ensure_subscription(settings: dict) -> str:
    """Claude Code(구독)를 쓸 수 있는지 확인하고 실행 파일 경로를 돌려준다(설정의 연결 방식과 상관없이)"""
    try:
        return cc.require_ready((settings.get("claudeCode") or {}).get("path", ""))
    except cc.CCError as e:
        raise AIError(str(e), fatal=True, code=e.code)


async def stream_multi_ask(storage, papers_text: str, valid: dict[int, set], user_text: str, settings: dict, tag: str) -> AsyncIterator[dict]:
    """여러 논문을 근거로 답한다. 이벤트: status / text / notice / _final(markdown: 근거 표시를 고친 답)"""
    exe = ensure_subscription(settings)
    model, effort = multi_model(settings)
    system = prompts.get("MULTI_QA_CC_SYSTEM", langs.output_lang(settings)) + "\n\n" + prompts.MULTI_CITE_RULES + "\n\n" + papers_text
    final = None
    try:
        async for ev in cc.stream(exe, model, effort, system, user_text, tag=tag):
            if ev["type"] == "_final":
                final = ev
                break
            if ev["type"] == "text":
                yield {"type": "text", "text": ev["text"]}
            elif ev["type"] in ("status", "notice"):
                yield ev
    except Exception as e:
        raise _cc_err(e)
    usage = final["usage"] if final else None
    if usage:
        storage.log_usage("", "chat", (final or {}).get("model") or model, usage, 0.0)  # 여러 논문에 걸친 질문이라 논문 하나에 붙이지 않는다
    md = normalize_multi_markers((final or {}).get("text") or "", valid)
    if (final or {}).get("stop") == "max_tokens":
        md += "\n\n> " + _msg("ask.truncated")
    yield {"type": "_final", "usage": usage, "stop": (final or {}).get("stop"), "markdown": md, "model": (final or {}).get("model") or model}


FOLDER_MODEL = "haiku"  # 폴더 고르기는 쉬운 일이라 가장 빠른 모델로(몇 초 안에 답이 오도록)


def _as_int(v: Any) -> Optional[int]:
    if isinstance(v, str) and v.strip().isdigit():
        return int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _folder_answer(got: dict, valid: set) -> dict:
    """AI 답 하나 → {"folder": 있는 폴더 번호 또는 None, "reason": 짧은 이유}. 없는 폴더를 지어내면 None"""
    fid = _as_int(got.get("folder"))
    return {"folder": fid if fid in valid else None, "reason": str(got.get("reason") or "").strip()[:300]}


async def _folder_call(system: str, user_text: str, settings: dict, timeout: float) -> tuple[Optional[dict], dict, str]:
    try:
        exe = cc.require_ready((settings.get("claudeCode") or {}).get("path", ""))
        text, usage, model = await cc.run(exe, FOLDER_MODEL, "", system, user_text, timeout=timeout)
    except Exception as e:
        raise _cc_err(e)
    return cc._parse_json_obj(text), usage, model or FOLDER_MODEL


async def suggest_folder(storage, pid: str, user_text: str, valid: set, settings: dict) -> dict:
    """서재 폴더 제안: 있는 폴더 중 하나(또는 맞는 폴더 없음)와 짧은 이유. Claude 구독(Claude Code)으로만 부른다."""
    got, usage, model = await _folder_call(prompts.get("FOLDER_SYSTEM", langs.output_lang(settings)), user_text, settings, 120)
    if usage:
        storage.log_usage(pid, "folder", model, usage, 0.0)
    if not got:
        raise AIError(_msg("folder.suggest_unreadable"))
    return _folder_answer(got, valid)


async def suggest_folders(storage, user_text: str, n: int, valid: set, settings: dict) -> dict[int, dict]:
    """논문 n편의 폴더 제안을 한 번에: {논문 차례 번호(1부터): {"folder", "reason"}}. 답이 빠진 논문은 들어 있지 않다."""
    got, usage, model = await _folder_call(prompts.get("FOLDERS_SYSTEM", langs.output_lang(settings)), user_text, settings, 300)
    if usage:
        storage.log_usage("", "folder", model, usage, 0.0)  # 여러 논문을 한 번에 물었으므로 논문 하나에 붙이지 않는다
    items = (got or {}).get("suggestions")
    if not isinstance(items, list):
        raise AIError(_msg("folder.suggest_unreadable"))
    out: dict[int, dict] = {}
    for it in items:
        k = _as_int(it.get("paper")) if isinstance(it, dict) else None
        if k is not None and 1 <= k <= n and k not in out:
            out[k] = _folder_answer(it, valid)
    return out


def _short_name(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip(" \"'“”.")[:60]  # 따옴표·마침표를 붙여 오기도 한다


async def name_methods(storage, user_text: str, n: int, settings: dict) -> dict[int, dict]:
    """논문 n편의 핵심 방법 이름과 중요한 키워드 한두 개, 저자·출판 연도를 한 번에(폴더 제안과 같은 가장 빠른 모델):
    {논문 차례 번호(1부터): {"method": 이름(뚜렷하지 않으면 ""), "keywords": [0~2개, 방법 이름과 겹치지 않게], "authors": "이름, 이름"(못 찾으면 ""), "year": "2021"(못 찾으면 "")}}"""
    got, usage, model = await _folder_call(prompts.get("METHODS_SYSTEM", langs.output_lang(settings)), user_text, settings, 300)
    if usage:
        storage.log_usage("", "method", model, usage, 0.0)
    items = (got or {}).get("methods")
    if not isinstance(items, list):
        raise AIError(_msg("methods.unreadable"))
    out: dict[int, dict] = {}
    for it in items:
        k = _as_int(it.get("paper")) if isinstance(it, dict) else None
        if k is not None and 1 <= k <= n and k not in out:
            method = _short_name(it.get("method"))
            picks: list[str] = []
            for w in map(_short_name, it.get("keywords") if isinstance(it.get("keywords"), list) else []):
                if w and w.lower() not in [x.lower() for x in [method, *picks]]:
                    picks.append(w)
            authors = re.sub(r"\s+", " ", str(it.get("authors") or "")).strip(" ,;")[:300]
            year = re.fullmatch(r"(19|20)\d\d", str(it.get("year") or "").strip())
            out[k] = {"method": method, "keywords": picks[:2], "authors": authors, "year": year.group(0) if year else ""}
    return out


PAIR_MODELS = {"claude_code": "sonnet", "api": "claude-sonnet-5-5"}  # 밑줄 짝 찾기는 Sonnet, 구독은 effort low(예전엔 Haiku. 폴더 제안 등 다른 쉬운 일은 그대로 Haiku)
# 원문으로 보면 쪽마다 번역 글에 칠한 표시들이 한꺼번에 물을 수 있어, 한 번에 둘까지만(Claude 앱을 여러 개 띄우지 않게)
_PAIR_SEM = asyncio.Semaphore(2)


async def _pair_call(storage, pid: str, system: str, user: str, settings: dict) -> str:
    model = PAIR_MODELS[engine_of(settings)]
    async with _PAIR_SEM:
        if engine_of(settings) == "claude_code":
            exe = ensure_ready(settings)
            try:
                # 문단 하나에서 맞는 조각을 고르는 일이라 effort low로 충분(기본 effort면 밑줄이 옮겨 가는 데 오래 걸린다)
                text, usage, used = await cc.run(exe, model, "low", system, user, timeout=120, tag=pid)
            except Exception as e:
                raise _cc_err(e)
            model, cost = used or model, 0.0
        else:
            try:
                resp = await get_client().messages.create(model=model, max_tokens=1000, system=system, messages=[{"role": "user", "content": user}])
            except Exception as exc:
                raise friendly_error(exc, model)
            usage = usage_dict(resp.usage, model, settings)
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            cost = usage["costUsd"]
    if usage:
        storage.log_usage(pid, "pair", model, usage, cost)
    return (text or "").strip().strip("\"'“”")


async def find_ko_pair(storage, pid: str, en: str, ko: str, excerpt: str, settings: dict) -> str:
    """원문 문단(en)에서 사용자가 고른 글(excerpt, 문단 밖까지 걸칠 수 있다)과 뜻이 같은 번역(ko)의 부분을 그대로 옮겨 적게 한다.
    겹쳐 보기에서 그 문단을 번역으로 덮으면 원문에 칠한 형광펜·밑줄과 '쉽게 설명'·질문·메모의 밑줄을 그 한글로 옮긴다. 못 찾으면 ''(부른 쪽이 번역에 정말 있는지 본다)"""
    return await _pair_call(storage, pid, prompts.get("KO_PAIR_SYSTEM", langs.output_lang(settings)), f"EN:\n{en}\n\nKO:\n{ko}\n\nEXCERPT:\n{excerpt[:4000]}", settings)


async def find_en_pair(storage, pid: str, en: str, ko: str, excerpt: str, settings: dict) -> str:
    """번역 문단(ko)에서 사용자가 고른 글(excerpt)과 뜻이 같은 원문(en: PDF에서 읽은 그 문단 글)의 부분을 그대로 옮겨 적게 한다.
    번역 글에 칠한 표시를 원문으로 볼 때 그 영어에 칠한다. 못 찾으면 ''(부른 쪽이 PDF 글에 정말 있는지 본다)"""
    return await _pair_call(storage, pid, prompts.get("EN_PAIR_SYSTEM", langs.output_lang(settings)), f"KO:\n{ko}\n\nEN:\n{en}\n\nEXCERPT:\n{excerpt[:4000]}", settings)
