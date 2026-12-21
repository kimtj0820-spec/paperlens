"""모델 블록에 글 규칙을 덧대기(4단계 실험, 6단계에서 앱에 옮길 후보). 모델은 그림만 보므로 글 뜻으로 가릴 수 있는 것만 고친다.

  rules.apply_page(lines, blocks, page, ctx, on=ALL) → 새 블록 목록
    lines: [(bbox, text)], blocks: [{bbox, kind, ...}] (그 쪽의 모델 블록), page: 쪽 번호(1부터),
    ctx: 논문 하나 동안 이어지는 dict(참고문헌을 지났는지 등), on: 켤 규칙 이름들.
  블록 하나를 통째로 바꾸거나(종류만), 어느 블록에도 안 든 줄에 새 블록을 만든다. 블록을 쪼개지는 않는다.

규칙(이름: 하는 일)
  meta     첫 줄이 'Received'·'Copyright ©'·'To cite this article'·'Manuscript received' 같은 출판 정보 머리면 → meta
  abstract 저자·본문·출판 정보로 잡힌 블록의 첫 줄이 'ABSTRACT …'·'Abstract. …'(머리글만 있는 줄이 아님)면 → abstract
  affil    본문·초록·각주·목록으로 잡힌 블록의 줄 대부분이 소속(University·Department·나라 이름…)이면 → authors
  ref      참고문헌이 있는 쪽에서 목록·본문으로 잡힌 블록이 '[1] …'·'1. 저자 …' 꼴 + 연도면 → reference
  credit   참고문헌으로 잡힌 'Conceptualization: …' 같은 기여 목록 → list
  ack      둘째 쪽부터 출판 정보로 잡힌 'Acknowledgments: …'·'We thank …' → text(약속 15)
  symbols  'Nomenclature'·'Abbreviations'·'List of symbols'·'Notation' 머리글 아래 같은 단의 목록 블록, 기호 풀이 꼴의 본문 블록 → symbols
           (다음 머리글·그림·긴 본문 문단에서 멈춤)
           (모델이 기호 목록을 못 배워서 계획대로 규칙이 맡음. 뜻을 문장으로 푼 'Glossary'는 약속 46대로 목록이라 뺌)
  orphan   어느 블록에도 안 든 줄: 참고문헌 꼴이면 reference, 출판 정보 머리면 meta, 아니면 같은 단의 바로 위·아래 블록 종류로 새 블록
  (2026-12-07 번역 기준 채점에서 남은 틀림을 보고 더함)
  keywords 첫 줄이 'Index Terms—'·'Keywords:'면 → keywords
  stamp    'Downloaded from …'(내려받기 기록) 줄만 감싸는 margin 블록(세로 줄이 캡션 상자 안에 걸려도)
  email    각주(첫 쪽은 본문도)로 잡힌 세 줄 안의 짧은 블록에 전자우편 주소가 있으면 → authors('a)Electronic mail: …', '*Correspondence: …')
  bullet   저자·참고문헌·출판 정보로 잡힌 블록이 '•'로 시작하면 → list(첫 쪽 Highlights, 감사 목록)
  figcap   그림 상자 안에 'Figure 1 …'·'Fig. 2.' 캡션 줄이 들어가 있으면 그 줄과 바로 아래 이어진 줄로 caption 블록을 만듦
  ref는 참고문헌 쪽을 넓힘: 참고문헌 블록·머리글이 있거나, 바로 앞 쪽이 참고문헌 쪽이거나, 참고문헌 꼴이 뚜렷한 블록이 둘 이상이면.
     연도가 없어도 머리 + arXiv·doi·et al.·Proc.·쪽 범위·'성, A.B.' 같은 표시가 둘 이상이면, 참고문헌 쪽의 '[n]' 머리는 그것만으로 참고문헌 꼴. '5D. Hahn …'(AIP 위첨자 번호)도 머리. 참고문헌 쪽의 각주 블록도(연도+표시 하나 이상).
  symbols는 기호 목록 머리글 아래 어느 블록에도 안 든 줄도 symbols 블록으로 묶음(머리글과 가로로 겹치는 줄 + 같은 높이의 줄).
"""
import re

ALL = ("meta", "stamp", "keywords", "abstract", "email", "affil", "bullet", "ref", "credit", "ack", "symbols", "figcap", "orphan")
IMAGE = ("figure", "table", "formula")

META_START = re.compile(
    r"^\s*[(\[]?\s*(received|accepted|revised|published( online)?|available online|manuscript received|article history|"
    r"copyright\s*(©|\(c\))|©|to cite this article|citation:|cite this( article)?:|doi:|https?://(dx\.)?doi\.org|"
    r"edited by|reviewed by|academic editor|handling editor|contract grant sponsor|"
    r"springer nature remains neutral|view related articles|view crossmark|complete contact information|"
    r"\d{1,2}(st|nd|rd|th) (annual )?(conference|international conference) on)\b", re.I)
DATE_EVENT = re.compile(r"\b(received|accepted|revised|published)\b[^.]{0,40}\b(19|20)\d\d\b", re.I)
ABSTRACT_START = re.compile(r"^\s*(ABSTRACT|Abstract|SUMMARY|Summary)\s*[.:—–-]?\s+\S")
AFFIL = re.compile(
    r"\b(universit\w*|univ\.|department|dept\.?|institut\w*|hospital|cent(re|er)\b|school of|faculty|laborator\w*|lab\.|"
    r"college|clinic\w*|academy|foundation|gmbh|inc\.|ltd\.?|corporation|ministry|"
    r"usa|u\.s\.a\.|united states|united kingdom|uk|china|p\. ?r\. china|germany|france|japan|canada|italy|spain|"
    r"netherlands|switzerland|australia|sweden|denmark|norway|finland|belgium|austria|korea|india|brazil|israel|"
    r"singapore|poland|portugal|greece|ireland|mexico|taiwan|iran|turkey|russia|are with the|is with the|e-?mail)\b", re.I)
PROSE = re.compile(r"\b(we|our|thank\w*|grateful|funded|funds?|funding|supported|grants?|projects?|programs?|programmes?|"
                   r"no\.\s*[A-Z0-9]|this (study|paper|work))\b", re.I)
REF_START = re.compile(r"^\s*(\[\d{1,3}\]|\d{1,3}\.(?:\s|$)|\d{1,3}[A-Z]\.\s?(?:[A-Z]\.\s?)*[A-Z][a-z]|\d{1,3}\s?[A-Z][a-zA-Z'’\-]*,?\s+[A-Z]\.|"
                       r"[A-Z][a-zA-Z'’\-]+,?\s+(?:[A-Z]\.\s?-?){1,3}[,\s])")
YEAR = re.compile(r"\b(19|20)\d\d[a-z]?\b")
REF_HEAD = re.compile(r"^\s*(\d+\.?\s*)?(references|bibliography|literature cited|works cited|reference list)\s*$", re.I)
CREDIT = re.compile(r"^\s*(conceptualization|data curation|formal analysis|funding acquisition|investigation|methodology|"
                    r"project administration|resources|software|supervision|validation|visualization|writing)\b.{0,30}:", re.I)
ACK = re.compile(r"^\s*(acknowledge?ments?|we thank|we are grateful|this (work|research|study) was (supported|funded))\b", re.I)
REF_MARK = re.compile(r"(et al\.|\bdoi\b|https?://|\bpp\.|\bvol\.|\bproc\.|proceedings|journal|\bj\. |arxiv|\bin:|editors?\b|"
                      r"conference|symposium|workshop|international|\bieee\b|\bacm\b|\btrans\.|\brev\.|\blett\.|press\b|"
                      r"\(\d{4}[a-z]?\)|\b\d{1,5}\s*[–-]\s*\d{1,5}\b)", re.I)
AUTHOR_INIT = re.compile(r"[A-Z][a-zA-Z'’\-]+,\s*(?:[A-Z]\.\s?-?){1,3}")
KW_START = re.compile(r"^\s*(index terms|keywords|key words|key-words)\s*[—–:\-.]", re.I)
STAMP = re.compile(r"^\s*downloaded (from|by)\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
BULLET = re.compile(r"^\s*[•▪◦●■►]")
CAP_START = re.compile(r"^\s*(fig\.?|figure)\s*\d+[a-z]?\s*[.:|—–-]?\s*\S", re.I)
SYM_HEAD = re.compile(r"^\s*((\d+|[IVX]+|[A-Z])\s*[.:]?\s*)?(nomenclature|abbreviations?|list of (abbreviations|symbols|notations?|acronyms)|"
                      r"notations?|symbols|acronyms|abbreviations and (acronyms|symbols))\s*:?\s*$", re.I)


def _contains(b, ln):
    cx, cy = (ln[0][0] + ln[0][2]) / 2, (ln[0][1] + ln[0][3]) / 2
    return b["bbox"][0] <= cx <= b["bbox"][2] and b["bbox"][1] <= cy <= b["bbox"][3]


def _area(b):
    x0, y0, x1, y1 = b["bbox"]
    return (x1 - x0) * (y1 - y0)


def _owner(lines, blocks):
    """줄마다 그 가운데점을 품는 가장 작은 블록 번호(채점의 assign과 같음), 없으면 None."""
    out = []
    for ln in lines:
        hit = [(_area(b), i) for i, b in enumerate(blocks) if _contains(b, ln)]
        out.append(min(hit)[1] if hit else None)
    return out


SYM_LINE = re.compile(r"^\s*([A-Z0-9α-ωΑ-Ω][A-Za-z0-9α-ωΑ-Ω_^′'*\-]{0,9}|\S{1,3})(\s*[,;]\s*\S{1,4})*\s*([-–—:=]\s*|\s+)\S")
PROSE_START = re.compile(r"^\s*(the|a|an|in|this|we|it|for|of|to|and|is|are|as|on|by)\s", re.I)


def _symbol_like(texts):
    """줄 대부분이 '짧은 기호·약어 + 풀이' 꼴(RBDO Reliability…, u, f  displacement…, FE - finite element)."""
    ok = sum(bool(SYM_LINE.match(x)) and not PROSE_START.match(x) for x in texts)
    return bool(texts) and ok >= 0.6 * len(texts)


def _is_ref(texts, strict=False):
    """'[1] …'·'1. 저자 …' 머리 + 연도(또는 연도 없이 참고문헌 표시 둘 이상). strict: 연도 + 표시 하나 이상(각주 블록용)."""
    if not texts or not REF_START.match(texts[0]):
        return False
    j = " ".join(texts)
    marks = len({m.group(0).lower() for m in REF_MARK.finditer(j)}) + 2 * (len(AUTHOR_INIT.findall(j)) >= 2)
    if strict:
        return bool(YEAR.search(j)) and marks >= 1
    return bool(YEAR.search(j)) or marks >= 2 or texts[0].lstrip().startswith("[")  # 참고문헌 쪽의 '[n]' 머리는 그것만으로


def apply_page(lines, blocks, page, ctx, on=ALL, log=None):
    blocks = [dict(b) for b in blocks]
    own = _owner(lines, blocks)
    mine = {}
    for i, j in enumerate(own):
        if j is not None:
            mine.setdefault(j, []).append(i)
    order = lambda ids: sorted(ids, key=lambda i: (lines[i][0][1], lines[i][0][0]))  # noqa: E731
    texts = {j: [lines[i][1].strip() for i in order(ids)] for j, ids in mine.items()}
    if any(b["kind"] == "reference" for b in blocks) or any(REF_HEAD.match(t[0]) for t in texts.values() if t) or \
            ctx.get("refs_page") == page - 1 or sum(_is_ref(t, True) for j, t in texts.items() if blocks[j]["kind"] in ("list", "text")) >= 2:
        ctx["refs_page"] = page
    has_refs = ctx.get("refs_page") == page

    def change(j, kind, rule):
        if blocks[j]["kind"] != kind:
            if log is not None:
                log[rule] = log.get(rule, 0) + 1
            blocks[j]["kind"] = kind

    for j, t in texts.items():
        k = blocks[j]["kind"]
        if not t or k in IMAGE:
            continue
        first, n = t[0], len(t)
        if "meta" in on and k in ("text", "authors", "abstract", "list", "footnote", "keywords") and (
                META_START.match(first) or (n <= 3 and DATE_EVENT.search(first[:80]))):
            change(j, "meta", "meta")
        elif "keywords" in on and k in ("text", "abstract", "list", "footnote", "authors", "meta") and KW_START.match(first):
            change(j, "keywords", "keywords")
        elif "abstract" in on and k in ("authors", "text", "meta") and ABSTRACT_START.match(first) and len(" ".join(t)) > 60:
            change(j, "abstract", "abstract")
        elif "email" in on and (k == "footnote" or (k == "text" and page == 1)) and n <= 3 and len(" ".join(t)) < 200 and \
                EMAIL.search(" ".join(t)) and not PROSE.search(" ".join(t)):
            change(j, "authors", "email")
        elif "affil" in on and k in ("text", "abstract", "footnote", "list") and not PROSE.search(" ".join(t)) and \
                sum(bool(AFFIL.search(x)) for x in t) >= max(1, 0.6 * n):
            change(j, "authors", "affil")
        elif "bullet" in on and k in ("authors", "reference", "meta") and BULLET.match(first):
            change(j, "list", "bullet")
        elif "ref" in on and has_refs and ((k in ("list", "text") and _is_ref(t)) or (k == "footnote" and _is_ref(t, True))):
            change(j, "reference", "ref")
        elif "credit" in on and k == "reference" and CREDIT.match(first):
            change(j, "list", "credit")
        elif "ack" in on and k == "meta" and page > 1 and ACK.match(first):
            change(j, "text", "ack")

    heads = [(j, t[0]) for j, t in texts.items() if t and blocks[j]["kind"] == "heading" and len(t) <= 2]
    if "symbols" in on:
        for hj, ht in heads:
            if not SYM_HEAD.match(ht):
                continue
            h = blocks[hj]["bbox"]  # 같은 단 = 왼쪽 끝이 머리글 왼쪽 끝 언저리(두 칸 목록이면 오른쪽 칸까지 250pt 안)
            col = sorted((j for j, b in enumerate(blocks) if b["bbox"][1] >= h[3] - 2 and h[0] - 15 <= b["bbox"][0] < h[0] + 250),
                         key=lambda j: blocks[j]["bbox"][1])
            for j in col:  # 머리글 바로 아래부터 다음 머리글·그림·본문 문단 전까지, 기호 풀이처럼 생긴 블록만
                if blocks[j]["kind"] in ("heading", "title") or blocks[j]["kind"] in IMAGE:
                    break
                t = texts.get(j, [])
                if blocks[j]["kind"] == "list" or (blocks[j]["kind"] in ("text", "footnote") and _symbol_like(t)):
                    change(j, "symbols", "symbols")
                elif len(t) > 2:  # 'The following abbreviations are used …' 같은 한두 줄 안내는 건너뛰고, 긴 문단이면 멈춤
                    break
            # 어느 블록에도 안 든 줄(모델이 목록을 통째로 못 잡은 쪽): 머리글 아래, 머리글 언저리와 가로로 겹치는 줄 + 그 줄과 같은 높이의 줄
            # (가운데 머리글 아래 두 칸 약어표의 왼쪽 약어 칸까지), 다음 머리글·그림 위까지
            x_lo, x_hi = h[0] - 15, h[0] + 300
            stop = min((b["bbox"][1] for b in blocks if b["bbox"][1] > h[3] and (b["kind"] in ("heading", "title") or b["kind"] in IMAGE)
                        and b["bbox"][0] < x_hi and b["bbox"][2] > x_lo), default=1e9)
            below = [i for i, j in enumerate(own) if j is None and lines[i][1].strip() and lines[i][0][1] >= h[3] - 2 and lines[i][0][3] <= stop + 2]
            seed = [i for i in below if lines[i][0][2] > x_lo and lines[i][0][0] < x_hi]
            ids = [i for i in below if any(abs(lines[i][0][1] - lines[k][0][1]) < 3 for k in seed)]
            if len(ids) >= 3:
                bb = [min(lines[i][0][0] for i in ids), min(lines[i][0][1] for i in ids), max(lines[i][0][2] for i in ids), max(lines[i][0][3] for i in ids)]
                blocks.append({"bbox": bb, "kind": "symbols"})
                if log is not None:
                    log["symbols-lines"] = log.get("symbols-lines", 0) + len(ids)

    if "stamp" in on:  # 'Downloaded from …' 줄(세로로 찍힌 것도)만 감싸는 margin 블록 → 그 줄이 캡션·본문 블록에 걸려 있어도 가려짐
        for i, ln in enumerate(lines):
            if STAMP.match(ln[1]) and (own[i] is None or blocks[own[i]]["kind"] not in ("header", "footer", "margin")):
                blocks.append({"bbox": list(ln[0]), "kind": "margin"})
                if log is not None:
                    log["stamp"] = log.get("stamp", 0) + 1

    if "figcap" in on:  # 그림 상자 안의 'Figure 1 …' 줄 + 바로 아래 같은 왼쪽 끝으로 이어진 줄 → caption 블록(그림 상자는 그대로)
        for j, ids in list(mine.items()):
            if blocks[j]["kind"] != "figure":
                continue
            ids = order(ids)
            for a, i in enumerate(ids):
                if not CAP_START.match(lines[i][1]):
                    continue
                cap = [i]
                for k2 in ids[a + 1:]:
                    p, q = lines[cap[-1]][0], lines[k2][0]
                    if q[1] - p[3] > 1.2 * max(p[3] - p[1], 4) or abs(q[0] - lines[i][0][0]) > 20:
                        break
                    cap.append(k2)
                if sum(len(lines[x][1].strip()) for x in cap) >= 25:
                    blocks.append({"bbox": [min(lines[x][0][0] for x in cap), min(lines[x][0][1] for x in cap),
                                            max(lines[x][0][2] for x in cap), max(lines[x][0][3] for x in cap)], "kind": "caption"})
                    if log is not None:
                        log["figcap"] = log.get("figcap", 0) + 1
                break

    if "orphan" in on:
        own = _owner(lines, blocks)  # symbols·figcap이 새로 만든 블록이 품은 줄은 뺌
        lone = order([i for i, j in enumerate(own) if j is None and lines[i][1].strip()])
        for i in lone:
            bb, t = lines[i][0], lines[i][1].strip()
            if has_refs and _is_ref([t]):
                kind, rule = "reference", "orphan-ref"
            elif META_START.match(t) or DATE_EVENT.search(t[:80]):
                kind, rule = "meta", "orphan-meta"
            else:
                h = max(bb[3] - bb[1], 4)
                near = []
                for b in blocks:
                    x0, y0, x1, y1 = b["bbox"]
                    ov = min(x1, bb[2]) - max(x0, bb[0])
                    gap = max(y0 - bb[3], bb[1] - y1, 0)
                    if ov >= 0.5 * (bb[2] - bb[0]) and gap <= 1.5 * h and b["kind"] not in IMAGE:
                        near.append((gap, b["kind"]))
                if not near:
                    continue
                kind, rule = min(near)[1], "orphan-near"
            last = blocks[-1] if blocks and blocks[-1].get("orphan") else None
            if last and last["kind"] == kind and bb[1] - last["bbox"][3] <= 1.5 * max(bb[3] - bb[1], 4) and \
                    min(last["bbox"][2], bb[2]) > max(last["bbox"][0], bb[0]):  # 바로 아래 이어진 줄은 한 블록으로
                last["bbox"] = [min(last["bbox"][0], bb[0]), last["bbox"][1], max(last["bbox"][2], bb[2]), bb[3]]
            else:
                blocks.append({"bbox": list(bb), "kind": kind, "orphan": True})
            if log is not None:
                log[rule] = log.get(rule, 0) + 1
    return blocks
