"""AI를 쓰는 주소를 모두 불러 본다(서버 창 없이, 새 복사본 data로). 연결 방식 셋: cc(Claude 구독), api(Claude API 키), demo(체험판, Gemini).

사용: ai.py <cc|api|demo> prompts <적을 파일.jsonl>   가짜 AI로 끝까지 돌리며 AI에 보내는 글을 적는다(바이트까지 견줄 것)
      ai.py <cc|api|demo> block     시험 서버의 AI 막기가 정말 듣는가: 모든 주소가 '시험 서버: AI 호출 금지'로 끝나고,
                                    claude 실행·AI 서버 접속(fake_ai가 그 아래에서 셈)까지 간 것이 0이어야 한다
      ai.py <cc|api|demo> control   막기를 일부러 빼면 모든 주소가 그 아래까지 가는가(위 점검이 헛돌지 않는다는 확인)
"""

import json
import logging
import os
import sqlite3
import sys
import time
from pathlib import Path

from common import ROOT, TMP, config, fresh_copy, lock_port

MODE, WHAT = sys.argv[1], sys.argv[2]
VISITOR = "a" * 32
BLOCKED = "시험 서버: AI 호출 금지"


def prepare() -> tuple[str, list[str]]:
    """복사본을 만들고 환경을 정한다: AI가 할 일이 남아 있게 용어 목록·수식 글자·요약 몇 개를 지운다. (주로 쓸 논문, 작은 논문들)"""
    data = fresh_copy(f"ai-{MODE}-{WHAT}")
    pid, small = config()["ai"]["paper"], config()["ai"]["small"]
    for f in ("terms.json", "mathtex.json"):
        for p in (pid, *small):
            (data / "papers" / p / f).unlink(missing_ok=True)
    marks = ",".join("?" * len(small))
    db = sqlite3.connect(data / "paperlens.db")
    db.execute(f"DELETE FROM summaries WHERE paper_id IN ({marks})", small)
    db.execute(f"DELETE FROM translations WHERE paper_id IN ({marks})", small)
    db.execute(f"UPDATE papers SET method=NULL, top_keywords=NULL, authors=NULL WHERE id IN ({marks})", small)
    db.execute("DELETE FROM ai_cache")
    # 영어 번역도 있는 것으로: AI가 막혔을 때도 영어 쪽 밑줄 짝 찾기가 AI까지 가게
    db.execute("INSERT OR IGNORE INTO translations SELECT paper_id, seg_id, src_hash, ko, model, glossary_hash, created_at, 'en' FROM translations WHERE paper_id=?", (pid,))
    if MODE == "demo":
        db.execute("UPDATE papers SET owner=?, opened_at=?", (VISITOR, time.time()))
    db.commit()
    db.close()
    s = json.loads((data / "settings.json").read_text(encoding="utf-8"))
    s["translation"]["concurrency"] = 1  # 보내는 차례가 늘 같게
    if MODE == "api":
        s.update(engine="api", models={}, effort={"translate": "low", "summary": "", "qa": "medium"})
        s["models"] = {"translate": "claude-sonnet-5-5", "summary": "claude-opus-5-5", "qa": "claude-sonnet-5-5"}
    (data / "settings.json").write_text(json.dumps(s), encoding="utf-8")
    os.environ.update(PAPERLENS_DATA_DIR=str(data), ANTHROPIC_API_KEY="sk-ant-" + "test-not-real-" * 4 if MODE == "api" else "")
    if MODE == "demo":
        os.environ.update(PAPERLENS_MODE="demo", GEMINI_API_KEY="test-not-real", PAPERLENS_DEMO_DAY_USD="1000", PAPERLENS_DEMO_MONTH_USD="1000",
                          **{f"PAPERLENS_DEMO_LIMIT_{k}": "1000" for k in ("UPLOAD", "TRANSLATE", "SUMMARY", "ASK")})
    return pid, small


def main() -> None:
    _lock = lock_port()
    pid, small = prepare()
    sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "dev")]
    import fake_ai
    import nosync
    from test_server import block_ai

    log = Path(sys.argv[3]).resolve() if WHAT == "prompts" else None
    raw = TMP / f"ai-{MODE}-{WHAT}.log"
    fake_ai.install(answer=bool(log), log=raw if log else None, strict=True)

    nosync.install()
    from fastapi.testclient import TestClient

    from paperlens import config as app_config, server

    if WHAT == "block":
        block_ai()
    logged: list[str] = []  # 앱이 로그로만 남기는 실패(번역 묶음)도 본다
    h = logging.Handler()
    h.emit = lambda rec: logged.append(rec.getMessage() + (str(rec.exc_info[1]) if rec.exc_info else ""))
    logging.getLogger().handlers = [h]
    port = app_config.PORT
    rows, bad = [], []

    with TestClient(server.app, base_url=f"http://127.0.0.1:{port}", headers={"x-paperlens": "1", "origin": f"http://127.0.0.1:{port}"}) as c:
        if MODE == "demo":
            c.cookies.set("pl_vid", VISITOR, domain="127.0.0.1")
        st = c.get(f"/api/papers/{pid}/structure").json()
        marks = c.get(f"/api/papers/{pid}/marks").json()["marks"]
        segs = [s for s in st["segments"] if s.get("translatable") and s["kind"] == "text"]
        box = next(s for s in st["segments"] if "□" in s["text"])  # 수식 글자를 그림에서 읽는 길까지
        pick = {"text": box["plain"][:300], "page": box["page"], "segIds": [box["id"]]}
        plain = {"text": segs[2]["plain"][:200], "page": segs[2]["page"], "segIds": [segs[2]["id"]]}
        ask = f"/api/papers/{pid}/ask"

        def call(name: str, method: str, path: str, body=None, uses_ai: bool = True, mixed: bool = False):
            """한 주소를 부르고, 백그라운드 작업까지 끝나기를 기다린다. mixed: 동시에 보내 차례가 바뀔 수 있는 것(적을 때 가지런히)"""
            before, seen = len(fake_ai.leaks), set(server.state.jobs.jobs)
            logged.clear()
            t0 = time.time()
            r = c.request(method, path, json=body)
            text = r.text
            while any(j.status == "running" for j in server.state.jobs.jobs.values()):
                if time.time() - t0 > 180:
                    bad.append(f"{name}: 작업이 안 끝남")
                    break
                time.sleep(0.02)
            jobs = [j.to_dict() for k, j in server.state.jobs.jobs.items() if k not in seen]
            text += json.dumps(jobs, ensure_ascii=False) + "\n".join(logged)
            leaked = len(fake_ai.leaks) - before
            if log:
                lines = raw.read_text(encoding="utf-8").splitlines()
                raw.write_text("", encoding="utf-8")
                got = [json.loads(x) for x in (sorted(lines) if mixed else lines)]
                rows.extend({"call": name, **g} for g in got)
                if r.status_code != 200 or '"type": "error"' in r.text or any(j["status"] != "done" or (j["result"] or {}).get("failed") for j in jobs):
                    bad.append(f"{name}: 끝까지 돌지 않음 {r.status_code} {text[:300]}")
                if bool(got) != uses_ai:
                    bad.append(f"{name}: AI에 보낸 글 {len(got)}개")
                print(f"  {name}: {len(got)}번 보냄 ({time.time() - t0:.1f}초)")
            elif WHAT == "block":
                if leaked:
                    bad.append(f"{name}: 막기를 뚫고 {leaked}번 나감: {fake_ai.leaks[-1]}")
                if uses_ai and BLOCKED not in text:
                    bad.append(f"{name}: 막기까지 가지 않음 {r.status_code} {text[:300]}")
                print(f"  {name}: {'막힘' if BLOCKED in text else '-'}")
            else:
                if uses_ai and not leaked:
                    bad.append(f"{name}: AI까지 가지 않음 {r.status_code} {text[:300]}")
                print(f"  {name}: {leaked}번 나감")
            return r

        def last_ids():
            m = c.get(f"/api/papers/{pid}/messages").json()["messages"]
            return next(x["id"] for x in reversed(m) if x["role"] == "user"), next(x["id"] for x in reversed(m) if x["role"] == "assistant")

        for lang in ("ko", "en"):
            tag = f"{lang}/"
            if MODE != "demo":
                assert c.put("/api/settings", json={"outputLanguage": lang}).status_code == 200
            b = {"lang": lang}
            call(tag + "질문", "POST", ask, {**b, "action": "ask", "question": "이 식은 무엇인가요?", "selection": pick})
            u, a = last_ids()
            call(tag + "답 인용해 이어 묻기", "POST", ask, {**b, "action": "ask", "question": "더 설명해 주세요", "selection": plain, "historyIds": [u], "answerQuote": {"text": "정해진 시험", "msg": a}})
            call(tag + "대화 이어 묻기", "POST", ask, {**b, "action": "ask", "question": "요점은?"})
            call(tag + "쉽게 설명", "POST", ask, {**b, "action": "explain", "selection": plain})
            call(tag + "고른 글 번역", "POST", ask, {**b, "action": "translate", "selection": pick})
            call(tag + "영역 질문", "POST", ask, {**b, "action": "region", "question": "", "region": {"page": 2, "bbox": [0.1, 0.1, 0.6, 0.4]}})
            call(tag + "전체 번역", "POST", f"/api/papers/{pid}/translate", {**b, "force": True})
            call(tag + "요약", "POST", f"/api/papers/{pid}/summary", {**b, "force": True})
            if MODE == "demo":
                continue
            rects = next(m for m in marks if m["kind"] in ("hl", "ul") and m.get("rects"))
            ko = next(m for m in marks if m["kind"] in ("hl", "ul") and m.get("ko"))
            call(tag + "밑줄 짝(번역에서)", "POST", f"/api/papers/{pid}/marks/{rects['id']}/ko-pair?lang={lang}", mixed=True)
            call(tag + "밑줄 짝(원문에서)", "POST", f"/api/papers/{pid}/marks/{ko['id']}/en-pair", mixed=True)
            call(tag + "폴더 제안", "POST", f"/api/papers/{pid}/folder-suggestion")
            call(tag + "폴더 제안 여러 편", "POST", "/api/folder-suggestions", {"ids": [pid, *small]})
            chat = c.post("/api/chats", json={"papers": [pid, *small]}).json()
            cid = chat["chat"]["id"]
            call(tag + "여러 논문 대화", "POST", f"/api/chats/{cid}/ask", {"question": "두 논문의 차이는?"})
            call(tag + "여러 논문 대화 이어 묻기", "POST", f"/api/chats/{cid}/ask", {"question": "하나만 고르면?"})
            call(tag + "연결 시험", "POST", "/api/engine/test")
            call(tag + "모델 목록", "GET", "/api/models", uses_ai=MODE == "api")
            call(tag + "여러 편 요약·번역", "POST", "/api/summaries/batch", {**b, "ids": small, "translate": True}, mixed=True)
        if MODE != "demo":
            call("방법 이름", "POST", "/api/method-names", {"ids": small})
            call("API 키 저장", "POST", "/api/settings/api-key", {"key": "sk-ant-" + "x" * 60})

    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
        bad += [f"정해 두지 않은 지시문: {u}" for u in fake_ai.unknown]
        print(f"{MODE}: AI에 보내려던 글 {len(rows)}개를 적음")
    if WHAT != "control":
        bad += [f"진짜 AI로 나가려 함: {x}" for x in fake_ai.leaks]
    if bad:
        sys.exit("실패:\n" + "\n".join(bad))
    print(f"{MODE} {WHAT}: 통과")


if __name__ == "__main__":
    main()
