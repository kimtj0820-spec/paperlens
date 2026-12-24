"""문서 보정의 마지막(_pp_export): 상자들을 화면과 번역이 쓰는 블록·문단 목록으로 만든다."""

from __future__ import annotations

import collections
import logging
import re
import statistics

from .common import Box, PageRaw
from .overlay import _block_layout, _clear_rules, _clip_under_rules, _cover_holes, _drop_caps, _group_math_boxes, _label_box
from .patterns import DEF_LINE_RE, FLOW_KINDS, HIDDEN_KINDS, LIST_ITEM_LINE_RE, PUB_TAIL_RE, TERMINAL_RE, TRANSLATABLE_KINDS, is_korean
from .prose_rows import _rows_of
from .rich_text import Dehyphenator, _M_RE

log = logging.getLogger("paperlens.pdf")


def _first_line_indented(bx: Box) -> bool:
    """여러 줄 글 상자의 첫 줄이 나머지 줄보다 들여 쓰였나(글자 크기의 0.8배 넘게)"""
    lines = sorted((ln for ln in bx.lines if ln.spans), key=lambda l: l.bbox[1])
    sizes = [sp.size for ln in lines for sp in ln.spans if sp.text.strip()]
    if len(lines) < 2 or not sizes:
        return False
    return lines[0].bbox[0] - min(l.bbox[0] for l in lines[1:]) > 0.8 * statistics.median(sizes)

def _pp_export(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict) -> dict:
    # 번호
    for i, bx in enumerate(all_boxes):
        bx.order = i

    # 표 내용이 글로 잡힌 표(A hybrid methodology … TABLE IV의 'Step 1: …'·'1. Discretize …' 줄들): 표 캡션 바로 아래 같은 쪽에
    # 세 행 이하 글·목록·수식 상자가 30pt 안 간격으로 넷 넘게 이어지면, 그 상자들은 문단 흐름에 끼지 않는다(번역은 그대로).
    # 표 앞에서 끊긴 문단('… between the original and')이 표 너머 다음 쪽 글('a reference frequency …')과 이어진다.
    # 미리보기(linkpreview.figureBox)도 같은 판정으로 이 상자들을 표 영역에 넣는다
    table_rows: set[int] = set()
    for i, bx in enumerate(all_boxes):
        if bx.kind != "caption" or not re.match(r"\s*(table|tab\.|표)\s*[0-9IVX]", bx._plain, re.I):
            continue
        run, end = [], bx.bbox[3]
        for nb in all_boxes[i + 1 :]:
            if nb.page != bx.page or nb.bbox[1] < bx.bbox[1] or nb.bbox[1] - end > 30 or nb.kind not in ("text", "list", "formula") or (
                nb.kind != "formula" and len(_rows_of(nb.lines)) > 3
            ):
                break
            run.append(nb)
            end = max(end, nb.bbox[3])
        if len(run) > 3:
            table_rows.update(id(b) for b in run)

    # 블록 → 세그먼트(번역 단위). 단/페이지를 넘어 이어지는 문단은 하나로 합친다.
    blocks_out = []
    segments = []
    last_flow_seg = None  # 마지막 본문(문단/목록) 세그먼트
    held_flow_seg = None  # 소제목 때문에 끊긴 마지막 본문(그 소제목이 표·그림 상자의 머리글이면 되살린다)
    last_seg = None
    # 본문 흐름을 끊지 않는 영역(문단이 그림·캡션·각주를 건너 이어질 수 있음)
    PASS_THROUGH = {"figure", "caption", "table", "footnote", "meta", "code", "symbols", "index"}

    def box_math(bx, text):
        """블록 글의 <m> 조각마다 [쪽, x0, y0, x1, y1, 기준선, 글자 크기] (모르면 None 목록 전체가 None)"""
        mb = getattr(bx, "_math", None)
        if not text:
            return []
        if mb is None or len(mb) != text.count("<m>"):
            return None
        return [None if b is None else [bx.page, *b] for b in mb]

    def box_bare(bx, text):
        """블록 글의 수식 밖 □마다 위치(형식은 box_math와 같음)"""
        ub = getattr(bx, "_bare", None)
        if not text:
            return []
        if ub is None or len(ub) != _M_RE.sub("", text).count("□"):
            return None
        return [None if b is None else [bx.page, *b] for b in ub]

    def box_words(bx):
        """블록 글에서 수식이 든 낱말마다 [쪽, x0, y0, x1, y1, 기준선, 글자 크기, 열쇠]"""
        return [[bx.page, *w] for w in (getattr(bx, "_words", None) or [])]

    def append_text(seg, bx, text):
        add = box_math(bx, text)
        seg["_mb"] = None if seg["_mb"] is None or add is None else seg["_mb"] + add
        addu = box_bare(bx, text)
        seg["_ub"] = None if seg["_ub"] is None or addu is None else seg["_ub"] + addu
        seg["_mw"] += box_words(bx)
        if re.search(r"[A-Za-z]-$", seg["text"]) and re.match(r"[a-z]", text):
            seg["text"] = dh.join(seg["text"], text)
            seg["_plain"] = dh.join(seg["_plain"], bx._plain)
        else:
            seg["text"] += " " + text
            seg["_plain"] += " " + bx._plain

    def attach(seg, bx, bid):
        """방금 만든 블록(blocks_out[-1])을 seg 문단에 넣는다"""
        seg["blocks"].append(bid)
        seg["_last_box"] = bx
        blocks_out[-1]["seg"] = seg["id"]

    page_caps = collections.defaultdict(list)  # 쪽마다 드롭캡 상자(아래 문단 첫 줄이 드롭캡 옆으로 들어간 것을 들여쓰기로 보지 않게)
    for bx in all_boxes:
        if bx.kind in TRANSLATABLE_KINDS:
            page_caps[bx.page] += [sp.bbox for sp in _drop_caps(bx)]
    for bx in all_boxes:
        bid = f"b{bx.page}-{bx.order}"
        kind = bx.kind
        blocks_out.append({"id": bid, "page": bx.page, "bbox": [round(v, 2) for v in bx.bbox], "kind": kind})
        if bx.score is not None:  # 내 모델 길에서 모델이 잡은 상자만(점수가 없으면 글 규칙·뒤 단계가 만든 상자)
            blocks_out[-1]["score"] = round(bx.score, 3)
        if kind in TRANSLATABLE_KINDS:
            try:
                blocks_out[-1]["lay"] = _block_layout(bx, page_caps[bx.page])
                _clear_rules(blocks_out[-1]["lay"], page_drawings.get(bx.page) or [])
                holes =_cover_holes(blocks_out[-1]["lay"], page_drawings.get(bx.page) or [])
                if holes:
                    blocks_out[-1]["lay"]["holes"] = holes
                ex = _label_box(blocks_out[-1]["lay"], page_drawings.get(bx.page) or [])
                if ex:
                    blocks_out[-1]["lay"].setdefault("ex", []).append(ex)
            except Exception:  # 겹쳐 보기 정보는 없어도 된다
                log.debug("block layout failed", exc_info=True)
        if kind in HIDDEN_KINDS:
            blocks_out[-1]["seg"] = None
            continue
        text = "" if kind == "figure" else bx.text
        cur_plain = bx._plain.strip()
        needs_tr = bool(cur_plain) and not is_korean(cur_plain)

        # (1) 'Table I' 같은 짧은 캡션 바로 아래 이어지는 캡션 문구 합치기 (IEEE 형식)
        if (
            kind == "text"
            and last_seg is not None
            and last_seg["kind"] == "caption"
            and last_seg["_last_box"].page == bx.page
            and len(last_seg["_plain"]) <= 16
            # 긴 설명(두세 줄)은 이름표와 왼쪽 끝이 맞을 때만(엘스비어 표). 본문으로 남으면 표를 건너 다음 쪽으로 이어지는
            # 문단('… Such a' | 'lumping procedure …')의 흐름을 끊는다
            and (len(cur_plain) <= 240 or (len(cur_plain) <= 600 and abs(bx.bbox[0] - last_seg["_last_box"].bbox[0]) < 3))
            and 0 <= bx.bbox[1] - last_seg["_last_box"].bbox[3] < 14
        ):
            if not last_seg["_plain"].strip():
                # 글이 없는 캡션 칸(레이아웃 모델이 'Table 2' 글자 자리에 한 번 더 잡은 것)은 빼고 문구만 남긴다.
                # 빈 칸으로 시작하면 번역하지 않는 문단이 되고, 겹쳐 보기에서는 빈 칸이 'Table 2' 위를 덮었다
                for b in blocks_out:
                    if b.get("seg") == last_seg["id"]:
                        b["seg"] = None
                last_seg.update(
                    blocks=[], text=text, _plain=bx._plain, translatable=needs_tr,
                    _mb=box_math(bx, text), _ub=box_bare(bx, text), _mw=box_words(bx) if text else [],
                )
                # 위의 'Table 2' 문단은 따로 남아 원문 그대로 보이므로, 문구 칸이 그 글자 아랫부분을 덮지 않게 한다
                label = segments[-2]["_last_box"] if len(segments) >= 2 and segments[-2]["kind"] == "caption" else None
                tb = (blocks_out[-1].get("lay") or {}).get("tb")
                if label is not None and label.page == bx.page and tb and tb[1] < label.bbox[3] < tb[3]:
                    tb[1] = round(label.bbox[3], 2)
            else:
                append_text(last_seg, bx, text)
            attach(last_seg, bx, bid)
            continue

        # (1b) 단을 넘어 이어지는 키워드 목록: 문장부호 없이 끝난 키워드 문단('… Structural-Acoustic') 바로 옆 단에 나란히 놓인
        # 문장 없는 짧은 글('Coupling, FRF-Based …')은 그 키워드 문단에 붙인다(본문 문단으로 번역되던 것)
        if (
            kind == "text"
            and last_seg is not None
            and last_seg["kind"] == "keywords"
            and last_seg["_last_box"].page == bx.page
            and bx.bbox[0] >= last_seg["_last_box"].bbox[2] - 2
            and bx.bbox[1] < last_seg["_last_box"].bbox[3]
            and not TERMINAL_RE.search(last_seg["_plain"].rstrip())
            and len(cur_plain) < 400
            and not re.search(r"[a-z]{2}\.\s+[A-Z]", cur_plain)
        ):
            blocks_out[-1]["kind"] = "keywords"
            blocks_out[-1].pop("lay", None)
            append_text(last_seg, bx, text)
            attach(last_seg, bx, bid)
            continue

        # 표·그림 바로 아래(15pt 안)에 붙은 두 행 이하의 짧은 글(표 주석 'The percentages of … are given.'): 문단 흐름에 끼지 않는다
        # (앞 쪽에서 끊긴 문단에 붙지 않고, 그 문단은 주석 너머의 이어지는 글로 잇는다)
        note = id(bx) in table_rows or (
            kind == "text"
            and last_seg is not None
            and last_seg["kind"] in ("table", "figure")
            and last_seg["_last_box"].page == bx.page
            and 0 <= bx.bbox[1] - last_seg["_last_box"].bbox[3] < 15
            and len(_rows_of(bx.lines)) <= 2
            and not re.match(r"^[a-z가-힣]", cur_plain)
            and bool(re.search(r"[A-Za-z]{2}.*[.!?]$", cur_plain))
        )

        # (2) 단/페이지 경계에서 끊긴 문단 잇기
        if kind in FLOW_KINDS and last_flow_seg is not None and not note:
            # 표·그림 바로 위의 제목('Nomenclature' 상자의 머리글)도 그 표와 함께 건너뛴다
            between = segments[segments.index(last_flow_seg) + 1 :]
            between_ok = all(
                sg["kind"] in PASS_THROUGH or sg.get("_note") or (sg["kind"] == "heading" and nx is not None and nx["kind"] in ("table", "figure"))
                for sg, nx in zip(between, between[1:] + [None])
            )
            prev_plain = last_flow_seg["_plain"].rstrip()
            prev_unfinished = bool(prev_plain) and not TERMINAL_RE.search(prev_plain)
            # 소문자 변수(ω̃_f …)로 시작하는 이어짐도. 한글은 대소문자가 없어 한글로 시작하면 이어짐('N 개의' | '모드형상을 …'),
            # 첫 줄을 들여 쓴 새 문단은 아니다
            starts_lower = bool(re.match(r"^[a-z(,;α-ωϑϕϖϱ¯˜ˆ˙¨]", cur_plain)) or (bool(re.match(r"^[가-힣]", cur_plain)) and not _first_line_indented(bx))
            # (한국어 문장은 '…다.'로 끝난다: 한글 낱말·숫자로 끊긴 한국어 글 뒤의, 첫 줄을 들여 쓰지 않은 한국어 글은 영어·숫자로 시작해도 이어짐
            #  '… 음압은' | 'Autopower·RMS 스케일링으로 …'(같은 단 바로 아래), '… 반면 630' | 'Hz~1000 Hz 밴드에서는 …'(다음 쪽). 목록 번호는 아니다)
            starts_lower = starts_lower or (
                bool(re.search(r"[가-힣][^.!?]{0,12}$", prev_plain))
                and bool(re.search(r"[가-힣0-9]$", prev_plain))
                and bool(re.search(r"[가-힣]", cur_plain[:60]))
                and not re.match(r"\d+[.)]\s", cur_plain)
                and not _first_line_indented(bx)
            )
            prev_block = last_flow_seg["_last_box"]
            moved = (
                bx.page != prev_block.page
                or abs(bx.bbox[0] - prev_block.bbox[0]) > 0.2 * page_dims[bx.page][0]
                or bx.bbox[1] < prev_block.bbox[1]
            )
            kinds_ok = last_flow_seg["kind"] == kind or (last_flow_seg["kind"] == "list" and kind == "text")
            # 관사·of·and로 끝난 글은 문장이 끝난 것이 아니다: 단·쪽을 넘어간 다음 글이 대문자 약어로 시작해도('… the model and the' | 'PCE for …') 잇는다
            # (번호 붙은 목록 항목 '2. …'으로는 잇지 않는다)
            dangling = moved and bool(re.search(r"\b(?:the|a|an|of|and|or|between|their|its|our|these)$", prev_plain)) and not re.match(r"\d+[.)]\s", cur_plain)
            # (소문자 낱말로 끊긴 문장 뒤 새 단·쪽이 대문자 약어로 시작하면 이어짐: '… estimation of the uncertain' + 'FRFs via the classical PCE')
            dangling = dangling or (moved and bool(re.search(r"[a-z]$", prev_plain)) and bool(re.match(r"^[A-Z][A-Z0-9]+s?\b(?![.:])", cur_plain)))
            # (이름표로 시작하는 줄 'Step 1:', 'Case 2.'는 이어짐이 아니다: 쪽 아래 넓은 표의 줄이 앞 단의 끊긴 문장 뒤에 붙던 것)
            # (소문자 낱말로 끊긴 문장 뒤 새 단·쪽이 그리스 문자 기호('… computational domain' + 'Ω. PUFEM …')나
            #  그림·식 참조('… is analyzed, see' + 'Fig. 5(d). In …')로 시작해도 이어짐)
            # (교재처럼 낱말로 쓴 참조 'The integrand in' + 'Equation 13.5 satisfies …', 'the parameters in' + 'Refs. [33, 34]. …'도)
            dangling = dangling or (moved and bool(re.search(r"[a-z]$", prev_plain)) and bool(re.match(r"^(?:[Α-Ωα-ω]\b|(?:Figs?|Figures?|Eqs?|Equations?|Tables?|Sec|Sections?|Refs?)\.?\s*[\[(]?\d)", cur_plain)))
            # (숫자('… interface node' + '2 and indicator node 4'), 여는 대괄호('… the interval' + '[Ū − 1.5σ, …]'),
            #  수학 굵은 글자('… the Boolean matrix' + '𝐁 and …'), 이름('… proposed to improve' + 'Guyan reduction [16]')으로 시작해도 이어짐.
            #  목록 번호 '2. …'와 첫 줄을 들여 쓴 새 문단은 아니다)
            dangling = dangling or (
                moved
                and bool(re.search(r"[a-z가-힣]$", prev_plain))
                and bool(re.match(r"^(?:\d|\[|[\U0001D400-\U0001D7FF]|[A-Z][a-z]+\s+[a-z])", cur_plain))
                and not re.match(r"\d+[.)]\s", cur_plain)
                and not _first_line_indented(bx)
            )
            # (그림·표·식 참조는 이름표가 아니다: '… in the third column of' + 'Table 8. We see …')
            dangling = dangling and not re.match(r"^(?!(?:Figs?|Figures?|Eqs?|Equations?|Tables?|Sec|Section)\b)[A-Z][A-Za-z]*\s*\d+[.:)]", cur_plain)
            # (괄호가 열린 채 끝난 문장 '… wavenumbers [7,' 뒤 새 쪽의 '8]. In [9] …'도 이어짐)
            dangling = dangling or (moved and bool(re.search(r"[\[(][^\])]{0,12}$", prev_plain)) and bool(re.match(r"^[^\s\[(]{0,12}[\])]", cur_plain)))
            # (같은 단에서 목록 번호 '(a) …', '(iv) …'로 시작하는 블록은 앞 항목의 이어짐이 아니라 새 항목이다)
            if not moved and (LIST_ITEM_LINE_RE.match(cur_plain) or DEF_LINE_RE.match(cur_plain)):  # (기호 정의 줄 'n = number of …'도 새 항목)
                starts_lower = False
            # (같은 단에서 목록 항목·기호 정의 줄 뒤의, 첫 줄을 들여 쓴 여러 줄 문단은 새 문단: '• Multi modal' 뒤
            #  '   as shown in Figure 7. Additionally …', 'n = number of features' 뒤 '   we get 18,432 …'가 항목에 붙어 번역이 섞이던 것)
            if not moved and (last_flow_seg["kind"] == "list" or DEF_LINE_RE.match(prev_plain)) and _first_line_indented(bx):
                starts_lower = dangling = False
            if between_ok and kinds_ok and prev_unfinished and (starts_lower or prev_plain.endswith("-") or dangling) and (moved or starts_lower):
                append_text(last_flow_seg, bx, text)
                attach(last_flow_seg, bx, bid)
                continue
        seg = {
            "id": f"s{len(segments) + 1}",
            "kind": kind,
            "level": bx.level if kind == "heading" else 0,
            "page": bx.page,
            "blocks": [bid],
            "text": text,
            # (세로 글(눕혀 찍은 표의 캡션 'Table 3.2 …')은 번역하지 않는다: 번역을 가로로 얹으면 좁은 세로 칸에 글자가 한 줄에 서너 자씩 깨져 표를 덮었다)
            "translatable": kind in TRANSLATABLE_KINDS and needs_tr and not (bx.lines and sum(abs(ln.dir[0]) < 0.5 for ln in bx.lines) >= 0.6 * len(bx.lines)),
            "_plain": bx._plain,
            "_last_box": bx,
            "_mb": box_math(bx, text),
            "_ub": box_bare(bx, text),
            "_mw": box_words(bx) if text else [],
        }
        if kind == "table" and bx.table_md:
            seg["table_md"] = bx.table_md
        segments.append(seg)
        blocks_out[-1]["seg"] = seg["id"]
        boxed_title = last_seg is not None and last_seg["kind"] == "heading" and kind in ("table", "figure")
        last_seg = seg
        if note:
            seg["_note"] = True
        elif kind in FLOW_KINDS:
            last_flow_seg = seg
        elif kind == "heading":
            held_flow_seg, last_flow_seg = last_flow_seg, None
        elif boxed_title and held_flow_seg is not None:
            last_flow_seg = held_flow_seg  # 표 상자의 머리글이었다: 그 앞의 문단은 표를 건너 이어질 수 있다
        elif kind not in PASS_THROUGH:
            last_flow_seg = None

    for seg in segments:
        # 초록·본문 문단 끝에 같은 줄로 이어 붙은 저작권(·DOI)은 뗀다(번역하지 않는 출판 정보. 원문 쪽에는 그대로 보인다)
        mt = PUB_TAIL_RE.search(seg["text"]) if seg["kind"] in ("abstract", "text") and seg["page"] <= 2 else None
        mp = PUB_TAIL_RE.search(seg["_plain"]) if mt else None
        if mt and mp and mt.start() > 0 and mp.start() > 0:
            seg["text"], seg["_plain"] = seg["text"][: mt.start()], seg["_plain"][: mp.start()]
            if seg.get("_ub"):
                seg["_ub"] = seg["_ub"][: len(seg["_ub"]) - mp.group(0).count("□")]
        seg["plain"] = seg.pop("_plain")
        seg.pop("_last_box", None)
        seg.pop("_note", None)
        # 글 속 수식 조각의 원문 위치(겹쳐 보기·번역 칸에서 수식을 원문 그림으로 보여 줄 때 쓴다)
        mb = seg.pop("_mb", None)
        ub = seg.pop("_ub", None)
        if not (mb and len(mb) == seg["text"].count("<m>") and any(mb)):
            mb = None
        if not (ub and len(ub) == _M_RE.sub("", seg["text"]).count("□") and any(ub)):
            ub = None
        if mb or ub:
            gm, gu = _group_math_boxes(mb or [], ub)
            if mb:
                seg["mb"] = _clip_under_rules(gm, page_drawings)
            if gu:
                seg["ub"] = _clip_under_rules(gu, page_drawings)
        # 수식이 든 낱말의 원문 위치(화면에서 낱말을 원문 그림 하나로 보여 줄 때 쓴다)
        mw = seg.pop("_mw", None)
        if mw:
            plain_ = _M_RE.sub(" ", seg["text"])
            letters = collections.Counter(w[-1] for w in mw if len(w[-1]) == 1)
            mw = [w for w in mw if len(w[-1]) != 1 or len(re.findall(r"(?<![A-Za-zΑ-ω<>/])" + re.escape(w[-1]) + r"(?![A-Za-zΑ-ω>])", plain_)) <= letters[w[-1]]]
        if mw and seg["translatable"]:
            seg["mw"] = [[round(v, 2) if isinstance(v, float) else v for v in w] for w in _clip_under_rules(mw, page_drawings)]

    return {"blocks": blocks_out, "segments": segments, "body_size": body}
