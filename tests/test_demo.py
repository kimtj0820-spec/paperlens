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

from paperlens import ai, demo, i18n, langs, server  # noqa: E402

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
    for m, path in [("DELETE", "/api/data"), ("PUT", "/api/settings"), ("POST", "/api/papers/import-url"), ("GET", "/api/chats"), ("POST", "/api/folders"), ("GET", "/api/feedback/config"), ("GET", "/api/update"), ("GET", "/api/update?refresh=true")]:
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
    out, _ = asyncio.run(ai.translation.translate_batch([seg, dict(seg, id="s2")], "", "T", "", s, on_seg=lambda *a: live.append(a)))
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
    ai.translation.run_translation = ai.summary.run_summary = fake_job
    ai.questions.stream_ask = fake_ask


def languages(c):
    """언어는 요청마다 화면이 보낸 것으로(설정 하나를 모두가 쓰므로). 시작한 작업·진행 문구도 그 언어, 다른 방문자에게는 영향이 없다"""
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
    assert len(PUBLIC) == 7 and {"/": "index.html", **server.main.PAGES} == PUBLIC, PUBLIC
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


if __name__ == "__main__":
    with TestClient(server.app, base_url="https://demo.example", headers={"origin": "https://demo.example", "x-paperlens": "1"}) as c:
        guard(c)
        gemini_path()
        pa = visitors(c)
        ai_limits(c, pa)
        refunds(c)
        languages(c)
        budget(c)
        ip_limit(c)
        rate(c)
        public_pages(c)
        cleanup(pa)
        cleanup_repeats(c)
    print("ok")
