"""스스로 점검: 화면이 부르는 주소(API)마다 잘 되는 길(답의 모양과 저장된 결과)과 틀린 값·없는 번호의 답, 앱의 시작과 끝, 모든 주소에 걸리는 규칙.

실행: .venv\\Scripts\\python.exe tests\\test_routes.py   (임시 data. AI는 정해진 답을 하는 가짜(tools/dev/fake_ai.py), 바깥 인터넷도 막는다)

앱 안의 함수를 되도록 바꿔 끼우지 않는다: 요청은 주소로 보내고, 저장된 것은 DB와 파일을 직접 열어 본다(서버 파일을 나눠도 그대로 듣게).
"""

import asyncio
import contextlib
import gc
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp(prefix="paperlens-routes-test-")).resolve()
os.environ["PAPERLENS_DATA_DIR"] = str(DATA)
for name in ("PAPERLENS_MODE", "ANTHROPIC_API_KEY", "PAPERLENS_FEEDBACK_ADMIN"):
    os.environ.pop(name, None)
os.environ["PAPERLENS_FEEDBACK_URL"] = "http://127.0.0.1:9"  # 아무도 듣지 않는 곳: 진짜 게시판에 닿지 않게
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "dev")]

import fake_ai  # noqa: E402

fake_ai.install(answer=True, strict=True)

import pymupdf  # noqa: E402
from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from paperlens import __version__, ai, config, i18n, secret_store, server, winassoc  # noqa: E402
from paperlens.analysis import common  # noqa: E402
from paperlens.ai import cc_engine  # noqa: E402

LOCAL = f"http://127.0.0.1:{config.PORT}"
TS, ME = "mypc.tail1234.ts.net", "me@example.com"
KEY = "sk-ant-" + "test-not-real-" * 4
NOWHERE = "0" * 20  # 없는 논문 번호
HALF = chr(0xDC43)  # 화면이 글자를 자르다 남기는 반쪽 글자
ROUTES = [r for r in server.app.routes if isinstance(r, APIRoute)]
API = [(m, r.path) for r in ROUTES for m in sorted(r.methods) if r.path.startswith("/api/")]
passed: set[tuple[str, str]] = set()  # 이 시험에서 잘 된(2xx) 주소
c: TestClient = None  # type: ignore[assignment]

# 여기서 부르지 않는 주소: 잘 되는 길과 틀린 길을 다른 시험이 본다
ELSEWHERE = {
    ("GET", "/api/feedback/posts"): "test_guard_and_export.feedback_board (진짜 게시판 서버를 따로 띄워 잇는다)",
    ("GET", "/api/feedback/posts/{post_id}"): "같음",
    ("POST", "/api/feedback/posts"): "같음",
    ("DELETE", "/api/feedback/posts/{post_id}"): "같음",
    ("POST", "/api/feedback/posts/{post_id}/extra"): "같음",
    ("POST", "/api/feedback/posts/{post_id}/vote"): "같음",
    ("POST", "/api/feedback/posts/{post_id}/comments"): "같음",
    ("DELETE", "/api/feedback/comments/{comment_id}"): "같음",
    ("POST", "/api/feedback/attachments"): "같음",
    ("GET", "/api/feedback/attachments/{att_id}"): "같음",
    ("GET", "/api/feedback/admin"): "test_demo.feedback_board (관리자는 웹에서만)",
    ("PATCH", "/api/feedback/posts/{post_id}"): "같음",
    ("GET", "/api/feedback/export"): "같음",
}


# ---- 도구 ----


def call(method: str, path: str, body=None, status: int = 200, **kw):
    """주소를 부르고 상태를 확인한다. body는 JSON으로(반쪽 글자도 화면처럼 \\udc43으로 적어 보낸다)"""
    if body is not None:
        kw["content"] = json.dumps(body)
        kw["headers"] = {"content-type": "application/json", **kw.get("headers", {})}
    r = c.request(method, path, **kw)
    assert r.status_code == status, (method, path, r.status_code, r.text[:300])
    if r.status_code < 300:
        plain = path.split("?")[0]
        passed.add(next((method, x.path) for x in ROUTES if method in x.methods and x.path_regex.match(plain)))
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else r


def rows(sql: str, *args) -> list[tuple]:
    """DB 파일을 따로 열어 본다: 정말 저장되었는가"""
    with contextlib.closing(sqlite3.connect(DATA / "paperlens.db")) as db:
        return db.execute(sql, args).fetchall()


def cell(sql: str, *args):
    return rows(sql, *args)[0][0]


def until(fn, what: str, sec: float = 60):
    end = time.time() + sec
    while not (v := fn()):
        assert time.time() < end, "기다려도 안 됨: " + what
        time.sleep(0.02)
    return v


def job(j: dict) -> dict:
    """작업이 끝날 때까지 기다린 결과(논문마다의 작업)"""
    return until(lambda: next((x for x in call("GET", f"/api/papers/{j['paperId']}")["jobs"] if x["id"] == j["id"] and x["status"] != "running"), None), j["kind"])


def pdf(text: str, pages: int = 2) -> bytes:
    d = pymupdf.open()
    for n in range(pages):
        p = d.new_page(width=600, height=800)
        p.insert_text((72, 80), f"{text}, page {n + 1}", fontsize=16)
        for i in range(12):
            p.insert_text((72, 120 + 14 * i), f"{text} line {i + 1} of page {n + 1} explains how the method helps readers.", fontsize=11)
        p.draw_rect(pymupdf.Rect(300, 400, 420, 440), color=(1, 0, 0), fill=(1, 0, 0))
    return d.tobytes()


def seed(text: str, status: str = "ready", version: int | None = None, translated: bool = True, lang: str = "ko") -> str:
    """분석이 끝난 논문 하나를 앱을 켜기 전에 넣어 둔다"""
    st = server.state.Storage()
    version = common.ANALYSIS_VERSION if version is None else version
    pid = st.add_paper(pdf(text), f"{text}.pdf")[0]["id"]
    kinds = ["title", "text", "text"]
    segs = [{"id": f"s{i + 1}", "kind": k, "page": 1, "text": f"{text} part {i + 1} helps readers.", "plain": f"{text} part {i + 1} helps readers.", "translatable": True, "blocks": [f"b{i + 1}"]} for i, k in enumerate(kinds)]
    blocks = [{"id": f"b{i + 1}", "page": 1, "bbox": b, "seg": f"s{i + 1}", "kind": kinds[i]} for i, b in enumerate([[70, 60, 540, 90], [70, 108, 540, 195], [70, 196, 540, 290]])]
    st.save_structure(pid, {"title": text, "pages": [{"w": 600, "h": 800}] * 2, "pageCount": 2, "blocks": blocks, "segments": segs, "version": version, "stats": {"translatableSegments": 3}})
    if translated:
        st.save_translations(pid, [(s["id"], ai.texts.src_hash(s), f"{s['id']} 부분은 읽는 이를 돕는다.", "sonnet", "") for s in segs], lang)
    st.update_paper(pid, title=text, pages=2, status=status, analysis_version=version)
    st.db.close()
    return pid


# ---- 시작과 끝 ----


on_loop: list[str] = []


def engine_check_off_loop():
    """Claude 로그인 확인(claude를 두 번 실행, 수백 ms)을 이벤트 루프에서 부르면 적는다: 그동안 앱 전체가 멈춘다"""
    real = cc_engine.status

    def status(*a, **k):
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop()
            on_loop.append("".join(traceback.format_stack(limit=6)))
        return real(*a, **k)

    cc_engine.status = status


@contextlib.contextmanager
def app():
    """앱을 정말로 켰다 끈다. DB는 켤 때마다 한 번만 연다(앱에 shutdown 처리는 없다: 생기면 여기서 함께 돈다)"""
    global c
    opened, connect = [], sqlite3.connect
    sqlite3.connect = lambda *a, **k: opened.append(a) or connect(*a, **k)
    server.state._analysis_lock = asyncio.Lock()  # 켤 때마다 이벤트 루프가 새것이다(진짜 앱은 프로세스마다 하나)
    try:
        with TestClient(server.app, base_url=LOCAL, headers={"x-paperlens": "1"}, raise_server_exceptions=False) as c:
            sqlite3.connect = connect
            assert len(opened) == 1, f"시작할 때 DB를 {len(opened)}번 엶"
            yield
    finally:
        sqlite3.connect = connect


def startup(cut: str, old: str, old_tr: str, old_en: str):
    """켤 때: 끊긴 분석은 다시, 예전 판은 새 분석기로(번역이 있으면 버리지 않게), 지금 판은 그대로. 원격 설정을 읽고, 낡은 지시문 파일을 치운다"""
    kinds = lambda pid: [j["kind"] for j in call("GET", f"/api/papers/{pid}")["jobs"]]  # noqa: E731
    assert (kinds(cut), kinds(old), kinds(old_tr), kinds(old_en), kinds(P)) == (["analyze"], ["analyze"], ["layout"], ["layout"], [])
    for pid in (cut, old, old_tr, old_en):
        done = job(call("GET", f"/api/papers/{pid}")["jobs"][0])
        assert done["status"] == "done", done
        assert cell("SELECT status FROM papers WHERE id=?", pid) == "ready"
    assert cell("SELECT analysis_version FROM papers WHERE id=?", cut) == common.ANALYSIS_VERSION
    for pid in (old_tr, old_en):  # 번역은 어느 언어든 그대로(버려지거나 '이전 번역'이 되지 않는다)
        assert cell("SELECT COUNT(*) FROM translations WHERE paper_id=? AND src_hash NOT LIKE 'stale:%'", pid) == 3, pid
    who = {"host": TS, "tailscale-user-login": ME}
    assert c.get("/api/health", headers=who).status_code == 200 and c.get("/api/health", headers={"host": TS}).status_code == 403
    assert not STALE_PROMPT.exists() and FRESH_PROMPT.exists()
    for pid in (cut, old, old_tr, old_en):
        assert call("DELETE", f"/api/papers/{pid}") == {"ok": True}
        assert not (DATA / "papers" / pid).exists() and not rows("SELECT 1 FROM papers WHERE id=?", pid)


# ---- 모든 주소에 걸리는 규칙 ----


def every_route():
    """주소 목록을 돌며: 반쪽 글자를 버리는 라우트 클래스, 쓰기 요청의 막기, 없는 번호의 답"""
    assert len(API) >= 79, len(API)
    kind = {type(r) for r in ROUTES}
    assert len(kind) == 1 and APIRoute not in kind, kind  # 한 가지, 그리고 아래에서 정말 반쪽 글자를 버리는 것
    f = call("POST", "/api/folders", {"name": "가" + HALF + "𝑃"})["folder"]
    assert f["name"] == "가𝑃" and cell("SELECT name FROM folders WHERE id=?", f["id"]) == "가𝑃"
    call("DELETE", f"/api/folders/{f['id']}")

    # 막기(local_only_guard)는 /api/로 시작하는 주소만 보므로, 쓰는 주소는 모두 그 아래에 있어야 한다
    assert all(r.path.startswith("/api/") for r in ROUTES if r.methods - {"GET", "HEAD"})
    whole = lambda: rows("SELECT id, title, position_json, opened_at FROM papers") + rows("SELECT * FROM translations") + rows("SELECT * FROM folders")  # noqa: E731
    before, settings, tried = whole(), (DATA / "settings.json").read_bytes(), 0
    for m, path in API:
        url = path.replace("{pid}", P).replace("{post_id}", "x").replace("{cid}", "1").replace("{fid}", "1").replace("{mid}", "1").replace("{rid}", "1").replace("{jid}", "x")
        assert c.request(m, url, headers={"host": "evil.example"}).status_code == 403, (m, path)
        if m == "GET":
            continue
        tried += 1
        r = c.request(m, url, headers={"x-paperlens": ""})
        assert r.status_code == 403 and r.json() == {"error": i18n.msg("guard.no_header")}, (m, path, r.status_code, r.text)
        for origin in ("https://evil.example", "chrome-extension://abc"):
            if (origin, m, path) == ("chrome-extension://abc", "POST", "/api/papers"):
                continue  # 크롬 확장의 PDF 보내기만 열려 있다(아래)
            r = c.request(m, url, headers={"origin": origin})
            assert r.status_code == 403 and r.json() == {"error": i18n.msg("guard.cross_site")}, (m, path, origin, r.status_code, r.text)
    assert tried >= 49 and whole() == before and (DATA / "settings.json").read_bytes() == settings, tried
    got = call("POST", "/api/papers", files={"file": ("ext.pdf", pdf("Extension"), "application/pdf")}, data={"source_url": "https://example.org/x"}, headers={"origin": "chrome-extension://abc"})
    assert got["created"] and got["opened"] is False and got["job"]["kind"] == "analyze"
    assert cell("SELECT source_url FROM papers WHERE id=?", got["paper"]["id"]) == "https://example.org/x"
    assert job(got["job"])["status"] == "done"
    call("DELETE", f"/api/papers/{got['paper']['id']}")

    # 없는 번호: 논문·표시·신고·대화·폴더·작업
    area = {"params": {"page": 1, "x0": 0, "y0": 0, "x1": 1, "y1": 1}}
    missing = 0
    for m, path in API:
        if "{" not in path or "{post_id}" in path:
            continue
        for pid in (NOWHERE, "zz") if "{pid}" in path else (P,):
            ids = {"{pid}": pid, "{mid}": "999999", "{rid}": "999999", "{cid}": "999999", "{fid}": "999999", "{jid}": "nope"}
            url = path
            for k, v in ids.items():
                url = url.replace(k, v)
            body = {} if m in ("POST", "PUT") else None
            r = c.request(m, url, json=body, **(area if path.endswith(("/crop", "/mclip")) else {}))
            assert r.status_code == 404, (m, url, r.status_code, r.text[:200])
            missing += 1
        for k in ("{mid}", "{rid}"):
            if k in path:
                r = call(m, path.replace("{pid}", P).replace(k, "999999"), {} if m in ("POST", "PUT") else None, 404)
                assert list(r) == ["error"], r
        for k in ("{mid}", "{rid}", "{cid}", "{fid}"):
            if k in path:  # 번호 자리에 글
                call(m, path.replace("{pid}", P).replace(k, "abc"), {} if m in ("POST", "PUT") else None, 422)
    assert missing >= 80, missing


def folder_order():
    """/api/folders/order가 /api/folders/{fid}에 먹히지 않는다"""
    a, b = (call("POST", "/api/folders", {"name": n})["folder"]["id"] for n in ("가", "나"))
    assert [f["id"] for f in call("PUT", "/api/folders/order", {"ids": [b, a]})["folders"]] == [b, a]
    assert [x for (x,) in rows("SELECT id FROM folders ORDER BY position")] == [b, a]
    call("PUT", "/api/folders/order", {"ids": [a]}, 400)
    call("PUT", "/api/folders/order", {"ids": [a, "나"]}, 400)
    assert call("PUT", f"/api/folders/{a}", {"name": "다"})["folders"][1]["name"] == "다"
    call("PUT", f"/api/folders/{a}", {"name": " "}, 400)
    call("PUT", f"/api/folders/{a}", {"name": "나"}, 409)
    assert call("PUT", f"/api/folders/{a}/parent", {"parent": b})["folders"][1]["parentId"] == b
    call("PUT", f"/api/folders/{b}/parent", {"parent": a}, 400)
    assert call("PUT", f"/api/papers/{P}/folders", {"folders": [a]})["paper"]["folderIds"] == [a]
    assert call("PUT", f"/api/papers/{P}/folder", {"folder": b})["paper"]["folderIds"] == [b]
    assert rows("SELECT folder_id FROM paper_folders WHERE paper_id=?", P) == [(b,)]
    got = call("POST", f"/api/papers/{P}/folder-suggestion")
    assert got["folder"] in (a, b) and got["reason"], got
    got = call("POST", "/api/folder-suggestions", {"ids": [P, Q]})["suggestions"]
    assert set(got) == {P, Q} and all(v["folder"] in (a, b) for v in got.values()), got
    call("DELETE", f"/api/folders/{b}")
    assert not rows("SELECT * FROM folders") and not rows("SELECT * FROM paper_folders")
    call("POST", f"/api/papers/{P}/folder-suggestion", status=400)  # 폴더가 없다


# ---- 설정·연결 ----


def settings():
    s = call("GET", "/api/settings")
    assert s["settings"]["engine"] == "claude_code" and s["engineStatus"]["ready"] is True and s["key"]["configured"] is False, s
    assert s["dataDir"] == str(DATA) and s["dataBytes"] > 0 and s["outputLang"] == "ko" and s["layout"]["engine"], s
    assert call("GET", "/api/demo") == {"demo": False} and call("GET", "/api/health")["ok"] is True
    saved = lambda: json.loads((DATA / "settings.json").read_text(encoding="utf-8"))  # noqa: E731
    got = call("PUT", "/api/settings", {"models": {"qa": "opus"}, "translation": {"concurrency": 99}, "remote": {"host": "evil.ts.net", "users": ["x"]}, "feedback": {"url": "https://evil.example"}})
    assert got["settings"]["models"]["qa"] == saved()["models"]["qa"] == "opus" and saved()["translation"]["concurrency"] == 8
    assert saved()["remote"] == {"host": TS, "users": [ME]} and "url" not in saved()["feedback"] and "testerId" not in got["settings"]["feedback"]  # 원격 접속은 화면(API)에서 바꿀 수 없다
    got = call("PUT", "/api/settings", {"engine": "xx", "effort": {"qa": "zz"}, "outputLanguage": "xx", "models": {"qa": ""}, "translation": {"concurrency": 1}})["settings"]
    assert (got["engine"], got["effort"]["qa"], got["outputLanguage"], got["models"]["qa"]) == ("claude_code", "", "auto", "sonnet"), got
    call("PUT", "/api/settings", [1], 422)


def engine_and_key():
    """연결 확인, 모델 목록, API 키. 윈도우 암호화(DPAPI)는 가짜로 바꿔 끼우고, 실제 앱의 키 파일은 그대로인지 본다"""
    real_key = config.ROOT_DIR / "data" / "api_key.dpapi"
    stamp = lambda: real_key.exists() and (real_key.stat().st_mtime_ns, real_key.read_bytes())  # noqa: E731
    before = stamp()
    olds = {n: getattr(secret_store, n) for n in ("_dpapi_protect", "_dpapi_unprotect") if hasattr(secret_store, n)}
    for n in olds:
        setattr(secret_store, n, lambda data: data[::-1])
    path = secret_store.DPAPI_PATH if olds else secret_store.PLAIN_PATH
    assert path.parent == DATA, path
    try:
        ok = call("POST", "/api/engine/test")
        assert ok["ok"] is True and "OK" in ok["detail"] and ok["usage"]["output"] >= 0 and ok["ms"] >= 0, ok
        got = call("GET", "/api/models")
        assert got["error"] is None and "sonnet" in [m["id"] for m in got["models"]], got
        call("PUT", "/api/settings", {"engine": "api"})
        assert call("GET", "/api/models") == {"models": [], "error": i18n.msg("settings.no_api_key")}
        bad = call("POST", "/api/engine/test")  # 연결이 안 되어도 200에 ok: false
        assert bad["ok"] is False and bad["code"] == "ai_setup", bad
        for key in ("", "sk-other-" + "x" * 50, "sk-ant-x", KEY[:20] + " " + KEY[20:]):
            assert "error" in call("POST", "/api/settings/api-key", {"key": key}, 400) and not path.exists()
        got = c.post("/api/settings/api-key", json={"key": KEY})
        assert KEY not in got.text  # 키는 화면으로 돌려보내지 않는다
        got = call("POST", "/api/settings/api-key", {"key": KEY})
        assert got["test"]["ok"] is True and got["test"]["models"][0]["id"] == "claude-test-1", got
        assert got["key"]["configured"] is True and got["key"]["source"] == "local" and got["key"]["storedKeyExists"] is True, got
        assert path.read_bytes() == (KEY.encode()[::-1] if olds else KEY.encode())
        assert KEY not in c.get("/api/settings").text
        assert [m["id"] for m in call("GET", "/api/models")["models"]] == ["claude-test-1"]
        assert call("POST", "/api/engine/test")["ok"] is True
        assert call("DELETE", "/api/settings/api-key")["key"]["configured"] is False and not path.exists()
        assert call("DELETE", "/api/settings/api-key")["key"]["storedKeyExists"] is False  # 없는 키를 지워도 괜찮다
        assert call("GET", "/api/models")["models"] == []
    finally:
        for n, fn in olds.items():
            setattr(secret_store, n, fn)
        call("PUT", "/api/settings", {"engine": "claude_code", "models": {"translate": "sonnet", "summary": "opus", "qa": "sonnet"}})
    assert stamp() == before


def pdf_open():
    """탐색기에서 열기: 레지스트리에 쓰는 네 함수를 가짜로 바꿔 끼운다. 이 PC의 등록 상태는 그대로인지 본다"""
    if not winassoc.SUPPORTED:
        assert call("GET", "/api/system/pdf-open") == {"supported": False}
        call("POST", "/api/system/pdf-open", {"action": "install"}, 400)
        return
    real = winassoc.status()
    reg: dict[tuple[str, str], str] = {}
    did: list[str] = []

    def drop(path):
        for k in [k for k in reg if (k[0] + "\\").startswith(path + "\\")]:
            del reg[k]

    fakes = {
        "_read": lambda path, name="": reg.get((path, name)),
        "_set": lambda path, values: reg.update({(path, k): v for k, v in values.items()}),
        "_delete_tree": drop,
        "_delete_value": lambda path, name: reg.pop((path, name), None),
        "_notify_shell": lambda: did.append("notify"),
    }
    olds, start = {n: getattr(winassoc, n) for n in fakes}, os.startfile
    for n, fn in fakes.items():
        setattr(winassoc, n, fn)
    os.startfile = did.append
    try:
        st = call("GET", "/api/system/pdf-open")
        assert st["supported"] is True and st["registered"] is False and st["isDefault"] is False, st
        st = call("POST", "/api/system/pdf-open", {"action": "install"})
        assert st["registered"] is True and st["outdated"] is False and did == ["notify"], st
        assert "open_pdf.pyw" in reg[(winassoc.PROGID_KEY + r"\shell\open\command", "")] and (winassoc.OPENWITH_KEY, winassoc.PROGID) in reg
        assert call("GET", "/api/system/pdf-open")["registered"] is True
        assert call("POST", "/api/system/pdf-open", {"action": "defaults"})["registered"] is True and did[1].startswith("ms-settings:defaultapps")
        assert call("POST", "/api/system/pdf-open", {"action": "uninstall"})["registered"] is False and reg == {}, reg
        call("POST", "/api/system/pdf-open", {"action": "zz"}, 400)
        call("POST", "/api/system/pdf-open", {}, 400)
        winassoc._set = lambda *a: (_ for _ in ()).throw(PermissionError("막힘"))
        assert "막힘" in call("POST", "/api/system/pdf-open", {"action": "install"}, 500)["error"]
        winassoc._read = lambda *a: (_ for _ in ()).throw(PermissionError("못 읽음"))
        st = call("GET", "/api/system/pdf-open")  # 못 읽어도 화면은 떠야 한다
        assert st["supported"] is True and "못 읽음" in st["error"], st
    finally:
        os.startfile = start
        for n, fn in olds.items():
            setattr(winassoc, n, fn)
    assert winassoc.status() == real


# ---- 논문 ----


def installed_app():
    """설치판의 끄기와 Claude Code 창: 설치판이 아니면 404, 휴대폰(Tailscale)에서는 403, 작업 중이면 409"""
    from types import SimpleNamespace

    from paperlens.jobs import Job
    from paperlens.server.routes import settings as routes

    off, setup, state = "/api/system/quit", "/api/system/claude-setup", server.state
    did, ran = [], []
    assert call("GET", "/api/settings")["installed"] is False
    call("POST", off, status=404)
    call("POST", setup, status=404)
    real = routes.subprocess
    routes.subprocess = SimpleNamespace(Popen=lambda *a, **k: ran.append((a, k)), CREATE_NEW_CONSOLE=16)
    state.desktop, config.INSTALLED = SimpleNamespace(quit=lambda: did.append("quit"), refresh=lambda: did.append("refresh")), True
    try:
        assert call("GET", "/api/settings")["installed"] is True
        far = {"host": TS, "tailscale-user-login": ME}
        assert call("POST", off, status=403, headers=far) == call("POST", setup, status=403, headers=far) == {"error": i18n.msg("system.this_pc_only")}
        for path in (off, setup):  # Host를 이 PC 주소로 꾸민 것은 local_only_guard가 먼저 막는다
            call("POST", path, status=403, headers={"x-forwarded-for": "100.64.0.2"})
        state.jobs.jobs["busy"] = Job("translate", P, "시험")
        assert call("POST", off, status=409) == {"error": i18n.msg("system.busy")} and not did
        state.jobs.jobs["busy"].status = "done"
        assert call("POST", off) == {"ok": True, "pid": os.getpid()} and did == ["quit"]
        call("PUT", "/api/settings", {})
        assert did == ["quit", "refresh"]  # 화면 언어가 바뀌었을 수 있다
        assert call("POST", setup, {"cmd": "calc.exe"}) == {"ok": True}
        assert ran == [(([str(Path(sys.executable).with_name("python.exe")), "-m", "paperlens.claude_setup"],), {"creationflags": 16})], ran
    finally:
        state.desktop, config.INSTALLED, routes.subprocess = None, False, real
        state.jobs.jobs.pop("busy", None)


def paper_state():
    got = call("GET", "/api/papers")
    assert {p["id"] for p in got["papers"]} == {P, Q} and got["folders"] == [] and got["batch"] is None, got
    p = call("GET", f"/api/papers/{P}")["paper"]
    assert p["title"] == "Alpha study" and p["status"] == "ready" and p["pages"] == 2 and p["translatable"] is True and p["position"] is None, p
    assert call("GET", f"/api/papers/{P}?lang=en")["paper"]["translatable"] is False  # 원문과 같은 언어
    # 열어 본 때: 서재 맨 앞으로
    for pid in (P, Q, P):
        t = time.time()
        assert call("POST", f"/api/papers/{pid}/opened") == {"ok": True}
        assert cell("SELECT opened_at FROM papers WHERE id=?", pid) >= t - 0.1 and call("GET", "/api/papers")["papers"][0]["id"] == pid
        time.sleep(0.02)
    # 읽던 자리
    pos = {"page": 2, "offset": 0.25, "scale": "page-width", "view": "overlay", "seg": "s2", "orig": ["s1", "s3"]}
    assert call("PUT", f"/api/papers/{P}/position", pos) == {"ok": True}
    assert json.loads(cell("SELECT position_json FROM papers WHERE id=?", P)) == pos == call("GET", f"/api/papers/{P}")["paper"]["position"]
    assert call("GET", f"/api/papers/{Q}")["paper"]["position"] is None
    call("PUT", f"/api/papers/{P}/position", {"scale": "x" * 50, "orig": [1, "s" * 30]})  # 빠진 값은 처음 값으로, 긴 글은 자른다
    assert call("GET", f"/api/papers/{P}")["paper"]["position"] == {"page": 1, "offset": 0.0, "scale": "x" * 20, "view": "split", "seg": "", "orig": ["s" * 20]}
    call("PUT", f"/api/papers/{P}/position", "글", 422)
    # 지금 동작: 숫자가 아닌 쪽 번호는 400이 아니라 서버 오류(500). 저장된 자리는 그대로
    call("PUT", f"/api/papers/{P}/position", {"page": "abc"}, 500)
    assert call("GET", f"/api/papers/{P}")["paper"]["position"]["scale"] == "x" * 20
    call("PUT", f"/api/papers/{P}/position", pos)
    # 별·읽음·제목
    assert call("PUT", f"/api/papers/{P}/must-read", {"on": True})["paper"]["mustRead"] is True
    assert call("PUT", f"/api/papers/{P}/read", {"state": "read"})["paper"]["mustRead"] is False
    call("PUT", f"/api/papers/{P}/read", {"state": "zz"}, 400)
    assert rows("SELECT read_state, must_read FROM papers WHERE id=?", P) == [("read", 0)]
    assert call("PUT", f"/api/papers/{P}/title", {"title": "Alpha " + HALF + " study"})["paper"]["title"] == "Alpha study"
    call("PUT", f"/api/papers/{P}/title", {"title": ""}, 400)
    st = call("GET", f"/api/papers/{P}/structure")
    assert st == json.loads((DATA / "papers" / P / "structure.json").read_text(encoding="utf-8")) and st["titleEdited"] is True and len(st["segments"]) == 3


@contextlib.contextmanager
def fake_net(paper: bytes):
    """바깥 인터넷 대신: 이름은 dns 표로 풀고, 어느 주소로 잇든 이 PC의 임시 서버로 보낸다(https도 암호화 없이).
    (서버가 받은 온 주소, 이름 표, 이으려던 주소)를 준다. /gone은 404, /page는 웹 페이지, /to?<주소>는 그리로 넘김, 나머지는 PDF"""
    import http.client
    import http.server
    import socket

    asked, went = [], []
    dns = {"example.org": ["93.184.216.34"], "arxiv.org": ["151.101.3.42", "2a04:4e42::810"], "localhost": ["127.0.0.1"]}

    class Web(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path if "://" in self.path else f"//{self.headers['Host']}{self.path}")  # 온 주소로 물으면 프록시로 온 것
            path = self.path.split("?")[0]
            self.send_response(404 if path.endswith("gone.pdf") else 302 if path.endswith("/to") else 200)
            if path.endswith("/to"):
                self.send_header("Location", self.path.split("?", 1)[1])
            self.end_headers()
            self.wfile.write(b"<html>" if path.endswith("/page") else paper)

        def log_message(self, *a):
            pass

    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    find, join, tls, proxies = socket.getaddrinfo, socket.create_connection, http.client.HTTPSConnection.connect, urllib.request.getproxies

    def getaddrinfo(host, port, *a, **k):
        ips = dns.get(host) or ([host] if host[:1].isdigit() or ":" in host else [])
        if not ips:
            raise socket.gaierror(11001, "없는 이름")
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in (ips.pop(0) if isinstance(ips[0], list) else ips)]

    def create_connection(addr, *a, **k):
        went.append(addr[0])
        socket.getaddrinfo = find
        try:
            return join(web.server_address, *a, **k)
        finally:
            socket.getaddrinfo = getaddrinfo

    socket.getaddrinfo, socket.create_connection, http.client.HTTPSConnection.connect = getaddrinfo, create_connection, http.client.HTTPConnection.connect
    urllib.request.getproxies = lambda: {}  # 이 PC의 프록시 설정을 타지 않게
    try:
        yield asked, dns, went
    finally:
        socket.getaddrinfo, socket.create_connection, http.client.HTTPSConnection.connect, urllib.request.getproxies = find, join, tls, proxies
        web.shutdown()
        web.server_close()


def import_url():
    """주소로 가져오기: 안 되는 주소는 내려받기 전에 거절. 바깥은 가짜 이름 풀이와 임시 서버로(fake_net)"""
    with fake_net(pdf("Imported")) as (asked, _dns, _went):
        for url in ("", "ftp://example.org/a.pdf", "file:///C:/a.pdf", "https://", "http://localhost:8765/api/papers", "http://127.0.0.1/a.pdf", "http://127.1.2.3/a.pdf", "http://0.0.0.0/a.pdf", "http://[::1]/a.pdf"):
            assert "error" in call("POST", "/api/papers/import-url", {"url": url}, 400) and not asked, url
        assert "404" in call("POST", "/api/papers/import-url", {"url": "https://example.org/gone.pdf"}, 400)["error"]
        assert call("POST", "/api/papers/import-url", {"url": "https://example.org/page"}, 400)["error"] == i18n.msg("upload.not_pdf")
        got = call("POST", "/api/papers/import-url", {"url": " https://arxiv.org/abs/2401.00001v2 "})
        assert asked[-1] == "//arxiv.org/pdf/2401.00001v2" and got["created"] is True, (asked, got)
        pid = got["paper"]["id"]
        assert rows("SELECT filename, source_url FROM papers WHERE id=?", pid) == [("2401.00001v2.pdf", "https:" + asked[-1])]
        assert (DATA / "papers" / pid / "original.pdf").read_bytes().startswith(b"%PDF")
        assert job(got["job"])["status"] == "done"
        assert call("POST", "/api/papers/import-url", {"url": "https://arxiv.org/pdf/2401.00001v2"})["created"] is False  # 같은 파일은 다시 넣지 않는다
        call("DELETE", f"/api/papers/{pid}")
    call("POST", "/api/papers", files={"file": ("a.pdf", b"not a pdf", "application/pdf")}, status=400)
    call("POST", "/api/papers", status=422)


def reanalyze():
    """다시 분석: 새 논문이 분석되고, 번역이 버려질 때는 바꾸지 않고 개수를 알린다"""
    before = (DATA / "papers" / Q / "structure.json").read_bytes()
    storage_rows = rows("SELECT * FROM translations WHERE paper_id=?", Q)
    done = job(call("POST", f"/api/papers/{Q}/reanalyze")["job"])
    assert done["status"] == "done" and done["kind"] == "analyze", done
    if done["result"].get("lost"):
        assert (DATA / "papers" / Q / "structure.json").read_bytes() == before and rows("SELECT * FROM translations WHERE paper_id=?", Q) == storage_rows
    assert cell("SELECT status FROM papers WHERE id=?", Q) == "ready"


@contextlib.contextmanager
def held_analysis():
    """분석을 붙잡아 둔다: 도는 동안 started가 켜지고, gate를 열면 끝난다. 결과는 맨 앞에 문단 하나가 늘어 번호가 하나씩 밀린 것"""
    from paperlens.analysis import analyze

    started, gate, real = threading.Event(), threading.Event(), analyze.analyze_for

    def held(path, old=None, progress=None, cancelled=None, restored=None):
        started.set()
        with open(path, "rb"):  # 진짜 분석처럼 PDF를 열어 둔다
            while not gate.wait(0.02):
                if cancelled and cancelled():
                    raise common.AnalysisCancelled()
        s = {**json.loads(json.dumps(old)), "stats": {"translatableSegments": len(old["segments"]) + 1, "seconds": 1}}
        for x in s["segments"] + s["blocks"]:
            x["id"] = x["id"][0] + str(int(x["id"][1:]) + 1)
            x.update({"blocks": ["b" + str(int(b[1:]) + 1) for b in x["blocks"]]} if "blocks" in x else {"seg": "s" + str(int(x["seg"][1:]) + 1)})
        text = f"New first paragraph {time.time()} of the analyzer."
        s["segments"].insert(0, {"id": "s1", "kind": "text", "page": 1, "text": text, "plain": text, "translatable": True, "blocks": ["b1"]})
        s["blocks"].insert(0, {"id": "b1", "page": 1, "bbox": [70, 700 - 20 * len(s["blocks"]), 540, 715 - 20 * len(s["blocks"])], "seg": "s1", "kind": "text"})
        return s

    analyze.analyze_for = held
    try:
        yield started, gate
    finally:
        gate.set()
        until(lambda: not server.state.jobs.busy(), "작업 끝")
        analyze.analyze_for = real


def analysis_and_ai():
    """문단 번호가 바뀌는 분석과 그 번호에 붙는 번역·요약·질문은 함께 돌지 않는다(옛 번호로 저장되어 엉뚱한 문단에 붙지 않게)"""
    from concurrent.futures import ThreadPoolExecutor

    from paperlens.jobs import Job

    url, jobs = f"/api/papers/{P}", server.state.jobs
    again = lambda status=200: call("POST", f"{url}/reanalyze?force=true", status=status)  # noqa: E731
    ask = {"action": "ask", "question": "무엇인가요?"}
    fits = lambda: (t := call("GET", f"{url}/translations"))["translated"] == t["total"] and not any(x["stale"] for x in t["items"].values())  # noqa: E731
    job(call("POST", f"{url}/translate", {})["job"])
    assert fits()
    # 분석이 도는 동안: 시작하지 않고 까닭을 알린다. 묶음 작업은 끝나기를 기다렸다가 새 번호로 한다
    with held_analysis() as (started, gate):
        j = again()["job"]
        assert started.wait(10)
        asked = rows("SELECT COUNT(*) FROM messages")
        for path, body in (("translate", {"force": True}), ("summary", {"force": True}), ("ask", ask)):
            assert call("POST", f"{url}/{path}", body, 409) == {"error": i18n.msg("paper.analyzing")}, path
        assert rows("SELECT COUNT(*) FROM messages") == asked and [x.kind for x in jobs.active(P)] == ["analyze"]
        call("POST", "/api/summaries/batch", {"ids": [P], "translate": True})
        time.sleep(0.3)
        assert [x.kind for x in jobs.active(P)] == ["analyze"]
        gate.set()
        done = job(j)
        assert done["status"] == "done", done
        assert until(lambda: (b := call("GET", "/api/papers")["batch"])["status"] != "running" and b, "묶음 작업")["result"]["translated"] == 1
    assert fits() and call("GET", f"{url}/translations")["total"] == 4
    # 번역·요약·질문이 도는 동안: 다시 분석을 시작하지 않는다
    with held_analysis() as (started, gate), ThreadPoolExecutor(1) as pool:
        gate.set()
        fake_ai._opt["delay"] = 0.5
        try:
            for path in ("translate", "summary"):
                j = call("POST", f"{url}/{path}", {"force": True})["job"]
                assert again(409) == {"error": i18n.msg("analyze.ai_busy")}, path
                assert job(j)["status"] == "done"
            chat = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]["id"]
            for path, body in ((f"{url}/ask", ask), (f"/api/chats/{chat}/ask", {"question": "차이는?"})):
                got = pool.submit(call, "POST", path, body)
                until(lambda: server.state.asking[P], "답을 받는 중")
                assert again(409) == {"error": i18n.msg("analyze.ai_busy")}, path
                assert events(got.result(20))[-1]["type"] == "done" and not server.state.asking[P]
            call("DELETE", f"/api/chats/{chat}")
        finally:
            fake_ai._opt["delay"] = 0.0
        assert not started.is_set() and job(again()["job"])["status"] == "done"
    assert call("GET", f"{url}/translations")["total"] == 5
    # 분석하는 사이에 끼어든 것이 있으면 끝나기를 기다렸다가 저장한다
    with held_analysis() as (started, gate):
        j = again()["job"]
        assert started.wait(10)
        jobs.jobs["late"] = late = Job("translate", P, "시험")
        gate.set()
        time.sleep(0.3)
        server.state.asking[P] += 1
        late.status = "done"
        time.sleep(0.6)
        assert jobs.jobs[j["id"]].status == "running" and call("GET", f"{url}/translations")["total"] == 5
        server.state.asking[P] -= 1
        assert job(j)["status"] == "done" and call("GET", f"{url}/translations")["total"] == 6
    jobs.jobs.pop("late")


def analysis_stops():
    """번역 지우기는 번역만 멈춘다. 분석은 어디에서 멈추거나 틀려도 '분석 중'으로 갇히지 않고, 전에 쓰던 결과와 번역이 그대로 남는다"""
    from paperlens.analysis import analyze

    url, jobs, st = f"/api/papers/{P}", server.state.jobs, server.state.storage
    status = lambda pid: rows("SELECT status, error FROM papers WHERE id=?", pid)[0]  # noqa: E731
    again = lambda pid=P: call("POST", f"/api/papers/{pid}/reanalyze?force=true")["job"]  # noqa: E731
    stop = lambda j: call("POST", f"/api/jobs/{j['id']}/cancel")  # noqa: E731
    kept = lambda: ((DATA / "papers" / P / "structure.json").read_bytes(), rows("SELECT * FROM translations WHERE paper_id=? ORDER BY seg_id", P))  # noqa: E731
    # 도는 번역은 멈추고, 지운 뒤에 다시 저장하지 않는다. 요약은 그대로 끝난다
    fake_ai._opt["delay"] = 0.3
    try:
        tr, su = (call("POST", f"{url}/{x}", {"force": True})["job"] for x in ("translate", "summary"))
        until(lambda: jobs.jobs[tr["id"]].total, "번역 시작")
        assert call("DELETE", f"{url}/translations") == {"ok": True} and jobs.jobs[tr["id"]].status == "cancelled"
        assert job(su)["status"] == "done"
        time.sleep(0.5)
    finally:
        fake_ai._opt["delay"] = 0.0
    assert not rows("SELECT 1 FROM translations WHERE paper_id=?", P)
    with held_analysis() as (started, gate):  # 분석은 멈추지 않는다
        j = again()
        assert started.wait(10) and call("DELETE", f"{url}/translations") == {"ok": True}
        gate.set()
        assert job(j)["status"] == "done" and status(P) == ("ready", None)
    job(call("POST", f"{url}/translate", {})["job"])
    before = kept()
    assert before[1]
    # 그만두기: 분석하는 중, 앞 논문을 기다리는 중, 끼어든 답을 기다리는 중
    with held_analysis() as (started, gate):
        j, wait = again(), again(Q)
        assert started.wait(10) and status(P)[0] == status(Q)[0] == "analyzing"
        for x, pid in ((wait, Q), (j, P)):
            stop(x)
            assert job(x)["status"] == "cancelled" and status(pid) == ("ready", None), pid
        started.clear()
        j = again()
        assert started.wait(10)
        server.state.asking[P] += 1
        gate.set()
        time.sleep(0.4)
        stop(j)
        assert job(j)["status"] == "cancelled" and status(P) == ("ready", None)
        server.state.asking[P] -= 1
        # 저장하다 틀리면(파일을 못 바꿈, DB 오류) 문단과 번역 번호가 둘 다 그대로
        for name in ("save_structure", "_remap_in_tx"):
            setattr(st, name, lambda *a, **k: (_ for _ in ()).throw(OSError("디스크 오류")))
            try:
                got = job(again())
            finally:
                delattr(st, name)
            assert got["status"] == "error" and "디스크 오류" in got["error"] and status(P) == ("ready", None), got
            assert kept() == before, name
    real, analyze.analyze_for = analyze.analyze_for, lambda *a, **k: 1 / 0
    try:
        assert job(again())["status"] == "error" and status(P) == ("ready", None) and kept() == before
        new = call("POST", "/api/papers", files={"file": ("n.pdf", pdf("Never analyzed"), "application/pdf")})
        assert job(new["job"])["status"] == "error" and status(new["paper"]["id"])[0] == "error"  # 처음 분석이면 쓸 것이 없다
    finally:
        analyze.analyze_for = real
    with held_analysis() as (started, gate):
        j = again(new["paper"]["id"])
        assert started.wait(10)
        stop(j)
        assert job(j)["status"] == "cancelled" and status(new["paper"]["id"]) == ("error", i18n.msg("analyze.cancelled"))
    call("DELETE", f"/api/papers/{new['paper']['id']}")


def pictures():
    """원문 PDF, 수식·그림 조각(PNG), 번역본 PDF"""
    original = (DATA / "papers" / P / "original.pdf").read_bytes()
    r = call("GET", f"/api/papers/{P}/pdf")
    assert r.content == original and r.headers["content-type"] == "application/pdf"
    box = {"page": 1, "x0": 310 / 600, "y0": 405 / 800, "x1": 410 / 600, "y1": 435 / 800}  # 빨간 네모 안
    for name, dpi, want in (("mclip", 144, (200, 60)), ("mclip", 5, (100, 30)), ("crop", 144, (200, 60))):  # 해상도가 너무 낮으면 72로
        r = call("GET", f"/api/papers/{P}/{name}", params={**box, "dpi": dpi})
        pix = pymupdf.Pixmap(r.content)
        assert r.headers["content-type"] == "image/png" and abs(pix.width - want[0]) <= 2 and abs(pix.height - want[1]) <= 2, (name, dpi, pix)
        assert pix.pixel(pix.width // 2, pix.height // 2)[:3] == (255, 0, 0)
        call("GET", f"/api/papers/{P}/{name}", params={**box, "page": 9}, status=400)
        call("GET", f"/api/papers/{P}/{name}", params={**box, "x1": box["x0"]}, status=400)
        call("GET", f"/api/papers/{P}/{name}", params={"page": 1}, status=422)
    page = {"page": 1, "covers": [[70, 108, 540, 195]], "runs": [{"f": "sans", "s": 11, "y": 120, "g": ["번", "역"], "x": [72, 84]}], "imgs": [{"r": [100, 130, 200, 160], "p": 1, "clip": [0.5, 0.5, 0.7, 0.55]}]}
    r = call("POST", f"/api/papers/{P}/export-pdf", {"pages": [page]})
    with pymupdf.open(stream=r.content, filetype="pdf") as d:
        assert r.headers["content-type"] == "application/pdf" and d.page_count == 2
        assert "번역" in d[0].get_text() and "번역" not in d[1].get_text() and len(d[0].get_images()) == 1, d[0].get_text()
    for bad in ("x", [{**page, "page": 9}], [{**page, "covers": [[1, 2]]}], [{**page, "runs": [{"g": ["가"], "x": []}]}], ["x"], [{}]):
        assert call("POST", f"/api/papers/{P}/export-pdf", {"pages": bad}, 400)["error"] == i18n.msg("export_pdf.bad_content"), bad
    assert (DATA / "papers" / P / "original.pdf").read_bytes() == original


# ---- 번역·요약·작업 ----


def translations():
    call("DELETE", f"/api/papers/{P}/translations")
    assert not rows("SELECT 1 FROM translations WHERE paper_id=?", P) and rows("SELECT 1 FROM translations WHERE paper_id=?", Q)  # 이 논문만
    got = call("GET", f"/api/papers/{P}/translations")
    assert got == {"items": {}, "total": 3, "translated": 0, "job": None, "lang": "ko", "langs": []}, got
    done = job(call("POST", f"/api/papers/{P}/translate", {})["job"])
    assert done["status"] == "done" and done["kind"] == "translate", done
    got = call("GET", f"/api/papers/{P}/translations")
    assert got["translated"] == 3 and got["langs"] == ["ko"] and "시험" in got["items"]["s2"]["ko"] and got["items"]["s2"]["stale"] is False, got
    # 언어를 골라 지우면 그 언어만
    server.state.storage.save_translations(P, [("s2", "h", "Other language", "sonnet", "")], "en")
    assert call("GET", f"/api/papers/{P}/translations?lang=en")["items"]["s2"]["stale"] is True  # 원문이 달라진 번역은 '이전 번역'
    assert call("DELETE", f"/api/papers/{P}/translations?lang=en") == {"ok": True}
    assert rows("SELECT DISTINCT lang FROM translations WHERE paper_id=?", P) == [("ko",)]


def summary_and_cancel():
    """요약 만들기, 도는 작업 그만두기, 쓴 양"""
    assert call("GET", f"/api/papers/{P}/summary") == {"summary": None, "job": None, "lang": "ko", "langs": []}
    fake_ai._opt["delay"] = 0.3
    try:
        j = call("POST", f"/api/papers/{P}/summary", {})["job"]
        assert j["status"] == "running" and call("GET", f"/api/papers/{P}/summary")["job"]["id"] == j["id"]
        assert [x["id"] for x in call("GET", "/api/papers")["papers"] if x["jobs"]] == [P]
        assert call("POST", f"/api/papers/{P}/summary", {})["job"]["id"] == j["id"]  # 도는 것을 다시 눌러도 하나
        got = call("POST", f"/api/jobs/{j['id']}/cancel")["job"]
        assert got["id"] == j["id"] and got["message"] == i18n.msg("job.cancelling"), got
        t0 = time.time()
        got = job(j)
        assert got["status"] == "cancelled" and got["message"] == i18n.msg("job.cancelled") and time.time() - t0 < 2, got
    finally:
        fake_ai._opt["delay"] = 0.0
    assert call("GET", f"/api/papers/{P}/summary")["summary"] is None and not rows("SELECT 1 FROM summaries")
    call("POST", "/api/jobs/nope/cancel", status=404)
    done = job(call("POST", f"/api/papers/{P}/summary", {})["job"])
    assert done["status"] == "done", done
    assert call("POST", f"/api/jobs/{j['id']}/cancel")["job"]["status"] == "cancelled"  # 끝난 작업은 그대로
    got = call("GET", f"/api/papers/{P}/summary")
    assert "정해진 시험 답입니다" in got["summary"]["markdown"] and got["langs"] == ["ko"] and got["job"] is None, got
    assert "정해진 시험 답입니다" in cell("SELECT content_json FROM summaries WHERE paper_id=?", P)
    # 고른 모델로 만든 요약이 이미 있으면 다시 만들지 않는다. 지금 동작: 구독으로 만든 요약은 답한 모델의 온 이름(opus-…)으로
    # 저장되어 설정의 별칭(opus)과 같지 않으므로, force가 없어도 다시 만든다
    assert job(call("POST", f"/api/papers/{P}/summary", {})["job"])["status"] == "done"
    server.state.storage.x("UPDATE summaries SET model='opus' WHERE paper_id=?", (P,))
    got = call("POST", f"/api/papers/{P}/summary", {})
    assert got["cached"] is True and got["job"] is None and got["summary"]["model"] == "opus", got
    # 쓴 양: 이 논문 것과 모두
    one, every = call("GET", f"/api/papers/{P}/usage"), call("GET", "/api/usage")
    assert [i["calls"] for i in one["items"] if i["task"] == "summary"] == [2] and "translate" in [i["task"] for i in one["items"]], one
    assert sum(i["calls"] for i in one["items"]) == cell("SELECT COUNT(*) FROM usage_log WHERE paper_id=?", P)
    assert sum(i["calls"] for i in every["items"]) == cell("SELECT COUNT(*) FROM usage_log") and every["totalCostUsd"] >= one["totalCostUsd"], every
    assert call("GET", f"/api/papers/{Q}/usage") == {"items": [], "totalCostUsd": 0}


def batch():
    """요약 한꺼번에: 요약 없는 논문만, 번역까지 하는 것은 따로"""
    end = lambda: until(lambda: (b := call("GET", "/api/papers")["batch"]) and b["status"] != "running" and b, "묶음 작업")  # noqa: E731
    call("POST", "/api/summaries/batch", {"ids": []}, 400)
    call("POST", "/api/summaries/batch", {"ids": [P]}, 400)  # 이미 요약이 있다
    call("POST", "/api/summaries/batch", {"folder": 999999}, 404)
    call("POST", "/api/summaries/batch", {"folder": "zz"}, 400)
    j = call("POST", "/api/summaries/batch", {"folder": "all"})["job"]
    done = end()
    assert (j["kind"], done["id"], done["status"], done["result"]) == ("summary-batch", j["id"], "done", {"made": 1, "failed": []}), done
    assert {p for (p,) in rows("SELECT paper_id FROM summaries")} == {P, Q}
    call("DELETE", f"/api/papers/{Q}/translations")
    fake_ai._opt["delay"] = 0.1
    try:
        j = call("POST", "/api/summaries/batch", {"ids": [Q], "translate": True})["job"]
        call("POST", "/api/summaries/batch", {"ids": [Q], "translate": True}, 409)
        done = end()
    finally:
        fake_ai._opt["delay"] = 0.0
    assert (j["kind"], done["status"], done["result"]) == ("summary-translate-batch", "done", {"made": 0, "failed": [], "translated": 1}), done
    assert rows("SELECT 1 FROM translations WHERE paper_id=?", Q)
    got = call("POST", "/api/method-names", {"ids": [P, Q]})["methods"]
    assert set(got) == {P, Q} and cell("SELECT method FROM papers WHERE id=?", P) == got[P]["method"] != "", got
    call("POST", "/api/method-names", {}, 400)
    r = call("POST", "/api/export/summaries", {"ids": [P, Q], "format": "md"})
    assert "정해진 시험 답입니다" in r.content.decode("utf-8")
    call("POST", "/api/export/summaries", {"ids": [P], "format": "zz"}, 400)


# ---- 표시·신고·노트 ----


def marks():
    url = f"/api/papers/{P}/marks"
    hl = call("POST", url, {"kind": "hl", "page": 1, "x": 0.2, "y": 0.15, "rects": [[1, 0.2, 0.14, 0.5, 0.16]], "quote": "Alpha study"})["mark"]
    ko = call("POST", url, {"kind": "ul", "color": "blue", "page": 1, "x": 0.2, "y": 0.15, "ko": [{"seg": "s2", "q": "시험"}], "quote": "시험"})["mark"]
    memo = call("POST", url, {"kind": "memo", "page": 1, "x": 0.9, "y": 0.5, "note": "메모" + HALF})["mark"]
    assert memo["note"] == "메모" and [m["id"] for m in call("GET", url)["marks"]] == [hl["id"], ko["id"], memo["id"]]
    # 고치기: 보낸 칸만, 저장된 결과까지
    got = call("PUT", f"{url}/{memo['id']}", {"x": 0.1, "y": 0.2, "folded": True})["mark"]
    assert (got["x"], got["y"], got["note"], got["folded"]) == (0.1, 0.2, "메모", True), got
    assert rows("SELECT x, y, note FROM marks WHERE id=?", memo["id"]) == [(0.1, 0.2, "메모")]
    assert call("PUT", f"{url}/{hl['id']}", {"color": "pink"})["mark"]["color"] == "pink" == cell("SELECT color FROM marks WHERE id=?", hl["id"])
    for bad in ({"color": "red"}, {"page": 9}, {"page": "1"}, {"x": "글"}):
        call("PUT", f"{url}/{hl['id']}", bad, 400)
    call("PUT", f"/api/papers/{Q}/marks/{hl['id']}", {"color": "blue"}, 404)  # 다른 논문의 표시
    # 짝 찾기(가짜 AI는 그 문단의 앞 여섯 낱말을 돌려준다)
    pair = call("POST", f"{url}/{hl['id']}/ko-pair")["mark"]["koPair"]
    assert pair[0]["seg"] == "s2" and "시험" in pair[0]["q"], pair
    pair = call("POST", f"{url}/{ko['id']}/en-pair")["mark"]["enPair"]
    assert pair[0][0] == 1 and 0.1 < pair[0][1] < 0.2 and len(pair[0]) == 5, pair
    saved = {m["id"]: m for m in call("GET", url)["marks"]}
    assert saved[hl["id"]]["koPair"] and saved[ko["id"]]["enPair"] == pair
    call("POST", f"{url}/{memo['id']}/ko-pair", status=400)
    call("POST", f"{url}/{hl['id']}/en-pair", status=400)
    # 지우기: 그것만, 다른 논문 번호로는 못 지운다
    call("DELETE", f"/api/papers/{Q}/marks/{hl['id']}", status=404)
    assert call("DELETE", f"{url}/{hl['id']}") == {"ok": True}
    assert {i for (i,) in rows("SELECT id FROM marks WHERE paper_id=?", P)} == {ko["id"], memo["id"]}
    call("DELETE", f"{url}/{hl['id']}", status=404)
    assert call("PUT", f"/api/papers/{P}/note", {"content": "노트"})["note"]["content"] == "노트" == call("GET", url)["note"]["content"]
    call("PUT", f"/api/papers/{P}/note", {"content": 1}, 400)


def reports():
    url = f"/api/papers/{P}/reports"
    ids = [call("POST", url, {"page": 1, "bbox": [0.1, 0.1, 0.5, 0.2], "note": n})["report"]["id"] for n in ("하나", "둘")]
    call("POST", url, {"page": 1, "bbox": [0.5, 0.1, 0.1, 0.2]}, 400)
    call("DELETE", f"/api/papers/{Q}/reports/{ids[0]}", status=404)  # 다른 논문의 신고
    assert call("DELETE", f"{url}/{ids[0]}") == {"ok": True}
    assert [r["note"] for r in call("GET", url)["reports"]] == ["둘"] and rows("SELECT id FROM reports") == [(ids[1],)]
    call("DELETE", f"{url}/{ids[0]}", status=404)


# ---- 대화 ----


def events(r) -> list[dict]:
    return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]


def questions():
    url = f"/api/papers/{P}/messages"
    assert call("GET", url) == {"messages": []}
    ev = events(call("POST", f"/api/papers/{P}/ask", {"action": "ask", "question": "무엇인가요?" + HALF, "selection": {"text": "Alpha", "page": 1, "segIds": ["s2"]}}))
    assert ev[0]["type"] == "start" and ev[-1]["type"] == "done" and "정해진 시험 답입니다" in ev[-1]["message"]["content"], ev
    got = call("GET", url)["messages"]
    assert [(m["role"], m["action"]) for m in got] == [("user", "ask"), ("assistant", "ask")] and got[0]["content"] == "무엇인가요?", got
    assert got[0]["id"] == ev[0]["userMessageId"] and got[1]["id"] == ev[-1]["message"]["id"]
    call("POST", f"/api/papers/{P}/ask", {"action": "zz"}, 400)
    call("POST", f"/api/papers/{P}/ask", {"action": "ask"}, 400)
    call("POST", f"/api/papers/{P}/ask", {"action": "explain", "selection": {}}, 400)
    assert call("DELETE", url) == {"ok": True} and not rows("SELECT 1 FROM messages")


def chats():
    ch = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]
    url = f"/api/chats/{ch['id']}"
    assert [p["id"] for p in ch["papers"]] == [P, Q] and [x["id"] for x in call("GET", "/api/chats")["chats"]] == [ch["id"]]
    call("POST", "/api/chats", {}, 400)
    call("POST", "/api/chats", {"papers": [NOWHERE]}, 400)
    assert call("PUT", url, {"title": " 내  대화 "})["chat"]["title"] == "내 대화" == cell("SELECT title FROM chats")
    assert call("PUT", url, {"title": ""})["chat"]["title"] == ch["title"]  # 비우면 논문 제목으로 다시 짓는다
    ev = events(call("POST", f"{url}/ask", {"question": "두 논문의 차이는?"}))
    assert ev[-1]["type"] == "done" and "정해진 시험 답입니다" in ev[-1]["message"]["content"], ev
    call("POST", f"{url}/ask", {}, 400)
    got = call("GET", url)
    assert got["chat"]["id"] == ch["id"] and [m["role"] for m in got["messages"]] == ["user", "assistant"], got
    assert set(call("GET", f"{url}/related")) == {"library", "query"}
    live = lambda x: [p["id"] for p in x["chat"]["papers"] if not p["removed"]]  # noqa: E731
    assert live(call("PUT", f"{url}/papers", {"remove": [Q]})) == [P]
    call("PUT", f"{url}/papers", {"remove": [P]}, 400)
    assert call("DELETE", url) == {"ok": True} and not rows("SELECT 1 FROM chats") and not rows("SELECT 1 FROM chat_messages")
    found = {"results": [{"title": "Found paper", "publication_year": 2020, "authorships": [{"author": {"display_name": "Kim Test"}}], "primary_location": {"pdf_url": "https://example.org/f.pdf"}}]}
    real, urllib.request.urlopen = urllib.request.urlopen, lambda *a, **k: io.BytesIO(json.dumps(found).encode())
    try:
        got = call("POST", "/api/related/search", {"query": "wave"})
    finally:
        urllib.request.urlopen = real
    assert got["source"] == "OpenAlex" and [(x["title"], x["pdf"], x["inLibrary"]) for x in got["results"]] == [("Found paper", "https://example.org/f.pdf", None)], got
    call("POST", "/api/related/search", {}, 400)


def empty_answers():
    """AI가 빈 답을 주면 저장하지 않고 오류로 알린다(있던 요약을 덮지 않고, 빈 말풍선을 남기지 않는다). 구독과 API 키 둘 다"""
    chat = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]["id"]
    empty = i18n.msg("ai.empty")
    real, before = fake_ai.reply, rows("SELECT * FROM summaries")
    assert before
    os.environ["ANTHROPIC_API_KEY"] = KEY
    try:
        for engine in ("claude_code", "api"):
            call("PUT", "/api/settings", {"engine": engine})
            fake_ai.reply = lambda *a, **k: " \n"
            got = job(call("POST", f"/api/papers/{P}/summary", {"force": True})["job"])
            assert (got["status"], got["error"]) == ("error", empty) and rows("SELECT * FROM summaries") == before, (engine, got)
            asks = [({"action": "ask", "question": "무엇인가요?"}, f"/api/papers/{P}/ask"), ({"action": "translate", "selection": {"text": "Alpha", "page": 1, "segIds": ["s2"]}}, f"/api/papers/{P}/ask")]
            asks += [({"question": "차이는?"}, f"/api/chats/{chat}/ask")] if engine == "claude_code" else []
            for body, path in asks:
                ev = events(call("POST", path, body))
                assert ev[-2]["type"] == "error" and ev[-2]["message"] == empty, (engine, body, ev)
                assert ev[-1]["message"]["payload"]["error"] is True and empty in ev[-1]["message"]["content"], (engine, body, ev)
            fake_ai.reply = real
            assert "정해진" in events(call("POST", f"/api/papers/{P}/ask", asks[0][0]))[-1]["message"]["content"], engine
    finally:
        fake_ai.reply = real
        del os.environ["ANTHROPIC_API_KEY"]
        call("PUT", "/api/settings", {"engine": "claude_code"})
    assert not [m for m in rows("SELECT content FROM messages") + rows("SELECT content FROM chat_messages") if not m[0].strip()]
    call("DELETE", f"/api/papers/{P}/messages")
    call("DELETE", f"/api/chats/{chat}")


# ---- 피드백 ----


def feedback():
    got = call("GET", "/api/feedback/config")
    assert got["configured"] is True and got["context"]["app_version"] == __version__ and got["adminEnabled"] is False, got
    saved = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))["feedback"]
    assert set(saved) == {"testerId", "alias"} and "testerId" not in got, (saved, got)
    assert call("PUT", "/api/feedback/config", {"alias": " 별명 ", "url": "https://evil.example"})["alias"] == "별명"
    # 무엇이 붙어 가는가: 논문 번호·제목은 해시로만, 글은 사용자가 고를 때만 보낼 후보에만
    got = call("GET", f"/api/feedback/context?paper_id={P}&seg_id=s2&feature_type=summary&view_mode=overlay&page=1")
    meta, text = got["autoMeta"], got["excerptCandidate"]
    assert (meta["feature_type"], meta["view_mode"], meta["segment_kind"], meta["analysis_version"]) == ("summary", "overlay", "text", common.ANALYSIS_VERSION), meta
    assert meta["paper_hash"] and P not in json.dumps(meta) and "Alpha" not in json.dumps(meta), meta
    assert text["source_text"].startswith("Alpha study part 2") and "시험" in text["model_output"] and text["context_before"] and len(text["layout_payload"]["blocks"]) == 3, text
    got = call("GET", f"/api/feedback/context?paper_id={NOWHERE}")
    assert got["autoMeta"]["paper_hash"] is None and got["excerptCandidate"]["source_text"] == ""
    call("GET", "/api/feedback/context?page=abc", status=422)
    one = "00000000-0000-4000-8000-000000000000"
    tester = lambda: json.loads((DATA / "settings.json").read_text(encoding="utf-8"))["feedback"]["testerId"]  # noqa: E731
    ids = set()
    for m, path, body in (("GET", "posts", None), ("GET", f"posts/{one}", None), ("POST", "posts", {"category": "bug", "title": "제목"}), ("POST", f"posts/{one}/vote", None), ("POST", f"posts/{one}/extra", {"description": "x"}),
                          ("POST", f"posts/{one}/comments", {"body": "x"}), ("DELETE", f"posts/{one}", None), ("DELETE", f"comments/{one}", None), ("GET", f"attachments/{one}", None)):  # fmt: skip
        assert call(m, f"/api/feedback/{path}", body, status=502) == {"error": i18n.msg("feedback.unreachable"), "code": "feedback_unreachable"}  # 게시판에 못 닿음
        ids.add(tester())
    assert len(ids) == 1 and ids != {""}  # 한 번 만든 번호를 지킨다
    for m, path in (("GET", "posts/x"), ("POST", "posts/x/vote"), ("DELETE", "posts/x"), ("DELETE", "comments/x"), ("GET", "attachments/x")):
        assert call(m, f"/api/feedback/{path}", status=404)["code"] == "feedback_not_found"
    for m, path in (("GET", "admin"), ("GET", "export"), ("PATCH", f"posts/{one}")):
        assert call(m, f"/api/feedback/{path}", {} if m == "PATCH" else None, status=403)["code"] == "feedback_admin"
    assert c.post("/api/feedback/test").status_code in (404, 405)


def deleted_files():
    """지운 논문의 원문은 디스크에도 남지 않는다. 다른 프로그램이 열고 있어 못 지운 폴더만 적어 두었다가 다음에 켤 때 지운다"""
    folder = lambda pid: DATA / "papers" / pid  # noqa: E731
    add = lambda data: call("POST", "/api/papers", files={"file": ("d.pdf", data, "application/pdf")})  # noqa: E731
    with held_analysis() as (started, gate):  # 분석하는 중(PDF가 열려 있다)
        pid = add(pdf("Deleted while analyzing"))["paper"]["id"]
        assert started.wait(10) and call("DELETE", f"/api/papers/{pid}") == {"ok": True} and not folder(pid).exists()
        assert not rows("SELECT 1 FROM papers WHERE id=?", pid) and not server.state.jobs.active(pid)
    files = [pdf("Stuck file"), pdf("Stuck then added again")]
    gone, back = pids = [add(f)["paper"]["id"] for f in files]
    until(lambda: not server.state.jobs.busy(), "분석")
    with open(folder(gone) / "original.pdf", "rb"), open(folder(back) / "original.pdf", "rb"):
        for pid in pids:
            assert call("DELETE", f"/api/papers/{pid}") == {"ok": True}
            assert folder(pid).exists() == (os.name == "nt") and not rows("SELECT 1 FROM papers WHERE id=?", pid)
    assert add(files[1])["paper"]["id"] == back  # 같은 PDF는 같은 번호: 다시 넣은 논문은 지우지 않는다
    until(lambda: not server.state.jobs.busy(), "분석")
    folder("0123456789abcdef0123").mkdir()  # DB에 없지만 지우라고 한 적도 없는 폴더(DB를 예전 것으로 되돌려 놓은 사용자의 자료)
    return gone, back


def deleted_files_after_restart(gone: str, back: str):
    folder = lambda pid: DATA / "papers" / pid  # noqa: E731
    assert not folder(gone).exists() and (folder(back) / "original.pdf").exists() and folder("0123456789abcdef0123").exists()
    assert not rows("SELECT 1 FROM leftover_dirs")
    call("DELETE", f"/api/papers/{back}")


def delete_everything():
    """모든 자료 지우기: 설정과 키는 고른 때만"""
    with held_analysis() as (started, gate):  # 분석하는 중이어도 원문이 남지 않는다
        j = call("POST", f"/api/papers/{P}/reanalyze?force=true")["job"]
        with open(DATA / "papers" / Q / "original.pdf", "rb"):  # 못 지운 것은 적어 둔다
            assert started.wait(10) and call("DELETE", "/api/data")
        assert server.state.jobs.jobs[j["id"]].status == "cancelled"
    assert [d.name for d in (DATA / "papers").iterdir()] == [r[0] for r in rows("SELECT name FROM leftover_dirs")] == ([Q] if os.name == "nt" else [])
    server.state.storage.sweep_leftovers()
    assert config.DATA_DIR == DATA and DATA.name.startswith("paperlens-routes-test-")
    got = call("DELETE", "/api/data")
    assert got["settings"]["feedback"]["alias"] == "별명" and call("GET", "/api/papers")["papers"] == []
    assert not any((DATA / "papers").iterdir()) and all(not rows(f"SELECT 1 FROM {t}") for t in ("papers", "translations", "summaries", "marks", "paper_notes", "reports", "usage_log"))
    call("DELETE", "/api/data?includeSettings=true&includeKey=true")
    assert not (DATA / "settings.json").exists()


def update_check():
    """새 버전 확인: 꺼 두면 조회하지 않고, '지금 확인'은 꺼 두어도 조회한다(GitHub은 가짜)"""
    from paperlens import updates

    asked = []
    release = {"tag_name": "v99.0.0", "html_url": updates.RELEASES + "tag/v99.0.0", "assets": []}
    real, updates.fetch_latest, updates._last = updates.fetch_latest, lambda context=None: asked.append(1) or release, None
    try:
        assert call("PUT", "/api/settings", {"updateCheck": 0})["settings"]["updateCheck"] is False
        off = {"enabled": False, "current": __version__, "latest": None, "newer": False, "url": None, "notes": None, "kind": "page", "canInstall": False}
        assert call("GET", "/api/update") == off and not asked
        page = release["html_url"]
        found = {**off, "latest": "99.0.0", "newer": True, "url": page, "notes": page}
        assert call("GET", "/api/update?refresh=true") == found and call("GET", "/api/update?refresh=true") == found and asked == [1]
        assert call("PUT", "/api/settings", {"updateCheck": True})["settings"]["updateCheck"] is True
        assert call("GET", "/api/update") == {**found, "enabled": True} and asked == [1]
        call("GET", "/api/update?refresh=xx", status=422)
        # 설치: 설치판이 아니면 404, 휴대폰에서는 403, 설치할 것이 없으면 409. 하는 중이면 새로 시작하지 않고 상태만
        idle, path = {"state": "idle", "done": 0, "total": 0, "error": None}, "/api/update/install"
        assert call("GET", path) == idle
        assert call("POST", path, status=404) == {"error": i18n.msg("system.installed_only")}
        server.state.desktop = object()
        assert call("POST", path, status=403, headers={"host": TS, "tailscale-user-login": ME}) == {"error": i18n.msg("system.this_pc_only")}
        assert call("POST", path, {"url": "https://evil.example/x.exe"}, status=409) == {"error": i18n.msg("update.none")}
        updates._install["state"] = "downloading"
        assert call("POST", path) == call("GET", path) == {**idle, "state": "downloading"}
    finally:
        updates.fetch_latest, updates._last = real, None
        updates._install["state"], server.state.desktop = "idle", None


def cut_answers():
    """답이 도중에 오류로 끝나면 그때까지 받은 글을 남기고 뒤에 까닭을 붙인다(저장한 것과 done이 같다). 구독·API 키·여러 논문 대화"""
    chat = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]["id"]
    why, real = "Plan allowance exhausted", (fake_ai.reply, fake_ai._Claude._run, fake_ai._sse)
    limit = json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": why}).encode() + b"\n"
    stop = {"type": "error", "error": {"type": "api_error", "message": why}}
    fake_ai._Claude._run = lambda self: (limit if b'"type": "result"' in x else x for x in real[1](self))
    fake_ai._sse = lambda ev, named: real[2]([stop if e["type"] == "content_block_stop" else e for e in ev if e["type"] not in ("message_delta", "message_stop")], named)
    explain = {"action": "explain", "selection": {"text": "Alpha cut", "page": 1, "segIds": ["s2"]}}
    cached = rows("SELECT * FROM ai_cache")
    os.environ["ANTHROPIC_API_KEY"] = KEY

    def ask(path, body, text):
        fake_ai.reply = lambda *a, **k: text
        ev = events(call("POST", path + "/ask", body))
        assert [e["type"] for e in ev[-2:]] == ["error", "done"] and why in ev[-2]["message"], ev
        msg, saved = ev[-1]["message"], call("GET", path + ("/messages" if "papers" in path else ""))["messages"][-1]
        assert msg["content"] == saved["content"] and msg["payload"]["error"] is saved["payload"]["error"] is True, (msg, saved)
        got, _, tail = msg["content"].rpartition("⚠️ ")
        assert tail == ev[-2]["message"], msg
        return got, msg["payload"], saved["payload"]

    paper, room, multi = f"/api/papers/{P}", f"/api/chats/{chat}", {"question": "차이는?"}
    try:
        # 덜 온 근거 표시는 뺀다. 받은 글이 없거나 근거 표시뿐이면 전처럼 오류 한 줄
        assert ask(paper, explain, "받은 글 [[s2]]. 다음 [[s")[0] == "받은 글 [[s2]]. 다음\n\n"
        assert ask(paper, explain, "[[s2]]")[0] == ask(room, multi, " ")[0] == ""
        got, now, saved = ask(room, multi, "받은 글 [[P1: s2, P9:s1]]. 다음 [[P1:s")
        assert got == "받은 글 [[P1:s2]]. 다음\n\n" and list(now["cites"]) == list(saved["cites"]) == ["1:s2"], (got, now)
        # 앞 대화로 다시 보낼 때는 전처럼 뺀다
        again = ai.questions._cc_history_text(server.state.storage, P) + ai.multi_chat.multi_history_text(server.state.storage.get_chat_messages(chat))
        assert "받은 글" not in again and why not in again, again
        call("PUT", "/api/settings", {"engine": "api"})
        got, now, saved = ask(paper, explain, "받은 글.")
        assert got == "받은 글.[[c:1]]\n\n" and now["citations"] == saved["citations"] and now["citations"][0]["quote"] == "시험 근거", (got, now)
        assert rows("SELECT * FROM ai_cache") == cached  # 반쪽 답은 다음에 다시 쓰지 않는다
    finally:
        fake_ai.reply, fake_ai._Claude._run, fake_ai._sse = real
        del os.environ["ANTHROPIC_API_KEY"]
        call("PUT", "/api/settings", {"engine": "claude_code"})
    call("DELETE", f"{paper}/messages")
    call("DELETE", room)


def retry_cut_chat():
    """여러 논문 대화의 다시 보내기: 연결이 끊겨 '(중단됨)'으로 저장된 답이나 답 없이 남은 질문도 바꾼다(같은 질문이 두 번 남지 않게)"""
    chat, st = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]["id"], server.state.storage
    shown = lambda: [(m["role"], m["content"]) for m in call("GET", f"/api/chats/{chat}")["messages"]]  # noqa: E731
    ask = lambda q, **k: call("POST", f"/api/chats/{chat}/ask", {"question": q, **k})  # noqa: E731
    for stopped in (True, False):
        ask("앞 질문")
        before = shown()
        st.add_chat_message(chat, "user", "차이는?", {})
        if stopped:
            st.add_chat_message(chat, "assistant", "받은 글\n\n> (중단됨)", {"stopped": True})
        ask("차이는?", retry=True)
        assert shown()[:-1] == [*before, ("user", "차이는?")] and "정해진" in shown()[-1][1], shown()
    # 다른 질문이거나 다시 보내기가 아니면 지우지 않는다
    st.add_chat_message(chat, "user", "남은 질문", {})
    before = shown()
    ask("다른 질문", retry=True)
    st.add_chat_message(chat, "user", "남은 질문", {})
    ask("남은 질문")
    assert shown()[: len(before)] == before and len(shown()) == len(before) + 5
    call("DELETE", f"/api/chats/{chat}")


def lost_connection():
    """서버가 답 조각을 보내지 못하고 있을 때 연결이 끊겨도(느린 연결) 바로 정리한다: 받은 글은 '(중단됨)'으로 남고, claude 실행이 꺼지고,
    '다시 분석'이 계속 막히지 않는다. 쓰레기 수집이 우연히 치워 주는 것에 기대지 않는지 보려고 꺼 둔다"""
    chat = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]["id"]
    st, killed = server.state.storage, []
    pieces, reply, kill, delay = fake_ai._pieces, fake_ai.reply, fake_ai._Claude.kill, fake_ai._opt["delay"]

    async def lose(path, body, last):
        """last: 이 말이 든 조각을 보내다가 막히고 끊긴다"""
        asked, stuck = [json.dumps(body).encode()], asyncio.Event()

        async def receive():
            if asked:
                return {"type": "http.request", "body": asked.pop(), "more_body": False}
            await stuck.wait()
            await asyncio.sleep(0.1)  # 그 사이 다음 조각이 막힌 보내기 뒤에 선다(답 만드는 함수는 yield에서 멈춰 있다)
            return {"type": "http.disconnect"}

        async def send(m):
            if last in m.get("body", b"").decode():
                stuck.set()
                await asyncio.sleep(0.3)  # uvicorn도 끊긴 것을 안 뒤에 막혔던 보내기를 푼다

        headers = [(b"host", LOCAL[7:].encode()), (b"x-paperlens", b"1"), (b"content-type", b"application/json")]
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "POST", "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", config.PORT)}
        await asyncio.wait_for(server.app(scope, receive, send), 10)

    fake_ai._pieces, fake_ai._opt["delay"] = lambda text: [f"글{i} " for i in range(300)], 0.01
    fake_ai._Claude.kill = lambda self: killed.append(self) or kill(self)
    gc.collect()
    gc.disable()
    try:
        for path, body, last, saved in (
            (f"/api/papers/{P}/ask", {"action": "ask", "question": "무엇인가요?"}, "글5 ", lambda: st.get_messages(P)[-1]),
            (f"/api/papers/{P}/ask", {"action": "translate", "selection": {"text": "Alpha lost", "page": 1, "segIds": ["s2"]}}, "글5 ", lambda: st.get_messages(P)[-1]),
            (f"/api/chats/{chat}/ask", {"question": "차이는?"}, "글5 ", lambda: st.get_chat_messages(chat)[-1]),
        ):
            killed.clear()
            c.portal.call(lose, path, body, last)
            assert not server.state.asking[P] and not server.state.asking[Q], (path, dict(server.state.asking))
            m = saved()
            assert m["role"] == "assistant" and m["payload"].get("stopped") and m["content"].startswith("글0 글1 ") and m["content"].endswith(i18n.msg("ask.stopped")), (path, m)
            until(lambda: killed, "claude 실행 끄기")
        # 오류를 알리다가 끊겨도 까닭이 남는다
        fake_ai._pieces, fake_ai.reply = pieces, lambda *a, **k: " "
        for path, body, saved in ((f"/api/papers/{P}/ask", {"action": "ask", "question": "빈 답?"}, lambda: st.get_messages(P)[-1]), (f"/api/chats/{chat}/ask", {"question": "빈 답?"}, lambda: st.get_chat_messages(chat)[-1])):
            c.portal.call(lose, path, body, i18n.msg("ai.empty"))
            assert not server.state.asking[P] and saved()["payload"].get("error") and i18n.msg("ai.empty") in saved()["content"], (path, saved())
    finally:
        gc.enable()
        fake_ai._pieces, fake_ai.reply, fake_ai._Claude.kill, fake_ai._opt["delay"] = pieces, reply, kill, delay
    with held_analysis() as (started, gate):
        gate.set()
        assert job(call("POST", f"/api/papers/{P}/reanalyze?force=true")["job"])["status"] == "done"
    call("DELETE", f"/api/papers/{P}/messages")
    call("DELETE", f"/api/chats/{chat}")


def changed_while_waiting():
    """AI를 기다리는 사이 다시 분석이 문단 번호를 바꿨으면 짝인 번역 글을 옛 번호로 저장하지 않는다. 지운 논문·대화에 뒤늦게 온 답은 남기지 않는다"""
    from concurrent.futures import ThreadPoolExecutor

    from paperlens.ai import pairs

    st, url = server.state.storage, f"/api/papers/{P}"
    real, asked, go = (pairs.find_ko_pair, pairs.find_en_pair), threading.Event(), threading.Event()

    async def held_ko(storage, pid, en, ko, excerpt, settings):
        asked.set()
        while not go.is_set():
            await asyncio.sleep(0.02)
        return ko

    async def held_en(storage, pid, en, ko, excerpt, settings):
        await held_ko(storage, pid, en, ko, excerpt, settings)
        return en

    segs = {s["id"]: s for s in st.load_structure(P)["segments"]}
    st.save_translations(P, [(i, ai.texts.src_hash(s), f"{i} 부분만의 글이다.", "sonnet", "") for i, s in segs.items()], "ko")  # 문단마다 다른 글
    hl = call("POST", f"{url}/marks", {"kind": "hl", "page": 1, "x": 0.2, "y": 0.15, "rects": [[1, 0.2, 0.14, 0.5, 0.16]], "quote": "Alpha study"})["mark"]["id"]
    on = next(b["seg"] for b in st.load_structure(P)["blocks"] if b["bbox"][1] == 108)
    ul = call("POST", f"{url}/marks", {"kind": "ul", "page": 1, "x": 0.2, "y": 0.15, "ko": [{"seg": on, "q": "부분만의"}], "quote": "부분만의"})["mark"]["id"]
    pairs.find_ko_pair, pairs.find_en_pair = held_ko, held_en
    try:
        with held_analysis() as (_started, gate), ThreadPoolExecutor(1) as pool:
            gate.set()
            for again in (True, False):
                for mid, path, key in ((hl, "ko-pair", "koPair"), (ul, "en-pair", "enPair")):
                    asked.clear()
                    go.clear()
                    got = pool.submit(call, "POST", f"{url}/marks/{mid}/{path}")
                    assert asked.wait(10)
                    if again:
                        assert job(call("POST", f"{url}/reanalyze?force=true")["job"])["status"] == "done"
                    go.set()
                    pair = got.result(20)["mark"].get(key)
                    if key == "enPair":  # PDF 위의 자리라 번호가 바뀌어도 그대로 맞는다
                        assert pair and pair[0][0] == 1 and 0.13 < pair[0][2] < 0.25, pair
                    elif again:
                        assert pair is None, pair
                    else:
                        tr = st.get_translations(P, "ko")
                        assert pair and all(k["q"] == ai.texts.KO_SKIP_RE.sub("", tr[k["seg"]]["ko"]) for k in pair), pair
    finally:
        pairs.find_ko_pair, pairs.find_en_pair = real
    # 답을 받는 중에 지움
    gone = st.add_paper(pdf("Gone study"), "gone.pdf")[0]["id"]
    st.save_structure(gone, st.load_structure(P))
    st.update_paper(gone, title="Gone study", pages=2, status="ready", analysis_version=common.ANALYSIS_VERSION)
    chat = call("POST", "/api/chats", {"papers": [P, Q]})["chat"]["id"]
    fake_ai._opt["delay"] = 0.3
    try:
        with ThreadPoolExecutor(1) as pool:
            for path, body, drop, table in (
                (f"/api/papers/{gone}/ask", {"action": "ask", "question": "무엇인가요?"}, f"/api/papers/{gone}", "messages WHERE paper_id"),
                (f"/api/chats/{chat}/ask", {"question": "차이는?"}, f"/api/chats/{chat}", "chat_messages WHERE chat_id"),
            ):
                got = pool.submit(call, "POST", path, body)
                until(lambda: +server.state.asking, "답을 받는 중")
                call("DELETE", drop)
                assert events(got.result(20))[-1]["type"] == "done"
                assert not rows(f"SELECT role FROM {table}=?", drop.rsplit("/", 1)[1]), table
    finally:
        fake_ai._opt["delay"] = 0.0


def asked_once():
    """못 읽은 수식과 빈 용어 목록도 기억해 다시 묻지 않는다. 오류·빈 답·꼴이 어긋난 답은 기억하지 않고, 다시 번역(용어)·다시 분석(둘 다)하면 다시 묻는다"""
    st, reply, run = server.state.storage, fake_ai.reply, fake_ai._Claude._run
    pid = st.add_paper(pdf("Math study"), "math.pdf")[0]["id"]
    s = st.load_structure(P)
    for x in s["segments"]:
        x["text"] = x["plain"] = "Math study value " + "□ and □" * (x["kind"] == "text") + x["id"]
        x["ub"] = [[1, 72, 110, 80, 122], [1, 90, 110, 98, 122]] if x["kind"] == "text" else []
    st.save_structure(pid, s)
    st.update_paper(pid, title="Math study", pages=2, status="ready", analysis_version=common.ANALYSIS_VERSION)
    said, asked = {"ocr": "1\t?\n2\tx_{1}", "terms": "NONE"}, []

    def fake(system, user, images=0):
        kind = "ocr" if system.startswith("You transcribe") else "terms" if "terminology list" in system else ""
        if not kind:
            return reply(system, user, images)
        asked.append((kind, images))
        return said[kind]

    def limited(self):
        list(run(self))
        yield json.dumps({"type": "result", "is_error": True, "result": "You've hit your session limit"}).encode() + b"\n"

    def times(kind, fn, n):
        asked.clear()
        fn()
        assert sum(k == kind for k, _ in asked) == n, (kind, n, asked)
        return asked

    ask = lambda: events(call("POST", f"/api/papers/{pid}/ask", {"action": "ask", "question": "무엇인가요?", "selection": {"text": "value", "page": 1, "segIds": ["s2"]}}))  # noqa: E731

    def translate(force=False, status="done"):
        call("DELETE", f"/api/papers/{pid}/translations")
        assert job(call("POST", f"/api/papers/{pid}/translate", {"force": force})["job"])["status"] == status

    def again():
        with held_analysis() as (_started, gate):
            gate.set()
            assert job(call("POST", f"/api/papers/{pid}/reanalyze?force=true")["job"])["status"] == "done"

    fake_ai.reply = fake
    try:
        # 오류와 빈 답은 '없음'이 아니다
        fake_ai._Claude._run = limited
        times("ocr", ask, 1)
        times("terms", lambda: translate(status="error"), 1)
        fake_ai._Claude._run = run
        blank, said = said, {"ocr": " ", "terms": " "}
        times("ocr", ask, 1)
        times("terms", translate, 1)
        for bad in ("I'm sorry, but I can't help with that.", "| model | 모델 |", "model: 모델", "None of the terms vary."):  # 거절·꼴이 어긋난 답
            said = {"ocr": bad, "terms": bad}
            times("ocr", ask, 1)
            times("terms", translate, 1)
        for bad in ("1\t", "1.  ", "1: $$", "2\tx_{1}"):  # 첫 그림은 번호 뒤가 비었거나 답에서 빠졌다
            said = {**blank, "ocr": bad}
            times("ocr", ask, 1)
        said = blank
        assert times("ocr", ask, 1) == [("ocr", 1)], asked
        times("ocr", ask, 0)
        times("terms", translate, 1)
        times("terms", translate, 0)
        times("terms", lambda: translate(force=True), 1)
        again()
        assert times("ocr", ask, 1) == [("ocr", 1)], asked  # 읽은 수식은 다시 묻지 않는다
        times("terms", translate, 1)
        said["terms"] = "model => 모델"
        times("terms", lambda: translate(force=True), 1)
        times("terms", lambda: translate(force=True), 0)
    finally:
        fake_ai.reply, fake_ai._Claude._run = reply, run
    call("DELETE", f"/api/papers/{pid}")


def other_language():
    """번역·요약이 도는 중에 출력 언어를 바꾸면 새 언어의 화면에는 옛 언어 작업이 안 보이고, 시작을 누르면 옛 것이 멈추고 새 언어로 돈다(된 번역은 남는다)"""
    url, st = f"/api/papers/{P}", server.state.storage
    speak = lambda lang: call("PUT", "/api/settings", {"outputLanguage": lang})  # noqa: E731
    seen = lambda kind: [(j["id"], j["status"]) for j in call("GET", url)["jobs"] if j["kind"] == kind and j["status"] == "running"]  # noqa: E731
    for lang in ("ko", "en"):
        st.clear_translations(P, lang)
    first = st.load_structure(P)["segments"][0]
    st.x("DELETE FROM summaries WHERE paper_id=?", (P,))
    try:
        for kind, path, get in (("translate", f"{url}/translate", f"{url}/translations"), ("summary", f"{url}/summary", f"{url}/summary")):
            speak("ko")
            fake_ai._opt["delay"] = 0.2
            old = call("POST", path, {})["job"]
            assert old["lang"] == "ko" and seen(kind) == [(old["id"], "running")] and call("POST", path, {})["job"]["id"] == old["id"]
            if kind == "translate":  # 한 문단은 됐다
                st.save_translations(P, [(first["id"], ai.texts.src_hash(first), "먼저 된 번역이다.", "sonnet", "")], "ko")
            speak("en")
            assert not seen(kind) and call("GET", get)["job"] is None  # 새 언어로는 아직 시작하지 않았다
            # 설정이 바뀐 줄 모르는 다른 창은 제 언어를 실어 불러 제 작업을 끝까지 본다
            assert old["id"] in [j["id"] for j in call("GET", url + "?lang=ko")["jobs"]] and call("GET", get + "?lang=ko")["job"]["id"] == old["id"]
            assert call("POST", path, {"lang": "ko"})["job"]["id"] == old["id"]
            assert [j["id"] for p in call("GET", "/api/papers")["papers"] if p["id"] == P for j in p["jobs"]] == [old["id"]]  # 서재에는 보인다
            call("POST", f"{url}/reanalyze", status=409)
            if kind == "translate":
                call("DELETE", get)  # 이 언어의 번역만 지운다: 다른 언어의 작업은 그대로
                assert server.state.jobs.jobs[old["id"]].status == "running" and not server.state.jobs.jobs[old["id"]].cancelled
            new = call("POST", path, {})["job"]
            assert new["id"] != old["id"] and new["lang"] == "en" and call("POST", path, {})["job"]["id"] == new["id"], (old, new)
            assert seen(kind) == [(new["id"], "running")] and call("GET", get)["job"]["id"] == new["id"]
            fake_ai._opt["delay"] = 0.0
            assert job(new)["status"] == "done"
            until(lambda: server.state.jobs.jobs[old["id"]].status == "cancelled", "옛 언어 작업 멈춤")
            assert not seen(kind)
        assert len(st.get_translations(P, "en")) == st.load_structure(P)["stats"]["translatableSegments"]
        assert st.get_translations(P, "ko")[first["id"]]["ko"] == "먼저 된 번역이다."
        assert st.get_summary(P, "en") and not st.get_summary(P, "ko")
    finally:
        fake_ai._opt["delay"] = 0.0
        speak("ko")


def import_address():
    """주소로 가져오기: 한글이 든 주소를 인코딩하고, 내부 주소는 이름을 풀어 본 뒤에·넘겨질 때마다 막고, 확인한 주소로만 잇는다. 프록시도 된다"""
    get = lambda url, status=200: call("POST", "/api/papers/import-url", {"url": url}, status)  # noqa: E731
    blocked = i18n.msg("import.blocked_url")
    with fake_net(pdf("Imported again")) as (asked, dns, went):
        # 한글 주소: 경로·검색어는 퍼센트, 도메인은 퓨니코드. 이미 인코딩한 것은 그대로
        dns["xn--bj0bj06e.xn--3e0b707e"] = ["93.184.216.35"]
        for url, sent, name in (
            ("http://example.org/논문/한글 글.pdf?이름=값&a=%20b#끝", "//example.org/%EB%85%BC%EB%AC%B8/%ED%95%9C%EA%B8%80%20%EA%B8%80.pdf?%EC%9D%B4%EB%A6%84=%EA%B0%92&a=%20b", "한글 글.pdf"),
            ("http://example.org/%EB%85%BC문%2F100%.pdf", "//example.org/%EB%85%BC%EB%AC%B8%2F100%25.pdf", "100%.pdf"),
            ("http://example.org/a(1)_[x]~b;v=1,2/c+d.pdf?q=a+b:c/d", "//example.org/a(1)_[x]~b;v=1,2/c+d.pdf?q=a+b:c/d", "c+d.pdf"),
            ("http://한글.한국:8080/a.pdf", "//xn--bj0bj06e.xn--3e0b707e:8080/a.pdf", "a.pdf"),
        ):
            got = get(url)
            assert asked[-1] == sent and got["paper"]["filename"] == name, (url, asked[-1], got["paper"]["filename"])
            job(got["job"])
            call("DELETE", f"/api/papers/{got['paper']['id']}")
        for url in ("http://한글..한국/a.pdf", "http://example.org:x/a.pdf", "http://:80/a.pdf"):
            assert get(url, 400)["error"] == i18n.msg("import.need_url"), url
        # 푼 주소가 하나라도 내부 것이면 잇지 않는다
        for i, ips in enumerate((["10.0.0.5"], ["172.16.3.4"], ["93.184.216.34", "192.168.0.9"], ["169.254.169.254"], ["100.64.1.2"], ["224.0.0.1"], ["255.255.255.255"], ["::1"], ["::"], ["fe80::1"], ["fd00::1"], ["fec0::1"], ["ff0e::1"],
                                ["::ffff:127.0.0.1"], ["::127.0.0.1"], ["64:ff9b::10.0.0.5"], ["2002:7f00:1::"], ["2001:0:1::1"])):
            dns[f"in{i}.example"] = ips
            asked.clear(), went.clear()
            for url in (f"http://in{i}.example/a.pdf", f"http://example.org/to?http://in{i}.example/a.pdf"):
                assert get(url, 400)["error"] == blocked, (url, ips)
            assert went == ["93.184.216.34"] and len(asked) == 1, (ips, went, asked)
        for url in ("http://10.0.0.5/a.pdf", "http://127.0.0.1:8765/api/papers", "http://[::ffff:10.0.0.5]/a.pdf", "http://ｌｏｃａｌｈｏｓｔ/a.pdf"):
            assert get(url, 400)["error"] == blocked and get("http://example.org/to?" + url, 400) and went == ["93.184.216.34"] * len(went), url
        asked.clear()
        assert "error" in get("http://example.org/to?ftp://in0.example/a.pdf", 400) and len(asked) == 1  # http가 아닌 곳으로 넘어가지 않는다
        # 확인할 때와 이을 때 다른 주소를 주는 이름(DNS 리바인딩): 한 번만 풀어 그 주소로 잇는다
        dns["flip.example"] = [["93.184.216.36"], ["127.0.0.1"]]
        went.clear()
        got = get("http://flip.example/a.pdf")
        assert went == ["93.184.216.36"] and dns["flip.example"] == [["127.0.0.1"]] and got["created"], (went, dns["flip.example"])
        # 되는 곳: 다른 공개 주소로 넘김, NAT64(IPv6만 있는 망), 이름을 가짜 주소로 푸는 VPN
        dns.update({"six.example": ["64:ff9b::5db8:d822"], "vpn.example": ["198.18.0.7"]})
        for url in ("http://example.org/to?http://arxiv.org/pdf/1", "https://six.example/a.pdf", "http://vpn.example/a.pdf"):
            assert get(url)["created"] is False, url
        # 프록시를 쓰면 프록시(내부 주소여도)로 잇고, 이름은 프록시가 푼다. 내부 주소를 넘겨 달라고 하지는 않는다
        urllib.request.getproxies = lambda: {"http": "http://127.0.0.1:3128"}
        went.clear(), asked.clear()
        assert get("http://only-proxy-knows.example/a.pdf")["created"] is False
        assert went == ["127.0.0.1"] and asked == ["http://only-proxy-knows.example/a.pdf"], (went, asked)
        urllib.request.getproxies = lambda: {"http": "http://127.0.0.1:3128", "https": "http://127.0.0.1:3128"}
        # 이 PC에서는 못 푸는데 프록시는 내부 주소로 읽을 수 있는 꼴: 퍼센트로 적은 호스트, 네 숫자가 아닌 IP
        odd = ("//%31%32%37.0.0.1:8/a.pdf", "//%69n0.example/a.pdf", "//127.0.0.1%3A8/a.pdf", "//2130706433/a.pdf", "//0x7f000001/a.pdf", "//127.1/a.pdf", "//0177.0.0.1/a.pdf", "//127.0.0.0x1/a.pdf", "//127.0.0.1./a.pdf")
        for url in ("http://10.0.0.5/a.pdf", "http://in0.example/a.pdf", "http://localhost/a.pdf", *(f"{s}:{x}" for s in ("http", "https") for x in odd)):
            assert get(url, 400)["error"] == blocked and len(went) == 1, (url, went)
        assert get("http://93.184.216.34/a.pdf")["created"] is False and get("http://a4.7up.example/a.pdf")["created"] is False
        for url in ("http:" + x for x in odd):  # 넘겨질 때도
            went.clear()
            assert get("http://example.org/to?" + url, 400)["error"] == blocked and went == ["127.0.0.1"], (url, went)
        call("DELETE", f"/api/papers/{got['paper']['id']}")


# ---- Vision LLM 모드 ----

SCAN_BOXES = [[70, 60, 300, 88, "heading", 0.95], [70, 100, 530, 330, "text", 0.97], [70, 350, 530, 640, "text", 0.96]]


def scan(name: str, pages: int = 3) -> bytes:
    """글자 없이 쪽 그림만 있는 PDF(스캔본)"""
    out = pymupdf.open()
    with pymupdf.open(stream=pdf(name, pages), filetype="pdf") as src:
        for p in src:
            q = out.new_page(width=600, height=800)
            q.insert_image(q.rect, pixmap=p.get_pixmap(dpi=72))
    return out.tobytes()


@contextlib.contextmanager
def scanned_pages():
    """스캔 쪽의 상자는 정해 주고(레이아웃 모델의 판단에 흔들리지 않게), 쪽을 하나씩 차례로 읽는다.
    yield: (상자를 찾은 쪽 번호들, 답(글) → 바꾼 답을 넣는 자리). 답 바꾸기: say[쪽] = 함수(가짜 답), limit(한도 오류), error(그 밖의 오류)"""
    from paperlens.ai import vision
    from paperlens.analysis import layout_model

    real, run, parallel, wait = layout_model.detect, fake_ai._Claude._run, vision.PARALLEL, vision.BUSY_WAIT
    reading, say = [], {}

    def detect(page, *a):
        if page.get_text().strip():
            return real(page, *a)
        reading.append(page.number + 1)
        return [list(b) for b in SCAN_BOXES]

    def answer(self):
        lines = list(run(self))
        how = say.get(reading[-1]) if say and reading else None  # say를 채운 동안에는 Vision 호출만 나간다
        if how in ("limit", "error"):
            text = "You've hit your session limit" if how == "limit" else "Something broke"
            lines = [json.dumps({"type": "result", "is_error": True, "result": text}).encode() + b"\n"]
        elif how:
            got = how("".join(json.loads(x)["event"]["delta"]["text"] for x in lines if b'"text_delta"' in x))
            lines = [lines[0], *[x for x in lines if b'"type": "result"' in x]]
            done = json.loads(lines[-1])
            lines[-1] = json.dumps({**done, "result": got}, ensure_ascii=False).encode() + b"\n"
            lines.insert(1, json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": got}}}).encode() + b"\n")
        yield from lines

    layout_model.detect, fake_ai._Claude._run, vision.PARALLEL, vision.BUSY_WAIT = detect, answer, 1, 0
    try:
        yield reading, say
    finally:
        fake_ai._opt["delay"] = 0.0
        until(lambda: not server.state.jobs.busy(), "작업 끝")
        layout_model.detect, fake_ai._Claude._run, vision.PARALLEL, vision.BUSY_WAIT = real, run, parallel, wait


def unreadable(*nums):
    """가짜 답에서 그 번호의 조각만 못 읽은 것으로"""
    return lambda text: "\n".join(f"<<<{n}>>>\n" + ("[[?]]" if int(n) in nums else body.strip()) for n, body in zip(*[iter(re.split(r"<<<(\d+)>>>", text)[1:])] * 2))


def vision_urls():
    url = lambda pid: f"/api/papers/{pid}"  # noqa: E731
    return (
        lambda pid: call("GET", f"{url(pid)}/vision"),
        lambda pid: call("GET", url(pid))["paper"],
        lambda pid, status=200, **body: call("POST", f"{url(pid)}/vision", body, status),
        lambda pid: (DATA / "papers" / pid / "structure.json").read_text(encoding="utf-8"),
    )


def vision_mode():
    from paperlens.ai import vision

    info, paper, start, struct = vision_urls()
    url = lambda pid: f"/api/papers/{pid}"  # noqa: E731
    saved = lambda pid: json.loads((DATA / "papers" / pid / "vision.json").read_text(encoding="utf-8"))  # noqa: E731
    meta = lambda pid: json.loads((DATA / "papers" / pid / "structure.meta.json").read_text(encoding="utf-8"))  # noqa: E731
    decline = lambda pid, on, status=200: call("POST", f"{url(pid)}/vision/decline", {"on": on}, status)  # noqa: E731
    again = lambda pid, q="force=true": job(call("POST", f"{url(pid)}/reanalyze?{q}")["job"])  # noqa: E731

    def add(name: str, pages: int = 3) -> str:
        got = call("POST", "/api/papers", files={"file": (f"{name}.pdf", scan(name, pages), "application/pdf")})
        assert job(got["job"])["status"] == "done"
        return got["paper"]["id"]

    with scanned_pages() as (reading, say):
        # 감지: 스캔본은 묻고, 정상 논문에는 칸이 아예 없다
        S = add("Scan one")
        listed = {p["id"]: p for p in call("GET", "/api/papers")["papers"]}
        assert paper(S)["vision"] == listed[S]["vision"] == "ask" and "vision" not in listed[P] and "vision" not in paper(P)
        assert "badPages" not in meta(P) and "restoredPages" not in meta(P) and meta(S)["badPages"] == {"1": "scan", "2": "scan", "3": "scan"}
        none = {"state": "none", "pages": [], "why": {}, "done": 0, "failed": 0, "estimate": {"calls": 0, "minutes": 0, "tokens": 0}, "job": None}
        assert info(P) == none
        ask = {"state": "ask", "pages": [1, 2, 3], "why": {"1": "scan", "2": "scan", "3": "scan"}, "done": 0, "failed": 0, "estimate": vision.estimate(3), "job": None}
        assert info(S) == ask and ask["estimate"]["calls"] == 6
        # 거절은 기억하고 풀 수 있다
        assert decline(S, True) == {"ok": True} and paper(S)["vision"] == info(S)["state"] == "declined"
        assert decline(S, False) == {"ok": True} and info(S)["state"] == "ask"
        decline(S, True)
        assert decline(P, True, 400) == {"error": i18n.msg("vision.not_needed")}
        # 틀린 요청, 겹치는 일
        assert start(P, 400) == {"error": i18n.msg("vision.not_needed")}
        for bad in ([9], [0], [], "1", [True], [1.0], [1, "2"], 1):
            assert start(S, 400, pages=bad) == {"error": i18n.msg("vision.bad_pages")}, bad
        server.state.asking[S] += 1
        assert start(S, 409) == {"error": i18n.msg("vision.ai_busy")}
        server.state.asking[S] -= 1
        with held_analysis() as (started, gate):
            j = call("POST", f"{url(P)}/reanalyze?force=true")["job"]
            assert started.wait(10) and start(P, 409) == {"error": i18n.msg("paper.analyzing")}
            call("POST", f"/api/jobs/{j['id']}/cancel")
        assert info(S)["state"] == "declined" and not rows("SELECT 1 FROM usage_log WHERE task='vision'")

        # 한도 오류: 읽은 쪽은 남고 분석에는 넣지 않는다
        say[2] = "limit"
        got = job(start(S)["job"])
        assert got["status"] == "error" and "session limit" in got["error"] and got["kind"] == "vision", got
        now = info(S)
        assert (now["state"], now["done"], now["estimate"]) == ("partial", 1, vision.estimate(2)) and paper(S)["vision"] == "partial", now
        assert list(saved(S)["pages"]) == ["1"] and saved(S)["pending"] == ["1"] and saved(S)["declined"] is False and saved(S)["model"] == "sonnet"
        assert "Piece" not in struct(S) and cell("SELECT COUNT(*) FROM usage_log WHERE paper_id=? AND task='vision'", S) >= 1
        say.clear()

        # 늘 못 읽히는 쪽이 있어도 전에 읽고 못 넣은 쪽은 분석까지 간다. 진행 숫자는 읽은 쪽만
        K = add("Scan stuck")
        say.update({2: unreadable(1, 2, 3), 3: "limit"})
        assert job(start(K, translate=False)["job"])["status"] == "error" and saved(K)["pending"] == ["1"]
        got = job(start(K, translate=False, pages=[2])["job"])
        assert got["status"] == "done" and (got["done"], got["total"]) == (0, 1) and "Piece" in struct(K) and saved(K)["pending"] == [], got
        say.clear()

        # 도는 동안: 다시 누르면 같은 작업, 문단 번호를 쓰는 것과 다시 분석은 409. 그만두면 읽은 쪽이 남는다
        fake_ai._opt["delay"] = 0.3
        j = start(S)["job"]
        assert (j["kind"], j["status"], j["lang"]) == ("vision", "running", "") and start(S)["job"]["id"] == j["id"]
        running = {"error": i18n.msg("vision.running")}
        for path, body in (("translate", {}), ("summary", {}), ("ask", {"action": "ask", "question": "무엇?"}), ("reanalyze", None), ("vision/decline", {"on": True})):
            assert call("POST", f"{url(S)}/{path}", body, 409) == running, path
        assert info(S)["job"]["id"] == j["id"] and [x["kind"] for x in next(p for p in call("GET", "/api/papers")["papers"] if p["id"] == S)["jobs"]] == ["vision"]
        until(lambda: server.state.jobs.jobs[j["id"]].done >= 2, "둘째 쪽")  # (도는 동안 vision.json을 읽으면 윈도우에서 바꿔치기와 겹쳐 거절될 수 있다)
        assert server.state.jobs.jobs[j["id"]].total == 3
        call("POST", f"/api/jobs/{j['id']}/cancel")
        assert job(j)["status"] == "cancelled" and sorted(saved(S)["pages"]) == ["1", "2"] and "Piece" not in struct(S)
        fake_ai._opt["delay"] = 0.0
        # 일부만 읽은 채 다시 분석하면 읽은 쪽은 들어간다
        assert again(S)["status"] == "done" and "Piece" in struct(S) and meta(S)["restoredPages"] == [1, 2]
        assert (info(S)["state"], info(S)["done"], saved(S)["pending"]) == ("partial", 2, [])

        # 이어 하기: 없는 쪽만 읽고, 다시 분석한 뒤 번역까지 잇는다
        reading.clear()
        got = job(start(S)["job"])
        assert got["status"] == "done" and reading == [3], (got, reading)
        tr = got["result"].pop("translate")
        assert got["result"] == {"pages": 3, "failed": 0, "lost": 0} and tr and got["done"] == got["total"] == 3, got
        assert job({"paperId": S, "id": tr, "kind": "translate"})["status"] == "done"
        t = call("GET", f"{url(S)}/translations")
        assert t["total"] > 0 and t["translated"] == t["total"], t
        now = info(S)
        assert (now["state"], now["done"], now["pages"], now["estimate"]["calls"]) == ("done", 3, [1, 2, 3], 0) and paper(S)["vision"] == "done", now
        assert meta(S)["restoredPages"] == [1, 2, 3] and "badPages" not in meta(S) and saved(S)["pending"] == []
        # 다시 분석(보통, 최신 모델)해도 글과 번역이 남는다
        for q in ("force=true", "latest=true"):
            done = again(S, q)
            assert done["status"] == "done" and not done["result"].get("lost") and "Piece" in struct(S), done
            assert call("GET", f"{url(S)}/translations")["translated"] == t["total"]

        # 한 쪽만의 실패는 넘어가고, 번역하지 않기를 고를 수 있다
        S2 = add("Scan two")
        say[2] = "error"
        got = job(start(S2, translate=False)["job"])
        assert got["status"] == "done" and got["result"] == {"pages": 2, "failed": 0, "lost": 0, "translate": None}, got
        assert (info(S2)["state"], info(S2)["done"]) == ("partial", 2) and "Piece" in struct(S2)
        # 못 읽은 조각이 든 쪽은 다시 읽고, 그때 못 읽은 것이 전에 읽은 글을 덮지 않는다
        say[2] = unreadable(3)
        got = job(start(S2, translate=False, pages=[2])["job"])
        assert got["result"]["failed"] == 1 and (info(S2)["state"], info(S2)["failed"], info(S2)["done"]) == ("partial", 1, 2), got
        say[2] = unreadable(2)
        reading.clear()
        got = job(start(S2, translate=False)["job"])
        assert got["result"]["failed"] == 0 and reading == [2] and info(S2)["state"] == "done", (got, info(S2))
        assert [u["st"] for u in saved(S2)["pages"]["2"]["units"]] == ["ok"] * 3
        say.clear()
        # 원문이 출력 언어와 같으면 번역하지 않는다. 다 읽혀 있으면 AI를 부르지 않는다
        calls = cell("SELECT COUNT(*) FROM usage_log WHERE paper_id=? AND task='vision'", S2)
        got = job(start(S2, lang="en")["job"])
        assert got["result"]["translate"] is None and calls == cell("SELECT COUNT(*) FROM usage_log WHERE paper_id=? AND task='vision'", S2), got
        assert not rows("SELECT 1 FROM translations WHERE paper_id=?", S2)

        # 잇달아 실패하면 멈춘다. 하나도 못 읽었으면 '완료'가 아니다
        S3 = add("Scan three", 5)
        say.update({n: "error" for n in range(1, 6)})
        reading.clear()
        got = job(start(S3)["job"])
        assert got["status"] == "error" and reading == [1, 2, 3, 4], (got, reading)
        say[1] = unreadable(1, 2, 3)
        got = job(start(S3, pages=[1])["job"])
        assert got["status"] == "error" and got["error"] == i18n.msg("ai.empty") and info(S3)["state"] == "ask", got
        assert not saved(S3)["pages"] if (DATA / "papers" / S3 / "vision.json").exists() else True
        say.clear()

        # 한꺼번에 요약·번역: 아직 안 고른 논문은 실패가 아니라 까닭과 함께 건너뛴다
        skipped = [{"title": paper(S3)["title"], "error": i18n.msg("batch.needs_vision")}]
        for body, want in (({"ids": [S3]}, {"made": 0, "failed": [], "skipped": skipped}), ({"ids": [S3], "translate": True}, {"made": 0, "failed": [], "translated": 0, "skipped": skipped})):
            j = call("POST", "/api/summaries/batch", body)["job"]
            done = until(lambda: (b := call("GET", "/api/papers")["batch"])["id"] == j["id"] and b["status"] != "running" and b, "묶음 작업")
            assert done["result"] == want, done

        # 내 모델 파일이 없는 컴퓨터: 권하지 않고(vision 칸 없음) 묶음 작업도 건너뛰지 않는다
        from paperlens.analysis import layout_model

        real_dir, layout_model.DIR = layout_model.DIR, DATA
        try:
            assert "vision" not in paper(S3) and info(S3)["state"] == "none" and call("GET", "/api/papers")["papers"]
            j = call("POST", "/api/summaries/batch", {"ids": [S3]})["job"]
            done = until(lambda: (b := call("GET", "/api/papers")["batch"])["id"] == j["id"] and b["status"] != "running" and b, "묶음 작업")
            assert "skipped" not in done["result"], done
        finally:
            layout_model.DIR = real_dir

        # 조각을 못 읽는 쪽이 여럿 잇달아도 멈추지 않고 뒤의 쪽을 읽는다
        say.update({n: unreadable(1, 2, 3) for n in range(1, 5)})
        reading.clear()
        got = job(start(S3, translate=False)["job"])
        assert got["status"] == "done" and reading[:5] == [1, 2, 3, 4, 5], (got, reading)  # (뒤의 것은 분석이 못 읽은 쪽의 상자를 찾은 것)
        assert got["result"]["pages"] == 1 and (got["done"], got["total"]) == (1, 5), (got, reading)
        assert (info(S3)["state"], info(S3)["done"]) == ("partial", 1)
        # 일부만 읽은 뒤의 '나중에'는 partial보다 앞서고, 다시 시작하면 풀린다
        assert decline(S3, True) == {"ok": True} and info(S3)["state"] == paper(S3)["vision"] == "declined"
        assert job(start(S3, pages=[1])["job"])["status"] == "error" and info(S3)["state"] == "partial"
        say.clear()

        # 여러 쪽을 함께 읽어도 빠지는 쪽이 없다. 분석하는 동안 그만두어도 분석은 끝까지 한다
        from paperlens.analysis import analyze

        W = add("Scan wide", 5)
        real, started, gate = analyze.analyze_for, threading.Event(), threading.Event()
        analyze.analyze_for = lambda *a: started.set() or gate.wait(20) and real(*a)
        vision.PARALLEL, fake_ai._opt["delay"] = 3, 0.02
        try:
            j = start(W, translate=False)["job"]
            assert started.wait(30) and sorted(saved(W)["pages"]) == saved(W)["pending"] == ["1", "2", "3", "4", "5"]
            call("POST", f"/api/jobs/{j['id']}/cancel")
            assert job(j)["status"] == "cancelled" and cell("SELECT status FROM papers WHERE id=?", W) == "analyzing"
            gate.set()
            until(lambda: not server.state.jobs.active(W), "분석")
        finally:
            gate.set()
            analyze.analyze_for, vision.PARALLEL, fake_ai._opt["delay"] = real, 1, 0.0
        assert cell("SELECT status FROM papers WHERE id=?", W) == "ready" and "Piece" in struct(W) and info(W)["state"] == "done"

        # 깨진 vision.json: 다시 분석해도 전의 결과가 남고, 파일을 덮지 않는다. 서재 목록은 뜬다
        broken, before = DATA / "papers" / W / "vision.json", struct(W)
        unit = {"st": "ok", "lines": ["x"], "kind": "text", "box": 0}  # rows가 빠진 조각
        shapes = [{"pages": None}, {"pages": []}, {"pages": {"1": [1]}}, {"pages": {"1": {"boxes": [], "units": [None]}}},
                  {"pages": {"1": {"boxes": [], "units": [unit]}}}, {"pending": None}]
        for text in ("{broken", *map(json.dumps, shapes)):
            broken.write_text(text, encoding="utf-8")
            assert paper(W)["vision"] == "partial" and call("GET", "/api/papers")["papers"], text
            got = again(W)
            assert got["status"] == "error" and got["error"] == i18n.msg("vision.broken") and struct(W) == before, (text, got)
            assert cell("SELECT status FROM papers WHERE id=?", W) == "ready"
            assert start(W, 409) == decline(W, True, 409) == {"error": i18n.msg("vision.broken")}
            assert broken.read_text(encoding="utf-8") == text

        # 예전에 분석한 스캔본(bad_text 없이 scanned 경고만). 번역이 버려지면 새 결과를 쓰지 않고 알린다
        L, st = add("Scan old"), server.state.storage
        text = "An old sentence that the new reading does not have."
        seg = {"id": "s1", "kind": "text", "page": 1, "text": text, "plain": text, "translatable": True, "blocks": ["b1"]}
        old = st.load_structure(L)
        st.save_structure(L, {**old, "segments": [seg], "blocks": [{"id": "b1", "page": 1, "bbox": [70, 700, 540, 720], "seg": "s1", "kind": "text"}],
                              "warnings": [w for w in old["warnings"] if w["code"] == "scanned"], "stats": {**old["stats"], "translatableSegments": 1}})
        st.save_translations(L, [("s1", ai.texts.src_hash(seg), "예전 번역", "sonnet", "")], "ko")
        (DATA / "papers" / L / "structure.meta.json").write_text(json.dumps({"translatableSegments": 1, "sourceLang": "en"}), encoding="utf-8")
        assert paper(L)["vision"] == "ask" and meta(L)["badPages"] == {"1": "scan", "2": "scan", "3": "scan"} and meta(L)["translatableSegments"] == 1
        before = struct(L)
        got = job(start(L)["job"])
        assert got["status"] == "done" and got["result"] == {"pages": 3, "failed": 0, "lost": 1, "translate": None, "wanted": True}, got
        assert struct(L) == before and info(L)["state"] == "partial" and rows("SELECT ko FROM translations WHERE paper_id=?", L) == [("예전 번역",)]
        assert job(start(L, translate=False)["job"])["result"]["wanted"] is False
        assert again(L)["status"] == "done" and "Piece" in struct(L) and info(L)["state"] == "done"

        # 읽은 쪽을 처음 넣을 때(pending): 원문이 달라진 문단에 옮겨 담는 번역은 '이전 번역'(모든 언어), 글이 같은 문단은 그대로
        R = add("Scan redo")
        assert job(start(R)["job"])["status"] == "done"
        until(lambda: not server.state.jobs.busy(), "번역")
        tr = lambda: call("GET", f"{url(R)}/translations")  # noqa: E731
        changed, same = [s for s in st.load_structure(R)["segments"] if s["translatable"]][:2]

        def broken(pending: list):
            """저장된 분석의 한 문단을 끝에 '(4)'가 붙은 깨진 원문으로 되돌린다(번역의 '(4)'만 떼면 옮겨 담을 수 있는 차이)"""
            struct_ = st.load_structure(R)
            seg = next(s for s in struct_["segments"] if s["id"] == changed["id"])
            seg["text"] += " (4)"
            st.save_structure(R, struct_)
            for lang in ("ko", "ja"):
                st.save_translations(R, [(seg["id"], ai.texts.src_hash(seg), "옛 번역 (4)", "sonnet", "")], lang)
            st.save_vision(R, {**st.load_vision(R), "pending": pending})

        state_of = lambda lang="ko": (st.get_translations(R, lang)[changed["id"]]["ko"], tr()["items"][changed["id"]]["stale"], tr()["items"][same["id"]]["stale"])  # noqa: E731
        broken([])  # 보통 다시 분석은 전처럼 옮겨 담은 번역이 최신
        got = again(R, "")
        assert got["result"]["stale"] == 0 and state_of() == ("옛 번역", False, False), (got, state_of())
        broken(["1", "2", "3"])
        got = again(R, "")
        assert got["result"]["stale"] == 2 and state_of() == ("옛 번역", True, False) and st.load_vision(R)["pending"] == [], (got, state_of())
        assert st.get_translations(R, "ja")[changed["id"]]["hash"] == "" and tr()["translated"] == tr()["total"] - 1
        assert again(R, "")["result"]["stale"] == 0 and state_of() == ("옛 번역", True, False)  # 두 번째 보통 다시 분석에서는 달라지지 않는다
        assert job(call("POST", f"{url(R)}/translate", {})["job"])["status"] == "done" and tr()["translated"] == tr()["total"]  # 남은 문단 번역이 다시 한다

        # 읽는 중에 지워도 남지 않는다
        D = add("Scan gone")
        fake_ai._opt["delay"] = 0.3
        start(D)
        assert call("DELETE", url(D)) == {"ok": True} and not (DATA / "papers" / D).exists() and not server.state.jobs.active(D)
        fake_ai._opt["delay"] = 0.0

    # 다음에 켤 때: 분석 판이 오른 것처럼(번역이 있는 것과 없는 것). 거절은 S3에
    decline(S3, True)
    server.state.storage.update_paper(S, analysis_version=1)
    server.state.storage.update_paper(S2, analysis_version=1)
    return S, S2, S3


def vision_after_restart(S: str, S2: str, S3: str):
    info, paper, _start, struct = vision_urls()
    until(lambda: not server.state.jobs.busy(), "켤 때의 분석")
    for pid in (S, S2):  # 번역이 있으면 겹쳐 보기 갱신 길(글이 빠졌으면 새 결과를 안 써 판이 1로 남는다), 없으면 보통 분석
        assert "Piece" in struct(pid) and info(pid)["state"] == "done", pid
        assert paper(pid)["analysisVersion"] == common.ANALYSIS_VERSION, pid
    assert call("GET", f"/api/papers/{S}/translations")["translated"] > 0
    assert paper(S3)["vision"] == "declined"


# ---- 돌리기 ----

(DATA / "claude.exe").touch()  # 빈 파일: '설치됨'으로 보이게(실행은 fake_ai가 가로챈다)
config.save_settings({"claudeCode": {"path": str(DATA / "claude.exe")}, "remote": {"host": TS, "users": [ME]}, "translation": {"concurrency": 1}})
P, Q = seed("Alpha study"), seed("Beta study")
cc_engine.PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
STALE_PROMPT, FRESH_PROMPT = (cc_engine.PROMPTS_DIR / f"{n}.txt" for n in ("old", "new"))
for f, age in ((STALE_PROMPT, 30), (FRESH_PROMPT, 1)):
    f.write_text("x", encoding="utf-8")
    os.utime(f, (time.time() - age * 86400,) * 2)
interrupted = seed("Gamma study", status="analyzing", version=0, translated=False), seed("Delta study", version=1, translated=False), seed("Eta study", version=1), seed("Eta study", version=1, lang="en")
engine_check_off_loop()
with app():
    startup(*interrupted)
    every_route()
    folder_order()
    settings()
    engine_and_key()
    pdf_open()
    installed_app()
    update_check()
    paper_state()
    import_url()
    pictures()
    translations()
    summary_and_cancel()
    batch()
    marks()
    reports()
    questions()
    chats()
    empty_answers()
    feedback()
    left = deleted_files()
with app():  # 껐다 다시 켜도 그대로
    deleted_files_after_restart(*left)
    assert call("GET", f"/api/papers/{P}")["paper"]["position"]["page"] == 2 and call("GET", f"/api/papers/{P}/translations")["translated"] == 3
    reanalyze()
    analysis_and_ai()
    analysis_stops()
    cut_answers()
    retry_cut_chat()
    lost_connection()
    changed_while_waiting()
    asked_once()
    other_language()
    import_address()
    scans = vision_mode()
with app():  # 껐다 켜도, 분석 판이 올라도 그림에서 되살린 글은 남는다
    vision_after_restart(*scans)
    delete_everything()
left = set(API) - passed
assert left == set(ELSEWHERE), f"시험하지 않은 주소 {sorted(left - set(ELSEWHERE))}, 목록에서 뺄 것 {sorted(set(ELSEWHERE) - left)}"
assert not on_loop, on_loop[0]
assert not fake_ai.leaks and not fake_ai.unknown, (fake_ai.leaks, fake_ai.unknown)
shutil.rmtree(DATA, ignore_errors=True)
print("ok")
