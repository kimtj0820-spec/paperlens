"""Vision LLM 모드의 AI 호출(ai/vision.py)을 가짜 엔진으로 점검한다. 임시 data, 진짜 AI를 부르지 않는다. 끝에 ok."""

import asyncio
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="pl-vision-"))
os.environ["PAPERLENS_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paperlens import config  # noqa: E402
from paperlens.ai import cc_engine, client, prompts, vision  # noqa: E402

vision.BUSY_WAIT = 0
cc_engine.require_ready = lambda path="": "claude"
SETTINGS = config.load_settings()
USAGE = {"input": 10, "output": 5, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0.0}
LINE = "the quick brown fox jumps over the lazy dog by the river"  # 240pt 폭 한 줄에 드는 글


def body(n: int, lines: int = 3) -> list[str]:
    return [f"{n:02d} {LINE[:45]}" for _ in range(lines - 1)] + [f"{n:02d} ends here."]


def unit(n: int, kind: str = "text", lines: int = 3, w: float = 240) -> dict:
    return {"n": n, "kind": kind, "bbox": [50, 100, 50 + w, 100 + 12 * lines]}


def reply(answers: dict) -> str:
    return "\n".join(f"<<<{n}>>>\n" + "\n".join(lines) for n, lines in answers.items())


def read(units: list, script) -> tuple[dict, list, list]:
    """script(번호 목록, 몇 번째 호출) → 답 글(또는 던질 예외). 그림 n은 b'img<n>'"""
    calls: list[list[int]] = []

    async def fake(exe, model, effort, system, user, images=None, timeout=900, tag=""):
        nums = [int(m) for m in re.findall(r"^(\d+): ", user, re.M)]
        assert (model, effort, system, tag) == ("sonnet", "low", prompts.VISION_SYSTEM, "p1")
        assert len(images) == len(nums) <= vision.CHUNK
        assert [vision.base64.b64decode(b) for b in images] == [f"img{n}".encode() for n in nums]
        calls.append(nums)
        out = script(nums, len(calls))
        if isinstance(out, BaseException):
            raise out
        return out, dict(USAGE), "claude-sonnet"

    old, cc_engine.run = cc_engine.run, fake
    try:
        images = [f"img{n}".encode() for n in range(1, max(u["n"] for u in units) + 1)]
        texts, usages = asyncio.run(vision.read_page(units, images, SETTINGS, "p1"))
    finally:
        cc_engine.run = old
    return texts, calls, usages


def test_normal():
    units = [unit(1, "title", 2), unit(2), unit(3, "formula"), unit(4, "table"), {"n": 0, "kind": "text", "bbox": [0, 0, 1, 1]}]
    answers = {
        1: ["A Study of Very Large", "Foxes and Dogs"],
        2: ["02 if a < b & c then <m>x<sub>i</sub> > 0</m> holds for all", "values of the index &amp; the rest of it too here ok", "02 ends.<sup>3</sup>"],
        3: ["$E = mc^2", "\\qquad (3)$"],
        4: ["a | b", "1 | 2"],
    }
    texts, calls, usages = read(units, lambda nums, k: reply(answers))
    assert calls == [[1, 2, 3, 4]] and usages == [(USAGE, "claude-sonnet")]
    assert texts[1] == {"st": "ok", "lines": answers[1]}
    assert texts[2]["lines"][0] == "02 if a &lt; b &amp; c then <m>x<sub>i</sub> &gt; 0</m> holds for all"
    assert texts[2]["lines"][1:] == ["values of the index &amp; the rest of it too here ok", "02 ends.<sup>3</sup>"]
    assert texts[3] == {"st": "ok", "lines": ["E = mc^2 \\qquad (3)"]}
    assert texts[4]["lines"] == ["a | b", "1 | 2"] and set(texts) == {1, 2, 3, 4}


def test_missing_and_shuffled():
    # 순서가 뒤섞여도 번호로 받고, 빠진 번호(와 묻지 않은 번호, 빈 답)만 다시 묻는다
    units = [unit(n) for n in (1, 2, 3, 4)]
    first = {3: body(3), 1: body(1), 9: body(9), 4: []}
    texts, calls, _ = read(units, lambda nums, k: "```\n" + reply(first) + "\n```" if k == 1 else reply({n: body(n) for n in reversed(nums)}))
    assert calls == [[1, 2, 3, 4], [2, 4]]
    assert [texts[n]["lines"] for n in (1, 2, 3, 4)] == [body(n) for n in (1, 2, 3, 4)]
    # 다시 물어도 없으면 bad
    texts, calls, _ = read(units, lambda nums, k: reply({1: body(1)}) if k == 1 else "")
    assert calls[1] == [2, 3, 4] and texts[1]["st"] == "ok" and all(texts[n] == {"st": "bad", "lines": []} for n in (2, 3, 4))


def test_marks():
    units = [unit(1, lines=1), unit(2), unit(3)]
    texts, calls, _ = read(units, lambda nums, k: reply({1: ["[[EMPTY]]"], 2: ["[[?]]"], 3: body(3)}))
    assert calls == [[1, 2, 3], [2]] and texts[1] == {"st": "empty", "lines": []} and texts[2]["st"] == "bad" and texts[3]["st"] == "ok"
    # 큰 본문 상자가 비었다고 하면 한 번 더 보고, 두 번 다 비었으면 받는다
    texts, calls, _ = read(units, lambda nums, k: reply({n: ["[[EMPTY]]"] if n == 2 else [LINE] if n == 1 else body(n) for n in nums}))
    assert calls == [[1, 2, 3], [2]] and texts[2]["st"] == "empty"


def test_doubt():
    # 열 줄 상자를 한 줄로 답함 → 다시 물어 고친다. 큰 제목·작은 각주는 헛걸리지 않는다
    units = [unit(1, lines=10), unit(2), unit(3), {"n": 4, "kind": "title", "bbox": [50, 0, 290, 40]}, {"n": 5, "kind": "footnote", "bbox": [50, 700, 290, 716]}]
    good = {1: body(1, 10), 2: body(2), 3: body(3), 4: ["A Study of Very Large", "Foxes and Dogs"], 5: ["1 Corresponding author of this paper, somewhere far.", "E-mail: someone@example.org and more text."]}
    texts, calls, _ = read(units, lambda nums, k: reply({n: [f"01 {LINE[:45]}"] if k == 1 and n == 1 else good[n] for n in nums}))
    assert calls == [[1, 2, 3, 4, 5], [1]] and texts[1]["lines"] == good[1], calls
    # 두 번 다 같은 답이면 읽기는 맞고 재는 쪽이 틀린 것: ok
    short = {**good, 1: [f"01 {LINE}"]}
    texts, calls, _ = read(units, lambda nums, k: reply({n: short[n] for n in nums}))
    assert calls[1] == [1] and texts[1] == {"st": "ok", "lines": short[1]}
    # 두 번 다 의심스럽고 서로 다르면 bad
    texts, calls, _ = read(units, lambda nums, k: reply({n: [f"wrong {k}"] if n == 1 else good[n] for n in nums}))
    assert texts[1]["st"] == "bad" and texts[2]["st"] == "ok"


def test_duplicate():
    units = [unit(1), unit(2), unit(3, lines=1, w=60), unit(4, lines=1, w=60)]
    texts, calls, _ = read(units, lambda nums, k: reply({n: (["Fig. 1."] if n > 2 else body(1 if k == 1 else n)) for n in nums}))
    assert calls == [[1, 2, 3, 4], [1, 2]], calls  # 짧은 글은 같아도 된다
    assert texts[2]["lines"] == body(2) and texts[4] == {"st": "ok", "lines": ["Fig. 1."]}


def test_chunks():
    units = [unit(n) for n in range(1, 46)]
    texts, calls, usages = read(units, lambda nums, k: reply({n: body(n) for n in nums if not (k <= 3 and n in (7, 30, 44))}))
    assert [len(c) for c in calls] == [20, 20, 5, 3] and calls[1][0] == 21 and calls[3] == [7, 30, 44] and len(usages) == 4
    assert all(texts[n]["lines"] == body(n) for n in range(1, 46))


def test_refused_and_too_long():
    units = [unit(n) for n in range(1, 9)]
    answer = lambda nums: reply({n: body(n) for n in nums})  # noqa: E731
    refuse = cc_engine.CCError("no", code=cc_engine.REFUSED)
    # 3번이 든 묶음은 거절: 반으로 한 번만 나누고, 그 반(1~4)만 bad. 다시 묻지 않는다
    texts, calls, _ = read(units, lambda nums, k: refuse if 3 in nums else answer(nums))
    assert calls == [list(range(1, 9)), [1, 2, 3, 4], [5, 6, 7, 8]], calls
    assert [texts[n]["st"] for n in range(1, 9)] == ["bad"] * 4 + ["ok"] * 4
    # 너무 길면 될 때까지 나눈다
    long = cc_engine.CCError("long", code=cc_engine.TOO_LONG)
    texts, calls, _ = read(units, lambda nums, k: long if len(nums) > 2 else answer(nums))
    assert all(t["st"] == "ok" for t in texts.values()) and len(calls) == 7


def test_errors():
    units = [unit(1), unit(2)]
    answer = lambda nums: reply({n: body(n) for n in nums})  # noqa: E731
    # 혼잡·일반 오류는 한 번 더
    texts, calls, _ = read(units, lambda nums, k: cc_engine.CCError("busy") if k == 1 else answer(nums))
    assert len(calls) == 2 and texts[2]["st"] == "ok"
    for error, tries in ((cc_engine.CCError("busy"), 2), (cc_engine.classify_error("You've hit your session limit"), 1), (cc_engine.classify_error("Please run /login"), 1)):
        calls = []
        try:
            read(units, lambda nums, k: calls.append(k) or error)
        except client.AIError as e:
            assert e.fatal is error.fatal and e.code == error.code and len(calls) == tries, (e, calls)
        else:
            raise AssertionError("오류가 올라오지 않음")
    calls = []
    try:
        read(units, lambda nums, k: calls.append(k) or asyncio.CancelledError())
    except asyncio.CancelledError:
        assert calls == [1]
    else:
        raise AssertionError("취소를 삼킴")


def test_styling_and_rewrite():
    # 2026-12-30 실험의 답에서 나온 흠: 굵게·기울임 표시, 같은 번호를 고쳐 쓴 답과 그 앞의 혼잣말
    units = [unit(1, "caption"), unit(2), unit(3), unit(4, "formula", 1), unit(5, "footnote")]
    reply_text = "\n".join([
        "<<<1>>>", "**Fig. 4.** Large-scale model of the body in white and", "several components simplified to lumped masses.", "",
        "Wait — the format forbids Markdown, so here is the correct output:",
        "<<<1>>>", "Fig. 4. Large-scale model of the body in white and", "several components simplified to lumped masses.",
        "<<<2>>>", "displacements is expressed by <m>**η**</m> and <m><b>M</b><sup>(k)</sup></m> for", "the SS<sup>(<i>k</i>)</sup> substructure <em>with <strong>bold",
        "over two lines</strong></em> and **also this", "one** here, with <m>z**</m> and <m>a*b</m> kept.",
        "<<<3>>>", "** p < 0.01, *** p < 0.001, r = 0.45** and 0.32** are marked,", "* Corresponding author and <i>x, <b>y are printed tags.", "**q is a marker and so is this one **",
        "<<<4>>>", "x^{**} = **y** \\qquad (3)",
        "<<<5>>>", "<b></b>",
    ])
    texts, calls, _ = read(units, lambda nums, k: reply_text if k == 1 else "")
    assert texts[1] == {"st": "ok", "lines": ["Fig. 4. Large-scale model of the body in white and", "several components simplified to lumped masses."]}
    assert texts[2]["lines"] == [
        "displacements is expressed by <m>η</m> and <m>M<sup>(k)</sup></m> for", "the SS<sup>(k)</sup> substructure with bold",
        "over two lines and also this", "one here, with <m>z**</m> and <m>a*b</m> kept.",
    ], texts[2]
    assert texts[3]["lines"] == [
        "** p &lt; 0.01, *** p &lt; 0.001, r = 0.45** and 0.32** are marked,", "* Corresponding author and &lt;i&gt;x, &lt;b&gt;y are printed tags.", "**q is a marker and so is this one **",
    ], texts[3]
    assert texts[4]["lines"] == ["x^{**} = **y** \\qquad (3)"] and texts[5] == {"st": "empty", "lines": []} and calls == [[1, 2, 3, 4, 5]], calls


def test_estimate_and_model():
    e = vision.estimate(20)
    assert e["calls"] == 40 and e["minutes"] == 3 and e["tokens"] == 20 * vision.TOKENS_PER_PAGE and vision.estimate(1)["minutes"] == 1
    assert vision.model_for(dict(SETTINGS, engine="api", models={"translate": "claude-x"})) == "sonnet"
    assert vision.model_for(dict(SETTINGS, models={"translate": "haiku"})) == "haiku"


test_normal()
test_missing_and_shuffled()
test_marks()
test_doubt()
test_duplicate()
test_chunks()
test_refused_and_too_long()
test_errors()
test_styling_and_rewrite()
test_estimate_and_model()
shutil.rmtree(DATA, ignore_errors=True)
print("ok")
