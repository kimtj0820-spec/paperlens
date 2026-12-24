"""AI에 보내고 받는 글 다루기: 수식 표기, 논문 전체를 문단 번호·문서 블록으로, 화면에 보일 번역, 근거 표시, 언어별 꼬리표."""

from __future__ import annotations

import hashlib
import html
import re
from typing import Optional

from ..analysis.migrate import ABSTRACT_LEAD_RE, KO_ABSTRACT_RE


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


KO_SKIP_RE = re.compile("[\\s­​-‍⁠﻿]")  # frontend/src/reader/marks/marks.ts의 SKIP과 같게(빈칸·보이지 않는 글자)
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


def strip_cite_markers(md: str) -> str:
    return re.sub(r"\[\[c:\d+\]\]", "", md or "")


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
