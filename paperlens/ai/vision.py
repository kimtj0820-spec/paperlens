"""Vision LLM 모드의 AI 호출: 쪽 그림에서 잘라 낸 조각들을 읽어 원문 줄로 돌려준다(약속: docs/private/vision-mode.md).

조각마다 번호가 그려져 있고 답도 그 번호로 받는다. 빠졌거나 의심스러운 조각만 한 번 더 묻는다. 늘 구독 엔진, 번역 모델, effort low.
"""

from __future__ import annotations

import asyncio
import base64
import difflib
import logging
import math
import re
import statistics
from typing import Optional

from .. import config
from . import client, prompts

log = logging.getLogger("paperlens.ai")

CHUNK = 20  # 한 호출에 넣는 조각 수
TIMEOUT = 300
BUSY_WAIT = 5.0  # 혼잡·일반 오류 뒤 한 번 더 부르기 전에 쉬는 초
# 의심: 줄 간격(상자 높이/줄 수)이 그 쪽 본문 중앙값의 몇 배, 글자 수가 상자에 들어갈 양의 몇 배인지
SIZE_RANGE = (0.6, 1.7)
FILL_RANGE = (0.3, 1.6)
CHAR_W = 0.4  # 글자 하나의 평균 폭 / 줄 간격(Times 10pt: 폭 4.8pt, 줄 간격 12pt)
DUP_MIN = 30  # 이보다 짧은 글은 두 조각에 같아도 된다
SAME_RATIO = 0.97  # 두 번의 답이 이만큼 같으면 읽기는 맞고 재는 쪽이 틀린 것
BODY = {"text", "list", "abstract"}  # 본문 크기인 종류. 제목·각주·캡션은 제 줄 간격으로 잰다

# estimate의 값: 2026-12-30 실험(6쪽, 200dpi)에서 잰 것
SECONDS_PER_PAGE = 24
PARALLEL = 3  # 동시에 읽는 쪽 수
CALLS_PER_PAGE = 2  # 조각이 CHUNK를 넘는 쪽과 다시 묻는 것
TOKENS_PER_PAGE = 10000  # 입력 7,400 + 출력 2,600

_MARK_RE = re.compile(r"^[ \t]*<<<[ \t]*(\d+)[ \t]*>>>", re.M)
_KEEP_RE = re.compile(r"(</?(?:m|sub|sup)>|&(?:amp|lt|gt);)")
_TAG_RE = re.compile(r"</?(?:m|sub|sup)>")
# 지시해도 섞이는 굵게·기울임: 짝이 맞는 것만 벗긴다. **는 여는 쪽 뒤·닫는 쪽 앞이 붙어 있고 바깥이 낱말이 아닐 때만(각주·유의성 별표 **는 남는다)
_STYLE_RE = re.compile(r"<(b|i|strong|em)>(.*?)</\1>|(?<![\w*])\*\*(?=[^\s*])(.+?)(?<=[^\s*])\*\*(?![\w*])", re.S)


def model_for(settings: dict) -> str:
    """번역 모델(구독의 이름). API 키 방식이면 설정의 모델 이름이 구독의 것이 아니라 기본값을 쓴다"""
    if client.engine_of(settings) != "api":
        return client._cc_model(settings, "translate")[0]
    return config.ENGINE_DEFAULTS["claude_code"]["models"]["translate"]


def estimate(n_pages: int) -> dict:
    return {"calls": n_pages * CALLS_PER_PAGE, "minutes": math.ceil(math.ceil(n_pages / PARALLEL) * SECONDS_PER_PAGE / 60), "tokens": n_pages * TOKENS_PER_PAGE}


def parse_reply(text: str, wanted: set) -> dict[int, dict]:
    """<<<번호>>> 뒤의 줄들. 묻지 않은 번호와 빈 답은 버린다(빠진 것으로 다시 묻는다).
    같은 번호가 또 나오면 뒤의 것: 모델이 '다시 쓰겠다'며 고쳐 쓴 답이다(앞 토막의 혼잣말도 함께 버려진다)"""
    parts = _MARK_RE.split(text or "")
    out: dict[int, dict] = {}
    for i in range(1, len(parts) - 1, 2):
        n = int(parts[i])
        lines = [s for s in (x.strip() for x in parts[i + 1].splitlines()) if s and not s.startswith("```")]
        if n not in wanted or not lines:
            continue
        if any("[[?]]" in s for s in lines):
            out[n] = {"st": "bad", "lines": []}
        elif lines == ["[[EMPTY]]"]:
            out[n] = {"st": "empty", "lines": []}
        else:
            out[n] = {"st": "ok", "lines": lines}
    return out


def _unstyle(lines: list[str]) -> list[str]:
    """굵게·기울임 표시를 벗긴다(두 줄에 걸친 짝, <m> 안의 것도)"""
    text, found = "\n".join(lines), 1
    while found:  # 겹친 표시
        text, found = _STYLE_RE.subn(lambda m: m[2] if m[1] else m[3], text)
    return [s for s in (x.strip() for x in text.split("\n")) if s]


def _shape(ans: dict, kind: str) -> dict:
    """formula는 LaTeX 한 줄로. 그 밖은 꾸밈 표시를 벗기고 분석기의 text처럼 &·<·>를 이스케이프한다(태그와 이미 이스케이프한 것은 그대로)"""
    if ans["st"] != "ok":
        return ans
    if "formula" in kind:
        return {"st": "ok", "lines": [" ".join(ans["lines"]).strip("$ ")]}
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    lines = ["".join(p if i % 2 else esc(p) for i, p in enumerate(_KEEP_RE.split(line))) for line in _unstyle(ans["lines"])]
    return {"st": "ok" if lines else "empty", "lines": lines}


def _plain(lines: list[str]) -> str:
    return _TAG_RE.sub("", " ".join(lines)).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _squash(lines: list[str]) -> str:
    return "".join(_plain(lines).split())


def _pitch(units: dict[int, dict], answers: dict[int, dict]) -> Optional[float]:
    """그 쪽 본문의 줄 간격: text 조각의 상자 높이/줄 수의 중앙값"""
    vals = [(units[n]["bbox"][3] - units[n]["bbox"][1]) / len(a["lines"]) for n, a in answers.items() if units[n].get("kind") == "text" and a["st"] == "ok"]
    return statistics.median(vals) if vals else None


def _doubtful(n: int, unit: dict, answers: dict[int, dict], pitch: Optional[float]) -> bool:
    ans = answers.get(n)
    if ans is None or ans["st"] == "bad":
        return True
    kind = unit.get("kind") or "text"
    x0, y0, x1, y1 = unit["bbox"]
    w, h = x1 - x0, y1 - y0
    body = kind in BODY and bool(pitch)
    if ans["st"] == "empty":
        return body and h > 2 * pitch  # 두 줄 넘게 들어갈 본문 상자가 비었을 리 없다
    mine = _squash(ans["lines"])
    if len(mine) >= DUP_MIN and any(m != n and o["st"] == "ok" and _squash(o["lines"]) == mine for m, o in answers.items()):
        return True
    if "formula" in kind or "table" in kind:  # 줄 수가 상자 높이를 따르지 않는다
        return False
    own = h / len(ans["lines"])
    if body and not SIZE_RANGE[0] <= own / pitch <= SIZE_RANGE[1]:
        return True
    p = pitch if body else own
    fill = len(_plain(ans["lines"])) / max(1.0, w * h / (CHAR_W * p * p))
    return not FILL_RANGE[0] <= fill <= FILL_RANGE[1]


def _same(a: Optional[dict], b: dict) -> bool:
    if not a or a["st"] != b["st"] or b["st"] == "bad":
        return False
    return difflib.SequenceMatcher(None, _squash(a["lines"]), _squash(b["lines"]), autojunk=False).ratio() >= SAME_RATIO


async def read_page(units: list[dict], images: list[bytes], settings: dict, pid: str = "") -> tuple[dict[int, dict], list[tuple[dict, str]]]:
    """한 쪽의 조각 읽기. units: {"n","kind","bbox": [x0,y0,x1,y1] pt}(n이 0인 것은 보내지 않는다), images[n-1]이 번호 n의 그림.
    돌려주는 것: ({n: {"st": "ok"|"empty"|"bad", "lines": […]}}, [(usage, model)]). 한도·로그인 오류는 fatal인 AIError"""
    by_n = {u["n"]: u for u in units if u.get("n")}
    usages: list[tuple[dict, str]] = []
    if not by_n:
        return {}, usages
    exe = await asyncio.to_thread(client.ensure_ready if config.DEMO else client.ensure_subscription, settings)
    model = model_for(settings)
    failed: set[int] = set()  # 거절당했거나 혼자서도 너무 긴 조각: 다시 묻지 않는다

    async def call(nums: list[int]) -> dict[int, dict]:
        kinds = "\n".join(f"{n}: {by_n[n].get('kind') or 'text'}" for n in nums)
        user = f"그림 {len(nums)}장이 붙어 있습니다. 그림에 그려진 번호와 종류:\n{kinds}"
        b64s = [base64.b64encode(images[n - 1]).decode("ascii") for n in nums]
        for again in (False, True):
            try:
                text, usage, used = await client._llm().run(exe, model, "low", prompts.VISION_SYSTEM, user, b64s, timeout=TIMEOUT, tag=pid)
                break
            except Exception as e:  # 취소(CancelledError)는 Exception이 아니라 그대로 올라간다
                err = client._cc_err(e)
                if again or err.fatal or err.code in (client.REFUSED, client.TOO_LONG):
                    raise err from e
                log.warning("vision call failed, retrying: %s", err)
                await asyncio.sleep(BUSY_WAIT)
        usages.append((usage, used or model))
        got = parse_reply(text, set(nums))
        return {n: _shape(a, by_n[n].get("kind") or "text") for n, a in got.items()}

    async def ask(nums: list[int], halve_refused: bool = True) -> dict[int, dict]:
        """거절이면 반으로 나눠 한 번 더, 너무 길면 한 장이 될 때까지 나눈다"""
        try:
            return await call(nums)
        except client.AIError as err:
            refused = err.code == client.REFUSED
            if not refused and err.code != client.TOO_LONG:
                raise
            if len(nums) > 1 and (halve_refused or not refused):
                mid = len(nums) // 2
                deeper = halve_refused and not refused
                return {**await ask(nums[:mid], deeper), **await ask(nums[mid:], deeper)}
            log.warning("vision pieces %s: %s", nums, err)
            failed.update(nums)
            return {}

    async def ask_all(nums: list[int]) -> dict[int, dict]:
        out: dict[int, dict] = {}
        for i in range(0, len(nums), CHUNK):  # 차례로: 쪽 여럿을 동시에 읽는 것은 부르는 쪽이 정한다
            out.update(await ask(nums[i : i + CHUNK]))
        return out

    nums = sorted(by_n)
    first = await ask_all(nums)
    pitch = _pitch(by_n, first)
    retry = [n for n in nums if n not in failed and _doubtful(n, by_n[n], first, pitch)]
    second = await ask_all(retry) if retry else {}
    merged = {**first, **second}
    out: dict[int, dict] = {}
    for n in nums:
        ans = merged.get(n)
        if n in retry:
            ans = second.get(n)  # 다시 물었는데 답에 없으면 bad
            if ans and _doubtful(n, by_n[n], merged, pitch) and not _same(first.get(n), ans):
                ans = None
        out[n] = ans if ans and n not in failed else {"st": "bad", "lines": []}
    return out, usages
