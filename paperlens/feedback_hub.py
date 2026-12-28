"""피드백 게시판의 저장소. 웹 체험판(config.DEMO, paperlens-ai.com)에서만 쓴다. 설치판은 feedback.py가 이리로 중계한다.

자료: DATA_DIR의 feedback.db(글·비공개 자료·댓글·공감·첨부 목록·하루 횟수)와 feedback/ 폴더(이미지). paperlens.db는 건드리지 않는다.
쓴 사람의 번호(앱의 X-Tester-Id, 웹의 방문자 쿠키)는 비공개 글을 여는 열쇠라 HMAC으로 바꾼 값(owner)만 적고, 원래 값은 어디에도 남기지 않는다.
"""

from __future__ import annotations

import hmac
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from fastapi import Request

from . import __version__, config, demo, i18n
from .feedback import FeedbackError, image_mime, scrub_obj

CATEGORIES = ("bug", "translation_ai", "layout", "feature")
STATUSES = ("new", "triaged", "in_progress", "resolved", "wont_fix", "duplicate")
TRAINING = ("pending", "approved", "rejected", "exported")
VIEW_MODES = ("pdf", "overlay", "split", "text")
SEVERITIES = ("critical", "normal", "minor")
MAX_IMAGES = 3  # 글 하나에
MAX_JSON = 100_000  # layout_payload와 diagnostics를 합친 바이트 수(한 쪽의 분석 블록은 1만 바이트쯤이다)
MAX_DEPTH = 20  # 그 안에서 겹친 깊이. 깊으면 저장은 돼도 읽을 때(그 글, 전체 백업) 재귀 한도에 걸린다
VOTES_PER_IP = 5  # 한 IP에서 같은 글에 하루에 공감하는 사람 수
LOOSE_FULL_AGE = 600  # 글에 안 붙은 이미지가 상한(FEEDBACK_LOOSE_MB)을 넘으면 하루를 기다리지 않고 이만큼(초) 지난 것부터 치운다
MIN_ADMIN_KEY = 16  # 이보다 짧은 관리자 키는 없는 것으로 친다(맞혀 볼 수 있다)

# 글의 칸. 앞에서부터 누구나 / 쓴 사람과 관리자 / 관리자만. 화면의 shared/types.ts FeedbackPost와 같은 이름
PUBLIC = (
    "id", "category", "status", "visibility", "title", "description", "author_alias", "feature_type", "view_mode", "severity", "urgency",
    "source_lang", "target_lang", "academic_domain", "rating", "sentiment", "issue_tags", "segment_kind", "llm_model", "llm_effort", "prompt_version",
    "layout_engine", "layout_model", "source_channel", "has_private_data", "consent_training", "upvote_count", "comment_count", "created_at", "updated_at",
)  # fmt: skip
OWN = ("app_version", "build_id", "ai_engine", "analysis_version", "os_platform", "viewport", "paper_hash")
ADMIN = ("hidden", "training_status", "admin_note")
EXCERPTS = {"source_text": 8000, "model_output": 8000, "user_correction": 8000, "context_before": 4000}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, category TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new', visibility TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0, title TEXT NOT NULL, description TEXT NOT NULL, author_alias TEXT NOT NULL,
    feature_type TEXT, view_mode TEXT, severity TEXT, urgency TEXT, source_lang TEXT NOT NULL, target_lang TEXT NOT NULL, academic_domain TEXT,
    rating INTEGER, sentiment TEXT, issue_tags TEXT NOT NULL, segment_kind TEXT,
    app_version TEXT, build_id TEXT, ai_engine TEXT, llm_model TEXT, llm_effort TEXT, prompt_version TEXT, analysis_version INTEGER,
    layout_engine TEXT, layout_model TEXT, os_platform TEXT, viewport TEXT, paper_hash TEXT, source_channel TEXT NOT NULL,
    has_private_data INTEGER NOT NULL, consent_training INTEGER NOT NULL, training_status TEXT NOT NULL DEFAULT 'pending', admin_note TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS private (   -- 쓴 사람과 관리자만
    post_id TEXT PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
    source_text TEXT, model_output TEXT, user_correction TEXT, context_before TEXT, layout_payload TEXT, diagnostics TEXT
);
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY, post_id TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, owner TEXT NOT NULL,
    author_alias TEXT NOT NULL, is_admin INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments ON comments(post_id);
CREATE TABLE IF NOT EXISTS votes (
    post_id TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, owner TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (post_id, owner)
);
CREATE TABLE IF NOT EXISTS attachments (   -- 파일은 feedback/<id>. post_id가 비면 올리기만 하고 아직 글에 붙이지 않은 것
    id TEXT PRIMARY KEY, post_id TEXT REFERENCES posts(id) ON DELETE CASCADE, owner TEXT NOT NULL,
    mime TEXT NOT NULL, size INTEGER NOT NULL, width INTEGER, height INTEGER, created_at TEXT NOT NULL, at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attachments ON attachments(post_id);
CREATE TABLE IF NOT EXISTS events (owner TEXT, ip TEXT, kind TEXT NOT NULL, at REAL NOT NULL);   -- 하루가 지나면 지운다. ip도 HMAC
CREATE INDEX IF NOT EXISTS idx_events ON events(kind, at);
"""

_lock = threading.Lock()


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """한 요청 = 한 거래. 오류가 나면 되돌린다"""
    # shortcut: 요청마다 새로 열고 한 번에 하나씩만 돈다(서버 한 대 전제), 게시판이 바빠지면 읽기를 잠금 밖으로
    with _lock, closing(sqlite3.connect(config.DATA_DIR / "feedback.db", timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(_SCHEMA)
        with db:
            yield db


def _folder() -> Path:
    p = config.DATA_DIR / "feedback"
    p.mkdir(exist_ok=True)
    return p


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _fail(key: str, status: int, code: str):
    raise FeedbackError(i18n.msg(f"feedback.{key}"), status, f"feedback_{code}")


# ---- 누구인가 ----

def _hash(what: str, value: str) -> str:
    return hmac.new(demo._salt(), f"feedback:{what}:{value}".encode(), "sha256").hexdigest()[:32]


@dataclass
class Who:
    id: str  # HMAC. 원래 번호가 아니다
    ip: str  # HMAC
    app: bool
    admin: bool


def who(request: Request) -> Who:
    """설치판이면 X-Tester-Id(중계가 붙인다), 웹이면 방문자 쿠키"""
    ip = _hash("ip", demo.client_ip(request))
    tester = request.headers.get("x-tester-id")
    if tester is None:
        return Who(_hash("web", demo.VISITOR.get()), ip, False, _is_admin(request, ip))
    try:
        tester = str(uuid.UUID(tester.strip()))
    except ValueError:
        _fail("bad_request", 400, "invalid")
    return Who(_hash("app", tester), ip, True, _is_admin(request, ip))


def admin_on() -> bool:
    return len(config.FEEDBACK_ADMIN) >= MIN_ADMIN_KEY


def _is_admin(request: Request, ip: str) -> bool:
    """X-Admin-Secret이 없으면 보통 방문자. 있는데 틀리면 보통 방문자로 넘기지 않고 거절한다"""
    given = request.headers.get("x-admin-secret")
    if not given:
        return False
    if not admin_on():
        _fail("admin", 403, "admin")
    if hmac.compare_digest(given.encode(), config.FEEDBACK_ADMIN.encode()):
        return True  # 틀린 횟수보다 먼저: 같은 IP의 남이 일부러 틀려 관리자를 막지 못하게
    with _db() as db:
        n = db.execute("SELECT COUNT(*) FROM events WHERE kind='admin' AND ip=? AND at>=?", (ip, time.time() - demo.DAY)).fetchone()[0]
        if n >= config.FEEDBACK_ADMIN_TRIES:
            _fail("admin_tries", 429, "admin_tries")
        db.execute("INSERT INTO events (ip, kind, at) VALUES (?, 'admin', ?)", (ip, time.time()))
    _fail("admin", 403, "admin")


def _need_admin(me: Who) -> None:
    if not me.admin:
        _fail("admin", 403, "admin")


def _charge(db: sqlite3.Connection, me: Who, kind: str) -> None:
    """하루(24시간) 상한을 보고 한 번 쓴 것으로 적는다. 관리자는 세지 않는다(자리가 꽉 차도 답하고 치울 수 있게)"""
    if me.admin:
        return
    if kind == "upload":
        used = sum(f.stat().st_size for f in _folder().iterdir())
    else:
        page, pages, free = (db.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_size", "page_count", "freelist_count"))
        used = page * (pages - free)
    if used >= config.FEEDBACK_MAX_MB * 2**20:
        _fail("full", 429, "full")
    now, limit = time.time(), config.FEEDBACK_DAY[kind]
    db.execute("DELETE FROM events WHERE at<?", (now - demo.DAY,))

    def over(where: str, args: tuple, cap: int) -> bool:
        return db.execute(f"SELECT COUNT(*) FROM events WHERE kind=?{where}", (kind, *args)).fetchone()[0] >= cap

    if over(" AND owner=?", (me.id,), limit):
        _fail("limit", 429, "limit")
    if over(" AND ip=?", (me.ip,), limit * config.FEEDBACK_IP_FACTOR):
        _fail("limit_ip", 429, "limit")
    if over("", (), config.FEEDBACK_DAY_TOTAL[kind]):
        _fail("limit_all", 429, "full")
    db.execute("INSERT INTO events (owner, ip, kind, at) VALUES (?,?,?,?)", (me.id, me.ip, kind, now))


# ---- 읽기 ----

_SELECT = """SELECT p.*, (SELECT COUNT(*) FROM votes v WHERE v.post_id=p.id) upvote_count, (SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id) comment_count,
 EXISTS(SELECT 1 FROM votes v WHERE v.post_id=p.id AND v.owner=:me) voted FROM posts p"""


def _view(r: sqlite3.Row, me: Who) -> dict[str, Any]:
    mine = r["owner"] == me.id
    keys = PUBLIC + (OWN if mine or me.admin else ()) + (ADMIN if me.admin else ())
    out = {k: r[k] for k in keys}
    out["issue_tags"] = json.loads(out["issue_tags"])
    for k in ("has_private_data", "consent_training", "hidden"):
        if k in out:
            out[k] = bool(out[k])
    return {**out, "is_mine": mine, "voted": bool(r["voted"])}


def _comment_view(r: sqlite3.Row, me: Who) -> dict[str, Any]:
    return {k: r[k] for k in ("id", "author_alias", "body", "created_at")} | {"is_admin": bool(r["is_admin"]), "is_mine": r["owner"] == me.id}


def _row(db: sqlite3.Connection, me: Who, post_id: str) -> Optional[sqlite3.Row]:
    return db.execute(f"{_SELECT} WHERE p.id=:id", {"me": me.id, "id": post_id}).fetchone()


def _seen(db: sqlite3.Connection, me: Who, post_id: str) -> sqlite3.Row:
    """볼 수 있는 글. 숨긴 글과 남의 비공개 글은 있는지도 알리지 않는다"""
    r = _row(db, me, post_id)
    if not r or not (me.admin or (not r["hidden"] and (r["visibility"] == "public" or r["owner"] == me.id))):
        _fail("not_found", 404, "not_found")
    return r


def _attachments(db: sqlite3.Connection, post_id: str) -> list[dict[str, Any]]:
    rows = db.execute("SELECT * FROM attachments WHERE post_id=? ORDER BY rowid", (post_id,))
    return [{"path": r["id"], "mime": r["mime"], "size": r["size"], "width": r["width"], "height": r["height"], "signed_url": f"/api/feedback/attachments/{r['id']}"} for r in rows]


def get_config(me: Who) -> dict[str, Any]:
    return {"configured": True, "alias": "", "context": {"app_version": __version__}, "adminEnabled": admin_on()}


def check_admin(me: Who) -> dict[str, Any]:
    _need_admin(me)
    return {"ok": True}


def list_posts(me: Who, q: dict[str, Any]) -> dict[str, Any]:
    where, args = ["1"], {"me": me.id}
    if not me.admin:
        where.append("p.hidden=0 AND (p.visibility='public' OR p.owner=:me)")
    if q["mine"] == "1":
        where.append("p.owner=:me")
    for k, known in (("category", CATEGORIES), ("status", STATUSES)):
        if q[k] in known:
            where.append(f"p.{k}=:{k}")
            args[k] = q[k]
    if word := q["q"].strip()[:80]:
        where.append(r"(p.title LIKE :q ESCAPE '\' OR p.description LIKE :q ESCAPE '\')")
        args["q"] = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
    cond = " WHERE " + " AND ".join(where)
    order = ("upvote_count DESC, " if q["sort"] == "upvotes" else "") + "p.created_at DESC, p.rowid DESC"
    page = {"limit": max(1, min(50, q["limit"])), "offset": max(0, min(10**6, q["offset"]))}
    with _db() as db:
        rows = db.execute(f"{_SELECT}{cond} ORDER BY {order} LIMIT :limit OFFSET :offset", {**args, **page}).fetchall()
        total = db.execute(f"SELECT COUNT(*) FROM posts p{cond}", args).fetchone()[0]
    return {"posts": [_view(r, me) for r in rows], "total": total}


def _private(r: Optional[sqlite3.Row]) -> dict[str, Any]:
    return {k: json.loads(r[k]) if r[k] and k in ("layout_payload", "diagnostics") else r[k] for k in (*EXCERPTS, "layout_payload", "diagnostics")} if r else {}


def get_post(me: Who, post_id: str) -> dict[str, Any]:
    with _db() as db:
        r = _seen(db, me, post_id)
        comments = db.execute("SELECT * FROM comments WHERE post_id=? ORDER BY rowid", (post_id,)).fetchall()
        priv = None
        if r["has_private_data"] and (me.admin or r["owner"] == me.id):
            priv = _private(db.execute("SELECT * FROM private WHERE post_id=?", (post_id,)).fetchone()) | {"attachments": _attachments(db, post_id)}
    return {"post": _view(r, me), "comments": [_comment_view(x, me) for x in comments], "private_payload": priv}


def get_attachment(me: Who, att_id: str) -> bytes:
    with _db() as db:
        r = db.execute("SELECT owner FROM attachments WHERE id=?", (att_id,)).fetchone()
        if not r or not (me.admin or r["owner"] == me.id):
            _fail("not_found", 404, "not_found")
        try:
            return (_folder() / att_id).read_bytes()
        except FileNotFoundError:
            _fail("not_found", 404, "not_found")


def export(me: Who) -> dict[str, Any]:
    """전부(백업 겸). owner는 HMAC 값이라 이것으로 남의 글을 열 수 없다. 이미지는 /attachments/<id>로 따로 받는다"""
    _need_admin(me)
    with _db() as db:
        posts = [
            dict(r) | {"issue_tags": json.loads(r["issue_tags"])} | _private(db.execute("SELECT * FROM private WHERE post_id=?", (r["id"],)).fetchone())
            for r in db.execute("SELECT * FROM posts ORDER BY rowid").fetchall()
        ]
        rest = {t: [dict(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in ("comments", "votes", "attachments")}
    return {"version": 1, "exported_at": _now(), "posts": posts, **rest}


# ---- 쓰기 ----


def _text(v: Any, size: int) -> Optional[str]:
    return (v.strip()[:size].strip() or None) if isinstance(v, str) else None


def _one_of(v: Any, known: tuple) -> Any:
    return v if v in known else None


def _slug(v: Any) -> Optional[str]:
    """화면이 이름표를 찾는 id(문제 유형·기능·화면 크기). '__proto__' 같은 말은 받지 않는다"""
    v = v.strip() if isinstance(v, str) else ""
    return v if re.fullmatch(r"[a-z][a-z0-9_]{0,39}", v) else None


def _tags(v: Any) -> list[str]:
    return list(dict.fromkeys(t for x in (v if isinstance(v, list) else []) if (t := _slug(x))))[:12]


def _too_deep(v: Any) -> bool:
    level = [v]
    for _ in range(MAX_DEPTH):
        level = [y for x in level for y in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ())]
    return any(isinstance(x, (dict, list)) for x in level)


def _small_int(v: Any, low: int, high: int) -> Optional[int]:
    return v if type(v) is int and low <= v <= high else None


def _private_of(body: dict) -> tuple[dict[str, Optional[str]], list[str]]:
    """본문의 private_payload에서 (비공개 칸, 붙일 이미지 번호)"""
    p = body.get("private_payload")
    p = p if isinstance(p, dict) else {}
    out = {k: _text(p.get(k), size) for k, size in EXCERPTS.items()}
    try:
        for k in ("layout_payload", "diagnostics"):
            v = p.get(k)
            if _too_deep(v):
                _fail("bad_request", 400, "invalid")
            out[k] = json.dumps(scrub_obj(v), ensure_ascii=False, allow_nan=False) if isinstance(v, dict) and v else None
    except ValueError:  # NaN·Infinity: 저장하면 그 글과 내보내기를 읽을 때마다 오류가 난다
        _fail("bad_request", 400, "invalid")
    if sum(len((out[k] or "").encode()) for k in ("layout_payload", "diagnostics")) > MAX_JSON:
        _fail("too_large", 413, "too_large")
    atts = p.get("attachments")
    return out, [str(a.get("path")) for a in (atts if isinstance(atts, list) else []) if isinstance(a, dict)][:MAX_IMAGES]


def create_post(me: Who, body: dict[str, Any]) -> dict[str, Any]:
    if body.get("category") not in CATEGORIES:
        _fail("need_category", 400, "invalid")
    title = _text(body.get("title"), 150) or ""
    if len(title) < 2:
        _fail("need_title", 400, "invalid")
    priv, atts = _private_of(body)
    rating = _small_int(body.get("rating"), 1, 5)
    now = _now()
    row = {
        "id": str(uuid.uuid4()),
        "owner": me.id,
        "category": body["category"],
        "visibility": _one_of(body.get("visibility"), ("public", "private")) or "public",
        "title": title,
        "description": _text(body.get("description"), 4000) or "",
        "author_alias": _text(body.get("author_alias"), 40) or i18n.msg("feedback.anon"),
        "view_mode": _one_of(body.get("view_mode"), VIEW_MODES),
        "severity": _one_of(body.get("severity"), SEVERITIES),
        "urgency": _one_of(body.get("urgency"), ("must", "nice", "idea")),
        "source_lang": _text(body.get("source_lang"), 16) or "en",
        "target_lang": _text(body.get("target_lang"), 16) or "ko",
        "rating": rating,
        "sentiment": _one_of(body.get("sentiment"), ("positive", "neutral", "negative")) or (rating and ("negative" if rating < 3 else "neutral" if rating == 3 else "positive")),
        "issue_tags": json.dumps(_tags(body.get("issue_tags")), ensure_ascii=False),
        "analysis_version": _small_int(body.get("analysis_version"), 0, 10**6),
        "academic_domain": _text(body.get("academic_domain"), 50),
        **{k: _slug(body.get(k)) for k in ("feature_type", "viewport")},
        **{k: _text(body.get(k), 32) for k in ("segment_kind", "app_version", "ai_engine", "layout_engine", "paper_hash")},
        **{k: _text(body.get(k), 80) for k in ("build_id", "llm_model", "llm_effort", "prompt_version", "layout_model", "os_platform")},
        **({} if me.app else {"app_version": __version__}),  # 웹은 이 서버의 판이다(화면은 보내지 않는다)
        "source_channel": "desktop_app" if me.app else "web_portal",
        "has_private_data": int(bool(atts or any(priv.values()))),
        "consent_training": int(body.get("consent_training") is True),
        "created_at": now,
        "updated_at": now,
    }
    with _db() as db:
        _charge(db, me, "post")
        db.execute(f"INSERT INTO posts ({','.join(row)}) VALUES ({','.join(':' + k for k in row)})", row)
        if row["has_private_data"]:
            db.execute(f"INSERT INTO private (post_id,{','.join(priv)}) VALUES (?{',?' * len(priv)})", (row["id"], *priv.values()))
        _attach(db, me, row["id"], atts)
        return {"post": _view(_row(db, me, row["id"]), me)}


def _attach(db: sqlite3.Connection, me: Who, post_id: str, atts: list[str]) -> None:
    """내가 올렸고 다른 글에 붙지 않은 것만. 하나라도 없으면 아무것도 쓰지 않고 알린다. 이미 이 글에 붙은 것은 그대로 둔다(답을 못 받아 다시 보낸 경우)"""
    for a in atts:
        if not db.execute("UPDATE attachments SET post_id=? WHERE id=? AND owner=? AND (post_id IS NULL OR post_id=?)", (post_id, a, me.id, post_id)).rowcount:
            _fail("lost_image", 400, "invalid")
    if len(_attachments(db, post_id)) > MAX_IMAGES:
        _fail("many_images", 400, "invalid")


def add_extra(me: Who, post_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """쓴 사람이 올린 글에 보탠다: 내용, 기능, 문제 유형, 불편한 정도, 발췌, 이미지. 보낸 칸만 바뀌고 제목·종류·공개 여부는 못 바꾼다. 관리자도 남의 글은 못 고친다"""
    priv, atts = _private_of(body)
    priv = {k: v for k, v in priv.items() if v}
    patch: dict[str, Any] = {"description": _text(body.get("description"), 4000), "feature_type": _slug(body.get("feature_type")), "severity": _one_of(body.get("severity"), SEVERITIES)}
    patch = {k: v for k, v in patch.items() if v}
    if tags := _tags(body.get("issue_tags")):
        patch["issue_tags"] = json.dumps(tags, ensure_ascii=False)
    if not (patch or priv or atts):
        _fail("no_change", 400, "invalid")
    if priv or atts:
        patch["has_private_data"] = 1
        if isinstance(body.get("consent_training"), bool):
            patch["consent_training"] = int(body["consent_training"])
    patch["updated_at"] = _now()
    with _db() as db:
        if _seen(db, me, post_id)["owner"] != me.id:
            _fail("not_owner_edit", 403, "not_owner")
        _charge(db, me, "extra")
        db.execute(f"UPDATE posts SET {','.join(k + '=:' + k for k in patch)} WHERE id=:id", {**patch, "id": post_id})
        if priv or atts:
            db.execute("INSERT OR IGNORE INTO private (post_id) VALUES (?)", (post_id,))
        if priv:
            db.execute(f"UPDATE private SET {','.join(k + '=:' + k for k in priv)} WHERE post_id=:id", {**priv, "id": post_id})
        _attach(db, me, post_id, atts)
        return {"post": _view(_row(db, me, post_id), me)}


def toggle_vote(me: Who, post_id: str) -> dict[str, Any]:
    with _db() as db:
        r = _seen(db, me, post_id)
        if r["voted"]:  # 취소는 세지도 막지도 않는다
            db.execute("DELETE FROM votes WHERE post_id=? AND owner=?", (post_id, me.id))
        else:
            _charge(db, me, "vote")
            # 쿠키를 안 들고 오면 부를 때마다 새 사람이 된다: 같은 IP에서 이 글에 공감한 다른 사람 수로 막는다
            up = "vote:" + post_id
            if not me.admin and db.execute("SELECT COUNT(DISTINCT owner) FROM events WHERE kind=? AND ip=? AND owner<>?", (up, me.ip, me.id)).fetchone()[0] >= VOTES_PER_IP:
                _fail("limit_ip", 429, "limit")
            db.execute("INSERT INTO events (owner, ip, kind, at) VALUES (?,?,?,?)", (me.id, me.ip, up, time.time()))
            db.execute("INSERT INTO votes VALUES (?,?,?)", (post_id, me.id, _now()))
        return {"voted": not r["voted"], "upvote_count": r["upvote_count"] + (-1 if r["voted"] else 1)}


def add_comment(me: Who, post_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """관리자가 쓰면 공식 답변(is_admin)"""
    text = _text(body.get("body"), 3000)
    if not text:
        _fail("need_comment", 400, "invalid")
    alias = _text(body.get("author_alias"), 40) or i18n.msg("feedback.team" if me.admin else "feedback.anon")
    with _db() as db:
        _seen(db, me, post_id)
        _charge(db, me, "comment")
        cid = str(uuid.uuid4())
        db.execute("INSERT INTO comments VALUES (?,?,?,?,?,?,?)", (cid, post_id, me.id, alias, int(me.admin), text, _now()))
        return {"comment": _comment_view(db.execute("SELECT * FROM comments WHERE id=?", (cid,)).fetchone(), me)}


def _sweep() -> None:
    """올리고 글에 붙이지 않은 이미지를 치운다. 따로 확정한다: 뒤에서 상한에 걸려 거절해도 되돌아가지 않아야 자리가 다시 난다"""
    with _db() as db:
        full = _loose(db) >= config.FEEDBACK_LOOSE_MB * 2**20
        old = [r["id"] for r in db.execute("SELECT id FROM attachments WHERE post_id IS NULL AND at<?", (time.time() - (LOOSE_FULL_AGE if full else demo.DAY),))]
        _unlink(old)  # 확정하기 전에: 멈추면 기록이 남아 다음에 다시 지운다
        db.executemany("DELETE FROM attachments WHERE id=?", [(x,) for x in old])


def _loose(db: sqlite3.Connection) -> int:
    return db.execute("SELECT COALESCE(SUM(size), 0) FROM attachments WHERE post_id IS NULL").fetchone()[0]


def upload_attachment(me: Who, data: bytes, width: Optional[int], height: Optional[int]) -> dict[str, Any]:
    """크기와 종류는 부르는 쪽(routes/feedback.py)이 확인했다"""
    mime = image_mime(data)
    aid, now = str(uuid.uuid4()), time.time()
    size = [_small_int(v, 1, 100_000) for v in (width, height)]
    _sweep()
    with _db() as db:
        if not me.admin and _loose(db) >= config.FEEDBACK_LOOSE_MB * 2**20:
            _fail("busy", 429, "full")
        _charge(db, me, "upload")
        db.execute("INSERT INTO attachments VALUES (?,NULL,?,?,?,?,?,?,?)", (aid, me.id, mime, len(data), *size, _now(), now))
        (_folder() / aid).write_bytes(data)
    return {"attachment": {"path": aid, "mime": mime, "size": len(data), "width": size[0], "height": size[1], "signed_url": f"/api/feedback/attachments/{aid}"}}


def _unlink(ids: list[str]) -> None:
    for x in ids:
        (_folder() / x).unlink(missing_ok=True)


def delete_post(me: Who, post_id: str) -> dict[str, Any]:
    """쓴 사람(숨겨진 뒤에도)과 관리자. 댓글·공감·비공개 자료·이미지도 함께"""
    with _db() as db:
        r = _row(db, me, post_id)
        if not r or r["owner"] != me.id:
            _seen(db, me, post_id)
            if not me.admin:
                _fail("not_owner", 403, "not_owner")
        files = [a["path"] for a in _attachments(db, post_id)]
        db.execute("DELETE FROM posts WHERE id=?", (post_id,))
    _unlink(files)
    return {"ok": True}


def delete_comment(me: Who, comment_id: str) -> dict[str, Any]:
    with _db() as db:
        c = db.execute("SELECT post_id, owner FROM comments WHERE id=?", (comment_id,)).fetchone()
        if not c:
            _fail("not_found", 404, "not_found")
        if c["owner"] != me.id:
            _seen(db, me, c["post_id"])
            if not me.admin:
                _fail("not_owner", 403, "not_owner")
        db.execute("DELETE FROM comments WHERE id=?", (comment_id,))
    return {"ok": True}


def update_post(me: Who, post_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """관리자: 상태, 숨기기/되돌리기, 학습 자료 검수, 메모(관리자만 본다)"""
    _need_admin(me)
    patch: dict[str, Any] = {k: body[k] for k, known in (("status", STATUSES), ("training_status", TRAINING)) if body.get(k) in known}
    if isinstance(body.get("hidden"), bool):
        patch["hidden"] = int(body["hidden"])
    if isinstance(body.get("admin_note"), str):
        patch["admin_note"] = _text(body["admin_note"], 1000)
    if not patch:
        _fail("no_change", 400, "invalid")
    patch["updated_at"] = _now()
    with _db() as db:
        _seen(db, me, post_id)
        db.execute(f"UPDATE posts SET {','.join(k + '=:' + k for k in patch)} WHERE id=:id", {**patch, "id": post_id})
        return {"post": _view(_row(db, me, post_id), me)}
