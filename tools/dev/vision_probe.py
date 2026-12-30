"""Vision 모드 관문 실험: 글자가 있는 PDF의 쪽을 그림만 있는 PDF로 바꿔 읽게 하고, 원래 글을 정답으로 잰다(합격 기준은 docs/private/vision-mode.md).

사용: .venv\\Scripts\\python.exe tools\\dev\\vision_probe.py --pdf <원본 PDF> --pages 1,3 [--dpi 150,200] [--out <폴더>] [--model <판>] [--dry]
  --pages: 1부터. --dpi: 조각을 자르는 해상도(쪽을 그림으로 바꾸는 것은 늘 200dpi). --out: 기본 PaperLens_work\\vision\\probe
  --model: 구독 모델 이름(기본: 번역 모델 기본값). --dry: AI를 부르지 않고 정답을 답으로 돌려줘 도구를 시험한다(--dry 없으면 구독 사용량이 든다)
쪽·dpi마다 JSON 한 줄(--out의 <PDF 이름>.jsonl에도)과 끝에 합계 표. 조각 그림, 정답과 답, AI의 답 원문은 --out의 <PDF 이름>_p<쪽>_<dpi>에.
  cer       글자 오류율(공백·하이픈·따옴표·합자는 맞춰 견줌). <m> 안(math_cer)과 table(table_cer)은 따로, formula는 견주지 않는다(답 파일에서 눈으로)
  swaps     제 상자보다 다른 상자의 정답과 더 비슷한 답   lines  줄 수가 맞은 조각(formula·table 빼고)
  retried   다시 보낸 조각(거절로 나눠 보낸 것 포함)      seconds  그 쪽을 읽은 시간(쪽 3개까지 동시에)
"""

import argparse
import asyncio
import contextvars
import difflib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import pymupdf

from build import DATA, ROOT, WORK

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "′": "'", "″": '"', "`": "'", "´": "'"})
_DROP_RE = re.compile(r"[\s\-\u00ad\u2010-\u2015\u2212]+")
_PIECE_RE = re.compile(r"(</?(?:m|sub|sup)>)")


def norm(s: str) -> str:
    return _DROP_RE.sub("", unicodedata.normalize("NFKC", s.translate(_QUOTES)))


def marked(lines: list[str]) -> tuple[str, list[bool]]:
    """답의 글(태그를 빼고 norm)과 글자마다 <m> 안인지"""
    text, flags, math = "", [], False
    for i, p in enumerate(_PIECE_RE.split(" ".join(lines))):
        if i % 2:
            math = p == "<m>" if p in ("<m>", "</m>") else math
            continue
        p = norm(p.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"))
        text += p
        flags += [math] * len(p)
    return text, flags


def errors(truth: str, got: str, flags: list[bool]) -> list[int]:
    """[수식 밖 틀린 글자, 수식 밖 정답 글자, 수식 안 틀린 글자, 수식 안 정답 글자]"""
    out = [0, 0, 0, 0]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, truth, got, autojunk=False).get_opcodes():
        if op == "equal":
            m = sum(flags[j1:j2])
            out[1] += j2 - j1 - m
            out[3] += m
            continue
        math = any(flags[j1:j2]) if j2 > j1 else 0 < j1 < len(flags) and flags[j1 - 1] and flags[j1]
        k = 2 if math else 0
        out[k] += max(i2 - i1, j2 - j1)
        out[k + 1] += i2 - i1
    return out


def page_frags(page: pymupdf.Page) -> list[list]:
    """MuPDF 줄마다 글자들 [(x0, y0, x1, y1, 기준선, 크기, 글자)]"""
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    return [
        [(*c["bbox"], c["origin"][1], s["size"], c["c"]) for s in ln["spans"] for c in s["chars"]]
        for b in page.get_text("rawdict", flags=flags)["blocks"]
        for ln in b.get("lines", [])
    ]


def truth_rows(frags: list[list], box: list[float]) -> list[str]:
    """상자 안(글자 가운데가 든 것) 글만 인쇄된 줄로. 기준선이 글자 크기의 0.6배 안이면 같은 줄(첨자)"""
    # shortcut: 위에서 아래로 늘어놓는다. 상자 하나가 두 단을 덮으면(글 상자를 못 찾아 쪽 전체를 보낼 때) 두 단의 줄이 섞인다
    x0, y0, x1, y1 = box
    parts = []
    for chars in frags:
        inside = [c for c in chars if x0 <= (c[0] + c[2]) / 2 <= x1 and y0 <= (c[1] + c[3]) / 2 <= y1]
        text = "".join(c[6] for c in inside).strip()
        if text:
            main = max(inside, key=lambda c: c[5])
            parts.append((main[4], main[5], inside[0][0], text))
    rows: list[dict] = []
    for base, size, x, text in sorted(parts):
        r = rows[-1] if rows else None
        if r and base - r["base"] <= 0.6 * max(size, r["size"]):
            r["parts"].append((x, text))
            if size > r["size"]:
                r.update(base=base, size=size)
        else:
            rows.append({"base": base, "size": size, "parts": [(x, text)]})
    return [" ".join(t for _, t in sorted(r["parts"])) for r in rows]


def measure(units: list[dict], texts: dict) -> dict:
    m = dict.fromkeys(("errors", "chars", "math_errors", "math_chars", "table_errors", "table_chars", "swaps", "lines_ok", "lines", "bad", "empty"), 0)
    truths = {u["n"]: norm(" ".join(u["truth"])) for u in units}
    ratio = lambda a, b: difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()  # noqa: E731
    for u in units:
        ans = texts.get(u["n"]) or {"st": "bad", "lines": []}
        u.update(st=ans["st"], answer=ans["lines"])
        if ans["st"] != "ok":
            m[ans["st"]] += 1
        kind, truth = u["kind"], truths[u["n"]]
        if "formula" in kind or ans["st"] == "bad" or not truth:
            continue
        got, flags = marked(ans["lines"])
        own = ratio(got, truth)
        if len(got) >= 10 and any(n != u["n"] and t and ratio(got, t) > max(0.6, own + 0.1) for n, t in truths.items()):
            m["swaps"] += 1
            u["swapped"] = True
        if "table" in kind:
            e = errors(truth.replace("|", ""), got.replace("|", ""), [False] * len(got.replace("|", "")))
            m["table_errors"] += e[0]
            m["table_chars"] += e[1]
            continue
        for k, v in zip(("errors", "chars", "math_errors", "math_chars"), errors(truth, got, flags)):
            m[k] += v
        m["lines"] += 1
        m["lines_ok"] += len(ans["lines"]) == len(u["truth"])
    return m


def rates(m: dict) -> dict:
    pct = lambda a, b: round(100 * a / b, 2) if b else None  # noqa: E731
    return {"cer": pct(m["errors"], m["chars"]), "math_cer": pct(m["math_errors"], m["math_chars"]), "table_cer": pct(m["table_errors"], m["table_chars"]),
            "line_match": pct(m["lines_ok"], m["lines"])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path, required=True)
    ap.add_argument("--pages", required=True)
    ap.add_argument("--dpi", default="150,200")
    ap.add_argument("--out", type=Path, default=WORK / "vision" / "probe")
    ap.add_argument("--model")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out = a.out.resolve()
    if out == DATA.resolve() or DATA.resolve() in out.parents:
        sys.exit(f"결과를 data 폴더에 둘 수 없습니다: {out}")
    os.environ["PAPERLENS_DATA_DIR"] = str(out / "_data")  # Claude Code의 작업 폴더·지시문 파일이 실제 data에 생기지 않게
    sys.path.insert(0, str(ROOT))
    from paperlens import config
    from paperlens.ai import cc_engine, client, vision
    from paperlens.analysis import restore

    config.ensure_dirs()
    settings = config.load_settings()
    if a.model:
        settings["models"]["translate"] = a.model
    stem = a.pdf.stem + ("_dry" if a.dry else "")

    current: contextvars.ContextVar = contextvars.ContextVar("job")
    real = cc_engine.run

    async def run(exe, model, effort, system, user, images=None, timeout=900, tag=""):
        job = current.get()
        call = {"nums": [int(n) for n in re.findall(r"^(\d+): ", user, re.M)]}
        job["calls"].append(call)
        if a.dry:
            truth = {u["n"]: u["truth"] for u in job["units"]}
            reply = "\n".join(f"<<<{n}>>>\n" + "\n".join(truth[n] or ["[[EMPTY]]"]) for n in call["nums"])
            got = (reply, {"input": 0, "output": 0, "cacheWrite": 0, "cacheRead": 0}, "dry")
        else:
            try:
                got = await real(exe, model, effort, system, user, images, timeout=timeout, tag=tag)
            except cc_engine.CCError as e:
                call.update(error=str(e), code=e.code)
                raise
        call["reply"] = got[0]
        return got

    cc_engine.run = run
    if a.dry:
        client.ensure_subscription = lambda s: "dry"

    # 그림만 있는 PDF를 만들고 조각을 낸다(AI를 부르기 전에 모두)
    src = pymupdf.open(a.pdf)
    jobs = []
    out.mkdir(parents=True, exist_ok=True)
    for pno in (int(x) - 1 for x in a.pages.split(",")):
        page = src[pno]
        page.remove_rotation()  # 그림과 정답의 좌표가 보이는 쪽과 같게
        scan = out / f"{a.pdf.stem}_p{pno + 1}_scan.pdf"
        with pymupdf.open() as doc:
            new = doc.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, pixmap=page.get_pixmap(dpi=200))
            doc.save(scan, deflate=True)
        frags = page_frags(page)
        for dpi in (int(x) for x in a.dpi.split(",")):
            got = restore.prepare_page(scan, 0, "scan", dpi=dpi)
            units = [dict(u, bbox=u.get("bbox") or got["record"]["boxes"][u["box"]][:4]) for u in got["record"]["units"] if u["n"]]
            for u in units:
                u["truth"] = truth_rows(frags, u["bbox"])
            folder = out / f"{stem}_p{pno + 1}_{dpi}"
            folder.mkdir(exist_ok=True)
            for i, png in enumerate(got["images"]):
                (folder / f"{i + 1}.png").write_bytes(png)
            jobs.append({"page": pno + 1, "dpi": dpi, "units": units, "images": got["images"], "folder": folder, "calls": []})

    log = out / f"{stem}.jsonl"

    async def read(job: dict, sem: asyncio.Semaphore) -> dict:
        current.set(job)
        async with sem:
            t = time.perf_counter()
            error, texts, usages = None, {}, []
            try:
                texts, usages = await vision.read_page(job["units"], job["images"], settings, "probe")
            except client.AIError as e:
                if e.fatal:
                    raise
                error = str(e)
            seconds = round(time.perf_counter() - t, 1)
        m = measure(job["units"], texts)
        row = {"pdf": a.pdf.name, "page": job["page"], "dpi": job["dpi"], "units": len(job["units"]), **rates(m), **m,
               "refused": sum(c.get("code") == cc_engine.REFUSED for c in job["calls"]), "calls": len(job["calls"]),
               "retried": max(0, sum(len(c["nums"]) for c in job["calls"]) - len(job["units"])), "seconds": seconds,
               **{k: sum(u[k] for u, _ in usages) for k in ("input", "output", "cacheWrite", "cacheRead")},
               "model": usages[-1][1] if usages else None, **({"error": error} if error else {})}
        (job["folder"] / "result.json").write_text(json.dumps({"row": row, "units": job["units"], "calls": job["calls"]}, ensure_ascii=False, indent=1), encoding="utf-8")
        line = json.dumps(row, ensure_ascii=False)
        print(line, flush=True)
        with open(log, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
        return row

    async def read_all() -> list[dict]:
        sem = asyncio.Semaphore(vision.PARALLEL)
        return await asyncio.gather(*(read(j, sem) for j in jobs))

    rows = asyncio.run(read_all())
    cols = ("dpi", "pages", "units", "cer", "math_cer", "table_cer", "line_match", "swaps", "bad", "empty", "refused", "retried", "calls", "s/page", "s/max", "input", "output", "cacheWrite", "cacheRead")
    print("\n" + " | ".join(cols))
    for dpi in dict.fromkeys(r["dpi"] for r in rows):
        rs = [r for r in rows if r["dpi"] == dpi]
        total = {k: sum(r[k] for r in rs) for k in rs[0] if isinstance(rs[0][k], (int, float)) and k not in ("page", "dpi", "cer", "math_cer", "table_cer", "line_match")}
        total.update(rates(total), dpi=dpi, pages=len(rs))
        total.update({"s/page": round(total["seconds"] / len(rs), 1), "s/max": max(r["seconds"] for r in rs)})
        print(" | ".join(str(total[c]) for c in cols))
    if failed := [f"{r['page']}쪽 {r['dpi']}dpi: {r['error']}" for r in rows if "error" in r]:
        print("읽지 못한 쪽(표의 bad에 포함): " + "; ".join(failed))


if __name__ == "__main__":
    main()
