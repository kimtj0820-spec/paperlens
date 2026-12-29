"""스스로 점검: 화면이 부르는 주소(API)마다 잘 되는 길(답의 모양과 저장된 결과)과 틀린 값·없는 번호의 답, 앱의 시작과 끝, 모든 주소에 걸리는 규칙.

실행: .venv\\Scripts\\python.exe tests\\test_routes.py   (임시 data. AI는 정해진 답을 하는 가짜(tools/dev/fake_ai.py), 바깥 인터넷도 막는다)

앱 안의 함수를 되도록 바꿔 끼우지 않는다: 요청은 주소로 보내고, 저장된 것은 DB와 파일을 직접 열어 본다(서버 파일을 나눠도 그대로 듣게).
"""

import contextlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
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


def seed(text: str, status: str = "ready", version: int | None = None, translated: bool = True) -> str:
    """분석이 끝난 논문 하나를 앱을 켜기 전에 넣어 둔다"""
    st = server.state.Storage()
    version = common.ANALYSIS_VERSION if version is None else version
    pid = st.add_paper(pdf(text), f"{text}.pdf")[0]["id"]
    kinds = ["title", "text", "text"]
    segs = [{"id": f"s{i + 1}", "kind": k, "page": 1, "text": f"{text} part {i + 1} helps readers.", "plain": f"{text} part {i + 1} helps readers.", "translatable": True, "blocks": [f"b{i + 1}"]} for i, k in enumerate(kinds)]
    blocks = [{"id": f"b{i + 1}", "page": 1, "bbox": b, "seg": f"s{i + 1}", "kind": kinds[i]} for i, b in enumerate([[70, 60, 540, 90], [70, 108, 540, 195], [70, 196, 540, 290]])]
    st.save_structure(pid, {"title": text, "pages": [{"w": 600, "h": 800}] * 2, "pageCount": 2, "blocks": blocks, "segments": segs, "version": version, "stats": {"translatableSegments": 3}})
    if translated:
        st.save_translations(pid, [(s["id"], ai.texts.src_hash(s), f"{s['id']} 부분은 읽는 이를 돕는다.", "sonnet", "") for s in segs])
    st.update_paper(pid, title=text, pages=2, status=status, analysis_version=version)
    st.db.close()
    return pid


# ---- 시작과 끝 ----


@contextlib.contextmanager
def app():
    """앱을 정말로 켰다 끈다. DB는 켤 때마다 한 번만 연다(앱에 shutdown 처리는 없다: 생기면 여기서 함께 돈다)"""
    global c
    opened, connect = [], sqlite3.connect
    sqlite3.connect = lambda *a, **k: opened.append(a) or connect(*a, **k)
    try:
        with TestClient(server.app, base_url=LOCAL, headers={"x-paperlens": "1"}, raise_server_exceptions=False) as c:
            sqlite3.connect = connect
            assert len(opened) == 1, f"시작할 때 DB를 {len(opened)}번 엶"
            yield
    finally:
        sqlite3.connect = connect


def startup(cut: str, old: str, old_tr: str):
    """켤 때: 끊긴 분석은 다시, 예전 판은 새 분석기로(번역이 있으면 버리지 않게), 지금 판은 그대로. 원격 설정을 읽고, 낡은 지시문 파일을 치운다"""
    kinds = lambda pid: [j["kind"] for j in call("GET", f"/api/papers/{pid}")["jobs"]]  # noqa: E731
    assert (kinds(cut), kinds(old), kinds(old_tr), kinds(P)) == (["analyze"], ["analyze"], ["layout"], [])
    for pid in (cut, old, old_tr):
        done = job(call("GET", f"/api/papers/{pid}")["jobs"][0])
        assert done["status"] == "done", done
        assert cell("SELECT status FROM papers WHERE id=?", pid) == "ready"
    assert cell("SELECT analysis_version FROM papers WHERE id=?", cut) == common.ANALYSIS_VERSION
    assert cell("SELECT COUNT(*) FROM translations WHERE paper_id=?", old_tr) == 3
    who = {"host": TS, "tailscale-user-login": ME}
    assert c.get("/api/health", headers=who).status_code == 200 and c.get("/api/health", headers={"host": TS}).status_code == 403
    assert not STALE_PROMPT.exists() and FRESH_PROMPT.exists()
    for pid in (cut, old, old_tr):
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


def import_url():
    """주소로 가져오기: 안 되는 주소는 내려받기 전에 거절. 내려받는 것(urlopen)은 가짜"""
    asked, paper = [], pdf("Imported")

    def fake(req, timeout=0, context=None):
        asked.append(req.full_url)
        if "gone" in req.full_url:
            raise urllib.error.URLError("없는 곳")
        r = io.BytesIO(b"<html>" if "page" in req.full_url else paper)
        r.geturl = lambda: req.full_url
        return r

    real, urllib.request.urlopen = urllib.request.urlopen, fake
    try:
        for url in ("", "ftp://example.org/a.pdf", "file:///C:/a.pdf", "https://", "http://localhost:8765/api/papers", "http://127.0.0.1/a.pdf", "http://127.1.2.3/a.pdf", "http://0.0.0.0/a.pdf", "http://[::1]/a.pdf"):
            assert "error" in call("POST", "/api/papers/import-url", {"url": url}, 400) and not asked, url
        assert "없는 곳" in call("POST", "/api/papers/import-url", {"url": "https://example.org/gone.pdf"}, 400)["error"]
        assert call("POST", "/api/papers/import-url", {"url": "https://example.org/page"}, 400)["error"] == i18n.msg("upload.not_pdf")
        got = call("POST", "/api/papers/import-url", {"url": " https://arxiv.org/abs/2401.00001v2 "})
        assert asked[-1] == "https://arxiv.org/pdf/2401.00001v2" and got["created"] is True, (asked, got)
        pid = got["paper"]["id"]
        assert rows("SELECT filename, source_url FROM papers WHERE id=?", pid) == [("2401.00001v2.pdf", asked[-1])]
        assert (DATA / "papers" / pid / "original.pdf").read_bytes().startswith(b"%PDF")
        assert job(got["job"])["status"] == "done"
        assert call("POST", "/api/papers/import-url", {"url": "https://arxiv.org/pdf/2401.00001v2"})["created"] is False  # 같은 파일은 다시 넣지 않는다
        call("DELETE", f"/api/papers/{pid}")
    finally:
        urllib.request.urlopen = real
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


def delete_everything():
    """모든 자료 지우기: 설정과 키는 고른 때만"""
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


# ---- 돌리기 ----

(DATA / "claude.exe").touch()  # 빈 파일: '설치됨'으로 보이게(실행은 fake_ai가 가로챈다)
config.save_settings({"claudeCode": {"path": str(DATA / "claude.exe")}, "remote": {"host": TS, "users": [ME]}, "translation": {"concurrency": 1}})
P, Q = seed("Alpha study"), seed("Beta study")
cc_engine.PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
STALE_PROMPT, FRESH_PROMPT = (cc_engine.PROMPTS_DIR / f"{n}.txt" for n in ("old", "new"))
for f, age in ((STALE_PROMPT, 30), (FRESH_PROMPT, 1)):
    f.write_text("x", encoding="utf-8")
    os.utime(f, (time.time() - age * 86400,) * 2)
interrupted = seed("Gamma study", status="analyzing", version=0, translated=False), seed("Delta study", version=1, translated=False), seed("Eta study", version=1)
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
    feedback()
with app():  # 껐다 다시 켜도 그대로
    assert call("GET", f"/api/papers/{P}")["paper"]["position"]["page"] == 2 and call("GET", f"/api/papers/{P}/translations")["translated"] == 3
    reanalyze()
    delete_everything()
left = set(API) - passed
assert left == set(ELSEWHERE), f"시험하지 않은 주소 {sorted(left - set(ELSEWHERE))}, 목록에서 뺄 것 {sorted(set(ELSEWHERE) - left)}"
assert not fake_ai.leaks and not fake_ai.unknown, (fake_ai.leaks, fake_ai.unknown)
shutil.rmtree(DATA, ignore_errors=True)
print("ok")
