"""스스로 점검: 내 레이아웃 모델 길(6단계, engine="own") — 돌린 쪽·잘린 쪽·빈 쪽, 모델 파일이 없거나 깨졌을 때, 논문마다 엔진 유지,
분석 결과의 layout 기록, 상태 확인 주소.

실행: .venv\\Scripts\\python.exe tests\\test_layout_model.py   (사용자 data는 건드리지 않는다: 임시 폴더를 쓴다)
모델 파일(paperlens\\models\\full-v4.onnx, git에 없음)이 없으면 시작할 때 멈춘다.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["PAPERLENS_DATA_DIR"] = tempfile.mkdtemp(prefix="paperlens-test-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from paperlens import ai, config, server  # noqa: E402
from paperlens.analysis import analyze as pa, layout_model as lm  # noqa: E402

TMP = Path(os.environ["PAPERLENS_DATA_DIR"])
SENT = "Layout models find the regions of a printed page and their kinds. "
assert (lm.DIR / lm.CONF["file"]).is_file(), f"모델 파일이 없습니다: {lm.DIR / lm.CONF['file']}"


def pdf(name: str, rotate: int = 0, crop=None, blank_first: bool = False, words: str = "") -> str:
    d = pymupdf.open()
    if blank_first:
        d.new_page()
    pg = d.new_page()
    pg.insert_text((72, 80), "1. Introduction " + words, fontsize=13)
    pg.insert_textbox(pymupdf.Rect(72, 100, 520, 300), SENT * 8, fontsize=10)
    pg.insert_textbox(pymupdf.Rect(72, 320, 520, 480), SENT * 5, fontsize=10)
    if crop:
        pg.set_cropbox(pymupdf.Rect(*crop))
    if rotate:
        pg.set_rotation(rotate)
    path = TMP / name
    d.save(path)
    return str(path)


def inside(res: dict) -> None:
    """블록이 모두 그 쪽 안에 있다(돌림을 푼 쪽 좌표)."""
    for b in res["blocks"]:
        w, h = res["pages"][b["page"] - 1]["w"], res["pages"][b["page"] - 1]["h"]
        x0, y0, x1, y1 = b["bbox"]
        assert -1 <= x0 <= x1 <= w + 1 and -1 <= y0 <= y1 <= h + 1, (b, w, h)


def pages():
    # 돌린 쪽(0·90·180·270도): 분석이 되고, 쪽 크기는 돌림을 푼 모양, 블록은 쪽 안
    for rot in (0, 90, 180, 270):
        res = pa.analyze_pdf(pdf(f"rot{rot}.pdf", rotate=rot), engine="own")
        assert res["layout"]["engine"] == "own", res.get("layout")
        p = res["pages"][0]
        assert p["rotation"] == rot and (p["w"] > p["h"]) == (rot in (90, 270)), p
        assert res["blocks"], rot
        inside(res)
    # 바로 놓인 쪽은 글이 문단으로 나온다
    res = pa.analyze_pdf(pdf("plain.pdf"), engine="own")
    assert any("Layout models find" in s["plain"] and s["translatable"] for s in res["segments"]), [s["plain"][:40] for s in res["segments"]]
    # 잘린 쪽(cropbox): 좌표가 잘린 쪽 기준이고 블록이 그 안
    res = pa.analyze_pdf(pdf("crop.pdf", crop=(40, 40, 560, 520)), engine="own")
    assert (res["pages"][0]["w"], res["pages"][0]["h"]) == (520, 480), res["pages"][0]
    inside(res)
    # 빈 쪽: 실패하지 않고 그 쪽에 글 블록이 없다(모델이 쪽 전체를 그림으로 잡기도 해서, 상자는 쪽 안으로 자른다)
    res = pa.analyze_pdf(pdf("blank.pdf", blank_first=True), engine="own")
    assert all(b["kind"] == "figure" for b in res["blocks"] if b["page"] == 1) and any(b["page"] == 2 for b in res["blocks"]), res["blocks"]
    inside(res)
    # 모델이 하나도 못 찾은 쪽: 글줄은 어느 블록에도 안 들어 번역하지 않는 원문(meta)으로 남는다
    real = lm.detect
    lm.detect = lambda page: []
    try:
        res = pa.analyze_pdf(pdf("plain.pdf"), engine="own")
    finally:
        lm.detect = real
    assert res["segments"] and all(s["kind"] == "meta" and not s["translatable"] for s in res["segments"]), res["segments"]


def layout_record():
    res = pa.analyze_pdf(pdf("plain.pdf"), engine="own")
    assert res["layout"] == {"engine": "own", "model": "full-v4", "file": "full-v4.onnx", "sha256": lm.CONF["sha256"]["full-v4.onnx"]}, res["layout"]
    assert "layout" not in pa.analyze_pdf(pdf("plain.pdf"))  # 옛 모델(engine을 안 준 analyze_pdf)은 적지 않는다(옛 결과와 같게)
    assert pa.engine_for(None) == pa.DEFAULT_ENGINE == os.environ.get("PAPERLENS_LAYOUT", "own")  # 새 논문의 기본 엔진은 내 모델
    try:
        pa.analyze_pdf(pdf("plain.pdf"), engine="heron")
    except ValueError:
        pass
    else:
        raise AssertionError("모르는 엔진을 받음")
    assert pa.engine_for({"segments": []}) == "pymupdf" and pa.engine_for({"layout": {"engine": "own"}}) == "own"


def page_checks():
    """모델 점수는 내 모델 길의 블록에만(옛 길 결과는 그대로), 이상할 수 있는 쪽은 info 경고 check_pages(분석 정보 탭에만)."""
    res = pa.analyze_pdf(pdf("plain.pdf"), engine="own")
    assert any("score" in b for b in res["blocks"]) and all(0.5 <= b["score"] <= 1 for b in res["blocks"] if "score" in b), res["blocks"]
    assert not any(w["code"] == "check_pages" for w in res["warnings"]), res["warnings"]
    old = pa.analyze_pdf(pdf("plain.pdf"))
    assert not any("score" in b for b in old["blocks"]) and not any(w["code"] == "check_pages" for w in old["warnings"])
    real = lm.detect
    try:
        lm.detect = lambda page: []  # 모델이 하나도 못 찾음: 글이 모두 어느 상자에도 안 듦
        w = next(w for w in pa.analyze_pdf(pdf("plain.pdf"), engine="own")["warnings"] if w["code"] == "check_pages")
        assert w["level"] == "info" and w["pages"] == [1] and "어느 문단에도" in w["detail"]["1"], w
        # 점수가 문턱(0.6) 아래인 상자 셋
        lm.detect = lambda page: [[70, 66, 530, 92, "heading", 0.55], [70, 96, 524, 304, "text", 0.58], [70, 316, 524, 484, "text", 0.59]]
        res = pa.analyze_pdf(pdf("plain.pdf"), engine="own")
        w = next(w for w in res["warnings"] if w["code"] == "check_pages")
        assert w["pages"] == [1] and w["detail"]["1"] == "모델이 자신 없는 영역이 많음", w
        assert sorted(b["score"] for b in res["blocks"] if "score" in b) == [0.55, 0.58, 0.59], res["blocks"]
    finally:
        lm.detect = real


def missing_model():
    # 모델 파일이 없거나 깨졌으면: 새 논문은 지금 모델로(결과에 layout 없음), 내 모델로 분석했던 논문은 그대로 둔다(None)
    path, default, sha = pdf("plain.pdf"), pa.DEFAULT_ENGINE, dict(lm.CONF["sha256"])
    pa.DEFAULT_ENGINE = "own"
    try:
        for broken in ("missing", "corrupt"):
            if broken == "missing":
                lm.use("없는 모델.onnx")
            else:
                lm.use(lm.CONF["file"])
                lm.CONF["sha256"][lm.CONF["file"]] = "0" * 64
            res = pa.analyze_for(path, None)
            assert "layout" not in res and res["segments"], broken
            assert pa.analyze_for(path, {"layout": {"engine": "own"}, "segments": []}) is None, broken
            assert pa.analyze_for(path, {"segments": []}) is not None, broken  # 지금 모델로 분석했던 논문은 그대로 지금 모델로
    finally:
        pa.DEFAULT_ENGINE = default
        lm.CONF["sha256"].update(sha)
        lm.use(lm.CONF["file"])


def add(words):
    return server.state.storage.add_paper(Path(pdf(f"{words}.pdf", words=words)).read_bytes(), f"{words}.pdf")[0]["id"]


async def analyze(pid, force=True, latest=False):
    job = server.analyze_jobs.start_analysis(pid, force, latest)
    await job.task
    assert job.status == "done", (job.status, job.error)
    return job.result


def per_paper_engine():
    # 서버: 논문마다 처음 쓴 엔진으로 다시 분석하고, 모델을 쓸 수 없으면 내 모델 논문은 그대로 둔다
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    default = pa.DEFAULT_ENGINE

    async def main():
        pa.DEFAULT_ENGINE = "own"
        a = add("alpha")
        await analyze(a, force=False)
        assert st.load_structure(a)["layout"]["engine"] == "own"
        assert TestClient(server.app).get("/api/health", headers={"host": f"127.0.0.1:{config.PORT}"}).json()["layout"]["model"] == "full-v4"
        pa.DEFAULT_ENGINE = "pymupdf"
        assert TestClient(server.app).get("/api/health", headers={"host": f"127.0.0.1:{config.PORT}"}).json()["layout"] == {"engine": "pymupdf"}
        await analyze(a)
        assert st.load_structure(a)["layout"]["engine"] == "own"  # 기본값을 바꿔도 처음 쓴 내 모델 그대로
        b = add("beta")
        await analyze(b, force=False)
        pa.DEFAULT_ENGINE = "own"
        await analyze(b)
        assert "layout" not in st.load_structure(b)  # 지금 모델로 분석한 논문은 지금 모델 그대로
        # 모델을 쓸 수 없을 때
        lm.use("없는 모델.onnx")
        try:
            before = st.structure_path(a).read_bytes()
            assert await analyze(a) == {"skipped": "layout"}
            assert st.structure_path(a).read_bytes() == before and st.get_paper(a)["status"] == "ready"
            c = add("gamma")
            await analyze(c, force=False)
            assert "layout" not in st.load_structure(c) and st.get_paper(c)["status"] == "ready"  # 새 논문은 지금 모델로
        finally:
            lm.use(lm.CONF["file"])

    try:
        asyncio.run(main())
    finally:
        pa.DEFAULT_ENGINE = default


def model_versions():
    """논문마다 처음 쓴 모델 판 지키기(가짜 두 번째 판 = 같은 파일을 다른 이름으로): 새 논문은 기본 판, 다시 분석은 그 논문의 판,
    판마다 세션 하나, 그 판이 layout.json에 없거나 파일이 없으면 다시 분석하지 않고 그대로."""
    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    default_engine, default_model = pa.DEFAULT_ENGINE, lm.DEFAULT
    lm.LAYOUT["models"]["fake-v5"] = dict(lm.CONF)
    lm.LAYOUT["models"]["gone-v0"] = {**lm.CONF, "file": "gone-v0.onnx"}
    model = lambda pid: st.load_structure(pid)["layout"]["model"]  # noqa: E731

    async def main():
        pa.DEFAULT_ENGINE = "own"
        a = add("delta")
        await analyze(a, force=False)
        assert model(a) == "full-v4"
        lm.DEFAULT = "fake-v5"  # 2판을 기본으로 켠 것처럼
        b = add("epsilon")
        await analyze(b, force=False)
        assert model(b) == "fake-v5" and st.load_structure(b)["layout"]["file"] == "full-v4.onnx"  # 새 논문은 기본 판
        await analyze(a)
        assert model(a) == "full-v4"  # 이미 분석한 논문은 처음 판 그대로
        lm.DEFAULT = "full-v4"
        await analyze(b)
        assert model(b) == "fake-v5"
        assert {k[0] for k in lm._sess} >= {"full-v4", "fake-v5"}, lm._sess  # 판마다 세션
        for gone in ("gone-v0", "nope-v9"):  # 파일이 없는 판, layout.json에 없는 판
            s = st.load_structure(b)
            s["layout"]["model"] = gone
            st.save_structure(b, s)
            before = st.structure_path(b).read_bytes()
            assert await analyze(b) == {"skipped": "layout"}, gone
            assert st.structure_path(b).read_bytes() == before and st.get_paper(b)["status"] == "ready", gone
        # 최신 모델로 옮기기(latest): 기본 판의 파일이 없으면 409(예전 모델로 분석되지 않게)
        c, h = TestClient(server.app), {"host": f"127.0.0.1:{config.PORT}", "x-paperlens": "1"}
        lm.use("없는 모델.onnx")
        try:
            assert c.post(f"/api/papers/{a}/reanalyze?latest=1", headers=h).status_code == 409
        finally:
            lm.use(lm.CONF["file"])
        lm.DEFAULT = "fake-v5"
        assert c.get("/api/settings", headers=h).json()["layout"]["model"] == "fake-v5"
        await analyze(b, force=False, latest=True)  # 번역이 없으면 바로 바꾼다(판이 사라진 논문도)
        assert model(b) == "fake-v5"
        # 다시 번역할 문단이 생기면 바꾸지 않고 개수만 알리고, force면 바꾼다
        s = st.load_structure(a)
        g = next(g for g in s["segments"] if g.get("translatable"))
        g["text"] = g["plain"] = "Older wording."
        st.save_structure(a, s)
        st.save_translations(a, [(g["id"], ai.texts.src_hash(g), "예전 번역", "", "")])
        before = st.structure_path(a).read_bytes()
        assert await analyze(a, force=False, latest=True) == {"latest": True, "lost": 0, "stale": 1}
        assert st.structure_path(a).read_bytes() == before and model(a) == "full-v4"
        r = await analyze(a, force=True, latest=True)
        assert r["stale"] == 1 and model(a) == "fake-v5", r

    try:
        asyncio.run(main())
    finally:
        pa.DEFAULT_ENGINE, lm.DEFAULT = default_engine, default_model
        for k in ("fake-v5", "gone-v0"):
            lm.LAYOUT["models"].pop(k)


def user_reports():
    """2026-12-08 사용자가 새 논문에서 찾은 셋: 기호 목록은 symbols, 모델이 놓친 식 사이 문장 줄은 본문·식 줄은 수식(식 번호까지),
    'Algorithm 1' 아래 가로줄 사이는 code 하나(모델이 그 안을 목록으로 잘못 잡아도). 모델 검출은 정해 준다."""
    d = pymupdf.open()
    pg = d.new_page()
    put = lambda y, t, x=72, fs=10: pg.insert_text((x, y), t, fontsize=fs)  # noqa: E731
    put(80, "Nomenclature", fs=11)
    for y, t in ((100, "FRF Frequency response function"), (114, "DOF Degree of freedom"), (128, "FBS Frequency-based substructuring")):
        put(y, t)
    pg.insert_textbox(pymupdf.Rect(72, 150, 520, 200), SENT * 3, fontsize=10)
    put(215, "x = A y + b")
    put(215, "(1)", x=490)
    put(235, "By taking a series expansion of the operator up to the nth term, it is given as")
    put(255, "y = B z + c")
    put(255, "(2)", x=490)
    put(275, "K = T M T =")
    put(275, "(3)", x=490)
    pg.insert_textbox(pymupdf.Rect(72, 295, 520, 340), SENT * 3, fontsize=10)
    put(370, "Algorithm 1 Reduction procedure.")
    for y in (360, 376, 432):
        pg.draw_line((72, y), (520, y))
    for y, t in ((388, "Input: matrices"), (400, "1. Solve the eigenvalue problem"), (412, "2. Compute the transformation"), (424, "end procedure")):
        put(y, t)
    path = TMP / "reports.pdf"
    d.save(path)
    box = lambda t, kind: [*(lambda r: (r.x0 - 1, r.y0 - 1, r.x1 + 1, r.y1 + 1))(pg.search_for(t)[0]), kind, 0.9]  # noqa: E731
    det = [box("Nomenclature", "heading"), [71, 89, 300, 132, "list", 0.9], [71, 149, 521, 201, "text", 0.9],
           [71, 205, 521, 219, "formula", 0.9], [71, 245, 521, 259, "formula", 0.9], [71, 294, 521, 341, "text", 0.9],
           box("Algorithm 1", "caption"), [71, 391, 300, 415, "list", 0.9]]
    real = lm.detect
    lm.detect = lambda page: det
    try:
        res = pa.analyze_pdf(str(path), engine="own")
    finally:
        lm.detect = real
    seg = lambda word: next(s for s in res["segments"] if word in s["plain"])  # noqa: E731
    assert seg("FRF")["kind"] == "symbols" and not seg("FRF")["translatable"], seg("FRF")
    assert seg("By taking")["kind"] == "text" and seg("By taking")["translatable"], seg("By taking")
    k = seg("K = T M T")
    assert k["kind"] == "formula" and "(3)" in k["plain"] and "(2)" not in k["plain"], k
    alg = seg("end procedure")
    assert alg["kind"] == "code" and not alg["translatable"] and all(w in alg["plain"] for w in ("Input", "1. Solve", "2. Compute")), alg
    assert seg("Algorithm 1")["kind"] == "caption" and seg("Algorithm 1")["translatable"]
    assert not any(s["kind"] == "meta" for s in res["segments"]), [s["plain"] for s in res["segments"] if s["kind"] == "meta"]


def abstract_as_authors():
    """'Abstract' 머리글 없이 제목 바로 아래 오는 초록(ASME 학술지)을 모델이 저자로 답해도 초록으로 번역한다.
    초록 뒤에 오는 저자 이름과 소속, 초록이 따로 있는 논문의 저자 기여 안내는 저자 그대로다. 모델 검출은 정해 준다."""
    def kinds(top, head="1 Introduction", last="text"):
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text((230, 80), "A Review of Scaling Methods", fontsize=20)
        pg.insert_textbox(pymupdf.Rect(230, 100, 540, 220), top, fontsize=10)
        pg.insert_text((72, 240), "Sergio Rossi", fontsize=11)
        pg.insert_textbox(pymupdf.Rect(72, 250, 540, 320), affil, fontsize=9)
        pg.insert_text((72, 350), head, fontsize=11)
        pg.insert_textbox(pymupdf.Rect(72, 360, 540, 460), SENT * 5, fontsize=10)
        path = TMP / "noabstract.pdf"
        d.save(path)
        det = [[229, 60, 541, 90, "title", 0.9], [229, 99, 541, 221, "authors", 0.9], [71, 228, 200, 245, "heading", 0.6],
               [71, 249, 541, 321, "authors", 0.7], [71, 338, 200, 355, "heading", 0.9], [71, 359, 541, 461, last, 0.9]]
        real = lm.detect
        lm.detect = lambda page: det
        try:
            res = pa.analyze_pdf(str(path), engine="own")
        finally:
            lm.detect = real
        return [(s["kind"], s["translatable"], s["plain"][:12]) for s in res["segments"]]

    affil = "Professor, Department of Industrial Engineering, University of Naples, Via Claudio 21, Napoli 80125, Italy. " + \
        "He received the degree from the same university. He works on scaled models of plates. He teaches the course on noise. " * 2
    got = kinds(SENT * 5)
    assert got == [("title", True, "A Review of "), ("abstract", True, "Layout model"), ("authors", False, "Sergio Rossi"),
                   ("authors", False, "Professor, D"), ("heading", True, "1 Introducti"), ("text", True, "Layout model")], got
    note = "The first author conceived the study and wrote the draft. The second author ran the experiments. The third author supervised the work. All authors approved the final version."
    for kw in ({"head": "Abstract"}, {"last": "abstract"}):  # 'Abstract' 머리글이나 초록 상자가 이미 있음
        got = kinds(note, **kw)
        assert ("authors", False, "The first au") in got, (kw, got)


def layout_reports():
    """'이상해요' 신고: 저장(그때의 엔진·모델·그 쪽 블록), 목록, 잘못된 값, 지우기, 논문을 지우면 함께, 내보내기 도구(data는 읽기만)."""
    import json
    import subprocess

    config.ensure_dirs()
    server.state.storage = st = server.state.Storage()
    c = TestClient(server.app)
    host = f"127.0.0.1:{config.PORT}"
    h = {"host": host, "x-paperlens": "1"}
    pid = st.add_paper(Path(pdf("report.pdf", blank_first=True)).read_bytes(), "report.pdf")[0]["id"]
    res = pa.analyze_pdf(str(st.pdf_path(pid)), engine="own")
    st.save_structure(pid, res)
    st.update_paper(pid, status="ready", pages=res["pageCount"])
    url =f"/api/papers/{pid}/reports"
    assert c.post(url, json={"page": 2, "bbox": [0.1, 0.1, 0.5, 0.3]}, headers={"host": host}).status_code == 403  # 헤더 없음
    for bad in ({"page": 3, "bbox": [0, 0, 1, 1]}, {"page": 2, "bbox": [0.5, 0.1, 0.1, 0.3]}, {"page": 2, "bbox": [0, 0, 1]}, {"page": "2", "bbox": [0, 0, 1, 1]}):
        assert c.post(url, json=bad, headers=h).status_code == 400, bad
    r = c.post(url, json={"page": 2, "bbox": [0.1, 0.1, 0.5, 2], "note": "  식이 본문으로  "}, headers=h).json()["report"]
    assert r["page"] == 2 and r["bbox"] == [0.1, 0.1, 0.5, 1.0] and r["note"] == "식이 본문으로" and (r["engine"], r["model"]) == ("own", "full-v4"), r
    row = st.q("SELECT blocks_json FROM reports WHERE id=?", (r["id"],))[0]
    assert json.loads(row["blocks_json"]) == [b for b in res["blocks"] if b["page"] == 2] and json.loads(row["blocks_json"])
    c.post(url, json={"page": 1, "bbox": [0, 0, 1, 1]}, headers=h)
    assert [(x["page"], x["note"]) for x in c.get(url, headers={"host": host}).json()["reports"]] == [(1, ""), (2, "식이 본문으로")]
    tool = Path(__file__).resolve().parents[1] / "tools" / "dev" / "export_reports.py"
    if tool.is_file():  # 내 정답 폴더로 내보내는 도구라 공개 저장소에는 없다(publish.py EXCLUDE)
        # 내보내기: 두 번 돌려도 한 번만, data의 DB는 바뀌지 않는다
        out = Path(tempfile.mkdtemp(prefix="paperlens-export-"))
        db_before = (TMP / "paperlens.db").read_bytes()
        for _ in range(2):
            p = subprocess.run([sys.executable, "-X", "utf8", str(tool), str(TMP), "--out", str(out)], capture_output=True, text=True, encoding="utf-8")
            assert p.returncode == 0, p.stderr
        recs = [json.loads(x) for x in (out / "reports.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(recs) == 2 and "이미 내보낸 것 2개" in p.stdout, p.stdout
        rec = next(x for x in recs if x["page"] == 2)
        assert rec["paper_id"] == pid and rec["note"] == "식이 본문으로" and rec["model"] == "full-v4" and rec["blocks"] and rec["eval"] == ""
        assert rec["bbox_pt"] == [round(v * (rec["w"] if i % 2 == 0 else rec["h"]), 2) for i, v in enumerate(rec["bbox"])]
        assert (out / rec["pdf"]).read_bytes() == st.pdf_path(pid).read_bytes() and (TMP / "paperlens.db").read_bytes() == db_before
    # 지우기, 없는 신고, 논문을 지우면 함께
    assert c.delete(f"{url}/{r['id']}", headers=h).json() == {"ok": True}
    assert c.delete(f"{url}/{r['id']}", headers=h).status_code == 404
    assert len(c.get(url, headers={"host": host}).json()["reports"]) == 1
    st.delete_paper(pid)
    assert not st.q("SELECT 1 FROM reports WHERE paper_id=?", (pid,))


pages()
layout_reports()
user_reports()
abstract_as_authors()
layout_record()
page_checks()
missing_model()
per_paper_engine()
model_versions()
print("ok")
