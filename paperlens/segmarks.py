"""AI 글의 문단 근거 표시 읽기: [[s12,s15]], 요약의 [[s12:"그 문장에서 옮긴 짧은 글",s30:"…"]].

옮긴 글 안에는 ']'(인용 [1,2])와 따옴표(“detail”)도 온다. 닫는 따옴표는 뒤에 다음 근거나 ']]'가 오는 첫 따옴표로 보고,
글이 ']]'나 다음 표시의 시작을 넘지 않게 해 덜 닫힌 표시가 뒤 표시까지 삼키지 않게 한다. 화면의 frontend/src/shared/markdown.ts와 같은 규칙.
"""

from __future__ import annotations

import re
from typing import Callable

_START = r'\s*[:：]\s*["“”]'
_END = r'["“”]\s*(?:[,，、;]\s*s\d+(?:' + _START + r"|\s*(?:[,，、;]|\]\]|$))|\]\]|$)"
_QUOTE = r"(?:(?!" + _END + r"|\]\]|\[\[\s*s\d+" + _START + r")[^\n])*"
_ITEM = r"s\d+(?:" + _START + _QUOTE + r'["“”])?'
_ITEM_RE = re.compile(r"(s\d+)(?:" + _START + "(" + _QUOTE + r')["“”])?')

ITEMS = _ITEM + r"(?:\s*[,，、;]\s*" + _ITEM + ")*"  # 표시 안의 근거 목록(정규식 조각)
MARK_RE = re.compile(r"\[\[\s*(" + ITEMS + r")\s*\]\]")


_PARTIAL_RE = re.compile(r"\[\[(?:[^\]\n]{0,200}|\s*s\d+[^\]\n]{0,200}" + _START + r"(?:(?!\]\]|\[\[)[^\n]){0,400})\]?$")  # 끝에 덜 온 표시


def cut_answer(got: str, why: str) -> str:
    """도중에 오류로 끝난 답: 받은 글을 남기고 뒤에 까닭을 붙인다(화면의 cutAnswer와 같은 모양). 받은 글이 없거나 근거 표시뿐이면 까닭만"""
    got = _PARTIAL_RE.sub("", got).rstrip()
    return f"{got}\n\n⚠️ {why}" if re.sub(r"\[\[.*?\]\]", "", got).strip() else f"⚠️ {why}"


def items(body: str) -> list[tuple[str, str]]:
    """표시 안의 [(문단 번호, 옮긴 글)]. 옮긴 글이 없으면 빈 글"""
    return _ITEM_RE.findall(body)


def _squeeze(text: str) -> str:
    return re.sub(r"[\s\-‐‑–\u00ad|]", "", text).lower()


def relocate(md: str, load_segments: Callable[[], list[dict]]) -> str:
    """옛 문단 번호로 남은 근거를, 옮긴 글이 든 문단의 번호로 바로잡는다.

    제 문단에 그 글이 없고 든 문단이 딱 하나일 때만 바꾼다. 못 찾거나 여럿이거나 8자보다 짧은 글, 옮긴 글이 없는 근거는 그대로 둔다.
    바꾼 표시 안에서 번호가 같아진 근거는 하나로 합친다(옮긴 글은 먼저 나온 것)."""
    texts: dict[str, str] = {}

    def rep(m):
        its = items(m.group(1))
        if not any(q for _, q in its):
            return m.group(0)
        if not texts:
            texts.update({s["id"]: _squeeze(s.get("plain") or "") for s in load_segments()})
        out: dict[str, str] = {}
        moved = False
        for i, q in its:
            k = _squeeze(q)
            hit = [s for s, t in texts.items() if k in t] if len(k) >= 8 and k not in texts.get(i, "") else []
            if len(hit) == 1:
                i, moved = hit[0], True
            out[i] = out.get(i) or q
        return "[[" + ",".join(f'{i}:"{q}"' if q else i for i, q in out.items()) + "]]" if moved else m.group(0)

    return MARK_RE.sub(rep, md)
