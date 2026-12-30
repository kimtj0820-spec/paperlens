"""스스로 점검: 글을 믿을 수 없는 쪽(스캔·글꼴 깨짐)의 판정과, 쪽 그림에서 읽은 글(vision.json의 쪽 기록)로 되살리는 길.

실행: .venv\\Scripts\\python.exe tests\\test_restore.py   (사용자 data는 건드리지 않는다. AI는 부르지 않고 읽은 글을 손으로 넣는다)
모델 파일(paperlens\\models\\full-v4.onnx, git에 없음)이 있어야 돈다(상자는 가짜 detect가 답한다).
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["PAPERLENS_DATA_DIR"] = tempfile.mkdtemp(prefix="paperlens-test-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf  # noqa: E402

from paperlens.analysis import analyze as pa, layout_model as lm, quality, reanalyze, restore  # noqa: E402

TMP = Path(os.environ["PAPERLENS_DATA_DIR"])
SENT = "The layout of a printed page is found by the model and the text of it is read from the picture. "
# 본문 2 + 수식 + 표 + 그림(보내지 않음) + 머리말(보내지 않음)
BOXES = [
    [70, 60, 300, 78, "heading", 0.95], [70, 98, 522, 190, "text", 0.97], [150, 210, 520, 240, "formula", 0.9], [70, 260, 400, 310, "table", 0.9],
    [70, 330, 522, 420, "text", 0.96], [70, 440, 300, 560, "figure", 0.9], [70, 20, 300, 34, "header", 0.8],
    [72, 100, 520, 188, "list", 0.4],  # 본문과 겹친 약한 상자: 버린다
    [0, 0, 595, 842, "figure", 0.99],  # 스캔 그림 자체: 버린다
]


def draw(pg) -> None:
    pg.insert_text((72, 74), "1. Introduction", fontsize=13)
    pg.insert_textbox(pymupdf.Rect(72, 100, 520, 190), SENT * 5, fontsize=10)
    pg.insert_text((160, 230), "E = m c + 1                     (3)", fontsize=12)
    pg.insert_text((72, 275), "a    b", fontsize=10)
    pg.insert_text((72, 300), "1    2", fontsize=10)
    pg.insert_textbox(pymupdf.Rect(72, 332, 520, 420), SENT * 4, fontsize=10)
    pg.draw_rect(pymupdf.Rect(80, 450, 290, 550), fill=(0.5, 0.5, 0.5))


def paper(rotate: int = 0) -> str:
    """1쪽 보통, 2쪽 스캔(그림뿐, 돌린 쪽일 수 있음)"""
    d = pymupdf.open()
    draw(d.new_page())
    pix = d[0].get_pixmap(dpi=150)
    pg = d.new_page()
    pg.insert_image(pg.rect, pixmap=pix)
    pg.set_rotation(rotate)
    path = TMP / f"mixed{rotate}.pdf"
    d.save(path)
    return str(path)


def read(path: str) -> dict:
    """2쪽을 준비하고 '읽은 글'을 넣어 마친 기록. JSON을 거쳐도 같아야 한다."""
    got = restore.prepare_page(path, 1, "scan")
    rec = got["record"]
    kinds = [u["kind"] for u in rec["units"]]
    assert kinds == ["heading", "text", "formula", "table", "text"], kinds
    assert [u["n"] for u in rec["units"]] == [1, 2, 3, 4, 5] and len(got["images"]) == 5 and all(b[:4] == b"\x89PNG" for b in got["images"])
    texts = {
        1: {"st": "ok", "lines": ["1. Introduction"]},
        2: {"st": "ok", "lines": ["The value <m>x<sub>i</sub><sup>2</sup> ≤ 1</m> of the model is &lt; 3 as in ref<sup>12</sup> and the infor-", "mation of it is used in <m>(a + b]</m>, and for the test."]},
        3: {"st": "ok", "lines": [r"E = \frac{a}{b]} \tag{3}"]},
        4: {"st": "ok", "lines": ["a | b", "1 | 2"]},
    }  # 5번은 답에 없다
    rec = json.loads(json.dumps(restore.finish_page(path, 1, rec, texts)))
    assert [u["st"] for u in rec["units"]] == ["ok"] * 4 + ["bad"]
    for u in rec["units"]:
        b = rec["boxes"][u["box"]]
        assert len(u["rows"]) == len(u["lines"])
        for r in u["rows"]:
            assert b[0] - 0.1 <= r[0] < r[2] <= b[2] + 0.1 and b[1] - 0.1 <= r[1] < r[3] <= b[3] + 0.1, (u, b)
    return {"2": rec}


def fault_pages():
    d = pymupdf.open()
    shift = str.maketrans({chr(a + i): chr(a + (i + 7) % 26) for a in (65, 97) for i in range(26)})
    bad = (SENT * 6 + "Smith et al. " * 40).translate(shift)
    for text in (SENT * 6, bad, "", SENT[:30], bad):
        d.new_page().insert_textbox(pymupdf.Rect(40, 40, 560, 800), text, fontsize=9)
    path = TMP / "fault.pdf"
    d.save(path)
    res = pa.analyze_pdf(str(path), engine="pymupdf")
    w = [w for w in res["warnings"] if w["code"] == "bad_text"]
    assert len(w) == 1 and w[0]["detail"] == {"2": "garbled", "5": "garbled"} and w[0]["pages"] == [2, 5] and w[0]["level"] == "warn", w  # 빈 쪽·글이 적은 쪽은 아니다


def fault_levels():
    """묻는 문서(warn)와 묻지 않는 문서: 그림·바탕 그림·코드·여러 언어의 정상 문서가 물음에 걸려 한꺼번에 번역에서 빠지던 것"""
    pic = pymupdf.open()  # 글 없는 그림
    pg = pic.new_page()
    for i in range(12):
        pg.draw_circle((100 + 130 * (i % 4), 200 + 180 * (i // 4)), 60, fill=(0.2 + 0.05 * i, 0.5, 0.8 - 0.05 * i))
    scan = pymupdf.open()
    draw(scan.new_page())
    pic, scan = pic[0].get_pixmap(dpi=100), scan[0].get_pixmap(dpi=100)
    code = "double stiffness = matrix[row][col] * damping; int nodeIndex = elem.nodes[localIndex]; " * 12
    pl = "Wyniki porównano z pomiarami i uzyskano dobrą zgodność. Zauważono, że sztywność ma duży wpływ na odpowiedź przy wysokich częstotliwościach, a tłumienie jest ważniejsze dla rezonansów. "
    idn = "Hasilnya dibandingkan dengan pengukuran yang dilakukan di laboratorium dan menunjukkan kesesuaian yang baik untuk struktur ini. "
    sv = "Resultaten jämförs med mätningar som har gjorts i laboratorium och visar att modellen är noggrann för alla fordon. "
    text, slide = (None, SENT * 6), (pic, "Motivation of the study. Proposed method. Results and discussion of it.")
    for name, want, pages in (
        ("scan", "warn", [(scan, "")] * 3), ("scan+stamp", "warn", [(scan, "Downloaded from library.example.edu by guest")] * 3),
        ("front text", "warn", [text] * 2 + [(scan, "")] * 5), ("no text at all", "warn", [(pic, "")] * 2), ("code only", "warn", [(None, code)] * 3),
        ("figure pages", "info", [text] * 2 + [(pic, "Figure S1. Results")] * 6), ("picture slides", "info", [(pic, "Results 1")] * 6),
        ("code pages", "info", [text] * 7 + [(None, code)] * 6), ("background", None, [slide] * 6),
        ("polish", None, [(None, pl * 6)] * 2), ("indonesian", None, [(None, idn * 8)] * 2), ("swedish", None, [(None, sv * 14)] * 2),
    ):
        d = pymupdf.open()
        for im, t in pages:
            pg = d.new_page()
            if im:
                pg.insert_image(pg.rect, pixmap=im)
            pg.insert_htmlbox(pymupdf.Rect(40, 10, 560, 830), t)
        path = TMP / "level.pdf"
        d.save(path)
        w = [w for w in pa.analyze_pdf(str(path), engine="own")["warnings"] if w["code"] == "bad_text"]
        assert [x["level"] for x in w] == ([want] if want else []), (name, w)
    real, lm.detect = lm.detect, lambda page: 1 / 0
    try:
        assert quality._text_in_picture(d[0])  # 모델이 없으면 전처럼 스캔으로
    finally:
        lm.detect = real

    # 띠 28장으로 쪼갠 스캔(가장 큰 이미지는 쪽의 몇 %뿐)과 그 위에 옛 OCR이 넣은 숨은 글자(render mode 3)
    src = pymupdf.open()
    draw(src.new_page())
    w0, h0 = src[0].rect.width, src[0].rect.height
    strips = [pymupdf.Rect(0, h0 * i / 28, w0, h0 * (i + 1) / 28) for i in range(28)]
    strips = [(r, src[0].get_pixmap(dpi=100, clip=r)) for r in strips]
    full = [(src[0].rect, src[0].get_pixmap(dpi=100))]
    stamp = "Downloaded from library.example.edu by guest"
    for name, want, images, hidden, shown in (
        ("ocr", "ocr", strips, SENT * 6, ""), ("ocr+stamp", "ocr", strips, SENT * 6, stamp),
        ("strips, no text", "scan", strips, "", ""), ("little hidden text", None, full, SENT, SENT * 6),
    ):
        d = pymupdf.open()
        for _ in range(2):
            pg = d.new_page()
            for r, im in images:
                pg.insert_image(r, pixmap=im, keep_proportion=False)
            if hidden:
                assert pg.insert_textbox(pymupdf.Rect(40, 40, 560, 500), hidden, fontsize=9, render_mode=3) > 0
            if shown:
                assert pg.insert_textbox(pymupdf.Rect(40, 520, 560, 830), shown, fontsize=9) > 0
        path = TMP / "ocr.pdf"
        d.save(path)
        w = [w for w in pa.analyze_pdf(str(path), engine="own")["warnings"] if w["code"] == "bad_text"]
        assert [(x["level"], x["detail"]) for x in w] == ([("warn", {"1": want, "2": want})] if want else []), (name, w)
        assert not w or ("자동으로 읽어 넣은 글자" in w[0]["message"]) == (want == "ocr"), (name, w)


def open_scripts():
    """AI가 </sub>를 빠뜨려도 첨자는 수식 끝에서 닫힌다"""
    runs = restore._runs
    assert runs("<m>x<sub>i</m> of it <m>y<sup>2 <m>z") == [("x", "", True), ("i", "sub", True), (" of it ", "", False), ("y", "", True), ("2 ", "sup", True), ("z", "", True)]
    assert runs("s<sub>k<m>a</m> b") == [("s", "", False), ("k", "sub", False), ("a", "", True), (" b", "", False)]
    assert runs("m s<sup><m>−1</m></sup> b") == [("m s", "", False), ("−1", "sup", True), (" b", "", False)]


def restored_pages():
    real = lm.detect
    try:
        for rotate in (0, 90):
            path = paper(rotate)
            lm.detect = lambda page, *a: [list(b) for b in BOXES]
            pages = read(path)
            lm.detect = lambda page, *a: [list(b) for b in BOXES[:7]]
            plain = pa.analyze_pdf(path, engine="own")
            assert [w["detail"] for w in plain["warnings"] if w["code"] == "bad_text"] == [{"2": "scan"}]
            assert not any("restored" in p for p in plain["pages"])

            calls = []
            lm.detect = lambda page, *a: calls.append(page.number) or [list(b) for b in BOXES[:7]]
            res = pa.analyze_pdf(path, engine="own", restored=pages)
            assert calls == [0], calls  # 복원한 쪽은 모델을 다시 부르지 않는다
            assert [p.get("restored") for p in res["pages"]] == [None, True]
            assert not [w for w in res["warnings"] if w["code"] in ("bad_text", "scanned")], res["warnings"]
            segs = [s for s in res["segments"] if s["page"] == 2]
            by = {k: next(s for s in segs if s["kind"] == k) for k in ("heading", "text", "formula", "table")}
            t = by["text"]["text"]
            assert t == "The value <m>x<sub>i</sub><sup>2</sup> ≤ 1</m> of the model is &lt; 3 as in ref<sup>12</sup> and the information of it is used in <m>(a + b]</m>, and for the test.", t
            assert not any(by["text"].get(k) for k in ("mb", "ub", "mw")), by["text"]
            assert by["formula"]["text"] == r"<m>E = \frac{a}{b]} (3)</m>" and not by["formula"]["translatable"], by["formula"]
            assert by["table"]["table_md"] == "a | b\n1 | 2" and not by["table"]["translatable"], by["table"]
            assert by["text"]["translatable"] and by["heading"]["translatable"]
            # 1쪽(보통 쪽)은 복원과 상관없이 그대로
            one = lambda r: [(s["kind"], s["text"]) for s in r["segments"] if s["page"] == 1]  # noqa: E731
            assert one(plain) == one(res)
            # 예전 결과와 맞추기: 한쪽만 복원한 쪽에서는 자리를 옮기지 않고, 복원한 글을 PDF에서 찾지 않는다
            assert reanalyze.locate_old_math(path, res) == {}
            old = json.loads(json.dumps(plain))
            for b in old["blocks"]:
                b.pop("lay", None)
            reanalyze.merge_layout(old, res, path)
            assert not any("lay" in b for b in old["blocks"] if b["page"] == 2) and any("lay" in b for b in old["blocks"] if b["page"] == 1)
    finally:
        lm.detect = real


def one_line_size():
    """한 줄짜리의 글자 크기와 기준선: 기준선 아래로 내려가는 글자가 없으면 잉크 높이가 낮아 제목이 0.6~0.8배로 작아졌다"""
    want = [("Abstract", 13), ("1. Introduction", 9), ("Mode shapes, damping", 13), ("where the matrix is given by", 10)]
    d = pymupdf.open()
    pg = d.new_page()
    for i, (t, size) in enumerate(want):
        pg.insert_text((72, 100 + 50 * i), t, fontsize=size)
    path = TMP / "one.pdf"
    d.save(path)
    rec = {"why": "scan", "boxes": [[70, 82 + 50 * i, 400, 108 + 50 * i, "heading", 0.9] for i in range(len(want))],
           "units": [{"n": i + 1, "box": i, "kind": "heading"} for i in range(len(want))]}
    rec = restore.finish_page(str(path), 0, rec, {i + 1: {"st": "ok", "lines": [t]} for i, (t, _) in enumerate(want)})
    for i, ((t, size), ln) in enumerate(zip(want, restore.page_lines(rec), strict=True)):
        sp = ln.spans[0]
        assert 0.85 <= sp.size / size <= 1.15 and abs(sp.origin[1] - (100 + 50 * i)) <= 1.2, (t, size, sp.size, sp.origin)


def engine():
    old = {"layout": {"engine": "pymupdf"}}
    assert pa.engine_for(old) == "pymupdf" and pa.engine_for(old, {"1": {}}) == "own"
    try:
        pa.analyze_pdf(paper(), engine="pymupdf", restored={"2": {}})
    except ValueError:
        return
    raise AssertionError("옛 모델 길에 복원한 쪽이 들어갔다")


fault_pages()
fault_levels()
open_scripts()
restored_pages()
one_line_size()
engine()
print("ok")
