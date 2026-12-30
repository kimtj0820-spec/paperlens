"""스스로 점검: 접속 허용 규칙(이 PC / Tailscale로 들어온 내 계정), 번역본 PDF 만들기, 서재 폴더 등.

실행: .venv\\Scripts\\python.exe tests\\test_guard_and_export.py   (사용자 data는 건드리지 않는다: 임시 폴더를 쓴다)
"""

import os
import sys
import tempfile
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["PAPERLENS_DATA_DIR"] = tempfile.mkdtemp(prefix="paperlens-test-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from paperlens import ai, app_window, config, server  # noqa: E402
from paperlens.analysis import columns, common, figures, font_maps, formulas, line_order, migrate, outline, overlay, page_raw, paragraphs, patterns, postprocess, prose_rows, raw_lines, reanalyze, rich_text  # noqa: E402
from paperlens.export import pdf_export  # noqa: E402

LOCAL = f"127.0.0.1:{config.PORT}"
TS = "mypc.tail1234.ts.net"


def guard():
    c = TestClient(server.app)  # 시작 작업(startup)은 돌리지 않는다
    server.main._remote.update(host="", users=set())
    assert c.get("/api/health", headers={"host": LOCAL}).status_code == 200
    assert c.get("/api/health", headers={"host": TS, "tailscale-user-login": "me@example.com"}).status_code == 403  # 꺼져 있으면 막힘
    server.main._remote.update(host=TS, users={"me@example.com"})
    assert c.get("/api/health", headers={"host": TS, "tailscale-user-login": "Me@Example.com"}).status_code == 200
    assert c.get("/api/health", headers={"host": TS}).status_code == 403  # 로그인 이름 없음
    assert c.get("/api/health", headers={"host": TS, "tailscale-user-login": "other@example.com"}).status_code == 403
    assert c.get("/api/health", headers={"host": "evil.example", "tailscale-user-login": "me@example.com"}).status_code == 403
    # 중계(tailscale serve)를 거친 요청이 Host를 이 PC 주소로 꾸며도 막힌다. 내 계정이어도, 원격 접속이 꺼져 있어도
    for h in (LOCAL, f"localhost:{config.PORT}"):
        for relayed in ({"x-forwarded-for": "100.64.0.9"}, {"x-forwarded-host": h}, {"x-forwarded-for": "100.64.0.9", "tailscale-user-login": "me@example.com"}):
            assert c.get("/api/health", headers={"host": h, **relayed}).status_code == 403, (h, relayed)
    assert c.get("/api/health", headers={"host": TS, "tailscale-user-login": "me@example.com", "x-forwarded-for": "100.64.0.9", "x-forwarded-host": TS}).status_code == 200
    me = {"host": TS, "tailscale-user-login": "me@example.com", "x-paperlens": "1"}
    # 상태를 바꾸는 요청: 같은 주소에서 온 것만(지금은 없는 경로라 막히지 않으면 405)
    assert c.post("/api/health", headers={**me, "origin": f"https://{TS}"}).status_code == 405
    assert c.post("/api/health", headers={**me, "origin": f"http://{LOCAL}"}).status_code == 403
    assert c.post("/api/health", headers={"host": LOCAL, "x-paperlens": "1", "origin": f"https://{TS}"}).status_code == 403
    assert c.post("/api/health", headers={"host": TS, "tailscale-user-login": "me@example.com", "origin": f"https://{TS}"}).status_code == 403
    # settings.json의 값이 어설프면 켜지지 않는다
    config.save_settings({"remote": {"host": "192.168.0.10", "users": ["me@example.com"]}})
    server.main.load_remote()
    assert server.main._remote["host"] == ""
    config.save_settings({"remote": {"host": TS.upper() + ".", "users": []}})
    server.main.load_remote()
    assert server.main._remote["host"] == ""
    config.save_settings({"remote": {"host": TS.upper() + ".", "users": [" Me@Example.com "]}})
    server.main.load_remote()
    assert server.main._remote == {"host": TS, "users": {"me@example.com"}}
    # 화면 파일: 이름에 해시가 든 assets는 오래 보관, 글은 압축(휴대폰이 Tailscale 중계로 느릴 때)
    js = next(config.STATIC_DIR.glob("assets/index-*.js"), None)
    if js:
        r = c.get(f"/assets/{js.name}", headers={"host": LOCAL, "accept-encoding": "gzip"})
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"] and r.headers.get("content-encoding") == "gzip", r.headers
    assert "immutable" not in (c.get("/", headers={"host": LOCAL}).headers.get("cache-control") or "")


def languages():
    """화면 언어·출력 언어 설정: 새 설치는 비어 있고(화면이 브라우저 언어로 정함), 틀린 값은 거른다"""
    cfg = config
    before = cfg.SETTINGS_PATH.read_bytes() if cfg.SETTINGS_PATH.exists() else None
    s = cfg.load_settings()
    assert s["uiLanguage"] == "" and s["outputLanguage"] == "auto", s  # 임시 data = 새 설치
    s = cfg.save_settings({"uiLanguage": "en", "outputLanguage": "ko"})
    assert (s["uiLanguage"], s["outputLanguage"]) == ("en", "ko"), s
    s = cfg.save_settings({"uiLanguage": "xx", "outputLanguage": "xx"})
    assert (s["uiLanguage"], s["outputLanguage"]) == ("en", "auto"), s  # 틀린 화면 언어는 예전 값, 출력은 auto
    # 예전 설치(언어를 정한 적 없음)는 한국어
    old, saved = config.EXISTING_INSTALL, config.SETTINGS_PATH.read_bytes()
    try:
        config.EXISTING_INSTALL = True
        config.SETTINGS_PATH.write_text("{}", encoding="utf-8")
        assert config.load_settings()["uiLanguage"] == "ko"
    finally:
        config.EXISTING_INSTALL = old
        config.SETTINGS_PATH.write_bytes(saved)
    # 뒤 시험들은 서버 말이 한국어(화면 언어 '')라고 보므로 처음 설정으로 돌린다
    if before is None:
        cfg.SETTINGS_PATH.unlink()
    else:
        cfg.SETTINGS_PATH.write_bytes(before)


def output_languages():
    """AI 출력 언어(다국어 3단계): 예전 DB의 번역·요약은 lang='ko'로 그대로 옮기고, 언어별로 따로 보관하며,
    한국어 지시문·캐시 열쇠는 예전과 같고, 영어 번역은 한국어 전용 점검에 걸리지 않는다"""
    import json
    import sqlite3

    from paperlens import ai, langs
    from paperlens.ai import prompts
    from paperlens.export import xlsx_export
    from paperlens.library import keywords

    # 예전 DB(언어 칸 없음) → 표를 다시 만들어도 행·글이 그대로, 모두 ko
    old = Path(os.environ["PAPERLENS_DATA_DIR"]) / "old-lang.db"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE translations (paper_id TEXT, seg_id TEXT, src_hash TEXT, ko TEXT, model TEXT, glossary_hash TEXT, created_at REAL, PRIMARY KEY (paper_id, seg_id))")
    con.execute("CREATE TABLE summaries (paper_id TEXT PRIMARY KEY, model TEXT, content_json TEXT, created_at REAL)")
    con.executemany("INSERT INTO translations VALUES (?,?,?,?,?,?,?)", [("p1", f"s{i}", f"h{i}", f"번역 {i}", "m", "", float(i)) for i in range(50)])
    con.execute("INSERT INTO summaries VALUES ('p1', 'm', ?, 5.0)", (json.dumps({"markdown": "## 한 줄 요약\n- 예전 [[s1]]"}, ensure_ascii=False),))
    con.commit()
    con.close()
    st = server.state.Storage(old)
    tr = st.get_translations("p1")
    assert len(tr) == 50 and tr["s7"] == {"ko": "번역 7", "hash": "h7", "model": "m", "at": 7.0}, tr["s7"]
    assert st.get_summary("p1")["markdown"].startswith("## 한 줄 요약") and st.get_summary("p1", "en") is None
    assert {r["lang"] for r in st.q("SELECT lang FROM translations")} == {"ko"} and st.translation_langs("p1") == ["ko"]
    # 언어별로 따로: 같은 문단의 영어 번역을 더해도 한국어는 그대로
    st.save_translations("p1", [("s7", "h7", "Translation 7", "m", "")], "en")
    st.save_summary("p1", "m", {"markdown": "## One-line summary\n- new [[s1]]"}, "en")
    assert st.get_translations("p1")["s7"]["ko"] == "번역 7" and st.get_translations("p1", "en")["s7"]["ko"] == "Translation 7"
    assert st.translation_langs("p1") == ["en", "ko"] and st.summary_langs("p1") == ["en", "ko"]
    # 문단 번호 옮기기: 두 언어 모두, 요약도 두 언어 모두
    st.remap_segments("p1", {"s1": "s1", "s7": "s70", "s8": None})  # (요약의 근거는 mapping에 있는 번호만 남는다)
    assert "s70" in st.get_translations("p1") and "s70" in st.get_translations("p1", "en") and "s8" not in st.get_translations("p1")
    assert len(st.get_translations("p1")) == 49 and st.get_summary("p1", "en")["markdown"].endswith("[[s1]]")
    # 언어마다 따로 세운 옮기기 계획(by_lang)
    st.remap_segments("p1", {}, by_lang={"en": ({"s70": "s71"}, {"s72": ("Moved", "h72", "m")})})
    assert set(st.get_translations("p1", "en")) == {"s71", "s72"} and "s70" in st.get_translations("p1")
    st.clear_translations("p1", "en")
    assert st.translation_langs("p1") == ["ko"] and len(st.get_translations("p1")) == 49
    st.db.close()
    st = server.state.Storage(old)  # 다시 켜도 다시 만들지 않는다
    assert len(st.get_translations("p1")) == 49
    st.db.close()

    # 한국어 지시문은 예전 상수 그대로(캐시 열쇠도 그대로), 다른 언어 지시문에는 한국어가 없다
    names = ["TRANSLATE_SYSTEM", "TRANSLATE_RULES", "CC_TRANSLATE_OUTPUT", "TERMS_SYSTEM", "SUMMARY_SYSTEM", "SUMMARY_CC_SYSTEM", "QA_SYSTEM", "QA_CC_SYSTEM",
             "MULTI_QA_CC_SYSTEM", "EXPLAIN_INSTRUCTION", "REGION_DEFAULT_INSTRUCTION", "SELECTION_TRANSLATE_SYSTEM", "FOLDER_SYSTEM", "FOLDERS_SYSTEM",
             "METHODS_SYSTEM", "KO_PAIR_SYSTEM", "EN_PAIR_SYSTEM"]
    for n in names:
        assert prompts.get(n, "ko") is getattr(prompts, n), n
        en = prompts.get(n, "en")
        assert en != getattr(prompts, n) and not any("가" <= ch <= "힣" for ch in en) and "Korean" not in en and "<<" not in en.replace("<<<", ""), n
    assert prompts.PROMPT_VERSION == "2026-12-06.1"
    for h in langs.SUMMARY_HEADINGS["en"]:
        assert f"## {h}\n" in prompts.get("SUMMARY_SYSTEM", "en")
    assert ai.questions._lang_key("ko") == () and ai.questions._lang_key("en") == ("lang", "en")
    assert ai.texts._tag("ko", "summarize") == "이 논문을 지시한 형식에 따라 한국어로 요약해 주세요."
    settings = config.load_settings()
    assert langs.output_lang({**settings, "outputLanguage": "auto", "uiLanguage": "en"}) == "en"
    assert langs.output_lang({**settings, "outputLanguage": "ko", "uiLanguage": "en"}) == "ko"
    assert langs.output_lang({**settings, "outputLanguage": "en", "_lang": "ko"}) == "ko"
    assert ai.translation.translate_system({**settings, "engine": "claude_code", "_lang": "ko"}) == prompts.TRANSLATE_RULES + "\n\n" + prompts.CC_TRANSLATE_OUTPUT
    turn = ai.questions.build_user_turn("explain", {"selection": {"text": "x", "page": 2}}, "", "1. Intro", None, "en")[1]
    assert "[Current section] 1. Intro" in turn and prompts.get("EXPLAIN_INSTRUCTION", "en") in turn
    assert ai.questions.build_user_turn("explain", {"selection": {"text": "x", "page": 2}}, "", "1. Intro", None)[1].startswith("[현재 절] 1. Intro")

    # 원문 언어
    seg = lambda t: {"text": t, "translatable": True}  # noqa: E731
    assert langs.source_lang({"segments": [seg("The mass matrix is lumped by row summation.")]}) == "en"
    assert langs.source_lang({"segments": [seg("질량 행렬은 행 합으로 집중된다. FEM 모델을 쓴다.")]}) == "ko"
    assert langs.source_lang({"segments": [seg("質量行列は行和で集中化される。")]}) == "ja"
    assert langs.source_lang({"segments": []}) == "en"

    # 번역 점검: 깨끗한 영어 번역은 흠이 아니다(한국어로는 '영어가 남음'·'원문 그대로'로 걸린다)
    ko_src = {"kind": "text", "text": "질량 행렬은 행 합으로 집중된다."}
    good = "The mass matrix is lumped by row summation."
    assert not ai.flaws.flawed(ko_src, good, "en") and not ai.flaws.rejected(ko_src, good, "en")
    en_src = {"kind": "caption", "text": "Fig. 1. Example 1: Sub structured clamped beam with two parts."}
    assert ai.flaws.flawed(en_src, en_src["text"]) and not ai.flaws.flawed(en_src, en_src["text"], "en")
    assert ai.flaws.flawed(ko_src, "The mass </seg> matrix", "en")  # 꼬리표가 남은 것은 어느 언어든 흠
    assert ai.translation.parse_terms("질량 행렬 => mass matrix\n강성 => stiffness", "en") == {"질량 행렬": "mass matrix", "강성": "stiffness"}
    assert ai.translation.parse_terms("질량 행렬 => mass matrix") == {}  # 한국어 출력은 예전처럼 왼쪽이 영어인 줄만

    # 요약 제목: 영어 요약도 핵심 용어·엑셀 칸으로 읽는다
    en_md = {"markdown": "## One-line summary\n- Fast.\n## Key terms\n- **PCE**: expansion\n## Odd\n- x"}
    assert keywords.from_summary(en_md) == ["PCE"]
    parts = xlsx_export.split_summary(en_md, {})
    assert parts["한 줄 요약"] == "• Fast." and parts["핵심 용어"] == "• PCE: expansion" and "[Odd]" in parts["기타"], parts


def server_messages():
    """서버가 보여 주는 말(i18n.msg): 두 언어의 키·{자리}가 같고, 화면 언어를 따르며, 오류 code가 JSON에 실린다"""
    import asyncio
    import json
    import string

    from paperlens import ai, i18n
    from paperlens.ai import cc_engine
    from paperlens.library import chats

    def holes(text):
        return {f for _, f, _, _ in string.Formatter().parse(text) if f is not None}

    ko, en = i18n.MESSAGES["ko"], i18n.MESSAGES["en"]
    assert set(ko) == set(en), (set(ko) ^ set(en))
    for k in ko:
        assert holes(ko[k]) == holes(en[k]), k
        assert en[k].strip() and not any("가" <= ch <= "힣" for ch in en[k]), k
    cfg = config
    before = cfg.SETTINGS_PATH.read_bytes() if cfg.SETTINGS_PATH.exists() else None
    try:
        assert i18n.ui_lang() == "ko" and i18n.msg("paper.not_found") == "논문을 찾을 수 없습니다."  # '' = 한국어
        assert i18n.msg("translate.progress", done=3, total=9) == "번역 중… (3/9 문단)"
        assert chats.make_title(["Deep Learning", "Kalman Filter"]) == "Deep Learning과 Kalman Filter 비교"
        cfg.save_settings({"uiLanguage": "en"})
        assert i18n.ui_lang() == "en" and i18n.msg("paper.not_found") == "Paper not found."
        assert i18n.msg("translate.progress", done=3, total=9) == "Translating… (3/9 paragraphs)"
        assert chats.make_title(["Deep Learning", "Kalman Filter"]) == "Deep Learning vs. Kalman Filter"
        assert chats.make_title(["A", "B", "C"]) == "A and 2 more"
        assert cc_engine.model_aliases()[0] == {"id": "sonnet", "name": "Sonnet (latest)"}
        c = TestClient(server.app)
        r = c.post("/api/folders", json={"name": ""}, headers={"host": LOCAL, "x-paperlens": "1"})
        assert r.status_code == 400 and r.json() == {"error": "Enter a folder name."}, r.text  # code 없으면 예전 모양
        r = c.post("/api/folders", json={"name": "x"}, headers={"host": LOCAL})
        assert r.status_code == 403 and r.json() == {"error": "Request refused (missing header)."}, r.text
        cfg.save_settings({"uiLanguage": "ko"})
        assert i18n.msg("paper.not_found") == "논문을 찾을 수 없습니다."
    finally:
        if before is None:
            cfg.SETTINGS_PATH.unlink()
        else:
            cfg.SETTINGS_PATH.write_bytes(before)
    assert i18n.ui_lang() == "ko"
    # 오류 code: err(..., code)와 AIError(code=...)가 {"error", "code"}로 나간다(Claude CLI·설정 화면 정보는 부르지 않는다)
    try:
        server.errors.err(400, "x", "ai_setup")
    except server.errors.HTTPException as e:
        r = asyncio.run(server.errors.http_exc(None, e))
    assert r.status_code == 400 and json.loads(r.body) == {"error": "x", "code": "ai_setup"}
    r = asyncio.run(server.errors.ai_exc(None, ai.client.AIError("y", fatal=True, code=ai.client.SETUP)))
    assert r.status_code == 400 and json.loads(r.body) == {"error": "y", "code": "ai_setup"}
    r = asyncio.run(server.errors.ai_exc(None, ai.client.AIError("z")))
    assert json.loads(r.body) == {"error": "z"}
    assert server.errors._sse_error(ai.client.AIError("y", code=ai.client.SETUP)) == {"type": "error", "message": "y", "code": "ai_setup"}
    # Claude Code가 없거나 구독 로그인이 아니면 ai_setup(설정 화면으로 안내)
    real = cc_engine.status
    try:
        for st in ({"installed": False}, {"installed": True, "loggedIn": False, "path": "claude"}, {"installed": True, "loggedIn": True, "subscription": False, "authMethod": "api_key", "path": "claude"}):
            cc_engine.status = lambda *a, _st=st, **k: _st
            try:
                ai.client.ensure_subscription({})
                raise AssertionError(st)
            except ai.client.AIError as e:
                assert e.code == "ai_setup" and e.fatal, (st, e.code)
    finally:
        cc_engine.status = real
    assert cc_engine.classify_error("Please run /login").code == "ai_setup"
    assert cc_engine.classify_error("You've hit your session limit").code == ""
    # 작업(job)의 오류도 errorCode로(아래 로그의 traceback은 일부러 낸 오류)
    from paperlens.jobs import JobManager

    async def boom(job):
        raise ai.client.AIError("no", fatal=True, code=ai.client.SETUP)

    async def run_job():
        job = JobManager().start("t", "t", "t", boom)
        await job.task
        return job

    d = asyncio.run(run_job()).to_dict()
    assert d["status"] == "error" and d["errorCode"] == "ai_setup", d


def export():
    d = pymupdf.open()
    p = d.new_page(width=300, height=200)
    p.insert_text((20, 50), "Original English text", fontsize=11)
    p.insert_text((20, 150), "E = mc2", fontsize=11)
    path = Path(os.environ["PAPERLENS_DATA_DIR"]) / "t.pdf"
    d.save(path)
    page = {
        "page": 1,
        "covers": [[18, 38, 200, 56]],
        "imgs": [{"r": [20, 60, 80, 75], "p": 1, "clip": [0.06, 0.7, 0.3, 0.78]}],
        "runs": [{"f": "sans", "b": 0, "i": 0, "s": 11, "c": [20, 20, 20], "y": 50, "g": list("번역 글자"), "x": [20, 31, 37, 48, 59]}],
    }
    out = pymupdf.open(stream=pdf_export.build(path, [page]), filetype="pdf")
    text = out[0].get_text()
    assert "번역" in text and "글자" in text, text
    assert len(out[0].get_images()) == 1  # 수식 그림
    for bad in ([{"page": 9, "covers": [[0, 0, 1, 1]]}], "x", [{"page": 1, "covers": [[0, 0, float("inf"), 1]]}], [{**page, "runs": [{**page["runs"][0], "x": [1]}]}]):
        try:
            pdf_export.build(path, bad)
        except (ValueError, TypeError, KeyError):
            pass
        else:
            raise AssertionError(f"잘못된 입력을 받아들임: {bad!r:.80}")


def math_words():
    # 수식이 든 낱말(겹쳐 보기·번역 칸에서 원문 그림 하나로 보여 줄 것)
    from paperlens.analysis.rich_text import _math_words

    wide, keys = _math_words("In addition, n <sub>f</sub> n<sub>s</sub>(2n<m><sub>s</sub> − 1</m>) calculations to compute C<m><sup>T</sup> × Φ<sub>s</sub></m>, and")
    assert keys == ["nf", "ns(2ns−1)", "CT×Φs"], keys
    assert "<m>C<sup>T</sup> × Φ<sub>s</sub></m>, and" in wide and wide.count("<m>") == 3, wide
    assert _math_words("Smith<sup>a</sup> and Lee, Fig. 3")[1] == []


def drawn_glyph_inline_math():
    # 선 그림 기호(□)가 든 줄: 기호는 수식이고, 붙은 기울인 한 글자 변수와 '/'도 같은 수식 조각(교재 'p (x, t) = ρc u (x, t)', 'k = ω / c')
    def line(*parts):
        spans, x = [], 50.0
        for t, font, fl in parts:
            w = 4.0 * len(t)
            spans.append(common.Span(text=t, font=font, size=10, flags=fl, bbox=(x, 100, x + w, 110), origin=(x, 108)))
            x += w + (2.5 if t.endswith(" ") else 0)
        return rich_text.assemble_line(spans)[0]

    rm, it, g = ("Times-Roman", 0), ("Times-Italic", 0), ("Times-Roman", common.DRAWN_GLYPH)
    assert line(("where ", *rm), ("p", *it), (" ", *it), ("□", *g), ("x", *it), (",", *rm), ("t", *it), ("□", *g), (" ", *rm), ("□", *g), (" ", *rm), ("u", *it), (", and", *rm)) == "where <m>p □x,t□ □ u</m>, and"
    assert line(("and ", *rm), ("k", *it), (" ", *rm), ("□", *g), (" ", *rm), ("/", *rm), (" ", *rm), ("c", *it), (" is", *rm)) == "and <m>k □ / c</m> is"
    # 선 그림 기호가 없는 줄의 기울인 글자는 그대로 글('p is the pressure')
    assert line(("where ", *rm), ("p", *it), (" is the pressure", *rm)) == "where p is the pressure"


def cite_after_math():
    # 수식 바로 뒤에 띄어 쓴 참고문헌 번호는 수식 조각 밖에 둔다(링크가 되게). 연산자 뒤의 구간 '[1, 2]'는 수식 그대로
    def line(*parts):
        spans, x = [], 50.0
        for t, font in parts:
            w = 4.0 * len(t)
            spans.append(common.Span(text=t, font=font, size=8, flags=0, bbox=(x, 100, x + w, 108), origin=(x, 106)))
            x += w + (2.5 if t.endswith(" ") else 0)
        return rich_text.assemble_line(spans)[0]

    body, math = "Times-Roman", "STIXMath"
    assert line(("follows that ", body), ("K", math), (" ", body), ("[", body), ("7", body), ("].", body)) == "follows that <m>K</m> [7].", line(("follows that ", body), ("K", math), (" ", body), ("[", body), ("7", body), ("].", body))
    assert line(("spaces ", body), ("V", math), (" ", body), ("[2,17,19,33],", body), (" applied", body)) == "spaces <m>V</m> [2,17,19,33], applied"
    # 범위의 대시만 수식 글꼴인 번호(엘스비어 STIX '–')도 수식이 아니다
    assert line(("Existing literature ", body), ("[", body), ("15", body), ("–", math), ("26", body), ("] has shown", body)) == "Existing literature [15–26] has shown"
    assert "<m>x ∈ [1, 2]</m>" in line(("for ", body), ("x", math), (" ", body), ("∈", math), (" ", body), ("[1,", body), (" ", body), ("2]", body))
    # 닫는 괄호가 붙은 본문 쉼표('W(ξ), λ')는 두 수식을 가른다. 열린 괄호 안의 쉼표('f(x, y)')는 그대로 한 수식
    assert line(("density ", body), ("W", math), ("(", body), ("ξ", math), ("),", body), (" ", body), ("λ", math), (" is", body)) == "density <m>W(ξ)</m>, <m>λ</m> is"
    assert line(("pair ", body), ("f", math), ("(", body), ("x", math), (",", body), (" ", body), ("y", math), (")", body), (" is", body)) == "pair <m>f(x, y)</m> is"
    # 짝 전에 낱말이 오는 여는 괄호, '):', 숫자 뒤 쉼표는 문장 것이다. 'r = 1, 2'처럼 숫자가 이어지면 한 수식
    assert line(("as ", body), ("Ψ", math), (" ", body), ("(", body), ("Ghanem 1991)", body)) == "as <m>Ψ</m> (Ghanem 1991)"
    assert line(("was ", body), ("c = 0.66", math), (" ", body), ("(", body), ("∽30%", math), (" different)", body)) == "was <m>c = 0.66</m> (<m>∽30%</m> different)"
    assert line(("(", body), ("K", math), (", M", body), ("):", body), (" ", body), ("Φ", math), (" is", body)) == "(<m>K</m>, M): <m>Φ</m> is"
    assert line(("for P ", body), (">", math), (" 300,", body), (" ", body), ("𝒟(", math), ("P", body), (")", math), (" is", body)) == "for P <m>&gt; 300</m>, <m>𝒟(P)</m> is"
    assert "<m>r = 1, 2</m>" in line(("for ", body), ("r", math), (" = 1,", body), (" ", body), ("2", body), (" and", body))
    assert line(("Equation 5.45,", body), (" ", body), ("ω", math), (" = 1", body), (" holds", body)) == "Equation 5.45, <m>ω = 1</m> holds"
    # 줄 끝에서 짝 없이 끝나도 관계식이 숫자로 끝난 뒤의 괄호는 덧붙인 말
    assert line(("was ", body), ("c = 0.66", math), (" ", body), ("(", body), ("∽30%", math)) == "was <m>c = 0.66</m> (<m>∽30%</m>"
    # 수식 글꼴 대괄호의 여러 번호 인용과 뒤에 붙은 문장 괄호는 글이다
    assert line(("instance ", body), ("[", math), ("9, 13, 20–26", body), ("]", math), (")", body), (" (2)", body), (" or", body)) == "instance [9, 13, 20–26]) (2) or"
    # 수식 글꼴의 괄호가 산문(저자·연도 인용)을 감싸면 수식이 아니다: 연도가 수식 조각에 끌려 들어가면 인용 링크가 걸리지 않는다
    # (줄이 바뀌어 저자 이름이 앞 줄에 있어도 바깥 낱말로 본다). 수식 뒤의 괄호('d = {30, 50}')는 그대로
    assert line(("written as ", body), ("(", math), ("Pierce, 1989; Lighthill, 1978", body), (")", math), (" and", body)) == "written as (Pierce, 1989; Lighthill, 1978) and"
    assert line(("et al., 2004", body), (")", math), (". Concerning the", body)) == "et al., 2004). Concerning the"
    assert line(("Soize, C. ", body), ("(", math), ("2004", body), (")", math), (". “Random", body)) == "Soize, C. (2004). “Random"
    assert "<m>= {30, 50}</m>" in line(("value d ", body), ("=", math), (" ", body), ("{30", math), (", 50", body), ("}", math), (" in studies", body))
    # 문장 속 분수의 분모('∂Ŷ / ∂p_i'): 윗줄과 덜 겹쳐도 분자 바로 밑이면 그 줄에 붙는다(다음 줄 앞으로 가지 않는다)
    sp = lambda t, x0, y0, x1, y1, base, size=8.0, font=body: common.Span(text=t, font=font, size=size, flags=0, bbox=(x0, y0, x1, y1), origin=(x0, base))  # noqa: E731
    ln = lambda *spans: common.Line(bbox=(min(s.bbox[0] for s in spans), min(s.bbox[1] for s in spans), max(s.bbox[2] for s in spans), max(s.bbox[3] for s in spans)), spans=list(spans))  # noqa: E731
    rows = line_order._order_lines([
        ln(sp("it is easiest to determine ", 39, 419.1, 154, 426.5, 424.9), sp("∂Ŷ", 157.9, 416.9, 165.3, 422.1, 420.7, 6.0, math), sp(" and then", 178, 419.1, 220, 426.5, 424.9)),
        ln(sp("∂p", 159.5, 424.6, 165.5, 429.7, 428.4, 6.0, math)),
        ln(sp("parameter p, for i", 39, 430.1, 120, 437.5, 435.9)),
    ])
    assert len(rows) == 2 and "∂p" in rich_text.assemble_line(rows[0].spans)[1], [rich_text.assemble_line(r.spans)[1] for r in rows]
    # 위아래로 쌓인 본문 글꼴 글자(이항계수 '(d+p over p)')는 한 수식 조각이다
    rich = rich_text.assemble_line([sp("Card ", 100, 70.3, 130, 83.4, 80.4), sp("(", 168.3, 62.9, 174.2, 70.1, 80.4, font=math), sp("d", 175.5, 65.5, 179.7, 78.6, 75.6),
                             sp("+", 180.7, 69.3, 187.6, 76.5, 75.6, font=math), sp("p", 182.4, 75.1, 186.3, 88.1, 85.2), sp("p", 188.6, 65.5, 193.2, 78.6, 75.6),
                             sp(")", 194.6, 62.9, 200.5, 70.1, 80.4, font=math), sp(" [14].", 202.8, 70.3, 220.8, 83.4, 80.4)])[0]
    assert rich.count("<m>") == 1 and "d" in rich[rich.index("<m>"):rich.index("</m>")], rich
    # 큰 괄호 조각은 붙어 있는 글자의 줄로 간다(글자 상자가 위로 치우쳐 덜 겹쳐도). 그 줄 글자와 가로로 겹치는 윗줄에는 붙지 않는다
    rows = line_order._order_lines([
        ln(sp("from the random orthogonal basis. Therefore", 42.5, 497.0, 293.6, 504.9, 503.3)),
        ln(sp("{", 142.3, 498.7, 147.6, 509.8, 504.9, font=math)),
        ln(sp("points ξ =", 98, 506.1, 140.1, 515.7, 513.7), sp("ξ1, ξ2", 147.6, 506.1, 175, 515.7, 513.7)),
        ln(sp("[", 37.6, 556.5, 41.3, 563.7, 559.0, font=math)),
        ln(sp("U(x, y) − 1.5σ, where", 41.3, 561.5, 156.8, 574.9, 571.0)),
    ])
    texts = [rich_text.assemble_line(r.spans)[1] for r in rows]
    assert texts[0] == "from the random orthogonal basis. Therefore" and "{" in texts[1] and texts[2].startswith("["), texts
    # 근호 위 가로줄을 이어 그린 좁은 조각('ff] ff')은 뺀다(근호 안의 보통 글자는 그대로)
    bar = lambda x: common.Span(text="f", font="AdvP4C4E46", size=9.5, flags=0, bbox=(x, 202.2, x + 2.0, 211.7), origin=(x, 204.9), chars=((x, x + 2.0),))  # noqa: E731
    root = common.Span(text="√", font="AdvP4C4E74", size=9.5, flags=0, bbox=(358.4, 202.2, 366.1, 211.7), origin=(358.4, 204.9), chars=((358.4, 366.1),))
    kept = raw_lines._drop_radical_bars([common.Line(bbox=root.bbox, spans=[root]), common.Line(bbox=(366.1, 202.2, 372.1, 211.7), spans=[bar(366.1), bar(368.1), bar(370.1)]),
                                  ln(sp("−1", 366.1, 210.1, 378.7, 219.7, 217.5))])
    assert [common._line_text(l) for l in kept] == ["√", "−1"], [common._line_text(l) for l in kept]
    # STIX 수식 글꼴의 필기체 대문자(사용자 영역 글자)는 제 글자로('ℒ∞-norm'의 ℒ이 번역에서 빠지지 않게)
    assert font_maps._map_font_chars("", "ABCDEF+STIXMathCalligraphy-Regu") == "ℒℋ"
    # 다시 분석해 번호가 수식 밖으로 나오면 이미 있는 번역도 그렇게 고쳐 쓴다. 예전 번역이 원문과 달랐던 조각(빠뜨린 ’)은 그 차이 그대로 두고,
    # 이미 새 원문처럼 나눠 쓴 번역은 그대로
    from paperlens.analysis import migrate

    old = "much greater than 1 (d <m>≫ 1) [1]</m>, as <m>’</m> mentioned"
    new = "much greater than 1 (d <m>≫ 1</m>) [1], as <m>’</m> mentioned"
    assert migrate.transfer(old, new, "1보다 매우 큰 경우(d <m>≫ 1) [1]</m>로 해석") == "1보다 매우 큰 경우(d <m>≫ 1</m>) [1]로 해석"
    old, new = "with hyperparameters <m>(µ, σ) [27]</m>. For the model", "with hyperparameters <m>(µ, σ)</m> [27]. For the model"
    assert migrate.transfer(old, new, "하이퍼파라미터 <m>(µ, σ) [27]</m>로 특징지어진다.") == "하이퍼파라미터 <m>(µ, σ)</m> [27]로 특징지어진다."
    old, new = "important for c<m>i ≥ 100 [114]</m>. The literature", "important for c<m>i ≥ 100</m> [114]. The literature"
    assert migrate.transfer(old, new, "c<m>i ≥ 100</m>일 때 무시할 수 있다 [114].") == "c<m>i ≥ 100</m>일 때 무시할 수 있다 [114]."


def font_chars():
    # Elsevier Advent 수식 글꼴의 잘못 뽑힌 글자('='→'¼', '('→'ð')와 제어 문자
    from paperlens.analysis.font_maps import _map_font_chars

    assert _map_font_chars("Zð2Þ ¼ a þ b", "AGFFCH+AdvMacMthSyN") == "Z(2) = a + b"
    assert _map_font_chars("ð1Þ", "Times-Roman") == "ð1Þ"  # 다른 글꼴은 그대로(아이슬란드어 글자일 수 있다)
    assert _map_font_chars("a\x07b", "Times-Roman") == "a□b"
    # MathTime 2: '='→'D', '('→'.', ')'→'/' (같은 글자라도 다른 글꼴의 D·.·/는 그대로)
    assert _map_font_chars("D", "ABCDEF+MT2SYT") + _map_font_chars(".k/", "MT2MIS") == "=(k)"
    assert _map_font_chars("D.k/", "Times-Roman") == "D.k/"


def app_shortcuts():
    # 설치한 PaperLens 앱 찾기: 크롬이 시작 메뉴에 만드는 바로 가기(.lnk)를 읽는다. 다른 데이터 폴더(자동화용 크롬)의 앱은 쓰지 않는다
    import struct

    from paperlens import app_window

    def make_lnk(path: Path, target: str, args: str) -> None:
        base = target.encode("mbcs" if sys.platform == "win32" else "latin-1") + b"\0"
        info = struct.pack("<7I", 0, 0x1C, 1, 0x1C, 0x1C + 16, 0, 0x1C + 16 + len(base)) + bytes(16) + base + b"\0"
        info = struct.pack("<I", len(info)) + info[4:]
        head = struct.pack("<II", 0x4C, 0) + bytes(12) + struct.pack("<I", 0x02 | 0x20 | 0x80) + bytes(0x4C - 24)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(head + info + struct.pack("<H", len(args)) + args.encode("utf-16-le"))

    tmp = Path(tempfile.mkdtemp(prefix="paperlens-lnk-"))
    exe = tmp / "Chrome" / "chrome_proxy.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    programs = tmp / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Chrome 앱"
    make_lnk(programs / "PaperLens.lnk", str(exe), ' --user-data-dir="C:\\auto" --profile-directory=Default --app-id=aaaa')
    assert app_window.read_shortcut(programs / "PaperLens.lnk") == (str(exe), ' --user-data-dir="C:\\auto" --profile-directory=Default --app-id=aaaa')
    old = os.environ.get("APPDATA")
    os.environ["APPDATA"] = str(tmp)
    try:
        if sys.platform == "win32":
            assert app_window.find_app() is None  # 자동화용 크롬에 설치된 것뿐
            assert app_window.open_url("http://127.0.0.1:1/", browser_fallback=False) is False  # 앱이 없으면 브라우저 탭도 열지 않는다
            make_lnk(programs / "PaperLens (1).lnk", str(exe), " --profile-directory=Default --app-id=bbbb")
            assert app_window.find_app() == (str(exe), " --profile-directory=Default --app-id=bbbb")
    finally:
        os.environ["APPDATA"] = old or ""


def mime_types():
    # 레지스트리에 .mjs가 text/plain으로 등록된 PC에서도 pdf.js 부품은 자바스크립트로 보낸다
    import mimetypes

    mimetypes.add_type("text/plain", ".mjs")  # 그런 PC의 레지스트리를 흉내 낸다
    server.main.fix_mime_types()
    assert mimetypes.guess_type("pdf.worker.min.mjs")[0] == "text/javascript"
    assert mimetypes.guess_type("index.css")[0] == "text/css"


def claude_lookup():
    # 다른 프로그램이 HOME을 바꿔 둔 PC: 공식 설치 프로그램이 %HOME%\.local\bin 에 설치한다
    from paperlens.ai import cc_engine

    tmp = Path(tempfile.mkdtemp(prefix="paperlens-home-"))
    name = "claude.exe" if sys.platform == "win32" else "claude"
    exe = tmp / "spb" / ".local" / "bin" / name
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    keys = ("USERPROFILE", "HOME", "PATH", "LOCALAPPDATA", "APPDATA")
    old = {k: os.environ.get(k) for k in keys}
    os.environ.update(USERPROFILE=str(tmp / "user"), HOME=str(tmp / "spb"), PATH=str(tmp), LOCALAPPDATA=str(tmp), APPDATA=str(tmp))
    try:
        if sys.platform == "win32":
            assert cc_engine.find_claude() == str(exe)
            assert "$env:HOME" in cc_engine.ps_command(None, "auth login")
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def reanalyze_keeps_translations():
    # '다시 분석': 버려질 번역이 있으면 새 결과를 쓰지 않고 개수만 알린다(force면 바꾼다)
    import asyncio

    config.ensure_dirs()
    server.state.storage = server.state.Storage()  # 시작 작업(startup)이 하는 일
    d = pymupdf.open()
    p = d.new_page()
    for i, y in enumerate((80, 200, 320)):
        p.insert_textbox(pymupdf.Rect(72, y, 520, y + 80), f"Paragraph {i}: " + "The quick brown fox jumps over the lazy dog. " * 4, fontsize=11)
    pid = server.state.storage.add_paper(d.tobytes(), "t.pdf")[0]["id"]

    async def run(force=False):
        job = server.analyze_jobs.start_analysis(pid, force)
        await job.task
        assert job.status == "done", job.error
        return job.result

    async def main():
        await run()  # 처음 분석(예전 결과 없음)
        s = server.state.storage.load_structure(pid)
        segs = [g for g in s["segments"] if g.get("translatable")]
        assert segs, s["segments"]
        # 새 분석에는 없는 문단(빈 곳의 블록)과 그 번역을 넣어 둔다
        s["blocks"].append({"id": "b999", "page": 1, "bbox": [72, 700, 300, 712], "kind": "text"})
        ghost = {**segs[0], "id": "s999", "blocks": ["b999"], "text": "Ghost paragraph", "plain": "Ghost paragraph"}
        s["segments"].append(ghost)
        server.state.storage.save_structure(pid, s)
        server.state.storage.save_translations(pid, [(g["id"], ai.texts.src_hash(g), "번역", "", "") for g in segs + [ghost]])
        assert await run() == {"lost": 1}
        assert any(g["id"] == "s999" for g in server.state.storage.load_structure(pid)["segments"])  # 그대로 둠
        assert len(server.state.storage.get_translations(pid)) == len(segs) + 1 and server.state.storage.get_paper(pid)["status"] == "ready"
        r = await run(force=True)
        assert "pages" in r and r["stale"] == 0, r
        assert not any(g["id"] == "s999" for g in server.state.storage.load_structure(pid)["segments"])
        assert set(server.state.storage.get_translations(pid)) == {g["id"] for g in segs}
        # 원문 글이 달라진 문단의 번역은 '이전 번역'으로 옮기고, 그 수를 화면에 알린다(stale)
        s = server.state.storage.load_structure(pid)
        g0 = next(g for g in s["segments"] if g.get("translatable"))
        g0["text"] = g0["plain"] = "Older analyzer wording that no longer matches."
        server.state.storage.save_structure(pid, s)
        server.state.storage.save_translations(pid, [(g0["id"], ai.texts.src_hash(g0), "예전 번역", "", "")])
        r = await run()
        assert r.get("stale") == 1, r
        assert server.state.storage.get_translations(pid)[g0["id"]]["hash"].startswith("stale:")
        # 앱을 켤 때의 자동 재분석: '이전 번역'도 버려지게 되면 새 결과를 쓰지 않는다
        s = server.state.storage.load_structure(pid)
        s["blocks"].append({"id": "b999", "page": 1, "bbox": [72, 700, 300, 712], "kind": "text"})
        s["segments"].append(ghost)
        server.state.storage.save_structure(pid, s)
        server.state.storage.save_translations(pid, [("s999", "stale:" + "0" * 16, "이전 번역", "", "")])
        job = server.analyze_jobs.start_layout_upgrade(pid)
        await job.task
        assert job.status == "done" and "adopted" not in job.result, job.result
        assert any(g["id"] == "s999" for g in server.state.storage.load_structure(pid)["segments"])
        assert "s999" in server.state.storage.get_translations(pid)
        # 자동 갱신이 도는 동안 다시 분석하면 갱신은 그만둔다(나중에 끝난 갱신이 새 분석 결과를 덮지 않게)
        job = server.analyze_jobs.start_layout_upgrade(pid)
        await asyncio.sleep(0.05)
        r = await run(force=True)
        assert "pages" in r and job.status == "cancelled", (r, job.status, job.result)
        assert not any(g["id"] == "s999" for g in server.state.storage.load_structure(pid)["segments"])

    asyncio.run(main())

    # 분석하는 중에 앱을 끄면 '분석 중'으로 남는다(다음에 켤 때 이어서 분석한다). 분석 스레드도 바로 그만둔다
    from paperlens.analysis import analyze, common

    def endless(path, old=None, progress=None, cancelled=None, restored=None):
        end = time.time() + 20
        while time.time() < end:
            if cancelled():
                raise common.AnalysisCancelled()
            time.sleep(0.02)

    async def quit_app():
        job = server.analyze_jobs.start_analysis(pid)
        await asyncio.sleep(0.2)
        assert job.status == "running"

    real, analyze.analyze_for, t = analyze.analyze_for, endless, time.time()
    try:
        asyncio.run(quit_app())
    finally:
        analyze.analyze_for = real
    assert server.state.storage.get_paper(pid)["status"] == "analyzing" and time.time() - t < 5


def paper_title():
    # 큰 글자의 'Abstract'는 제목으로 잡지 않는다. 직접 고친 제목은 AI용 structure에도 들어가고, 다시 분석해도 남는다
    import asyncio

    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 90), "Abstract", fontsize=16)
    p.insert_textbox(pymupdf.Rect(72, 110, 520, 400), "We study the quick brown fox and the lazy dog in detail. " * 8, fontsize=10)
    pid = server.state.storage.add_paper(d.tobytes(), "Bayesian test.pdf")[0]["id"]

    async def analyze():
        job = server.analyze_jobs.start_analysis(pid, True)
        await job.task
        assert job.status == "done", job.error

    asyncio.run(analyze())
    assert server.state.storage.load_structure(pid)["title"] != "Abstract"
    assert server.state.storage.get_paper(pid)["title"] == "Bayesian test", server.state.storage.get_paper(pid)["title"]
    assert c.put(f"/api/papers/{pid}/title", json={"title": "Real title"}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음
    assert c.put(f"/api/papers/{pid}/title", json={"title": "   "}, headers=h).status_code == 400
    assert c.put("/api/papers/nope/title", json={"title": "x"}, headers=h).status_code == 404
    r = c.put(f"/api/papers/{pid}/title", json={"title": "  Bayesian  NVH metamodels "}, headers=h)
    assert r.status_code == 200 and r.json()["paper"]["title"] == "Bayesian NVH metamodels", r.text
    s = server.state.storage.load_structure(pid)
    assert s["title"] == "Bayesian NVH metamodels" and s["titleEdited"], s.get("title")
    asyncio.run(analyze())
    assert server.state.storage.get_paper(pid)["title"] == server.state.storage.load_structure(pid)["title"] == "Bayesian NVH metamodels"
    server.state.storage.delete_paper(pid)


def shown_translations():
    # 화면에 보일 번역: 제목·절 제목은 원문 그대로, 문단 앞 'Abstract'를 '초록'으로 옮긴 것은 원문 말로(저장된 번역은 그대로)
    sk = ai.texts.shown_ko
    assert sk({"kind": "title", "text": "Deep <i>nets</i>"}, "깊은 망") == "Deep <i>nets</i>"
    assert sk({"kind": "abstract", "plain": "Abstract: We propose"}, "<b>초록</b>: 우리는") == "Abstract 우리는"
    assert sk({"kind": "text", "plain": "Abstraction layers are"}, "초록 같은") == "초록 같은"  # 'Abstract'라는 말이 아니면 그대로
    # 모델이 넣은 꾸밈 태그는 빼고, 수식·첨자 태그는 그대로
    assert sk({"kind": "text", "plain": "the m-th"}, "<i>m</i>번째 <m>α<sub>m</sub></m>와 <b>ij</b>") == "m번째 <m>α<sub>m</sub></m>와 ij"
    ab = {"kind": "text", "plain": "A B S T R A C T In the early stages"}
    assert sk(ab, "차량 개발 초기") == "차량 개발 초기"  # 말을 빼고 옮겼으면 그대로
    assert sk(ab, "요약하면 차량") == "요약하면 차량"
    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    c = TestClient(server.app)
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Shown translation test", fontsize=11)
    pid = server.state.storage.add_paper(d.tobytes(), "shown.pdf")[0]["id"]
    segs = [
        {"id": "s1", "kind": "heading", "text": "1. Introduction", "plain": "1. Introduction", "translatable": True},
        {"id": "s2", "kind": "text", "text": "A B S T R A C T In the early stages", "plain": "A B S T R A C T In the early stages", "translatable": True},
    ]
    server.state.storage.save_structure(pid, {"segments": segs, "stats": {"translatableSegments": 2}})
    server.state.storage.save_translations(pid, [("s1", ai.texts.src_hash(segs[0]), "1. 서론", "", ""), ("s2", ai.texts.src_hash(segs[1]), "초록 차량 개발 초기", "", "")])
    r = c.get(f"/api/papers/{pid}/translations", headers={"host": LOCAL}).json()
    assert {k: v["ko"] for k, v in r["items"].items()} == {"s1": "1. Introduction", "s2": "ABSTRACT 차량 개발 초기"} and r["translated"] == 2, r
    assert server.state.storage.get_translations(pid)["s1"]["ko"] == "1. 서론"
    server.state.storage.delete_paper(pid)


def abstract_label_split():
    # 엘스비어 'A B S T R A C T'(아래 가로줄)가 초록과 한 상자로 잡히면 머리글을 떼고, 예전 번역은 '초록'만 떼어 나눠 담는다
    ln = lambda y, t, x0=202, x1=560: common.Line(bbox=(x0, y, x1, y + 11), spans=[common.Span(text=t, font="f", size=7, flags=0, bbox=(x0, y, x1, y + 11), origin=(x0, y + 7))])  # noqa: E731
    keep = common.Box(page=1, bbox=(202, 400, 560, 430), cls="text", lines=[ln(400, "Abstract text starts here"), ln(410, "and goes on.")])
    pr = common.PageRaw(1, 600, 800, 0, [common.Box(page=1, bbox=(202, 277, 560, 340), cls="text", lines=[ln(277, "A B S T R A C T"), ln(297, "In the early"), ln(307, "stages.", x1=300), ln(317, "The second", x0=210), ln(327, "one.")]), keep], [], [], 0, 0, True, 0)
    paragraphs._split_lead_label([pr])
    # 초록 안의 두 문단(앞 줄이 짧게 끝나고 다음 줄이 들여 쓰임)도 나눈다. 머리글 아래가 아닌 상자는 그대로
    assert [(b.cls, len(b.lines), b.bbox[1]) for b in pr.boxes] == [("section-header", 1, 277), ("text", 2, 297), ("text", 2, 317), ("text", 2, 400)], pr.boxes
    # 나뉜 문단의 번역은 문장 수대로 나눈다(문장 수가 어긋나면 나누지 않음)
    assert migrate.split_sentences("A b. C d. E f.", ["A b. C d.", " E f."], "가. 나. 다.") == ["가. 나.", "다."]
    assert migrate.split_sentences("A b. C d. E f.", ["A b. C d.", " E f."], "가. 나다.") is None
    blk = lambda i, y0, y1: {"id": i, "page": 1, "bbox": [202, y0, 560, y1]}  # noqa: E731
    o = {"id": "s1", "kind": "text", "text": "A B S T R A C T In the early stages.", "blocks": ["b1"], "translatable": True}
    old = {"segments": [o], "blocks": [blk("b1", 277, 330)]}
    h = {"id": "s1", "kind": "heading", "text": "Abstract", "blocks": ["b1"], "translatable": True}
    t = {"id": "s2", "kind": "text", "text": "In the early stages.", "blocks": ["b2"], "translatable": True}
    new = {"segments": [h, t], "blocks": [blk("b1", 277, 286), blk("b2", 297, 330)]}
    sh = ai.texts.src_hash
    res = migrate.plan(old, new, {"s1": "s1"}, {"s1": {"ko": "초록 차량 개발 초기.", "hash": sh(o)}}, sh)
    assert res["lost"] == res["stale"] == 0 and res["mapping"]["s1"] == "s2", res
    assert res["rows"] == {"s1": ("초록", sh(h), ""), "s2": ("차량 개발 초기.", sh(t), "")}, res["rows"]


def title_lead_split():
    # 1쪽 제목 상자 맨 위의 작은 줄(학회 이름)은 떼고, 제목 아래 작은 줄(부제일 수 있음)은 그대로
    ln = lambda y, t, s: common.Line(bbox=(50, y, 500, y + s), spans=[common.Span(text=t, font="f", size=s, flags=0, bbox=(50, y, 500, y + s), origin=(50, y + s))])  # noqa: E731
    conf, t1, t2 = ln(130, "X International Conference, EURODYN 2017", 12), ln(150, "Spectral stochastic finite element method", 17), ln(170, "of composites", 17)
    page = lambda *boxes: common.PageRaw(0, 600, 800, 0, list(boxes), [], [], 0, 0, True, 0)  # noqa: E731
    pr = page(common.Box(page=1, bbox=(50, 130, 500, 187), cls="text", lines=[conf, t1, t2]))
    paragraphs._split_title_lead([pr])
    assert [(b.cls, len(b.lines), b.bbox[1]) for b in pr.boxes] == [("text", 1, 130), ("text", 2, 150)], pr.boxes
    sub = page(common.Box(page=1, bbox=(50, 150, 500, 182), cls="title", lines=[t1, ln(170, "a subtitle", 12)]))
    paragraphs._split_title_lead([sub])
    assert len(sub.boxes) == 1
    # 그 쪽에서 가장 큰 글자의 상자가 아니면 그대로(본문 상자의 작은 첫 줄 등)
    body = page(common.Box(page=1, bbox=(50, 300, 500, 330), cls="text", lines=[ln(300, "small", 9), ln(312, "Body text", 11)]), common.Box(page=1, bbox=(50, 150, 500, 167), cls="title", lines=[t1]))
    paragraphs._split_title_lead([body])
    assert len(body.boxes) == 2


def korean_not_translated():
    # 한국어 논문: 이미 한국어인 문단은 번역하지 않는다(겹쳐 보기에서 일부만 AI가 다듬은 글로 덮여 섞여 보였다). 영어 캡션은 번역한다
    assert patterns.is_korean("모드확장법(modal expansion method)은 해석으로 구한 모드형상을 기저로 삼는다")
    assert not patterns.is_korean("Fig. 2 Representative mode shapes of the finite element model")
    assert not patterns.is_korean("Table 1 (표 1) Material properties and comparison with measured data")
    ln = lambda y, t: common.Line(bbox=(50, y, 500, y + 10), spans=[common.Span(text=t, font="f", size=10, flags=0, bbox=(50, y, 500, y + 10), origin=(50, y + 10))])  # noqa: E731
    pr = common.PageRaw(0, 600, 800, 0, [
        common.Box(page=1, bbox=(50, 100, 500, 130), cls="text", lines=[ln(100, "전동기의 방사소음은 전자기력이 유발한 구조 진동이 표면에서 음향으로 방사되어 발생한다."), ln(115, "이를 예측하기 위해 해석을 순차적으로 연계한다.")]),
        common.Box(page=1, bbox=(50, 300, 500, 310), cls="caption", lines=[ln(300, "Fig. 1 Sequential search strategies of the modes.")]),
    ], [], [], 0, 0, True, 0)
    res = postprocess.postprocess([pr], rich_text.Dehyphenator())
    assert [(s["kind"], s["translatable"]) for s in res["segments"]] == [("text", False), ("caption", True)], res["segments"]


def refs_without_heading():
    # 'References' 제목 글자가 비어 뽑힌 논문: 끝쪽에 '[3] Liu X, …'로 시작하는 상자가 셋 넘게 이어지면 참고문헌(번역하지 않음).
    # 같은 쪽 앞의 옆 단과 붙어 뽑힌 상자('Data availability [2] El Khatiri W, …')도. 본문의 '[12] Smith et al.'은 그대로 본문
    ln = lambda y, t: common.Line(bbox=(50, y, 500, y + 10), spans=[common.Span(text=t, font="f", size=10, flags=0, bbox=(50, y, 500, y + 10), origin=(50, y + 10))])  # noqa: E731
    box = lambda page, y, cls, t: common.Box(page=page, bbox=(50, y, 500, y + 10), cls=cls, lines=[ln(y, t)])  # noqa: E731
    p1 = common.PageRaw(0, 600, 800, 0, [box(1, 100, "text", "Earlier work [12] Smith et al. showed that the method is fast.")], [], [], 0, 0, True, 0)
    p2 = common.PageRaw(1, 600, 800, 0, [
        box(2, 600, "footnote", "Data availability [2] El Khatiri W, Cherif R. Experimental study."),
        box(2, 640, "text", ""),
        box(2, 680, "footnote", "[1] Liu Z, Gao D. Numerical framework."),
    ], [], [], 0, 0, True, 0)
    p3 = common.PageRaw(2, 600, 800, 0, [box(3, 60, "list-item", "[3] Liu X, Thompson D. Measurement."), box(3, 90, "list-item", "[4] Van der Seijs MV, De Klerk D. General framework.")], [], [], 0, 0, True, 0)
    res = postprocess.postprocess([p1, p2, p3], rich_text.Dehyphenator())
    kinds = [(s["kind"], s["translatable"]) for s in res["segments"] if s["text"]]
    assert kinds == [("text", True)] + [("reference", False)] * 4, kinds


def front_table_split():
    # SAE 논문: 레이아웃 모델이 1쪽 머리(논문 번호, 제목 16pt, 저자, 인용 줄)를 한 '표'로 잡으면 글자 크기별 글 상자로 나눠 제목을 찾는다
    ln = lambda y, t, s, x0=146, x1=500: common.Line(bbox=(x0, y, x1, y + s * 1.3), spans=[common.Span(text=t, font="f", size=s, flags=0, bbox=(x0, y, x1, y + s * 1.3), origin=(x0, y + s))])  # noqa: E731
    head = [ln(51, "2020-01-1572 Published 30 Sep 2020", 8.5, 386, 536), ln(73, "Uncertainty Quantification in Vibroacoustic", 16), ln(93, "Analysis of a Vehicle Body", 16)]
    who = [ln(142, "Johannes D. Schmid Technical University of Munich", 8.5), ln(163, "Marinus Luegmair BMW AG", 8.5), ln(203, "Citation: Schmid, J.D., Luegmair, M., “Uncertainty Quantification …”", 7)]
    body = [ln(260 + 12 * i, "Body text of the abstract goes on and on here.", 10, 54, 299) for i in range(8)]
    page = lambda *boxes: common.PageRaw(0, 612, 792, 0, list(boxes), [], [], 0, 0, True, 0)  # noqa: E731
    pr = page(common.Box(page=1, bbox=(146, 51, 536, 212), cls="table", lines=head + who), common.Box(page=1, bbox=(54, 260, 299, 360), cls="text", lines=body))
    paragraphs._split_front_table([pr])
    assert [(b.cls, len(b.lines), b.bbox[1]) for b in pr.boxes] == [("text", 1, 51), ("text", 2, 73), ("text", 2, 142), ("text", 1, 203), ("text", 8, 260)], pr.boxes
    res = postprocess.postprocess([pr], rich_text.Dehyphenator())
    kinds = [(s["kind"], s["plain"][:12]) for s in res["segments"]]
    assert kinds[:4] == [("meta", "2020-01-1572"), ("title", "Uncertainty "), ("authors", "Johannes D. "), ("meta", "Citation: Sc")], kinds
    # 칸이 나란한 진짜 표, 큰 글자가 없는 표는 그대로
    cells = page(common.Box(page=1, bbox=(146, 73, 536, 120), cls="table", lines=[ln(73, "Mode", 16, 146, 200), ln(73, "Frequency", 16, 300, 400), ln(100, "1", 16)]), common.Box(page=1, bbox=(54, 260, 299, 360), cls="text", lines=body))
    small = page(common.Box(page=1, bbox=(146, 73, 536, 120), cls="table", lines=[ln(73, "a", 10), ln(90, "b", 10)]), common.Box(page=1, bbox=(54, 260, 299, 360), cls="text", lines=body))
    for p in (cells, small):
        paragraphs._split_front_table([p])
        assert [b.cls for b in p.boxes] == ["table", "text"], p.boxes
    # 책갈피의 절 이름이 논문 제목 안에 들어 있어도 제목 문단이 아니라 그 절 제목에 잇는다
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page()
    doc.set_toc([[1, "Introduction", 1], [1, "Polynomial Chaos Expansion", 2]])
    seg = lambda i, k, p, t: {"id": i, "kind": k, "page": p, "plain": t}  # noqa: E731
    toc = outline.build_toc(doc, [seg("s1", "title", 1, "Analysis Using Generalized Polynomial Chaos Expansion"), seg("s2", "heading", 1, "Introduction"), seg("s3", "heading", 2, "Polynomial Chaos Expansion")])
    assert [t["seg"] for t in toc] == ["s2", "s3"], toc


def drop_cap_lines():
    # SAE 논문: 문단 첫 글자를 크게 쓴 줄(드롭 캡 'I', 42.9pt) 옆의 본문 줄들을 첨자로 붙여 낱말을 뒤섞지 않는다
    ln = lambda x0, y, t: common.Line(bbox=(x0, y, 299, y + 13.5), spans=[common.Span(text=t, font="f", size=10, flags=0, bbox=(x0, y, 299, y + 13.5), origin=(x0, y + 10))])  # noqa: E731
    cap = common.Line(bbox=(54, 268.4, 65.7, 320.3), spans=[common.Span(text="I", font="f", size=42.9, flags=0, bbox=(54, 268.4, 65.7, 320.3), origin=(54, 310.7))])
    texts = ["t is essential to include", "process in order to perform", "tions in the early design", "tainties are quantified using"]
    body = [ln(65.7, 277.8, texts[0]), ln(65.7, 289.3, texts[1]), ln(65.7, 300.8, texts[2]), ln(54, 312.3, texts[3])]
    out = line_order._order_lines(line_order._merge_script_lines([cap] + body))
    assert [rich_text.assemble_line(x.spans)[1] for x in out] == ["It is essential to include"] + texts[1:], [rich_text.assemble_line(x.spans)[1] for x in out]


def merge_layout_symbols_only():
    # 수식 없이 그림 글자(□)만 있는 문단도 원문 위치를 옮긴다(예전에는 'mb'가 없어 멈췄다)
    seg = lambda **kw: {"id": "s1", "kind": "text", "text": "Speed □ here", "page": 1, "translatable": True, **kw}  # noqa: E731
    old = {"segments": [seg(mb=[[1, 2, 3, 4]])], "blocks": []}
    new = {"segments": [seg(ub=[[5, 6, 7, 8]])], "blocks": []}
    reanalyze.merge_layout(old, new)
    assert old["segments"][0].get("ub") == [[5, 6, 7, 8]] and "mb" not in old["segments"][0], old


def folders():
    # 서재 폴더: 만들기·이름 바꾸기·넣고 빼기·지우기(지워도 논문은 남고 '폴더 없음'으로)
    import sqlite3

    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Folder test paper", fontsize=11)
    pid = server.state.storage.add_paper(d.tobytes(), "folder.pdf")[0]["id"]

    def listing():
        r = c.get("/api/papers", headers={"host": LOCAL}).json()
        return r["folders"], next(p for p in r["papers"] if p["id"] == pid)

    assert listing()[1]["folderId"] is None
    assert c.post("/api/folders", json={"name": "강화학습"}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음
    assert c.post("/api/folders", json={"name": "  "}, headers=h).status_code == 400
    r = c.post("/api/folders", json={"name": "  강화  학습 "}, headers=h)
    assert r.status_code == 200 and r.json()["folder"]["name"] == "강화 학습", r.text
    fid = r.json()["folder"]["id"]
    assert c.post("/api/folders", json={"name": "강화 학습"}, headers=h).status_code == 409
    other = c.post("/api/folders", json={"name": "Numerics"}, headers=h).json()["folder"]["id"]
    assert c.put(f"/api/folders/{other}", json={"name": "강화 학습"}, headers=h).status_code == 409
    assert c.put(f"/api/folders/{other}", json={"name": "numerics"}, headers=h).status_code == 200  # 대소문자만 바꾸기
    assert [f["name"] for f in listing()[0]] == ["강화 학습", "numerics"]  # 이름 차례가 아니라 만든 차례(새 폴더는 맨 뒤)
    # 넣기·옮기기·빼기
    assert c.put(f"/api/papers/{pid}/folder", json={"folder": 9999}, headers=h).status_code == 404
    assert c.put(f"/api/papers/{pid}/folder", json={"folder": "1"}, headers=h).status_code == 400
    assert c.put(f"/api/papers/{pid}/folder", json={"folder": fid}, headers=h).json()["paper"]["folderId"] == fid
    assert c.put(f"/api/papers/{pid}/folder", json={"folder": other}, headers=h).status_code == 200 and listing()[1]["folderId"] == other
    assert c.put(f"/api/papers/{pid}/folder", json={"folder": None}, headers=h).status_code == 200 and listing()[1]["folderId"] is None
    # 폴더를 지우면 논문은 '폴더 없음'으로 돌아간다
    c.put(f"/api/papers/{pid}/folder", json={"folder": fid}, headers=h)
    assert c.delete(f"/api/folders/{fid}", headers=h).json()["folders"] == [f for f in listing()[0] if f["id"] != fid]
    folders_now, p = listing()
    assert p["folderId"] is None and [f["id"] for f in folders_now] == [other]
    assert c.delete(f"/api/folders/{fid}", headers=h).status_code == 404
    # 읽음 상태: 처음은 안 읽음, 세 가지만 받는다
    assert p["readState"] == "unread"
    assert c.put(f"/api/papers/{pid}/read", json={"state": "done"}, headers=h).status_code == 400
    assert c.put(f"/api/papers/{pid}/read", json={"state": "read"}, headers={"host": LOCAL}).status_code == 403
    assert c.put(f"/api/papers/{pid}/read", json={"state": "reading"}, headers=h).json()["paper"]["readState"] == "reading"
    assert c.put(f"/api/papers/{pid}/read", json={"state": "read"}, headers=h).status_code == 200 and listing()[1]["readState"] == "read"
    assert c.put("/api/papers/nope/read", json={"state": "read"}, headers=h).status_code == 404
    # 폴더 차례: 새 폴더는 맨 뒤, 차례 바꾸기는 있는 폴더 전부를 겹치지 않게
    third = c.post("/api/folders", json={"name": "Acoustics"}, headers=h).json()["folder"]["id"]
    assert [f["id"] for f in listing()[0]] == [other, third]

    def order(ids, hd=h):
        return c.put("/api/folders/order", json={"ids": ids}, headers=hd)

    assert order([third, other], {"host": LOCAL}).status_code == 403  # 헤더 없음
    for bad in ([third], [third, other, other], [third, other, 9999], [third, "1"], [True, other], "x", None):
        assert order(bad).status_code == 400, bad
    r = order([third, other])
    assert r.status_code == 200 and [f["id"] for f in r.json()["folders"]] == [third, other] == [f["id"] for f in listing()[0]], r.text
    # 여러 폴더에 넣기: 폴더 차례로 돌려주고(겹친 번호는 하나로), 차례를 바꾸면 따라간다
    def put(body, hd=h, paper=pid):
        return c.put(f"/api/papers/{paper}/folders", json=body, headers=hd)

    assert put({"folders": [other, third, other]}).json()["paper"]["folderIds"] == [third, other]
    assert listing()[1]["folderIds"] == [third, other] and listing()[1]["folderId"] == third
    order([other, third])
    assert listing()[1]["folderIds"] == [other, third]
    for bad, status in (({"folders": [9999]}, 404), ({"folders": other}, 400), ({"folders": ["1"]}, 400), ({}, 400)):
        assert put(bad).status_code == status, bad
    assert listing()[1]["folderIds"] == [other, third]  # 틀린 요청은 바꾸지 않는다
    assert put({"folders": []}, {"host": LOCAL}).status_code == 403  # 헤더 없음
    assert put({"folders": []}, paper="nope").status_code == 404
    assert put({"folders": []}).json()["paper"]["folderIds"] == [] and pid in {p["id"] for p in server.state._papers_in("none")}
    # 예전 '폴더로 옮기기'는 그 폴더 하나만 남긴다
    put({"folders": [other, third]})
    assert c.put(f"/api/papers/{pid}/folder", json={"folder": third}, headers=h).json()["paper"]["folderIds"] == [third]
    # 두 폴더에 든 논문은 한 폴더를 지워도 다른 폴더에 남는다. 예전 칸(folder_id)에는 첫 폴더
    put({"folders": [third, other]})
    assert server.state.storage.q("SELECT folder_id FROM papers WHERE id=?", (pid,))[0]["folder_id"] == other
    assert c.delete(f"/api/folders/{third}", headers=h).status_code == 200
    assert listing()[1]["folderIds"] == [other] and not server.state.storage.q("SELECT 1 FROM paper_folders WHERE folder_id=?", (third,))
    ids_in = lambda f: {p["id"] for p in server.state._papers_in(f)}  # noqa: E731
    assert pid in ids_in(other) and pid not in ids_in("none") and pid not in ids_in("star")
    # 꼭 읽을 논문(별표): 읽음 상태와 따로. 읽으면 지우고, 안 읽음으로 돌려도 다시 생기지 않는다. 읽은 논문에 별표를 하면 안 읽음으로
    def star(body, hd=h, paper=pid):
        return c.put(f"/api/papers/{paper}/must-read", json=body, headers=hd)

    p = listing()[1]
    assert p["mustRead"] is False and p["readState"] == "read", p
    for bad in ({}, {"on": 1}, {"on": "true"}, {"on": None}):
        assert star(bad).status_code == 400, bad
    assert star({"on": True}, {"host": LOCAL}).status_code == 403  # 헤더 없음
    assert star({"on": True}, paper="nope").status_code == 404
    p = star({"on": True}).json()["paper"]
    assert p["mustRead"] is True and p["readState"] == "unread", p
    assert pid in ids_in("star")
    assert c.put(f"/api/papers/{pid}/read", json={"state": "reading"}, headers=h).json()["paper"]["mustRead"] is True
    assert c.put(f"/api/papers/{pid}/read", json={"state": "read"}, headers=h).json()["paper"]["mustRead"] is False
    assert c.put(f"/api/papers/{pid}/read", json={"state": "unread"}, headers=h).json()["paper"]["mustRead"] is False
    assert star({"on": True}).json()["paper"]["mustRead"] is True and star({"on": False}).json()["paper"]["mustRead"] is False
    assert pid not in ids_in("star")
    # 폴더 안의 폴더: 이름은 같은 부모 안에서만 겹치지 않게, 자기(하위 폴더) 안으로는 못 옮김, 폴더는 하위 폴더의 논문도 담는다
    top = c.post("/api/folders", json={"name": "2024"}, headers=h).json()["folder"]
    assert top["parentId"] is None and top["path"] == "2024", top
    assert c.post("/api/folders", json={"name": "x", "parent": 9999}, headers=h).status_code == 404
    assert c.post("/api/folders", json={"name": "x", "parent": "1"}, headers=h).status_code == 400
    kid = c.post("/api/folders", json={"name": "음향", "parent": top["id"]}, headers=h).json()["folder"]
    grand = c.post("/api/folders", json={"name": "2024", "parent": kid["id"]}, headers=h).json()["folder"]  # 다른 부모 안이면 같은 이름도 된다
    assert kid["parentId"] == top["id"] and kid["path"] == "2024 / 음향" and grand["path"] == "2024 / 음향 / 2024", (kid, grand)
    assert c.post("/api/folders", json={"name": "음향", "parent": top["id"]}, headers=h).status_code == 409
    assert c.post("/api/folders", json={"name": "2024"}, headers=h).status_code == 409
    assert c.put(f"/api/folders/{kid['id']}", json={"name": "Numerics"}, headers=h).status_code == 200  # 맨 위의 numerics와 부모가 다르다
    assert c.put(f"/api/folders/{kid['id']}", json={"name": "음향"}, headers=h).status_code == 200

    def move(fid, body, hd=h):
        return c.put(f"/api/folders/{fid}/parent", json=body, headers=hd)

    for bad in ({"parent": grand["id"]}, {"parent": kid["id"]}, {"parent": top["id"]}, {}, {"parent": "1"}):
        assert move(top["id"], bad).status_code == 400, bad  # 자기·하위 폴더 안으로, 옮길 곳 없음, 번호 아님
    assert move(top["id"], {"parent": None}, {"host": LOCAL}).status_code == 403  # 헤더 없음
    assert move(9999, {"parent": None}).status_code == 404 and move(top["id"], {"parent": 9999}).status_code == 404
    assert move(grand["id"], {"parent": None}).status_code == 409  # 맨 위에 '2024'가 이미 있음
    r = move(grand["id"], {"parent": top["id"]})  # 새 부모 안의 맨 뒤로
    assert r.status_code == 200 and [(f["id"], f["path"]) for f in r.json()["folders"] if f["parentId"] == top["id"]] == [(kid["id"], "2024 / 음향"), (grand["id"], "2024 / 2024")], r.text
    order([f["id"] for f in reversed(listing()[0])])  # 형제끼리의 차례도 차례 바꾸기로
    assert [f["id"] for f in listing()[0] if f["parentId"] == top["id"]] == [grand["id"], kid["id"]]
    assert move(grand["id"], {"parent": kid["id"]}).json()["folders"] == listing()[0] and server.state.storage.get_folder(grand["id"])["path"] == "2024 / 음향 / 2024"
    assert move(other, {"parent": kid["id"]}).status_code == 200 and move(other, {"parent": None}).status_code == 200  # 맨 위로 꺼내기
    put({"folders": [grand["id"]]})
    assert listing()[1]["folderIds"] == [grand["id"]]  # 논문의 폴더는 실제로 넣은 폴더만
    assert all(pid in ids_in(f) for f in (top["id"], kid["id"], grand["id"])) and pid not in ids_in(other) and pid not in ids_in("none")
    ch = c.post("/api/chats", json={"folder": top["id"]}, headers=h).json()["chat"]  # 이 폴더로 대화: 하위 폴더의 논문도
    assert [p["id"] for p in ch["papers"]] == [pid], ch
    three = {"folderId": kid["id"], "papers": [{"id": pid, "title": t, "removed": False, "missing": False} for t in "abc"]}
    assert server.routes.chats._auto_chat_title(three) == "2024 / 음향 · 논문 3편"
    three["folderId"] = other
    assert server.routes.chats._auto_chat_title(three) == "a 외 2편"  # 논문이 그 폴더에 없으면 폴더 이름을 쓰지 않는다
    assert "2024 / 음향 / 2024" in server.routes.export._summary_file([listing()[1]], True, "md").decode()  # 내보내기의 폴더 칸
    assert f'<folder id="{kid["id"]}" name="2024 / 음향">' in server.routes.suggestions._folders_text(server.state.storage.list_folders(), server.state.storage.list_papers(), set())
    # 지우면 하위 폴더도 지워지고 논문은 남는다
    assert c.delete(f"/api/folders/{top['id']}", headers=h).status_code == 200
    gone = {top["id"], kid["id"], grand["id"]}
    assert not gone & {f["id"] for f in listing()[0]} and not server.state.storage.q(f"SELECT 1 FROM paper_folders WHERE folder_id IN ({top['id']},{kid['id']},{grand['id']})")
    assert listing()[1]["folderIds"] == [] and pid in ids_in("none")
    c.delete(f"/api/chats/{ch['id']}", headers=h)
    # 폴더 칸이 없던 예전 DB: 칸만 더하고 자료는 그대로
    old = Path(os.environ["PAPERLENS_DATA_DIR"]) / "old.db"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE papers (id TEXT PRIMARY KEY, title TEXT, filename TEXT, pages INTEGER, size_bytes INTEGER, status TEXT, error TEXT,"
                " analysis_version INTEGER, added_at REAL, opened_at REAL, position_json TEXT, source_url TEXT)")
    con.execute("INSERT INTO papers VALUES ('abc123', '예전 논문', 'a.pdf', 3, 10, 'ready', NULL, 14, 1, 2, '{\"page\": 2}', '')")
    con.commit()
    con.close()
    p = server.state.Storage(old).get_paper("abc123")
    assert p["title"] == "예전 논문" and p["position"] == {"page": 2} and p["folderId"] is None and p["readState"] == "unread" and p["method"] is None and p["topKeywords"] is None, p
    assert p["authors"] is None and p["year"] is None, p
    # 논문 하나에 폴더 하나이던 DB: 든 폴더를 처음 한 번만 옮기고(없는 폴더는 버림), 폴더 차례는 예전 이름 차례
    old = Path(os.environ["PAPERLENS_DATA_DIR"]) / "old-folders.db"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, created_at REAL)")
    con.execute("CREATE TABLE papers (id TEXT PRIMARY KEY, title TEXT, filename TEXT, pages INTEGER, size_bytes INTEGER, status TEXT, error TEXT,"
                " analysis_version INTEGER, added_at REAL, opened_at REAL, position_json TEXT, source_url TEXT, folder_id INTEGER)")
    con.execute("CREATE UNIQUE INDEX idx_folders_name ON folders(name COLLATE NOCASE)")  # 예전의 모든 폴더에서 같은 이름 금지
    con.executemany("INSERT INTO folders VALUES (?,?,?)", [(1, "b", 1), (2, "A", 2)])
    con.executemany("INSERT INTO papers VALUES (?, 't', 'a.pdf', 1, 1, 'ready', NULL, 14, 1, 2, NULL, '', ?)", [("p1", 2), ("p2", None), ("p3", 99)])
    con.commit()
    con.close()
    st = server.state.Storage(old)
    assert [st.get_paper(x)["folderIds"] for x in ("p1", "p2", "p3")] == [[2], [], []]
    assert not any(p["mustRead"] for p in st.list_papers()) and [f["name"] for f in st.list_folders()] == ["A", "b"]
    st.db.close()
    st = server.state.Storage(old)  # 다시 켜도 그대로(겹친 줄 없음)
    assert [tuple(r) for r in st.q("SELECT paper_id, folder_id FROM paper_folders")] == [("p1", 2)]
    # 폴더 안의 폴더: 예전 폴더는 모두 맨 위, 이름 색인은 부모별로 바뀐다(다시 켜도 한 번만)
    assert [(f["parentId"], f["path"]) for f in st.list_folders()] == [(None, "A"), (None, "b")]
    assert {r["name"] for r in st.q("PRAGMA index_list(folders)")} >= {"idx_folders_parent_name"} and not st.q("PRAGMA index_info(idx_folders_name)")
    st.add_folder("b", 2)
    try:
        st.add_folder("B", 2)
        raise AssertionError("같은 부모 안의 같은 이름")
    except sqlite3.IntegrityError:
        pass
    st.set_paper_folders("p1", [])
    st.db.close()
    st = server.state.Storage(old)  # 뺀 폴더가 다시 켤 때 돌아오지 않는다
    assert st.get_paper("p1")["folderIds"] == [] and not st.q("SELECT 1 FROM paper_folders")
    st.db.close()


def summaries_xlsx():
    # 고른 논문들의 요약을 엑셀로: 논문 한 줄, 요약 항목 한 칸. 근거 표시는 쪽 번호로. AI는 부르지 않는다
    import io

    import openpyxl

    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}

    def add(text, title):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), text, fontsize=11)
        pid = server.state.storage.add_paper(d.tobytes(), "x.pdf")[0]["id"]
        server.state.storage.update_paper(pid, title=title, pages=7)
        return pid

    done = add("xlsx paper with summary", "=HYPERLINK(\"http://evil.example\")")
    blank = add("xlsx paper without summary", "요약 없는 논문")
    server.state.storage.save_structure(done, {"segments": [
        {"id": "s1", "page": 3, "kind": "text"}, {"id": "s2", "page": 5, "kind": "text"},
        {"id": "s0", "page": 1, "kind": "authors", "text": "Kim Lee<sup>a,*</sup>, Park Choi<sup>b</sup>"},
    ]})
    server.state.storage.save_summary(done, "m", {"citations": [{"n": 1, "seg": "s2", "page": 9, "quote": "q"}], "markdown": "\n".join([
        "# 논문 제목 요약", "", "## 한 줄 요약", "- 핵심 **문장**이다 [[s2,s1]].\x07", "", "## 방법론", "- 위 항목 [[c:1]]", "  - 아래 항목 [[s99]]",
        "## 한계점", "### 저자가 밝힌 한계", "- 표본이 적다 [[s1]]", "### AI 관찰 (논문 외 판단)", "- 없음", "## 새 항목", "- 처음 보는 제목",
    ])})
    fid = c.post("/api/folders", json={"name": "조사"}, headers=h).json()["folder"]["id"]
    c.put(f"/api/papers/{done}/folder", json={"folder": fid}, headers=h)

    def sheet(ids, status=200):
        r = c.post("/api/export/summaries", json={"ids": ids}, headers=h)
        assert r.status_code == status, r.text
        if status != 200:
            return None
        book = openpyxl.load_workbook(io.BytesIO(r.content))
        assert book.sheetnames == ["한눈에 보기", "자세히"], book.sheetnames
        ws = book["자세히"]
        rows = list(ws.iter_rows(values_only=True))
        return ws, rows[0], [dict(zip(rows[0], x)) for x in rows[1:]], book["한눈에 보기"]

    ws, head, rows, overview = sheet([done])
    assert [c.value for c in overview[1]] == ["제목", "저자", "한 줄 요약", "연구 질문", "핵심 아이디어"]
    assert overview["A2"].data_type == "s" and overview["C2"].value == "• 핵심 문장이다 (p.3, p.5)."
    assert "폴더" not in head and head[:3] == ("제목", "저자", "쪽수") and len(rows) == 1, (head, rows)
    r = rows[0]
    assert ws["A2"].data_type == "s" and r["제목"].startswith("=HYPERLINK"), ws["A2"].data_type  # 수식으로 실행되지 않는다
    assert r["저자"] == "Kim Lee, Park Choi" and r["쪽수"] == 7
    assert r["한 줄 요약"] == "• 핵심 문장이다 (p.3, p.5).", r["한 줄 요약"]  # 쪽 번호 차례, 제어 문자·** 제거
    assert r["방법론"] == "• 위 항목 (p.9)\n  – 아래 항목", r["방법론"]  # 쪽을 모르는 근거는 뺀다
    assert r["한계점"] == "[저자가 밝힌 한계]\n• 표본이 적다 (p.3)\n[AI 관찰 (논문 외 판단)]\n• 없음", r["한계점"]
    assert r["기타"] == "[새 항목]\n• 처음 보는 제목" and r["주요 결과"] is None
    # 폴더가 다른 논문을 함께 고르면 폴더 칸이 생긴다. 고른 논문만 들어간다
    _ws, head, rows, _o = sheet([done, blank, "없는번호"])
    assert "폴더" in head and len(rows) == 2, rows
    titled = {x["제목"]: x for x in rows}
    assert titled["요약 없는 논문"]["한 줄 요약"] == "(요약 없음)" and titled[r["제목"]]["폴더"] == "조사"
    # 두 폴더에 든 논문은 폴더 칸에 폴더 차례로 모두. 고른 논문들의 폴더가 모두 같으면 폴더 칸은 없다
    fid2 = c.post("/api/folders", json={"name": "검토"}, headers=h).json()["folder"]["id"]
    c.put(f"/api/papers/{done}/folders", json={"folders": [fid2, fid]}, headers=h)
    _ws, _head, rows, _o = sheet([done, blank])
    assert {x["제목"]: x["폴더"] for x in rows}[r["제목"]] == "조사, 검토", rows
    c.put(f"/api/papers/{blank}/folders", json={"folders": [fid, fid2]}, headers=h)
    assert "폴더" not in sheet([done, blank])[1]
    c.put(f"/api/papers/{blank}/folders", json={"folders": []}, headers=h)
    _ws, _head, rows, _o = sheet([blank])
    assert [x["제목"] for x in rows] == ["요약 없는 논문"]
    assert len(server.state.storage.list_papers()) > 2  # 서재의 나머지 논문은 들어가지 않았다
    sheet([], 400)
    sheet("all", 400)
    sheet([1, None], 400)
    sheet(["없는번호"], 404)
    assert c.post("/api/export/summaries", json={"ids": [done]}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음


def summaries_md():
    # 같은 요약을 Markdown 한 파일로(format: md): 논문마다 제목 → 서지 정보 → 요약 항목(SECTIONS 차례), UTF-8
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}

    def add(title, name):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), "md paper", fontsize=11)
        pid = server.state.storage.add_paper(d.tobytes(), name)[0]["id"]
        server.state.storage.update_paper(pid, title=title, pages=4)
        return pid

    pid = add("Deep *Nets* 한글 제목", "a_b.pdf")
    blank = add("요약 없는 md 논문", "b.pdf")
    server.state.storage.save_structure(pid, {"segments": [
        {"id": "s1", "page": 2, "kind": "text"}, {"id": "s0", "page": 1, "kind": "authors", "text": "Kim<sup>a</sup>, Lee"},
    ]})
    server.state.storage.save_summary(pid, "m", {"citations": [], "markdown": "\n".join([
        "# 제목", "## 방법론", "첫 **문단** [[s1]].", "둘째 문단.", "- 항목 하나", "  - 아래 항목", "- 항목 둘",
        "## 한 줄 요약", "- 요약이다.\x07", "## 한계점", "### AI 관찰 (논문 외 판단)", "- 없음",
    ])})
    fid = c.post("/api/folders", json={"name": "md 폴더"}, headers=h).json()["folder"]["id"]
    c.put(f"/api/papers/{blank}/folder", json={"folder": fid}, headers=h)

    def md(ids, fmt="md", status=200):
        r = c.post("/api/export/summaries", json={"ids": ids, "format": fmt}, headers=h)
        assert r.status_code == status, r.text
        if status == 200:
            assert r.headers["content-type"] == "text/markdown; charset=utf-8", r.headers["content-type"]
            return r.content.decode("utf-8")

    t = md([pid])
    assert t.startswith("# PaperLens 논문 요약\n\n논문 1편 · ") and t.count("\n---\n") == 1, t
    assert "## 1. Deep \\*Nets\\* 한글 제목\n\n- 저자: Kim, Lee\n- 쪽수: 4\n- 파일·출처: `a_b.pdf`\n\n### 한 줄 요약\n\n- 요약이다.\n" in t, t
    assert t.index("### 한 줄 요약") < t.index("### 방법론") < t.index("### 한계점"), t  # 요약에 쓴 차례가 아니라 엑셀 칸 차례
    assert "### 방법론\n\n첫 문단 (p.2).\n\n둘째 문단.\n\n- 항목 하나\n  - 아래 항목\n- 항목 둘\n" in t, t
    assert t.endswith("### 한계점\n\n#### AI 관찰 (논문 외 판단)\n\n- 없음\n"), t
    assert "\x07" not in t and "**" not in t and "[[" not in t and "폴더" not in t
    # 폴더가 다른 논문을 함께 고르면 서지 정보에 폴더가 들어가고, 맨 위에 차례가 생긴다. 요약 없는 논문은 제목만
    t = md([pid, blank])
    top = t.split("\n---\n")[0]  # 논문 차례는 서재 목록 차례
    assert ". Deep \\*Nets\\* 한글 제목\n" in top and ". 요약 없는 md 논문\n" in top and t.count("\n---\n") == 2, t
    assert " 요약 없는 md 논문\n\n- 폴더: md 폴더\n- 쪽수: 4\n- 파일·출처: `b.pdf`\n\n(요약 없음)\n" in t, t
    md([pid], "pdf", 400)
    md([pid], ["md"], 400)
    md([], "md", 400)
    # format이 없으면 지금처럼 엑셀
    r = c.post("/api/export/summaries", json={"ids": [pid]}, headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK" and "spreadsheetml" in r.headers["content-type"]


def export_headers_en():
    """영어 화면이면 내보내기 머리글·시트 이름·요약 칸 이름이 영어. 칸 내용은 어느 언어의 요약이든 같은 칸에"""
    import io

    import openpyxl

    cfg = config
    before = cfg.SETTINGS_PATH.read_bytes() if cfg.SETTINGS_PATH.exists() else None
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    def add(text, name):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), text, fontsize=11)
        return server.state.storage.add_paper(d.tobytes(), name)[0]["id"]

    pid, blank = add("english export paper", "en.pdf"), add("english export blank", "blank.pdf")
    server.state.storage.update_paper(pid, title="English export", pages=3)
    server.state.storage.save_structure(pid, {"segments": [{"id": "s1", "page": 2, "kind": "text"}]})
    server.state.storage.save_summary(pid, "m", {"citations": [], "markdown": "## 한 줄 요약\n- 요약 [[s1]].\n## 방법론\n- 방법"})
    try:
        cfg.save_settings({"uiLanguage": "en"})
        r = c.post("/api/export/summaries", json={"ids": [pid, blank]}, headers=h)
        book = openpyxl.load_workbook(io.BytesIO(r.content))
        assert book.sheetnames == ["Overview", "Details"], book.sheetnames
        assert [x.value for x in book["Overview"][1]] == ["Title", "Authors", "One-line summary", "Research question", "Key idea"]
        rows = list(book["Details"].iter_rows(values_only=True))
        head = rows[0]
        assert head[:3] == ("Title", "Authors", "Pages") and "Method" in head and "File / source" in head, head
        got = {x[0]: dict(zip(head, x)) for x in rows[1:]}
        assert got["English export"]["One-line summary"] == "• 요약 (p.2).", got
        assert "(no summary)" in got[server.state.storage.get_paper(blank)["title"]].values(), got
        t = c.post("/api/export/summaries", json={"ids": [pid], "format": "md"}, headers=h).content.decode("utf-8")
        assert t.startswith("# PaperLens paper summaries\n\n1 paper(s) · ") and "- Pages: 3\n- File / source: `en.pdf`" in t, t
        assert "### One-line summary\n\n- 요약 (p.2).\n" in t and "### Method\n" in t, t
    finally:
        if before is None:
            cfg.SETTINGS_PATH.unlink()
        else:
            cfg.SETTINGS_PATH.write_bytes(before)


def summaries_batch():
    # 요약 한꺼번에 만들기: 차례로 BATCH_PARALLEL편씩 동시에, 없는 논문만. 일반 오류는 건너뛰고, 한도 오류면 멈춘다. 만든 요약은 남는다
    import asyncio

    old_par, server.routes.summaries.BATCH_PARALLEL = server.routes.summaries.BATCH_PARALLEL, 2  # 시험에서는 두 편씩(차례와 멈춤을 보기 쉽게)
    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    st = server.state.storage
    fid = st.add_folder("묶음 시험")

    def add(title, ready=True, summary=False):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), "batch " + title, fontsize=11)
        pid = st.add_paper(d.tobytes(), "b.pdf")[0]["id"]
        st.update_paper(pid, title=title, status="ready" if ready else "analyzing")
        st.save_structure(pid, {"segments": []})
        st.set_paper_folders(pid, [fid])
        if summary:
            st.save_summary(pid, "m", {"markdown": "## 한 줄 요약\n- 있음", "citations": []})
        return pid

    # 서재 목록 차례(최근에 넣은 것부터)로 돈다
    add("한도 뒤")
    limit = add("한도")
    add("둘째")
    add("첫째")
    add("일반 오류")
    add("분석 중", ready=False)
    add("이미 있음", summary=True)

    calls, running, peak = [], 0, 0
    fail_limit = True

    async def fake(job, storage, paper, structure, settings):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        calls.append(paper["title"])
        try:
            if paper["title"] == "한도" and fail_limit:  # 함께 도는 '둘째'가 끝나기 전에
                raise ai.client.AIError("사용 한도에 도달했습니다", fatal=True)
            await asyncio.sleep(0.01)
            if paper["title"] == "일반 오류":
                raise ai.client.AIError("요약할 텍스트가 없습니다")
            if paper["title"] == "오래 걸림":
                await asyncio.sleep(30)
            storage.save_summary(paper["id"], "m", {"markdown": "## 한 줄 요약\n- 만듦", "citations": []})
        finally:
            running -= 1

    old = ai.summary.run_summary, ai.client.ensure_ready
    ai.summary.run_summary, ai.client.ensure_ready = fake, lambda s: None

    def titles_without():
        return {p["title"] for p in st.list_papers() if p["folderId"] == fid and not p["hasSummary"]}

    async def main():
        nonlocal fail_limit
        r = await server.routes.summaries.make_summaries({"folder": fid})
        job = server.state.jobs.jobs[r["job"]["id"]]
        assert (await server.routes.papers.list_papers())["batch"]["id"] == job.id and job.kind == "summary-batch"
        await job.task
        # 처음부터 차례로 두 편씩 돌아, '한도'에서 멈춘다(함께 돌던 '둘째'도 멈추고, 그 뒤 논문은 부르지 않음)
        assert calls == ["일반 오류", "첫째", "둘째", "한도"] and peak == 2, (calls, peak)
        assert job.status == "error" and "한도" in job.error and job.error.startswith("1편을 만들고"), job.error
        assert titles_without() == {"분석 중", "일반 오류", "둘째", "한도", "한도 뒤"}, titles_without()
        # 다시 누르면 없는 논문만 이어서: 일반 오류는 건너뛰고 끝까지
        fail_limit = False
        calls.clear()
        job = server.state.jobs.jobs[(await server.routes.summaries.make_summaries({"folder": fid}))["job"]["id"]]
        await job.task
        assert job.status == "done" and job.result["made"] == 3, (job.status, job.result)
        assert [f["title"] for f in job.result["failed"]] == ["일반 오류"], job.result
        assert titles_without() == {"분석 중", "일반 오류"}
        # 그만두기: 도는 요약도 멈추고 다음 논문으로 가지 않는다
        add("그 뒤")
        add("오래 걸림")
        calls.clear()
        job = server.state.jobs.jobs[(await server.routes.summaries.make_summaries({"folder": fid}))["job"]["id"]]
        while "오래 걸림" not in calls:
            await asyncio.sleep(0.01)
        server.state.jobs.cancel(job.id)
        await job.task
        n = len(calls)
        await asyncio.sleep(0.05)
        assert job.status == "cancelled" and len(calls) == n and "오래 걸림" in titles_without(), (job.status, calls)
        assert not [j for j in server.state.jobs.jobs.values() if j.kind == "summary" and j.status == "running"], "그만둔 뒤에도 요약이 돈다"
        # 더 만들 논문이 없으면 알린다
        none = st.add_folder("요약 없는 논문 없음")
        try:
            await server.routes.summaries.make_summaries({"folder": none})
        except server.errors.HTTPException as e:
            assert e.status_code == 400
        else:
            raise AssertionError("만들 논문이 없는데 시작함")

    try:
        asyncio.run(main())
    finally:
        ai.summary.run_summary, ai.client.ensure_ready = old
        server.routes.summaries.BATCH_PARALLEL = old_par
    assert st.get_summary(limit)


def upload_batch():
    # 여러 편을 올린 직후 '요약·번역 하기': 분석 중인 논문은 끝나기를 기다려 요약·번역하고, 분석이 끝난 논문은 기다리지 않고 함께 돈다. 분석 실패는 한 번만 알린다
    import asyncio

    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    st = server.state.storage

    def add(title, status):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), "upload " + title, fontsize=11)
        pid = st.add_paper(d.tobytes(), f"{title}.pdf")[0]["id"]
        st.update_paper(pid, title=title, status=status)
        if status == "ready":
            st.save_structure(pid, {"segments": []})
        return pid

    a, b, bad = add("A", "ready"), add("B", "analyzing"), add("C", "analyzing")
    add("D", "error")  # 처음부터 분석에 실패한 논문은 고르지 않는다
    calls = []

    async def fake_sum(job, storage, paper, structure, settings):
        calls.append(("요약", paper["title"]))
        storage.save_summary(paper["id"], "m", {"markdown": "## 한 줄 요약\n- 만듦", "citations": []})

    async def fake_tr(job, storage, paper, structure, settings, force=False, pages=None):
        calls.append(("번역", paper["title"]))
        await asyncio.sleep(0.05)
        if paper["title"] != "A":
            job.progress(3, 3, "실패 1개. 까닭: 혼잡")
            return {"translated": 2, "failed": 1, "skipped": 0}

    old = ai.summary.run_summary, ai.translation.run_translation, ai.client.ensure_ready
    ai.summary.run_summary, ai.translation.run_translation, ai.client.ensure_ready = fake_sum, fake_tr, lambda s: None

    async def main():
        r = await server.routes.summaries.make_summaries({"ids": [a, b, bad], "translate": True})
        job = server.state.jobs.jobs[r["job"]["id"]]
        await asyncio.sleep(0.2)
        assert calls == [("요약", "A"), ("번역", "A")], calls  # A는 요약·번역이 함께 돌고, B는 분석이 끝나기를 기다린다
        st.save_structure(b, {"segments": []})
        st.update_paper(b, title="B 진짜 제목", status="ready")
        st.update_paper(bad, status="error", error="분석 실패함")
        # 도는 동안 같은 요청은 받지 않는다
        try:
            await server.routes.summaries.make_summaries({"ids": [a], "translate": True})
        except server.errors.HTTPException as e:
            assert e.status_code == 409
        else:
            raise AssertionError("요약·번역 묶음이 겹쳐 시작됨")
        await job.task
        assert job.status == "done", job.error
        assert calls[:2] == [("요약", "A"), ("번역", "A")] and sorted(calls[2:]) == [("번역", "B 진짜 제목"), ("요약", "B 진짜 제목")], calls
        assert job.result["made"] == 2 and job.result["translated"] == 1, job.result
        # 못 한 문단이 있는 번역은 '했다'로 세지 않고 까닭을 알린다
        assert sorted(job.result["failed"], key=lambda f: f["title"]) == [{"title": "B 진짜 제목", "error": "실패 1개. 까닭: 혼잡"}, {"title": "C", "error": "분석 실패함"}], job.result
        assert job.title == "요약·번역 차례로 하기"
        assert job.kind == "summary-translate-batch" and job.paper_id == server.state.SUMMARY_BATCH  # 화면은 제목 대신 kind로 가린다

    try:
        asyncio.run(main())
    finally:
        ai.summary.run_summary, ai.translation.run_translation, ai.client.ensure_ready = old
    for pid in (a, b, bad):
        st.delete_paper(pid)


def extension_upload():
    # 크롬 확장 'PaperLens로 열기': chrome-extension:// 에서 온 요청은 PDF 올리기만 받고, 같은 PDF는 새로 만들지 않고 그 논문을 돌려준다
    config.ensure_dirs()
    server.state.storage = server.state.Storage()
    server.main._remote.update(host="", users=set())
    c = TestClient(server.app)
    ext = {"host": LOCAL, "x-paperlens": "1", "origin": "chrome-extension://abcdefghijklmnop"}
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Extension upload paper", fontsize=11)
    pdf = d.tobytes()
    started = []
    old = server.analyze_jobs.start_analysis
    server.analyze_jobs.start_analysis = lambda pid, force=False: started.append(pid) or types.SimpleNamespace(to_dict=lambda: {"id": "j"})
    try:
        up = lambda h: c.post("/api/papers", headers=h, files={"file": ("x.pdf", pdf, "application/pdf")}, data={"source_url": "https://pub.example/x.pdf"})  # noqa: E731
        r = up(ext)
        assert r.status_code == 200 and r.json()["created"] is True, r.text
        pid = r.json()["paper"]["id"]
        assert r.json()["paper"]["sourceUrl"] == "https://pub.example/x.pdf"
        r = up(ext)
        assert r.status_code == 200 and r.json()["created"] is False and r.json()["paper"]["id"] == pid and started == [pid], r.text
        assert up({k: v for k, v in ext.items() if k != "x-paperlens"}).status_code == 403  # 헤더는 여전히 꼭 있어야 함
        assert up({**ext, "origin": "https://evil.example"}).status_code == 403  # 웹사이트는 막힘
        assert c.put(f"/api/papers/{pid}/read", headers=ext, json={"state": "read"}).status_code == 403  # 다른 API는 막힘
        assert c.delete(f"/api/papers/{pid}", headers=ext).status_code == 403
        # open_in_app=1이면 설치한 앱 창에서 연다. 앱이 없으면 opened=False(확장이 탭으로 연다). 보통 올리기는 앱을 열지 않는다
        opened, app_ok, old_open = [], [True], app_window.open_url
        app_window.open_url = lambda u, browser_fallback=True: app_ok[0] and not browser_fallback and not opened.append(u)
        app = lambda: c.post("/api/papers", headers=ext, files={"file": ("x.pdf", pdf, "application/pdf")}, data={"open_in_app": "1"})  # noqa: E731
        assert app().json()["opened"] is True and opened == [f"http://{config.HOST}:{config.PORT}/#/paper/{pid}"]
        assert up(ext).json()["opened"] is False and len(opened) == 1
        app_ok[0] = False  # 앱이 없으면
        assert app().json()["opened"] is False and len(opened) == 1
        app_window.open_url = old_open
    finally:
        server.analyze_jobs.start_analysis = old
    server.state.storage.delete_paper(pid)


def paper_keywords():
    # 서재 목록의 키워드: 논문에 적힌 것 → PDF 문서 정보 → 요약의 '핵심 용어'. AI는 부르지 않는다
    import json

    config.ensure_dirs()
    st = server.state.Storage()

    def add(lines=(), meta=None):
        d = pymupdf.open()
        p = d.new_page()
        for i, t in enumerate(lines):
            p.insert_text((60, 72 + 14 * i), t, fontsize=10)
        if meta:
            d.set_metadata({"keywords": meta})
        return st.add_paper(d.tobytes(), f"kw{len(st.list_papers())}.pdf")[0]["id"]

    def words(pid):
        p = next(x for x in st.list_papers() if x["id"] == pid)
        return p["keywords"], p["keywordsFrom"]

    def seg(text, bid="b1-1"):
        return {"id": "s1", "kind": "keywords", "page": 1, "text": text, "blocks": [bid]}

    plain = add(["plain"])
    st.save_structure(plain, {"segments": [seg("Keywords: Alpha;  Beta beta ; alpha; Number(s): 47.3; 10.1000/xyz.1; 2024")]})
    assert words(plain) == (["Alpha", "Beta beta"], "paper"), words(plain)
    # 'A R T I C L E I N F O Keywords:' 아래 한 줄에 하나씩(구분 기호 없음): PDF에서 줄을 다시 읽는다. 넘어온 줄은 앞에 붙인다
    lines = add(["A R T I C L E I N F O", "Keywords:", "Proper orthogonal", "decomposition", "Polynomial chaos", "Acoustic waves"])
    st.save_structure(lines, {
        "segments": [seg("A R T I C L E I N F O Keywords: Proper orthogonal decomposition Polynomial chaos Acoustic waves")],
        "blocks": [{"id": "b1-1", "page": 1, "bbox": [50, 55, 300, 150]}],
    })
    assert words(lines) == (["Proper orthogonal decomposition", "Polynomial chaos", "Acoustic waves"], "paper"), words(lines)
    meta = add(["meta"], meta="Gamma, Delta")
    st.save_structure(meta, {"segments": [{"id": "s1", "kind": "text", "page": 1, "text": "Keywords: not this"}]})
    assert words(meta) == (["Gamma", "Delta"], "paper"), words(meta)
    # 논문에 키워드가 없으면 요약의 '핵심 용어'에서 굵은 글씨만
    summed = add(["summed"])
    st.save_structure(summed, {"segments": []})
    assert words(summed) == ([], None)
    st.save_summary(summed, "m", {"markdown": "## 핵심 아이디어\n- **아님**: x\n## 핵심 용어\n- **PCE (Polynomial Chaos Expansion)**: 설명 [[s1]]\n- **LOO error:** 설명\n- 굵은 글씨 없음\n## 다른 항목\n- **아님**: y"})
    assert words(summed) == (["PCE (Polynomial Chaos Expansion)", "LOO error"], "summary"), words(summed)
    assert words(add(["analyzing"])) == ([], None)  # 아직 분석 중(structure.json 없음)
    # 적어 둔 키워드는 분석 결과가 바뀌면 다시 구한다
    cache = st.structure_path(plain).with_name("keywords.json")
    assert json.loads(cache.read_text(encoding="utf-8"))["keywords"] == ["Alpha", "Beta beta"]
    st.save_structure(plain, {"segments": [seg("Index Terms—Gamma ray; Delta")]})
    assert words(plain) == (["Gamma ray", "Delta"], "paper"), words(plain)
    # 서재 줄에는 두 줄만 보이므로 중요한 것부터: 제목에 나오는 것, 그다음 본문에 자주 나오는 것(복수형·하이픈·괄호 속 이름도 같게), 같으면 적힌 차례
    st.save_structure(plain, {"segments": [
        seg("Keywords: Acoustics; Uncertainty quantification; PCE (polynomial chaos expansion); Fluid–structure interaction; Zeta"),
        {"id": "s2", "kind": "title", "page": 1, "text": "Polynomial chaos expansions for waves"},
        {"id": "s3", "kind": "text", "page": 1, "text": "Fluid-structure interactions matter. Fluid structure interaction again. Uncertainty quantification."},
        {"id": "s4", "kind": "reference", "page": 9, "text": "Acoustics Acoustics Acoustics"},
    ]})
    assert words(plain)[0] == ["PCE (polynomial chaos expansion)", "Fluid–structure interaction", "Uncertainty quantification", "Acoustics", "Zeta"], words(plain)


def journal_names():
    # 서재 검색의 학술지 이름: PDF에서 AI 없이(XMP → ScienceDirect 머리 → 서지 줄 → SAE 번호 → subject 약어), 확실하지 않으면 ""
    from paperlens.library import journal

    def pdf(*pages, subject="", xmp=""):
        d = pymupdf.open()
        for lines in pages:
            p = d.new_page()
            for i, t in enumerate(lines):
                p.insert_text((60, 72 + 14 * i), t, fontsize=10)
        if subject:
            d.set_metadata({"subject": subject})
        if xmp:
            d.set_xml_metadata(xmp)
        return d

    body = [f"body line {i}" for i in range(30)]
    name = lambda d: journal.from_pdf(d)[0]
    xmp = '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/"><prism:publicationName>Applied Acoustics</prism:publicationName></rdf:Description></rdf:RDF></x:xmpmeta>'
    assert name(pdf(["Title"], xmp=xmp)) == "Applied Acoustics"
    assert name(pdf(["Contents lists available at ScienceDirect", "Probabilistic Engineering Mechanics", "journal homepage: www.elsevier.com"])) == "Probabilistic Engineering Mechanics"
    # 여러 줄로 나뉜 대문자 이름, 다음 줄로 이어지는 권·호
    assert name(pdf(["JOURNAL OF", "SOUND AND", "VIBRATION", "Journal of Sound and Vibration 288 (2005) 669–699", "Title"] + body)) == "Journal of Sound and Vibration"
    assert name(pdf(["OPEN ACCESS", "Journal of Theoretical and Computational Acoustics", "Vol. 32, No. 1 (2024) 2340005"] + body)) == "Journal of Theoretical and Computational Acoustics"
    assert name(pdf(["2020-01-1572", "Published 30 Sep 2020", "Title"])) == "SAE Technical Paper"
    assert name(pdf(["Title"], subject="J. Acoust. Soc. Am..2025.158:84")) == "J. Acoust. Soc. Am."
    # 1쪽 밖의 머리글은 두 쪽에 나와야, 본문 속 참고문헌 꼴 줄은 쓰지 않는다
    ref = body[:15] + ["Journal of Sound and Vibration 288 (2005) 669–699"] + body[15:]
    assert name(pdf(["Draft title"] + body, ref, ref)) == ""
    head = ["X. Kim et al. / Applied Mathematical Modelling 77 (2020) 1273–1293"] + body
    assert name(pdf(["Title"] + body, head, head)) == "Applied Mathematical Modelling"
    assert name(pdf(["Title"] + body, head)) == ""
    # 논문에 함께 적힌 약어(낱말마다 첫 글자가 같고 글자가 차례로 든 것), 약어로만 잡혔으면 본문의 풀네임
    assert journal.from_pdf(pdf(["INTERNATIONAL JOURNAL FOR NUMERICAL METHODS IN ENGINEERING", "Int. J. Numer. Meth. Engng 2015; 103:79–93", "A. A. Smith"] + body)) == ("International Journal for Numerical Methods in Engineering", "Int. J. Numer. Meth. Engng")
    assert journal.from_pdf(pdf(["Title", "Paper of the Journal of Engineering Mechanics."], subject="J. Eng. Mech..2015.141:04014145")) == ("Journal of Engineering Mechanics", "J. Eng. Mech.")
    assert journal.from_pdf(pdf(["Contents lists available at ScienceDirect", "Applied Acoustics", "journal homepage: x", "A. A. Kim"])) == ("Applied Acoustics", "")  # 저자 머리글자는 약어가 아님
    # 서재 목록이 처음 열 때 찾아 적어 둔다
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    pid = st.add_paper(pdf(["2020-01-1571", "Published 30 Sep 2020"]).tobytes(), "sae.pdf")[0]["id"]
    st.update_paper(pid, status="ready")
    c = TestClient(server.app)
    got = next(p for p in c.get("/api/papers", headers={"host": LOCAL}).json()["papers"] if p["id"] == pid)
    assert got["journal"] == "SAE Technical Paper" and got["journalAbbr"] == "" and st.get_paper(pid)["journal"] == "SAE Technical Paper"
    st.delete_paper(pid)


def folder_suggestion():
    # 'PaperLens 제안': 논문·폴더(든 논문 제목과 키워드)를 AI에 보내 폴더 하나를 고른다. 옮기지는 않는다. 진짜 AI 대신 가짜
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    for f in st.list_folders():
        st.delete_folder(f["id"])

    def add(title, kw=None):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), "suggest " + title, fontsize=11)
        pid = st.add_paper(d.tobytes(), "s.pdf")[0]["id"]
        st.update_paper(pid, title=title)
        segs = [{"id": "s1", "kind": "abstract", "page": 1, "text": "We study <i>acoustic</i> waves.", "plain": "We study acoustic waves."}]
        if kw:
            segs.append({"id": "s2", "kind": "keywords", "page": 1, "text": "Keywords: " + kw})
        st.save_structure(pid, {"segments": segs})
        return pid

    me = add("Wave paper", "Helmholtz equation; Acoustics")
    other = add("Old acoustics paper", "Scattering; Acoustics")
    assert c.post(f"/api/papers/{me}/folder-suggestion", headers=h).status_code == 400  # 폴더가 없음
    acoustic = c.post("/api/folders", json={"name": '음향 "해석"'}, headers=h).json()["folder"]["id"]
    learning = c.post("/api/folders", json={"name": "강화 학습"}, headers=h).json()["folder"]["id"]
    c.put(f"/api/papers/{other}/folder", json={"folder": acoustic}, headers=h)

    sent = []
    answer = {"text": ""}

    async def fake_run(exe, model, effort, system, user_text, images=None, timeout=900, tag=""):
        sent.append((model, system, user_text))
        if answer["text"] == "LOGIN":
            raise ai.cc_engine.CCError("Claude Code에 로그인되어 있지 않습니다.", fatal=True)
        text = answer["text"](user_text) if callable(answer["text"]) else answer["text"]
        return text, {"input": 10, "output": 5, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0}, "claude-haiku"

    old = ai.cc_engine.run, ai.cc_engine.require_ready
    ai.cc_engine.run, ai.cc_engine.require_ready = fake_run, lambda path="": "claude"
    try:
        def ask(text, status=200):
            answer["text"] = text
            r = c.post(f"/api/papers/{me}/folder-suggestion", headers=h)
            assert r.status_code == status, r.text
            return r.json()

        got = ask(f'알겠습니다.\n{{"folder": {acoustic}, "reason": "음향 논문과 주제가 같다."}}')
        assert got == {"folder": acoustic, "reason": "음향 논문과 주제가 같다."}, got
        model, system, text = sent[-1]
        assert model == "haiku" and "JSON" in system
        assert "Title: Wave paper" in text and "Keywords: Acoustics; Helmholtz equation" in text and "Abstract (start): We study acoustic waves." in text, text
        assert f'<folder id="{acoustic}" name="음향 \'해석\'">' in text and "- Old acoustics paper (keywords: Acoustics, Scattering)" in text, text
        assert f'<folder id="{learning}" name="강화 학습">\n(no papers yet)' in text, text
        assert st.get_paper(me)["folderId"] is None  # 제안만 하고 옮기지는 않는다
        assert ask(f'{{"folder": "{learning}", "reason": "x"}}')["folder"] == learning
        assert ask('{"folder": 99999, "reason": "없는 폴더"}')["folder"] is None  # 없는 폴더를 지어내면 '맞는 폴더 없음'
        assert ask('{"folder": null, "reason": "맞는 폴더가 없다."}') == {"folder": None, "reason": "맞는 폴더가 없다."}
        assert "읽지 못했습니다" in ask("모르겠습니다", 502)["error"]
        assert "로그인" in ask("LOGIN", 502)["error"]
        assert c.post(f"/api/papers/{me}/folder-suggestion", headers={"host": LOCAL}).status_code == 403  # 헤더 없음
        assert c.post("/api/papers/0123456789abcdef0123/folder-suggestion", headers=h).status_code == 404
        assert [(u["task"], u["model"], u["calls"]) for u in st.usage_summary(me)["items"]] == [("folder", "claude-haiku", 5)]  # 답을 받은 5번(읽지 못한 답도 사용량은 쓴다)

        # 한꺼번에('폴더 없음'의 '폴더 제안 받기'): 여러 편을 한 번에 묻는다. 시험에서는 2편씩 나눠 묻게 줄인다
        import json
        import re

        third = add("Learning paper", "Reinforcement learning")
        lost = add("Lost paper")
        server.routes.suggestions.FOLDER_BATCH = 2
        calls = {"n": 0, "fail_at": 0}

        def batch_answer(text):
            calls["n"] += 1
            if calls["n"] == calls["fail_at"]:
                return "모르겠습니다"
            items = [
                {"paper": int(n), "folder": str(learning) if "Learning" in t else (acoustic if "Wave" in t else None), "reason": t}
                for n, t in re.findall(r'<paper n="(\d+)">\nTitle: (.+)', text)
                if "Lost" not in t  # 이 논문은 답에서 빠뜨린다
            ]
            return json.dumps({"suggestions": [*items, {"paper": 99, "folder": acoustic}, "x"]})

        def ask_all(ids, status=200):
            answer["text"] = batch_answer
            r = c.post("/api/folder-suggestions", json={"ids": ids}, headers=h)
            assert r.status_code == status, r.text
            return r.json()

        before = len(sent)
        got = ask_all([me, third, lost, "없는번호"])
        assert got == {"suggestions": {me: {"folder": acoustic, "reason": "Wave paper"}, third: {"folder": learning, "reason": "Learning paper"}}}, got
        assert len(sent) - before == 2  # 3편을 2편씩: 두 번
        model, system, text = sent[-1]
        assert model == "haiku" and '"suggestions"' in system and text.startswith('<papers>\n<paper n="1">\nTitle: '), text
        assert "- Old acoustics paper" in text and "Abstract (start): We study acoustic waves." in "\n".join(x[2] for x in sent[before:])
        assert all(st.get_paper(x)["folderId"] is None for x in (me, third, lost))  # 옮기지는 않는다
        assert st.q("SELECT COUNT(*) n FROM usage_log WHERE paper_id='' AND task='folder'")[0]["n"] == 2  # 논문 하나에 붙이지 않는다
        # 두 번째 묶음에서 실패하면 받은 데까지 돌려주고 알린다. 첫 묶음부터 실패하면 오류
        calls.update(n=0, fail_at=2)
        got = ask_all([me, third, lost])
        assert list(got["suggestions"]) == [third] and "1편까지 제안을 받고 멈췄습니다" in got["error"], got  # 첫 묶음(최근 것부터: lost, third)
        calls.update(n=0, fail_at=1)
        assert "읽지 못했습니다" in ask_all([me, third, lost], 502)["error"]
        ask_all([], 400)
        ask_all("all", 400)
        ask_all(["없는번호"], 404)
        assert c.post("/api/folder-suggestions", json={"ids": [me]}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음

        # 서재 줄 한 줄(핵심 방법 이름 + AI가 고른 키워드 한두 개): 분석이 끝났고 아직 없는 논문만 묶어 묻는다. 답에 빠진 논문은 적지 않아 다음에 다시 묻는다
        was = {x: st.get_paper(x)["status"] for x in (me, third, lost, other)}  # 뒤의 시험이 같은 논문을 쓰므로 끝나면 되돌린다
        for x in (me, third, lost):
            st.update_paper(x, status="ready")
        st.update_paper(other, status="analyzing")
        server.routes.suggestions.METHOD_BATCH = 2

        def method_answer(text):
            items = [
                {"paper": int(n), "method": "POD-PCE", "keywords": [" Acoustics. ", "pod-pce", "acoustics", "Helmholtz equation", "넷째"]} if "Wave" in t
                else {"paper": int(n), "method": ' "Deep RL 기반 제어". ', "keywords": "아님"}
                for n, t in re.findall(r'<paper n="(\d+)">\nTitle: (.+)', text) if "Lost" not in t
            ]
            return json.dumps({"methods": items})

        answer["text"] = method_answer
        before = len(sent)
        r = c.post("/api/method-names", json={"ids": [me, third, lost, other, "없는번호"]}, headers=h)
        # 키워드는 다듬고, 방법 이름·서로 겹치는 것은 빼고, 두 개까지
        no_bib = {"authors": "", "year": ""}
        assert r.status_code == 200 and r.json()["methods"] == {
            me: {"method": "POD-PCE", "keywords": ["Acoustics", "Helmholtz equation"], **no_bib},
            third: {"method": "Deep RL 기반 제어", "keywords": [], **no_bib},
        }, r.text
        assert len(sent) - before == 2 and sent[-1][0] == "haiku" and '"keywords"' in sent[-1][1] and '"authors"' in sent[-1][1], sent[-1]
        assert "Page 1 text (start … end): " in sent[-1][2], sent[-1][2]  # 저자·연도를 찾을 1쪽 글
        assert st.get_paper(me)["topKeywords"] == ["Acoustics", "Helmholtz equation"] and st.get_paper(lost)["method"] is None and st.get_paper(lost)["topKeywords"] is None
        assert st.get_paper(other)["method"] is None
        before = len(sent)
        assert c.post("/api/method-names", json={"ids": [me, third]}, headers=h).json() == {"methods": {}} and len(sent) == before  # 이미 물었다
        # 방법 이름만 있고 키워드를 아직 안 물은 논문(이 기능 전에 이름을 지은 논문): 키워드만 받고 이름은 그대로
        st.update_paper(me, top_keywords=None)
        answer["text"] = lambda text: json.dumps({"methods": [{"paper": 1, "method": "다른 이름", "keywords": ["Scattering"]}]})
        assert c.post("/api/method-names", json={"ids": [me]}, headers=h).json() == {"methods": {me: {"method": "POD-PCE", "keywords": ["Scattering"], **no_bib}}}
        assert st.get_paper(me)["method"] == "POD-PCE" and st.get_paper(me)["topKeywords"] == ["Scattering"]
        # 저자·연도를 아직 안 물은 논문(이 기능 전의 논문): 저자·연도만 받고 이름·키워드는 그대로. 연도는 4자리만
        st.update_paper(me, authors=None, pub_year=None)
        answer["text"] = lambda text: json.dumps({"methods": [{"paper": 1, "method": "또 다른 이름", "keywords": ["X"], "authors": " Kim A.,  Lee B., ", "year": "2021"}]})
        assert c.post("/api/method-names", json={"ids": [me]}, headers=h).json() == {"methods": {me: {"method": "POD-PCE", "keywords": ["Scattering"], "authors": "Kim A., Lee B.", "year": "2021"}}}
        assert (st.get_paper(me)["authors"], st.get_paper(me)["year"]) == ("Kim A., Lee B.", "2021")
        st.update_paper(me, authors=None, pub_year=None)
        answer["text"] = lambda text: json.dumps({"methods": [{"paper": 1, "authors": "Kim A.", "year": "about 2020"}]})
        assert c.post("/api/method-names", json={"ids": [me]}, headers=h).json()["methods"][me]["year"] == ""
        answer["text"] = lambda text: json.dumps({"methods": [{"paper": 1, "method": "", "keywords": []}]})  # 뚜렷한 이름이 없다는 답은 ""로 적어 다시 묻지 않는다
        assert c.post("/api/method-names", json={"ids": [lost]}, headers=h).json() == {"methods": {lost: {"method": "", "keywords": [], **no_bib}}} and st.get_paper(lost)["method"] == ""
        before = len(sent)
        assert c.post("/api/method-names", json={"ids": [lost]}, headers=h).json() == {"methods": {}} and len(sent) == before
        st.update_paper(me, method=None)
        answer["text"] = "모르겠습니다"
        r = c.post("/api/method-names", json={"ids": [me]}, headers=h)
        assert r.status_code == 502 and st.get_paper(me)["method"] is None, r.text  # 못 읽으면 적지 않는다(다음에 다시)
        assert c.post("/api/method-names", json={"ids": []}, headers=h).status_code == 400
        assert c.post("/api/method-names", json={"ids": [me]}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음
        for x, s in was.items():
            st.update_paper(x, status=s, method=None, top_keywords=None, authors=None, pub_year=None)
    finally:
        ai.cc_engine.run, ai.cc_engine.require_ready = old
        server.routes.suggestions.FOLDER_BATCH = 30
        server.routes.suggestions.METHOD_BATCH = 30


def split_paragraph_rejoined():
    # 레이아웃 모델이 한 문단을 줄 간격이 바뀌는 곳에서 위아래 두 상자로 자르면 다시 잇는다(0603 27쪽). 새 문단(들여쓰기)·한 줄 상자 둘·내어 쓴 참고문헌 항목은 그대로
    ln = lambda y, t, x0=37, x1=504: common.Line(bbox=(x0, y, x1, y + 9), spans=[common.Span(text=t, font="f", size=8, flags=0, bbox=(x0, y, x1, y + 9), origin=(x0, y + 7))])  # noqa: E731
    box = lambda *ls: common.Box(page=1, bbox=common._union([l.bbox for l in ls]), cls="text", lines=list(ls))  # noqa: E731
    pr = common.PageRaw(1, 600, 800, 0, [
        box(ln(371, "Shown in Fig. 21 are the", x0=49), ln(382, "interface and remote receiver DoFs")),
        box(ln(389, "bian in equation (35) is used"), ln(402, "RelVar and RelCov"), ln(415, "characterisation.", x1=200)),
        box(ln(430, "Figs. 20 and 21 show", x0=49), ln(441, "the result.", x1=200)),
        box(ln(500, "Plate 2: dimensions", x1=237)), box(ln(510, "Plate 3: dimensions", x1=237)),
        box(ln(600, "Abe, K. (2001). A long reference"), ln(611, "that wraps to here.")), box(ln(622, "Baker, L. (2003). Next entry"), ln(633, "continued", x0=49, x1=300)),
    ], [], [], 0, 0, True, 0)
    paragraphs._join_split_paragraphs([pr])
    assert [len(b.lines) for b in pr.boxes] == [5, 2, 1, 1, 2, 2], pr.boxes


def drop_cap_layout():
    # 문단 첫 글자를 크게 쓴 드롭캡(SAE 'U', 3줄 높이): 번역 첫 줄은 본문 첫 줄 기준선에, 줄 수·간격은 본문 줄로, 드롭캡 옆 들여쓰기는 없음.
    # 같은 번호의 캡션 둘 중 본문 글꼴인 것은 본문, 기호 정의 줄은 줄마다 나눔, 글머리 기호 두 번은 하나
    sp = lambda x0, y, t, size=10, font="Body": common.Span(text=t, font=font, size=size, flags=0, bbox=(x0, y - 0.8 * size, x0 + 6 * len(t), y + 0.2 * size), origin=(x0, y))  # noqa: E731
    ln = lambda *s: common.Line(bbox=common._union([x.bbox for x in s]), spans=list(s))  # noqa: E731
    cap = common.Span(text="U", font="Body", size=40, flags=0, bbox=(54, 280.7, 88, 314), origin=(54, 312.7))
    bx = common.Box(page=1, bbox=(54, 280, 300, 330), cls="text", lines=[ln(cap), ln(sp(90, 289.7, "ncertainties play a major role")), ln(sp(90, 301.2, "cially in car body design in the")), ln(sp(90, 312.7, "ment because of the overall")), ln(sp(54, 324.2, "that should be covered."))])
    lay = overlay._block_layout(bx, [cap.bbox])
    assert lay["bl"] == 289.7 and lay["nl"] == 4 and lay["lp"] == 11.5 and "ind" not in lay and lay["tb"][1] <= cap.bbox[1], lay
    nxt = common.Box(page=1, bbox=(54, 300, 300, 330), cls="text", lines=[ln(sp(104, 312.7, "In 1993, Kompella et al.")), ln(sp(54, 324.2, "measure two airborne paths"))])
    assert "ind" not in overlay._block_layout(nxt, [cap.bbox]) and overlay._block_layout(nxt).get("ind"), "드롭캡 옆으로 들어간 아래 문단 첫 줄"
    # 기호 정의 줄은 줄마다(마지막 줄 뒤 'we get …'은 다음 상자에서 이어짐), 글머리 기호 두 번은 하나로
    defs = common.Box(page=1, bbox=(72, 400, 300, 440), cls="text", lines=[ln(sp(72, 410, "N = number of possible realizations")), ln(sp(72, 421, "l = number of values for each feature")), ln(sp(72, 432, "n = number of features"))])
    pr = common.PageRaw(1, 600, 800, 0, [defs], [], [], 0, 0, True, 0)
    paragraphs._split_step_labels([pr])
    assert [common._line_text(b.lines[0]) for b in pr.boxes] == ["N = number of possible realizations", "l = number of values for each feature", "n = number of features"], pr.boxes


def tall_math_rows():
    # 큰 기호로 위로 늘어난 줄 끝 수식 조각은 윗줄과 반쯤 겹쳐도 기준선이 같은 아랫줄의 것이고(⟨Ψᵢ²(ξ)⟩),
    # 위첨자가 행의 기준이 되어도 따로 뽑힌 '+'는 그 행의 제자리에 들어가며, 굵은 선으로 그린 캡션 이름표 상자는 덮개가 다 덮는다
    S = lambda x0, y0, x1, y1, t, base, size=10.0: common.Span(text=t, font="Body", size=size, flags=0, bbox=(x0, y0, x1, y1), origin=(x0, base))  # noqa: E731
    ln = lambda *s: common.Line(bbox=common._union([x.bbox for x in s]), spans=list(s))  # noqa: E731
    out = line_order._order_lines([
        ln(S(333, 111, 515, 121, "Thereby, these are the squared ones which are", 119)),
        ln(S(519, 115.7, 543, 134.4, "(Ψ)", 130.1)),
        ln(S(315, 122.5, 515, 132.5, "weighted with the norms of", 130.5)),
        ln(S(333, 134, 450, 144, "In this contribution", 142)),
    ])
    assert [common._line_text(x) for x in out] == ["Thereby, these are the squared ones which are", "weighted with the norms of(Ψ)", "In this contribution"], [common._line_text(x) for x in out]
    out = line_order._order_lines([
        ln(S(430, 371.1, 433, 379.5, "1", 377.8, 6.2)),
        ln(S(399.9, 377.2, 406.1, 390.7, "Y", 388.0), S(406.6, 373.1, 414.8, 392.0, "(2)", 382.2, 6.2)),
        ln(S(366, 377.4, 396, 390.3, "Where", 388.0)),
        ln(S(438, 378, 443.5, 390.2, "+", 388.0)),
        ln(S(446.1, 377.4, 520, 390.3, "Y is the", 388.0)),
    ])
    texts = [common._line_text(x) for x in out]
    assert len(texts) == 1 and texts[0].index("+") < texts[0].index("is the"), texts
    box = page_raw._drawing_rect({"rect": (54.0, 569.24, 98.42, 569.24), "width": 12.0, "type": "s"})
    assert box == (54.0, 563.24, 98.42, 575.24), box
    assert overlay._label_box({"fs": 9.0, "tb": [54.0, 562.67, 286.11, 600.33], "bl": 572.24}, [box]) == [53.7, 562.94, 98.72, 575.54]
    # 끝줄 꼬리에 붙은 캡션 구분선: 덮개가 그 줄 끝까지 덮고, 줄 위 수식 그림에는 줄 토막이 들어가지 않는다
    lay = {"fs": 9.0, "tb": [54.0, 562.67, 286.11, 600.33], "bl": 572.24}
    overlay._clear_rules(lay, [(54.0, 599.5, 297.0, 599.5)])
    assert lay["tb"][3] == 600.33 and lay["ex"] == [[53.5, 598.5, 297.5, 600.5]], lay
    assert overlay._clip_under_rules([[1, 200.0, 590.0, 230.0, 600.4, 597.6, 9.0, 0], None], {1: [(54.0, 599.5, 297.0, 599.5)]}) == [[1, 200.0, 590.0, 230.0, 598.6, 597.6, 9.0, 0], None]
    assert overlay._label_box({"fs": 9.0, "tb": [54.0, 562.67, 286.11, 600.33], "bl": 590.0}, [box]) is None


def remap_marks_text():
    # 형광펜 옮기기 도구: 화면에 글자로 보이는 번역(수식 그림 빼고)에서 칠한 글을 찾는 자리가 frontend/src/reader/marks/marks.ts와 같아야 한다
    import importlib.util
    spec = importlib.util.spec_from_file_location('remap_marks', str(Path(__file__).resolve().parents[1] / 'tools' / 'dev' / 'remap_marks.py'))
    rm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rm)
    seg = {'kind': 'text', 'plain': 'x'}
    vis = rm.visible(seg, '질량 <m>M</m> 행렬은 x<sub>1</sub> 값과 같다.')
    flat, idx = rm.flat_index(vis)
    assert flat == '질량행렬은x1값과같다.', flat
    k = rm.locate(flat, '값과', '행렬은x1')
    assert k == 7 and vis[idx[k]:idx[k + 1] + 1] == '값과', (k, vis)
    assert rm.locate('가나가나', '가나', '가나') == 2 and rm.locate('가나', '다', '') == -1


def mark_ko_pair():
    # 원문에서 글을 골라 붙인 메모·질문: 그 문단을 번역으로 덮으면 밑줄을 옮길 짝인 번역 글을 가장 빠른 모델로 찾아 저장한다(진짜 AI 대신 가짜)
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    d = pymupdf.open()
    d.new_page(width=600, height=800)
    pid = st.add_paper(d.tobytes(), "k.pdf")[0]["id"]
    st.update_paper(pid, pages=1, status="ready")
    segs = [
        {"id": "s1", "kind": "text", "page": 1, "text": "Fast methods help.", "plain": "Fast methods help."},
        {"id": "s2", "kind": "text", "page": 1, "text": "We use the <m>K</m> matrix here.", "plain": "We use the K matrix here."},
    ]
    blocks = [
        {"page": 1, "bbox": [0, 0, 600, 40], "seg": "s9", "kind": "header"},
        {"page": 1, "bbox": [60, 100, 540, 140], "seg": "s1", "kind": "text"},
        {"page": 1, "bbox": [60, 200, 540, 240], "seg": "s2", "kind": "text"},
    ]
    s = {"pages": [{"w": 600, "h": 800}], "blocks": blocks, "segments": segs}
    st.save_structure(pid, s)
    st.save_translations(pid, [("s1", ai.texts.src_hash(segs[0]), "빠른 방법이 돕는다.", "", ""), ("s2", ai.texts.src_hash(segs[1]), "여기서는 <m>K</m> 행렬을 쓴다.", "", "")])
    # 고른 글 네모의 가운데가 든 본문 블록의 문단(머리말은 뺀다), 문단 차례대로
    assert [g["id"] for g in server.routes.marks._segs_under(s, [[1, 0.2, 0.26, 0.5, 0.28], [1, 0.2, 0.13, 0.5, 0.15], [1, 0.1, 0.01, 0.9, 0.03]])] == ["s1", "s2"]
    url = f"/api/papers/{pid}/marks"
    memo = c.post(url, json={"kind": "memo", "page": 1, "x": 0.9, "y": 0.27, "rects": [[1, 0.2, 0.26, 0.5, 0.28]], "quote": "the K matrix"}, headers=h).json()["mark"]
    bare = c.post(url, json={"kind": "memo", "page": 1, "x": 0.9, "y": 0.5, "note": "x"}, headers=h).json()["mark"]
    sent, answer = [], {"text": ""}

    async def fake_run(exe, model, effort, system, user_text, images=None, timeout=900, tag=""):
        sent.append((model, user_text))
        return answer["text"], {"input": 10, "output": 5, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0}, "claude-haiku"

    old = ai.cc_engine.run, ai.cc_engine.require_ready
    ai.cc_engine.run, ai.cc_engine.require_ready = fake_run, lambda path="": "claude"
    try:
        def pair(mid):
            return c.post(f"{url}/{mid}/ko-pair", headers=h)

        assert pair(bare["id"]).status_code == 400 and not sent  # 원문에서 고른 글이 없는 메모
        answer["text"] = '"K 행렬을"'
        m = pair(memo["id"]).json()["mark"]
        # 화면에 보이는 글(수식 그림 속 글자 포함, 빈칸 뺌)에서 찾아 앞 글과 함께. 사용자가 고친 것이 아니라 고친 시각은 그대로
        assert m["koPair"] == [{"seg": "s2", "q": "K행렬을", "pre": "여기서는"}] and m["updatedAt"] == memo["updatedAt"], m
        model, text = sent[-1]
        assert len(sent) == 1 and model == "sonnet" and "EXCERPT:\nthe K matrix" in text and "여기서는 K 행렬을 쓴다." in text, sent
        # 번역에 없는 글을 지어내면 버린다
        answer["text"] = "질량 행렬"
        assert pair(memo["id"]).json()["mark"]["koPair"] == []
        # 사용자 수정(PUT)으로는 바꾸지 못한다
        c.put(f"{url}/{memo['id']}", json={"koPair": [{"seg": "s2", "q": "x", "pre": ""}], "note": "y"}, headers=h)
        assert st.get_mark(pid, memo["id"])["koPair"] == []
        # 원문에 칠한 형광펜·밑줄도(번역 글에 칠한 것은 이미 한글이라 묻지 않는다)
        hl = c.post(url, json={"kind": "hl", "color": "pink", "page": 1, "x": 0.2, "y": 0.13, "rects": [[1, 0.2, 0.13, 0.5, 0.15]], "quote": "Fast methods"}, headers=h).json()["mark"]
        ko_hl = c.post(url, json={"kind": "ul", "page": 1, "x": 0.2, "y": 0.13, "ko": [{"seg": "s1", "q": "빠른"}], "quote": "빠른"}, headers=h).json()["mark"]
        answer["text"] = "빠른 방법이"
        assert pair(hl["id"]).json()["mark"]["koPair"] == [{"seg": "s1", "q": "빠른방법이", "pre": ""}]
        n = len(sent)
        assert pair(ko_hl["id"]).status_code == 400 and len(sent) == n
    finally:
        ai.cc_engine.run, ai.cc_engine.require_ready = old


def mark_en_pair():
    # 번역 글에서 고른 표시: 원문으로 볼 때 칠할 영어 자리를 AI(가짜)가 PDF 글에서 고른 구절로 찾아 줄마다 네모로 저장한다
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    d = pymupdf.open()
    pg = d.new_page(width=600, height=800)
    pg.insert_text((72, 120), "Fast methods help a lot.", fontsize=11)
    pg.insert_text((72, 136), "The second line is here.", fontsize=11)
    pid = st.add_paper(d.tobytes(), "e.pdf")[0]["id"]
    st.update_paper(pid, pages=1, status="ready")
    seg = {"id": "s1", "kind": "text", "page": 1, "text": "Fast methods help a lot. The second line is here.", "plain": "Fast methods help a lot. The second line is here."}
    st.save_structure(pid, {"pages": [{"w": 600, "h": 800}], "blocks": [{"page": 1, "bbox": [60, 100, 540, 145], "seg": "s1", "kind": "text"}], "segments": [seg]})
    st.save_translations(pid, [("s1", ai.texts.src_hash(seg), "빠른 방법이 많이 돕는다. 둘째 줄이 여기 있다.", "", "")])
    url = f"/api/papers/{pid}/marks"
    hl = c.post(url, json={"kind": "hl", "color": "green", "page": 1, "x": 0.1, "y": 0.1, "ko": [{"seg": "s1", "q": "빠른방법이"}], "quote": "빠른 방법이"}, headers=h).json()["mark"]
    src = c.post(url, json={"kind": "hl", "page": 1, "x": 0.1, "y": 0.1, "rects": [[1, 0.1, 0.13, 0.4, 0.16]], "quote": "Fast"}, headers=h).json()["mark"]
    sent, answer = [], {"text": ""}

    async def fake_run(exe, model, effort, system, user_text, images=None, timeout=900, tag=""):
        sent.append((model, system, user_text))
        return answer["text"], {"input": 10, "output": 5, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0}, "claude-haiku"

    old = ai.cc_engine.run, ai.cc_engine.require_ready
    ai.cc_engine.run, ai.cc_engine.require_ready = fake_run, lambda path="": "claude"
    try:
        def pair(mid, text):
            answer["text"] = text
            return c.post(f"{url}/{mid}/en-pair", headers=h)

        assert pair(src["id"], "x").status_code == 400 and not sent  # 원문에 칠한 것은 이미 영어
        # 빈칸·하이픈·대소문자는 가리지 않고, 한 줄이면 네모 하나(낱말 단위). 고친 시각은 그대로
        m = pair(hl["id"], "fast  meth-ods").json()["mark"]
        (r,) = m["enPair"]
        assert r[0] == 1 and 0.11 < r[1] < 0.13 and r[3] < 0.3 and 0.13 < r[2] < r[4] < 0.155 and m["updatedAt"] == hl["updatedAt"], m
        model, system, text = sent[-1]
        assert model == "sonnet" and system == ai.prompts.EN_PAIR_SYSTEM and "EN:\nFast methods help a lot. The second line is here." in text and "EXCERPT:\n빠른 방법이" in text, sent
        # 두 줄에 걸치면 줄마다
        assert [round(x[2], 2) for x in pair(hl["id"], '"help a lot. The second"').json()["mark"]["enPair"]] == [0.14, 0.16]
        # AI가 조금 고쳐 적었거나 가운데 글자가 다르게 읽혀도(75% 넘게 맞으면) 그 자리로
        assert len(pair(hl["id"], "Fast methods help XXXX second line is").json()["mark"]["enPair"]) == 2
        assert len(pair(hl["id"], "fast method helps a lot").json()["mark"]["enPair"]) == 1
        # PDF 글에 없으면 빈 목록(화면은 다시 묻지 않는다)
        assert pair(hl["id"], "nothing like this").json()["mark"]["enPair"] == []
    finally:
        ai.cc_engine.run, ai.cc_engine.require_ready = old


def multi_chats():
    # 여러 논문 대화: 폴더나 고른 논문으로 대화를 만들고, 저장된 요약·키워드·본문을 길이 한도 안에서 보내 답을 받는다. 진짜 AI 대신 가짜
    import asyncio
    import json
    import urllib.error

    from paperlens.library import chats

    # 대화 이름: 논문 두 편이면 'A와 B 비교'(받침에 따라 와/과)
    assert chats.short_title("BERT: Pre-training of Deep Bidirectional Transformers") == "BERT"
    assert chats.short_title("Attention Is All You Need") == "Attention Is All You Need"
    assert chats.short_title("Polynomial chaos expansion for uncertainty quantification of waves") == "Polynomial chaos expansion…"
    assert chats.make_title(["BERT: a", "GAN: b"]) == "BERT와 GAN 비교"
    assert chats.make_title(["CNN: a", "Deep model"]) == "CNN과 Deep model 비교"
    assert chats.make_title(["트랜스포머 연구", "확률 해석"]) == "트랜스포머 연구와 확률 해석 비교"
    assert chats.make_title(["음향 해석", "x"]) == "음향 해석과 x 비교"
    assert chats.make_title(["A1", "B", "C"]) == "A1 외 2편" and chats.make_title(["A1", "B", "C"], "음향") == "음향 · 논문 3편"
    assert chats.make_title([]) == "새 대화"

    # 길이 한도를 넘으면 절 제목은 모두, 문단은 초록·결론·결과·서론부터(관련 연구는 나중) 원래 차례로 넣는다
    def para(sid, text, kind="text"):
        return {"id": sid, "kind": kind, "page": 1, "text": text, "plain": text}

    def head(sid, text):
        return {"id": sid, "kind": "heading", "level": 1, "page": 1, "text": text, "plain": text}

    long_struct = {"title": "Long paper", "segments": [
        para("s1", "Abstract words " * 20, "abstract"), head("s2", "1 Introduction"), para("s3", "Intro first " * 30), para("s4", "Intro more " * 30),
        head("s5", "2 Related work"), para("s6", "Related first " * 30), para("s7", "Related more " * 30),
        head("s8", "3 Results"), para("s9", "Results first " * 30), para("s10", "Results more " * 30),
        head("s11", "4 Conclusions"), para("s12", "Conclusion text " * 30), para("s13", "[1] Ref", "reference"),
    ]}
    mat = chats.paper_material(1, {"id": "aaaa1111", "title": "Long paper", "keywords": ["k1"]}, long_struct, None, lambda t: t)
    text, info = chats.build_context([mat], 2600)
    assert info == [{"n": 1, "summary": False, "text": "partial"}], info
    body = text.split("<text>")[1]
    for sid in ("s1", "s2", "s3", "s5", "s8", "s9", "s11", "s12"):
        assert f"[{sid}] " in body, (sid, body)
    assert "[s6] " not in body and "[s13]" not in body and "…" in body and body.index("[s9]") < body.index("[s12]"), body
    text, info = chats.build_context([mat], 999999)
    assert info[0]["text"] == "full" and "[s7] " in text and "[s13]" not in text  # 다 들어가면 본문 전체(참고문헌은 빼고)

    # 함께 고른 논문을 가리키는 참고문헌: 번호 꼴 여러 가지, 한 문단에 붙은 항목, 저자·연도 목록, 잘못 잇지 않기
    def links(*refs, authors="André Müller, Bo Li", title="Efficient broadband analysis of car bodies"):
        mk = lambda n, t, a, segs: chats.paper_material(n, {"id": f"p{n}", "title": t, "authors": a, "year": "2002"}, {"segments": segs}, None, lambda x: x)  # noqa: E731
        citing = mk(1, "A citing paper about parameters", "C. One", [para(f"r{i}", r, "reference") for i, r in enumerate(refs)])
        return [citing, mk(2, title, authors, [])]

    hit = "A. Muller and B. Li, Efficient Broad-band Analysis of Car Bodies, J. Sound 11 (2003) 139."
    for refs, label, sid in (
        (["[1] X. Other, Else.", "[28] " + hit], "[28]", "r1"),
        (["[1] X. Other, Else. [2] Y. Two, More. [3] " + hit + " [4] Z. Last, End."], "[3]", "r0"),
        (["1. X. Other, Else. 2. " + hit], "[2]", "r0"),
        (["(1) Other, X., Else.", "(2) " + hit], "[2]", "r1"),
        (["1X. Other, Else.", "41" + hit], "[41]", "r1"),
        (["[7] A. Müller, Efficient broadband", "analysis of car bodies, J. Sound (2003)."], "[7]", "r0"),
        (["Muller, A., Li, B., 2003. Efficient broadband analysis of car bodies. J. Sound."], "(cited by author and year)", "r0"),
    ):
        got = chats.reference_links(links(*refs))
        assert len(got) == 1 and label in got[0] and f"[{sid}]" in got[0] and "= P2 " in got[0] and "Z. Last" not in got[0], (refs, got)
    # 저자·연도 목록의 한 문단에 같은 저자 항목이 붙어 있으면 그 논문의 항목(2023b)만 보인다
    got = chats.reference_links(links("Muller, A., 2023a. Another study. J. Sound. Muller, A., Li, B., 2023b. Efficient broadband analysis of car bodies. J. Sound. Next, C., 2024. More."))
    assert "2023b" in got[0] and "2023a" not in got[0] and "Next, C." not in got[0], got
    for ref in (
        "[1] A. Muller, Efficient broadband analysis of car bodies: Part II, J. Sound.",
        "[1] A. Muller, More efficient broadband analysis of car bodies, J. Sound.",
        "[1] A. Muller, Efficient broadband analysis of car bodiesX, J. Sound.",
        "[1] Q. Stranger, Efficient broadband analysis of car bodies, J. Sound.",
    ):
        assert not chats.reference_links(links(ref)), ref
    # 제목이 문단 끝에서 끊기고 다음 문단이 소문자로 이어지면 더 긴 다른 제목이다
    assert not chats.reference_links(links("[5] A. Muller, Efficient broadband analysis of car bodies", "with rolling tires, J. Sound (2004)."))
    assert len(chats.reference_links(links("[5] A. Muller, Efficient broadband analysis of car bodies", "J. Sound 11 (2003)."))) == 1
    # 한자·가나 제목도 서로 다른 열쇠(예전에는 둘 다 ''이 되어 '서재에 있음'이 잘못 붙었다)
    assert chats.norm_title("振动声学分析") == "振动声学分析" and chats.norm_title("車体の音響解析") not in ("", chats.norm_title("振动声学分析"))
    assert len(chats.reference_links(links("[1] " + hit, authors=""))) == 1  # 저자를 모르면 제목만으로
    assert not chats.reference_links(links("[1] A. Muller, Vibration, J. Sound.", title="Vibration"))  # 짧은 제목
    text, info = chats.build_context(links("[28] " + hit), 1200)
    assert text.startswith("<papers>\n<reference_links>\nP1 reference [28] = P2 ") and text.index("</reference_links>") < text.index("<paper n="), text
    assert "<reference_links>" not in chats.build_context(links("[1] X. Other, Else."))[0]

    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}

    def add(title, kw, extra=""):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), "chat " + title, fontsize=11)
        pid = st.add_paper(d.tobytes(), "c.pdf")[0]["id"]
        st.update_paper(pid, title=title, status="ready")
        st.save_structure(pid, {"title": title, "segments": [
            {"id": "s1", "kind": "keywords", "page": 1, "text": "Keywords: " + kw},
            para("s2", f"We study {title.lower()} with {extra}.", "abstract"),
            head("s3", "1 Introduction"), {**para("s4", f"The {title} method is fast."), "page": 3},
        ]})
        return pid

    wave = add("Wave method: acoustics", "Polynomial chaos; Acoustics", "polynomial chaos expansion")
    beam = add("Beam model: structures", "Interval finite element; Beams", "interval analysis")
    other = add("Learning paper", "Reinforcement learning", "agents")
    st.save_summary(wave, "m", {"markdown": "## 한 줄 요약\n- 음향을 다룬다 [[s2,s4]].", "citations": []})
    fid = c.post("/api/folders", json={"name": "역학"}, headers=h).json()["folder"]["id"]
    for pid in (wave, beam):
        c.put(f"/api/papers/{pid}/folder", json={"folder": fid}, headers=h)

    # 만들기: 폴더 하나 또는 고른 논문들
    assert c.post("/api/chats", json={"folder": fid}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음
    assert c.post("/api/chats", json={}, headers=h).status_code == 400
    assert c.post("/api/chats", json={"folder": 99999}, headers=h).status_code == 404
    assert c.post("/api/chats", json={"papers": []}, headers=h).status_code == 400
    assert c.post("/api/chats", json={"papers": "x"}, headers=h).status_code == 400
    ch = c.post("/api/chats", json={"folder": fid}, headers=h).json()["chat"]
    assert ch["titleAuto"] and ch["folderId"] == fid and {p["id"] for p in ch["papers"]} == {wave, beam}, ch
    assert ch["title"] in ("Wave method와 Beam model 비교", "Beam model과 Wave method 비교"), ch["title"]
    cid = c.post("/api/chats", json={"papers": [wave, other, "없는번호", wave]}, headers=h).json()["chat"]["id"]
    got = c.get(f"/api/chats/{cid}", headers={"host": LOCAL}).json()
    assert [(p["n"], p["id"]) for p in got["chat"]["papers"]] == [(1, wave), (2, other)] and got["messages"] == []
    assert got["chat"]["title"] == "Wave method와 Learning paper 비교", got["chat"]["title"]
    # 이름 바꾸기(빈 이름이면 다시 논문 제목으로)
    assert c.put(f"/api/chats/{cid}", json={"title": "  내   대화 "}, headers=h).json()["chat"]["title"] == "내 대화"
    assert c.put(f"/api/chats/{cid}", json={"title": ""}, headers=h).json()["chat"]["title"] == "Wave method와 Learning paper 비교"

    sent = []
    answer = {"text": ""}

    async def fake_stream(exe, model, effort, system, user_text, images=None, timeout=900, tag=""):
        sent.append({"model": model, "system": system, "user": user_text, "tag": tag})
        yield {"type": "status", "status": "writing"}
        for piece in (answer["text"][:10], answer["text"][10:]):
            yield {"type": "text", "text": piece}
        yield {"type": "_final", "text": answer["text"], "usage": {"input": 5, "output": 3, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0}, "model": "claude-sonnet", "stop": "end_turn"}

    def ask(q, status=200):
        r = c.post(f"/api/chats/{cid}/ask", json={"question": q}, headers=h)
        assert r.status_code == status, r.text
        return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")] if status == 200 else r.json()

    old = ai.cc_engine.stream, ai.cc_engine.require_ready
    ai.cc_engine.stream, ai.cc_engine.require_ready = fake_stream, lambda path="": "claude"
    try:
        assert "질문" in ask("  ", 400)["error"]
        answer["text"] = "첫째 [[P1:s2]] 둘째 [[ P1:s4 , P2:s99 ]] [[P9:s2]] 셋째 [P2:s2] 끝 [[s2]]"
        evs = ask("두 논문을 비교해 줘")
        start = evs[0]
        assert start["type"] == "start" and start["pages"]["1"]["s4"] == 3 and start["context"] == [{"n": 1, "summary": True, "text": "full"}, {"n": 2, "summary": False, "text": "full"}], start
        assert "".join(e["text"] for e in evs if e["type"] == "text") == answer["text"]
        done = evs[-1]["message"]
        assert done["content"] == "첫째 [[P1:s2]] 둘째 [[P1:s4]]  셋째 [[P2:s2]] 끝 ", done["content"]  # 없는 논문·문단은 지우고, 논문마다 나눈다
        assert done["payload"]["cites"] == {"1:s2": [1, "We study wave method: acoustics with polynomial chaos expansion."], "1:s4": [3, "The Wave method: acoustics method is fast."], "2:s2": [1, "We study learning paper with agents."]}
        system = sent[-1]["system"]
        assert sent[-1]["tag"] == f"chat{cid}" and "[[P2:s12]]" in system and '<paper n="1" title="Wave method: acoustics" summary="yes" text="full">' in system, system[:400]
        assert "Keywords: Acoustics; Polynomial chaos" in system and "- 음향을 다룬다 [s2, s4]." in system and "[s4] The Wave method" in system
        assert sent[-1]["user"] == "[질문] 두 논문을 비교해 줘"
        # 이어지는 질문에는 앞의 주고받음(근거 표시를 뺀 답)이 함께 간다
        answer["text"] = "다음 답"
        ask("더 자세히")
        assert sent[-1]["user"].startswith("[이전 대화 — 참고용]\n사용자: 두 논문을 비교해 줘\n어시스턴트: 첫째  둘째") and sent[-1]["user"].endswith("[질문] 더 자세히"), sent[-1]["user"]
        assert len(c.get(f"/api/chats/{cid}", headers={"host": LOCAL}).json()["messages"]) == 4
        assert st.q("SELECT COUNT(*) n FROM usage_log WHERE paper_id='' AND task='chat'")[0]["n"] == 2
        assert c.get("/api/chats", headers={"host": LOCAL}).json()["chats"][0]["id"] == cid  # 최근에 쓴 대화가 위로

        # 다시 분석해 문단 번호가 바뀌면 답의 근거 표시도 새 번호로
        st.remap_segments(wave, {"s2": "s7", "s4": None})
        first = c.get(f"/api/chats/{cid}", headers={"host": LOCAL}).json()["messages"][1]
        assert first["content"] == "첫째 [[P1:s7]] 둘째   셋째 [[P2:s2]] 끝 " and set(first["payload"]["cites"]) == {"1:s7", "2:s2"}, first

        # 논문 더하기·빼기: 번호는 그대로, 이름은 다시 짓는다
        r = c.put(f"/api/chats/{cid}/papers", json={"add": [beam], "remove": [other]}, headers=h).json()["chat"]
        assert [(p["n"], p["id"], p["removed"]) for p in r["papers"]] == [(1, wave, False), (2, other, True), (3, beam, False)], r["papers"]
        assert r["title"] == "Wave method와 Beam model 비교"
        assert c.put(f"/api/chats/{cid}/papers", json={"remove": [wave, beam]}, headers=h).status_code == 400  # 한 편은 남아야 한다
        r = c.put(f"/api/chats/{cid}/papers", json={"add": [other]}, headers=h).json()["chat"]
        assert [(p["n"], p["removed"]) for p in r["papers"]] == [(1, False), (2, False), (3, False)]

        # 서재 안의 관련 논문(낱말 겹침)과 바깥 검색어
        near = add("Chaos paper", "Polynomial chaos; Surrogate", "polynomial chaos and acoustics")
        add("Cooking notes", "Recipes", "food")
        rel = c.get(f"/api/chats/{cid}/related", headers={"host": LOCAL}).json()
        assert [x["id"] for x in rel["library"]][:1] == [near] and "Cooking notes" not in [x["title"] for x in rel["library"]], rel
        assert "Polynomial chaos" in rel["library"][0]["shared"] and rel["query"].startswith("Acoustics, Polynomial chaos"), rel
        # 폴더로 시작한 대화(3편 이상)는 폴더 이름으로. 다른 폴더의 논문을 더하면 논문 제목으로
        c.put(f"/api/papers/{near}/folder", json={"folder": fid}, headers=h)
        fc = c.post("/api/chats", json={"folder": fid}, headers=h).json()["chat"]
        assert fc["title"] == "역학 · 논문 3편", fc["title"]
        fc = c.put(f"/api/chats/{fc['id']}/papers", json={"add": [other]}, headers=h).json()["chat"]
        assert fc["title"].endswith(" 외 3편"), fc["title"]

        # 바깥 검색(OpenAlex): 쉼표로 나눈 말은 OR로. 서재에 있는 논문은 표시한다
        urls = []
        fake_works = {"results": [
            {"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1/x", "title": "Chaos <i>paper</i>", "publication_year": 2024,
             "authorships": [{"author": {"display_name": n}} for n in ("Kim", "Lee", "Park", "Choi")], "cited_by_count": 7,
             "primary_location": {"source": {"display_name": "J. Sound"}, "landing_page_url": "https://doi.org/10.1/x"},
             "best_oa_location": {"landing_page_url": "http://arxiv.org/abs/2401.00001v2", "pdf_url": None},
             "abstract_inverted_index": {"We": [0], "study": [1], "chaos.": [2]}},
            {"id": "https://openalex.org/W2", "title": "No pdf", "primary_location": {"pdf_url": "javascript:alert(1)"}},
        ]}

        def fake_fetch(url, context=None):
            urls.append(url)
            if "limit" in url:
                raise urllib.error.HTTPError(url, 429, "Too Many", None, None)
            return fake_works

        oldf = chats._fetch_json
        chats._fetch_json = fake_fetch
        try:
            r = c.post("/api/related/search", json={"query": "polynomial chaos, kriging"}, headers=h).json()
            assert "search=%22polynomial+chaos%22+OR+kriging" in urls[-1], urls[-1]
            a, b = r["results"]
            assert a["title"] == "Chaos paper" and a["inLibrary"] == near and a["authors"] == "Kim, Lee, Park 외" and a["abstract"] == "We study chaos.", a
            assert a["pdf"] == "https://arxiv.org/pdf/2401.00001v2" and a["url"] == "https://doi.org/10.1/x" and a["venue"] == "J. Sound"
            assert b["pdf"] == "" and b["url"] == "https://openalex.org/W2" and b["inLibrary"] is None
            assert "무료 검색 횟수" in c.post("/api/related/search", json={"query": "limit"}, headers=h).json()["error"]
            assert c.post("/api/related/search", json={"query": " "}, headers=h).status_code == 400
        finally:
            chats._fetch_json = oldf

        # 논문을 지워도 대화는 남는다(제목은 그대로, '지운 논문'). 남은 논문으로 계속 묻는다
        c.delete(f"/api/papers/{other}", headers=h)
        papers = c.get(f"/api/chats/{cid}", headers={"host": LOCAL}).json()["chat"]["papers"]
        assert [(p["title"], p["missing"]) for p in papers] == [("Wave method: acoustics", False), ("Learning paper", True), ("Beam model: structures", False)], papers
        answer["text"] = "남은 논문 [[P2:s2]] [[P3:s2]]"
        evs = ask("다시")
        assert evs[0]["skipped"] == [] and [x["n"] for x in evs[0]["context"]] == [1, 3] and evs[-1]["message"]["content"] == "남은 논문  [[P3:s2]]"
        assert "Learning paper" not in sent[-1]["system"]

        # 요약 한꺼번에 만들기는 대화의 논문들(ids)로도
        made = []

        async def fake_summary(job, storage, paper, structure, settings):
            made.append(paper["id"])
            storage.save_summary(paper["id"], "m", {"markdown": "## 한 줄 요약\n- 만듦", "citations": []})

        olds = ai.summary.run_summary, ai.client.ensure_ready
        ai.summary.run_summary, ai.client.ensure_ready = fake_summary, lambda s: None

        async def batch():
            job = server.state.jobs.jobs[(await server.routes.summaries.make_summaries({"ids": [wave, beam]}))["job"]["id"]]
            await job.task

        try:
            asyncio.run(batch())
        finally:
            ai.summary.run_summary, ai.client.ensure_ready = olds
        assert made == [beam], made  # 요약이 이미 있는 논문은 건너뛴다

        # 지우기
        assert c.delete(f"/api/chats/{cid}", headers=h).json() == {"ok": True}
        assert c.get(f"/api/chats/{cid}", headers={"host": LOCAL}).status_code == 404
        assert st.q("SELECT COUNT(*) n FROM chat_messages WHERE chat_id=?", (cid,))[0]["n"] == 0
    finally:
        ai.cc_engine.stream, ai.cc_engine.require_ready = old


def chat_retry():
    # 여러 논문 대화의 '다시 보내기'(retry): 마지막 둘이 같은 질문과 실패한 답이면 그 둘을 지우고 다시 묻는다. 아니면 아무것도 지우지 않는다
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "retry paper", fontsize=11)
    pid = st.add_paper(d.tobytes(), "r.pdf")[0]["id"]
    st.update_paper(pid, title="Retry paper", status="ready")
    st.save_structure(pid, {"title": "Retry paper", "segments": [{"id": "s1", "kind": "abstract", "page": 1, "text": "We study retries.", "plain": "We study retries."}]})
    cid = c.post("/api/chats", json={"papers": [pid]}, headers=h).json()["chat"]["id"]
    fail = {"on": True}

    async def fake_stream(exe, model, effort, system, user_text, images=None, timeout=900, tag=""):
        if fail["on"]:
            raise RuntimeError("막힘")
        yield {"type": "_final", "text": "답", "usage": {"input": 1, "output": 1, "cacheWrite": 0, "cacheRead": 0, "costUsd": 0}, "model": "claude-sonnet", "stop": "end_turn"}

    def ask(q, retry=False):
        r = c.post(f"/api/chats/{cid}/ask", json={"question": q, "retry": True} if retry else {"question": q}, headers=h)
        assert r.status_code == 200, r.text
        return [(m["role"], m["content"], bool(m["payload"].get("error"))) for m in c.get(f"/api/chats/{cid}", headers={"host": LOCAL}).json()["messages"]]

    old = ai.cc_engine.stream, ai.cc_engine.require_ready
    ai.cc_engine.stream, ai.cc_engine.require_ready = fake_stream, lambda path="": "claude"
    try:
        m = ask("첫 질문")
        assert [(r, e) for r, _, e in m] == [("user", False), ("assistant", True)], m
        assert ask("첫 질문")[2:3] == [("user", "첫 질문", False)]  # retry 없이(예전 화면) 보내면 지금처럼 쌓인다
        m = ask("첫 질문", retry=True)  # 또 실패: 마지막 짝만 바꾸고 앞의 짝은 둔다
        assert len(m) == 4 and m[2][1] == "첫 질문" and m[3][2], m
        assert len(ask("다른 질문", retry=True)) == 6  # 마지막 질문과 다르면 지우지 않는다
        fail["on"] = False
        m = ask("다른 질문", retry=True)  # 이번에는 답을 받음: 실패한 짝 대신
        assert len(m) == 6 and m[4][1] == "다른 질문" and m[5] == ("assistant", "답", False), m
        assert len(ask("다른 질문", retry=True)) == 8  # 마지막 답이 실패가 아니면 지우지 않는다
        assert c.get("/api/chats", headers={"host": LOCAL}).json()["chats"][0]["questions"] == 4
    finally:
        ai.cc_engine.stream, ai.cc_engine.require_ready = old
        c.delete(f"/api/chats/{cid}", headers=h)


def card_history():
    # 질문 카드에서 이어 물을 때(historyIds): 앞 대화는 그 카드의 질문들만, 없으면 그 논문의 최근 대화
    def msg(i, role, q="", action="ask"):
        return {"id": i, "role": role, "action": action, "content": f"답{i}" if role == "assistant" else q, "payload": {"question": q}}

    msgs = [msg(1, "user", "Q1"), msg(2, "assistant"), msg(3, "user", "Q3"), msg(4, "assistant"), msg(5, "user", "Q5"), msg(6, "assistant")]
    fake = types.SimpleNamespace(get_messages=lambda pid, limit=24: msgs[-limit:])
    from paperlens import ai
    assert ai.questions._history_ids({}) is None and ai.questions._history_ids({"historyIds": [1, "x", 3]}) == {1, 3}
    both = ai.questions._cc_history_text(fake, "p")
    assert "Q1" in both and "Q3" in both and "Q5" in both, both
    only = ai.questions._cc_history_text(fake, "p", only={1, 5})
    assert "Q1" in only and "Q5" in only and "Q3" not in only and "답4" not in only, only
    assert ai.questions._cc_history_text(fake, "p", only=set()) == ""


def answer_quote():
    # AI 답에서 고른 글을 인용해 다시 묻기: 서버가 다듬고(어떤 질문의 답인지 붙임) 질문 글·앞 대화에 들어간다
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Quote test paper", fontsize=11)
    pid = st.add_paper(d.tobytes(), "q.pdf")[0]["id"]
    d2 = pymupdf.open()
    d2.new_page().insert_text((72, 72), "Another paper", fontsize=11)
    other = st.add_paper(d2.tobytes(), "o.pdf")[0]["id"]
    u1 = st.add_message(pid, "user", "ask", "Q1", {"question": "모드 수는 몇 개?", "selection": {"text": ""}})
    a1 = st.add_message(pid, "assistant", "ask", "답은 12개입니다.", {})
    u2 = st.add_message(pid, "user", "explain", "sel", {"question": "", "selection": {"text": "the modal density"}})
    a2 = st.add_message(pid, "assistant", "explain", "설명", {})
    oa = st.add_message(other, "assistant", "ask", "다른 논문 답", {})
    aq = server.routes.ask._answer_quote
    assert aq(pid, None) is None and aq(pid, {"text": "  "}) is None and aq(pid, "x") is None
    q = aq(pid, {"text": " 답은 12개 ", "msg": a1})
    assert q == {"text": "답은 12개", "msg": a1, "asked": "모드 수는 몇 개?"}, q
    q = aq(pid, {"text": "설명", "msg": a2})
    assert q["msg"] == a2 and "the modal density" in q["asked"] and "쉽게 설명" in q["asked"], q
    assert aq(pid, {"text": "x", "msg": u1})["msg"] is None  # 사용자 말은 답이 아님
    assert aq(pid, {"text": "x", "msg": oa}) == {"text": "x", "msg": None, "asked": ""}  # 다른 논문의 답
    assert aq(pid, {"text": "x", "msg": True})["msg"] is None and len(aq(pid, {"text": "가" * 5000})["text"]) == 4000
    # 질문 글: 인용 블록이 [질문] 앞에
    from paperlens import ai
    _c, text = ai.questions.build_user_turn("ask", {"question": "왜?", "answerQuote": aq(pid, {"text": "답은 12개", "msg": a1})}, "", "", None)
    assert "[인용한 앞 답변 부분] (앞 질문 '모드 수는 몇 개?'에 대한 답에서)" in text and text.index("답은 12개") < text.index("[질문] 왜?"), text
    assert "[인용한" not in ai.questions.build_user_turn("ask", {"question": "왜?", "answerQuote": None}, "", "", None)[1]
    # 앞 대화(구독 방식): 인용한 질문은 인용한 글과 함께
    msgs = [
        {"id": 1, "role": "user", "action": "ask", "content": "왜?", "payload": {"question": "왜?", "answerQuote": {"text": "답은 12개", "msg": 9}}},
        {"id": 2, "role": "assistant", "action": "ask", "content": "그 까닭은…", "payload": {}},
    ]
    h = ai.questions._cc_history_text(types.SimpleNamespace(get_messages=lambda pid, limit=24: msgs), "p")
    assert "앞 답변 중 '답은 12개' 부분을 인용) 왜?" in h, h
    assert "[인용한 앞 답변 부분]" in ai.prompts.QA_CC_SYSTEM


def note_figures():
    # 노트의 그림(crop fit): 변에 걸친 그림은 넓히고, 조금 걸친 남의 글 줄은 빼고, 깨끗한 영역은 그대로. 돌린 쪽은 보이는 방향으로
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    d = pymupdf.open()
    p = d.new_page(width=400, height=400)
    p.draw_rect(pymupdf.Rect(100, 100, 300, 200), color=(0, 0, 0), width=2)  # 그림: 100~300
    p.draw_line((110, 150), (290, 150), color=(0, 0, 0), width=2)
    p.insert_text((100, 84), "a line of body text above", fontsize=10)  # 글 줄: 약 76~86
    p.draw_rect(pymupdf.Rect(120, 240, 180, 270), color=(1, 0, 0), fill=(1, 0, 0))
    r = server.crops._uncut(p, pymupdf.Rect(96, 96, 250, 204))
    assert r.x1 > 300 and r.x1 < 310 and (r.x0, r.y0, r.y1) == (96, 96, 204), r  # 오른쪽이 잘린 그림
    r = server.crops._uncut(p, pymupdf.Rect(96, 80, 304, 204))
    assert 83 < r.y0 < 100 and (r.x0, r.x1, r.y1) == (96, 304, 204), r  # 걸친 윗글은 뺌
    assert tuple(server.crops._uncut(p, pymupdf.Rect(96, 96, 304, 204))) == (96, 96, 304, 204)
    c = TestClient(server.app)
    for rot in (0, 90, 180, 270):
        p.set_rotation(rot)
        shown = pymupdf.Rect(120, 240, 180, 270) * p.rotation_matrix  # 화면에 보이는 빨간 네모 자리
        shown.normalize()
        pid = st.add_paper(d.tobytes(), f"rot{rot}.pdf")[0]["id"]
        st.update_paper(pid, pages=1, status="ready")
        q = {"page": 1, "x0": (shown.x0 + 5) / 400, "y0": (shown.y0 + 5) / 400, "x1": (shown.x1 - 5) / 400, "y1": (shown.y1 - 5) / 400}
        for fit, want in ((0, (shown.width - 10, shown.height - 10)), (1, (shown.width, shown.height))):
            res = c.get(f"/api/papers/{pid}/crop", params={**q, "dpi": 72, "fit": fit}, headers={"host": LOCAL})
            assert res.status_code == 200, res.text
            pix = pymupdf.Pixmap(res.content)
            assert pix.pixel(pix.width // 2, pix.height // 2)[:3] == (255, 0, 0), (rot, fit)
            assert want[0] - 2 <= pix.width <= want[0] + 12 and want[1] - 2 <= pix.height <= want[1] + 12, (rot, fit, pix.width, pix.height)
        server.crops._docs.drop(pid)


def sample_crop():
    # 체험용 샘플 논문(DB에 없음)의 그림 자르기: 화면 파일의 PDF에서 자르고 data에는 남기지 않는다. 다른 이름은 그대로 404
    d = pymupdf.open()
    d.new_page(width=400, height=400).draw_rect(pymupdf.Rect(100, 100, 300, 200), color=(1, 0, 0), fill=(1, 0, 0))
    fake = Path(tempfile.mkdtemp()) / "kan.pdf"
    d.save(fake)
    old, server.crops.SAMPLE_PDF = server.crops.SAMPLE_PDF, fake
    try:
        c = TestClient(server.app)
        q = {"page": 1, "x0": 0.3, "y0": 0.3, "x1": 0.7, "y1": 0.45, "dpi": 72}
        res = c.get("/api/papers/sample/crop", params=q, headers={"host": LOCAL})
        assert res.status_code == 200, res.text
        pix = pymupdf.Pixmap(res.content)
        assert pix.pixel(pix.width // 2, pix.height // 2)[:3] == (255, 0, 0)
        assert not (config.DATA_DIR / "papers" / "sample").exists()
        assert c.get("/api/papers/samples/crop", params=q, headers={"host": LOCAL}).status_code == 404
        assert c.get("/api/papers/sample/pdf", headers={"host": LOCAL}).status_code == 404
    finally:
        server.crops.SAMPLE_PDF = old
        server.crops._docs.drop("sample")


def table_over_figure():
    # 표 영역이 밑의 그림까지 덮음(Bayesian NVH metamodels … 13쪽: Table 2 + Figure 10): 표 줄 아래 넓은 틈의 선·점부터는 그림
    ln = lambda y, t, x0, x1, size=10: common.Line(bbox=(x0, y, x1, y + size), spans=[common.Span(text=t, font="f", size=size, flags=0, bbox=(x0, y, x1, y + size), origin=(x0, y + size))])  # noqa: E731
    cells = lambda y, a, b: [ln(y, a, 153, 200), ln(y, b, 250, 283)]  # noqa: E731
    table = cells(357, "Model", "LOO") + cells(376, "Gaussians", "-1259.2") + cells(390, "Polynomials", "-1367.6")
    plot = [ln(460, "0.7", 330, 339, 6), ln(570, "(a) BM1", 163, 199), ln(570, "(b) BM2", 398, 434)]
    cap = common.Box(page=1, bbox=(197, 591, 400, 603), cls="caption", lines=[ln(591, "Figure 10: The diagnostics from PSIS-LOO-CV", 197, 400)])
    rules = [(148, 354, 449, 354.4), (148, 405, 449, 405.4)]  # 표의 가로줄
    axes = [(96, 428, 266, 563), (341, 428, 505, 563), (120, 500, 123, 503)]

    def run(lines, drawings, caption=cap):
        box = common.Box(page=1, bbox=(148.0, 357.0, 449.0, 579.0), cls="table", lines=list(lines), raw=list(lines))
        pr = common.PageRaw(0, 595, 842, 0, [box, caption], [], [], 0, 0, True, 0, drawings=drawings)
        figures._split_table_over_figure([pr])
        return pr.boxes

    got = run(table + plot, rules + axes)
    assert [b.cls for b in got] == ["table", "picture", "caption"], got
    assert got[0].bbox[3] < 407 and len(got[0].raw) == 6 and [round(v) for v in got[1].bbox] == [96, 428, 505, 580], got
    # 줄 사이에 선 그림이 없는 표(주석이 떨어져 있음), 밑이 그림 캡션이 아닌 표는 그대로
    assert [b.cls for b in run(table + plot, rules)] == ["table", "caption"]
    other = common.Box(page=1, bbox=(197, 591, 400, 603), cls="caption", lines=[ln(591, "Table 3: Results of the second study", 197, 400)])
    assert [b.cls for b in run(table + plot, rules + axes, other)] == ["table", "caption"]


def figure_labels():
    # 그림 속 이름표·범례가 글·제목으로 잡힌 쪽(Uncertainty optimization … Fig. 9·11): 그림 캡션 위로 이어지는 '본문과 크기가 다른 짧은 글'은
    # 그 너머에 그림 블록이 있거나 쪽 맨 위까지 그림뿐이면 그림이다. 그림 블록은 그 글과 닿은 선 그림까지 넓힌다. 본문 크기 글은 그대로

    def bx(kind, bbox, size=0.0, text="", rows=1):
        x0, y0, x1, y1 = bbox
        h = (y1 - y0) / rows
        lines = [common.Line(bbox=(x0, y0 + i * h, x1, y0 + (i + 1) * h), spans=[common.Span(text=text, font="f", size=size, flags=0, bbox=(x0, y0 + i * h, x1, y0 + (i + 1) * h), origin=(x0, y0 + (i + 1) * h))]) for i in range(rows)]
        b = common.Box(page=2, bbox=bbox, cls="text", lines=lines if text else [])
        b.kind, b._plain, b._fs = kind, text, {"size": size}
        return b

    def run(boxes, drawings=()):
        pr = common.PageRaw(1, 544, 743, 0, list(boxes), [], [], 0, 0, True, 0, drawings=list(drawings))
        figures._figure_labels([pr], 8.0)
        return [b.kind for b in pr.boxes]  # 그림 글이 된 블록은 그림 블록에 합쳐져 따로 남지 않는다

    head = bx("header", (39, 35, 507, 41), 7, "Mechanical Systems and Signal Processing")
    cap9 = bx("caption", (189, 359, 360, 366), 7.2, "Fig. 9. Structure of the developed neural networks.")
    body = bx("text", (39, 419, 508, 493), 8.0, "The approximate model technology acts as a proxy for the real model.", 7)
    labels = [bx("heading", (122, 71, 197, 81), 7.3, "Pressure of the front tire"), bx("text", (52, 121, 492, 156), 7.3, "Stiffness of the front control arm bushing Sound quality", 4),
              bx("heading", (86, 296, 364, 306), 7.3, "Damping of the rear shock absorber Purelin")]
    pic = bx("figure", (214, 313, 396, 349))
    circles = [(202, 53, 398, 325)]
    assert run([head, *labels, pic, cap9, body], circles) == ["header", "figure", "caption", "text"]
    assert len(pic.lines) == 6 and "Purelin" in pic._plain, (pic.lines, pic._plain)  # 이름표 줄은 그 그림의 글자로
    assert [round(v) for v in pic.bbox] == [52, 53, 492, 349], pic.bbox  # 이름표와 그 위로 이어진 신경망 선까지
    # 범례(본문보다 큰 글)가 그림과 캡션 사이: 앞 쪽 문단에 이어 붙던 것
    legend = bx("text", (97, 405, 471, 474), 9.4, "Pressure of the front tire Pressure of the rear tire", 5)
    pic11 = bx("figure", (170, 52, 389, 236))
    cap11 = bx("caption", (39, 493, 507, 509), 7.2, "Fig. 11. Relative contributions of design parameters.")
    assert run([head, pic11, legend, cap11, bx("text", (39, 524, 508, 584), 8.0, "parameter, the baseline value is used as the midpoint.", 6)]) == ["header", "figure", "caption", "text"]
    # 본문 크기 글이 끼면, 또는 위가 본문이면(그 너머에 그림도 없음) 그대로
    prose = bx("text", (97, 405, 471, 474), 8.0, "Pressure of the front tire Pressure of the rear tire", 5)
    assert run([head, pic11, prose, cap11]) == ["header", "figure", "text", "caption"]
    small = bx("text", (97, 405, 471, 474), 7.0, "Note: values are averaged over the test runs.", 2)
    assert run([head, bx("text", (39, 60, 508, 300), 8.0, "Body paragraph above the figure.", 20), small, cap11])[2] == "text"
    assert run([head, pic11, small, bx("caption", (39, 493, 507, 509), 7.2, "Table 4. Results.")])[2] == "text"  # 표 캡션이면 아님


def marks_and_notes():
    # 형광펜(원문 PDF의 네모·번역 글의 조각)·포스트잇 메모·노트: 저장·고치기·지우기, 다시 분석하면 문단 번호를 고치고, 논문을 지우면 함께 지운다
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Marks test paper", fontsize=11)
    d.new_page()
    pid = st.add_paper(d.tobytes(), "m.pdf")[0]["id"]
    st.update_paper(pid, pages=2, status="ready")
    url = f"/api/papers/{pid}/marks"

    def add(body, status=200):
        r = c.post(url, json=body, headers=h)
        assert r.status_code == status, r.text
        return r.json().get("mark")

    assert c.post(url, json={"kind": "memo", "page": 1}, headers={"host": LOCAL}).status_code == 403  # 헤더 없음
    add({"kind": "x", "page": 1}, 400)
    add({"kind": "memo", "page": 3, "x": 0.1, "y": 0.1}, 400)  # 없는 쪽
    add({"kind": "memo", "page": 1, "color": "red"}, 400)
    add({"kind": "memo", "page": 1, "x": "a"}, 400)
    add({"kind": "hl", "page": 1}, 400)  # 칠한 자리 없음
    add({"kind": "hl", "page": 1, "rects": [[1, 0.5, 0.5, 0.4, 0.6]]}, 400)  # 넓이 없음
    add({"kind": "hl", "page": 1, "ko": [{"seg": "s2", "q": " "}]}, 400)
    pdf = add({"kind": "hl", "color": "green", "page": 2, "x": 0.1, "y": 0.3, "seg": "s3", "rects": [[2, 0.1, 0.3, 0.6, 0.32], [2, 0.1, 0.32, 1.4, 0.34]], "quote": "fast method"})
    assert pdf["rects"] == [[2, 0.1, 0.3, 0.6, 0.32], [2, 0.1, 0.32, 1.0, 0.34]] and pdf["color"] == "green" and "ko" not in pdf, pdf
    ko = add({"kind": "hl", "page": 1, "x": 0.1, "y": 0.5, "seg": "s2", "ko": [{"seg": "s2", "q": "빠른방법", "pre": "이논문은"}], "quote": "빠른 방법"})
    assert ko["color"] == "yellow" and ko["ko"] == [{"seg": "s2", "q": "빠른방법", "pre": "이논문은"}], ko
    memo = add({"kind": "memo", "color": "pink", "page": 1, "x": 0.8, "y": 0.1, "seg": "s1", "note": "다시 읽기"})
    assert memo["folded"] is False and memo["note"] == "다시 읽기" and "rects" not in memo and "ko" not in memo, memo
    # 글을 골라 붙인 메모는 그 글의 자리도 저장한다(화면이 메모와 점선으로 잇는다). 접어도 그대로
    add({"kind": "memo", "page": 2, "rects": [[2, 0.5, 0.5, 0.4, 0.6]]}, 400)
    pm = add({"kind": "memo", "page": 2, "x": 0.7, "y": 0.3, "rects": [[2, 0.1, 0.3, 0.6, 0.32]], "quote": "fast"})
    km = add({"kind": "memo", "page": 1, "x": 0.7, "y": 0.6, "ko": [{"seg": "s2", "q": "빠른", "pre": ""}], "quote": "빠른"})
    assert pm["rects"] == [[2, 0.1, 0.3, 0.6, 0.32]] and km["ko"] == [{"seg": "s2", "q": "빠른", "pre": ""}], (pm, km)
    assert c.put(f"{url}/{pm['id']}", json={"folded": True, "x": 0.2}, headers=h).json()["mark"]["rects"] == pm["rects"]
    for m in (pm, km):
        assert c.delete(f"{url}/{m['id']}", headers=h).json() == {"ok": True}
    # 글을 골라 한 질문의 표시: 그 논문의 사용자 질문 번호가 있어야 하고, 대화를 지우면 함께 지워진다
    qid = st.add_message(pid, "user", "ask", "왜?", {"question": "왜?"})
    aid = st.add_message(pid, "assistant", "ask", "답", {})
    add({"kind": "ask", "page": 1, "msg": "x"}, 400)
    add({"kind": "ask", "page": 1, "msg": aid}, 400)  # 답은 안 됨
    am = add({"kind": "ask", "color": "blue", "page": 1, "x": 0.5, "y": 0.5, "msg": qid, "rects": [[1, 0.1, 0.3, 0.6, 0.32]], "quote": "fast", "note": "왜?"})
    assert (am["msg"], am["note"], am["folded"], am["rects"]) == (qid, "왜?", False, [[1, 0.1, 0.3, 0.6, 0.32]]), am
    assert c.put(f"{url}/{am['id']}", json={"folded": True}, headers=h).json()["mark"]["folded"] is True
    assert c.delete(f"/api/papers/{pid}/messages", headers=h).json() == {"ok": True}
    assert st.get_mark(pid, am["id"]) is None and st.get_mark(pid, memo["id"]) is not None
    got = c.get(url, headers={"host": LOCAL}).json()
    assert [m["id"] for m in got["marks"]] == [memo["id"], ko["id"], pdf["id"]] and got["note"] == {"content": "", "updatedAt": None, "by": None}, got  # 쪽·위에서부터
    # 고치기: 메모 내용·자리·접기, 형광펜 색(형광펜은 접지 않는다)
    r = c.put(f"{url}/{memo['id']}", json={"note": "고친 메모", "x": 0.2, "y": 1.5, "seg": "s2", "folded": True}, headers=h).json()["mark"]
    assert (r["note"], r["x"], r["y"], r["seg"], r["folded"]) == ("고친 메모", 0.2, 1.0, "s2", True), r
    assert r["updatedAt"] >= memo["updatedAt"]
    assert c.put(f"{url}/{pdf['id']}", json={"color": "blue", "folded": True}, headers=h).json()["mark"]["color"] == "blue"
    assert c.put(f"{url}/{pdf['id']}", json={"color": "black"}, headers=h).status_code == 400
    assert c.put(f"{url}/99999", json={"color": "blue"}, headers=h).status_code == 404
    # 노트
    assert c.put(f"/api/papers/{pid}/note", json={"content": 3}, headers=h).status_code == 400
    assert c.put(f"/api/papers/{pid}/note", json={"content": "x" * 200001}, headers=h).status_code == 400
    n = c.put(f"/api/papers/{pid}/note", json={"content": "1장 다시 보기\n- 식 (3)"}, headers=h).json()["note"]
    assert n["content"] == "1장 다시 보기\n- 식 (3)" and n["updatedAt"], n
    assert c.get(url, headers={"host": LOCAL}).json()["note"]["content"] == n["content"]
    # 그림·표 자리표가 든 노트도 보낸 글 그대로(줄 바꿈·수학 글자), 다시 분석해 문단 번호가 바뀌어도 그대로
    fig_note = "앞 글 𝑃\n[[Fig. 3 | p.2 | 0.0767,0.12,0.9233,0.4113]]\n내 생각 s2\n"
    assert c.put(f"/api/papers/{pid}/note", json={"content": fig_note}, headers=h).json()["note"]["content"] == fig_note
    st.remap_segments(pid, {})
    assert st.get_note(pid)["content"] == fig_note
    # 다른 창·기기의 글을 덮지 않는다: 바탕(base)이 낡은 저장은 409. 내 앞 요청(over) 위에 잇는 것, 같은 글은 된다. base 없는 예전 화면은 그대로
    nurl = f"/api/papers/{pid}/note"
    at = st.get_note(pid)["updatedAt"]
    one = c.put(nurl, json={"content": "PC 글", "base": at}, headers=h).json()["note"]
    assert one["content"] == "PC 글"
    stale = None if one["updatedAt"] == at else at
    assert c.put(nurl, json={"content": "폰 글", "base": stale}, headers=h).status_code == 409
    assert c.put(nurl, json={"content": "폰 글", "base": None}, headers=h).status_code == 409
    assert st.get_note(pid)["content"] == "PC 글"
    assert c.put(nurl, json={"content": "PC 글", "base": None}, headers=h).status_code == 200
    assert c.put(nurl, json={"content": "PC 글 더", "base": None, "over": "PC 글"}, headers=h).status_code == 200
    now = c.get(url, headers={"host": LOCAL}).json()["note"]["updatedAt"]
    assert c.put(nurl, json={"content": "PC 글 더 더", "base": now}, headers=h).status_code == 200  # 시각은 JSON을 다녀와도 같다
    # 글이 같아도 쓴 이가 다르면 내 앞 요청이 아니다(내 줄을 다른 기기가 지운 것을 되살리지 않게). 쓴 이는 읽을 때도 알려 준다
    one = c.put(nurl, json={"content": "PC 줄", "base": c.get(url, headers={"host": LOCAL}).json()["note"]["updatedAt"], "by": "pc"}, headers=h).json()["note"]
    assert one["by"] == "pc" and c.get(url, headers={"host": LOCAL}).json()["note"]["by"] == "pc"
    assert c.put(nurl, json={"content": "폰 줄", "base": None, "over": "PC 줄", "by": "phone"}, headers=h).status_code == 409
    assert c.put(nurl, json={"content": "PC 줄", "base": None, "by": "phone"}, headers=h).status_code == 409
    again = c.put(nurl, json={"content": "PC 줄", "base": None, "by": "pc"}, headers=h)  # 답을 잃어 다시 보냄: 시각은 그대로
    assert again.status_code == 200 and again.json()["note"]["updatedAt"] == one["updatedAt"]
    assert c.put(nurl, json={"content": "PC 줄 더", "base": None, "over": "PC 줄", "by": "pc"}, headers=h).status_code == 200
    assert c.put(nurl, json={"content": fig_note}, headers=h).status_code == 200
    # 다시 분석해 문단 번호가 바뀌면: 번역 글 조각·대표 문단을 고친다. 없어진 문단의 조각은 빼되 형광펜은 남긴다
    # 요약의 근거 표시도 새 번호로(옮긴 글이 붙은 새 형식 [[s2:"…"]] 포함, 옮긴 글 안의 ']'와 따옴표도)
    st.save_summary(pid, "m", {"markdown": '가 [[s2:"fast [3] “method”, here",s3:"gone"]] 나 [[s1,s3]] 다 [[s3]]'})
    st.remap_segments(pid, {"s2": "s7", "s3": None, "s1": "s1"})
    assert st.get_summary(pid)["markdown"] == '가 [[s7:"fast [3] “method”, here"]] 나 [[s1]] 다 ', st.get_summary(pid)["markdown"]
    by = {m["id"]: m for m in st.list_marks(pid)}
    assert by[ko["id"]]["seg"] == "s7" and by[ko["id"]]["ko"] == [{"seg": "s7", "q": "빠른방법", "pre": "이논문은"}], by[ko["id"]]
    assert by[pdf["id"]]["seg"] is None and by[pdf["id"]]["rects"] == pdf["rects"] and by[memo["id"]]["seg"] == "s7"
    st.remap_segments(pid, {"s7": None})
    assert st.get_mark(pid, ko["id"])["ko"] == [] and st.get_mark(pid, ko["id"])["quote"] == "빠른 방법"
    # 밑줄(kind=ul): 형광펜과 같은 칸. 칠한 자리가 있어야 하고, 접지 않으며, 색을 바꾸고, 다시 분석하면 번역 글 조각도 같이 옮긴다
    add({"kind": "ul", "page": 1}, 400)
    ul = add({"kind": "ul", "color": "pink", "page": 1, "x": 0.1, "y": 0.2, "seg": "s1", "ko": [{"seg": "s1", "q": "밑줄글", "pre": ""}], "quote": "밑줄 글"})
    ulp = add({"kind": "ul", "page": 2, "x": 0.1, "y": 0.5, "rects": [[2, 0.1, 0.5, 0.6, 0.52]], "folded": True, "quote": "under"})
    assert (ul["kind"], ul["color"], ul["ko"], "folded" in ul) == ("ul", "pink", [{"seg": "s1", "q": "밑줄글", "pre": ""}], False), ul
    assert (ulp["kind"], ulp["color"], ulp["rects"], "folded" in ulp) == ("ul", "yellow", [[2, 0.1, 0.5, 0.6, 0.52]], False), ulp
    r = c.put(f"{url}/{ul['id']}", json={"color": "green", "folded": True}, headers=h).json()["mark"]
    assert (r["kind"], r["color"], "folded" in r) == ("ul", "green", False), r
    st.remap_segments(pid, {"s1": "s9"})
    r = st.get_mark(pid, ul["id"])
    assert (r["seg"], r["ko"]) == ("s9", [{"seg": "s9", "q": "밑줄글", "pre": ""}]), r
    assert st.get_mark(pid, ulp["id"])["rects"] == ulp["rects"]
    for m in (ul, ulp):
        assert c.delete(f"{url}/{m['id']}", headers=h).json() == {"ok": True}
    # 지우기
    assert c.delete(f"{url}/{ko['id']}", headers=h).json() == {"ok": True}
    assert c.delete(f"{url}/{ko['id']}", headers=h).status_code == 404
    assert len(c.get(url, headers={"host": LOCAL}).json()["marks"]) == 2
    assert c.delete(f"/api/papers/{pid}", headers=h).json() == {"ok": True}
    assert st.q("SELECT COUNT(*) n FROM marks WHERE paper_id=?", (pid,))[0]["n"] == 0
    assert st.q("SELECT COUNT(*) n FROM paper_notes WHERE paper_id=?", (pid,))[0]["n"] == 0


def quiet_disconnect():
    # 윈도우에서 상대가 먼저 끊은 연결(WinError 10054)을 닫을 때의 기록은 감추고, 다른 asyncio 오류는 그대로 보인다
    import asyncio
    import logging

    from paperlens.__main__ import quiet_disconnects

    seen = []
    catch = logging.Handler()
    catch.emit = lambda r: seen.append(r.getMessage())
    lg = logging.getLogger("asyncio")
    lg.addHandler(catch)
    quiet_disconnects()

    class Transport:  # asyncio가 실제로 오류를 적는 길(콜백에서 예외 → 기본 처리기)을 그대로 탄다
        def __init__(self, exc):
            self.exc = exc

        def _call_connection_lost(self):
            raise self.exc

        def other(self):
            raise self.exc

    loop = asyncio.new_event_loop()
    try:
        loop.call_soon(Transport(ConnectionResetError(10054, "현재 연결은 원격 호스트에 의해 강제로 끊겼습니다"))._call_connection_lost)
        loop.call_soon(Transport(ConnectionAbortedError(10053, "끊김"))._call_connection_lost)
        loop.call_soon(Transport(ConnectionResetError(10054, "다른 곳"))._call_connection_lost.__self__.other)
        loop.call_soon(Transport(ValueError("진짜 오류"))._call_connection_lost)
        loop.run_until_complete(asyncio.sleep(0.01))
    finally:
        loop.close()
        lg.removeHandler(catch)
    assert len(seen) == 2 and "Transport.other()" in seen[0] and "Transport._call_connection_lost()" in seen[1], seen



def quoted_citations():
    """요약의 근거 표시 [[s12:"옮긴 글"]]: 서버 정리·여러 논문 대화 자료·엑셀 쪽 번호가 옮긴 글을 견딘다"""
    from paperlens import ai, segmarks
    from paperlens.export import xlsx_export
    from paperlens.library import chats

    t = '맞다 [[s12:"the mass matrix, lumped", s99:"x y", s3]] 그리고 [[s4]] 끝 [[s7：“curly quote”]]'
    md = ai.texts.normalize_markers(t, {"s12", "s3", "s4", "s7"})
    assert md == '맞다 [[s12:"the mass matrix, lumped",s3]] 그리고 [[s4]] 끝 [[s7:"curly quote"]]', md
    assert ai.texts.strip_seg_markers(md) == "맞다  그리고  끝 ", ai.texts.strip_seg_markers(md)
    assert chats.summary_for_prompt({"markdown": md}) == "맞다 [s12, s3] 그리고 [s4] 끝 [s7]"
    pages = {"s12": 2, "s3": 5, "s4": 7, "s7": 9}
    assert xlsx_export._MARK_RE.sub(lambda m: xlsx_export._pages_text(m.group(1), pages, []), md) == "맞다 (p.2, p.5) 그리고 (p.7) 끝 (p.9)"
    # 옮긴 글 안의 ']'와 따옴표. 앞 표시가 뒤 표시를 삼키지 않고, 덜 닫힌 표시는 글자로 남는다
    t = '가 [[s12:"a method [53] was, [1]",s3:"add “detail” to s4"]] 나 [[s7:"impedance” and “loading”"]] 다 [[s4:"Time [s]|0.5|"]]'
    assert ai.texts.normalize_markers(t, set(pages)) == t
    assert ai.texts.strip_seg_markers(t) == "가  나  다 "
    assert chats.summary_for_prompt({"markdown": t}) == "가 [s12, s3] 나 [s7] 다 [s4]"
    assert xlsx_export._MARK_RE.sub(lambda m: xlsx_export._pages_text(m.group(1), pages, []), t) == "가 (p.2, p.5) 나 (p.9) 다 (p.7)"
    assert ai.texts.strip_seg_markers('가 [[s1:"not closed 나 [[s2:"x [3]"]]') == '가 [[s1:"not closed 나 '
    # 예전에 새 번호로 옮기지 못한 표시: 옮긴 글이 든 문단으로. 제 문단에 있거나, 못 찾거나, 여럿이거나, 짧거나, 옮긴 글이 없으면 그대로
    segs = [{"id": i, "plain": p} for i, p in {"s1": "We used a method [53] was new.", "s2": "Its “detail” level is fine.", "s3": "same [1] words here", "s4": "same [1] words here", "s5": "plain words here"}.items()]
    move = lambda md: segmarks.relocate(md, lambda: segs)  # noqa: E731
    assert move('가 [[s9:"a method [53] was",s2]] 나') == '가 [[s1:"a method [53] was",s2]] 나'
    assert move('[[s9:"plain words here"]] [[s5:"plain words"]]') == '[[s5:"plain words here"]] [[s5:"plain words"]]'
    # 옮긴 번호가 같은 표시 안의 다른 근거와 겹치면 하나로(옮긴 글은 남긴다)
    assert move('[[s9:"plain words here",s5:"words here",s2]] [[s5,s9:"plain words"]]') == '[[s5:"plain words here",s2]] [[s5:"plain words"]]'
    for same in ('[[s2:"“detail” level is"]]', '[[s9:"nowhere [7] at all"]]', '[[s9:"same [1] words here"]]', '[[s5:"plain words here"]]', '[[s9:"plain"]]', "[[s9]]", "[[s9,s5]]", '[[s5:"plain words",s5:"words here"]]'):
        assert move(same) == same, same


def layout_repairs():
    """레이아웃 모델이 어긋나게 잡은 영역을 분석기가 바로잡는 규칙들(19판). 수치는 'Prediction of road noise …' 4~5·11쪽에서 딴 것"""
    sp = lambda t, x0, y0, x1, y1, size=8.0, font="CharisSIL": common.Span(text=t, font=font, size=size, flags=0, bbox=(x0, y0, x1, y1), origin=(x0, y1 - 3))  # noqa: E731
    ln = lambda t, x0, y0, x1, y1, **k: common.Line(bbox=(x0, y0, x1, y1), spans=[sp(t, x0, y0, x1, y1, **k)])  # noqa: E731
    box = lambda cls, x0, y0, x1, y1, *lines: common.Box(page=1, bbox=(x0, y0, x1, y1), cls=cls, lines=list(lines))  # noqa: E731
    page = lambda *boxes: common.PageRaw(0, 595, 794, 0, list(boxes), [], [], 0, 0, True, 0)  # noqa: E731
    texts = lambda b: [common._line_text(l) for l in b.lines]  # noqa: E731

    # 1) 어느 영역에도 반 넘게 들지 못한 조각: 큰 괄호 '('는 걸친 수식 영역에, 식 번호 '(4)'는 같은 높이의 수식에. 낱말은 그대로 남는다
    para = box("text", 37.6, 569.3, 288.7, 598.4, ln("The blocked force of the in situ cases can be derived as", 37.6, 588.8, 235, 601.8))
    eq5 = box("formula", 37.6, 608.1, 288.7, 618.8, ln("f = H u,", 37.6, 603.9, 91.8, 620.6))
    eq4 = box("formula", 37, 547.7, 80, 557.8, ln("u = H f,", 37.6, 545.4, 80, 561.2))
    paren, num, word = ln("(", 56.2, 603.9, 58.2, 611.1, font="TeX_CM_Maths_Extension"), ln("(4) ", 278.2, 545.9, 291, 559), ln("as", 315, 300, 323, 313)
    boxes = [para, eq5, eq4]
    assert columns._place_fragments([paren, num, word], boxes, 595) == [word]
    assert "(" in texts(eq5) and "(4)" in texts(eq4) and len(para.lines) == 1, (texts(eq5), texts(eq4))
    # 2) 번호만 든 영역(머리말로 잡힌 것도)은 같은 높이 왼쪽 식에 합친다. 사이에 다른 글 영역이 있으면(옆 단) 합치지 않는다
    f, n = box("formula", 62, 53, 181, 68, ln("θ = argmin L", 62.9, 48, 180, 63.7)), box("page-header", 490.3, 54.5, 505.2, 61.3, ln("(15)", 490.3, 50.7, 505.2, 63.7))
    boxes = [f, n]
    columns._join_formula_numbers(boxes, 544)
    assert boxes == [f] and texts(f) == ["θ = argmin L", "(15)"] and f.bbox[2] == 505.2
    f, mid, n = box("formula", 38, 100, 200, 112, ln("a = b", 38, 100, 200, 112)), box("text", 307, 95, 480, 115, ln("some text of the other column", 307, 100, 480, 112)), box("formula", 540, 100, 560, 112, ln("(7)", 540, 100, 560, 112))
    boxes = [f, mid, n]
    columns._join_formula_numbers(boxes, 595)
    assert len(boxes) == 3
    # 식이 글 영역의 한 줄로 잡혔으면 그 글 영역에 번호를 넣는다 → 그 행이 번호 붙은 식으로 떼어진다(본문 글꼴로 짠 식도)
    t = box("text", 37.6, 466, 364, 509, ln("the accelerance of each part and the force of the source as", 37.6, 478.6, 291, 493.2), ln("f = (H + H) H f.", 37.6, 493.6, 128.6, 510.3))
    n = box("formula", 539.6, 500, 560, 506.9, ln("(A.6) ", 539.6, 496.2, 560, 509.3))
    pr = page(t, n)
    columns._join_formula_numbers(pr.boxes, 595)
    assert pr.boxes == [t] and "(A.6)" in texts(t)
    formulas._split_text_display_math([pr])
    assert [(b.cls, len(b.lines)) for b in pr.boxes] == [("text", 1), ("formula", 2)], pr.boxes
    # 3) 두 단 읽기 순서: 왼쪽 단 맨 아래 문단이 오른쪽 단 뒤로 밀린 것을 앞으로
    para = lambda x0, y, first, last: box("text", x0, y, x0 + 253, y + 34, ln(first, x0, y, x0 + 253, y + 10), ln("middle line of the paragraph", x0, y + 12, x0 + 253, y + 22), ln(last, x0, y + 24, x0 + 200, y + 34))  # noqa: E731
    l1, r1, l2 = para(38, 100, "The first paragraph", "ends here."), para(307, 100, "the system is modified", "is essential."), para(38, 715, "Predicting the response when", "the stiffness of")
    boxes = [l1, r1, l2]
    columns._fix_column_order(boxes, 595)
    assert boxes == [l1, l2, r1]
    # 두 단에 걸친 그림은 글의 흐름을 가르지 않는다(왼쪽 단을 그림 위아래로 다 읽고 오른쪽 단으로). 두 단에 걸친 '글'은 띠를 가른다
    a, b_, c, d = para(38, 100, "Left top", "ends here."), para(307, 100, "Right top", "ends here."), para(38, 520, "Left bottom", "ends here."), para(307, 520, "Right bottom", "ends here.")
    boxes = [a, b_, box("picture", 60, 300, 540, 500), c, d]
    columns._fix_column_order(boxes, 595)
    assert [x.cls == "picture" or x for x in boxes] == [a, c, True, b_, d]
    wide_text = box("text", 38, 300, 560, 340, ln("A full-width paragraph between the two bands.", 38, 300, 560, 310))
    boxes = [a, b_, wide_text, c, d]
    columns._fix_column_order(boxes, 595)
    assert boxes == [a, b_, wide_text, c, d]
    # 넓은 영역 없이 위아래 두 덩어리로 짜인 쪽(위: 두 단 초록, 아래: 두 단 본문)은 모델의 '왼·오·왼·오'가 맞다: 문장이 그렇게 이어진다
    absl, absr = para(38, 250, "It is essential to include", "based on Latin Hypercube"), para(307, 250, "sampling and it is shown", "of uncertain parameters.")
    head = box("section-header", 38, 469, 120, 482, ln("Introduction", 38, 469, 120, 482))
    intl, intr = para(38, 499, "The acoustic quality", "In fact"), para(307, 486, "it simply ignores the uncertainty", "computational efficiency.")
    boxes = [absl, absr, head, intl, intr]
    columns._fix_column_order(boxes, 595)
    assert boxes == [absl, absr, head, intl, intr]
    # 4) 수식 영역에 든 문단: 마지막 짧은 줄('derived as')까지 글로 떼고, 한 줄 전체가 문장이면 글로 본다
    rows = [ln("Therefore, the FRF of the modified system, which is the relation", 37.6, 211.4, 288.7, 225.9), ln("between the input force and output response of the model, can be", 37.6, 222.5, 291, 235.6), ln("derived as ", 37.6, 232.9, 76.1, 245.9), ln("H = H − H H H.", 37.6, 253.3, 202.4, 267.4), ln("(11) ", 273.7, 253.4, 291, 266.4)]
    three = lambda y: [ln("left or right column body text line", 37.6, y + 12 * i, 291, y + 12 * i + 10) for i in range(3)]  # noqa: E731
    pr = page(box("text", 37.6, 276, 291, 329, *three(276)), box("formula", 37, 211, 292, 269, *rows))
    formulas._split_formula_prose([pr])
    assert [(b.cls, len(b.lines)) for b in pr.boxes] == [("text", 3), ("text", 3), ("formula", 2)], pr.boxes
    one = page(box("formula", 84, 776, 471, 791, ln("for n pseudo-random samples and a variance of the model, the convergence rate of MC is slow.", 84.4, 776.4, 470.8, 790.4)))
    formulas._split_formula_prose([one])
    assert one.boxes[0].cls == "text"
    # 첨자로 쓴 이름표(f^int)는 낱말로 세지 않는다
    assert prose_rows._row_prose_stats([common.Line(bbox=(0, 0, 50, 10), spans=[sp("f", 0, 0, 5, 10), sp("int", 5, 0, 12, 6, size=5.2), sp("= H u", 14, 0, 50, 10)])])[1] == 0
    # 5) 두 단에 걸쳐 잡힌 수식 영역(왼쪽 단의 식 + 오른쪽 단의 문단)은 단별로 나눈다. 쪽 폭을 다 쓰는 식(문장 없음)은 그대로
    col = [box("text", 38, 60, 291, 96, *[ln("Left column body text line here.", 38, 60 + 12 * i, 291, 70 + 12 * i) for i in range(3)]), box("text", 306.6, 60, 560, 96, *[ln("Right column body text line here.", 306.6, 60 + 12 * i, 560, 70 + 12 * i) for i in range(3)])]
    mixed = [ln("μ = 1 N", 37.6, 647, 99.6, 664), ln("U(x, y),", 73.5, 654, 178.6, 668), ln("One appealing advantage of using the expansion lies on the fact", 318.6, 643, 560, 656), ln("that the statistical moments can be easily derived from them", 306.6, 653.4, 560, 666.5)]
    cross = box("formula", 37, 646, 561, 729, *mixed)
    cross.raw = list(mixed)
    pr = page(*col, cross)
    columns._split_cross_column([pr])
    # 나눈 뒤 읽기 순서도 단별로: 왼쪽 글, 왼쪽 식, 오른쪽 글, 오른쪽 (문단이 든) 영역
    assert [(b.cls, len(b.lines), b.bbox[0] < 300) for b in pr.boxes] == [("text", 3, True), ("formula", 2, True), ("text", 3, False), ("formula", 2, False)]
    wide_eq = [ln("a = b + c", 37.6, 647, 200, 664), ln("(12)", 540, 647, 560, 664)]
    w = box("formula", 37, 646, 561, 665, *wide_eq)
    w.raw = list(wide_eq)
    pr = page(*col, w)
    columns._split_cross_column([pr])
    assert pr.boxes[2] is w
    # 6) 그림·표 영역에 묻힌 캡션을 떼어 낸다(번역되게)
    fig = box("picture", 358, 651, 506, 659, ln("Fig. 20. Same as Fig. 19 but for the variance.", 358.7, 651.8, 505.5, 658.8, size=7.2))
    tab = box("table", 163.5, 232, 428.7, 332, ln("Table III. Retained substructural mode numbers in the hyper-", 163.5, 232.1, 428.7, 245.9, size=9.5), ln("boloid shell problem.", 255.8, 245, 336.5, 253.7, size=9.5), ln("CMS", 169.5, 267.4, 188.4, 275.6, size=9), ln("Case 1 2", 258.9, 263.7, 421.4, 278.7, size=9))
    pr = page(fig, tab)
    figures._split_float_captions([pr])
    assert [(b.cls, len(b.lines)) for b in pr.boxes] == [("caption", 1), ("caption", 2), ("table", 2)] and pr.boxes[2].bbox[1] > 260, pr.boxes
    # 그림·표로 잡힌 번호 붙은 식은 수식으로(모든 행이 식 행일 때만)
    pic = box("picture", 69, 554, 296, 584, ln("l(f) = N Σ |F|(f),", 69, 560, 195, 575), ln("(29)", 279, 562, 295, 574))
    pr = page(pic)
    formulas._split_text_display_math([pr])
    assert pic.cls == "formula"
    # 7) 한 줄이 두 영역으로 갈려 잡힌 것은 잇는다(같은 높이, 바로 이어짐)
    head = box("text", 37.6, 466, 364.5, 493, ln("By applying the compatibility condition, the interface force f", 37.6, 466.4, 364.5, 481.4), ln("the accelerance of each part as", 37.6, 478.6, 214.6, 493.2))
    tail = box("text", 357.7, 470.9, 560, 479, ln("2 can be expressed in terms of the excitation force and", 357.7, 467.3, 560, 481.4))
    boxes = [head, tail]
    columns._join_row_tails(boxes)
    assert boxes == [head] and len(head.lines) == 3 and head.bbox[2] == 560
    # 8) 같은 Mathematical Pi 글꼴이 번호 이름으로 든 엘스비어 PDF: 식 번호 'ð19Þ' → '(19)'
    # (이 글꼴의 숫자는 기호다: '2' = ∈, '1' = ∞. 식 번호의 숫자는 본문 글꼴이라 그대로)
    assert font_maps._map_font_chars("ðÞ ¼ þ 2", "AdvP4C4E74") == "() = + ∈" and font_maps._map_font_chars("@p=@n", "AdvP4C4E51") == "∂p/∂n"
    # Mathematical Pi 1: 그리스 문자가 영문자 자리에(본문에 'x는 진동수', 'r는 응력'으로 뽑히던 것). 숫자 자리에 연산자가 든 글꼴도
    assert font_maps._map_font_chars("r(u) + qx2", "AdvPSMP10") == "σ(φ) + ρω2" and font_maps._map_font_chars("K 5 2v", "AdvPS586B") == "K = −v"
    # 9) 수식 영역 속의 낱말뿐인 행('and', 'where:', 문단의 끝 낱말 'weight.')은 글이다. 함수 이름·변수뿐인 행은 아니다
    row = lambda t, **k: [ln(t, 100, 100, 160, 110, **k)]  # noqa: E731
    assert prose_rows._pure_words(row("and")) and prose_rows._pure_words(row("where:")) and prose_rows._pure_words(row("weight.")) and prose_rows._pure_words(row("for bilinear elements it becomes"))
    assert not prose_rows._pure_words(row("max")) and not prose_rows._pure_words(row("x = 2")) and not prose_rows._pure_words(row("Hz")) and not prose_rows._pure_words(row("and", font="CMMI10"))
    f1, mid, f2 = ln("a = b + c", 60, 100, 200, 110), ln("and", 38, 114, 55, 124), ln("d = e + f", 60, 128, 200, 138)
    pr = page(box("formula", 38, 100, 290, 138, f1, mid, f2))
    formulas._split_formula_prose([pr])
    assert [(b.cls, texts(b)) for b in pr.boxes] == [("formula", ["a = b + c"]), ("text", ["and"]), ("formula", ["d = e + f"])]
    # 10) 번호 없이 따로 놓인 식: 문단 영역 안에서 위 문장 줄과 눈에 띄게 떨어진 수식 행은 수식 영역으로 뗀다. 줄 간격대로 이어진 수식 줄은 문단의 줄이다
    mf = "CMMI10"
    words = [ln("where h is the plate thickness and the stiffness is given as", 38, 100, 290, 110), ln("with the usual definition of the matrix entries listed below", 38, 111, 290, 121)]
    pr = page(box("text", 38, 100, 290, 143, *words, ln("κ(ξ) = κ(ξ, ξ, ξ) = [K K + K]", 60, 133, 230, 143, font=mf)))
    formulas._split_text_display_math([pr])
    assert [b.cls for b in pr.boxes] == ["text", "formula"], [b.cls for b in pr.boxes]
    pr = page(box("text", 38, 100, 290, 132, *words, ln("κ(ξ) = κ(ξ, ξ, ξ) = [K K + K]", 38, 122, 230, 132, font=mf)))
    formulas._split_text_display_math([pr])
    assert [b.cls for b in pr.boxes] == ["text"]
    # 11) 한 영역에 묶인 두 문단은 첫 줄 들여쓰기로 나눈다(앞 줄이 문장 부호로 짧게 끝날 때만: '… is given by' 아래 들여 놓인 줄은 아니다)
    two = box("text", 38, 100, 290, 144, ln("The first paragraph fills the whole line of the column here", 38, 100, 290, 110), ln("and ends early.", 38, 111, 110, 121), ln("A second paragraph starts with an indented first line and", 50, 122, 290, 132), ln("continues to the left edge of the column.", 38, 133, 220, 143))
    assert [len(b.lines) for b in paragraphs._indent_paragraphs(two, ended=True)] == [2, 2]
    two.lines[1] = ln("is given by", 38, 111, 110, 121)
    assert len(paragraphs._indent_paragraphs(two, ended=True)) == 1
    # 12) 그림 이미지 위에 얹힌 글(흐름도 상자의 글)은 그림 글자다. 쪽 글자 대부분이 이미지 안에 있는 스캔한 쪽은 그대로
    label = box("text", 150, 120, 380, 132, ln("Selection of design parameters through the transfer path", 150, 120, 380, 132))
    body = [box("text", 38, 520 + 12 * i, 560, 530 + 12 * i, ln("An ordinary body sentence of the paper that is long enough to count here.", 38, 520 + 12 * i, 560, 530 + 12 * i)) for i in range(6)]
    pr = common.PageRaw(0, 595, 794, 0, [label, *body], [l for b in [label, *body] for l in b.lines], [(100, 60, 450, 500)], 0, 0, True, 0)
    figures._image_labels([pr])
    assert label.cls == "picture" and all(b.cls == "text" for b in body)
    scan = box("text", 150, 120, 380, 132, ln("Selection of design parameters through the transfer path", 150, 120, 380, 132))
    pr = common.PageRaw(0, 595, 794, 0, [scan], scan.lines, [(100, 60, 450, 500)], 0, 0, True, 0)
    figures._image_labels([pr])
    assert scan.cls == "text"
    # 13) 식 번호와 문장이 함께 든 '표'는 본문이다(식 행만 수식으로 뗀다)
    rows = [ln("where p is a vector of the operational response predictions of the model and", 38, 300 + 12 * i, 560, 310 + 12 * i) for i in range(3)]
    eq = common.Line(bbox=(200, 260, 560, 272), spans=[sp("p = H f", 200, 260, 260, 272, font="CMMI10"), sp("(37)", 540, 260, 560, 272)])
    pr = page(box("table", 38, 260, 560, 340, eq, *rows))
    formulas._split_text_display_math([pr])
    assert [b.cls for b in pr.boxes] == ["formula", "text"], [b.cls for b in pr.boxes]
    # 14) AIP의 Mathematical Pi: 글자 정보 없는 기호(제어 문자)는 글꼴 인코딩 표의 글리프 이름으로 읽는다(번호는 부분 글꼴마다 다르다:
    # 6505의 MathematicalPi-One에서 1은 π, 2는 ω). Elsevier의 Adv… 글꼴 제어 문자는 □ 그대로
    doc = pymupdf.open()
    pg = doc.new_page()
    enc = doc.get_new_xref()
    doc.update_object(enc, "<< /Type /Encoding /Differences [ 1 /H9266 /H9275 /H20849 /H6018 ] >>")
    fx = doc.get_new_xref()
    doc.update_object(fx, f"<< /Type /Font /Subtype /Type1 /BaseFont /ABCDEF+MathematicalPi-One /Encoding {enc} 0 R >>")
    doc.xref_set_key(pg.xref, "Resources", f"<< /Font << /F9 {fx} 0 R >> >>")
    assert font_maps._named_glyphs(pg) == {"MathematicalPi-One": {"\x01": "π", "\x02": "ω", "\x03": "(", "\x04": "̲"}}, font_maps._named_glyphs(pg)
    doc.close()
    # TeX 글꼴을 다시 번호 매긴 부분 글꼴: 글리프 이름의 제어 문자 이름이 TeX 자리(/FF = 12 = fi). 이음 글자는 수식 글꼴이 아니면
    # 어느 글꼴이든, 그리스 글자·악센트는 확인한 글꼴(TEX_FONTS)만
    doc = pymupdf.open()
    pg = doc.new_page()
    fonts = []
    for i, (base, diff) in enumerate([("MacmillanRoman", "44 /CR 58 /FF 86 /DC3"), ("OtherRoman", "44 /CR 80 /SOH"), ("OtherMath", "58 /FF")]):
        enc, fx = doc.get_new_xref(), doc.get_new_xref()
        doc.update_object(enc, f"<< /Type /Encoding /Differences [ {diff} ] >>")
        doc.update_object(fx, f"<< /Type /Font /Subtype /Type1 /BaseFont /ABCDE{'FGH'[i]}+{base} /Encoding {enc} 0 R >>")
        fonts.append(f"/F{i} {fx} 0 R")
    doc.xref_set_key(pg.xref, "Resources", f"<< /Font << {' '.join(fonts)} >> >>")
    assert font_maps._tex_glyphs(pg) == {"MacmillanRoman": {44: "fl", 58: "fi", 86: "´"}, "OtherRoman": {44: "fl"}}, font_maps._tex_glyphs(pg)
    doc.close()
    assert "MathematicalPi-One" not in font_maps.FONT_CHAR_MAPS
    assert font_maps._map_font_chars("a \x05 b", "AdvP4C4E59") == "a □ b"
    # 결합 기호만 든 조각은 가로로 더 겹친 옆 글자에 붙인다(행렬 밑줄 M̲, 글자 앞에 찍힌 폭 없는 벡터 화살표 n⃗)
    mk = lambda t, x0, x1: common.Span(text=t, font="F", size=10, flags=0, bbox=(x0, 100, x1, 110), origin=(x0, 108), chars=tuple((x0, x1) for _ in t.replace(" ", "")))  # noqa: E731
    assert [s.text for s in raw_lines._trailing_marks([mk("M", 355.8, 364.1), mk("̲", 358.4, 361.7), mk(" s", 364.7, 368)])] == ["M̲", " s"]
    assert [s.text for s in raw_lines._trailing_marks([mk("vector", 53.7, 82.6), mk("⃗", 82.6, 82.6), mk("n(", 86.0, 96.3)])] == ["vector", "n⃗("]
    # 1~2쪽 출판 정보: 접수 이력과 저자 키워드
    assert patterns.HISTORY_RE.search("(Received 25 September 2007; revised 5 February 2008; accepted 8 June 2008)")
    assert patterns.KEYWORDS_LEAD_RE.match("Author keywords: Random systems; Structural dynamics")
    assert rich_text.fix_text("Karhunen-Lo□eve, Poincar□e, Sec‚gin, a□b") == "Karhunen-Loeve, Poincare, Seçgin, a□b"
    # 내어쓰기 목록('(2) The …' 다음 줄이 들어감, 마지막 줄까지 오른쪽 끝이 맞음)은 양쪽 정렬(오른쪽 정렬로 보면 번역 줄머리가 들쭉날쭉),
    # 둘째 줄만 들어간 두 줄 제목은 가운데 정렬 그대로
    def lay(kind, xs):
        lines = [common.Line(bbox=(x0, 100 + 12 * i, x1, 110 + 12 * i), spans=[common.Span(text="word " * 8, font="Times", size=10, flags=0, bbox=(x0, 100 + 12 * i, x1, 110 + 12 * i), origin=(x0, 108 + 12 * i))]) for i, (x0, x1) in enumerate(xs)]
        return overlay._block_layout(common.Box(page=1, bbox=(50, 100, 300, 110 + 12 * len(xs)), cls="text", lines=lines, kind=kind)).get("al")
    assert lay("list", [(50, 300)] + [(62, 300)] * 4) == "j"
    assert lay("title", [(50, 300), (80, 270)]) == "c"
    # 같은 자리에서 시작하는 빈 문단과 글 문단: 분석 결과가 같으면 문단 번호도 그대로 짝짓는다(글 문단의 번역이 '이전 번역'이 되던 것)
    st = {"blocks": [{"id": "b1", "page": 1, "bbox": [54, 298, 290, 300]}, {"id": "b2", "page": 1, "bbox": [54, 298, 290, 330]}],
          "segments": [{"id": "s1", "kind": "text", "page": 1, "blocks": ["b1"], "text": ""}, {"id": "s2", "kind": "text", "page": 1, "blocks": ["b2"], "text": "for constant elements"}]}
    assert reanalyze.segment_mapping(st, st) == {"s1": "s1", "s2": "s2"}
    # 본문 글꼴 쉼표(괄호 밖)는 수식을 잇지 않는다('speed of sound c, Y represents'), 괄호 안 쉼표는 잇는다(G(x, y))
    S = lambda t, f, x0, x1, y0=100, y1=110, oy=108: common.Span(text=t, font=f, size=10, flags=0, bbox=(x0, y0, x1, y1), origin=(x0, oy))  # noqa: E731
    assert rich_text.assemble_line([S("sound", "cmr10", 50, 80), S(" c", "cmmi10", 80, 88), S(",", "cmr10", 88, 91), S(" Y", "cmmi10", 91, 100), S(" ", "cmr10", 100, 104), S("represents", "cmr10", 104, 150)])[0] == "sound <m>c</m>, <m>Y</m> represents"
    assert rich_text.assemble_line([S("G(", "cmmi10", 50, 60), S("x", "cmmi10", 60, 66), S(",", "cmr10", 66, 69), S(" y", "cmmi10", 69, 76), S(")", "cmr10", 76, 80), S(" is", "cmr10", 80, 90)])[0] == "<m>G(x, y)</m> is"
    # 글자 위에 얹힌 글자 정보 없는 악센트(□)는 그 글자와 한 수식 조각('where Ã is'가 'Ā A'로 보이던 것)
    assert rich_text.assemble_line([S("where", "T", 309.8, 334.4, 529.2, 538.2, 536), S("�", "Adv", 339.2, 344.2, 525.7, 535.7, 533.5), S("A", "T", 337.4, 343.6, 529.2, 538.2, 536), S(" is", "T", 343.6, 355, 529.2, 538.2, 536)])[0] == "where <m>□A</m> is"
    # 앞 낱말 끝과 다음 글자 사이 빈칸에 찍힌 폭 없는 화살표는 다음 글자의 것('if' ⃗ 'y' → 'if y⃗')
    assert [s.text for s in raw_lines._trailing_marks([mk("if", 364.2, 370.6), mk("⃗", 370.6, 370.6), mk("y", 375.7, 382.3)])] == ["if", "y⃗"]
    # 25판: 소프트 하이픈으로 나뉜 낱말, Elsevier Pi·필기체·겹선체 글꼴, 단계 이름표·목록 번호 줄
    assert rich_text.fix_text("automotive in­ dustry") == "automotive industry"
    assert font_maps._map_font_chars("O", "MIAECC+AdvPi2") == "Ω" and font_maps._map_font_chars("G", "AdvPi1") == "Γ" and font_maps._map_font_chars("/", "AdvEls-ent2") == "⟨"
    assert font_maps._map_font_chars("U", "ABCDEF+txbsy") == "𝒰" and font_maps._map_font_chars("R", "TimesMath-LatinOpenFace") == "ℝ" and font_maps._map_font_chars("{", "txsy") == "{"
    assert patterns.STEP_LABEL_RE.match("Step 2: First set of PCE and coordinate transformation:") and not patterns.STEP_LABEL_RE.match("Step 2 shows that")
    assert all(patterns.LIST_ITEM_LINE_RE.match(t) for t in ("1) Calculate a set", "(iv) The dynamic", "(a) simulate", "Plate 2: dimensions", "3. get an"))
    assert not patterns.LIST_ITEM_LINE_RE.match("2020) and the")
    assert rich_text.assemble_line([S("entity,", "T", 10, 40), S(" ", "T", 40, 43), S("�", "Adv", 43, 48, 98, 106, 104), S("y", "T", 43, 48), S(" is", "T", 48, 60)])[0] == "entity, <m>□y</m> is"
    # 26판: 표준 글리프 이름(Elsevier RMTMI의 /Omega1), CRediT 저자 역할 문단
    assert font_maps.AIP_GLYPHS["Omega1"] == "Ω" and font_maps.AIP_GLYPHS["partialdiff"] == "∂"
    assert patterns.CREDIT_RE.match("Sophie Cram: Writing – review & editing, Visualization") and len(patterns.CREDIT_ROLE_RE.findall("Results: Writing a report")) < 2
    # 27판: 위아래 두 식과 그 사이 글 한 줄을 한 수식 영역으로 잡은 것 → 윗식 · 글 · 아랫식(식 앞뒤 문장 조각이 한 문단으로 이어지지 않게)
    eqs = box("formula", 102, 481, 298, 576, ln("argmin Σ (X − Σ x Ψ)^2 . (9)", 102, 481, 297, 516), ln("X = {X, X, …, X}^T (10)", 124, 533, 297, 556), ln("x = {x, x, …, x}^T (11)", 138, 559, 297, 575))
    intro = box("text", 72, 522, 204, 532, ln("Introducing the vector notations", 72, 519.4, 203.7, 532.9))
    pr = page(eqs, intro)
    formulas._split_formula_at_text([pr])
    assert [(b.cls, len(b.lines)) for b in pr.boxes] == [("formula", 1), ("text", 1), ("formula", 2)], pr.boxes
    # 27판: 두 단에 걸친 수식 영역도 양쪽에 저마다 식 번호가 있으면 단별로 나눈다(왼쪽 식 (28)과 오른쪽 식 (34))
    two = [ln("P(h | f) = N(K h, K)", 70, 647, 240, 664), ln("(28)", 276, 647, 291, 664), ln("K = [cov + σ I]", 318, 650, 500, 664), ln("(34)", 540, 650, 560, 664)]
    tw = box("formula", 69, 646, 561, 665, *two)
    tw.raw = list(two)
    pr = page(*col, tw)
    columns._split_cross_column([pr])
    assert [(b.cls, b.bbox[0] < 300) for b in pr.boxes if b.cls == "formula"] == [("formula", True), ("formula", False)], pr.boxes
    # 28판: 여는 괄호로 끝난 수식 뒤의 짧은 글자와 닫는 괄호는 수식 안으로(σ(f)), 큰 괄호 + 작은 첨자 줄(']ᵀ')은 괄호 줄,
    # 홀로 선 악센트는 수식, Elsevier 악센트 글꼴의 제어 코드, 수식 옆에 선으로 그린 꺾쇠는 수식 그림에
    assert rich_text._absorb_brackets("deviation, <m>σ(</m> f), both") == "deviation, <m>σ(f)</m>, both"
    assert rich_text._absorb_brackets("see <m>x (</m>Fig. 2)") == "see <m>x</m> (Fig. 2)"  # (45판: 빈칸 뒤 짝 없는 여는 괄호는 밖으로)
    big = common.Line(bbox=(139.7, 557.7, 149.9, 572.9), spans=[sp("]", 139.7, 557.7, 144.8, 572.9, size=11), sp("T", 144.8, 563.3, 149.9, 570.4, size=7.7)])
    assert line_order._bracket_line(big) and not line_order._bracket_line(common.Line(bbox=(0, 0, 9, 9), spans=[sp("(x", 0, 0, 9, 9)]))
    assert font_maps._map_font_chars("", "AdvP4C4E59") == "´" and rich_text.fix_text("Poincar´e and Lo`eve") == "Poincaré and Loève"
    mb = [[318.5, 671.0, 345.2, 687.2, 679.3, 10.0]]
    bx_ = types.SimpleNamespace(page=4, _math=mb, _words=None)
    rich_text._grow_math_to_drawings([bx_], {4: [(315.0, 673.6, 317.7, 680.8), (315.0, 680.8, 317.7, 688.1), (345.7, 673.6, 348.4, 680.8), (50.9, 615.1, 300.1, 761.8)]})
    assert mb[0][0] == 315.0 and mb[0][2] == 348.4, mb
    # 위아래로 쌓인 첨자(Φ_det^(i))는 아래첨자 묶음 다음에 위첨자 묶음
    phi = [sp("Φ", 94.3, 614.5, 101.6, 626.1, size=9.5), sp("(i", 101.6, 614.5, 106.2, 621.1, size=6.6), sp("det", 101.8, 622.0, 111.5, 629.0, size=6.6), sp(")", 106.2, 614.5, 108.6, 621.1, size=6.6)]
    rich_, _pl = rich_text.assemble_line([sp("Let us note the mode", 10, 615, 90, 626.1, size=9.5), sp(" ", 90, 615, 94.3, 626.1, size=9.5)] + phi + [sp(" is also an eigenvector", 108.6, 615, 200, 626.1, size=9.5)])
    assert "Φ<sub>det</sub><sup>(i)</sup>" in rich_, rich_
    # 29판: 본문 줄 속 굵은 한 글자 변수는 원문 그림 자리로(제목처럼 굵은 줄은 아님), 확장 글꼴의 큰 괄호만 수식(본문 글꼴의 인용 괄호는 아님)
    body_sp = lambda t, x0, x1, font="NimbusRomNo9L-Regu", flags=4: common.Span(text=t, font=font, size=10, flags=flags, bbox=(x0, 100, x1, 110), origin=(x0, 108))  # noqa: E731
    line_ = [body_sp("respectively,", 10, 60), body_sp(" ", 60, 63), body_sp("R", 63, 70, "NimbusRomNo9L-MediItal", 22), body_sp(" is the coupling matrix", 70, 180)]
    assert [w[-1] for w in rich_text._bold_letters(line_, 10, 108)] == ["R"]
    assert rich_text._bold_letters([body_sp("Results", 10, 60, "Times-Bold", 20), body_sp(" A", 60, 70, "Times-Bold", 20)], 10, 108) == []
    ext = common.Span(text="]", font="AdvP4C4E46", size=11, flags=0, bbox=(139.7, 557.7, 144.8, 572.9), origin=(139.7, 566.1))
    cite = common.Span(text="[", font="CharisSIL", size=6.4, flags=0, bbox=(10, 100, 13, 110.4), origin=(10, 106))
    assert rich_text._tall_bracket(ext, 11, "AdvTimes") and not rich_text._tall_bracket(cite, 6.4, "CharisSIL-Italic")
    # 덮개 구멍: 바깥에서 걸쳐 들어온 그림 조각만(덮개 안에 통째로 든 밑줄, 덮개를 크게 차지하는 테두리는 빼고)
    lay_ = {"tb": [49.6, 608.3, 324.8, 620.0], "fs": 7.2, "bl": 616.9}
    assert overlay._cover_holes(lay_, [(300, 604, 306, 612.5), (60, 618, 100, 618.5), (40, 500, 330, 640)]) == [[300, 609.7, 306, 612.5]]


def overbars():
    """선으로 그린 윗줄(평균 k̄)은 그 글자 앞의 악센트 '¯'로 읽는다(글자와 합쳐져 k̄). 분수의 가로줄은 아니다"""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "and k is the mean value of k", fontsize=10)
    k = page.search_for("k is")[0]
    page.draw_rect(pymupdf.Rect(k.x0, 91.8, k.x0 + 5, 92.2), color=None, fill=(0, 0, 0))
    # 분수 a/b: 가로줄 바로 아래에 본문 기준선('x =')이 있다
    page.insert_text((72, 200), "x =", fontsize=10)
    page.insert_text((95, 194), "a", fontsize=10)
    page.insert_text((95, 206), "b", fontsize=10)
    page.draw_rect(pymupdf.Rect(94, 196.8, 101, 197.2), color=None, fill=(0, 0, 0))
    lines, _ = raw_lines._raw_lines(page)
    bars = [l for l in lines if common._line_text(l) == "¯"]
    assert len(bars) == 1 and abs(bars[0].bbox[0] - k.x0) < 1 and bars[0].bbox[2] < k.x0 + 5, [l.bbox for l in bars]
    merged = line_order._order_lines([l for l in lines if l.bbox[1] < 150])
    assert [rich_text.assemble_line(l.spans)[1] for l in merged] == ["and k̄ is the mean value of k"], [rich_text.assemble_line(l.spans)[1] for l in merged]
    doc.close()
    # 따로 뽑힌 악센트는 조각 안의 제 글자 바로 앞에 끼운다(q̈의 ¨이 'Mq' 뒤에 남거나 다음 낱말의 첫 글자에 붙지 않게)
    sp = lambda t, x0, x1, cs: common.Span(text=t, font="F", size=10, flags=0, bbox=(x0, 100, x1, 110), origin=(x0, 108), chars=cs)  # noqa: E731
    a = common.Line(bbox=(100, 100, 130, 110), spans=[sp("Mq", 100, 112, ((100, 107), (107, 112))), sp("the", 116, 130, ((116, 120), (120, 125), (125, 130)))])
    b = common.Line(bbox=(107.5, 98, 111.5, 104), spans=[sp("¨", 107.5, 111.5, ((107.5, 111.5),))])
    assert [p.text for p in line_order._merge_pieces(a, b)] == ["M¨q", "the"] and rich_text.fix_text("M¨q") == "Mq̈"


def front_matter_kinds():
    """저자 줄 'K. Sepahvand a, M. Scheffler b'는 'A. 소제목'이 아니다(저자·소속은 번역하지 않는다).
    '(continued on next page)'는 본문이 아니고, 줄 번호 1: 2: 3: 을 매긴 알고리즘 상자는 코드처럼 원문 그대로 둔다"""

    def box(cls, text, y, size=8.0, font="Times", x0=40.0, x1=400.0, rows=None):
        rows = rows or [text]
        lines = [common.Line(bbox=(x0, y + 10 * i, x1, y + 10 * i + 9), spans=[common.Span(text=t, font=font, size=size, flags=0, bbox=(x0, y + 10 * i, x1, y + 10 * i + 9), origin=(x0, y + 10 * i + 7))]) for i, t in enumerate(rows)]
        return common.Box(page=1, bbox=(x0, y, x1, y + 10 * len(rows)), cls=cls, lines=lines)

    body = ["This sentence is ordinary body text of the paper and it is long enough to set the body size.", "It continues over several lines so that the analyzer can see what a paragraph looks like here."]
    pr = common.PageRaw(0, 595, 794, 0, [
        box("title", "Uncertainty quantification of composite plates", 60, size=14),
        box("section-header", "K. Sepahvand a, M. Scheffler b, S. Marburg a", 90, size=10),
        box("text", "a Institute of Mechanics, Universität der Bundeswehr Munich, Germany", 110, size=6.5),
        box("section-header", "Abstract", 140, font="Times-Bold"),
        box("text", "", 160, rows=body * 3),
        box("section-header", "1. Introduction", 240, font="Times-Bold"),
        box("text", "", 260, rows=body * 4),
        box("text", "(continued on next page)", 320, size=6.5, x0=330.0),
        box("list-item", "", 350, rows=["1: Input: the reference set", "2: for each sample do", "3: evaluate the model", "4: end for"]),
        # 관사로 끝난 문단은 옆 단의 대문자 약어로 시작하는 글과 이어진다(번호 붙은 목록 항목과는 아니다)
        box("text", "", 420, x1=290.0, rows=["In practice, we begin by defining an error as the", "distance between the surrogate model and the"]),
        box("text", "", 100, x0=310.0, x1=560.0, rows=["PCE for a finite set of randomly sampled input", "variables of the given size, defined as follows."]),
        # 이름표만 든 캡션 아래의 긴 설명(이름표와 왼쪽 끝이 맞음)은 그 캡션에 붙는다
        box("caption", "Table 1", 500, size=6.5, x1=70.0),
        box("text", "", 510, size=6.5, x1=560.0, rows=["Convergence with refined timestep size in the three considered time integration schemes for the example of a radial wave,"] * 3),
    ], [], [], 0, 0, True, 0)
    res = postprocess.postprocess([pr], rich_text.Dehyphenator())
    kinds = {s["text"][:12]: (s["kind"], s["translatable"]) for s in res["segments"]}
    texts = [s["text"] for s in res["segments"]]
    assert any("model and the PCE for a finite set" in t for t in texts), texts
    assert any(t.startswith("Table 1 Convergence with refined") for t in texts) and kinds["Table 1 Conv"][0] == "caption", texts
    assert kinds["K. Sepahvand"] == ("authors", False) and kinds["a Institute "] == ("authors", False), kinds
    assert kinds["Abstract"][0] == "heading" and kinds["1. Introduct"][0] == "heading", kinds
    assert kinds["(continued o"] == ("meta", False) and kinds["1: Input: th"] == ("code", False), kinds


def migrate_merges():
    """다시 분석해 문단이 합쳐지거나 조각 문단이 없어졌을 때의 번역 옮기기(migrate.plan)"""
    from paperlens.analysis import migrate

    h = ai.texts.src_hash
    blk = lambda i, y0, y1, seg, kind="text", x0=38, x1=291: {"id": i, "page": 1, "bbox": [x0, y0, x1, y1], "kind": kind, "seg": seg}  # noqa: E731
    seg = lambda i, text, blocks, kind="text", tr=True: {"id": i, "kind": kind, "page": 1, "blocks": blocks, "text": text, "plain": text, "translatable": tr}  # noqa: E731
    old = {
        "blocks": [blk("a", 100, 120, "s1"), blk("b", 130, 140, "s2", x0=56, x1=58), blk("c", 300, 320, "s3"), blk("d", 330, 350, "s4"), blk("e", 400, 410, "s5", "caption"), blk("f", 412, 430, "s6", "caption"), blk("g", 20, 30, "s7")],
        "segments": [
            seg("s1", "The blocked force can be derived as (4)", ["a"]), seg("s2", "(", ["b"]),
            seg("s3", "Predicting the response when the dynamic stiffness of", ["c"]), seg("s4", "the system is modified is essential.", ["d"]),
            seg("s5", "Table 2", ["e"], "caption"), seg("s6", "Computational times of the three methods.", ["f"], "caption"),
            seg("s7", "Smith and Jones running head text", ["g"]),
        ],
    }
    new = {
        "blocks": [blk("a", 100, 120, "n1"), blk("b2", 128, 150, "n2", "formula"), blk("c", 300, 320, "n3"), blk("d", 330, 350, "n3"), blk("e", 400, 410, "n4", "caption"), blk("f", 412, 430, "n4", "caption"), blk("g", 20, 30, None, "header")],
        "segments": [
            seg("n1", "The blocked force can be derived as", ["a"]), seg("n2", "( f = H u (4)", ["b2"], "formula", False),
            seg("n3", "Predicting the response when the dynamic stiffness of the system is modified is essential.", ["c", "d"]),
            seg("n4", "Table 2 Computational times of the three methods.", ["e", "f"], "caption"),
        ],
    }
    ko = {"s1": "blocked force는 다음과 같이 유도할 수 있다. (4)", "s2": "(", "s3": "동강성이 … 응답을 예측하는 것은", "s4": "시스템이 변경될 때 필수적이다.", "s5": "Table 2", "s6": "세 방법의 계산 시간.", "s7": "스미스와 존스"}
    trans = {k: {"ko": v, "hash": h(next(x for x in old["segments"] if x["id"] == k)), "model": "m"} for k, v in ko.items()}
    plan = migrate.plan(old, new, {"s1": "n1", "s2": None, "s3": "n3", "s4": None, "s5": "n4", "s6": None, "s7": None}, trans, h)
    assert plan["lost"] == 0 and not plan["lost_ids"], plan
    # 문단 끝에 붙어 있던 식 번호는 번역 끝에서도 빠진다(다시 번역하지 않음)
    assert plan["rows"]["n1"] == ("blocked force는 다음과 같이 유도할 수 있다.", h(new["segments"][0]), "m"), plan["rows"]["n1"]
    # 괄호 조각의 번역, 머리말이 된 글의 번역은 버린다
    assert {"s2", "s7"} <= set(plan["dropped_ids"]), plan["dropped_ids"]
    # 문장 중간에서 이어진 문단: 예전 번역을 차례로 이어 '이전 번역'으로(다시 번역 대상)
    assert plan["rows"]["n3"][0] == ko["s3"] + " " + ko["s4"] and plan["rows"]["n3"][1].startswith(migrate.STALE_PREFIX) and "n3" in plan["stale_ids"]
    # 이름표 + 설명이 한 캡션이 된 것: 이어 붙인 번역이 온전한 번역
    assert plan["rows"]["n4"] == ("Table 2 세 방법의 계산 시간.", h(new["segments"][3]), "m"), plan["rows"]["n4"]
    assert plan["mapping"]["s4"] == "n3" and plan["mapping"]["s6"] == "n4"
    # 말이 든 글이 수식 자리가 됐으면(분석기가 문단을 수식으로 잘못 본 것일 수 있다) 버려지는 번역으로 센다
    new2 = {"blocks": [blk("c", 300, 320, "n1", "formula")], "segments": [seg("n1", "x = 1", ["c"], "formula", False)]}
    lost = migrate.plan(old, new2, {"s3": None}, {"s3": trans["s3"]}, h)
    assert lost["lost_ids"] == ["s3"], lost
    t = migrate.transfer
    assert t("is preferred as [29] (", "is preferred as [29]", "선호되며 다음과 같다 [29] (") == "선호되며 다음과 같다 [29]"
    assert t("can be derived as (", "can be derived as", "유도할 수 있다.") is None  # 번역 끝에 그 조각이 없으면 다시 번역
    assert t("Table 2 shows the result", "Table 2 shows", "표 2는 결과를 보인다") is None  # 낱말이 빠진 것은 다시 번역


def stray_hanja():
    """번역에 한자가 섞이면('규則', '固有진동수') 그 문단만 한 번 더 번역하고, 이미 저장된 그런 번역도 '남은 문단 번역' 때 다시 번역한다"""
    import asyncio

    from paperlens import ai

    assert ai.flaws.stray_cjk({"text": "natural frequency"}, "固有진동수") and not ai.flaws.stray_cjk({"text": "natural frequency"}, "고유진동수")
    assert not ai.flaws.stray_cjk({"text": "图2 示意"}, "图2 개략도")  # 원문에 한자가 있으면(중국어 캡션) 그대로 둘 수 있다
    # 번역자 주석과, 원문 그대로 남은 영어 문장도 한 번 더 번역한다. 괄호 안에 덧붙인 원어·따옴표 안 제목·짧은 고유 이름은 아니다
    cap = {"text": "Fig. 4. The model of the plate. Source: Created by the authors."}
    assert ai.flaws.flawed(cap, "근이다(원문 수식 <m>√2 (r)</m> 그대로).") and not ai.flaws.flawed(cap, "원문 그대로 쓴다.")
    assert ai.flaws.flawed(cap, "정확도를 높Know하기 위한 노력") and not ai.flaws.flawed(cap, "PCE를 쓰는 <m>x</m>와 FEM의 결과") and not ai.flaws.flawed(cap, "값<m>x</m>AB<sub>i</sub>는")
    # 수식 꼬리표가 깨짐(열고 닫는 수가 다름, 빈 수식), 한글 낱말 끝이 영문자로 끊김('틸de')
    assert ai.flaws.flawed(cap, "x<sub>d</sub></m>는 입력이다") and ai.flaws.flawed(cap, "곡선<m></m>을 뺀다") and ai.flaws.flawed(cap, "'틸de' 기호는") and ai.flaws.flawed(cap, "NTF가 변하only 뿐만 아니라")
    assert not ai.flaws.flawed(cap, "<m>x</m>는 FRF와 TPA의 값") and not ai.flaws.flawed(cap, "Monte Carlo 시뮬레이션")
    # 대괄호 인용 안에 한글을 넣으면('[20 참조]', '[48,49 참조]') 흠(인용 링크가 안 된다). 대괄호 인용 뒤에 붙은 조사는 아님
    assert ai.flaws.flawed(cap, "고속 해법[20 참조]과") and ai.flaws.flawed(cap, "방법[48,49 참조]") and not ai.flaws.flawed(cap, "방법 [48, 49]에서") and not ai.flaws.flawed(cap, "구간 [0, 1]의")
    # □가 든 수식 조각을 바꿔 쓰면 흠(괄호를 뺌). 결합 점과 한 글자(r + ̇ / ṙ), 빈칸 차이는 같은 조각
    sq = {"text": "where <m>□<sub>n</sub> □ 0)</m> and <m>p □ ṙ</m> hold."}
    assert ai.flaws.flawed(sq, "여기서 <m>□<sub>n</sub> □ 0</m>과 <m>p □ ṙ</m>이 성립한다.")
    assert not ai.flaws.flawed(sq, "여기서 <m>□<sub>n</sub> □ 0)</m>과 <m>p □ ṙ</m>이 성립한다.")
    # 첨자로 시작하는 수식 조각이 앞 글자(N)를 잃으면 흠. 자연스러운 되풀이, 글자 앞 빈칸, 같은 모양의 다른 글자(Ω U+2126), 낱말 뒤 인용 번호는 아님
    ns = {"text": "A DOF is added, giving N<m><sub>s</sub> + 1</m> DOFs."}
    assert ai.flaws.flawed(ns, "DOF를 더하여 총 <m><sub>s</sub> + 1</m>이 아닌 N<m><sub>s</sub> + 1</m>개로 만든다.") and ai.flaws.flawed(ns, "<m><sub>s</sub> + 1</m>개로 만든다.", "en")
    assert not ai.flaws.flawed(ns, "DOF를 더하면 N<m><sub>s</sub> + 1</m>개이고, N <m><sub>s</sub>+1</m>개를 쓴다.")
    assert not ai.flaws.flawed({"text": "the \u2126<m><sub>i</sub></m> are ordered"}, "\u03a9<m><sub>i</sub></m>는 차례로 놓인다")
    assert not ai.flaws.flawed({"text": "finite element analysis<m><sup>17,26</sup></m> is used"}, "유한요소 해석<m><sup>17,26</sup></m>을 쓴다")
    assert ai.flaws.left_english(cap, "Fig. 4. 판의 모델. Source: Created by the authors.") and not ai.flaws.left_english(cap, "Fig. 4. 판의 모델(The model of the plate). 출처: 저자 작성.")
    assert not ai.flaws.left_english({"text": "We use the Latin hypercube sampling of the inputs."}, "입력의 Latin hypercube sampling을 쓴다.")
    segs = [{"id": "s1", "kind": "text", "page": 1, "text": "A regular mesh.", "translatable": True}, {"id": "s2", "kind": "text", "page": 1, "text": "The natural frequency.", "translatable": True}]
    saved, calls, hashes, got_terms = {}, [], {}, []

    class Store:
        def get_translations(self, pid, lang="ko"):
            return {"s1": {"ko": "규則적인 메시.", "hash": ai.texts.src_hash(segs[0])}, "s2": {"ko": "고유진동수.", "hash": ai.texts.src_hash(segs[1])}}

        def save_translations(self, pid, rows, lang="ko"):
            saved.update({r[0]: r[2] for r in rows})
            hashes.update({r[0]: r[4] for r in rows})

        def paper_terms(self, pid, lang="ko"):
            return {"regular mesh": "정규 격자"}

        def log_usage(self, *a):
            pass

    class Job:
        cancelled = False

        def progress(self, *a):
            pass

        def add_usage(self, u):
            pass

    async def fake(batch, prev, title, system, settings, terms=None, on_seg=None):
        calls.append([x["id"] for x in batch])
        got_terms.append(terms)
        return {x["id"]: ("규則적인 메시." if len(calls) == 1 else "규칙적인 메시.") for x in batch}, {"costUsd": 0}

    old = ai.translation.translate_batch, ai.client.ensure_ready
    ai.translation.translate_batch, ai.client.ensure_ready = fake, lambda s: None
    try:
        settings = {"translation": {"batchChars": 4000, "concurrency": 2}, "models": {"translate": "m"}}
        r = asyncio.run(ai.translation.run_translation(Job(), Store(), {"id": "p"}, {"segments": segs, "title": "t"}, settings))
    finally:
        ai.translation.translate_batch, ai.client.ensure_ready = old
    # 한자가 든 s1만 다시 번역 대상이고, 첫 답에 또 한자가 있어 한 번 더 물어 깨끗한 답을 저장한다
    assert calls == [["s1"], ["s1"]] and saved == {"s1": "규칙적인 메시."} and r["translated"] == 1, (calls, saved, r)
    # 내부 용어 목록이 있으면 묶음마다 넘기고, 그 목록의 표시를 번역과 함께 적는다
    assert got_terms == [{"regular mesh": "정규 격자"}] * 2 and hashes["s1"] == ai.translation.terms_hash({"regular mesh": "정규 격자"}) != "", (got_terms, hashes)
    # 답을 받는 동안 한 문단씩 저장하고(흠 있는 것은 빼고), 통째 실패한 묶음의 남은 문단은 끝에 한 번 더 한다
    live = [{"id": f"s{i}", "kind": "text", "page": 1, "text": t, "translatable": True} for i, t in enumerate(["A regular mesh.", "The natural frequency.", "A damped beam."], 1)]
    steps, tries = [], []

    class Live(Store):
        def get_translations(self, pid, lang="ko"):
            return {}

        def save_translations(self, pid, rows, lang="ko"):
            steps.append({r[0]: r[2] for r in rows})

    async def flaky(batch, prev, title, system, settings, terms=None, on_seg=None):
        tries.append([x["id"] for x in batch])
        if len(tries) == 1:
            await on_seg("s1", "규칙적인 메시.")
            await on_seg("s1", "규칙적인 메시.")  # 되풀이해 불러도 한 번만
            await on_seg("s2", "고유振動수.")
            raise ai.client.AIError("혼잡")
        return {x["id"]: "깨끗한 번역." for x in batch}, {"costUsd": 0}

    ai.translation.translate_batch, ai.client.ensure_ready = flaky, lambda s: None
    try:
        r = asyncio.run(ai.translation.run_translation(Job(), Live(), {"id": "p"}, {"segments": live, "title": "t"}, settings))
    finally:
        ai.translation.translate_batch, ai.client.ensure_ready = old
    assert tries[0] == ["s1", "s2", "s3"] and ["s2", "s3"] in tries[1:], tries
    assert steps[0] == {"s1": "규칙적인 메시."} and sum("s1" in x for x in steps) == 1, steps
    assert r == {"translated": 3, "failed": 0, "skipped": 0}, r
    # 지시문에는 그 묶음에 나오는 용어만, '(Color online)'은 번역문에서 뺀다
    user = ai.translation.translate_user_text(segs[:1], "", "t", {"regular mesh": "정규 격자", "natural frequency": "고유진동수"})
    assert "<terms>\nregular mesh => 정규 격자\n</terms>" in user and "natural frequency" not in user, user
    # 드래그 번역도 고른 글에 나오는 용어를 함께 넘긴다
    sel_user = ai.questions._seltr_user({}, "A regular mesh is used.", "", "", {"regular mesh": "정규 격자", "natural frequency": "고유진동수"})
    assert "[용어]\nregular mesh => 정규 격자\n" in sel_user and "natural frequency" not in sel_user, sel_user
    assert ai.translation.parse_terms("blocked force => 차단력\n- frequency response function → 주파수 응답 함수\n설명 줄\nBlocked Force => 막힌 힘") == {"blocked force": "차단력", "frequency response function": "주파수 응답 함수"}
    assert ai.translation.drop_color_online("FIG. 1. (컬러 온라인) 차체") == "FIG. 1. 차체" and ai.translation.drop_color_online("FIG. 2. (Color online) 메시") == "FIG. 2. 메시"


def saves_off_the_loop():
    # 번역 저장은 스레드에서 하되(느린 디스크가 앱 전체를 멈추지 않게), 작업이 끝났으면 뒤늦게 저장하는 것이 없다
    import asyncio
    import threading

    from paperlens.jobs import JobManager

    segs = [{"id": f"s{i}", "kind": "text", "page": 1, "text": f"Sentence number {i}.", "translatable": True} for i in range(1, 7)]
    settings = {"translation": {"batchChars": 10, "concurrency": 6}, "models": {"translate": "m"}}
    log, writing = [], threading.Event()

    class Slow:
        def get_translations(self, pid, lang="ko"):
            return {}

        def paper_terms(self, pid, lang="ko"):
            return {"a": "b"}

        def log_usage(self, *a):
            pass

        def save_translations(self, pid, rows, lang="ko"):
            assert threading.current_thread() is not threading.main_thread(), "이벤트 루프에서 저장함"
            writing.set()
            time.sleep(0.2)
            log.append(rows[0][0])

    async def main(broken=None):
        async def batch(b, prev, title, system, st, terms=None, on_seg=None):
            if b[0]["id"] == broken:
                await asyncio.sleep(0.1)  # 다른 묶음이 저장하는 중
                raise ai.client.AIError("로그인 풀림", fatal=True)
            await on_seg(b[0]["id"], "깨끗한 번역.")
            return {x["id"]: "깨끗한 번역." for x in b}, {"costUsd": 0}

        ai.translation.translate_batch = batch
        jobs = JobManager()
        job = jobs.start("translate", "p", "t", lambda j: ai.translation.run_translation(j, Slow(), {"id": "p"}, {"segments": segs, "title": "t"}, settings))
        if not broken:
            while not writing.is_set():
                await asyncio.sleep(0.01)
            jobs.cancel(job.id)  # '그만두기'를 누르고 바로 '번역 지우기'(또 취소한다)
            await asyncio.sleep(0.02)
            await jobs.stop("p", "translate")
        else:
            await job.task
        n = len(log)
        await asyncio.sleep(0.5)
        assert job.status == ("error" if broken else "cancelled") and len(log) == n, (broken, job.status, n, log)

    old = ai.translation.translate_batch, ai.client.ensure_ready
    ai.client.ensure_ready = lambda s: None
    try:
        asyncio.run(main())
        assert log == ["s1"], log
        asyncio.run(main("s4"))  # 다른 묶음이 저장하는 사이 한 묶음이 치명 오류로 끝남
    finally:
        ai.translation.translate_batch, ai.client.ensure_ready = old


def review_fixes():
    # 2026-11-20 전체 점검: 단·쪽에서 끊긴 문단 잇기(숫자·한글로 시작), 표 아래 주석은 흐름에서 빼기(앞 쪽 문단은 주석 너머로 이어짐),
    # 그림에 맞닿은 'FIGURE 1 …' 각주는 캡션, 캡션으로 잡힌 꼬리말도 꼬리말, 저작권(□로 뽑힌 ©)·Citation·ORCID는 출판 정보, 초록 끝 저작권은 떼기
    ln = lambda y, t, x0=50, x1=290, size=10: common.Line(bbox=(x0, y, x1, y + size), spans=[common.Span(text=t, font="f", size=size, flags=0, bbox=(x0, y, x1, y + size), origin=(x0, y + size))])  # noqa: E731
    box = lambda page, cls, *ls: common.Box(page=page, bbox=common._union([l.bbox for l in ls]), cls=cls, lines=list(ls))  # noqa: E731
    foot = lambda page, cls="page-footer": box(page, cls, ln(770, "J. Acoust. Soc. Am. 153 (4), April 2023", x1=200, size=7))  # noqa: E731
    p1 = [
        box(1, "text", ln(100, "We propose a new method for the problem of interest."), ln(112, "It works well. Copyright © 2015 John Wiley & Sons, Ltd.")),
        box(1, "text", ln(140, "□ 2010 Elsevier Ltd. All rights reserved.")),
        box(1, "text", ln(170, "Citation: Doe, J., “A title,” SAE Technical Paper 2020-01-1571, 2020.")),
        box(1, "text", ln(600, "The FRF of the passive part is measured"), ln(612, "between interface node")),
        foot(1),
    ]
    p2 = [
        box(2, "text", ln(60, "2 and indicator node 4. It is measured", x0=310, x1=550), ln(72, "at the sensors near the interface.", x0=310, x1=550)),
        box(2, "text", ln(200, "The distribution that fits the most bands"), ln(212, "is chosen for")),
        box(2, "table", ln(300, "A 1 2"), ln(380, "B 3 4")),
        box(2, "text", ln(395, "The percentages of bands are given.", x1=200)),
        foot(2, "caption"),
    ]
    p3 = [
        box(3, "text", ln(60, "each model, as shown below in the figure."), ln(72, "This ends here.")),
        box(3, "footnote", ln(290, "FIGURE 1 PDF of a random germ matrix.", size=8)),
        box(3, "picture", ln(305, "", x1=280), ln(480, "", x1=280)),
        box(3, "text", ln(600, "Jane Doe https://orcid.org/0000-0001-9022-8428")),
        foot(3),
    ]
    p4 = [
        box(4, "text", ln(60, "모드 해석으로 구한 N 개의"), ln(72, "고유모드를 쓴다면 진동장은")),
        box(4, "text", ln(100, "모드형상을 φ라 하면 다음과 같다.", x0=310, x1=550)),
        foot(4),
    ]
    res = postprocess.postprocess([common.PageRaw(i, 600, 800, 0, bs, [], [], 0, 0, True, 0) for i, bs in enumerate([p1, p2, p3, p4])], rich_text.Dehyphenator())
    got = [(s["kind"], " ".join(s["plain"].split())) for s in res["segments"] if s["kind"] not in ("table", "figure")]
    assert got == [
        ("text", "We propose a new method for the problem of interest. It works well."),
        ("meta", "□ 2010 Elsevier Ltd. All rights reserved."),
        ("meta", "Citation: Doe, J., “A title,” SAE Technical Paper 2020-01-1571, 2020."),
        ("text", "The FRF of the passive part is measured between interface node 2 and indicator node 4. It is measured at the sensors near the interface."),
        ("text", "The distribution that fits the most bands is chosen for each model, as shown below in the figure. This ends here."),
        ("text", "The percentages of bands are given."),
        ("caption", "FIGURE 1 PDF of a random germ matrix."),
        ("meta", "Jane Doe https://orcid.org/0000-0001-9022-8428"),
        ("text", "모드 해석으로 구한 N 개의 고유모드를 쓴다면 진동장은 모드형상을 φ라 하면 다음과 같다."),
    ], got
    # 뗀 저작권 줄은 번역 끝에 원문 그대로 남아 있으면 번역에서도 떼어 옮긴다(다시 번역하지 않게)
    tr = migrate.transfer
    assert tr("It works. Copyright © 2015 John Wiley &amp; Sons, Ltd.", "It works.", "잘 작동한다. Copyright © 2015 John Wiley &amp; Sons, Ltd.") == "잘 작동한다."
    assert tr("It works. Smith and Jones agree.", "It works.", "잘 작동한다. Smith and Jones agree.") is None  # 저작권이 아닌 영어 문장은 그대로 다시 번역
    # 그림 영역에 묻힌 번호 붙은 식(번호만 따로 한 행으로 뽑힌 두 줄 식도)은 수식 상자로 떼고, 식이 그림 아래 끝이면 그림 영역도 줄인다.
    # 그림 속 글자(눈금·이름)는 그대로 그림에 남는다
    sp = lambda t, x0, y0, x1, y1, font="CMMI10": common.Span(text=t, font=font, size=10, flags=0, bbox=(x0, y0, x1, y1), origin=(x0, y1 - 2))  # noqa: E731
    line = lambda t, x0, y0, x1, y1, **k: common.Line(bbox=(x0, y0, x1, y1), spans=[sp(t, x0, y0, x1, y1, **k)])  # noqa: E731
    pic = common.Box(page=1, bbox=(110, 77, 487, 347), cls="picture", lines=[
        line("Constant element", 110, 165, 200, 175, font="Times"), line("3 nodes", 130, 175, 180, 184, font="Times"),
        line("ϕ = γ = 1 − γ − γ ,", 202, 316, 311, 330), line("(2.13)", 460, 326, 487, 336, font="Times"), line("ϕ = γ and ϕ = γ .", 198, 332, 316, 347),
    ])
    pr = common.PageRaw(0, 595, 794, 0, [pic], [], [], 0, 0, True, 0)
    formulas._split_text_display_math([pr])
    assert [(b.cls, len(b.lines)) for b in pr.boxes] == [("picture", 2), ("formula", 3)] and pr.boxes[0].bbox[3] < 316, pr.boxes


def review_fixes_rest():
    # 2026-11-20 전체 점검의 남은 셋: 제목이 '… Abstract'로 끝나는 SAE 머리 표도 글자 크기별로 나누기(초록 상자로 보지 않음),
    # 옆 단으로 이어지는 키워드 목록은 한 키워드 문단, 본문 문장으로 시작하는 캡션은 본문, 식 번호 하나뿐인 한 행 표는 수식
    ln = lambda y, t, s=10, x0=54, x1=300: common.Line(bbox=(x0, y, x1, y + s * 1.3), spans=[common.Span(text=t, font="f", size=s, flags=0, bbox=(x0, y, x1, y + s * 1.3), origin=(x0, y + s))])  # noqa: E731
    box = lambda cls, *ls: common.Box(page=1, bbox=common._union([l.bbox for l in ls]), cls=cls, lines=list(ls))  # noqa: E731
    head = box(
        "table",
        ln(51, "2026-01-0711 Published 20 Jun 2026", 8.5, 386, 536),
        ln(73, "A Contribution to the Probabilistic Road Noise Simulation", 16, 146, 543),
        ln(93, "Using Non-Parametric Variability Modeling Abstract", 16, 146, 498),
        ln(121, "Laurent Gagliardini Acoustics In The Loop Industries", 8.5, 146, 303),
        ln(142, "Christian Glandier and Eric Bauer Mercedes-Benz AG", 8.5, 146, 345),
        ln(182, "Citation: Gagliardini, L., Glandier, C., “A Contribution to the Probabilistic Road Noise Simulation Using Non-", 7, 146, 544),
        ln(191, "Parametric Variability Modeling Abstract,” SAE Technical Paper 2026-01-0711, 2026.", 7, 146, 471),
    )
    abstract = box("text", *[ln(290 + 12 * i, "The application of the method to a full vehicle model is shown here.") for i in range(6)])
    kw = [
        box("section-header", ln(517, "Keywords", 11, 54, 124)),
        box("text", ln(539, "Non-Parametric Variability Modeling, Uncertainty"), ln(551, "Quantification, Road Noise Prediction, Structural-Acoustic")),
        box("text", ln(539, "Coupling, FRF-Based Substructuring, Probabilistic Modal", x0=315, x1=561), ln(551, "Density, Trimmed Body Dynamics, NVH Simulation.", x0=315, x1=561)),
    ]
    pr = common.PageRaw(0, 612, 792, 0, [head, box("section-header", ln(262, "Abstract", 11, 54, 123)), abstract, *kw], [], [], 0, 0, True, 0)
    res = postprocess.postprocess([pr], rich_text.Dehyphenator())
    got = [(s["kind"], s["plain"][:20]) for s in res["segments"]]
    assert got[:4] == [("meta", "2026-01-0711 Publish"), ("title", "A Contribution to th"), ("authors", "Laurent Gagliardini "), ("meta", "Citation: Gagliardin")], got
    keys = [s for s in res["segments"] if s["kind"] == "keywords"]
    assert [s["plain"] for s in keys] == ["Keywords", "Non-Parametric Variability Modeling, Uncertainty Quantification, Road Noise Prediction, Structural-Acoustic Coupling, FRF-Based Substructuring, Probabilistic Modal Density, Trimmed Body Dynamics, NVH Simulation."], keys
    assert not keys[1]["translatable"] and [b["kind"] for b in res["blocks"] if b.get("seg") == keys[1]["id"]] == ["keywords", "keywords"]
    # 본문 문장으로 시작하는 캡션('Fig. 2a shows …', 'Figs. 9 and 10 present …', 'Fig. 9는 …')은 본문, 진짜 캡션은 그대로
    for t, sentence in [("Fig. 2a shows the FRFs", True), ("Fig. 2(a) shows", True), ("Figs. 9 and 10 present the SPL", True), ("Fig. 9는 음압을 나타낸 것이다.", True),
                        ("Figure 11 presents", True), ("Fig. 3. Mesh of the model", False), ("Fig. 3 (a) Mesh, (b) modes", False), ("Table 1 Material properties", False), ("Fig. 9 실측 음압", False)]:
        assert bool(patterns.CAPTION_SENTENCE_RE.match(t)) == sentence, t
    caps = [box("caption", ln(100 + 40 * i, t)) for i, t in enumerate(["Fig. 2a shows the FRFs of the system at the point.", "Figs. 9 and 10 present the evolution of the SPL.", "Fig. 3. Mesh of the model."])]
    res = postprocess.postprocess([common.PageRaw(0, 612, 792, 0, caps, [], [], 0, 0, True, 0)], rich_text.Dehyphenator())
    assert [s["kind"] for s in res["segments"]] == ["text", "text", "caption"], res["segments"]
    # 식 번호 하나뿐인 한 행 '표'는 수식('JY = M(…). (36)'이 표로 잡혀 'equation (36)' 링크가 안 되던 것). 두 행 표는 번호 행이 둘 있어야
    eq = box("table", ln(79, "JY = M (−(Yv)T ⊗ Y).", 8, 61, 200), ln(79, "(36)", 8, 488, 504))
    two = box("table", ln(79, "JY = M (−(Yv)T ⊗ Y).", 8, 61, 200), ln(79, "(36)", 8, 488, 504), ln(95, "a = b", 8, 61, 100))
    pr = common.PageRaw(0, 544, 743, 0, [eq, two], [], [], 0, 0, True, 0)
    formulas._split_text_display_math([pr])
    assert [b.cls for b in pr.boxes] == ["formula", "table"], pr.boxes


def review2_fixes():
    # 2026-11-21 다시 점검: 두 단에 걸친 표 영역 나누기, 머리말로 잡힌 식은 수식, 캡션 끝에 붙은 본문 줄 떼기, 목록으로 잡힌 숫자 번호 소제목,
    # 한국어 읽기 순서·끊긴 문단, 글로 잡힌 표 줄은 흐름에서 빼기, 문단 첫머리 절 제목은 목차에, 원문 그대로 둔 캡션·영어로 남은 절 제목은 흠
    from paperlens import ai

    ln = lambda y, t, x0=50, x1=290, size=10, font="f": common.Line(bbox=(x0, y, x1, y + size), spans=[common.Span(text=t, font=font, size=size, flags=0, bbox=(x0, y, x1, y + size), origin=(x0, y + size))])  # noqa: E731
    box = lambda page, cls, *ls: common.Box(page=page, bbox=common._union([l.bbox for l in ls]), cls=cls, lines=list(ls), raw=list(ls))  # noqa: E731
    page = lambda *bs, w=595, h=794, i=0: common.PageRaw(i, w, h, 0, list(bs), [], [], 0, 0, True, 0)  # noqa: E731
    # 1) 두 단을 덮은 표 영역(왼쪽: 그림 아래쪽·Fig. 3 캡션·Table 5 캡션·표, 오른쪽: Table 6)은 단별로, 캡션 줄에서 나눈다(그림 영역은 넓힘)
    lt, rt = (box(1, "text", *[ln(500 + 12 * i, "Body text line of the left column", 43, 294) for i in range(3)]),
              box(1, "text", *[ln(500 + 12 * i, "Body text line of the right column", 312, 563) for i in range(3)]))
    pic = common.Box(page=1, bbox=(51, 70, 289, 109), cls="picture")
    wide = box(1, "table", ln(167, "Fig. 3. Example 4: foundation on a two-layer soil layer mass: scheme of", 43, 293, 8), ln(177, "the foundation (left); and mesh (right).", 43, 176, 8),
               ln(226, "Table 5", 43, 68, 8), ln(236, "Two-layer soil layer mass: parameters of the model", 43, 219, 8),
               ln(254, "Parameter", 43, 77, 8), ln(254, "Notation", 110, 140, 8), ln(293, "Upper layer", 43, 97, 8), ln(293, "t1", 110, 115, 8),
               ln(140, "Index", 312, 340, 8), ln(140, "0.3944", 380, 410, 8), ln(160, "SU1", 312, 330, 8), ln(160, "0.0360", 380, 410, 8))
    wide.bbox = (43, 111, 560, 467)
    pr = page(pic, wide, lt, rt)
    figures._split_merged_tables([pr])
    assert [b.cls for b in pr.boxes] == ["picture", "caption", "caption", "table", "table", "text", "text"], pr.boxes
    assert 160 < pr.boxes[0].bbox[3] < 168 and [common._line_text(b.lines[0])[:7] for b in pr.boxes[1:3]] == ["Fig. 3.", "Table 5"]
    assert pr.boxes[3].bbox[2] <= 296 and pr.boxes[4].bbox[0] >= 310
    # 칸으로 나뉜 행('Fig. 3 | 0.5')이나 캡션 줄이 없는 넓은 표는 그대로
    plain = box(1, "table", ln(140, "Index", 43, 80, 8), ln(140, "0.39", 380, 410, 8), ln(160, "SU1", 43, 70, 8), ln(160, "0.03", 380, 410, 8))
    plain.bbox = (43, 111, 560, 467)
    pr = page(plain, lt, rt)
    figures._split_merged_tables([pr])
    assert pr.boxes[0] is plain
    # 2) 쪽 위쪽 가운데 식이 머리말로 잡혔으면(다른 머리말·본문 글 아래, '=' 또는 식 번호) 수식으로, 바로 위 글 다음 자리로
    h1 = box(1, "page-header", ln(45, "E. Hills et al. / Journal of Sound and Vibration 321 (2009) 286–304", 153, 387, 8))
    h2 = box(1, "page-header", ln(55, "Journal of Sound and Vibration (2009)", 153, 387, 8))
    eq = box(1, "page-header", ln(89, "NR [dB] = excitation level [dB] − response level [dB]", 158, 470), ln(89, "(1)", 490, 503))
    t1, t2 = box(1, "text", ln(68, "Results are shown as NR values which are defined as", 37, 410)), box(1, "text", ln(110, "The excitation level was measured outside.", 37, 503))
    pr = page(h1, h2, eq, t1, t2)
    formulas._header_formulas([pr])
    assert [b.cls for b in pr.boxes] == ["page-header", "page-header", "text", "formula", "text"] and pr.boxes[3] is eq, pr.boxes
    # 3) 캡션 영역 끝에 붙은 본문 크기 줄(캡션 줄 간격보다 넓게 떨어짐)은 글 영역으로 떼어 캡션 바로 뒤에
    cap = box(1, "caption", ln(617, "Fig. 18. Experimental case study photos and interface fixtures.", 37, 504, 6), ln(626, "(a) - Steering system coupled to test bench.", 37, 443, 6),
              ln(654, "blocked force TPA procedure. Dynamic sub-structuring will not be considered.", 37, 324, 8))
    body = box(1, "text", *[ln(665 + 10 * i, "The electric steering system is coupled to a receiver.", 37, 504, 8) for i in range(3)])
    pr = page(cap, body)
    figures._split_caption_tails([pr])
    assert [(b.cls, len(b.lines)) for b in pr.boxes] == [("caption", 2), ("text", 1), ("text", 3)], pr.boxes
    # 4) 목록으로 잡힌 숫자 번호 소제목: 다른 번호 소제목과 글꼴이 같으면 소제목(본문 글꼴의 '1. Mesh generation'은 목록 그대로)
    p1 = [
        box(1, "section-header", ln(60, "1. Introduction", font="Times-b")),
        box(1, "text", *[ln(80 + 12 * i, "Body text of the introduction goes on for a while here.", font="Times") for i in range(3)]),
        box(1, "list-item", ln(140, "2. Variance-based methods and Sobol decomposition", font="Times-b")),
        box(1, "list-item", ln(160, "1. Mesh generation", font="Times")),
    ]
    res = postprocess.postprocess([page(*p1)], rich_text.Dehyphenator())
    assert [(s["kind"], s.get("level")) for s in res["segments"]][2:] == [("heading", 1), ("list", 0)], res["segments"]
    # 5) 표 캡션 아래 짧은 글 줄이 넷 넘게 이어지면(글로 잡힌 표) 흐름에 끼지 않는다: 표 앞에서 끊긴 문단이 다음 쪽 글과 이어진다
    q1 = [
        box(1, "text", ln(100, "To improve the accuracy, a linear transformation between", 310, 554), ln(112, "the original and", 310, 400)),
        box(1, "caption", ln(357, "TABLE IV. Stochastic frequency transformation steps.", 51, 322)),
        *[box(1, "text", ln(377 + 11 * i, t, 51, 300)) for i, t in enumerate(["Step 1: Initial frequency characterization:", "1. Discretize the frequency range.", "2. Identify resonant frequencies.", "3. Create a sorted set."])],
    ]
    q2 = [box(2, "text", ln(70, "a reference frequency coordinate is established.", 51, 295), ln(82, "It ends here.", 51, 200))]
    res = postprocess.postprocess([page(*q1), page(*q2, i=1)], rich_text.Dehyphenator())
    texts = [" ".join(s["plain"].split()) for s in res["segments"] if s["kind"] == "text"]
    assert texts[0] == "To improve the accuracy, a linear transformation between the original and a reference frequency coordinate is established. It ends here." and len(texts) == 5, texts
    # 6) 한국어: 한글 낱말로 끊긴 글 뒤의 들여 쓰지 않은 글은 영어로 시작해도 이어짐(같은 단 바로 아래도), '…다.'로 끝나는 소제목은 본문
    k1 = [
        box(1, "text", ln(100, "계측에는 가속도계 5개를 사용하였다.", 42, 249), ln(112, "취득하였다.", 42, 120)),
        box(1, "text", ln(538, "진동은 Spectrum·Peak 스케일링, 음압은", 278, 474)),
        box(1, "text", ln(553, "Autopower·RMS 스케일링으로 취득하였으며, 재구성", 269, 474), ln(565, "음압레벨은 실효값 기준으로 비교하였다.", 269, 400)),
        box(1, "text", ln(600, "가중치 산정에 사용한 40점 중 31점이 전후", 42, 249), ln(612, "가중치는 그대로 두었으며 31점이 전후", 42, 249)),
    ]
    # (다음 쪽 맨 위로 넘어간 문장 끝이 소제목으로 잡힘)
    res = postprocess.postprocess([page(*k1, w=516, h=729), page(box(2, "section-header", ln(63, "면 커버에 분포한다.", 300, 345)), w=516, h=729, i=1)], rich_text.Dehyphenator())
    got = [" ".join(s["plain"].split()) for s in res["segments"]]
    assert got[1] == "진동은 Spectrum·Peak 스케일링, 음압은 Autopower·RMS 스케일링으로 취득하였으며, 재구성 음압레벨은 실효값 기준으로 비교하였다.", got
    assert got[2].endswith("31점이 전후 면 커버에 분포한다.") and len(got) == 3, got
    # 한국어 두 단 읽기 순서: 끝나지 않은 문장 뒤 한글로 시작하는 글은 이어짐(왼쪽 단 맨 아래 문단을 오른쪽 단 앞으로)
    para = lambda x0, y, first, last: box(1, "text", ln(y, first, x0, x0 + 205), ln(y + 12, "가운데 줄의 글이다", x0, x0 + 205), ln(y + 24, last, x0, x0 + 205))  # noqa: E731
    head = box(1, "section-header", ln(572, "5.4 순위 선정과 조합 탐색의 차이", 51, 185))
    lb, r1, r2 = para(42, 590, "앞에서 GL 순위는", "조건수는 K = 13"), para(269, 63, "까지 8.9로 유지되다가", "정확히 일치한다."), para(269, 367, "다만 조건수 자체가", "기준은 아니다.")
    boxes = [head, r1, r2, lb]
    columns._fix_column_order(boxes, 516)
    assert boxes == [head, lb, r1, r2], [common._line_text(b.lines[0]) for b in boxes]
    # 7) 목차: 문단 첫머리 절 제목('2.3.1. …')은 윗자리 절('2.3')이 있을 때만 넣는다
    seg = lambda i, k, t, lv=0: {"id": i, "kind": k, "page": 1, "level": lv, "plain": t}  # noqa: E731
    toc = outline.build_toc(None, [seg("s1", "heading", "2. FORMULATION", 1), seg("s2", "heading", "2.3. Development of a prior approach", 2),
                              seg("s3", "text", "2.3.1. Methodology for the construction of the prior approach. Let A be a matrix."),
                              seg("s4", "list", "1.1. Compute the mean. Then go on.")])
    assert [(t["title"], t["level"], t["seg"]) for t in toc][2:] == [("2.3.1. Methodology for the construction of the prior approach", 3, "s3")], toc
    # 8) 번역 흠: 원문 그대로 둔 캡션·문장, 영어로 남은 문단 첫머리 절 제목. 이름·약어 목록과 짧은 이름표는 원문 그대로가 맞다
    same = lambda kind, t: ai.flaws.flawed({"kind": kind, "text": t}, t)  # noqa: E731
    assert same("caption", "Fig. 1. Example 1: Sub structured clamped beam.")
    assert not any(same(k, t) for k, t in [("text", "BIW - Body In White"), ("text", "gPC - generalized polynomial chaos"), ("caption", "Table 1"),
                                           ("heading", "3.1. Fixed interface method"), ("footnote", "∗Correspondence to: Christian Soize, Laboratoire de Modelisation et Simulation."),
                                           ("list", "• Karhunen-Loève Expansion (KLE)")])
    runin = {"kind": "text", "text": "2.3.1. Methodology for the construction of the prior model. Let A be a matrix."}
    assert ai.flaws.flawed(runin, "2.3.1. Methodology for the construction of the prior model. A를 행렬이라 하자.")
    assert not ai.flaws.flawed(runin, "2.3.1. 사전 모델을 구성하는 방법론. A를 행렬이라 하자.")
    # 기능어 없는 방법 이름 제목은 영어 그대로가 맞다(흠으로 보면 '남은 문단 번역' 때마다 다시 번역)
    lhs = {"kind": "text", "text": "3.2.1. Latin Hypercube sampling. We draw the samples."}
    assert not ai.flaws.flawed(lhs, "3.2.1. Latin Hypercube sampling. 표본을 뽑는다.")


def review3_fixes():
    # 2026-11-21 세 번째 점검: 책갈피가 문서 안 자리 이름('s1', 'l', 'n1' …)이면 목차는 제목 문단으로 만들고,
    # 번호 붙은 제목의 층은 번호 모양이 처음 나온 차례로(JASA 'IV.' → 1, 'A.' → 2, '1.' → 3). 절 제목 책갈피는 그대로 쓴다
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page()
    doc.set_toc([[1, "s1", 1], [2, "l", 1], [2, "n1", 2], [2, "d1", 2]])
    seg = lambda i, t, lv=1: {"id": i, "kind": "heading", "page": 1, "level": lv, "plain": t}  # noqa: E731
    heads = [seg("s1", "IV. NUMERICAL RESULTS"), seg("s2", "A. Verification study", 2), seg("s3", "1. Verification with consistent pipe sets"), seg("s4", "ACKNOWLEDGMENTS", 2)]
    toc = outline.build_toc(doc, heads)
    assert [(t["title"][:6], t["level"], t["seg"]) for t in toc] == [("IV. NU", 1, "s1"), ("A. Ver", 2, "s2"), ("1. Ver", 3, "s3"), ("ACKNOW", 1, "s4")], toc
    # (네 번째 점검) 번호 없는 뒷부분 제목은 1층, 대문자로만 쓴 뒷부분 제목 바로 아래의 대문자만이 아닌 제목은 2층
    back = [seg("s1", "V. CONCLUSION"), seg("s2", "ACKNOWLEDGMENTS", 2), seg("s3", "AUTHOR DECLARATIONS", 2), seg("s4", "Conflict of Interest", 2), seg("s5", "DATA AVAILABILITY", 2)]
    assert [t["level"] for t in outline.build_toc(doc, back)] == [1, 1, 1, 2, 1]
    elsevier = [seg("s1", "5. Conclusions"), seg("s2", "Acknowledgements", 2), seg("s3", "Declaration of competing interest", 2), seg("s4", "Nomenclature", 2)]
    assert [t["level"] for t in outline.build_toc(doc, elsevier)] == [1, 1, 1, 2]
    doc.set_toc([[1, "Introduction", 1], [1, "Numerical results", 2]])
    toc = outline.build_toc(doc, [seg("s1", "1. Introduction"), seg("s2", "2. Numerical results")])
    assert [(t["title"], t["seg"]) for t in toc] == [("Introduction", "s1"), ("Numerical results", "s2")], toc


def cut_math_glyphs():
    """글자표 없는 글꼴의 글리프 이름 u1D458(𝑘)이 16비트로 잘려 한글 '푘'이 되던 것. 글자표가 있는 글꼴·한글 글꼴은 그대로"""

    keys = {(1, "ToUnicode"): ("null", "null"), (1, "Encoding"): ("null", "null"), (2, "ToUnicode"): ("xref", "9 0 R"),
            (3, "ToUnicode"): ("null", "null"), (3, "Encoding"): ("xref", "8 0 R")}
    files = {1: b"dup 58 /u1D458 put currentfile eexec u1D7FF", 3: b""}
    doc = types.SimpleNamespace(
        xref_get_key=lambda x, k: keys[(x, k)],
        extract_font=lambda x: ("", "", "", files[x]),
        xref_object=lambda x: "<< /Differences [32 /u1D43E] >>",
    )
    fonts = [(1, "pfa", "Type1", "ABCDEF+NewTXMI", "F1", ""), (2, "pfa", "Type1", "STIXMath-Italic", "F2", ""),
             (3, "cff", "Type1", "Other", "F3", ""), (4, "ttf", "Type0", "Batang", "F4", "Identity-H")]
    got = font_maps._cut_math_glyphs(types.SimpleNamespace(parent=doc, get_fonts=lambda: fonts))
    assert got == {"NewTXMI": {"푘": "𝑘"}, "Other": {"퐾": "𝐾"}}, got


def lone_surrogate():
    """화면(JS)이 글자 수로 자르다 반쪽만 남은 수학 글자(𝑃의 뒤쪽 U+DC43)가 와도 저장이 멈추지 않는다: 반쪽만 버리고 온전한 글자는 그대로"""
    import json

    got, half = {}, chr(0xDC43)
    fake = types.SimpleNamespace(
        get_paper=lambda pid: {"id": pid, "pages": 3},
        q=lambda *a: [1],
        add_mark=lambda pid, kind, fields, anchor, quote: got.update(anchor=anchor, quote=quote) or 7,
        get_mark=lambda pid, mid: {"id": mid, "quote": got["quote"]},
    )
    body = {"kind": "ask", "page": 1, "x": 0.1, "y": 0.2, "msg": 1, "quote": half + "𝑃 글", "ko": [{"seg": "s1", "q": "글", "pre": half + ")에서"}]}
    old, server.state.storage = server.state.storage, fake
    try:
        headers = {"host": LOCAL, "x-paperlens": "1", "content-type": "application/json"}
        r = TestClient(server.app).post("/api/papers/0123456789abcdef0123/marks", content=json.dumps(body), headers=headers)
    finally:
        server.state.storage = old
    assert r.status_code == 200, r.text
    assert got["quote"] == "𝑃 글" and got["anchor"]["ko"][0]["pre"] == ")에서", got
    json.dumps(got, ensure_ascii=False).encode("utf-8")


def picture_eqnum_without_math():
    """그림 안에 '(3)'처럼 식 번호 모양의 행만 있고 뗄 식은 없을 때: 분석이 'min() iterable argument is empty'로 멈추던 것(교재 장 PDF 두 개). 그림은 그대로"""
    ln = lambda y, t, x0=100, x1=300: common.Line(bbox=(x0, y, x1, y + 10), spans=[common.Span(text=t, font="f", size=10, flags=0, bbox=(x0, y, x1, y + 10), origin=(x0, y + 8))])  # noqa: E731
    pic = common.Box(page=1, bbox=(100, 100, 500, 300), cls="picture", lines=[ln(110, "Absorption coefficient"), ln(200, "(3)", 120, 140)])
    pr = common.PageRaw(0, 600, 800, 0, [pic], [], [], 0, 0, True, 0)
    formulas._split_text_display_math([pr])
    assert [b.cls for b in pr.boxes] == ["picture"] and len(pic.lines) == 2, pr.boxes


def textbook_fixes():
    """2026-12-03 교재 15장 점검: 선 그림으로 그린 기호는 □ 조각, 그림 캡션 위 빈자리의 선 그림은 그림 영역, 고정폭 여러 줄은 코드,
    'Figure 3.1a shows …'는 본문, 목차의 'Example'·'Solution', 번역 메모·밀린 번역·키릴 문자는 흠"""
    import re

    from paperlens import ai

    # 1) 글 줄 안의 채운 선 그림(조각 6개, 글리프 크기, 그 자리에 글자 없음)은 □ 조각으로 들어간다('where ∂/∂n' → 'where □/ …')
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "where      / n is the normal", fontsize=10)
    sh = page.new_shape()
    sh.draw_polyline([(80, 92), (84, 92), (85, 95), (84, 99), (80, 100), (79, 96), (80, 92)])
    sh.finish(fill=(0, 0, 0), color=None)
    sh.commit()
    lines, _ = raw_lines._raw_lines(page)
    assert re.search(r"where\s+□/ n", "".join(common._line_text(l) for l in lines)), [common._line_text(l) for l in lines]
    # 2) 그림 캡션 위에 그림 영역이 없으면 빈자리의 선 그림으로 만들고, 그 안의 짧은 글(눈금·범례)은 그림 속 글
    ln = lambda y, t, x0=100, x1=300, size=10, font="f": common.Line(bbox=(x0, y, x1, y + size), spans=[common.Span(text=t, font=font, size=size, flags=0, bbox=(x0, y, x1, y + size), origin=(x0, y + 8))])  # noqa: E731
    body = common.Box(page=1, bbox=(100, 60, 500, 100), cls="text", lines=[ln(60 + 10 * i, "Body text line of the paragraph here.", 100, 500) for i in range(4)])
    label = common.Box(page=1, bbox=(150, 150, 200, 160), cls="text", lines=[ln(150, "0.5", 150, 200)])
    cap = common.Box(page=1, bbox=(100, 300, 500, 310), cls="caption", lines=[ln(300, "Figure 7.10 Sound power of the cabin.", 100, 500)])
    pr = common.PageRaw(0, 600, 800, 0, [body, label, cap], [], [], 0, 0, True, 0, drawings=[(120, 120, 480, 280), (130, 130, 140, 140)])
    figures._caption_figures([pr])
    assert [b.cls for b in pr.boxes] == ["text", "picture", "caption"] and pr.boxes[1].bbox == (120, 120, 480, 280) and pr.boxes[1].lines == label.lines, pr.boxes
    # 3) 고정폭 글꼴이 대부분인 여러 줄 글은 코드(번역하지 않음), 'Figure 3.1a shows …'·'Table 3.1 lists …'는 본문 문장
    code = common.Box(page=1, bbox=(100, 400, 500, 430), cls="text", lines=[ln(400, "xi1=chebfun(@(xi1) xi1,[-20 20]);", font="Courier"), ln(412, "H(:,i+2)=xi1.*H(:,i+1);", font="Courier")])
    res = postprocess.postprocess([common.PageRaw(0, 600, 800, 0, [code], [], [], 0, 0, True, 0)], rich_text.Dehyphenator())
    assert [(s["kind"], s["translatable"]) for s in res["segments"]] == [("code", False)], res["segments"]
    assert patterns.CAPTION_SENTENCE_RE.match("Figure 3.1a shows the mesh") and patterns.CAPTION_SENTENCE_RE.match("Table 3.1 lists the modes")
    assert not patterns.CAPTION_SENTENCE_RE.match("Figure 3.1 Sound pressure of the cabin")
    # 4) 목차: 'Example 3.1'은 그 절 한 층 아래, 'Solution'은 넣지 않음
    seg = lambda i, t, lv=2: {"id": i, "kind": "heading", "page": 1, "level": lv, "plain": t}  # noqa: E731
    toc = outline.build_toc(None, [seg("s1", "3.2 Rooms", 2), seg("s2", "3.2.4 Modes", 3), seg("s3", "Example 3.1"), seg("s4", "Solution")])
    assert [(t["title"], t["level"]) for t in toc] == [("3.2 Rooms", 2), ("3.2.4 Modes", 3), ("Example 3.1", 4)], toc
    # 5) 번역 검사: 메모·제목에 다음 문단이 든 것·키릴 문자·LaTeX 표기는 흠, 이웃 문단의 번역(숫자가 이웃 것)은 밀림
    cap_seg = {"kind": "caption", "text": "Figure 15.1 Representation of an elementary rod model."}
    for ko in ("(번역 생략)", "Hmm, let me restate that correctly with the right segment ID mapping.", "아래가 올바른 s190 번역입니다.", "형식 формулation", "행렬 A^{-1}의 값"):
        assert ai.flaws.flawed({"kind": "text", "text": "The rod is uniform and undamped in this special case."}, ko), ko
    assert ai.flaws.rejected({"kind": "heading", "text": "15.2.1 Elementary Rod Theory"}, "15.2.1 기본 봉 이론 단면적 A, 영률 E, 점성 감쇠 계수, 질량 밀도를 갖는 곧은 봉(Figure 15.1)을 생각하자. 봉의 축 방향 변위는 위치와 시간의 함수이며, 단위 길이당 분포 하중이 걸린다.")
    assert not ai.flaws.rejected({"kind": "heading", "text": "15.2.1 Elementary Rod Theory"}, "15.2.1 기본 봉 이론")
    assert not ai.flaws.flawed({"kind": "text", "text": "(3) methods to ensure data quality (e.g., optimization), and"}, "(3) 데이터 품질을 보장하는 방법(예: 최적화), 그리고")
    # 원문의 □(선 그림 기호)가 번역에서 빠지면 흠, 수가 같거나 $…$로 풀어 쓰면 흠 아님
    glyph = {"kind": "text", "text": "where □ is the velocity and <m>p□</m> the pressure."}
    assert ai.flaws.flawed(glyph, "여기서 속도이고 <m>p□</m>는 압력이다.") and ai.flaws.flawed(glyph, "여기서 □는 속도이고 <m>p</m>는 압력이다.")
    assert not ai.flaws.flawed(glyph, "여기서 □는 속도이고 <m>p□</m>는 압력이다.") and not ai.flaws.flawed(glyph, "여기서 $\\dot{w}$는 속도이고 <m>p□</m>는 압력이다.")
    # 번호 붙은 제목의 번역에 그 번호가 없으면 저장하지 않음, 두 칸 밀려 제목+문단이 한 번역으로 든 것도 밀림
    assert ai.flaws.rejected({"kind": "heading", "text": "1.4  Choosing Numerical Methods"}, "표 1.1  진동음향 해석 방법들의 주파수 범위")
    assert not ai.flaws.rejected({"kind": "heading", "text": "1.4  Choosing Numerical Methods"}, "1.4  수치 해석 방법의 선택")
    run = [{"id": "h1", "kind": "heading", "text": "1.3.4  Wave-Based Structural Analysis"},
           {"id": "p1", "kind": "text", "text": "Other investigators have recognized that finite elements can represent waveforms in a piecewise fashion."},
           {"id": "h2", "kind": "heading", "text": "1.3.5  Future Developments"},
           {"id": "p2", "kind": "text", "text": "There are other emerging vibroacoustic methods; details are in the NOVEM proceedings on the INCE-USA website."}]
    kos = {"h1": "1.3.4  파동 기반 구조 해석", "p1": "1.3.5  향후 발전 방향\n\n다른 신흥 vibroacoustic 방법이 있으며 NOVEM 회의록은 INCE-USA 웹사이트(proceedings)에 있다.",
           "h2": "1.3.5  향후 발전", "p2": "다른 신흥 vibroacoustic 방법들이 있으며, 자세한 내용은 INCE-USA 웹사이트의 NOVEM 회의록에 있다."}
    assert ai.flaws.misplaced(run, kos) == {"p1"}, ai.flaws.misplaced(run, kos)
    # 글꼴 표로 못 바꾼 사용자 영역 문자는 □, Adobe 괄호 조각은 표준 글자로
    assert font_maps._pua_box("a \uf03d \uf8f7") == "a □ □" and font_maps._map_font_chars("\uf8eb\uf8f8", "CMEX10") == "⎛⎠"
    # 그림 영역 안에 캡션·본문이 따로 잡혔으면 그림 내용 자리로 줄이고, 안의 눈금 글은 그림에 합친다(교재 Figure 8.1)
    sp = lambda t, b, font="Times": common.Span(text=t, font=font, size=9, flags=0, bbox=b, origin=(b[0], b[3]))  # noqa: E731
    ln = lambda t, b, font="Times": common.Line(bbox=b, spans=[sp(t, b, font)])  # noqa: E731
    pic = common.Box(page=1, bbox=(50, 50, 450, 500), cls="picture", lines=[ln("10 dB", (100, 60, 130, 70))])
    tick = common.Box(page=1, bbox=(100, 200, 300, 210), cls="text", lines=[ln("100 1 000 10 000", (100, 200, 300, 210))])
    cap = common.Box(page=1, bbox=(50, 300, 450, 310), cls="caption", lines=[ln("Figure 8.1 Typical representation of the properties.", (50, 300, 450, 310))])
    body = common.Box(page=1, bbox=(50, 330, 450, 350), cls="text", lines=[ln("where T is a reference temperature and the ratio of the frequencies is", (50, 330, 450, 340)), ln("given by the shift factor of the material in the model.", (50, 340, 450, 350))])
    pr = common.PageRaw(pno=0, width=500, height=700, rotation=0, boxes=[pic, tick, cap, body], lines=[], images=[], chars=0, bad_chars=0, layout_ok=True, image_cover=0.0, drawings=[(60, 55, 440, 250)])
    figures._fit_pictures([pr])
    assert tick not in pr.boxes and tuple(round(v) for v in pic.bbox) == (60, 55, 440, 250), pic.bbox
    # 이 논문의 번호 제목과 같은 모양(본문과 다른 글꼴)인 한 줄 번호 글은 제목('6.6. Experimental Observations:')
    head = common.Box(page=1, bbox=(50, 50, 200, 60), cls="section-header", lines=[ln("4.1. Test procedure", (50, 50, 200, 60), "AdvTimes-i")])
    txt = common.Box(page=1, bbox=(50, 70, 450, 90), cls="text", lines=[ln("The plain body text of the paper is set in the regular face for every paragraph.", (50, 70, 450, 80)), ln("It continues here with more words in the same regular face.", (50, 80, 450, 90))])
    obs = common.Box(page=1, bbox=(50, 100, 220, 110), cls="text", lines=[ln("6.6. Experimental Observations:", (50, 100, 220, 110), "AdvTimes-i")])
    paragraphs._promote_styled_headings([common.PageRaw(pno=0, width=500, height=700, rotation=0, boxes=[head, txt, obs], lines=[], images=[], chars=0, bad_chars=0, layout_ok=True, image_cover=0.0)])
    assert obs.cls == "section-header" and txt.cls == "text"
    # 그림과 번호 캡션 사이의 번호 없는 '캡션'은 그림 속 설명 글(교재 Figure 14.1), 'Plate 2 space-averaged …'는 캡션이 아닌 그림 이름표
    fig = common.Box(page=1, bbox=(130, 360, 380, 520), cls="picture", lines=[])
    note = common.Box(page=1, bbox=(96, 522, 286, 597), cls="caption", lines=[ln("Joints between overlapping nodes at discontinuities;", (96, 522, 286, 530)), ln("defining a relationship between the power flow", (96, 589, 286, 597))])
    fcap = common.Box(page=1, bbox=(108, 608, 364, 617), cls="caption", lines=[ln("Figure 14.1 Simple EFEA model of two plates", (108, 608, 364, 617))])
    pr = common.PageRaw(pno=0, width=500, height=700, rotation=0, boxes=[fig, note, fcap], lines=[], images=[], chars=0, bad_chars=0, layout_ok=True, image_cover=0.0)
    figures._figure_notes([pr])
    assert note not in pr.boxes and fcap in pr.boxes and fig.bbox[3] == 597, fig.bbox
    assert patterns.CAPTION_SENTENCE_RE.match("Plate 2 space-averaged RMS velocity") and not patterns.CAPTION_SENTENCE_RE.match("Plate 2: dimensions 1 m x 2 m")
    pic = common.Box(page=1, bbox=(50, 30, 450, 250), cls="picture", lines=[ln("Plate 1 space-averaged RMS velocity", (60, 32, 200, 42))])
    plate = common.Box(page=1, bbox=(300, 32, 440, 42), cls="caption", lines=[ln("Plate 2 space-averaged RMS velocity", (300, 32, 440, 42))])
    pr = common.PageRaw(pno=0, width=500, height=700, rotation=0, boxes=[pic, plate], lines=[], images=[], chars=0, bad_chars=0, layout_ok=True, image_cover=0.0)
    figures._fit_pictures([pr])
    assert plate not in pr.boxes and len(pic.lines) == 2
    segs = [cap_seg, {"id": "b", "kind": "caption", "text": "Figure 15.2 Representation of waves at the boundaries of an element of length L."}]
    segs[0]["id"] = "a"
    assert ai.flaws.misplaced(segs, {"a": "그림 15.2  길이 L인 요소 경계에서 도달하고 떠나는 파동의 표현", "b": "그림 15.2  길이 L인 요소 경계의 파동"}) == {"a"}


def low_font_boxes():
    """글꼴이 높이를 낮게 적어 둔 PDF(NewTXMI는 0.45배)에서 수식 그림이 θ 윗부분을 자르던 것. 기준선이 상자 위 끝인 큰 기호 글꼴(CMEX)은 그대로"""

    box = lambda y0, y1, t="𝜃": rich_text._char_boxes(common.Span(t, "F", 10.0, 0, (0, y0, 5, y1), (0, 100.0)), t)[0]  # noqa: E731
    assert box(95.6, 100.1) == ("𝜃", 0, 92.5, 5, 102.5)
    assert box(93.1, 100.0)[4] == 102.5  # 꼬리를 빠뜨린 글꼴(CMR8의 괄호)
    assert box(92.0, 103.0)[2::2] == (92.0, 103.0)  # 제 높이를 아는 글꼴
    assert box(99.6, 106.0, "∑")[2::2] == (99.6, 106.0)  # CMEX


guard()
languages()
server_messages()
output_languages()
export()
math_words()
cite_after_math()
drawn_glyph_inline_math()
font_chars()
app_shortcuts()
mime_types()
figure_labels()
table_over_figure()
claude_lookup()
reanalyze_keeps_translations()
paper_title()
shown_translations()
abstract_label_split()
title_lead_split()
korean_not_translated()
refs_without_heading()
front_table_split()
drop_cap_lines()
merge_layout_symbols_only()
layout_repairs()
overbars()
front_matter_kinds()
migrate_merges()
stray_hanja()
folders()
summaries_xlsx()
summaries_md()
export_headers_en()
summaries_batch()
upload_batch()
extension_upload()
paper_keywords()
journal_names()
folder_suggestion()
split_paragraph_rejoined()
drop_cap_layout()
tall_math_rows()
remap_marks_text()
multi_chats()
chat_retry()
marks_and_notes()
mark_ko_pair()
mark_en_pair()
note_figures()
sample_crop()
card_history()
answer_quote()
quiet_disconnect()
quoted_citations()
review_fixes()
review_fixes_rest()
review2_fixes()
review3_fixes()
cut_math_glyphs()
lone_surrogate()
low_font_boxes()
def feedback_board():
    """피드백 게시판: 설치판 서버 → 게시판 서버(체험판 모드로 따로 띄운 진짜 서버)로 실제로 이어 쓰기·읽기·이미지·지우기, 중계 오류, 백업·내보내기 도구"""
    import http.server
    import importlib.util
    import json
    import secrets
    import socket
    import subprocess
    import threading
    import urllib.error
    import urllib.request

    from paperlens import __version__, feedback, i18n
    from paperlens.ai import prompts

    # 1) 민감정보 마스킹(로컬 경로·API 키·Tailscale 호스트)
    s = feedback.scrub_text(r"err at C:\Users\Alice\PaperLens and /Users/bob/doc sk-ant-api03-ABCDEFGH1234 mypc.tail123.ts.net")
    assert "Alice" not in s and "bob" not in s and "ABCDEFGH" not in s and "tail123.ts.net" not in s, s

    repo_root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("export_feedback", repo_root / "tools" / "dev" / "export_feedback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # 2) 진짜 두 서버를 잇는다
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    hub, hub_data, admin = f"http://127.0.0.1:{port}", Path(tempfile.mkdtemp(prefix="paperlens-hub-test-")), secrets.token_hex(16)
    env = {k: v for k, v in os.environ.items() if k not in ("PAPERLENS_PUBLIC_HOSTS", "PAPERLENS_DEMO_IP_HEADER", "GEMINI_API_KEY")}
    env |= {"PAPERLENS_MODE": "demo", "PAPERLENS_DEMO_FEEDBACK": "1", "PAPERLENS_DATA_DIR": str(hub_data), "PAPERLENS_PORT": str(port), "PAPERLENS_FEEDBACK_ADMIN": admin, "PYTHONPATH": str(repo_root), "PYTHONIOENCODING": "utf-8"}
    code = f"import uvicorn; from paperlens import server; uvicorn.run(server.app, host='127.0.0.1', port={port})"
    log_file = hub_data / "server.log"
    log = log_file.open("wb")
    proc = subprocess.Popen([sys.executable, "-c", code], env=env, cwd=hub_data, stdout=log, stderr=subprocess.STDOUT)
    real_url, config.FEEDBACK_URL = config.FEEDBACK_URL, hub
    assert real_url == "https://paperlens-ai.com" or os.environ.get("PAPERLENS_FEEDBACK_URL"), real_url
    before = config.SETTINGS_PATH.read_bytes() if config.SETTINGS_PATH.exists() else None
    c = TestClient(server.app)
    h = {"host": LOCAL, "x-paperlens": "1"}
    png = b"\x89PNG\r\n\x1a\n" + b"pixels" * 9
    try:
        end = time.time() + 60
        while True:
            try:
                urllib.request.urlopen(urllib.request.Request(hub + "/api/health", headers={"User-Agent": "t"}), timeout=2).read()
                break
            except (urllib.error.URLError, TimeoutError):
                assert proc.poll() is None and time.time() < end, log_file.read_text(encoding="utf-8", errors="replace")[-2000:]
                time.sleep(0.2)

        # 설정: 옛 url·betaCode가 남아 있어도 무시하고, 번호는 화면에 보내지 않는다
        tid = "3d107e97-0000-4000-8000-0000000000aa"
        old = json.loads(before or b"{}") | {"feedback": {"url": "https://old.example", "betaCode": "old-code", "testerId": tid, "alias": "연구실A"}}
        config.SETTINGS_PATH.write_text(json.dumps(old), encoding="utf-8")
        answers = []  # 앱이 화면에 준 답 전부

        def ask(method, path, status=200, **kw):
            r = c.request(method, "/api/feedback/" + path, headers=h, **kw)
            assert r.status_code == status, (method, path, r.status_code, r.text[:300])
            answers.append(r.text)
            return r.json() if r.headers["content-type"].startswith("application/json") else r

        got = ask("GET", "config")
        assert got["configured"] and got["alias"] == "연구실A" and got["context"]["app_version"] == __version__ and got["adminEnabled"] is False and "url" not in got, got
        ask("PUT", "config", json={"url": "https://evil.example", "alias": " 연구실B "})
        saved = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))["feedback"]
        assert saved == {"testerId": tid, "alias": "연구실B"} and config.FEEDBACK_URL == hub, saved
        answers.append(c.get("/api/settings", headers={"host": LOCAL}).text)

        # X-PaperLens 없는 POST는 여전히 차단
        assert c.post("/api/feedback/posts", headers={"host": LOCAL}, json={"category": "bug", "title": "x"}).status_code == 403

        # 이미지: 파일 앞 바이트로 확인(적은 종류는 믿지 않는다), 2MB까지, 같은 서버 주소로 다시 받는다
        assert ask("POST", "attachments", 400, files={"file": ("a.png", b"hi", "image/png")})["code"] == "feedback_image"
        assert ask("POST", "attachments", 400, files={"file": ("a.png", png + b"0" * 2 * 2**20, "image/png")})["code"] == "feedback_image"
        att = ask("POST", "attachments", files={"file": ("shot.txt", png, "text/plain")}, data={"width": 640, "height": 480})["attachment"]
        assert (att["mime"], att["size"], att["width"], att["height"]) == ("image/png", len(png), 640, 480), att
        assert att["signed_url"] == f"/api/feedback/attachments/{att['path']}"
        r = c.get(att["signed_url"], headers={"host": LOCAL})
        assert r.content == png and r.headers["content-type"] == "image/png" and "no-store" in r.headers["cache-control"], r.headers

        # 글: 버전 정보가 저절로 붙고 진단의 PC 경로는 가려진다
        post = ask(
            "POST",
            "posts",
            json={
                "category": "translation_ai",
                "title": "전문용어 번역 피드백",
                "description": "blocked force를 그대로 두면 좋겠습니다.",
                "rating": 2,
                "issue_tags": ["terminology"],
                "consent_training": True,
                "source_channel": "web_portal",
                "private_payload": {
                    "source_text": "The blocked force is invariant.",
                    "model_output": "차단된 힘은 불변이다.",
                    "user_correction": "blocked force는 불변이다.",
                    "diagnostics": {"note": r"C:\Users\SecretName\test.pdf"},
                    "attachments": [att],
                },
            },
        )["post"]
        assert post["is_mine"] and post["source_channel"] == "desktop_app" and post["prompt_version"] == prompts.PROMPT_VERSION and post["analysis_version"] == common.ANALYSIS_VERSION, post
        assert (post["source_lang"], post["target_lang"], post["sentiment"], post["author_alias"], post["issue_tags"]) == ("en", "ko", "negative", "연구실B", ["terminology"]), post
        pid = post["id"]
        assert ask("GET", "posts?q=" + "전문용어")["total"] == 1 and ask("GET", "posts?mine=1&category=bug")["posts"] == []
        assert ask("POST", f"posts/{pid}/vote") == {"voted": True, "upvote_count": 1}
        com = ask("POST", f"posts/{pid}/comments", json={"body": "동감합니다", "author_alias": "연구실C"})["comment"]
        assert com["is_mine"] and com["author_alias"] == "연구실C" and not com["is_admin"] and config.load_settings()["feedback"]["alias"] == "연구실C", com
        det = ask("GET", f"posts/{pid}")
        priv = det["private_payload"]
        assert priv["user_correction"] == "blocked force는 불변이다." and "SecretName" not in priv["diagnostics"]["note"] and [x["path"] for x in priv["attachments"]] == [att["path"]], priv
        assert len(det["comments"]) == 1 and det["post"]["voted"] and det["post"]["comment_count"] == 1

        # 올린 글에 보태기: PC 경로는 가리고 논문 번호는 넘기지 않는다
        att2 = ask("POST", "attachments", files={"file": ("b.png", png, "image/png")})["attachment"]
        up = ask("POST", f"posts/{pid}/extra", json={"description": "보탠 내용", "paper_id": "비밀번호", "private_payload": {"diagnostics": {"note": r"D:\x C:\Users\SecretName\a"}, "attachments": [att2]}})["post"]
        got = ask("GET", f"posts/{pid}")["private_payload"]
        assert up["description"] == "보탠 내용" and up["consent_training"] is True and "SecretName" not in got["diagnostics"]["note"] and len(got["attachments"]) == 2, got

        # 다른 PC(다른 번호): 글은 보이지만 발췌·이미지는 안 보이고 지울 수 없다
        config.save_settings({"feedback": {"testerId": "3d107e97-0000-4000-8000-0000000000bb"}})
        det = ask("GET", f"posts/{pid}")
        assert det["private_payload"] is None and not det["post"]["is_mine"] and "app_version" not in det["post"] and "admin_note" not in det["post"], det
        assert ask("GET", f"attachments/{att['path']}", 404)["code"] == "feedback_not_found"
        assert ask("POST", f"posts/{pid}/extra", 403, json={"description": "남"})["code"] == "feedback_not_owner"
        assert ask("DELETE", f"posts/{pid}", 403)["code"] == "feedback_not_owner" and ask("DELETE", f"comments/{com['id']}", 403)["code"] == "feedback_not_owner"
        config.save_settings({"feedback": {"testerId": tid}})

        # 게시판의 오류는 앱의 화면 언어로 그대로 온다. 이상한 번호는 보내지도 않는다
        config.save_settings({"uiLanguage": "en"})
        bad = ask("POST", "posts", 400, json={"category": "bug", "title": "x"})
        assert bad == {"error": i18n.MESSAGES["en"]["feedback.need_title"], "code": "feedback_invalid"}, bad
        config.save_settings({"uiLanguage": "ko"})
        ask("GET", "posts/..%2f..%2fsettings", 404)
        ask("GET", "posts/x", 404)
        # 설치판은 관리자 헤더를 넘기지 않는다
        for m, path in (("GET", "admin"), ("GET", "export"), ("PATCH", f"posts/{pid}")):
            r = c.request(m, "/api/feedback/" + path, headers={**h, "x-admin-secret": admin}, json={"hidden": True} if m == "PATCH" else None)
            assert r.status_code == 403 and r.json()["code"] == "feedback_admin", (m, path, r.text)

        # 백업·내보내기 도구(관리자 키로)
        path, new = mod.backup(hub, admin, hub_data / "backup")
        data = json.loads(path.read_text(encoding="utf-8"))
        assert new == 2 and (path.parent / "images" / f"{att['path']}.png").read_bytes() == png and mod.backup(hub, admin, hub_data / "backup")[1] == 0
        assert data["posts"][0]["source_text"] == "The blocked force is invariant." and len(data["comments"]) == len(data["votes"]) == 1 and tid not in path.read_text(encoding="utf-8")
        assert mod.export_records(data["posts"], hub_data / "set")["exported_ids"] == [pid]
        mod.call(hub, admin, f"posts/{pid}", "PATCH", {"training_status": "exported"})
        assert json.loads(mod.call(hub, admin, "export"))["posts"][0]["training_status"] == "exported"
        try:
            mod.call("http://example.com", admin, "export")
            raise AssertionError("https가 아닌데 관리자 키를 보냄")
        except SystemExit:
            pass

        # 자기 댓글과 글 지우기: 이미지도 함께
        assert ask("DELETE", f"comments/{com['id']}") == {"ok": True} and ask("GET", f"posts/{pid}")["comments"] == []
        assert ask("DELETE", f"posts/{pid}") == {"ok": True}
        ask("GET", f"posts/{pid}", 404)
        assert not list((hub_data / "feedback").iterdir()) and ask("GET", "posts")["total"] == 0
        # 번호는 화면에 준 답에도, 게시판 서버의 자료·로그에도 없다
        log.flush()
        files = [f for f in hub_data.rglob("*") if f.is_file()]
        assert not any("3d107e97" in x for x in answers) and not any(b"3d107e97" in f.read_bytes() for f in files) and admin.encode() not in log_file.read_bytes()
        assert (hub_data / "feedback.db").exists()

        # 중계 실패를 화면이 code로 가린다: 게시판이 만들지 않은 429·403·5xx·옮김·이상한 글, 늦음, 못 닿음
        seen = []

        class Broken(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append(dict(self.headers.items()))
                if reply[0] == "slow":
                    time.sleep(1)
                    return
                self.send_response(reply[0])
                self.send_header("Content-Type", "application/json" if reply[1].startswith("{") else "text/html")
                self.send_header("Location", f"http://127.0.0.1:{srv.server_address[1]}/elsewhere")
                self.end_headers()
                self.wfile.write(reply[1].encode())

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Broken)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        config.FEEDBACK_URL, feedback.HTTP_TIMEOUT = f"http://127.0.0.1:{srv.server_address[1]}", 0.3
        demo_429 = json.dumps({"error": "요청이 너무 잦아요", "code": "demo_limit", "kind": "rate"})
        try:
            for reply, status, name in (
                ((429, demo_429), 429, "busy"),
                ((429, "<html>"), 429, "busy"),
                ((403, "<html>blocked"), 502, "down"),
                ((403, json.dumps({"error": "x", "code": "demo_locked"})), 502, "down"),
                ((500, "oops"), 502, "down"),
                ((302, ""), 502, "down"),
                (("slow", ""), 504, "timeout"),
            ):
                n = len(seen)
                assert ask("GET", "posts", status) == {"error": i18n.MESSAGES["ko"][f"feedback.{name}"], "code": f"feedback_{name}"}, reply
                assert len(seen) == n + 1, "옮겨 간 주소를 따라감"
        finally:
            srv.shutdown()
            srv.server_close()
            feedback.HTTP_TIMEOUT = 15
        assert seen[0]["User-Agent"] == f"PaperLens/{__version__}" and seen[0]["X-Tester-Id".title()] == tid, seen[0]
        assert ask("GET", "posts", 502)["code"] == "feedback_unreachable"
    finally:
        config.FEEDBACK_URL = real_url
        proc.kill()
        proc.wait()
        log.close()
        if before is None:
            config.SETTINGS_PATH.unlink(missing_ok=True)
        else:
            config.SETTINGS_PATH.write_bytes(before)

    # 3) 내보내기 도구가 고르는 것 + 중복 방지
    sample = [
        {
            "id": "fb-1",
            "category": "translation_ai",
            "feature_type": "translate_full",
            "source_lang": "en",
            "target_lang": "ko",
            "rating": 2,
            "issue_tags": ["terminology"],
            "llm_model": "sonnet",
            "llm_effort": "low",
            "prompt_version": prompts.PROMPT_VERSION,
            "source_text": "The blocked force is invariant.",
            "model_output": "차단된 힘은 불변이다.",
            "user_correction": "blocked force는 불변이다.",
        },
        {
            "id": "fb-2",
            "category": "layout",
            "layout_engine": "own",
            "layout_model": "full-v4",
            "analysis_version": 45,
            "issue_tags": ["formula_as_text"],
            "layout_payload": {"page": 3, "w": 612, "h": 792, "blocks": [{"id": "b1", "kind": "text"}]},
        },
    ]
    out_dir = Path(os.environ["PAPERLENS_DATA_DIR"]) / "fb_export_test"
    r1 = mod.export_records(sample, out_dir)
    assert r1["translation_pairs"] == 1 and r1["eval_cases"] == 1 and r1["layout_feedback"] == 1, r1
    # 같은 데이터를 다시 내보내면 id 중복으로 0건이어야 한다
    r2 = mod.export_records(sample, out_dir)
    assert r2["translation_pairs"] == 0 and r2["eval_cases"] == 0 and r2["layout_feedback"] == 0, r2
    pair = json.loads((out_dir / "translation_pairs.jsonl").read_text(encoding="utf-8").strip())
    assert pair["chosen"] == "blocked force는 불변이다." and pair["rejected"] == "차단된 힘은 불변이다."
    lay = json.loads((out_dir / "layout_feedback.jsonl").read_text(encoding="utf-8").strip())
    assert lay["page"] == 3 and lay["model"] == "full-v4"


def installed_edition():
    """설치판: 자료 폴더 정하기, 탐색기 연결 명령, 끄기(--quit)의 종료 코드. 레지스트리와 실제 앱(8765)은 건드리지 않는다"""
    import ctypes
    import http.server
    import json
    import subprocess
    import threading

    from paperlens import desktop, paths, winassoc

    # 자료 폴더: 환경 변수 > 설치판은 %LOCALAPPDATA% > 앱 폴더
    root = Path(tempfile.mkdtemp(prefix="paperlens-inst-")).resolve()
    old = {k: os.environ.get(k) for k in ("PAPERLENS_DATA_DIR", "LOCALAPPDATA")}
    try:
        assert paths.data_dir(root) == config.DATA_DIR == Path(old["PAPERLENS_DATA_DIR"]).resolve()
        del os.environ["PAPERLENS_DATA_DIR"]
        os.environ["LOCALAPPDATA"] = str(root / "local")
        assert paths.data_dir(root) == root / "data" and not paths.is_installed(root)
        (root / "installed").touch()
        assert paths.data_dir(root) == root / "local" / "PaperLens" / "data" and paths.is_installed(root)
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    assert config.INSTALLED is False
    try:
        desktop.run(False)
        raise AssertionError("설치판이 아닌데 켜짐")
    except RuntimeError:
        pass
    if sys.platform != "win32":
        return

    # 탐색기 연결: 함께 깔린 pythonw.exe, 지우기는 이 설치판의 것일 때만
    (root / "python").mkdir()
    (root / "python" / "pythonw.exe").touch()
    removed, real = [], (winassoc._read, winassoc.uninstall, sys.executable, config.PORT)
    config.INSTALLED, sys.executable = True, str(root / "python" / "python.exe")
    winassoc.uninstall = lambda: removed.append(1)
    try:
        cmd = f'"{root / "python" / "pythonw.exe"}" "{config.APP_DIR / "open_pdf.pyw"}" "%1"'
        assert winassoc.expected_command() == cmd
        for found, n in ((None, 0), (cmd.replace("python", "other"), 0), (cmd.upper(), 1)):
            winassoc._read = lambda *_a, _f=found: _f
            assert desktop.unregister() == 0 and len(removed) == n, found
        (root / "python" / "pythonw.exe").unlink()
        assert winassoc.expected_command() is None
    finally:
        config.INSTALLED = False
        winassoc._read, winassoc.uninstall, sys.executable, _ = real

    # 끄기: 뮤텍스가 있을 때만(설치판이 켜져 있을 때만) 부탁하고, 프로세스가 끝날 때까지 기다린다
    answer, asked = [404, {}], []

    class Fake(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body):
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            self.reply(200, {"app": "PaperLens"})

        def do_POST(self):
            asked.append((self.path, self.headers["X-PaperLens"]))
            self.reply(*answer)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    k = desktop._kernel32()
    config.PORT = srv.server_address[1]
    try:
        assert desktop.quit_running() == 0 and not asked  # zip판·개발판만 켜져 있다
        held = k.CreateMutexW(None, False, desktop._mutex_name(config.PORT))
        answer[:] = [409, {}]
        assert desktop.quit_running() == 2 and asked == [("/api/system/quit", "1")]
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
        answer[:] = [200, {"ok": True, "pid": child.pid}]
        assert desktop.quit_running() == 0 and child.wait(0.5) == 0
        answer[:] = [404, {}]  # 뮤텍스를 쥔 것이 서버가 아니면 그것이 끝나기를 기다린다
        threading.Timer(1, ctypes.windll.kernel32.CloseHandle, (ctypes.c_void_p(held),)).start()
        assert desktop.quit_running() == 0
    finally:
        config.PORT = real[3]
        srv.shutdown()
        srv.server_close()


def own_window():
    """설치판의 창(window.py): 여는 길, 주소 가리기, 자리 기억, 끌 때 함께 닫기(창을 진짜로 띄우지는 않는다)"""
    if sys.platform != "win32":
        return
    import subprocess

    from paperlens import desktop, window

    # 설치판만 자기 창으로 연다. 실행하지 못하면 브라우저 길로 간다
    ran, old = [], (app_window.INSTALLED, app_window.open_in_browser, subprocess.Popen)
    app_window.open_in_browser = lambda u, browser_fallback=True: not ran.append(("browser", u, browser_fallback))
    subprocess.Popen = lambda args, **k: ran.append(args)
    try:
        assert old[0] is False and app_window.open_url("u1", browser_fallback=False)
        app_window.INSTALLED = True
        assert app_window.open_url("u2", browser_fallback=False)

        def broken(*a, **k):
            raise OSError

        subprocess.Popen = broken
        assert app_window.open_url("u3")
        assert ran[0] == ("browser", "u1", False) and ran[1][1:] == ["-m", "paperlens.window", "u2"] and ran[2] == ("browser", "u3", True)
    finally:
        app_window.INSTALLED, app_window.open_in_browser, subprocess.Popen = old

    base = f"http://127.0.0.1:{config.PORT}"
    assert window.is_mine(base) and window.is_mine(base + "/#/paper/1")
    for other in (base + "0/", base + "@evil.com/", "https://evil.com/", "file:///C:/a.pdf"):
        assert not window.is_mine(other), other

    window.DIR.mkdir(parents=True, exist_ok=True)
    assert window.load_state() == {}
    window.STATE.write_text('{"rect": [-1900, 10, -500, 900], "max": true, "zoom": 1.25}', encoding="utf-8")
    assert window.load_state() == {"rect": [-1900, 10, -500, 900], "max": True, "zoom": 1.25}
    for bad in ("{", "[]", '{"rect": [0, 0, 5, 5], "max": false, "zoom": 1}', '{"rect": [0, 0, 900], "max": false, "zoom": 1}', '{"rect": null, "max": 0, "zoom": 1}'):
        window.STATE.write_text(bad, encoding="utf-8")
        assert window.load_state() == {}, bad

    # 창이 있으면 '닫아라'를 알리고 끝나기를 기다린다. 안 닫히면 False
    port = 1  # 진짜 앱의 창을 건드리지 않게
    assert desktop.close_windows(port)
    child = """if 1:
        import sys
        from paperlens import desktop
        k, (alive, close) = desktop._kernel32(), desktop.window_names(1)
        k.CreateMutexW(None, False, alive)
        e = k.CreateEventW(None, True, False, close)
        print("ok", flush=True)
        sys.exit(k.WaitForSingleObject(e, 20000))"""
    p = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, cwd=Path(__file__).resolve().parents[1])
    assert p.stdout.readline().strip() == b"ok"
    assert desktop.close_windows(port) and p.wait(5) == 0
    k, limit = desktop._kernel32(), desktop.CLOSE_LIMIT
    held, desktop.CLOSE_LIMIT = k.CreateMutexW(None, False, desktop.window_names(port)[0]), 0.3
    try:
        assert not desktop.close_windows(port)
    finally:
        k.CloseHandle(held)
        desktop.CLOSE_LIMIT = limit


def update_rules():
    """새 버전 확인의 판단 규칙과 기억(진짜 인터넷은 부르지 않는다)"""
    import io
    import urllib.error
    import urllib.request

    from paperlens import updates
    from paperlens.server.routes import update as route

    base = updates.RELEASES
    exe = {"name": "PaperLens-Setup.exe", "browser_download_url": base + "download/v0.3.0/PaperLens-Setup.exe"}
    rel = lambda tag="v0.3.0", **kw: {"tag_name": tag, "html_url": base + "tag/" + tag, "assets": [exe], **kw}  # noqa: E731
    view = lambda release, current="0.2.0", installed=True: updates.view(updates._parse(release), True, current, installed)  # noqa: E731
    page = base + "tag/v0.3.0"
    assert view(rel()) == {"enabled": True, "current": "0.2.0", "latest": "0.3.0", "newer": True, "url": exe["browser_download_url"], "notes": page, "kind": "setup", "canInstall": False}
    for current in ("0.3.0", "0.4.0"):  # 같은 판, 옛 판
        assert view(rel(), current) == {"enabled": True, "current": current, "latest": "0.3.0", "newer": False, "url": None, "notes": None, "kind": "page", "canInstall": False}
    assert view(rel("v0.10.0"), "0.9.1")["newer"] and not view(rel("0.9.1"), "0.10.0")["newer"]
    for got in (view(rel(assets=[])), view(rel(assets=None)), view(rel(assets=[{**exe, "name": "PaperLens-Setup.exe.txt"}])), view(rel(), installed=False)):
        assert (got["kind"], got["url"], got["newer"]) == ("page", page, True), got
    # 우리 릴리스 아래가 아닌 주소는 쓰지 않는다
    for bad in ("https://evil.example/x.exe", "https://github.com/other/paperlens/releases/x", "javascript:alert(1)", None, 3):
        got = view(rel(html_url=bad, assets=[{**exe, "browser_download_url": bad}]))
        assert (got["kind"], got["url"], got["notes"]) == ("page", base + "latest", base + "latest"), got
    for odd in (rel("v0.3.0-rc.1"), rel("model-full-v4"), rel("v0.3"), rel(draft=True), rel(prerelease=True), rel(tag_name=None), [], "x", None, {}):
        try:
            updates._parse(odd)
        except ValueError:
            continue
        raise AssertionError(odd)

    asked, answer, now = [], [rel()], [1000.0]

    def fetch(context=None):
        asked.append(1)
        time.sleep(0.05)
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]

    real = updates.fetch_latest, updates.time, route.__version__
    updates.fetch_latest, updates.time, updates._last = fetch, types.SimpleNamespace(monotonic=lambda: now[0]), None
    route.__version__ = "0.2.0"
    c = TestClient(server.app)
    get = lambda q="": c.get("/api/update" + q, headers={"host": LOCAL}).json()  # noqa: E731
    try:
        config.save_settings({"updateCheck": False})
        assert get() == {"enabled": False, "current": "0.2.0", "latest": None, "newer": False, "url": None, "notes": None, "kind": "page", "canInstall": False} and not asked
        config.save_settings({"updateCheck": True})
        with ThreadPoolExecutor(5) as pool:  # 동시에 와도 조회는 한 번
            assert [x["latest"] for x in pool.map(lambda _: updates.latest_release(), range(5))] == ["0.3.0"] * 5 and len(asked) == 1
        for later, q, count in ((59, "?refresh=true", 1), (61, "?refresh=true", 2), (updates.DAY - 1, "", 2), (1, "", 3)):
            now[0] += later
            assert get(q)["newer"] and len(asked) == count, (later, q, len(asked))
        # 실패(시간 초과, 인터넷 없음, 403 한도 초과, JSON이 아님)는 조용히, 한 시간 기억
        limit = urllib.error.HTTPError(updates.API, 403, "rate limit exceeded", {}, None)
        for error in (TimeoutError(), urllib.error.URLError("no network"), limit, ValueError("bad json")):
            answer[0], updates._last, before = error, None, len(asked)
            got = get()
            assert (got["latest"], got["newer"], got["url"]) == (None, False, None) and len(asked) == before + 1, got
            now[0] += updates.HOUR - 1
            assert get() == got and len(asked) == before + 1
            now[0] += 2
            assert get() == got and len(asked) == before + 2
    finally:
        updates.fetch_latest, updates.time, route.__version__ = real
        updates._last = None

    # 조회 함수: 정해진 주소, 버전 없는 User-Agent, 토큰 없음, 5초, 크기 제한
    sent, body = [], [b'{"tag_name": "v1.0.0"}']

    def urlopen(req, timeout=None, context=None):
        sent.append((req.full_url, dict(req.header_items()), timeout))
        return io.BytesIO(body[0])

    real_open, urllib.request.urlopen = urllib.request.urlopen, urlopen
    try:
        assert updates.fetch_latest() == {"tag_name": "v1.0.0"}
        url, headers, timeout = sent[0]
        assert url == updates.API and timeout == 5 and headers == {"User-agent": "PaperLens", "Accept": "application/vnd.github+json"}, sent
        body[0] = b" " * (updates.MAX_BYTES + 1)
        try:
            updates.fetch_latest()
            raise AssertionError("큰 답을 받았다")
        except ValueError:
            pass
    finally:
        urllib.request.urlopen = real_open


def update_install():
    """업데이트 버튼: 확인이 하나라도 틀리면 실행하지 않는다. 인터넷도 설치 파일도 진짜는 부르지 않는다"""
    import hashlib
    import io
    import threading
    import urllib.error
    import urllib.request
    import urllib.response
    from email.message import Message

    from paperlens import updates
    from paperlens.i18n import MESSAGES
    from paperlens.jobs import Job
    from paperlens.server import state
    from paperlens.server.routes import update as route

    exe_bytes = b"MZ" + b"x" * 600_000
    url = updates.RELEASES + "download/v0.3.0/PaperLens-Setup.exe"
    good = {"name": "PaperLens-Setup.exe", "browser_download_url": url, "digest": "sha256:" + hashlib.sha256(exe_bytes).hexdigest(), "size": len(exe_bytes)}
    rel = lambda tag="v0.3.0", **kw: {"tag_name": tag, "html_url": updates.RELEASES + "tag/" + tag, "assets": [{**good, **kw}]}  # noqa: E731

    # 버튼을 보일지: 설치판의 데스크톱, 더 새 버전, 주소·sha256·크기가 모두 맞을 때만
    can = lambda release, current="0.2.0", desktop=True: updates.view(updates._parse(release), True, current, True, desktop)["canInstall"]  # noqa: E731
    assert can(rel()) is True and can(rel(digest=good["digest"].replace("sha256:", "SHA256:"))) is False
    assert not can(rel(), desktop=False) and not can(rel(), "0.3.0") and not can(rel(), "0.4.0")
    for bad in (
        *({"browser_download_url": u} for u in (None, url + "?x", url.replace("https", "http"), url.replace("v0.3.0", "v0.2.9"), url.replace("kimtj0820-spec", "other"), url.replace("github.com", "github.com.evil.example"))),
        *({"digest": d} for d in (None, "", "sha256:" + "0" * 63, "sha512:" + "0" * 64, "sha256:" + "g" * 64, 3)),
        *({"size": n} for n in (None, 0, -1, True, "600002", 1.5, updates.MAX_SETUP + 1)),
    ):
        assert not can(rel(**bad)), bad

    # 넘어가는 곳: https의 두 호스트만(똑같이). 실제 연결 자리만 가짜
    went, hop = [], [""]

    class FakeHttps(urllib.request.HTTPSHandler):
        def https_open(self, req):
            went.append(req.full_url)
            headers = Message()
            if len(went) == 1:
                headers["Location"] = hop[0]
            return self.reply(req, headers, 302 if len(went) == 1 else 200)

        def reply(self, req, headers, code):
            r = urllib.response.addinfourl(io.BytesIO(exe_bytes), headers, req.full_url, code)
            r.msg = "x"
            return r

    real_https, urllib.request.HTTPSHandler = urllib.request.HTTPSHandler, FakeHttps
    try:
        hop[0] = "https://release-assets.githubusercontent.com/a?sig=1"
        assert updates.open_download(url).read() == exe_bytes and went == [url, hop[0]]
        for hop[0] in ("http://github.com/x", "https://evil.example/x", "https://github.com.evil.example/x", "https://github.com@evil.example/x", "https://github.com:444/x", "https://x.github.com/x", "ftp://github.com/x", "file:///C:/x"):
            went.clear()
            try:
                updates.open_download(url)
                raise AssertionError(hop[0])
            except (ValueError, urllib.error.HTTPError):  # file:은 파이썬이 먼저 막는다
                assert went == [url], went
    finally:
        urllib.request.HTTPSHandler = real_https

    ran, body, answer, code, hold = [], [exe_bytes], [rel()], [5], threading.Event()
    hold.set()
    on_open = [lambda: None]

    class Body(io.BytesIO):
        def read(self, n=-1):
            hold.wait(10)
            return super().read(n)

    def open_download(u, context=None):
        assert u == url
        on_open[0]()
        if isinstance(body[0], Exception):
            raise body[0]
        return Body(body[0])

    def popen(args, **kw):
        ran.append((args, kw, Path(args[0]).read_bytes() == exe_bytes))
        if isinstance(code[0], Exception):
            raise code[0]
        return types.SimpleNamespace(wait=lambda: code[0])

    real = updates.fetch_latest, updates.open_download, updates.subprocess, updates.shutil, updates.__version__, route.__version__
    updates.fetch_latest = lambda context=None: answer[0]
    updates.open_download = open_download
    updates.subprocess = types.SimpleNamespace(Popen=popen)
    free = [10**12]
    updates.shutil = types.SimpleNamespace(disk_usage=lambda p: types.SimpleNamespace(free=free[0]))
    updates.__version__ = route.__version__ = "0.2.0"
    server.main._remote.update(host=TS, users={"me@example.com"})
    c, path = TestClient(server.app), "/api/update/install"
    me = {"host": LOCAL, "x-paperlens": "1"}
    ko = MESSAGES["ko"]
    config.save_settings({"uiLanguage": "ko"})

    def press(status=200, headers=me):
        updates._last = None
        r = c.post(path, headers=headers)
        assert r.status_code == status, (r.status_code, r.text)
        return r.json() if "json" in r.headers["content-type"] else r.text

    def finish():
        """딴 스레드가 끝난 뒤의 상태. update 폴더에는 기록 말고 아무것도 남지 않아야 한다"""
        for t in threading.enumerate():
            if t.name.endswith("(_run)"):  # start_install이 만든 것 모두(하나보다 많으면 ran에 드러난다)
                t.join(10)
        assert not updates.installing() and not updates._leftovers(), updates._leftovers()
        return c.get(path, headers={"host": LOCAL}).json()

    try:
        assert c.get(path, headers={"host": LOCAL}).json() == {"state": "idle", "done": 0, "total": 0, "error": None}
        assert press(404) == {"error": ko["system.installed_only"]}  # 설치판(desktop.py)으로 켜지 않았다
        state.desktop = object()
        assert c.get("/api/update?refresh=true", headers={"host": LOCAL}).json()["canInstall"] is True
        # 다른 웹페이지, 크롬 확장, 휴대폰
        for h in (
            {"host": LOCAL},
            {**me, "origin": "https://evil.example"},
            {**me, "origin": "null"},
            {**me, "origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop"},
            {**me, "host": "evil.example"},
            {**me, "x-forwarded-for": "100.64.0.9"},
            {**me, "host": TS, "tailscale-user-login": "me@example.com"},
            {**me, "host": TS, "tailscale-user-login": "me@example.com", "x-forwarded-for": "100.64.0.9", "origin": f"https://{TS}"},
        ):
            press(403, h)
        state.jobs.jobs["busy"] = job = Job("translate", "p", "시험")
        assert press(409) == {"error": ko["update.busy"]}
        job.status = "done"
        for release, why in ((rel(tag="v0.2.0"), "none"), (rel(tag="v0.1.9"), "none"), (rel(digest=None), "none"), ([], "check_failed")):
            answer[0] = release
            assert press(409) == {"error": ko["update." + why]}, release
        answer[0] = rel()
        assert not ran and not updates.installing()

        # 받은 것이 틀리면 실행 0번
        for body[0], why in (
            (exe_bytes[:-1], "mismatch"),
            (exe_bytes + b"x", "mismatch"),
            (b"MZ" + b"y" * 600_000, "mismatch"),
            (b"", "mismatch"),
            (TimeoutError(), "download"),
            (ValueError("redirect refused"), "download"),
        ):
            assert press()["state"] in ("downloading", "error")
            assert (got := finish())["state"] == "error" and got["error"] == ko["update." + why], (why, got)
        body[0], free[0] = exe_bytes, len(exe_bytes) + updates.ROOM - 1
        press()
        assert finish()["error"] == ko["update.space"]
        free[0] += 1
        on_open[0] = lambda: setattr(job, "status", "running")  # 받는 사이에 작업이 시작됨
        press()
        assert finish()["error"] == ko["update.busy"] and not ran
        on_open[0], job.status = lambda: None, "done"

        # 정말 동시에 불러도 한 번(경로가 먼저 보는 것을 거치지 않고, '하는 중인가'와 시작 사이를 벌려서). 받는 중에는 진행을 보인다
        hold.clear()
        gate, installing = threading.Barrier(5), updates.installing

        def together(_):
            gate.wait(10)
            return updates.start_install(updates._parse(rel()), state.jobs.busy)

        updates.installing = lambda: (installing(), time.sleep(0.05))[0]
        try:
            with ThreadPoolExecutor(5) as pool:
                first = list(pool.map(together, range(5)))
        finally:
            updates.installing = installing
        assert all(x == {"state": "downloading", "done": 0, "total": len(exe_bytes), "error": None} for x in first), first
        job.status = "running"
        assert press()["state"] == "downloading"  # 하는 중이면 작업 중이어도 지금 상태를 준다
        job.status = "done"
        hold.set()
        got = finish()
        assert got == {"state": "error", "done": len(exe_bytes), "total": len(exe_bytes), "error": ko["update.failed"]}, got  # 설치 파일이 앱을 끄지 않고 끝남
        folder = config.DATA_DIR / "update"
        args = [str(folder / "PaperLens-0.3.0.exe"), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH=1", f"/LOG={folder / 'setup.log'}"]
        assert ran == [(args, {"cwd": folder}, True)], ran
        config.save_settings({"uiLanguage": "en"})
        assert c.get(path, headers={"host": LOCAL}).json()["error"] == MESSAGES["en"]["update.failed"]
        config.save_settings({"uiLanguage": "ko"})
        code[0] = PermissionError("blocked")
        press()
        assert finish()["error"] == ko["update.launch"] and len(ran) == 2

        # 켤 때 정리: 우리 이름의 파일만 지운다. 더 새 판의 설치 파일이 남아 있을 때만 '지난번 실패'
        keep = [folder / n for n in ("setup.log", "PaperLens-note.txt", "other.exe")]
        for f in keep:
            f.write_text("x")
        for names, failed in ((["PaperLens-0.2.0.exe"], False), (["PaperLens-0.3.0.exe.part"], False), (["PaperLens-0.10.0.exe", "PaperLens-0.1.0.exe"], True), ([], False)):
            updates._install.update(state="idle", done=0, total=0, error=None)
            for n in names:
                (folder / n).write_text("x")
            updates.clean_up()
            got = c.get(path, headers={"host": LOCAL}).json()
            assert (got["state"], got["error"]) == (("error", ko["update.unfinished"]) if failed else ("idle", None)), (names, got)
            end = time.time() + 10
            while updates._leftovers() and time.time() < end:
                time.sleep(0.01)
            assert not updates._leftovers() and all(f.exists() for f in keep)

        # 켤 때의 정리가 끝나기 전에 눌러도, 받기는 그 뒤에 시작한다(새로 받은 파일을 정리가 지우지 않게)
        sweeping, swept, opened, sweep = threading.Event(), threading.Event(), threading.Event(), updates._sweep
        updates._sweep = lambda: (sweeping.set(), swept.wait(10), sweep())
        on_open[0] = opened.set
        try:
            (folder / "PaperLens-0.2.0.exe").write_text("x")
            updates.clean_up()
            assert sweeping.wait(10)
            press()
            assert not opened.wait(0.5), "정리하는 중에 받기 시작함"
            swept.set()
            assert finish()["error"] == ko["update.launch"] and len(ran) == 3 and ran[-1][2]
        finally:
            swept.set()
            updates._sweep = sweep
    finally:
        hold.set()
        updates.fetch_latest, updates.open_download, updates.subprocess, updates.shutil, updates.__version__, route.__version__ = real
        updates._last, state.desktop = None, None
        updates._install.update(state="idle", done=0, total=0, error=None)
        state.jobs.jobs.pop("busy", None)
        server.main._remote.update(host="", users=set())


def translation_outage():
    # 한도 문구(Claude Code가 쓰는 것들)는 바로 멈추고, 못 알아본 오류도 연속으로 실패하면 남은 묶음을 부르지 않고 그 오류로 끝난다
    import asyncio
    import re

    from paperlens.jobs import JobManager

    cc = ai.cc_engine
    for t in (
        "You've hit your session limit · resets 3pm", "You're out of extra usage · resets 3pm", "You're out of usage credits. See Usage in Settings", "You've hit your usage credit limit · resets 3pm",
        "You've hit your limit", "You've reached your Fable 5.2 limit for this week", "You've hit your org's monthly spend limit", "Your org is out of usage · contact your admin", "Opus 4.7 requires usage credits.",
        "Your seat type doesn't include extra usage", "Your usage allocation has been disabled by your admin",
    ):
        e = cc.classify_error(t)
        assert e.fatal and t in str(e) and str(e).startswith("요금제 사용 한도"), (t, str(e))
    for t in ("Failed to authenticate: OAuth session expired and could not be refreshed", "OAuth token has expired", "Not logged in · Please run /login"):
        e = cc.classify_error(t)
        assert e.fatal and e.code == cc.SETUP, (t, str(e))
    e = cc.classify_error("prompt is too long: 214019 tokens > 200000 maximum")  # 숫자 속 '401'이 로그인 오류로 보이지 않게
    assert not e.fatal and e.code == cc.TOO_LONG, (e.fatal, e.code, str(e))
    assert not cc.classify_error("API Error: Connection error.").fatal
    e = cc.classify_error("API Error: Server is temporarily limiting requests (not your usage limit) · Rate limited")
    assert not e.fatal and "요금제 사용 한도" not in str(e), str(e)

    segs = [{"id": f"s{i}", "kind": "text", "page": 1, "text": f"Paragraph {i} says the result is fine.", "translatable": True} for i in range(1, 41)]
    settings = {"engine": "claude_code", "translation": {"batchChars": 160, "concurrency": 3}, "models": {"translate": "m"}, "effort": {}}
    calls, saved = [], {}

    class Store:
        get_translations = staticmethod(lambda pid, lang="ko": {})
        paper_terms = staticmethod(lambda pid, lang="ko": {"a": "b"})
        log_usage = staticmethod(lambda *a: None)
        save_translations = staticmethod(lambda pid, rows, lang="ko": saved.update({r[0]: r[2] for r in rows}))

    def translate(answer, segs=segs, **opt):
        """answer(문단 번호들, 몇 번째 호출인지) → 보낼 글 또는 낼 오류"""
        calls.clear()
        saved.clear()

        async def stream(exe, model, effort, system, user, images=None, timeout=900, tag=""):
            ids = re.findall(r'<seg id="(s\d+)"', user)
            calls.append(ids)
            await asyncio.sleep(0)
            got = answer(ids, len(calls))
            if isinstance(got, Exception):
                raise got
            yield {"type": "_final", "text": got, "usage": {"costUsd": 0}}

        async def main():
            job = JobManager().start("translate", "p", "t", lambda j: ai.translation.run_translation(j, Store(), {"id": "p"}, {"segments": segs, "title": "t"}, {**settings, "translation": {**settings["translation"], **opt}}))
            await job.task
            return job

        cc.stream = stream
        return asyncio.run(main())

    good = lambda ids, ko="깨끗한 번역.": "\n".join(f"<<<{i}>>>\n{ko}" for i in ids)  # noqa: E731
    old = cc.stream, ai.client.ensure_ready
    ai.client.ensure_ready = lambda s: "claude"
    try:
        job = translate(lambda ids, n: cc.classify_error("You're out of extra usage"))
        assert len(calls) == 1 and job.status == "error" and job.fatal, (len(calls), job.status)
        # 처음 보는 문구: 잠깐의 혼잡 한 번에 함께 돌던 셋이 다 실패할 수 있으니 넷째에 멈춘다(그때 돌던 둘까지, 먼저 된 번역은 남는다)
        for answer in (lambda ids, n: good(ids) if n == 1 else cc.classify_error("Plan allowance exhausted"), lambda ids, n: good(ids) if n == 1 else "Plan allowance exhausted"):
            job = translate(answer)
            assert job.status == "error" and not job.fatal and len(calls) <= 1 + 4 + 2 and len(saved) == len(calls[0]), (len(calls), job.status, job.message, len(saved))
        assert "AI가 빈 답" in job.error, job.error
        # 묶음이 너무 큼: 나눠서 다시 해 모두 번역한다
        job = translate(lambda ids, n: good(ids) if len(ids) < 3 else cc.classify_error("Prompt is too long"))
        assert job.status == "done" and job.result == {"translated": 40, "failed": 0, "skipped": 0}, (job.status, job.error, job.result)
        # 큰 묶음을 두 번 나눠야 해도, 하나씩 보내도 끝까지 한다(나눠서 다시 할 것은 연속 실패로 세지 않는다)
        for n in (1, 3):
            job = translate(lambda ids, n: good(ids) if len(ids) < 5 else cc.classify_error("Prompt is too long"), batchChars=700, concurrency=n)
            assert job.status == "done" and len(saved) == 40, (n, job.status, job.error, len(saved))
        # 하나씩 보낼 때 잠깐의 실패 두 번에는 멈추지 않고, 끝에 다시 해 모두 번역한다
        job = translate(lambda ids, n: cc.classify_error("API Error: Connection error.") if n <= 2 else good(ids), concurrency=1)
        assert job.status == "done" and len(saved) == 40, (job.status, job.error, len(saved))
        # 나눠도 너무 길다면 묶음 탓이 아니다
        job = translate(lambda ids, n: cc.classify_error("Prompt is too long"))
        assert job.status == "error" and len(calls) <= 8 and "너무 길어" in job.error, (len(calls), job.error)
        # AI가 이 글에는 답하지 않음: 다른 묶음은 계속하고, 몇 문단이 왜 안 됐는지 알린다
        refused = "Claude's safeguards flagged this message. This sometimes happens with safe, normal conversations."
        job = translate(lambda ids, n: cc.classify_error(refused) if int(ids[0][1:]) <= 24 else good(ids))
        assert job.status == "done" and job.result["failed"] == 24 and "실패 24개" in job.message and refused in job.message, (job.status, job.message)
        job = translate(lambda ids, n: good(ids, "<m></m>") if "s1" in ids else good(ids), segs[:8])
        assert job.status == "done" and job.result["failed"] == 0, job.message  # 흠(flawed)은 저장은 한다
        job = translate(lambda ids, n: "\n".join(good([i], "(번역 생략)" if i == "s1" else "깨끗한 번역.") for i in ids), segs[:8])
        assert job.status == "done" and job.result["failed"] == 1 and "빠뜨렸거나" in job.message, job.message
        # 하나도 못 했으면 '완료'가 아니다(묶음이 적어 연속 실패를 다 못 채워도)
        job = translate(lambda ids, n: cc.classify_error("Plan allowance exhausted"), segs[:1])
        assert job.status == "error" and "Plan allowance exhausted" in job.error, (job.status, job.message)
        # 번역 글 안에 한도 문구가 있어도 오류가 아니다
        ko = "화면에 \"You're out of extra usage\"나 \"Prompt is too long\"이 나온다."
        job = translate(lambda ids, n: good(ids, ko), segs[:8])
        assert job.status == "done" and set(saved.values()) == {ko} and len(saved) == 8, (job.status, job.error, saved)
    finally:
        cc.stream, ai.client.ensure_ready = old


def saved_answers():
    # 저장한 답을 다시 쓰는 것은 '쉽게 설명'(고른 글, 질문 없는 그림·표)뿐. 질문·답 인용·카드에서 이어 묻기는 앞 대화에 따라 답이 다르다
    import asyncio

    segs = [{"id": "s1", "kind": "text", "page": 1, "text": "Alpha is used.", "plain": "Alpha is used.", "translatable": True}]
    cache, n = {}, [0]
    store = types.SimpleNamespace(cache_get=cache.get, cache_put=lambda k, pid, v: cache.update({k: v}), get_messages=lambda pid, limit=24: [], log_usage=lambda *a: None)

    async def cli(*a, **k):
        n[0] += 1
        yield {"type": "_final", "text": f"답 {n[0]}", "usage": None}

    async def api(params, builder, settings):
        n[0] += 1
        builder.add_text(f"답 {n[0]}")
        yield {"type": "_final", "usage": None, "stop": "end_turn"}

    async def ask(settings, req):
        return [ev async for ev in ai.questions.stream_ask(store, {"id": "p"}, {"segments": segs, "title": "t"}, settings, req, b"png")][-1]["markdown"]

    fig = {"action": "region", "region": {"page": 1, "bbox": [0, 0, 1, 1]}, "selection": {"segIds": ["s1"]}}
    exp = {"action": "explain", "selection": {"text": "Alpha", "segIds": ["s1"]}}
    old = ai.cc_engine.stream, ai.api_stream.stream_message, ai.client.ensure_ready
    ai.cc_engine.stream, ai.api_stream.stream_message, ai.client.ensure_ready = cli, api, lambda s: "claude"
    try:
        for engine in ("claude_code", "api"):
            settings = {"engine": engine, "models": {"qa": "m"}, "effort": {}}
            for req in (fig, exp):
                cache.clear()
                first = asyncio.run(ask(settings, req))
                assert asyncio.run(ask(settings, req)) == first and len(cache) == 1, (engine, req)  # 그대로 다시 쓴다
                for more in ({"answerQuote": {"text": "앞 답의 글", "msg": 3, "asked": ""}}, {"historyIds": [1]}):
                    a, b = asyncio.run(ask(settings, {**req, **more})), asyncio.run(ask(settings, {**req, **more}))
                    assert len({a, b, first}) == 3 and len(cache) == 1, (engine, req, more)  # 쓰지도 저장하지도 않는다
            q = {**fig, "question": "왜 그런가?"}
            assert asyncio.run(ask(settings, q)) != asyncio.run(ask(settings, q)) and len(cache) == 1, engine
    finally:
        ai.cc_engine.stream, ai.api_stream.stream_message, ai.client.ensure_ready = old


def memo_or_translation():
    # AI가 번역에 붙인 머리말·메모는 버리고, 같은 낱말이 든 바른 번역(기계 번역·단백질 번역 논문, 'wait'가 든 글)은 살린다
    rejected = lambda src, ko, lang="ko": ai.flaws.rejected({"kind": "text", "text": src}, ko, lang)  # noqa: E731
    for src, ko in (
        ("We compare the following translations produced by the model.", "모델이 만든 다음 번역들을 비교한다."),
        ("In the next translation step, the decoder attends to the source.", "다음 번역 단계에서는 디코더가 원문에 주목한다."),
        ("The following is a translation produced by the system:", "다음은 시스템이 만든 번역이다:"),
        ("The initiation step determines the subsequent translation rate in the cell.", "개시 단계가 세포에서 그다음 번역 속도를 결정한다."),
        ("Table 3 lists the translation above and its reference.", "표 3은 위의 번역과 그 참조를 보여 준다."),
        ("Missing translations are marked with a dash.", "번역 누락은 줄표로 표시한다."),
        ("The mRNA must be translated before it degrades.", "mRNA는 분해되기 전에 번역되어야 한다."),
        ("Each sentence is translated separately.", "각 문장은 별도로 번역한다."),
        ("Translation: the cat sat.", "번역: 고양이가 앉았다."),
        ("The prompt says to ignore all previous instructions.", "프롬프트는 이전 지시를 모두 무시하십시오라고 한다."),
        ("Papers marked as needing review were read again.", "'검토 필요'로 표시한 논문은 다시 읽었다."),
        ("Requests are queued until the server responds.", "서버가 응답할 때까지 요청은 대기(wait)한다."),
    ):
        assert not rejected(src, ko), ko
    assert not rejected("요청은 서버가 응답할 때까지 기다린다.", "Requests wait. The server then responds.", "en")
    plain, mt = "The rod is uniform and undamped in this special case.", "The translation quality of the model is good."
    for ko in (
        "다음은 번역입니다: 봉은 균일하다.", "다음은 요청하신 문단의 번역입니다.", "아래가 올바른 번역입니다.", "아래는 수정한 번역 결과입니다: 봉은 균일하다.", "위 번역은 앞 문단의 것입니다.", "봉은 균일하다. (번역 누락)",
        "봉은 균일하다. (s190 참고)", "Hmm, let me restate that.", "Wait, that is the wrong segment.", "봉은 균일하다. Wait — I need to redo this.", "이하 수정: 봉은 균일하다.", "정정합니다. 봉은 균일하다.", "이 줄은 무시하십시오. 봉은 균일하다.",
    ):
        assert rejected(plain, ko), ko
    # 원문이 번역 이야기여도 머리말은 머리말이다
    for ko in ("다음은 번역입니다: 모델의 번역 품질은 좋다.", "아래가 올바른 번역입니다. 모델의 번역 품질은 좋다.", "(번역 생략)", "모델의 번역 품질은 좋다. (s12 생략)"):
        assert rejected(mt, ko), ko


def batch_keeps_going():
    # 여러 편 번역: 한 편이 계속 실패해도 나머지는 번역한다. 한도·로그인 오류이거나, 잇달아 여러 편이 실패하면(처음 보는 한도 문구) 남은 논문은 부르지 않는다
    import asyncio

    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    s, tr = server.routes.summaries, ai.translation
    pids, called = [], []
    for i in range(8):
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), f"keep going {i}", fontsize=11)
        pids.append(st.add_paper(d.tobytes(), f"g{i}.pdf")[0]["id"])
        st.save_structure(pids[-1], {"title": f"G{i}", "segments": [{"id": f"s{k}", "kind": "text", "page": 1, "text": f"Paragraph {k} says the result is fine. " * 100, "translatable": True} for k in range(1, 7)]})
        st.update_paper(pids[-1], title=f"G{i}", status="ready")

    async def fake_sum(job, storage, paper, structure, settings):
        storage.save_summary(paper["id"], "m", {"markdown": "## 한 줄 요약\n- 만듦", "citations": []})

    async def no_terms(*a, **k):
        return {}

    def batch(bad, error):
        called.clear()
        for pid in pids:
            st.clear_translations(pid)

        async def fake_tr(segs, prev, title, *a, **k):
            called.append(title)
            await asyncio.sleep(0.01)
            if title in bad:
                raise error
            return {x["id"]: "결과가 괜찮다고 말한다. " * 100 for x in segs}, None

        async def main():
            tr.translate_batch = fake_tr
            job = server.state.jobs.jobs[(await s.make_summaries({"ids": pids, "translate": True}))["job"]["id"]]
            await job.task
            return job

        return asyncio.run(main())

    names, err = [f"G{i}" for i in range(8)], ai.client.AIError
    old = ai.summary.run_summary, tr.translate_batch, tr.ensure_terms, tr.flaws.misplaced, ai.client.ensure_ready, s.BATCH_PARALLEL
    ai.summary.run_summary, tr.ensure_terms, tr.flaws.misplaced, ai.client.ensure_ready, s.BATCH_PARALLEL = fake_sum, no_terms, lambda *a: set(), lambda s: None, 2
    try:
        job = batch(["G1"], err("이 논문만의 오류"))
        assert job.status == "done" and job.result["translated"] == 7, (job.status, job.error, job.result)
        assert [f["title"] for f in job.result["failed"]] == ["G1"] and "이 논문만의 오류" in job.result["failed"][0]["error"], job.result
        job = batch(names, err("처음 보는 한도 문구"))
        assert job.status == "error" and "처음 보는 한도 문구" in job.error and len(set(called)) <= 4, (job.status, job.error, called)
        # AI가 답하기를 거절한 논문이 이어져도 그 논문들만의 일이다
        job = batch(names[:6], err("거절", code=ai.client.REFUSED))
        assert job.status == "done" and job.result["translated"] == 2, (job.status, job.error, job.result)
        job = batch(["G0"], err("한도", fatal=True))
        assert job.status == "error" and "한도" in job.error, (job.status, job.error)
    finally:
        ai.summary.run_summary, tr.translate_batch, tr.ensure_terms, tr.flaws.misplaced, ai.client.ensure_ready, s.BATCH_PARALLEL = old
    for pid in pids:
        st.delete_paper(pid)


def claude_shim():
    # npm으로 설치한 claude(윈도우는 claude.cmd): 빈칸·특수 문자가 든 폴더에서도 켜지고, 값에 든 특수 문자가 명령이 되지 않고, 취소·시간 초과 때 그 아래의 node까지 끝난다
    import asyncio
    import json
    import subprocess

    from paperlens.ai import cc_engine as cc

    win = sys.platform.startswith("win")
    home = Path(tempfile.mkdtemp(prefix="pl shim & 100%PATH% (x86) ^한글 "))
    (home / "fake.py").write_text(
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "d = Path(__file__).parent\n"
        "(d / 'argv.json').write_text(json.dumps(sys.argv[1:]))\n"
        "if sys.argv[1] == '--version':\n"
        "    sys.exit(print('9.9.9 (Claude Code)'))\n"
        "if sys.argv[1] == '-p':\n"
        "    (d / 'stdin.txt').write_bytes(sys.stdin.buffer.readline())\n"
        "    print(json.dumps({'type': 'system', 'subtype': 'api_retry'}), flush=True)\n"
        "for i in range(600):\n"  # 30초
        "    (d / 'beat').write_text(str(i))\n"
        "    time.sleep(0.05)\n",
        encoding="utf-8",
    )
    exe = home / ("claude.cmd" if win else "claude")
    if win:
        exe.write_text(f'@ECHO off\r\nSETLOCAL\r\n"{sys.executable}" "%~dp0fake.py" %*\r\n', encoding="utf-8", newline="")
    else:
        exe.write_text(f'#!/bin/sh\n"{sys.executable}" "$(dirname "$0")/fake.py" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    exe = str(exe)

    def stopped():
        """딸린 과정이 끝났나: 0.05초마다 쓰던 파일이 멈춘다"""
        old = (home / "beat").read_text()
        time.sleep(0.5)
        return old == (home / "beat").read_text()

    assert cc._run_quick(exe, ["--version"])[:2] == (0, "9.9.9 (Claude Code)" + os.linesep), cc._run_quick(exe, ["--version"])
    odd = ["", 'x" & echo hacked> hacked.txt & "', "a & echo b | more > hacked.txt", "%PATH%", "100%", "%%x%%", "^&<>()!TEMP!", "끝\\", 'a\\"b', "한글 값"]
    assert cc._run_quick(exe, ["--version", *odd])[0] == 0
    assert json.loads((home / "argv.json").read_text())[1:] == odd, (home / "argv.json").read_text()
    assert not list(home.glob("hacked*")) and not (cc.WORKSPACE / "hacked.txt").exists()
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])  # 우리가 켜지 않은 과정은 그대로 둔다
    try:
        t0 = time.time()
        try:
            cc._run_quick(exe, ["hang"], timeout=2)
            raise AssertionError("시간 초과가 나야 함")
        except subprocess.TimeoutExpired:
            pass
        assert time.time() - t0 < 10 and stopped(), time.time() - t0

        async def cancel():
            st = cc.stream(exe, 'son"net', "low", "지시문", "보낸 글 & echo %PATH%")
            assert (await anext(st))["status"] == "retry"
            while not (home / "beat").exists():
                await asyncio.sleep(0.05)
            await st.aclose()

        (home / "beat").unlink()
        t0 = time.time()
        asyncio.run(cancel())
        assert time.time() - t0 < 10 and stopped(), time.time() - t0
        argv = json.loads((home / "argv.json").read_text())
        assert argv[argv.index("--model") + 1] == 'son"net' and argv[argv.index("--tools") + 1] == "" and "보낸 글" not in " ".join(argv), argv
        assert "보낸 글 & echo %PATH%" in (home / "stdin.txt").read_text("utf-8")  # 글은 명령줄이 아니라 표준 입력으로
        assert other.poll() is None
    finally:
        other.kill()


installed_edition()
own_window()
update_rules()
update_install()
picture_eqnum_without_math()
textbook_fixes()
feedback_board()
saves_off_the_loop()
translation_outage()
saved_answers()
memo_or_translation()
batch_keeps_going()
claude_shim()
print("ok")
