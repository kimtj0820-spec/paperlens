"""스스로 점검: 웹 체험판 모드(PAPERLENS_MODE=demo). 방문자 나누기, 허용 목록, 한도, 청소.

실행: .venv\\Scripts\\python.exe tests\\test_demo.py   (임시 data, AI는 부르지 않는다: 분석·번역·요약·질문을 가짜로 바꾼다)
"""

import asyncio
import json
import os
import re
import sys
import tempfile
import time
import types
from pathlib import Path

os.environ["PAPERLENS_DATA_DIR"] = tempfile.mkdtemp(prefix="paperlens-demo-test-")
os.environ["PAPERLENS_MODE"] = "demo"
os.environ["PAPERLENS_PUBLIC_HOSTS"] = "demo.example"
os.environ["GEMINI_API_KEY"] = "gm-test-not-real"
os.environ["PAPERLENS_DEMO_FEEDBACK"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx2  # noqa: E402
import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from paperlens import config  # noqa: E402

# 화면 파일은 가짜로: 저장소의 paperlens/static은 설치판 빌드이거나 없을 수 있다(server가 불러올 때 이 폴더를 본다)
ROOT = Path(__file__).resolve().parents[1]
PUBLIC = dict(re.findall(r"path: '([^']+)'.*?file: '([^']+)'", (ROOT / "frontend/src/welcome/publicPages.ts").read_text(encoding="utf-8")))
config.STATIC_DIR = Path(tempfile.mkdtemp(prefix="paperlens-demo-static-"))
for _path, _file in PUBLIC.items():
    (config.STATIC_DIR / _file).write_text(f"<!doctype html><title>{_path}</title>", encoding="utf-8")
for _file in ("ads.txt", "robots.txt", "sitemap.xml"):
    (config.STATIC_DIR / _file).write_bytes((ROOT / "frontend/public" / _file).read_bytes())

from paperlens import ai, demo, feedback_hub, i18n, langs, server  # noqa: E402

A, B = "a" * 32, "b" * 32


def pdf(pages=1, text="demo paper"):
    d = pymupdf.open()
    for i in range(pages):
        d.new_page().insert_text((50, 50), f"{text} {i}")
    return d.tobytes()


def fake_analysis(pid, force=False, latest=False):
    server.state.storage.save_structure(pid, {"segments": [], "pageCount": 1, "version": 1})
    server.state.storage.update_paper(pid, status="ready", error=None, pages=1)
    return types.SimpleNamespace(to_dict=lambda: {})


async def fake_job(job, *a, **k):
    return {}


async def fake_ask(*a, **k):
    yield {"type": "_final", "markdown": "답", "usage": None}


server.analyze_jobs.start_analysis = fake_analysis
real_run_summary = ai.summary.run_summary
ai.translation.run_translation = ai.summary.run_summary = fake_job
ai.questions.stream_ask = fake_ask
real_ensure_ready = ai.client.ensure_ready
ai.client.ensure_ready = lambda s: None
config.DEMO_IP_HEADER = "x-test-ip"


def who(c, vid, ip="1.1.1.1"):
    c.cookies.clear()
    c.cookies.set("pl_vid", vid, domain="demo.example")
    c.headers["x-test-ip"] = ip


def upload(c, data=None):
    return c.post("/api/papers", files={"file": ("p.pdf", data or pdf(), "application/pdf")})


def limit(r, kind):
    assert r.status_code == 429 and r.json()["kind"] == kind, (r.status_code, r.text)


def guard(c):
    assert c.get("/api/health", headers={"host": "evil.example"}).status_code == 403
    c.cookies.clear()
    r = c.get("/api/health")
    assert r.status_code == 200 and "pl_vid=" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"], r.headers
    assert "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js" in r.headers["content-security-policy"]
    who(c, A)
    for m, path in [("DELETE", "/api/data"), ("PUT", "/api/settings"), ("POST", "/api/papers/import-url"), ("GET", "/api/chats"), ("POST", "/api/folders"), ("PUT", "/api/feedback/config"), ("GET", "/api/feedback/context"), ("GET", "/api/update"), ("GET", "/api/update?refresh=true"), ("GET", "/api/update/install"), ("POST", "/api/update/install")]:
        r = c.request(m, path, json={})
        assert r.status_code == 403 and r.json()["code"] == "demo_locked", (m, path, r.status_code)
    assert c.post("/api/papers", headers={"origin": ""}, files={"file": ("p.pdf", pdf())}).status_code == 403  # Origin 없음
    q = {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.5}
    assert c.get("/api/papers/sample/crop", params=q).status_code in (200, 404)  # 샘플 논문의 그림 자르기는 열어 둔다(화면 파일이 없으면 404)
    assert c.get("/api/papers/sample/pdf").json()["code"] == "demo_locked"
    s = c.get("/api/settings").json()
    assert s["dataDir"] == "" and s["settings"]["engine"] == "gemini" and set(s["settings"]["models"].values()) == {config.GEMINI_MODEL}, s
    assert s["engineStatus"] == {"engine": "gemini", "ready": True}, s["engineStatus"]


def gemini_path():
    """체험판 AI는 Gemini API로(구독 길과 같은 글 모양): 보내는 꼴, SSE 읽기, 단가표로 센 비용, 키 오류"""
    sent = []
    sse = [
        {"candidates": [{"content": {"parts": [{"text": "<<<s1>>>\n안녕"}]}}]},
        {
            "candidates": [{"content": {"parts": [{"text": "하세요"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 400, "candidatesTokenCount": 100, "thoughtsTokenCount": 50},
        },
    ]
    reply = [200, "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in sse)]

    def handler(req):
        sent.append((str(req.url), req.headers.get("x-goog-api-key"), json.loads(req.content)))
        return httpx2.Response(reply[0], text=reply[1])

    gm = ai.gemini
    gm._client = lambda t: httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    s = config.load_settings()
    seg = {"id": "s1", "kind": "text", "text": "Hello"}
    out, u = asyncio.run(ai.translation.translate_batch([seg], "", "T", ai.translation.translate_system(s), s))
    assert out == {"s1": "안녕하세요"}, out
    url, key, body = sent[-1]
    assert f"/models/{config.GEMINI_MODEL}:streamGenerateContent" in url and key == "gm-test-not-real", url
    assert "<<<s12>>>" in body["systemInstruction"]["parts"][0]["text"] and body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "LOW"}, body
    p = config.GEMINI_PRICES[config.GEMINI_MODEL]
    assert (u["input"], u["cacheRead"], u["output"]) == (600, 400, 150), u
    assert abs(u["costUsd"] - (600 * p["input"] + 400 * p["cacheRead"] + 150 * p["output"]) / 1e6) < 1e-6, u
    assert gm.price("gemini-9-unknown") == max(config.GEMINI_PRICES.values(), key=lambda q: q["output"])  # 모르는 모델은 비싼 쪽으로
    # 한 문단이 끝날 때마다 on_seg로 알린다(마지막 문단은 답이 끝나야 안다)
    good = reply[1]
    two = [{"candidates": [{"content": {"parts": [{"text": t}]}}]} for t in ("<<<s1>>>\n안녕", "\n<<<s", "2>>>\n둘째")]
    reply[1] = "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in two)
    live = []

    async def on_seg(*a):
        live.append(a)

    out, _ = asyncio.run(ai.translation.translate_batch([seg, dict(seg, id="s2")], "", "T", "", s, on_seg=on_seg))
    assert live == [("s1", "안녕")] and out == {"s1": "안녕", "s2": "둘째"}, (live, out)
    # 분당 한도(429)는 구글이 알려 준 시간만큼 기다렸다가 다시, 하루 한도는 바로 멈춘다
    quota = lambda per: json.dumps({"error": {"code": 429, "message": "quota", "details": [{"quotaId": f"GenerateRequestsPer{per}PerProject"}, {"retryDelay": "0.2s"}]}})  # noqa: E731
    answers = [httpx2.Response(429, text=quota("Minute")), httpx2.Response(429, text=quota("Minute")), httpx2.Response(200, text=good)]
    gm._client = lambda t: httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: answers.pop(0)))
    out, _ = asyncio.run(ai.translation.translate_batch([seg], "", "T", "", s))
    assert out == {"s1": "안녕하세요"} and not answers, (out, answers)
    answers[:] = [httpx2.Response(429, text=quota("Day"))]
    try:
        asyncio.run(ai.translation.translate_batch([seg], "", "T", "", s))
        raise AssertionError("하루 한도인데 통과")
    except ai.client.AIError as e:
        assert e.fatal and str(e) == i18n.msg("ai.demo.quota_day"), e
    gm._client = lambda t: httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    reply[:] = [400, json.dumps({"error": {"code": 400, "message": "API key not valid."}})]
    for call in (lambda: asyncio.run(ai.translation.translate_batch([seg], "", "T", "", s)), lambda: (os.environ.pop("GEMINI_API_KEY"), real_ensure_ready(s))):
        try:
            call()
            raise AssertionError("키 오류인데 통과")
        except ai.client.AIError as e:
            assert e.fatal and str(e) == i18n.msg("ai.demo.unavailable"), e
    os.environ["GEMINI_API_KEY"] = "gm-test-not-real"


def visitors(c):
    who(c, A)
    ra = upload(c)
    assert ra.status_code == 200, ra.text
    pa = ra.json()["paper"]["id"]
    limit(upload(c, pdf(text="second")), "upload")
    who(c, B)
    pb = upload(c).json()["paper"]["id"]
    assert pa != pb  # 같은 PDF라도 방문자마다 다른 논문
    assert [p["id"] for p in c.get("/api/papers").json()["papers"]] == [pb]
    for m, path in [("GET", f"/api/papers/{pa}"), ("GET", f"/api/papers/{pa}/pdf"), ("GET", f"/api/papers/{pa}/translations"), ("DELETE", f"/api/papers/{pa}")]:
        assert c.request(m, path).status_code == 404, (m, path)
    who(c, A)
    assert c.get(f"/api/papers/{pa}/pdf").status_code == 200
    # 지우면 다시 올릴 수 있다(AI 한도는 그대로)
    assert c.delete(f"/api/papers/{pb}").status_code == 404
    who(c, B)
    assert c.delete(f"/api/papers/{pb}").status_code == 200
    assert upload(c, pdf(31)).status_code == 413  # 31쪽은 한도에 세지 않고 거절
    assert upload(c).status_code == 200
    return pa


def replacing(c):
    """'논문 교체'(replace): 새 파일을 받아들인 뒤에만 옛 논문을 지운다. 남의 논문은 지우지 못하고, 한도도 그대로 센다"""
    st = server.state.storage
    swap = lambda pid, data: c.post("/api/papers", files={"file": ("p.pdf", data, "application/pdf")}, data={"replace": pid})  # noqa: E731
    mine = lambda: [p["id"] for p in c.get("/api/papers").json()["papers"]]  # noqa: E731
    who(c, "7" * 32, "9.9.8.9")
    other = upload(c).json()["paper"]["id"]
    who(c, "6" * 32, "9.9.8.8")
    first = pdf()  # 만들 때마다 바이트가 다르다
    old = upload(c, first).json()["paper"]["id"]
    st.save_translations(old, [("s1", "h", "번역", "m", "")])
    locked = pymupdf.open(stream=pdf()).tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    for bad, code in ((b"not a pdf", 400), (locked, 400), (pdf(31), 413), (b"%PDF" + b"0" * (config.DEMO_MAX_MB * 2**20), 413)):
        r = swap(old, bad)
        assert r.status_code == code and mine() == [old] and st.get_translations(old), (r.status_code, r.text, mine())
    for pid in (other, "0" * 20, "../x"):  # 남의 논문이든 없는 논문이든 똑같이 보통 올리기로 본다(한도에 걸린다)
        limit(swap(pid, pdf(text="new")), "upload")
    assert st.get_paper(other) and mine() == [old]
    r = swap(old, first)  # 같은 파일이면 번호가 같다: 지우지 않고 그대로
    assert r.status_code == 200 and not r.json()["created"] and mine() == [old] and st.get_translations(old), r.text
    r = swap(old, pdf(text="new"))
    new = r.json()["paper"]["id"]
    assert r.json()["created"] and mine() == [new] and not st.get_translations(old) and not st.paper_dir(old).exists(), (r.text, mine())
    assert c.get("/api/demo").json()["used"]["upload"] == 1
    limit(swap(new, pdf(text="third")), "ip")  # 바꾸기도 올리기 한 번으로 센다(한 IP에서 하루 3번)
    assert mine() == [new]


def ai_limits(c, pa):
    who(c, A)
    assert c.post(f"/api/papers/{pa}/translate", json={}).status_code == 200
    time.sleep(0.3)  # 가짜 번역 작업이 끝나게
    limit(c.post(f"/api/papers/{pa}/translate", json={}), "translate")
    assert c.post(f"/api/papers/{pa}/summary", json={}).status_code == 200
    time.sleep(0.3)
    limit(c.post(f"/api/papers/{pa}/summary", json={"force": True}), "summary")
    for _ in range(5):
        r = c.post(f"/api/papers/{pa}/ask", json={"action": "ask", "question": "q"})
        assert r.status_code == 200 and '"done"' in r.text, r.text
    limit(c.post(f"/api/papers/{pa}/ask", json={"action": "ask", "question": "q"}), "ask")
    st = c.get("/api/demo").json()
    assert st["demo"] and st["used"] == {"upload": 1, "translate": 1, "summary": 1, "ask": 5} and st["aiOpen"], st


def refunds(c):
    """AI 오류로 실패한 번역·요약·질문은 횟수를 돌려준다(일부 문단만 실패한 번역도). 성공하면 센다"""
    who(c, "f" * 32, "6.6.6.6")
    pf = upload(c).json()["paper"]["id"]
    used = lambda k: c.get("/api/demo").json()["used"][k]  # noqa: E731

    async def broken(*a, **k):
        raise ai.client.AIError("API 오류")

    async def partial(*a, **k):
        return {"translated": 3, "failed": 2}

    async def broken_ask(*a, **k):
        raise ai.client.AIError("API 오류")
        yield

    for fake, left in ((broken, 0), (partial, 0), (fake_job, 1)):
        ai.translation.run_translation = fake
        assert c.post(f"/api/papers/{pf}/translate", json={}).status_code == 200
        time.sleep(0.3)
        assert used("translate") == left, (fake.__name__, used("translate"))
    # 하다 만 번역을 잇는 것은 한도를 다 썼어도 되고 세지 않는다. 처음부터 다시(force)는 센다
    limit(c.post(f"/api/papers/{pf}/translate", json={}), "translate")
    server.state.storage.save_translations(pf, [("s1", "h", "번역", "m", "")])
    assert c.post(f"/api/papers/{pf}/translate", json={}).status_code == 200 and used("translate") == 1
    time.sleep(0.3)
    limit(c.post(f"/api/papers/{pf}/translate", json={"force": True}), "translate")
    ai.summary.run_summary = broken
    assert c.post(f"/api/papers/{pf}/summary", json={}).status_code == 200
    time.sleep(0.3)
    assert used("summary") == 0
    ai.questions.stream_ask = broken_ask
    r = c.post(f"/api/papers/{pf}/ask", json={"action": "ask", "question": "q"})
    assert r.status_code == 200 and "API 오류" in r.text and used("ask") == 0
    # AI가 빈 답을 준 것도 실패다: 저장하지 않고 횟수를 돌려준다
    async def empty(*a, **k):
        yield {"type": "_final", "text": "", "markdown": "", "usage": None, "stop": "STOP"}

    real, ai.gemini.stream = ai.gemini.stream, empty
    ai.summary.run_summary, ai.questions.stream_ask = real_run_summary, empty
    server.state.storage.save_structure(pf, {**server.state.storage.load_structure(pf), "segments": [{"id": "s1", "kind": "text", "page": 1, "text": "Hi", "plain": "Hi", "translatable": True, "blocks": []}]})
    j = c.post(f"/api/papers/{pf}/summary", json={}).json()["job"]
    time.sleep(0.3)
    assert server.state.jobs.jobs[j["id"]].error == i18n.msg("ai.empty") and used("summary") == 0 and not server.state.storage.get_summary(pf, "ko")
    r = c.post(f"/api/papers/{pf}/ask", json={"action": "ask", "question": "q"})
    assert i18n.msg("ai.empty") in r.text and used("ask") == 0, r.text
    ai.gemini.stream = real
    ai.translation.run_translation = ai.summary.run_summary = fake_job
    ai.questions.stream_ask = fake_ask


def languages(c):
    """언어는 요청마다 화면이 보낸 것으로(설정 하나를 모두가 쓰므로). 시작한 작업·진행 문구도 그 언어, 다른 방문자에게는 영향이 없다"""
    # 스레드에서 하는 연결 확인의 오류도 그 요청의 언어로
    async def no_key():
        config.REQ_LANG.set({"uiLanguage": "en", "outputLanguage": "en"})
        await ai.translation._cc_translate_batch([], "", "T", "", config.load_settings())

    fake, key, ai.client.ensure_ready = ai.client.ensure_ready, os.environ.pop("GEMINI_API_KEY"), real_ensure_ready
    try:
        asyncio.run(no_key())
        raise AssertionError("키가 없는데 통과")
    except ai.client.AIError as e:
        assert str(e) == i18n.MESSAGES["en"]["ai.demo.unavailable"], e
    finally:
        ai.client.ensure_ready, os.environ["GEMINI_API_KEY"] = fake, key
    en, ko_out = {"x-pl-lang": "en", "x-pl-out": "auto"}, {"x-pl-lang": "en", "x-pl-out": "ko"}

    async def job(job, storage, paper, structure, settings, **k):
        await asyncio.sleep(0.2)  # 요청이 끝난 뒤에도 시작한 언어
        job.progress(1, 1, i18n.msg("translate.title"))
        lang = langs.output_lang(settings)
        storage.save_summary(paper["id"], "m", {"markdown": f"{lang}|{langs.output_lang(config.load_settings())}"}, lang)
        return {}

    ai.summary.run_summary = job
    who(c, "1" * 32, "7.7.7.7")
    p1 = upload(c).json()["paper"]["id"]
    who(c, "2" * 32, "7.7.7.8")
    p2 = upload(c).json()["paper"]["id"]
    got = lambda p, h=None: c.get(f"/api/papers/{p}/summary", headers=h or {}).json()  # noqa: E731
    paper = lambda p, h=None: c.get(f"/api/papers/{p}", headers=h or {}).json()  # noqa: E731
    title = lambda r: r.json()["job"]["title"]  # noqa: E731
    # 둘이 함께 돌아도 저마다의 언어로 끝난다
    who(c, "1" * 32, "7.7.7.7")
    assert title(c.post(f"/api/papers/{p1}/summary", json={}, headers=en)) == i18n.MESSAGES["en"]["summary.title"]
    who(c, "2" * 32, "7.7.7.8")
    assert title(c.post(f"/api/papers/{p2}/summary", json={})) == i18n.MESSAGES["ko"]["summary.title"]
    time.sleep(0.5)
    assert got(p2)["lang"] == "ko" and got(p2)["summary"]["markdown"] == "ko|ko" and got(p2, en)["summary"] is None
    who(c, "1" * 32, "7.7.7.7")
    assert got(p1, en)["lang"] == "en" and got(p1, en)["summary"]["markdown"] == "en|en"
    assert paper(p1, en)["jobs"][0]["message"] == i18n.MESSAGES["en"]["translate.title"], paper(p1, en)["jobs"]
    # 결과 언어를 바꾸면 그 언어의 결과(아직 없음)를, 되돌리면 지난 결과를 준다. 횟수는 언어와 상관없이 센다
    assert got(p1, ko_out)["lang"] == "ko" and got(p1, ko_out)["summary"] is None
    limit(c.post(f"/api/papers/{p1}/summary", json={}, headers=ko_out), "summary")
    assert got(p1, en)["summary"]["markdown"] == "en|en"
    # 원문(영어)이 출력 언어와 같으면 번역을 숨기고, 한국어로 고르면 다시 보인다
    assert paper(p1, en)["paper"]["translatable"] is False and paper(p1, ko_out)["paper"]["translatable"] is True and paper(p1)["paper"]["translatable"] is True
    s = c.get("/api/settings", headers=ko_out).json()
    assert (s["settings"]["uiLanguage"], s["settings"]["outputLanguage"], s["outputLang"]) == ("en", "ko", "ko"), s
    # 오류 글은 화면 언어로. 모르는 값은 없는 것과 같다
    bad = {"x-pl-lang": "xx", "x-pl-out": "../en"}
    for h, lang in ((ko_out, "en"), ({}, "ko"), (bad, "ko")):
        assert c.get("/api/chats", headers=h).json()["error"] == i18n.MESSAGES[lang]["demo.locked"], h
        assert c.get(f"/api/papers/{p2}", headers=h).json()["error"] == i18n.MESSAGES[lang]["paper.not_found"], h
    assert got(p1, bad)["lang"] == "ko"
    # 체험판이 아니면 보지 않는다
    config.DEMO = False
    try:
        s = c.get("/api/settings", headers={"host": f"127.0.0.1:{config.PORT}", **en}).json()
        assert (s["settings"]["uiLanguage"], s["outputLang"]) == ("", "ko"), s["settings"]
    finally:
        config.DEMO = True
    ai.summary.run_summary = fake_job


def budget(c):
    who(c, "c" * 32, "2.2.2.2")
    pc = upload(c).json()["paper"]["id"]
    server.state.storage.log_usage("gone", "translate", "m", {}, 1.0)  # 지운 논문의 사용량도 센다
    limit(c.post(f"/api/papers/{pc}/translate", json={}), "budget")
    limit(c.post(f"/api/papers/{pc}/ask", json={"action": "ask", "question": "q"}), "budget")
    assert c.get("/api/demo").json()["aiOpen"] is False
    server.state.storage.x("DELETE FROM usage_log")
    assert c.post(f"/api/papers/{pc}/ask", json={"action": "ask", "question": "q"}).status_code == 200


def ip_limit(c):
    for i in range(3):
        who(c, f"{i:032x}", "3.3.3.3")
        assert upload(c).status_code == 200
    who(c, "d" * 32, "3.3.3.3")
    limit(upload(c), "ip")
    # Cloudflare 뒤: 같은 서버(172.70.1.2)를 거쳐도 방문자의 IP마다 따로 센다. 쿠키를 바꿔도 IP 하나는 3번까지
    ids = (f"{i:032x}" for i in range(0x40, 0x60))

    def via(ip, cf):
        who(c, next(ids), ip)
        return c.post("/api/papers", files={"file": ("p.pdf", pdf(), "application/pdf")}, headers={"cf-connecting-ip": cf})

    got = [via("172.70.1.2", cf).status_code for cf in ["5.5.5.1"] * 3 + ["5.5.5.2"] * 3]
    assert got == [200] * 6, got
    limit(via("172.70.1.2", "5.5.5.1"), "ip")
    limit(via("172.71.9.9", "5.5.5.1"), "ip")  # 다른 Cloudflare 서버를 거쳐도 같은 사람
    # fly.dev로 곧장 오면 cf-connecting-ip를 꾸며도 접속한 주소로 센다
    assert [via("5.5.6.1", f"5.5.7.{i}").status_code for i in range(3)] == [200] * 3
    limit(via("5.5.6.1", "5.5.7.9"), "ip")
    ips = {r["ip"] for r in server.state.storage.q("SELECT DISTINCT ip FROM demo_events")}
    assert ips and all(re.fullmatch(r"[0-9a-f]{24}", x) for x in ips), ips  # IP는 해시로만 남는다


def rate(c):
    config.DEMO_RPM = 1
    demo._rate.update(min=0, n={})
    who(c, A, "4.4.4.4")
    assert c.get("/api/health").status_code == 200
    limit(c.get("/api/health"), "rate")
    config.DEMO_RPM = 600


def public_pages(c):
    """초대 코드 없이 누구나 공개 화면·안내 페이지·SEO 파일·API에 접근할 수 있다"""
    c.cookies.clear()
    # 서버의 주소 목록·화면의 페이지 목록(publicPages.ts)·sitemap.xml이 같다
    assert len(PUBLIC) == 9 and {"/": "index.html", **server.main.PAGES} == PUBLIC, PUBLIC
    assert re.findall(r"<loc>https://paperlens-ai\.com([^<]+)</loc>", (config.STATIC_DIR / "sitemap.xml").read_text()) == list(PUBLIC)
    # 공개 페이지·정적 SEO 파일은 쿠키·noindex 없이 열린다
    for path in (*PUBLIC, "/ads.txt", "/robots.txt", "/sitemap.xml"):
        for r in (c.get(path), c.head(path)):
            assert r.status_code == 200, (path, r.status_code)
            assert "x-robots-tag" not in r.headers and "set-cookie" not in r.headers, (path, r.headers)
    for path in PUBLIC:
        r = c.get(path)
        assert f"<title>{path}</title>" in r.text and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-cache", path
        if path != "/":  # 끝에 /가 붙은 주소는 없는 주소로 옮긴다
            for r in (c.get(path + "/?a=1", follow_redirects=False), c.head(path + "/?a=1", follow_redirects=False)):
                assert r.status_code == 301 and r.headers["location"] == path + "?a=1", (path, r.status_code, r.headers)
    for path in ("/privacy/x", "/contact", "/en/about", "/en/privacy", "/features/x"):
        assert c.get(path).status_code == 404, path
    for path in ("/", "/ads.txt", "/robots.txt", "/sitemap.xml"):
        assert c.get(path, headers={"host": "evil.example"}).status_code == 403, path
    # API도 초대 없이 바로 열리고, pl_vid 쿠키와 X-Robots-Tag: noindex가 붙는다
    c.cookies.clear()
    r = c.get("/api/health")
    assert r.status_code == 200 and "pl_vid=" in r.headers["set-cookie"] and "pl_inv=" not in r.headers["set-cookie"], r.headers
    assert r.headers.get("x-robots-tag") == "noindex", r.headers
    assert c.get("/api/demo").status_code == 200
    assert c.get("/api/papers/sample/crop", params={"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.5}).status_code in (200, 404)


PNG = b"\x89PNG\r\n\x1a\n" + b"pixels" * 9
KEY = "k" * 40  # 시험용 관리자 키


def feedback_board(c):
    """피드백 게시판의 저장: 남의 비공개 글·발췌·이미지, 숨김, 관리자 키, 지우기"""
    F = "/api/feedback/"

    def ask(method, path, status=200, **kw):
        r = c.request(method, F + path, **kw)
        assert r.status_code == status, (method, path, r.status_code, r.text[:300])
        texts.append(r.text)
        return r.json() if r.headers["content-type"].startswith("application/json") else r

    texts = []
    admin = {"x-admin-secret": KEY}
    who(c, A, "5.5.5.1")
    # 설정: 서버 정보나 남의 논문이 나가지 않는다
    cfg = ask("GET", "config")
    assert cfg == {"configured": True, "alias": "", "context": {"app_version": server.main.__version__}, "adminEnabled": False}, cfg
    img = ask("POST", "attachments", files={"file": ("a.png", PNG, "image/png")})["attachment"]
    secret = {"source_text": "비밀 원문", "layout_payload": {"page": 1}, "diagnostics": {"path": r"C:\Users\Alice\x"}, "attachments": [img]}
    body = {"category": "bug", "title": "비공개 100% 제목", "visibility": "private", "source_channel": "desktop_app", "is_admin": True, "hidden": False, "private_payload": secret}
    mine = ask("POST", "posts", json=body)["post"]
    pub = ask("POST", "posts", json={"category": "feature", "title": "공개 글", "rating": 5, "private_payload": {"model_output": "비밀 번역"}, "app_version": "9.9", "paper_hash": "abcd"})["post"]
    assert mine["app_version"] == server.main.__version__, mine  # 웹에서 쓴 글에는 서버의 판을 적는다(처리방침)
    assert mine["source_channel"] == "web_portal" and mine["is_mine"] and mine["has_private_data"] and "hidden" not in mine and pub["sentiment"] == "positive", mine
    got = ask("GET", f"posts/{mine['id']}")["private_payload"]
    assert got["source_text"] == "비밀 원문" and got["layout_payload"] == {"page": 1} and "Alice" not in json.dumps(got) and got["attachments"][0]["signed_url"] == img["signed_url"], got
    assert ask("GET", "posts")["total"] == ask("GET", "posts?mine=1")["total"] == 2 and ask("GET", "posts?q=100%25")["total"] == 1 and ask("GET", "posts?q=%25%25")["total"] == 0
    assert c.get(img["signed_url"]).content == PNG

    # 다른 방문자: 목록·찾기·주소 어디로도 안 열린다. 없는 글과 답이 같다
    who(c, B, "5.5.5.2")
    nobody = "00000000-0000-4000-8000-000000000000"
    assert [p["id"] for p in ask("GET", "posts")["posts"]] == [pub["id"]] and ask("GET", "posts?q=비공개")["total"] == 0 and ask("GET", "posts?mine=1")["total"] == 0
    for m, path, kw in (("GET", "posts/{}", {}), ("DELETE", "posts/{}", {}), ("POST", "posts/{}/vote", {}), ("POST", "posts/{}/comments", {"json": {"body": "x"}})):
        assert ask(m, path.format(mine["id"]), 404, **kw) == ask(m, path.format(nobody), 404, **kw), path
    ask("GET", f"attachments/{img['path']}", 404)
    det = ask("GET", f"posts/{pub['id']}")
    assert det["private_payload"] is None and det["post"]["has_private_data"] and not {"app_version", "paper_hash", "os_platform", "admin_note", "training_status", "owner", "tester_id"} & set(det["post"]), det
    ask("POST", "posts", 400, json={**body, "title": "남의 이미지", "private_payload": {"attachments": [img]}})  # 남의 이미지를 내 글에 붙일 수 없다
    for h in ({"x-tester-id": A}, {"x-tester-id": "3d107e97-0000-4000-8000-0000000000aa"}):  # 방문자 쿠키 값을 앱 번호로 보내도 다른 사람이다
        ask("GET", f"posts/{mine['id']}", 404, headers=h)
    ask("GET", "posts", 400, headers={"x-tester-id": "nope"})
    com = ask("POST", f"posts/{pub['id']}/comments", json={"body": " 좋아요 ", "is_admin": True})["comment"]
    assert com["body"] == "좋아요" and com["is_admin"] is False and com["is_mine"] and com["author_alias"] == i18n.MESSAGES["ko"]["feedback.anon"], com
    assert ask("POST", f"posts/{pub['id']}/vote")["upvote_count"] == 1 and ask("POST", f"posts/{pub['id']}/vote") == {"voted": False, "upvote_count": 0}
    ask("DELETE", f"posts/{pub['id']}", 403)
    assert c.post(F + "posts", json={"category": "bug", "title": "남의 사이트"}, headers={"origin": "https://evil.example"}).status_code == 403

    # 올린 글에 보태기: 쓴 사람만(관리자 키가 있어도 남의 글은 못 고친다), 보낸 칸만, 이미지는 모두 합쳐 3장
    full = {"description": " 보탠 내용 ", "severity": "minor", "issue_tags": ["t"], "title": "몰래", "status": "resolved", "visibility": "private"}
    assert ask("POST", f"posts/{pub['id']}/extra", 403, json=full)["code"] == "feedback_not_owner"
    assert ask("POST", f"posts/{mine['id']}/extra", 404, json=full) == ask("POST", f"posts/{nobody}/extra", 404, json=full)
    who(c, A, "5.5.5.1")
    was = ask("GET", f"posts/{pub['id']}")["post"]
    ask("POST", f"posts/{pub['id']}/extra", 400, json={"title": "몰래", "severity": "x"})
    ask("POST", f"posts/{pub['id']}/extra", 400, json={"private_payload": {"attachments": [img]}})  # 다른 글에 붙은 이미지
    new = ask("POST", "attachments", files={"file": ("a.png", PNG, "image/png")})["attachment"]
    for _ in range(2):  # 답을 못 받아 다시 보내도 된다
        up = ask("POST", f"posts/{pub['id']}/extra", json={**full, "consent_training": True, "private_payload": {"source_text": "원문", "attachments": [new]}})["post"]
    assert (up["description"], up["severity"], up["issue_tags"], up["consent_training"]) == ("보탠 내용", "minor", ["t"], True) and up["updated_at"] > was["updated_at"], up
    assert (up["title"], up["status"], up["visibility"], up["created_at"]) == ("공개 글", "new", "public", was["created_at"]), up
    got = ask("GET", f"posts/{pub['id']}")["private_payload"]
    assert (got["source_text"], got["model_output"], [x["path"] for x in got["attachments"]]) == ("원문", "비밀 번역", [new["path"]]), got  # 보내지 않은 칸은 그대로
    more = [ask("POST", "attachments", files={"file": ("a.png", PNG, "image/png")})["attachment"] for _ in range(3)]
    ask("POST", f"posts/{pub['id']}/extra", 400, json={"description": "안 바뀜", "private_payload": {"attachments": more}})
    got = ask("GET", f"posts/{pub['id']}")
    assert got["post"]["description"] == "보탠 내용" and len(got["private_payload"]["attachments"]) == 1, got  # 하나라도 틀리면 아무것도 안 쓴다
    who(c, B, "5.5.5.2")
    assert ask("GET", f"posts/{pub['id']}")["private_payload"] is None

    # 틀린 값
    en = {"x-pl-lang": "en"}
    assert ask("POST", "posts", 400, json={"category": "x", "title": "제목"}, headers=en)["error"] == i18n.MESSAGES["en"]["feedback.need_category"]
    ask("POST", "posts", 400, json={"category": ["bug"], "title": "제목"})
    ask("POST", "posts", 400, json={"category": "bug", "title": " x "})
    ask("POST", "posts", 400, content='{"category":"bug","title":"NaN 진단","private_payload":{"diagnostics":{"a":NaN}}}', headers={"content-type": "application/json"})
    ask("POST", "posts", 413, json={"category": "bug", "title": "큰 진단", "private_payload": {"layout_payload": {"a": "x" * 100_001}}})
    ask("POST", f"posts/{pub['id']}/comments", 400, json={"body": "  "})
    ask("GET", f"posts?limit={10**30}&offset={10**30}")
    odd = ask("POST", "posts", json={"category": "layout", "title": "이상한 값", "rating": 9, "issue_tags": ["a", 1, "a", " b "], "visibility": {}, "analysis_version": 10**30})["post"]
    assert (odd["rating"], odd["issue_tags"], odd["visibility"]) == (None, ["a", "b"], "public"), odd
    ask("DELETE", f"posts/{odd['id']}")

    # 관리자: 키를 안 정했거나 짧으면 꺼짐, 없으면·틀리면 거절
    assert ask("GET", "admin", 403, headers=admin)["code"] == "feedback_admin"
    config.FEEDBACK_ADMIN = "short"
    ask("GET", "admin", 403, headers={"x-admin-secret": "short"})
    config.FEEDBACK_ADMIN = KEY
    ask("POST", f"posts/{pub['id']}/extra", 403, headers=admin, json={"description": "관리자가"})
    assert ask("GET", "config")["adminEnabled"] is True and ask("GET", "admin", headers=admin) == {"ok": True}
    for m, path in (("GET", "admin"), ("GET", "export"), ("PATCH", f"posts/{pub['id']}")):
        ask(m, path, 403, **({"json": {"hidden": True}} if m == "PATCH" else {}))
    ask("GET", "posts", 403, headers={"x-admin-secret": "틀림".encode()})  # 틀린 키를 보통 방문자로 넘기지 않는다
    assert ask("GET", "posts", headers=admin)["total"] == 2
    det = ask("GET", f"posts/{mine['id']}", headers=admin)
    assert det["private_payload"]["source_text"] == "비밀 원문" and det["post"]["hidden"] is False and not det["post"]["is_mine"] and c.get(img["signed_url"], headers=admin).content == PNG
    # 상태·공식 답변·숨기기
    up = ask("PATCH", f"posts/{pub['id']}", headers=admin, json={"status": "resolved", "admin_note": "메모", "hidden": True, "training_status": "approved"})["post"]
    assert (up["status"], up["admin_note"], up["hidden"], up["training_status"]) == ("resolved", "메모", True, "approved"), up
    ask("PATCH", f"posts/{pub['id']}", 400, headers=admin, json={"status": "x"})
    official = ask("POST", f"posts/{pub['id']}/comments", headers=admin, json={"body": "고쳤습니다"})["comment"]
    assert official["is_admin"] and official["author_alias"] == i18n.MESSAGES["ko"]["feedback.team"], official
    for v, ip in ((A, "5.5.5.1"), (B, "5.5.5.2")):  # 숨긴 글은 쓴 사람에게도 안 보인다
        who(c, v, ip)
        ask("GET", f"posts/{pub['id']}", 404)
        assert pub["id"] not in json.dumps(ask("GET", "posts"))
    ask("PATCH", f"posts/{pub['id']}", headers=admin, json={"hidden": False})
    det = ask("GET", f"posts/{pub['id']}")
    assert det["post"]["status"] == "resolved" and [x["is_admin"] for x in det["comments"]] == [False, True] and "admin_note" not in det["post"], det
    # 내보내기에는 다 있고 원래 번호는 없다
    out = ask("GET", "export", headers=admin)
    assert {p["title"] for p in out["posts"]} == {"비공개 100% 제목", "공개 글"} and len(out["comments"]) == 2 and out["attachments"][0]["id"] == img["path"], out
    assert not any(v in x for v in (A, B, KEY) for x in texts)
    # 지우기: 내 댓글, 관리자는 남의 글(이미지 파일까지)
    who(c, B, "5.5.5.2")
    ask("DELETE", f"comments/{official['id']}", headers=admin)
    ask("DELETE", f"comments/{com['id']}")
    file = config.DATA_DIR / "feedback" / img["path"]
    assert file.exists()
    ask("DELETE", f"posts/{mine['id']}", headers=admin)
    assert not file.exists()
    who(c, A, "5.5.5.1")
    ask("PATCH", f"posts/{pub['id']}", headers=admin, json={"hidden": True})
    ask("DELETE", f"posts/{pub['id']}")  # 숨겨진 뒤에도 쓴 사람은 지울 수 있다
    out = ask("GET", "export", headers=admin)
    assert out["posts"] == out["comments"] == out["votes"] == [] and [x["id"] for x in out["attachments"]] == [x["path"] for x in more], out  # 올리기만 하고 안 붙인 것은 하루 뒤에 지운다
    assert not server.state.storage.q("SELECT name FROM sqlite_master WHERE name IN ('posts', 'comments')")  # paperlens.db는 건드리지 않는다


def feedback_limits(c):
    """하루 상한(사람·IP·전체), 폴더 크기, 올리고 안 쓴 이미지 치우기, Cloudflare 뒤의 IP"""
    F = "/api/feedback/"
    send = lambda title="글 제목": c.post(F + "posts", json={"category": "bug", "title": title})  # noqa: E731
    put = lambda: c.post(F + "attachments", files={"file": ("a.png", PNG, "image/png")})  # noqa: E731

    def stop(r, code, key):
        assert r.status_code == 429 and r.json() == {"error": i18n.MESSAGES["ko"][f"feedback.{key}"], "code": f"feedback_{code}"}, r.text

    keep = config.FEEDBACK_DAY, config.FEEDBACK_DAY_TOTAL, config.FEEDBACK_IP_FACTOR, config.FEEDBACK_MAX_MB
    config.FEEDBACK_DAY, config.FEEDBACK_IP_FACTOR = {"post": 2, "extra": 1, "comment": 2, "vote": 2, "upload": 2}, 2
    try:
        who(c, "1a" * 16, "8.8.1.1")
        assert send(title="x").status_code == 400 and send().status_code == send().status_code == 200  # 거절된 글은 세지 않는다
        stop(send(), "limit", "limit")
        own = c.get(F + "posts?mine=1").json()["posts"][0]["id"]
        assert c.post(F + f"posts/{own}/extra", json={"description": "a"}).status_code == 200
        stop(c.post(F + f"posts/{own}/extra", json={"description": "b"}), "limit", "limit")
        c.headers["x-test-ip"] = "8.8.1.9"  # IP를 바꿔도
        stop(send(), "limit", "limit")
        who(c, "1b" * 16, "8.8.1.1")
        assert send().status_code == send().status_code == 200
        who(c, "1c" * 16, "8.8.1.1")  # 쿠키를 바꿔도
        stop(send(), "limit", "limit_ip")
        who(c, "1d" * 16, "8.8.1.2")
        with feedback_hub._db() as db:
            n = db.execute("SELECT COUNT(*) FROM events WHERE kind='post'").fetchone()[0]
        config.FEEDBACK_DAY_TOTAL = {**keep[1], "post": n + 1}
        assert send().status_code == 200
        who(c, "1e" * 16, "8.8.1.3")  # 둘 다 바꿔도
        stop(send(), "full", "limit_all")
        config.FEEDBACK_DAY_TOTAL = keep[1]
        # 하루가 지나면 풀린다. 올리고 글을 쓰지 않은 이미지도 그때 치운다
        a = put().json()["attachment"]["path"]
        with feedback_hub._db() as db:
            db.execute("UPDATE events SET at=at-90000")
            db.execute("UPDATE attachments SET at=at-90000")
        who(c, "1a" * 16, "8.8.1.1")
        assert send().status_code == 200 and put().status_code == 200
        assert not (config.DATA_DIR / "feedback" / a).exists() and len(list((config.DATA_DIR / "feedback").iterdir())) == 1
        config.FEEDBACK_MAX_MB = 0
        stop(put(), "full", "full")
        stop(send(), "full", "full")
        assert c.get(F + "posts").status_code == 200
    finally:
        config.FEEDBACK_DAY, config.FEEDBACK_DAY_TOTAL, config.FEEDBACK_IP_FACTOR, config.FEEDBACK_MAX_MB = keep

    ip = lambda **h: demo.client_ip(types.SimpleNamespace(headers={k.replace("_", "-"): v for k, v in h.items()}, client=None))  # noqa: E731
    assert ip(x_test_ip="203.0.113.7", cf_connecting_ip="1.2.3.4") == "203.0.113.7"  # Cloudflare를 거치지 않았으면 그 헤더를 믿지 않는다
    assert ip(x_test_ip="172.70.1.2", cf_connecting_ip="1.2.3.4") == "1.2.3.4" and ip(x_test_ip="172.70.1.2") == "172.70.1.2"
    assert ip(x_test_ip="2606:4700::1", cf_connecting_ip="2001:db8:1:2:3::4") == ip(x_test_ip="2001:db8:1:2::9") == "2001:db8:1::/56"
    assert ip(x_test_ip="172.70.1.2", cf_connecting_ip="junk") == "172.70.1.2"
    assert ip(x_test_ip="::ffff:203.0.113.7") == "203.0.113.7"


def _board(c, method, path, vid="", ip="7.7.7.7", cf="", **kw):
    """게시판에 한 번 묻는다. vid가 비면 쿠키 없이(부를 때마다 새 방문자)"""
    who(c, vid, ip) if vid else (c.cookies.clear(), c.headers.update({"x-test-ip": ip}))
    return c.request(method, "/api/feedback/" + path, headers={**kw.pop("headers", {}), **({"cf-connecting-ip": cf} if cf else {})}, **kw)


ADMIN = {"x-admin-secret": KEY}
BUG = {"category": "bug", "title": "글 제목"}


def abuse_images(c):
    """이미지 자리가 차도 스스로 풀린다: 글에 안 붙은 것은 하루 뒤(너무 많으면 10분 뒤) 상한을 보기 전에 치운다"""
    put = lambda **k: _board(c, "POST", "attachments", files={"file": ("a.png", PNG + b"x" * 2**20, "image/png")}, **k)  # noqa: E731
    folder = config.DATA_DIR / "feedback"
    keep = config.FEEDBACK_MAX_MB
    config.FEEDBACK_MAX_MB = 3
    try:
        while (r := put()).status_code == 200:
            pass
        assert r.json()["code"] == "feedback_full", r.text
        with feedback_hub._db() as db:
            db.execute("UPDATE attachments SET at=at-90000")
        assert put(ip="7.7.7.8").status_code == 200 and len(list(folder.iterdir())) == 1
        # 다른 까닭(하루 횟수)으로 거절되어도 치운 것은 되돌아가지 않는다
        with feedback_hub._db() as db:
            db.execute("UPDATE attachments SET at=at-90000")
        times, config.FEEDBACK_DAY = config.FEEDBACK_DAY, {**config.FEEDBACK_DAY, "upload": 0}
        r = put()
        config.FEEDBACK_DAY = times
        assert r.status_code == 429 and not list(folder.iterdir()), r.text
        # 글에 안 붙은 것만의 상한: 폴더에 자리가 남아도 막고, 10분이 지난 것부터 비운다
        config.FEEDBACK_MAX_MB, loose = 200, config.FEEDBACK_LOOSE_MB
        assert loose < keep
        config.FEEDBACK_LOOSE_MB = 2
        assert [put().status_code for _ in range(3)] == [200, 200, 429]
        with feedback_hub._db() as db:
            db.execute("UPDATE attachments SET at=at-700")
        assert put().status_code == 200 and len(list(folder.iterdir())) == 1
        config.FEEDBACK_LOOSE_MB = loose
    finally:
        config.FEEDBACK_MAX_MB = keep


def abuse_ids(c):
    """태그·기능·화면 크기는 정해진 꼴(소문자로 시작)만. 화면이 이 id로 이름표를 찾는다"""
    odd = {"issue_tags": ["__proto__", "Bad", "a b", "<b>", "term_x2", "x" * 41], "feature_type": "__proto__", "viewport": "<img>"}
    p = _board(c, "POST", "posts", A, json={**BUG, **odd}).json()["post"]
    assert (p["issue_tags"], p["feature_type"], p["viewport"]) == (["term_x2"], None, None), p
    p = _board(c, "POST", f"posts/{p['id']}/extra", A, json={"issue_tags": ["__proto__", "ok"], "feature_type": "__proto__"}).json()["post"]
    assert (p["issue_tags"], p["feature_type"]) == (["ok"], None), p


def abuse_bodies(c):
    """길이를 안 적은(chunked) 큰 본문은 상한까지만 읽고 413. 상한 안이면 길이가 없어도 받는다"""

    def send(path, mb, kind, head=b"", tail=b""):
        """1MB씩 mb번 보낸다. (상태, 서버가 받아 간 조각 수)"""
        parts = iter([head, *[b"a" * 2**20] * mb, tail])
        took, status = [], []

        async def receive():
            part = next(parts, None)
            if part is None:
                await asyncio.sleep(60)  # 다 보낸 뒤에는 끊지 않고 기다린다
            took.append(1)
            return {"type": "http.request", "body": part, "more_body": len(took) < mb + 2}

        async def reply(m):
            if m["type"] == "http.response.start":
                status.append(m["status"])

        names = {"host": "demo.example", "origin": "https://demo.example", "x-paperlens": "1", "content-type": kind, "x-test-ip": "7.7.7.7", "cookie": f"pl_vid={A}"}
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": ""}
        scope |= {"headers": [(k.encode(), v.encode()) for k, v in names.items()], "client": ("127.0.0.1", 1), "server": ("demo.example", 443)}
        asyncio.run(server.app(scope, receive, reply))
        return status, len(took)

    form = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n', b"\r\n--x--\r\n"
    js, multi = "application/json", "multipart/form-data; boundary=x"
    status, took = send("/api/feedback/posts", 60, js, b'{"category":"bug","title":"', b'"}')
    assert status == [413] and took < 5, (status, took)
    status, took = send("/api/feedback/attachments", 60, multi, *form)
    assert status == [413] and took < 8, (status, took)
    for path, kind, head, tail in (("/api/papers", multi, *form), ("/api/papers/" + "a" * 12 + "/ask", js, b'{"question":"', b'"}')):
        status, took = send(path, 60, kind, head, tail)
        assert status == [413] and took < config.DEMO_MAX_MB + 5, (path, status, took)
    assert send("/api/papers", config.DEMO_MAX_MB - 1, multi, *form)[0] == [400]  # 다 받아서 보고 PDF가 아니라고 한다
    parts = iter([b'{"category":"bug",', b'"title":"chunked"}'])
    r = _board(c, "POST", "posts", A, content=parts, headers={"content-type": js})
    assert r.status_code == 200 and "content-length" not in r.request.headers, r.text
    r = _board(c, "POST", "posts", A, json={**BUG, "description": "x" * 600_000})
    assert r.status_code == 413 and r.json()["code"] == "feedback_too_large", r.text


def abuse_deep(c):
    """깊게 겹친 JSON: 저장하면 그 글과 전체 백업을 읽을 때 멈춘다"""
    nest = lambda n: json.loads('{"a":' * n + "1" + "}" * n)  # noqa: E731
    for k in ("layout_payload", "diagnostics"):
        assert _board(c, "POST", "posts", A, json={**BUG, "private_payload": {k: nest(20)}}).status_code == 200
        for deep in (nest(21), {"a": json.loads("[" * 20 + "]" * 20)}, nest(900)):
            r = _board(c, "POST", "posts", A, content=json.dumps({**BUG, "private_payload": {k: deep}}), headers={"content-type": "application/json"})
            assert r.status_code == 400 and r.json()["code"] == "feedback_invalid", (r.status_code, r.text[:200])
    assert _board(c, "GET", "export", A, headers=ADMIN).status_code == 200


def abuse_rate(c):
    """분당 한도: 같은 Cloudflare 주소로 들어온 다른 사람은 막히지 않는다"""
    config.DEMO_RPM = 3
    demo._rate.update(min=0, n={})
    try:
        edge = "172.64.9.9"
        assert 429 in [_board(c, "GET", "config", ip=edge, cf="1.2.3.4").status_code for _ in range(4)]
        assert _board(c, "GET", "config", ip=edge, cf="99.9.9.9").status_code == 200
        assert not any("1.2.3.4" in k for k in demo._rate["n"])  # IP를 그대로 두지 않는다
    finally:
        config.DEMO_RPM = 600


def abuse_space(c):
    """IPv6는 /56으로 묶고, 진단 자료는 바이트로 세고, 꽉 차도 관리자는 답하고 지운다"""
    keep = config.FEEDBACK_DAY, config.FEEDBACK_IP_FACTOR, config.FEEDBACK_MAX_MB
    config.FEEDBACK_DAY, config.FEEDBACK_IP_FACTOR = {**keep[0], "post": 1}, 2
    try:
        got = [_board(c, "POST", "posts", ip=f"2001:db8:0:{n}::1", json=BUG).status_code for n in ("1", "2", "ff", "100")]
        assert got == [200, 200, 429, 200], got
        config.FEEDBACK_DAY = keep[0]
        r = _board(c, "POST", "posts", A, json={**BUG, "private_payload": {"diagnostics": {"a": "가" * 40_000}}})
        assert r.status_code == 413, r.status_code
        pid = _board(c, "POST", "posts", A, json=BUG).json()["post"]["id"]
        config.FEEDBACK_MAX_MB = 0
        assert _board(c, "POST", f"posts/{pid}/comments", A, json={"body": "x"}).status_code == 429
        assert _board(c, "POST", f"posts/{pid}/comments", B, json={"body": "답"}, headers=ADMIN).status_code == 200
        assert _board(c, "DELETE", f"posts/{pid}", B, headers=ADMIN).status_code == 200
    finally:
        config.FEEDBACK_DAY, config.FEEDBACK_IP_FACTOR, config.FEEDBACK_MAX_MB = keep


def abuse_admin(c):
    """관리자 키: 틀린 키만 세고, 맞는 키는 몇 번을 틀린 뒤에도 받는다"""
    bad = [_board(c, "GET", "admin", headers={"x-admin-secret": "wrong"}) for _ in range(config.FEEDBACK_ADMIN_TRIES + 1)]
    assert [r.status_code for r in bad] == [403] * config.FEEDBACK_ADMIN_TRIES + [429] and bad[-1].json()["code"] == "feedback_admin_tries"
    assert _board(c, "GET", "admin", headers=ADMIN).status_code == 200


def abuse_votes(c):
    """한 IP가 같은 글에 하루에 올리는 공감은 다섯 사람까지. 취소는 언제나 된다"""
    pid = _board(c, "POST", "posts", A, json=BUG).json()["post"]["id"]
    vote = lambda vid="", ip="7.7.7.7": _board(c, "POST", f"posts/{pid}/vote", vid, ip)  # noqa: E731
    lab = [f"{i:032x}" for i in range(1, 6)]
    assert [vote(v).status_code for v in lab] == [200] * 5
    r = vote()
    assert r.status_code == 429 and r.json()["code"] == "feedback_limit", r.text
    assert vote(ip="7.7.7.8").json() == {"voted": True, "upvote_count": 6}
    # 이미 누른 사람은 취소하고 다시 누를 수 있다. 하루 횟수를 다 써도 취소는 된다
    assert vote(lab[0]).json() == {"voted": False, "upvote_count": 5} and vote(lab[0]).json()["voted"] is True
    keep, config.FEEDBACK_DAY = config.FEEDBACK_DAY, {**config.FEEDBACK_DAY, "vote": 0}
    try:
        assert vote(lab[1]).json() == {"voted": False, "upvote_count": 5} and vote(lab[1]).status_code == 429
    finally:
        config.FEEDBACK_DAY = keep


ABUSE = (abuse_images, abuse_ids, abuse_bodies, abuse_deep, abuse_rate, abuse_space, abuse_admin, abuse_votes)


def feedback_abuse(c):
    """게시판을 멈추게 하거나 부풀리는 길. 하나마다 빈 게시판에서 시작한다"""
    config.FEEDBACK_ADMIN = KEY
    for check in ABUSE:
        with feedback_hub._db() as db:
            for t in ("posts", "attachments", "events"):
                db.execute(f"DELETE FROM {t}")
        for f in (config.DATA_DIR / "feedback").iterdir():
            f.unlink()
        check(c)


def cleanup(pa):
    assert pa not in demo.expired(server.state.storage)
    server.state.storage.update_paper(pa, opened_at=time.time() - (config.DEMO_KEEP_HOURS + 1) * 3600)
    assert pa in demo.expired(server.state.storage)


def cleanup_repeats(c):
    """일시 멈춤(Fly suspend)에서 깰 때는 서버가 다시 켜지지 않는다: 켜 둔 되풀이가 1분 안에 다시 돌아 지워야 한다"""
    who(c, "9" * 32, "9.9.9.9")
    pid = upload(c).json()["paper"]["id"]
    waits = []

    async def sleep(s):  # 1분을 기다리지 않는다: 첫 바퀴 뒤에 논문을 오래된 것으로 바꾸고, 두 번째 바퀴 뒤에 멈춘다
        waits.append(s)
        if len(waits) > 1:
            raise asyncio.CancelledError
        assert server.state.storage.get_paper(pid)
        server.state.storage.update_paper(pid, opened_at=time.time() - (config.DEMO_KEEP_HOURS + 1) * 3600)

    server.main.asyncio = types.SimpleNamespace(sleep=sleep)  # main.py만 가짜 sleep을 쓴다
    try:
        asyncio.run(server.main._demo_cleanup())
    except asyncio.CancelledError:
        pass
    finally:
        server.main.asyncio = asyncio
    assert waits == [60, 60] and not server.state.storage.get_paper(pid), waits


def crop_space(c):
    """좌표를 조금씩 바꿔 부르면 그림 조각이 끝없이 쌓였다: 논문 하나의 조각은 PDF 상한까지만 디스크에 두고, 넘으면 그려만 준다"""
    who(c, "8" * 32, "8.8.8.8")
    pid = upload(c).json()["paper"]["id"]
    cdir = server.state.storage.paper_dir(pid) / "crops"
    crop = lambda i: c.get(f"/api/papers/{pid}/crop", params={"page": 1, "x0": 0, "y0": 0, "x1": 0.1, "y1": 0.1 + i / 1000, "dpi": 50})  # noqa: E731
    drawn, real, limit_mb = [], server.crops._docs.render, config.DEMO_MAX_MB
    server.crops._docs.render = lambda *a, **k: (drawn.append(a), real(*a, **k))[1]
    try:
        config.DEMO_MAX_MB = 1
        got = [crop(i) for i in range(300)]
        assert all(r.status_code == 200 and r.content.startswith(b"\x89PNG") for r in got) and len(drawn) == 300
        n = len(list(cdir.iterdir()))
        assert n == 256, n  # 작은 파일도 디스크에서는 4KB씩 차지한다
        # 다시 물으면 저장한 것도, 저장하지 못한 것(메모리)도 다시 그리지 않는다
        assert crop(0).content == got[0].content and crop(299).content == got[299].content and len(drawn) == 300, len(drawn)
        config.DEMO = False  # 설치판은 상한이 없다
        server.crops.render_crop(pid, 1, (0, 0, 0.5, 0.5))
        assert len(list(cdir.iterdir())) == n + 1
    finally:
        server.crops._docs.render, config.DEMO_MAX_MB, config.DEMO = real, limit_mb, True


def lost_page(c):
    """없는 화면 주소를 브라우저로 열면 404 상태로 첫 화면을 보인다. API와 파일은 그대로 404 JSON"""
    html = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    home = c.get("/").text
    for path in ("/contact", "/en/about", "/features/x", "/a/b/?q=1"):
        r = c.get(path, headers=html)
        assert r.status_code == 404 and r.text == home and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-cache", (path, r.text)
        assert c.head(path, headers=html).status_code == 404
        assert c.get(path).json() == {"detail": "Not Found"}, path  # 화면을 달라고 한 것이 아니다
    for path in ("/assets/old-1234.js", "/icons/none.png", "/none.html"):
        r = c.get(path, headers=html)
        assert r.status_code == 404 and r.json() == {"detail": "Not Found"}, path
    r = c.get("/api/none", headers=html)
    assert r.status_code == 403 and r.json()["code"] == "demo_locked", r.text


if __name__ == "__main__":
    with TestClient(server.app, base_url="https://demo.example", headers={"origin": "https://demo.example", "x-paperlens": "1"}) as c:
        guard(c)
        gemini_path()
        pa = visitors(c)
        replacing(c)
        ai_limits(c, pa)
        refunds(c)
        languages(c)
        budget(c)
        ip_limit(c)
        rate(c)
        public_pages(c)
        feedback_board(c)
        feedback_limits(c)
        feedback_abuse(c)
        cleanup(pa)
        cleanup_repeats(c)
        crop_space(c)
        lost_page(c)
    print("ok")
