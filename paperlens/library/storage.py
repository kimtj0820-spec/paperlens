"""로컬 저장소: SQLite(메타데이터·번역·대화·캐시) + 파일(PDF, 분석 결과, 잘라낸 이미지)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from .. import i18n, langs, segmarks
from ..analysis import layout_model
from . import keywords
from ..config import DB_PATH, DEMO, PAPERS_DIR, ensure_dirs

_SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    title TEXT,
    filename TEXT,
    pages INTEGER,
    size_bytes INTEGER,
    status TEXT,            -- analyzing | ready | error
    error TEXT,
    analysis_version INTEGER,
    added_at REAL,
    opened_at REAL,
    position_json TEXT,
    source_url TEXT
);
CREATE TABLE IF NOT EXISTS translations (
    paper_id TEXT,
    seg_id TEXT,
    src_hash TEXT,
    ko TEXT,
    model TEXT,
    glossary_hash TEXT,     -- 용어집을 뺀 2026-11-08부터 빈 값
    created_at REAL,
    lang TEXT NOT NULL DEFAULT 'ko',  -- 번역 언어(칸 이름 ko는 예전 이름, 뜻은 '번역 글')
    PRIMARY KEY (paper_id, seg_id, lang)
);
-- 용어집: 2026-11-08에 기능을 뺐다. 예전 DB의 자료는 그대로 두고, 논문을 지울 때만 함께 지운다
CREATE TABLE IF NOT EXISTS glossary (
    paper_id TEXT,
    term TEXT,
    ko TEXT,
    note TEXT,
    source TEXT,            -- ai | user
    updated_at REAL,
    PRIMARY KEY (paper_id, term)
);
CREATE TABLE IF NOT EXISTS summaries (
    paper_id TEXT,
    model TEXT,
    content_json TEXT,
    created_at REAL,
    lang TEXT NOT NULL DEFAULT 'ko',
    PRIMARY KEY (paper_id, lang)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT,
    role TEXT,              -- user | assistant
    action TEXT,            -- ask | explain | translate | region
    content TEXT,
    payload_json TEXT,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_messages_paper ON messages(paper_id, id);
CREATE TABLE IF NOT EXISTS ai_cache (
    key TEXT PRIMARY KEY,
    paper_id TEXT,
    value_json TEXT,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS usage_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT,
    task TEXT,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_write_tokens INTEGER,
    cache_read_tokens INTEGER,
    cost_usd REAL,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    created_at REAL
);
-- 여러 논문 대화(서재의 '여러 논문 대화' 탭)
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT,
    title_auto INTEGER,     -- 1: 논문 제목으로 지은 이름(논문이 바뀌면 다시 짓는다), 0: 사용자가 지은 이름
    folder_id INTEGER,      -- 폴더로 시작한 대화의 폴더(이름 짓기·표시용. 대화의 논문은 chat_papers)
    created_at REAL,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS chat_papers (
    chat_id INTEGER,
    n INTEGER,              -- 대화 안의 논문 번호(근거 표시 [[P2:s12]]의 2). 한 번 정하면 바꾸지 않는다
    paper_id TEXT,
    title TEXT,             -- 마지막으로 본 제목(논문을 지워도 대화에 남는다)
    removed INTEGER,        -- 1: 대화에서 뺀 논문(예전 답의 근거 표시를 위해 줄은 남긴다)
    PRIMARY KEY (chat_id, n)
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    role TEXT,              -- user | assistant
    content TEXT,
    payload_json TEXT,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_chat_messages ON chat_messages(chat_id, id);
-- 형광펜·밑줄·포스트잇 메모(읽기 화면). 자리는 쪽 크기에 대한 비율(0~1)
CREATE TABLE IF NOT EXISTS marks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT,
    kind TEXT,              -- hl: 형광펜 | ul: 밑줄(형광펜과 같은 칸·자리, 칠하는 모양만 다름) | memo: 포스트잇 메모 | ask: 글을 골라 한 질문의 표시(note는 질문, anchor_json의 msg는 질문 번호)
    color TEXT,             -- yellow | green | blue | pink
    page INTEGER,           -- 메모를 붙인 쪽, 형광펜을 칠한 첫 쪽
    x REAL,                 -- 메모: 붙인 자리(왼쪽 위). 형광펜: 목록 차례·옮겨 갈 자리
    y REAL,
    seg TEXT,               -- 가까운 문단(번역 칸에서 메모를 보일 자리, 번역 보기에서 옮겨 갈 자리)
    anchor_json TEXT,       -- 형광펜: {"rects": [[쪽, x0, y0, x1, y1], …]}(원문 PDF) 또는 {"ko": [{"seg", "q", "pre"}, …]}(번역 글). 메모: {"folded": true}, 글을 골라 붙였으면 그 글의 rects 또는 ko도
    quote TEXT,             -- 칠한 글(메모는 글을 골라 붙였을 때 그 글)
    note TEXT,              -- 메모 내용
    created_at REAL,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS idx_marks_paper ON marks(paper_id, id);
-- 논문마다 한 장씩 쓰는 노트(AI 패널 '노트' 탭, AI를 쓰지 않는다)
CREATE TABLE IF NOT EXISTS paper_notes (
    paper_id TEXT PRIMARY KEY,
    content TEXT,
    updated_at REAL
);
-- 레이아웃이 이상한 곳 신고(읽기 화면 영역 막대의 '이상해요'). tools/dev/export_reports.py가 PaperLens_layout 정답 고치기로 내보낸다
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT,
    page INTEGER,
    bbox_json TEXT,         -- 고른 영역 [x0, y0, x1, y1] (쪽 크기에 대한 비율)
    note TEXT,
    engine TEXT,            -- 그때의 분석 엔진(own | pymupdf)
    model TEXT,             -- 그때의 모델 판(own일 때, full-v4 등)
    blocks_json TEXT,       -- 그때 그 쪽의 분석 블록들(structure.json의 blocks 그대로, 쪽 좌표)
    created_at REAL
);
-- 지우라고 했는데 다른 프로그램이 열고 있어 다 못 지운 논문 폴더의 이름. 다음에 켤 때 지운다(sweep_leftovers)
CREATE TABLE IF NOT EXISTS leftover_dirs (
    name TEXT PRIMARY KEY
);
"""

# 여러 논문 대화의 답에 붙는 근거 표시: [[P2:s12,s15]] (P 뒤는 대화 안의 논문 번호)
_CHAT_MARK_RE = re.compile(r"\[\[P(\d+):(s\d+(?:,s\d+)*)\]\]")
# 논문 한 편에 딸린 자료(paper_id 칸이 있는 표). 여러 논문 대화의 chat_papers는 논문을 지워도 제목을 보여 주려고 남긴다
# 글에 칠하는 표시(형광펜·밑줄): 칠한 자리(rects·ko)가 꼭 있고, 접기가 없다
PAINT_KINDS = ("hl", "ul")
_PAPER_TABLES = ("translations", "glossary", "summaries", "messages", "ai_cache", "usage_log", "marks", "paper_notes", "reports", "paper_folders")


def _replace(tmp: Path, p: Path) -> None:
    """임시 파일을 바꿔치기한다. 윈도우는 다른 스레드가 읽는 동안(수 ms) 못 바꾸게 해서 잠깐 다시 해 본다"""
    for left in range(19, -1, -1):
        try:
            tmp.replace(p)
            break
        except PermissionError:
            if not left:
                raise
            time.sleep(0.05)


def page_read(record: Optional[dict]) -> bool:
    """vision.json의 쪽 기록이 다 읽힌 쪽인가(기록이 없거나 못 읽은 조각이 있으면 이어 할 때 다시 읽는다)"""
    return bool(record) and not any(u.get("st") == "bad" for u in record.get("units") or [])


def _bad_meta(structure: dict) -> dict:
    """불량 쪽(스캔·글꼴 깨짐)과 되살린 쪽을 structure.meta.json에 적는 칸. 정상 논문이면 빈 dict"""
    warns = {w.get("code"): w for w in structure.get("warnings") or []}
    bad, total = warns.get("bad_text"), len(structure.get("pages") or [])
    # bad_text가 생기기 전에 분석한 스캔본은 scanned 경고로 알아본다
    pages = dict(bad["detail"]) if bad else {str(n): "scan" for n in (warns.get("scanned") or {}).get("pages") or []}
    out: dict = {}
    if pages:
        level = bad["level"] if bad else "warn" if len(pages) >= 5 or len(pages) >= 0.2 * total else "info"
        out.update(badPages=pages, badLevel=level)
    if restored := [i + 1 for i, pg in enumerate(structure.get("pages") or []) if pg.get("restored")]:
        out["restoredPages"] = restored
    return out


def _vision_shape(d: dict) -> bool:
    """vision.json에서 분석기와 이어 하기가 쓰는 칸의 모양. 모양만 틀린 파일이 서재를 막거나 되살린 글을 말없이 빼지 않게"""

    def box(b, n: int = 4) -> bool:
        return isinstance(b, list) and len(b) >= n and all(isinstance(v, (int, float)) for v in b[:4])

    def unit(u) -> bool:
        return (isinstance(u, dict) and isinstance(u.get("st"), str) and isinstance(u.get("kind"), str) and type(u.get("box")) is int
                and isinstance(u.get("lines"), list) and all(isinstance(t, str) for t in u["lines"])
                and isinstance(u.get("rows"), list) and all(map(box, u["rows"])))

    def page(r) -> bool:
        return (isinstance(r, dict) and isinstance(r.get("boxes"), list) and all(box(b, 6) for b in r["boxes"])
                and isinstance(r.get("units"), list) and all(map(unit, r["units"])))

    return (isinstance(d["pages"], dict) and all(map(page, d["pages"].values()))
            and isinstance(d["pending"], list) and all(isinstance(n, str) and n.isdigit() for n in d["pending"]))


class Storage:
    def __init__(self, db_path: Path = DB_PATH):
        ensure_dirs()
        self._lock = threading.RLock()
        # shortcut: 노트를 마지막에 쓴 이는 메모리에만. 다시 켜면 답을 잃은 저장이 '갈림' 알림으로 보인다(글은 남음), 잦으면 paper_notes에 칸으로
        self.note_by: dict[str, tuple[float, Optional[str]]] = {}
        self.db = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self._add_lang_columns()
        self.db.executescript(_SCHEMA)
        # 예전 DB에 칸을 더한다(있는 자료는 그대로)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(papers)")}
        if "folder_id" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN folder_id INTEGER")
        if "read_state" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN read_state TEXT")  # unread·reading·read(비어 있으면 안 읽음)
        if "method" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN method TEXT")  # 서재 줄의 핵심 방법 이름(NULL은 아직 안 물음, ""은 뚜렷한 이름 없음)
        if "top_keywords" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN top_keywords TEXT")  # 서재 줄에 방법 이름과 함께 보이는, AI가 고른 키워드 0~2개(JSON, NULL은 아직 안 물음)
        if "authors" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN authors TEXT")  # 서재 제목 아래 저자(AI가 1쪽에서 뽑음. NULL은 아직 안 물음, ""은 못 찾음)
        if "pub_year" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN pub_year TEXT")  # 출판 연도 4자리(""은 못 찾음)
        if "journal" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN journal TEXT")  # 학술지 이름(journal.py가 PDF에서 AI 없이 찾음. NULL은 아직 안 찾음, ""은 못 찾음)
        if "journal_abbr" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN journal_abbr TEXT")  # 논문에 함께 적힌 학술지 약어(Int. J. Numer. Meth. Engng). NULL은 아직 안 찾음(journal도 다시 찾음), ""은 없음
        if "must_read" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN must_read INTEGER")  # 1: 꼭 읽을 논문(별표). 읽음으로 바꾸면 지운다
        if "owner" not in cols:
            self.db.execute("ALTER TABLE papers ADD COLUMN owner TEXT")  # 웹 체험판에서 올린 방문자(demo.VISITOR). 내 컴퓨터 앱은 늘 ""
        if DEMO:  # 웹 체험판의 한도 기록(demo.py). kind: upload·translate·summary·ask
            self.db.execute("CREATE TABLE IF NOT EXISTS demo_events (visitor TEXT, ip TEXT, kind TEXT, at REAL)")
            self.db.execute("CREATE INDEX IF NOT EXISTS idx_demo_events ON demo_events(kind, at)")
        if "position" not in {r["name"] for r in self.db.execute("PRAGMA table_info(folders)")}:
            # 폴더 차례(사용자가 정함). 처음에는 지금까지 보이던 이름 차례로 채운다
            with self._tx():
                self.db.execute("ALTER TABLE folders ADD COLUMN position INTEGER")
                ids = [r["id"] for r in self.db.execute("SELECT id FROM folders ORDER BY name COLLATE NOCASE, id")]
                self.db.executemany("UPDATE folders SET position=? WHERE id=?", [(n, fid) for n, fid in enumerate(ids)])
        if "parent_id" not in {r["name"] for r in self.db.execute("PRAGMA table_info(folders)")}:
            self.db.execute("ALTER TABLE folders ADD COLUMN parent_id INTEGER")  # 폴더 안의 폴더(NULL은 맨 위). 형제끼리의 차례도 position
        # 같은 이름은 같은 부모 안에서만 막는다(예전 색인 idx_folders_name은 모든 폴더에서 막았다).
        # shortcut: 예전 판으로 되돌리면 그 판이 옛 색인을 다시 만들다가 부모가 다른 같은 이름 폴더가 있으면 켜지지 않는다, 되돌릴 일이 생기면 그런 폴더 이름부터 바꾼다
        self.db.execute("DROP INDEX IF EXISTS idx_folders_name")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_folders_parent_name ON folders(COALESCE(parent_id, 0), name COLLATE NOCASE)")
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_folders'").fetchone():
            # 논문 하나가 여러 폴더에 든다. 예전 papers.folder_id는 표를 만들 때 한 번만 옮긴다(다시 켤 때 옮기면 뺀 폴더가 돌아온다)
            with self._tx():
                self.db.execute("CREATE TABLE paper_folders (paper_id TEXT, folder_id INTEGER, added_at REAL, PRIMARY KEY (paper_id, folder_id))")
                self.db.execute("CREATE INDEX idx_paper_folders_folder ON paper_folders(folder_id)")
                self.db.execute(
                    "INSERT INTO paper_folders (paper_id, folder_id, added_at) SELECT id, folder_id, added_at FROM papers"
                    " WHERE folder_id IS NOT NULL AND folder_id IN (SELECT id FROM folders)"
                )
        # 예전 판이 논문을 지웠으면 그 논문의 줄도 지운다
        self.db.execute("DELETE FROM paper_folders WHERE paper_id NOT IN (SELECT id FROM papers)")

    def _add_lang_columns(self) -> None:
        """예전 DB의 번역·요약 표에 언어 칸을 더한다(기본 키가 바뀌어 표를 다시 만든다, 있던 행은 모두 lang='ko').
        'DB는 ALTER TABLE로 더하기만 한다'(이 폴더의 README.md)의 예외: SQLite는 기본 키를 못 바꾼다. 한 거래로 하고, 행 수가 다르면 되돌린다"""
        specs = {
            "translations": ("paper_id, seg_id, src_hash, ko, model, glossary_hash, created_at",
                             "paper_id TEXT, seg_id TEXT, src_hash TEXT, ko TEXT, model TEXT, glossary_hash TEXT, created_at REAL,"
                             " lang TEXT NOT NULL DEFAULT 'ko', PRIMARY KEY (paper_id, seg_id, lang)"),
            "summaries": ("paper_id, model, content_json, created_at",
                          "paper_id TEXT, model TEXT, content_json TEXT, created_at REAL, lang TEXT NOT NULL DEFAULT 'ko', PRIMARY KEY (paper_id, lang)"),
        }
        for table, (cols, ddl) in specs.items():
            have = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
            if not have or "lang" in have:
                continue
            with self._tx():
                n = self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.db.execute(f"CREATE TABLE {table}_new ({ddl})")
                self.db.execute(f"INSERT INTO {table}_new ({cols}, lang) SELECT {cols}, 'ko' FROM {table}")
                if self.db.execute(f"SELECT COUNT(*) FROM {table}_new").fetchone()[0] != n:
                    raise RuntimeError(f"{table}: row count changed while adding lang")
                self.db.execute(f"DROP TABLE {table}")
                self.db.execute(f"ALTER TABLE {table}_new RENAME TO {table}")

    # -- 기본 --------------------------------------------------------------
    # shortcut: 다른 스레드가 저장하는 동안(느린 디스크에서 수십~수백 ms) 온 읽기는 끝나기를 기다린다, 번역 중에 앱이 멈칫하면 읽기 전용 연결을 따로 두기
    def q(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, tuple(args)).fetchall()

    def x(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self.db.execute(sql, tuple(args))
            return cur.lastrowid or cur.rowcount

    @contextlib.contextmanager
    def _tx(self):
        """잠금을 쥐고 한 거래로 묶는다(오류가 나면 되돌린다)"""
        with self._lock:
            self.db.execute("BEGIN")
            try:
                yield self.db
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def many(self, sql: str, rows: list[tuple]) -> None:
        with self._tx():
            self.db.executemany(sql, rows)

    # -- 논문 -------------------------------------------------------------
    @staticmethod
    def paper_dir(paper_id: str) -> Path:
        if not paper_id.isalnum():
            raise ValueError("bad paper id")
        return PAPERS_DIR / paper_id

    def pdf_path(self, paper_id: str) -> Path:
        return self.paper_dir(paper_id) / "original.pdf"

    def structure_path(self, paper_id: str) -> Path:
        return self.paper_dir(paper_id) / "structure.json"

    def add_paper(self, data: bytes, filename: str, source_url: str = "", owner: str = "") -> tuple[dict, bool]:
        # 체험판은 방문자를 섞어 같은 PDF라도 방문자마다 다른 논문이 된다(내 컴퓨터 앱은 owner가 ""라 예전과 같은 번호)
        pid = hashlib.sha256(owner.encode() + data).hexdigest()[:20]
        existing = self.get_paper(pid)
        if existing:
            return existing, False
        self.paper_dir(pid).mkdir(parents=True, exist_ok=True)
        self.pdf_path(pid).write_bytes(data)
        now = time.time()
        title = Path(filename).stem[:200] if filename else pid
        self.x(
            "INSERT INTO papers (id, title, filename, pages, size_bytes, status, error, analysis_version, added_at, opened_at, position_json, source_url, owner)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, title, filename[:300], 0, len(data), "analyzing", None, 0, now, now, None, source_url[:1000], owner),
        )
        return self.get_paper(pid), True

    def get_paper(self, paper_id: str) -> Optional[dict]:
        rows = self.q("SELECT * FROM papers WHERE id=?", (paper_id,))
        return self._paper_row(rows[0], self._folder_ids(paper_id).get(paper_id, [])) if rows else None

    def list_papers(self, lang: str = "ko", owner: Optional[str] = None) -> list[dict]:
        """lang: 번역 진행률·요약 여부를 볼 출력 언어. owner: 그 방문자의 논문만(웹 체험판). None이면 모두"""
        where = "" if owner is None else " WHERE owner=?"
        rows = self.q(f"SELECT * FROM papers{where} ORDER BY COALESCE(opened_at, added_at) DESC", () if owner is None else (owner,))
        fids = self._folder_ids()
        out = [self._paper_row(r, fids.get(r["id"], [])) for r in rows]
        # 번역 진행률, 요약 여부, 대화 수
        tr = {r["paper_id"]: r["n"] for r in self.q("SELECT paper_id, COUNT(*) n FROM translations WHERE lang=? GROUP BY paper_id", (lang,))}
        sm = {r["paper_id"] for r in self.q("SELECT paper_id FROM summaries WHERE lang=?", (lang,))}
        ms = {r["paper_id"]: r["n"] for r in self.q("SELECT paper_id, COUNT(*) n FROM messages WHERE role='user' GROUP BY paper_id")}
        for p in out:
            p["translatedSegments"] = tr.get(p["id"], 0)
            p["hasSummary"] = p["id"] in sm
            p["questions"] = ms.get(p["id"], 0)
            p["translatableSegments"] = self._translatable_count(p["id"])
            p["sourceLang"] = self.source_lang(p["id"])
            # 제목 밑의 키워드: 논문에 적힌 것, 없으면 요약의 '핵심 용어'
            p["keywords"] = self.paper_keywords(p["id"])
            p["keywordsFrom"] = "paper" if p["keywords"] else None
            if not p["keywords"] and p["hasSummary"]:
                p["keywords"] = keywords.from_summary(self.get_summary(p["id"], lang, relocate=False))
                p["keywordsFrom"] = "summary" if p["keywords"] else None
        return out

    def paper_keywords(self, paper_id: str) -> list[str]:
        """논문에 적힌 키워드(keywords.from_paper)를 중요한 것부터(keywords.rank). 분석 결과가 바뀌기 전까지는 keywords.json에 적어 둔 것을 쓴다."""
        sp = self.structure_path(paper_id)
        try:
            st = sp.stat()
            stamp = f"{st.st_mtime_ns}-{st.st_size}-ranked"  # '-ranked': 차례를 매기기 전에 적어 둔 것은 다시 구한다
        except OSError:
            return []  # 아직 분석 중
        cache = sp.with_name("keywords.json")
        try:
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if saved.get("structure") == stamp:
                return saved["keywords"]
        except Exception:
            pass
        try:
            structure = json.loads(sp.read_text(encoding="utf-8"))
            words = keywords.rank(keywords.from_paper(structure, self.pdf_path(paper_id)), structure)
        except Exception:
            return []
        try:
            cache.write_text(json.dumps({"structure": stamp, "keywords": words}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return words

    def _terms_path(self, paper_id: str, lang: str) -> Path:
        # 한국어는 예전 이름 그대로 terms.json, 다른 언어는 terms.<lang>.json
        return self.paper_dir(paper_id) / ("terms.json" if lang == "ko" else f"terms.{lang}.json")

    def paper_terms(self, paper_id: str, lang: str = "ko") -> Optional[dict[str, str]]:
        """번역 용어를 맞추는 내부 용어 목록(영어 용어 → 번역에 쓸 꼴, ai/translation.py의 ensure_terms가 만든다). 화면에는 보이지 않는다. 만든 적이 없으면 None"""
        try:
            return dict(json.loads(self._terms_path(paper_id, lang).read_text(encoding="utf-8"))["terms"])
        except Exception:
            return None

    def save_paper_terms(self, paper_id: str, terms: dict[str, str], lang: str = "ko") -> None:
        self._terms_path(paper_id, lang).write_text(json.dumps({"terms": terms}, ensure_ascii=False, indent=0), encoding="utf-8")

    def forget_empty(self, paper_id: str) -> None:
        """AI가 '없음'이라고 답해 적어 둔 것(빈 용어 목록, 못 읽은 수식)을 지운다: 다시 분석한 뒤에는 다시 묻는다"""
        for p in [*self.paper_dir(paper_id).glob("terms*.json"), self.paper_dir(paper_id) / "mathtex.json"]:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                kept = {k: v for k, v in data.items() if v}
                if len(kept) < len(data):
                    p.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass  # 없거나 깨진 파일: 읽는 쪽도 없는 것으로 본다

    def _translatable_count(self, paper_id: str) -> int:
        sp = self.structure_path(paper_id)
        meta = sp.with_name("structure.meta.json")
        try:
            return json.loads(meta.read_text(encoding="utf-8")).get("translatableSegments", 0)
        except Exception:
            return 0

    def source_lang(self, paper_id: str) -> str:
        """원문 언어(langs.source_lang). structure.meta.json에 적어 두고, 예전 meta에 없으면 한 번 구해 더한다"""
        meta = self.structure_path(paper_id).with_name("structure.meta.json")
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
        except Exception:
            return "en"
        if d.get("sourceLang"):
            return d["sourceLang"]
        d["sourceLang"] = langs.source_lang(self.load_structure(paper_id))
        try:
            meta.write_text(json.dumps(d), encoding="utf-8")
        except OSError:
            pass
        return d["sourceLang"]

    def _folder_ids(self, paper_id: Optional[str] = None) -> dict[str, list[int]]:
        """논문마다 든 폴더 번호들(폴더 차례로). paper_id를 주면 그 논문만"""
        rows = self.q(
            "SELECT pf.paper_id, pf.folder_id FROM paper_folders pf JOIN folders f ON f.id = pf.folder_id"
            + (" WHERE pf.paper_id=?" if paper_id else "")
            + " ORDER BY f.position IS NULL, f.position, f.name COLLATE NOCASE, f.id",
            (paper_id,) if paper_id else (),
        )
        out: dict[str, list[int]] = {}
        for r in rows:
            out.setdefault(r["paper_id"], []).append(r["folder_id"])
        return out

    @staticmethod
    def _paper_row(r: sqlite3.Row, folder_ids: list[int]) -> dict:
        d = dict(r)
        d["position"] = json.loads(d.pop("position_json") or "null")
        return {
            "id": d["id"],
            "title": d["title"],
            "filename": d["filename"],
            "pages": d["pages"],
            "sizeBytes": d["size_bytes"],
            "status": d["status"],
            "error": d["error"],
            "analysisVersion": d["analysis_version"],
            "addedAt": d["added_at"],
            "openedAt": d["opened_at"],
            "position": d["position"],
            "sourceUrl": d["source_url"],
            "folderIds": folder_ids,
            "folderId": folder_ids[0] if folder_ids else None,  # 예전 화면용(첫 폴더)
            "mustRead": bool(d["must_read"]),
            "readState": d["read_state"] or "unread",
            "method": d["method"],
            "topKeywords": json.loads(d["top_keywords"]) if d["top_keywords"] is not None else None,
            "authors": d["authors"],
            "year": d["pub_year"],
            "journal": d["journal"],
            "journalAbbr": d["journal_abbr"],
        }

    def update_paper(self, paper_id: str, **fields) -> None:
        cols = {
            "title": "title",
            "pages": "pages",
            "status": "status",
            "error": "error",
            "analysis_version": "analysis_version",
            "opened_at": "opened_at",
            "read_state": "read_state",
            "must_read": "must_read",
            "method": "method",
            "authors": "authors",
            "pub_year": "pub_year",
            "journal": "journal",
            "journal_abbr": "journal_abbr",
        }
        sets, args = [], []
        for k, v in fields.items():
            if k == "position":
                sets.append("position_json=?")
                args.append(json.dumps(v))
            elif k == "top_keywords":
                sets.append("top_keywords=?")
                args.append(None if v is None else json.dumps(v, ensure_ascii=False))
            elif k in cols:
                sets.append(f"{cols[k]}=?")
                args.append(v)
        if sets:
            args.append(paper_id)
            self.x(f"UPDATE papers SET {', '.join(sets)} WHERE id=?", args)

    def save_structure(self, paper_id: str, structure: dict) -> None:
        p = self.structure_path(paper_id)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(structure, ensure_ascii=False), encoding="utf-8")
        meta = {
            "translatableSegments": structure.get("stats", {}).get("translatableSegments", 0),
            "version": structure.get("version"),
            "sourceLang": langs.source_lang(structure),
            "visionChecked": 1,
            **_bad_meta(structure),
        }
        p.with_name("structure.meta.json").write_text(json.dumps(meta), encoding="utf-8")
        _replace(tmp, p)  # 바꾸는 것은 맨 끝에

    def load_structure(self, paper_id: str) -> Optional[dict]:
        p = self.structure_path(paper_id)
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    # -- Vision LLM 모드(vision.json, docs/private/vision-mode.md) ----------
    def _vision_path(self, paper_id: str) -> Path:
        return self.paper_dir(paper_id) / "vision.json"

    def load_vision(self, paper_id: str) -> dict:
        """pending: 읽어 저장했지만 아직 분석 결과에 넣지 않은 쪽. 없으면 빈 기록.
        깨졌거나 못 읽으면 오류를 올린다: 빈 것으로 보면 저장할 때 덮고, 다시 분석할 때 되살린 글이 사라진다"""
        empty = {"v": 1, "declined": False, "model": "", "pages": {}, "pending": []}
        try:
            data = {**empty, **json.loads(self._vision_path(paper_id).read_text(encoding="utf-8"))}
            if not _vision_shape(data):
                raise ValueError
        except FileNotFoundError:
            return empty
        except (ValueError, TypeError):
            raise ValueError(i18n.msg("vision.broken"))
        return data

    def save_vision(self, paper_id: str, data: dict) -> None:
        p = self._vision_path(paper_id)
        tmp = p.with_name("vision.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        _replace(tmp, p)

    def restored_pages(self, paper_id: str) -> Optional[dict]:
        """analyze_for(restored=…)에 넘길 저장된 쪽들. 없으면 None. 다시 분석하는 모든 곳에서 넘겨야 되살린 글이 남는다"""
        return self.load_vision(paper_id)["pages"] or None

    def vision_applied(self, paper_id: str, pages: dict) -> None:
        """pages(restored_pages)를 넣은 분석 결과를 저장한 뒤"""
        data = self.load_vision(paper_id)
        left = [n for n in data["pending"] if n not in pages]
        if left != data["pending"]:
            self.save_vision(paper_id, {**data, "pending": left})

    def vision_info(self, paper_id: str) -> Optional[dict]:
        """불량 쪽이 있는(있었던) 논문의 {state, pages, why, done, failed}. 정상 논문은 None이고 vision.json을 읽지 않는다"""
        meta = self.structure_path(paper_id).with_name("structure.meta.json")
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None  # 아직 분석 전
        if not d.get("visionChecked"):  # 이 칸이 생기기 전의 meta: 한 번 구해 더한다
            try:
                d = {**d, **_bad_meta(self.load_structure(paper_id) or {}), "visionChecked": 1}
                meta.write_text(json.dumps(d), encoding="utf-8")
            except (OSError, ValueError):  # 못 읽는 structure 하나 때문에 서재 목록이 안 뜨지 않게
                pass
        bad, restored = d.get("badPages") or {}, {str(n) for n in d.get("restoredPages") or []}
        if not bad and not restored:
            return None
        try:
            vision = self.load_vision(paper_id)
        except ValueError:  # 깨진 파일 하나 때문에 서재 목록이 안 뜨지 않게
            vision = {"declined": False, "pages": {}, "pending": []}
        saved = vision["pages"]
        pages = sorted(set(bad) | restored, key=int)
        done = sum(page_read(saved.get(n)) for n in pages)
        if (saved or restored) and done == len(pages) and restored >= set(pages) and not vision["pending"]:
            state = "done"
        elif vision["declined"]:  # 일부만 읽었어도 '나중에'를 고르면 더 묻지 않는다
            state = "declined"
        else:
            state = "partial" if saved or restored else "ask" if d.get("badLevel") == "warn" else "few"
        # 내 모델 파일이 없는 컴퓨터(모델 없이 만든 zip): 할 수 없는 일은 권하지 않는다(정상 논문과 같게)
        # shortcut: 기본 판의 파일만 본다(논문의 판을 알려면 structure를 읽어야 한다). 옛 판 파일만 없는 경우는 시작할 때 막힌다
        if state in ("ask", "few") and not (layout_model.DIR / layout_model.info()["file"]).is_file():
            return None
        return {
            "state": state,
            "pages": [int(n) for n in pages],
            "why": {n: bad.get(n) or (saved.get(n) or {}).get("why") or "scan" for n in pages},
            "done": done,
            "failed": sum(u.get("st") == "bad" for n in pages for u in (saved.get(n) or {}).get("units") or []),
        }

    def delete_paper(self, paper_id: str) -> None:
        with self._tx() as con:
            for t in _PAPER_TABLES:
                if DEMO and t == "usage_log":
                    continue  # 체험판: 하루·월 금액 상한을 세려고 논문을 지워도 남긴다
                con.execute(f"DELETE FROM {t} WHERE paper_id=?", (paper_id,))
            con.execute("DELETE FROM papers WHERE id=?", (paper_id,))
        d = self.paper_dir(paper_id)
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
            self._note_leftovers([d])

    def delete_all(self) -> None:
        with self._tx() as con:
            for t in (*_PAPER_TABLES, "papers", "folders", "chats", "chat_papers", "chat_messages"):
                con.execute(f"DELETE FROM {t}")
        if PAPERS_DIR.exists():
            shutil.rmtree(PAPERS_DIR, ignore_errors=True)
        PAPERS_DIR.mkdir(parents=True, exist_ok=True)
        self._note_leftovers(PAPERS_DIR.iterdir())
        with self._lock:
            self.db.execute("VACUUM")

    def _note_leftovers(self, dirs) -> None:
        """윈도우는 다른 스레드·프로그램이 연 파일을 못 지운다: 남은 폴더의 이름을 적어 둔다"""
        self.many("INSERT OR IGNORE INTO leftover_dirs (name) VALUES (?)", [(d.name,) for d in dirs if d.is_dir()])

    def sweep_leftovers(self) -> None:
        """켤 때: 지난번에 다 못 지운 폴더를 지운다. 적어 둔 이름만 지운다(DB에 없는 폴더를 찾아 지우면 DB를 예전 것으로 되돌려 놓은
        사용자의 자료를 지운다). 그사이 다시 넣은 논문(같은 PDF는 같은 번호)은 지우지 않는다"""
        for r in self.q("SELECT name FROM leftover_dirs"):
            d = PAPERS_DIR / r["name"]
            again = self.get_paper(r["name"])
            if not again:
                shutil.rmtree(d, ignore_errors=True)
            if again or not d.exists():
                self.x("DELETE FROM leftover_dirs WHERE name=?", (r["name"],))

    # -- 폴더 -------------------------------------------------------------
    # 논문 하나는 여러 폴더에 들 수 있다(paper_folders, 하나도 없으면 '폴더 없음'). 폴더 안에 폴더(parent_id), 같은 부모 안에 같은 이름은 하나만.
    # 폴더 차례는 position(형제끼리는 이 차례로). path는 '부모 / 자식' 이름(폴더 밖에서 이름만 보일 때)
    def list_folders(self) -> list[dict]:
        rows = self.q("SELECT id, name, created_at, position, parent_id FROM folders ORDER BY position IS NULL, position, name COLLATE NOCASE, id")
        out = [{"id": r["id"], "name": r["name"], "createdAt": r["created_at"], "position": r["position"], "parentId": r["parent_id"]} for r in rows]
        by = {f["id"]: f for f in out}
        for f in out:
            names, cur, seen = [], f, set()
            while cur and cur["id"] not in seen:
                seen.add(cur["id"])
                names.append(cur["name"])
                cur = by.get(cur["parentId"])
            f["path"] = " / ".join(reversed(names))
        return out

    def get_folder(self, folder_id: int) -> Optional[dict]:
        return next((f for f in self.list_folders() if f["id"] == folder_id), None)

    def folder_subtree(self, folder_id: int) -> set[int]:
        """이 폴더와 그 안의 모든 하위 폴더 번호"""
        rows = self.q("WITH RECURSIVE sub(id) AS (SELECT ? UNION SELECT f.id FROM folders f JOIN sub ON f.parent_id = sub.id) SELECT id FROM sub", (folder_id,))
        return {r["id"] for r in rows}

    def add_folder(self, name: str, parent_id: Optional[int] = None) -> int:
        """같은 부모 안에 같은 이름이 있으면 sqlite3.IntegrityError. 새 폴더는 맨 뒤에"""
        return self.x(
            "INSERT INTO folders (name, created_at, position, parent_id) VALUES (?,?,(SELECT COALESCE(MAX(position), -1) + 1 FROM folders),?)",
            (name, time.time(), parent_id),
        )

    def rename_folder(self, folder_id: int, name: str) -> None:
        self.x("UPDATE folders SET name=? WHERE id=?", (name, folder_id))

    def move_folder(self, folder_id: int, parent_id: Optional[int]) -> None:
        """다른 폴더 안(None이면 맨 위)의 맨 뒤로. 새 부모 안에 같은 이름이 있으면 sqlite3.IntegrityError. 자기 안으로 옮기지 않는지는 부르는 쪽이 본다"""
        self.x(
            "UPDATE folders SET parent_id=?, position=(SELECT COALESCE(MAX(position), -1) + 1 FROM folders) WHERE id=?",
            (parent_id, folder_id),
        )

    def delete_folder(self, folder_id: int) -> None:
        """폴더와 그 하위 폴더를 지운다. 든 논문은 다른 폴더에 그대로 있고, 다른 폴더가 없으면 '폴더 없음'으로 돌아간다."""
        with self._tx():
            ids = list(self.folder_subtree(folder_id))
            marks = ",".join("?" * len(ids))
            self.db.execute(f"UPDATE papers SET folder_id=NULL WHERE folder_id IN ({marks})", ids)
            self.db.execute(f"DELETE FROM paper_folders WHERE folder_id IN ({marks})", ids)
            self.db.execute(f"DELETE FROM folders WHERE id IN ({marks})", ids)

    def reorder_folders(self, folder_ids: list[int]) -> None:
        """폴더 차례를 이 차례로(있는 폴더 번호 전부)"""
        with self._tx():
            self.db.executemany("UPDATE folders SET position=? WHERE id=?", [(n, fid) for n, fid in enumerate(folder_ids)])

    def set_paper_folders(self, paper_id: str, folder_ids: list[int]) -> None:
        """논문이 든 폴더를 이 폴더들로 바꾼다(빈 목록은 '폴더 없음')"""
        now = time.time()
        with self._tx():
            self.db.execute("DELETE FROM paper_folders WHERE paper_id=?", (paper_id,))
            self.db.executemany("INSERT INTO paper_folders (paper_id, folder_id, added_at) VALUES (?,?,?)", [(paper_id, f, now) for f in folder_ids])
            # 예전 판으로 되돌릴 때만 쓰임, 읽지 않음: papers.folder_id에 첫 폴더(폴더 차례)
            self.db.execute(
                "UPDATE papers SET folder_id=(SELECT pf.folder_id FROM paper_folders pf JOIN folders f ON f.id = pf.folder_id WHERE pf.paper_id=?"
                " ORDER BY f.position IS NULL, f.position, f.name COLLATE NOCASE, f.id LIMIT 1) WHERE id=?",
                (paper_id, paper_id),
            )

    # -- 번역 -------------------------------------------------------------
    def get_translations(self, paper_id: str, lang: str = "ko") -> dict:
        rows = self.q("SELECT seg_id, src_hash, ko, model, created_at FROM translations WHERE paper_id=? AND lang=?", (paper_id, lang))
        return {r["seg_id"]: {"ko": r["ko"], "hash": r["src_hash"], "model": r["model"], "at": r["created_at"]} for r in rows}

    def translation_langs(self, paper_id: str) -> list[str]:
        return [r["lang"] for r in self.q("SELECT DISTINCT lang FROM translations WHERE paper_id=? ORDER BY lang", (paper_id,))]

    def save_translations(self, paper_id: str, items: list[tuple[str, str, str, str, str]], lang: str = "ko") -> None:
        """items: (seg_id, src_hash, ko, model, glossary_hash)"""
        now = time.time()
        self.many(
            "INSERT OR REPLACE INTO translations (paper_id, seg_id, src_hash, ko, model, glossary_hash, created_at, lang) VALUES (?,?,?,?,?,?,?,?)",
            [(paper_id, a, b, c, d, e, now, lang) for (a, b, c, d, e) in items],
        )

    def drop_translations(self, paper_id: str, seg_ids: list[str], lang: str = "ko") -> None:
        self.many("DELETE FROM translations WHERE paper_id=? AND seg_id=? AND lang=?", [(paper_id, s, lang) for s in seg_ids])

    def clear_translations(self, paper_id: str, lang: str = "ko") -> None:
        self.x("DELETE FROM translations WHERE paper_id=? AND lang=?", (paper_id, lang))

    def remap_segments(self, paper_id: str, mapping: dict, extra_rows: Optional[dict] = None, by_lang: Optional[dict] = None, structure: Optional[dict] = None) -> dict:
        """다시 분석해서 문단 번호가 바뀌었을 때 번역·요약·대화의 문단 번호를 새 번호로 고친다.

        mapping: 예전 ID → 새 ID(없으면 None). 글이 그대로인 문단의 번역은 그대로 살아 있고,
        글이 바뀐 문단은 원문 해시가 달라 '남은 문단 번역' 때 다시 번역된다.
        extra_rows: {새 ID: (번역, 원문 해시, 모델)} — 나뉘거나 수식 조각이 다시 묶인 문단에 옮겨 담은 번역(같은 거래 안에서 덮어쓴다)
        by_lang: 한국어가 아닌 번역의 {언어: (mapping, extra_rows)}(언어마다 migrate.plan을 따로 돌린 것). 없으면 그 언어도 mapping을 쓴다
        structure: 새 분석 결과. 번호 옮기기와 함께 저장한다(둘 가운데 하나라도 안 되면 둘 다 그대로).
        shortcut: 파일을 바꾸고 DB를 확정하는 사이(디스크 쓰기 한 번)에 PC가 꺼지면 어긋날 수 있음(번역이 '이전 번역'으로 보임), 그런 일이 보이면 분석 결과의 표시를 DB에도 적어 견주기"""

        def fix_markers(md: str) -> str:
            def rep(m):  # 옮긴 글은 그대로 둔다
                out: list[tuple[str, str]] = []
                for sid, q in segmarks.items(m.group(1)):
                    nid = mapping.get(sid)
                    if nid and all(nid != k for k, _ in out):
                        out.append((nid, q))
                return "[[" + ",".join(f'{i}:"{q}"' if q else i for i, q in out) + "]]" if out else ""

            return segmarks.MARK_RE.sub(rep, md or "")

        stats = {"translations": 0, "summary": 0, "messages": 0}
        with self._tx() as con:
            self._remap_in_tx(con, paper_id, mapping, fix_markers, stats, by_lang or {})
            now = time.time()
            for lang, rows in [("ko", extra_rows or {})] + [(lg, r or {}) for lg, (_, r) in (by_lang or {}).items()]:
                if rows:
                    con.executemany(
                        "INSERT OR REPLACE INTO translations (paper_id, seg_id, src_hash, ko, model, glossary_hash, created_at, lang) VALUES (?,?,?,?,?,?,?,?)",
                        [(paper_id, sid, h, ko, model or "", "", now, lang) for sid, (ko, h, model) in rows.items()],
                    )
                    stats["migrated"] = stats.get("migrated", 0) + len(rows)
            if structure is not None:
                self.save_structure(paper_id, structure)
        return stats

    @staticmethod
    def _remap_in_tx(con, paper_id: str, mapping: dict, fix_markers, stats: dict, by_lang: Optional[dict] = None) -> None:
        rows = con.execute(
            "SELECT seg_id, src_hash, ko, model, glossary_hash, created_at, lang FROM translations WHERE paper_id=?", (paper_id,)
        ).fetchall()
        new_rows = {}
        for r in rows:
            mp = (by_lang or {}).get(r["lang"], (mapping,))[0] if r["lang"] != "ko" else mapping
            nid = mp.get(r["seg_id"]) if r["seg_id"] in mp else r["seg_id"]
            if nid and (nid, r["lang"]) not in new_rows:
                new_rows[(nid, r["lang"])] = (paper_id, nid, r["src_hash"], r["ko"], r["model"], r["glossary_hash"], r["created_at"], r["lang"])
        con.execute("DELETE FROM translations WHERE paper_id=?", (paper_id,))
        con.executemany(
            "INSERT INTO translations (paper_id, seg_id, src_hash, ko, model, glossary_hash, created_at, lang) VALUES (?,?,?,?,?,?,?,?)",
            list(new_rows.values()),
        )
        stats["translations"] = len(new_rows)
        for srow in con.execute("SELECT content_json, lang FROM summaries WHERE paper_id=?", (paper_id,)).fetchall():
            d = json.loads(srow["content_json"])
            if isinstance(d.get("markdown"), str):
                d["markdown"] = fix_markers(d["markdown"])
                con.execute("UPDATE summaries SET content_json=? WHERE paper_id=? AND lang=?", (json.dumps(d, ensure_ascii=False), paper_id, srow["lang"]))
                stats["summary"] = stats.get("summary", 0) + 1
        for m in con.execute("SELECT id, role, content, payload_json FROM messages WHERE paper_id=?", (paper_id,)).fetchall():
            content = fix_markers(m["content"]) if m["role"] == "assistant" else m["content"]
            payload = json.loads(m["payload_json"] or "{}")
            sel = payload.get("selection")
            if isinstance(sel, dict) and sel.get("segIds"):
                sel["segIds"] = [i for i in dict.fromkeys(mapping.get(x) for x in sel["segIds"]) if i]
            con.execute(
                "UPDATE messages SET content=?, payload_json=? WHERE id=?",
                (content, json.dumps(payload, ensure_ascii=False), m["id"]),
            )
            stats["messages"] += 1
        # 여러 논문 대화의 답에 붙은 이 논문의 근거 표시([[P2:s12]])와 그 쪽 번호·문단 앞부분(payload의 cites)
        for cp in con.execute("SELECT chat_id, n FROM chat_papers WHERE paper_id=?", (paper_id,)).fetchall():
            n = str(cp["n"])

            def fix_chat(m, n=n):
                if m.group(1) != n:
                    return m.group(0)
                ids = [i for i in dict.fromkeys(mapping[x] if x in mapping else x for x in m.group(2).split(",")) if i]
                return f"[[P{n}:{','.join(ids)}]]" if ids else ""

            rows = con.execute("SELECT id, content, payload_json FROM chat_messages WHERE chat_id=? AND role='assistant'", (cp["chat_id"],)).fetchall()
            for m in rows:
                payload = json.loads(m["payload_json"] or "{}")
                cites = payload.get("cites")
                if isinstance(cites, dict):
                    moved = {}
                    for key, v in cites.items():
                        num, _, sid = key.partition(":")
                        if num == n and sid in mapping:
                            if mapping[sid]:
                                moved[f"{n}:{mapping[sid]}"] = v
                        else:
                            moved[key] = v
                    payload["cites"] = moved
                con.execute(
                    "UPDATE chat_messages SET content=?, payload_json=? WHERE id=?",
                    (_CHAT_MARK_RE.sub(fix_chat, m["content"] or ""), json.dumps(payload, ensure_ascii=False), m["id"]),
                )
                stats["chatMessages"] = stats.get("chatMessages", 0) + 1
        # 형광펜·메모의 문단 번호(원문 PDF에 칠한 자리와 메모를 붙인 자리는 쪽 위의 위치라 그대로).
        # 번역 글에 칠한 문단이 없어지면 그 조각만 빼고, 형광펜은 남긴다(화면에는 안 보인다)
        for m in con.execute("SELECT id, seg, anchor_json FROM marks WHERE paper_id=?", (paper_id,)).fetchall():
            a = json.loads(m["anchor_json"] or "{}")
            if isinstance(a.get("ko"), list):
                a["ko"] = [{**k, "seg": mapping.get(k.get("seg"))} if k.get("seg") in mapping else k for k in a["ko"] if isinstance(k, dict)]
                a["ko"] = [k for k in a["ko"] if k.get("seg")]
            seg = mapping.get(m["seg"]) if m["seg"] in mapping else m["seg"]
            con.execute("UPDATE marks SET seg=?, anchor_json=? WHERE id=?", (seg, json.dumps(a, ensure_ascii=False), m["id"]))
        # 읽던 자리의 문단 번호(번역 보기에서 그 문단으로 돌아갈 때 쓴다)
        prow = con.execute("SELECT position_json FROM papers WHERE id=?", (paper_id,)).fetchone()
        if prow and prow["position_json"]:
            try:
                pos = json.loads(prow["position_json"])
            except ValueError:
                pos = None
            if isinstance(pos, dict) and isinstance(pos.get("seg"), str) and pos["seg"] in mapping:
                nid = mapping.get(pos["seg"])
                if nid:
                    pos["seg"] = nid
                else:
                    pos.pop("seg", None)
            # 겹쳐 보기에서 원문으로 둔 문단
            if isinstance(pos, dict) and isinstance(pos.get("orig"), list):
                pos["orig"] = [i for i in dict.fromkeys(mapping.get(x) for x in pos["orig"]) if i]
            if isinstance(pos, dict):
                con.execute("UPDATE papers SET position_json=? WHERE id=?", (json.dumps(pos, ensure_ascii=False), paper_id))

    # -- 요약 -------------------------------------------------------------
    def get_summary(self, paper_id: str, lang: str = "ko", relocate: bool = True) -> Optional[dict]:
        """relocate: 옛 번호로 남은 근거를 바로잡는다(문단 파일을 읽는다). 근거를 안 쓰는 서재 목록만 끈다"""
        rows = self.q("SELECT model, content_json, created_at FROM summaries WHERE paper_id=? AND lang=?", (paper_id, lang))
        if not rows:
            return None
        d = json.loads(rows[0]["content_json"])
        if relocate and isinstance(d.get("markdown"), str):
            d["markdown"] = segmarks.relocate(d["markdown"], lambda: (self.load_structure(paper_id) or {}).get("segments", []))
        d["model"] = rows[0]["model"]
        d["createdAt"] = rows[0]["created_at"]
        return d

    def save_summary(self, paper_id: str, model: str, content: dict, lang: str = "ko") -> None:
        self.x(
            "INSERT OR REPLACE INTO summaries (paper_id, model, content_json, created_at, lang) VALUES (?,?,?,?,?)",
            (paper_id, model, json.dumps(content, ensure_ascii=False), time.time(), lang),
        )

    def summary_langs(self, paper_id: str) -> list[str]:
        return [r["lang"] for r in self.q("SELECT lang FROM summaries WHERE paper_id=? ORDER BY lang", (paper_id,))]

    # -- 대화 -------------------------------------------------------------
    def add_message(self, paper_id: str, role: str, action: str, content: str, payload: dict) -> int:
        """답을 받는 사이에 지운 논문이면 저장하지 않고 0(같은 PDF를 다시 넣으면 번호가 같아 옛 답이 따라온다)"""
        if not self.q("SELECT 1 FROM papers WHERE id=?", (paper_id,)):
            return 0
        return self.x(
            "INSERT INTO messages (paper_id, role, action, content, payload_json, created_at) VALUES (?,?,?,?,?,?)",
            (paper_id, role, action, content, json.dumps(payload, ensure_ascii=False), time.time()),
        )

    def get_messages(self, paper_id: str, limit: int = 500) -> list[dict]:
        rows = self.q(
            "SELECT id, role, action, content, payload_json, created_at FROM messages WHERE paper_id=? ORDER BY id DESC LIMIT ?",
            (paper_id, limit),
        )
        out = []
        for r in reversed(rows):
            out.append(
                {
                    "id": r["id"],
                    "role": r["role"],
                    "action": r["action"],
                    "content": r["content"],
                    "payload": json.loads(r["payload_json"] or "{}"),
                    "createdAt": r["created_at"],
                }
            )
        return out

    def update_message_payload(self, msg_id: int, extra: dict) -> None:
        rows = self.q("SELECT payload_json FROM messages WHERE id=?", (msg_id,))
        if not rows:
            return
        payload = json.loads(rows[0]["payload_json"] or "{}")
        payload.update(extra)
        self.x("UPDATE messages SET payload_json=? WHERE id=?", (json.dumps(payload, ensure_ascii=False), msg_id))

    def clear_messages(self, paper_id: str) -> None:
        """대화를 지우면 논문 위의 질문 표시도 함께 지운다"""
        self.x("DELETE FROM messages WHERE paper_id=?", (paper_id,))
        self.x("DELETE FROM marks WHERE paper_id=? AND kind='ask'", (paper_id,))

    # -- 여러 논문 대화 ----------------------------------------------------
    # 대화마다 논문 목록(chat_papers)과 주고받은 말(chat_messages). 논문을 지워도 대화는 남고 그 논문은 '지운 논문'으로 보인다.
    def list_chats(self) -> list[dict]:
        rows = self.q("SELECT * FROM chats ORDER BY updated_at DESC, id DESC")
        papers = self._chat_papers([r["id"] for r in rows])
        asked = {r["chat_id"]: r["n"] for r in self.q("SELECT chat_id, COUNT(*) n FROM chat_messages WHERE role='user' GROUP BY chat_id")}
        return [self._chat_row(r, papers.get(r["id"], []), asked.get(r["id"], 0)) for r in rows]

    def get_chat(self, chat_id: int) -> Optional[dict]:
        rows = self.q("SELECT * FROM chats WHERE id=?", (chat_id,))
        if not rows:
            return None
        asked = self.q("SELECT COUNT(*) n FROM chat_messages WHERE chat_id=? AND role='user'", (chat_id,))[0]["n"]
        return self._chat_row(rows[0], self._chat_papers([chat_id]).get(chat_id, []), asked)

    def _chat_papers(self, chat_ids: list[int]) -> dict[int, list[dict]]:
        if not chat_ids:
            return {}
        marks = ",".join("?" * len(chat_ids))
        rows = self.q(
            f"SELECT c.chat_id, c.n, c.paper_id, c.title, c.removed, p.title AS now_title, p.status FROM chat_papers c"
            f" LEFT JOIN papers p ON p.id = c.paper_id WHERE c.chat_id IN ({marks}) ORDER BY c.chat_id, c.n",
            chat_ids,
        )
        out: dict[int, list[dict]] = {}
        for r in rows:
            missing = r["status"] is None  # 서재에서 지운 논문
            title = r["title"] if missing else r["now_title"]
            if not missing and title != r["title"]:  # 분석이 끝나 제목이 바뀌었으면 기억해 둔다(지운 뒤에도 보이도록)
                self.x("UPDATE chat_papers SET title=? WHERE chat_id=? AND n=?", (title, r["chat_id"], r["n"]))
            out.setdefault(r["chat_id"], []).append(
                {"n": r["n"], "id": r["paper_id"], "title": title or "", "removed": bool(r["removed"]), "missing": missing, "status": r["status"]}
            )
        return out

    @staticmethod
    def _chat_row(r: sqlite3.Row, papers: list[dict], asked: int) -> dict:
        return {
            "id": r["id"],
            "title": r["title"],
            "titleAuto": bool(r["title_auto"]),
            "folderId": r["folder_id"],
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
            "papers": papers,
            "questions": asked,
        }

    def add_chat(self, title: str, title_auto: bool, folder_id: Optional[int], papers: list[tuple[str, str]]) -> int:
        """papers: (논문 번호, 제목). 차례대로 1번부터 번호를 붙인다."""
        now = time.time()
        with self._tx():
            cid = self.db.execute(
                "INSERT INTO chats (title, title_auto, folder_id, created_at, updated_at) VALUES (?,?,?,?,?)",
                (title, int(title_auto), folder_id, now, now),
            ).lastrowid
            self.db.executemany(
                "INSERT INTO chat_papers (chat_id, n, paper_id, title, removed) VALUES (?,?,?,?,0)",
                [(cid, i, pid, t) for i, (pid, t) in enumerate(papers, 1)],
            )
        return cid

    def update_chat(self, chat_id: int, title: str, title_auto: bool) -> None:
        self.x("UPDATE chats SET title=?, title_auto=? WHERE id=?", (title, int(title_auto), chat_id))

    def set_chat_papers(self, chat_id: int, add: list[tuple[str, str]], remove: set[str]) -> None:
        """논문을 더하거나 뺀다. 뺀 논문은 줄을 남기고(removed) 다시 더하면 예전 번호를 그대로 쓴다."""
        with self._tx():
            have = {r["paper_id"]: r["n"] for r in self.db.execute("SELECT paper_id, n FROM chat_papers WHERE chat_id=?", (chat_id,))}
            top = max(have.values(), default=0)
            for pid, title in add:
                if pid in have:
                    self.db.execute("UPDATE chat_papers SET removed=0 WHERE chat_id=? AND n=?", (chat_id, have[pid]))
                else:
                    top += 1
                    have[pid] = top
                    self.db.execute("INSERT INTO chat_papers (chat_id, n, paper_id, title, removed) VALUES (?,?,?,?,0)", (chat_id, top, pid, title))
            for pid in remove:
                if pid in have:
                    self.db.execute("UPDATE chat_papers SET removed=1 WHERE chat_id=? AND n=?", (chat_id, have[pid]))
            self.db.execute("UPDATE chats SET updated_at=? WHERE id=?", (time.time(), chat_id))

    def delete_chat(self, chat_id: int) -> None:
        with self._tx():
            for t in ("chat_messages", "chat_papers"):
                self.db.execute(f"DELETE FROM {t} WHERE chat_id=?", (chat_id,))
            self.db.execute("DELETE FROM chats WHERE id=?", (chat_id,))

    def chats_with_paper(self, paper_id: str) -> list[int]:
        return [r["chat_id"] for r in self.q("SELECT DISTINCT chat_id FROM chat_papers WHERE paper_id=?", (paper_id,))]

    def add_chat_message(self, chat_id: int, role: str, content: str, payload: dict) -> int:
        """답을 받는 사이에 지운 대화면 저장하지 않고 0"""
        if not self.q("SELECT 1 FROM chats WHERE id=?", (chat_id,)):
            return 0
        now = time.time()
        mid = self.x(
            "INSERT INTO chat_messages (chat_id, role, content, payload_json, created_at) VALUES (?,?,?,?,?)",
            (chat_id, role, content, json.dumps(payload, ensure_ascii=False), now),
        )
        self.x("UPDATE chats SET updated_at=? WHERE id=?", (now, chat_id))
        return mid

    def delete_chat_messages(self, chat_id: int, ids: list[int]) -> None:
        with self._tx():
            for mid in ids:
                self.db.execute("DELETE FROM chat_messages WHERE chat_id=? AND id=?", (chat_id, mid))

    def get_chat_messages(self, chat_id: int, limit: int = 500) -> list[dict]:
        rows = self.q(
            "SELECT id, role, content, payload_json, created_at FROM chat_messages WHERE chat_id=? ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        )
        return [
            {"id": r["id"], "role": r["role"], "content": r["content"], "payload": json.loads(r["payload_json"] or "{}"), "createdAt": r["created_at"]}
            for r in reversed(rows)
        ]

    # -- 형광펜·메모·노트 --------------------------------------------------
    @staticmethod
    def _mark_row(r: sqlite3.Row) -> dict:
        a = json.loads(r["anchor_json"] or "{}")
        d = {
            "id": r["id"],
            "kind": r["kind"],
            "color": r["color"],
            "page": r["page"],
            "x": r["x"],
            "y": r["y"],
            "seg": r["seg"],
            "quote": r["quote"] or "",
            "note": r["note"] or "",
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
        }
        if isinstance(a.get("rects"), list):
            d["rects"] = a["rects"]
        if isinstance(a.get("ko"), list):
            d["ko"] = a["ko"]
            d["lang"] = a.get("lang") or "ko"  # 칠한 번역 글의 언어
        if isinstance(a.get("koPair"), list):
            d["koPair"] = a["koPair"]  # 원문에서 고른 글과 뜻이 같은 번역 글(AI가 찾음, 번역으로 덮으면 밑줄을 그 한글에)
            d["koPairLang"] = a.get("koPairLang") or "ko"
        if isinstance(a.get("enPair"), list):
            d["enPair"] = a["enPair"]  # 번역 글에서 고른 글과 뜻이 같은 원문의 글자 자리(AI가 찾음, 원문으로 보면 그 영어에)
        if r["kind"] not in PAINT_KINDS:
            d["folded"] = bool(a.get("folded"))
        if r["kind"] == "ask":
            d["msg"] = a.get("msg")
        return d

    def list_marks(self, paper_id: str) -> list[dict]:
        rows = self.q("SELECT * FROM marks WHERE paper_id=? ORDER BY page, y, id", (paper_id,))
        return [self._mark_row(r) for r in rows]

    def get_mark(self, paper_id: str, mark_id: int) -> Optional[dict]:
        rows = self.q("SELECT * FROM marks WHERE paper_id=? AND id=?", (paper_id, mark_id))
        return self._mark_row(rows[0]) if rows else None

    def add_mark(self, paper_id: str, kind: str, fields: dict, anchor: dict, quote: str) -> int:
        now = time.time()
        return self.x(
            "INSERT INTO marks (paper_id, kind, color, page, x, y, seg, anchor_json, quote, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (paper_id, kind, fields["color"], fields["page"], fields["x"], fields["y"], fields["seg"], json.dumps(anchor, ensure_ascii=False), quote, fields["note"], now, now),
        )

    def update_mark(self, mark_id: int, fields: dict) -> None:
        """fields: color, page, x, y, seg, note, folded(메모를 접어 둠), koPair(짝인 번역 글)·enPair(짝인 원문 자리, 둘 다 서버가 찾아 넣는다) 중 바꿀 것.
        koPair·enPair만 바꾸면 고친 시각은 그대로(사용자가 고친 것이 아니다)"""
        cols = [k for k in ("color", "page", "x", "y", "seg", "note") if k in fields]
        sets, args = [f"{k}=?" for k in cols], [fields[k] for k in cols]
        with self._lock:
            if "folded" in fields or "koPair" in fields or "enPair" in fields:
                if fields.get("koPairLang") == "ko":
                    fields = {k: v for k, v in fields.items() if k != "koPairLang"}
                row = self.db.execute("SELECT anchor_json FROM marks WHERE id=?", (mark_id,)).fetchone()
                a = json.loads(row["anchor_json"] or "{}") if row else {}
                if "folded" in fields:
                    a["folded"] = bool(fields["folded"])
                for k in ("koPair", "enPair"):
                    if k in fields:
                        a[k] = fields[k]
                if "koPair" in fields:
                    # 한국어 짝은 예전처럼 언어 표시 없이
                    if "koPairLang" in fields:
                        a["koPairLang"] = fields["koPairLang"]
                    else:
                        a.pop("koPairLang", None)
                sets.append("anchor_json=?")
                args.append(json.dumps(a, ensure_ascii=False))
            if cols or "folded" in fields:
                sets.append("updated_at=?")
                args.append(time.time())
            self.db.execute(f"UPDATE marks SET {', '.join(sets)} WHERE id=?", (*args, mark_id))

    def delete_mark(self, mark_id: int) -> None:
        self.x("DELETE FROM marks WHERE id=?", (mark_id,))

    def list_reports(self, paper_id: str) -> list[dict]:
        """화면용 신고 목록(블록은 빼고)"""
        rows = self.q("SELECT id, page, bbox_json, note, engine, model, created_at FROM reports WHERE paper_id=? ORDER BY page, id", (paper_id,))
        return [{"id": r["id"], "page": r["page"], "bbox": json.loads(r["bbox_json"]), "note": r["note"] or "", "engine": r["engine"], "model": r["model"], "created": r["created_at"]} for r in rows]

    def add_report(self, paper_id: str, page: int, bbox: list, note: str, engine: Optional[str], model: Optional[str], blocks: list) -> int:
        return self.x(
            "INSERT INTO reports (paper_id, page, bbox_json, note, engine, model, blocks_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (paper_id, page, json.dumps(bbox), note, engine, model, json.dumps(blocks, ensure_ascii=False), time.time()),
        )

    def delete_report(self, paper_id: str, report_id: int) -> int:
        """지운 줄 수(x()는 lastrowid를 먼저 돌려줘서 쓰지 않는다)"""
        with self._lock:
            return self.db.execute("DELETE FROM reports WHERE paper_id=? AND id=?", (paper_id, report_id)).rowcount

    def get_note(self, paper_id: str) -> dict:
        rows = self.q("SELECT content, updated_at FROM paper_notes WHERE paper_id=?", (paper_id,))
        content, at = (rows[0]["content"] or "", rows[0]["updated_at"]) if rows else ("", None)
        saved_at, by = self.note_by.get(paper_id, (None, None))
        return {"content": content, "updatedAt": at, "by": by if saved_at == at else None}

    def save_note(self, paper_id: str, content: str, by: Optional[str] = None) -> None:
        # 시각은 판 번호로도 쓰므로(PUT note의 base) PC 시계가 뒤로 가도 늘 커진다
        at = max(time.time(), (self.get_note(paper_id)["updatedAt"] or 0) + 0.001)
        self.x("INSERT OR REPLACE INTO paper_notes (paper_id, content, updated_at) VALUES (?,?,?)", (paper_id, content, at))
        self.note_by[paper_id] = (at, by)

    # -- 캐시 -------------------------------------------------------------
    def cache_get(self, key: str) -> Optional[dict]:
        rows = self.q("SELECT value_json FROM ai_cache WHERE key=?", (key,))
        return json.loads(rows[0]["value_json"]) if rows else None

    def cache_put(self, key: str, paper_id: str, value: dict) -> None:
        self.x(
            "INSERT OR REPLACE INTO ai_cache (key, paper_id, value_json, created_at) VALUES (?,?,?,?)",
            (key, paper_id, json.dumps(value, ensure_ascii=False), time.time()),
        )

    # -- 사용량 -----------------------------------------------------------
    def log_usage(self, paper_id: str, task: str, model: str, u: dict, cost: float) -> None:
        self.x(
            "INSERT INTO usage_log (paper_id, task, model, input_tokens, output_tokens, cache_write_tokens, cache_read_tokens, cost_usd, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                paper_id,
                task,
                model,
                u.get("input", 0),
                u.get("output", 0),
                u.get("cacheWrite", 0),
                u.get("cacheRead", 0),
                cost,
                time.time(),
            ),
        )

    def usage_summary(self, paper_id: Optional[str] = None) -> dict:
        where, args = ("WHERE paper_id=?", (paper_id,)) if paper_id else ("", ())
        rows = self.q(
            f"SELECT task, model, SUM(input_tokens) i, SUM(output_tokens) o, SUM(cache_write_tokens) cw, SUM(cache_read_tokens) cr,"
            f" SUM(cost_usd) c, COUNT(*) n FROM usage_log {where} GROUP BY task, model",
            args,
        )
        items = [
            {
                "task": r["task"],
                "model": r["model"],
                "input": r["i"] or 0,
                "output": r["o"] or 0,
                "cacheWrite": r["cw"] or 0,
                "cacheRead": r["cr"] or 0,
                "costUsd": round(r["c"] or 0, 4),
                "calls": r["n"],
            }
            for r in rows
        ]
        return {"items": items, "totalCostUsd": round(sum(i["costUsd"] for i in items), 4)}

    def data_size(self) -> int:
        total = 0
        for p in PAPERS_DIR.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
        try:
            total += DB_PATH.stat().st_size
        except OSError:
            pass
        return total
