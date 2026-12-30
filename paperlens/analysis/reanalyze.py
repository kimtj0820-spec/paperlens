"""다시 분석했을 때: 예전 문단과 새 문단의 짝(segment_mapping), 예전 결과에 겹쳐 보기 정보만 보충(merge_layout)."""

from __future__ import annotations

import collections
import logging
import re
from typing import Optional

import pymupdf

from . import common  # 바꿔 끼우는 값(LAYOUT_VERSION)은 이 모듈을 거쳐 읽는다
from .analyze import _unknown_symbols_message
from .common import _area, _inter, _line_main
from .line_order import _merge_script_lines, _order_lines
from .overlay import _group_math_boxes
from .patterns import TRANSLATABLE_KINDS
from .raw_lines import _raw_lines
from .rich_text import _M_RE, _assemble_line_core, _clamp_to_rows, _extend_tall, _math_hits, plain_from_rich

log = logging.getLogger("paperlens.pdf")


# ---------------------------------------------------------------------------
# 다시 분석했을 때 예전 문단 ID → 새 문단 ID 대응
# ---------------------------------------------------------------------------


def _seg_pos_key(seg: dict, bmap: dict):
    bid = (seg.get("blocks") or [None])[0]
    b = bmap.get(bid)
    if not b:
        return None
    x0, y0, x1, y1 = b["bbox"]
    return (seg.get("page"), round(x0), round(y0))


def _seg_text_key(seg: dict):
    t = seg.get("plain") or re.sub(r"<[^>]+>", "", seg.get("text") or "")
    return (seg.get("kind"), re.sub(r"\s+", " ", t).strip().lower()[:400])


def segment_mapping(old: dict, new: dict) -> dict:
    """예전 분석 결과의 문단 ID를 새 결과의 문단 ID로 대응시킨다(없으면 None).

    같은 자리(쪽·첫 블록 위치)에 있는 문단을 먼저 찾고, 없으면 글이 같은 문단을 찾는다.
    번역·요약·대화에 남아 있는 문단 번호를 새 분석 결과에 맞게 고칠 때 쓴다."""
    ob = {b["id"]: b for b in old.get("blocks", [])}
    nb = {b["id"]: b for b in new.get("blocks", [])}
    by_pos: dict = {}
    by_text: dict = {}
    for s in new.get("segments", []):
        pk = _seg_pos_key(s, nb)
        if pk is not None:
            by_pos.setdefault(pk, []).append(s)
        by_text.setdefault(_seg_text_key(s), []).append(s["id"])
    used_text: set = set()
    mapping: dict = {}
    for s in old.get("segments", []):
        # 같은 자리에 문단이 여럿이면(빈 문단과 그 아래 문단의 첫 블록이 겹침) 글이 같은 것을 고른다
        cands = by_pos.get(_seg_pos_key(s, ob)) or []
        tk = _seg_text_key(s)
        nid = next((c["id"] for c in cands if _seg_text_key(c) == tk), cands[0]["id"] if cands else None)
        if nid is None:
            for cand in by_text.get(_seg_text_key(s), []):
                if cand not in used_text:
                    nid = cand
                    used_text.add(cand)
                    break
        mapping[s["id"]] = nid
    return mapping


# ---------------------------------------------------------------------------
# 겹쳐 보기 정보만 보충하기(예전 분석 결과의 문단·번역은 그대로 둔다)
# ---------------------------------------------------------------------------


def has_layout(struct: dict) -> bool:
    return int(struct.get("layoutVersion") or 0) >= common.LAYOUT_VERSION


def _restored_pages(struct: dict) -> set:
    return {i + 1 for i, p in enumerate(struct.get("pages") or []) if p.get("restored")}


def locate_old_math(pdf_path: str, struct: dict, seg_ids: Optional[set] = None) -> dict:
    """예전 분석 결과(struct)의 문단 글에 든 <m> 조각과 수식 밖 □의 원문 위치를 PDF 본문에서 직접 찾는다.

    문단을 이루는 블록 안의 줄들을 다시 읽어 글자 위치를 얻고, 문단 글의 글자 순서와 맞춰 본다(difflib).
    새 분석기와 수식 조각을 나누는 방식이 달라 내용으로 짝을 찾지 못하는 조각도 위치를 알 수 있다.
    돌려주는 값: {문단 ID: (mb, ub)} — 항목은 [쪽, x0, y0, x1, y1, 기준선, 글자 크기] 또는 None."""
    blocks = {b["id"]: b for b in struct.get("blocks", [])}
    segs = [
        sg
        for sg in struct.get("segments", [])
        if (seg_ids is None or sg["id"] in seg_ids) and ("<m>" in (sg.get("text") or "") or "□" in (sg.get("text") or ""))
    ]
    # 그림에서 되살린 쪽은 PDF에 그 글이 없다: 걸친 문단까지 통째로 찾지 않는다(보통 쪽의 엉뚱한 글자에 맞춰진다)
    guessed = _restored_pages(struct)
    segs = [sg for sg in segs if not any(blocks[b]["page"] in guessed for b in sg.get("blocks", []) if b in blocks)]
    if not segs:
        return {}
    pages = sorted({blocks[b]["page"] for sg in segs for b in sg.get("blocks", []) if b in blocks})
    page_data: dict = {}  # 쪽 → ({블록 ID: 읽기 순서의 줄들}, 줄 높이 목록)
    doc = pymupdf.open(pdf_path)
    try:
        for pno in pages:
            if pno < 1 or pno > doc.page_count:
                continue
            page = doc.load_page(pno - 1)
            try:
                page.remove_rotation()
            except Exception:
                pass
            lines, _ = _raw_lines(page)
            pblocks = [(b["id"], tuple(b["bbox"])) for b in struct.get("blocks", []) if b.get("page") == pno]
            assign: dict = {}
            for ln in lines:
                la = max(_area(ln.bbox), 1e-3)
                best, best_ov = None, 0.0
                for bid, bb in pblocks:
                    ov = _inter(ln.bbox, bb) / la
                    if ov > best_ov:
                        best, best_ov = bid, ov
                if best is not None and best_ov >= 0.5:
                    assign.setdefault(best, []).append(ln)
            ordered = {bid: _order_lines(_merge_script_lines(ls)) for bid, ls in assign.items()}
            rows = []
            for ls in ordered.values():
                for ln in ls:
                    if any(sp.text.strip() for sp in ln.spans):
                        size, base = _line_main(ln.spans)
                        rows.append((ln.bbox[0], ln.bbox[2], base, size))
            page_data[pno] = (ordered, rows)
    finally:
        doc.close()
    out: dict = {}
    for sg in segs:
        seq: list = []  # (글자, x0, y0, x1, y1)
        line_of: list = []  # 글자마다 줄 번호
        line_info: list = []  # 줄 번호 → (쪽, 기준선, 글자 크기)
        for bid in sg.get("blocks", []):
            b = blocks.get(bid)
            if not b or b["page"] not in page_data:
                continue
            for ln in page_data[b["page"]][0].get(bid, []):
                _, _, cs, base, size = _assemble_line_core(ln.spans)
                li = len(line_info)
                line_info.append((b["page"], base, size))
                seq.extend(cs)
                line_of.extend([li] * len(cs))
        if not seq:
            continue
        hits, bare_hits = _math_hits(sg["text"], [c[0] for c in seq], repair=True)
        # 조각마다 글자 수: 일부 글자만 찾은 조각(예: 'N<sup>s</sup> <m><sub>d</sub> = 7</m>'처럼 위아래로 겹친 첨자를
        # 예전 분석기가 수식 안팎으로 나눈 경우)은 그림이 글자를 빠뜨리므로 쓰지 않는다(글자로 보여 준다).
        need = [sum(1 for c in plain_from_rich(m) if not c.isspace()) for m in _M_RE.findall(sg["text"])]

        def box_of(idxs, n_chars=1):
            if not idxs or len(set(idxs)) < n_chars:
                return None
            # 여러 줄에 걸쳐 잡히면(맞춰 보기가 어긋난 경우) 글자가 가장 많은 줄만 쓴다
            li = collections.Counter(line_of[j] for j in idxs).most_common(1)[0][0]
            sel = [seq[j] for j in idxs if line_of[j] == li]
            pg, base, size = line_info[li]
            b = [min(c[1] for c in sel), min(c[2] for c in sel), max(c[3] for c in sel), max(c[4] for c in sel), base, size]
            _extend_tall(b, (c[0] for c in sel), base, size)
            _clamp_to_rows(b, page_data[pg][1])
            return [pg] + b

        out[sg["id"]] = (
            [box_of(h, need[i] if i < len(need) else 1) for i, h in enumerate(hits)],
            [box_of(h) for h in bare_hits],
        )
    return out


def merge_layout(old: dict, new: dict, pdf_path: Optional[str] = None) -> int:
    """새로 분석한 결과(new)의 블록별 겹쳐 보기 정보(lay)를 예전 결과(old)의 같은 블록에 옮겨 적는다.

    문단 나누기나 번역에 쓰인 글은 건드리지 않는다. 같은 쪽에서 위치가 거의 같은 블록을 같은 블록으로 본다.
    pdf_path를 주면 글이 달라진 문단의 수식 위치를 PDF 본문에서 직접 찾는다(locate_old_math).
    옮겨 적은 블록 수를 돌려준다."""
    # 한쪽만 그림에서 되살린 쪽은 견줄 수 없다: 새 결과의 블록이 깨진 글이나 스캔에서 온 것이라 자리만 비슷하다
    differ = _restored_pages(old) ^ _restored_pages(new)
    by_page: dict = {}
    for b in new.get("blocks", []):
        if "lay" in b and b["page"] not in differ:
            by_page.setdefault(b["page"], []).append(b)
    n = 0
    for b in old.get("blocks", []):
        if b.get("kind") not in TRANSLATABLE_KINDS:
            continue
        best, best_iou = None, 0.0
        x0, y0, x1, y1 = b["bbox"]
        for c in by_page.get(b["page"], []):
            cx0, cy0, cx1, cy1 = c["bbox"]
            if max(abs(x0 - cx0), abs(y0 - cy0), abs(x1 - cx1), abs(y1 - cy1)) <= 1.0:
                best, best_iou = c, 1.0
                break
            inter = _inter(b["bbox"], c["bbox"])
            if inter <= 0:
                continue
            iou = inter / (_area(b["bbox"]) + _area(c["bbox"]) - inter)
            if iou > best_iou:
                best, best_iou = c, iou
        if best is not None and best_iou >= 0.85:
            b["lay"] = best["lay"]
            n += 1
    # 글 속 수식 위치: 글이 똑같은 문단이면 그대로 옮기고, 글이 조금 다르면(예전 분석기) 같은 자리의 새 문단에서
    # 내용이 같은 수식 조각을 찾아 옮긴다.
    by_text: dict = {}
    for sg in new.get("segments", []):
        if sg.get("mb") or sg.get("ub"):
            by_text.setdefault((sg.get("kind"), sg.get("text")), []).append(sg)
    try:
        pos_map = segment_mapping(old, new)
    except Exception:
        pos_map = {}
    new_by_id = {sg["id"]: sg for sg in new.get("segments", [])}
    norm = lambda t: re.sub(r"\s+", "", t)  # noqa: E731
    direct: dict = {}
    if pdf_path:
        todo = {sg["id"] for sg in old.get("segments", []) if sg.get("translatable") and not by_text.get((sg.get("kind"), sg.get("text")))}
        try:
            direct = locate_old_math(pdf_path, old, todo)
        except Exception:
            log.warning("locating math in old segments failed", exc_info=True)
            direct = {}
    # 수식이 든 낱말의 원문 위치: 글이 똑같은 문단에서만 옮긴다(화면은 열쇠가 맞는 낱말만 그림으로 바꾼다)
    words_by_text = {(sg.get("kind"), sg.get("text")): sg["mw"] for sg in new.get("segments", []) if sg.get("mw")}
    for sg in old.get("segments", []):
        mw = words_by_text.get((sg.get("kind"), sg.get("text")))
        if mw:
            sg["mw"] = mw
        else:
            sg.pop("mw", None)
        cands = by_text.get((sg.get("kind"), sg.get("text")))
        if cands:
            same_page = [c for c in cands if c.get("page") == sg.get("page")]
            pick = (same_page or cands)[0]
            # 수식(mb) 없이 그림 글자(ub)만 있는 문단도 있다
            for k in ("mb", "ub"):
                if pick.get(k):
                    sg[k] = pick[k]
                else:
                    sg.pop(k, None)
            continue
        sg.pop("mb", None)
        sg.pop("ub", None)
        d_mb, d_ub = direct.get(sg["id"], (None, None))
        text = sg.get("text") or ""
        n_m = text.count("<m>")
        if d_mb is not None and len(d_mb) != n_m:
            d_mb = None
        if d_ub is not None and len(d_ub) != _M_RE.sub("", text).count("□"):
            d_ub = None
        ns = new_by_id.get(pos_map.get(sg["id"]) or "")
        if (not ns or not ns.get("mb") or "<m>" not in text) and not d_mb and not d_ub:
            continue
        pieces = list(zip(_M_RE.findall(ns["text"]), ns["mb"])) if ns and ns.get("mb") else []
        used: set = set()
        out: list = []
        # 예전 분석기는 첨자 순서 등이 조금 달랐다(N<sup>s</sup><sub>d</sub> ↔ N<sub>d</sub><sup>s</sup>).
        # 그대로 같은 조각이 없으면 태그를 뺀 글자 구성이 같은 조각을 찾는다.
        loose = lambda t: "".join(sorted(norm(plain_from_rich(t))))  # noqa: E731
        for m in _M_RE.findall(sg["text"]):
            key = norm(m)
            k = next((i for i, (c, b) in enumerate(pieces) if i not in used and b and norm(c) == key), None)
            if k is None and len(norm(plain_from_rich(m))) >= 2:
                lk = loose(m)
                k = next((i for i, (c, b) in enumerate(pieces) if i not in used and b and loose(c) == lk), None)
            if k is None:
                out.append(None)
            else:
                used.add(k)
                out.append(pieces[k][1][:7])
        # 본문에서 직접 찾은 위치를 먼저 쓰고, 못 찾은 조각은 새 분석 결과에서 내용이 같은 조각의 위치를 쓴다
        if d_mb:
            out = [d or c for d, c in zip(d_mb, out)]
        ub_in = d_ub if d_ub and any(d_ub) else None
        if any(out) or ub_in:
            gm, gu = _group_math_boxes(out, ub_in)
            if any(out):
                sg["mb"] = gm
            if gu:
                sg["ub"] = gu
    # 새 분석기가 출판 정보(교신 저자·DOI·저작권·편집 정보 등, meta)나 키워드(keywords)로 보는 블록은
    # 예전 결과에서도 번역하지 않도록 바꾼다
    old_blocks = {b["id"]: b for b in old.get("blocks", [])}
    changed_kind = False
    for sg in old.get("segments", []):
        if sg.get("kind") not in ("footnote", "text", "list", "heading", "abstract") or not sg.get("translatable"):
            continue
        ns = new_by_id.get(pos_map.get(sg["id"]) or "")
        if not ns or ns.get("kind") not in ("meta", "keywords", "symbols", "index"):
            continue
        if norm(plain_from_rich(sg.get("text") or "")) != norm(plain_from_rich(ns.get("text") or "")):
            continue
        sg["kind"] = ns["kind"]
        sg["translatable"] = False
        changed_kind = True
        for bid in sg.get("blocks", []):
            if bid in old_blocks:
                old_blocks[bid]["kind"] = ns["kind"]
                old_blocks[bid].pop("lay", None)
    if changed_kind and isinstance(old.get("stats"), dict) and "translatableChars" in old["stats"]:
        old["stats"]["translatableChars"] = sum(len(sg.get("plain") or "") for sg in old.get("segments", []) if sg.get("translatable"))
    # □ 안내문도 새 동작(원문 그림)에 맞춰 바꾼다
    for w in old.get("warnings", []):
        if w.get("code") == "unknown_symbols":
            m = re.search(r"약 (\d+)곳", w.get("message", ""))
            if m:
                w["message"] = _unknown_symbols_message(int(m.group(1)))
    old["layoutVersion"] = common.LAYOUT_VERSION
    return n
