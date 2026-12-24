"""여러 논문 대화(서재의 '여러 논문 대화' 탭): 대화 이름, AI에 보낼 논문 자료 묶기, 관련 논문 찾기.

- 이름: 논문 두 편이면 'A와 B 비교'처럼 논문 제목을 줄여 짓는다(make_title).
- 자료: 논문마다 제목·키워드·저장된 요약을 넣고, 남는 길이 안에서 본문을 넣는다(build_context).
  참고문헌 목록은 넣지 않고, 함께 고른 논문을 가리키는 항목만 맨 앞에 알린다(reference_links).
  다 들어가면 본문 전체, 넘치면 중요한 절(초록·서론·결과·결론)과 절의 첫 문단부터 골라 넣는다.
  고르는 방법은 질문과 상관없이 늘 같다: 질문이 한국어라 영어 논문과 낱말로 맞춰 보기 어렵고,
  자료가 같으면 Claude Code의 프롬프트 캐시를 다음 질문에도 쓴다.
- 관련 논문: 서재 안은 제목·키워드·초록의 낱말이 겹치는 정도(AI 없음), 바깥은 OpenAlex(무료, 키 없음) 검색.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from typing import Callable, Optional

from ..i18n import msg as _msg

MAX_PAPERS = 30  # 한 대화에 넣을 수 있는 논문 수
MULTI_BUDGET = 240_000  # AI에 보내는 논문 자료(요약·초록·본문) 전체 글자 수 한도(영어 약 6만 토큰)
SUMMARY_SHARE = 0.5  # 요약만으로 이만큼을 넘으면 요약을 줄인다

# ---------------------------------------------------------------------------
# 대화 이름
# ---------------------------------------------------------------------------

_END_WORDS = {"a", "an", "the", "of", "for", "and", "or", "in", "on", "with", "via", "to", "by", "from", "using", "based", "at"}


def short_title(title: str) -> str:
    """대화 이름에 넣을 짧은 논문 이름: 'BERT: Pre-training …' → 'BERT', 긴 제목은 앞 낱말 몇 개"""
    t = " ".join((title or "").split())
    for sep in (": ", " - ", " — ", " – "):
        head = t.split(sep, 1)[0].strip()
        if sep in t and 2 <= len(head) <= 30:
            return head
    if len(t) <= 28:
        return t
    words = t.split(" ")
    if len(words) == 1:  # 띄어쓰기 없는 제목(중국어 등)
        return t[:16] + "…"
    out: list[str] = []
    for w in words:
        if len(" ".join(out + [w])) > 26:
            break
        out.append(w)
    while len(out) > 1 and out[-1].lower().strip(",.;") in _END_WORDS:
        out.pop()
    return (" ".join(out) or t[:16]).rstrip(",.;:") + "…"


_DIGIT_BATCHIM = set("013678")  # 영·일·삼·육·칠·팔


def has_batchim(word: str) -> bool:
    """마지막 글자를 읽었을 때 받침이 있는지(와/과를 고르려고). 영어는 대강 맞춘다."""
    w = re.sub(r"[^0-9A-Za-z가-힣]+$", "", word or "")
    if not w:
        return False
    ch = w[-1]
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    if ch.isdigit():
        return ch in _DIGIT_BATCHIM
    tail = re.search(r"[A-Za-z]+$", w).group(0)
    if tail.isupper() and len(tail) <= 5:  # 약어는 알파벳 이름으로 읽는다: CNN(엔)·LSTM(엠)·BERT(티)
        return tail[-1] in "LMNR"
    return tail.lower().endswith(("m", "n", "l", "ng", "le", "me", "ne"))


def make_title(titles: list[str], folder: str = "") -> str:
    """논문 제목들(대화 차례)로 대화 이름을 짓는다."""
    names = [short_title(t) for t in titles if t]
    if not names:
        return _msg("chat.new_title")
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        a, b = names
        return _msg("chat.title_pair_batchim" if has_batchim(a.rstrip("…")) else "chat.title_pair", a=a, b=b)
    if folder:
        return _msg("chat.title_folder", folder=folder, n=len(names))
    return _msg("chat.title_more", first=names[0], n=len(names) - 1)


# ---------------------------------------------------------------------------
# AI에 보낼 논문 자료
# ---------------------------------------------------------------------------

_SEG_ITEM = r's\d+(?:\s*[:：]\s*["“”][^"“”\]\n]*["“”])?'  # 요약의 근거는 's12:"옮긴 글"'일 수 있다
_SEG_MARK_RE = re.compile(r"\[\[\s*(" + _SEG_ITEM + r"(?:\s*[,，、;]\s*" + _SEG_ITEM + r")*)\s*\]\]")
_API_CITE_RE = re.compile(r"\[\[c:\d+\]\]")
# 절 제목으로 본 중요도(넘칠 때 이 차례로 남긴다). 기본은 1
_SECTION_SCORE = [
    (re.compile(r"conclu|summary|concluding|closing|remarks|outlook|discussion|contribution|결론|맺음|요약|토의|结论|总结|zusammenfassung|fazit", re.I), 3),
    (re.compile(r"introduc|motivation|서론|머리말|引言|绪论|einleitung", re.I), 2),
    (re.compile(r"result|experiment|evaluation|numerical|example|application|case stud|validation|verification|performance|결과|실험|예제|算例|结果|ergebnis", re.I), 2),
    (re.compile(r"related work|background|literature|previous work|preliminar|appendix|acknowledg|supplement|nomenclature|관련 연구|부록|감사|附录|致谢|anhang", re.I), 0),
]
_SKIP_KINDS = {"figure", "reference", "keywords", "title"}


def _section_score(heading: str) -> float:
    for rx, score in _SECTION_SCORE:
        if rx.search(heading):
            return score
    return 1


def summary_for_prompt(summary: Optional[dict]) -> str:
    """저장된 요약: 근거 표시 [[s12,s15]]는 그 논문의 문단 번호 [s12, s15]로(AI가 근거로 쓸 수 있다)"""
    md = (summary or {}).get("markdown") or ""
    md = _API_CITE_RE.sub("", md)
    return _SEG_MARK_RE.sub(lambda m: "[" + ", ".join(re.findall(r"(?<![\w\"“”])s\d+(?=\s*(?:[:：,，、;]|$))", m.group(1))) + "]", md).strip()


def paper_material(n: int, paper: dict, structure: dict, summary: Optional[dict], rich_to_llm: Callable[[str], str]) -> dict:
    """논문 하나의 자료: 머리(제목·키워드), 요약, 본문 조각(점수가 붙은 문단)"""
    title = (structure.get("title") or paper.get("title") or "").strip()
    head = f"Title: {title}"
    if paper.get("keywords"):
        head += "\nKeywords: " + "; ".join(paper["keywords"])
    units: list[dict] = []
    section = 1.0
    first = False
    for s in structure.get("segments", []):
        kind = s.get("kind")
        if kind in _SKIP_KINDS:
            continue
        if kind == "heading":
            text = "#" * max(1, min(4, s.get("level") or 1)) + " " + rich_to_llm(s.get("text", ""))
            section = _section_score(s.get("plain") or text)
            first = True
            units.append({"id": s["id"], "text": text[:300], "head": True, "score": 99})
            continue
        if kind == "table":
            text = "[표] " + (s.get("table_md") or s.get("plain") or "")[:2500]
        elif kind == "formula":
            text = "[수식] " + rich_to_llm(s.get("text", ""))[:400]
        elif kind == "caption":
            text = "[캡션] " + rich_to_llm(s.get("text", ""))
        else:
            text = rich_to_llm(s.get("text", ""))
        text = re.sub(r"\s+\n", "\n", text).strip()[:6000]
        if len(text) < 2:
            continue
        if kind == "abstract":
            score = 9.0
        elif kind in ("authors", "footnote"):
            score = 0.0
        else:
            score = section + (1 if first else 0) + (0.5 if kind == "caption" else 0) - (1 if kind == "formula" else 0)
        first = False
        units.append({"id": s["id"], "text": text, "head": False, "score": score})
    return {
        "n": n,
        "id": paper["id"],
        "title": title,
        "authors": paper.get("authors") or "",
        "year": paper.get("year") or "",
        "refs": [(s["id"], " ".join((s.get("plain") or "").split())) for s in structure.get("segments", []) if s.get("kind") == "reference"],
        "head": head,
        "summary": summary_for_prompt(summary),
        "units": units,
        "ids": {s["id"] for s in structure.get("segments", []) if s.get("id")},
        "pages": {s["id"]: s.get("page") or 0 for s in structure.get("segments", []) if s.get("id")},
        "plain": {s["id"]: re.sub(r"\s+", " ", s.get("plain") or "").strip()[:240] for s in structure.get("segments", []) if s.get("id")},
    }


def _line(u: dict) -> str:
    return f"[{u['id']}] {u['text']}"


def _body_len(units: list[dict]) -> int:
    return sum(len(_line(u)) + 1 for u in units)


def _pick_units(units: list[dict], allowance: int) -> tuple[list[str], str]:
    """본문 조각을 한도 안에서 고른다: 다 들어가면 전체, 아니면 절 제목 전부 + 점수 높은 문단(원래 차례로, 빠진 곳은 …)"""
    if _body_len(units) <= allowance:
        return [_line(u) for u in units], "full"
    keep = {i for i, u in enumerate(units) if u["head"]}
    used = sum(len(_line(units[i])) + 1 for i in keep)
    if used > allowance:  # 절 제목만으로도 넘치면 본문은 넣지 않는다
        return [], "none"
    order = sorted((i for i, u in enumerate(units) if not u["head"]), key=lambda i: (-units[i]["score"], i))
    for i in order:
        size = len(_line(units[i])) + 1
        if used + size <= allowance:
            keep.add(i)
            used += size
    if not any(not units[i]["head"] for i in keep):
        return [], "none"
    lines: list[str] = []
    gap = False
    for i, u in enumerate(units):
        if i in keep:
            if gap and lines and lines[-1] != "…":
                lines.append("…")
            lines.append(_line(u))
            gap = False
        elif not u["head"]:
            gap = True
    if gap:
        lines.append("…")
    return lines, "partial"


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    nl = cut.rfind("\n")
    return (cut[:nl] if nl > limit * 0.6 else cut).rstrip() + "\n…(요약 뒷부분 생략)"


# 참고문헌 문단 맨 앞의 번호: '[28] A', '(4) Islam', '3. Durand', 위첨자가 풀린 '41B. Sudret'·'17 Kaltenbacher'
_REF_NO_RE = re.compile(r"\s*(?:\[([1-9]\d{0,2})\]|\(([1-9]\d{0,2})\)|([1-9]\d{0,2})\.\s+(?=[^\W\d_])|([1-9]\d{0,2})\s*(?=[A-Z]))")


def _flat(text: str) -> str:
    """악센트·합자·수학 글꼴 차이를 없앤 글"""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def reference_links(materials: list[dict]) -> list[str]:
    """고른 논문의 참고문헌 항목 중 함께 고른 다른 논문과 제목·첫 저자가 같은 것을 한 줄씩.
    연도는 견주지 않는다(학회판과 학술지판은 연도가 다르다). 항목과 그 논문의 연도를 같이 보여 AI가 판이 다를 수 있음을 안다."""
    # shortcut: 제목 글자가 같은 것만. 제목이 없는 서지나 제목을 바꿔 인용한 것까지 이으려면 논문 DOI를 저장해 견줄 것
    wanted = []
    for m in materials:
        chars = [c for c in _flat(m["title"]) if c.isalnum()]
        if len(chars) < 12:  # 짧고 흔한 제목은 잘못 잇기 쉽다
            continue
        title = re.compile(r"[\W_]*".join(map(re.escape, chars)) + r"(?=\s*(?:[^\w\s:–—-]|\Z)|\n(?!\s*(?-i:[a-z])))", re.I)  # 다음 문단이 소문자로 이어지면 더 긴 제목
        first = re.sub(r"\s+(?:Jr|Sr)\.?$", "", _flat(m["authors"]).split(",")[0].strip()).split()
        author = re.compile(rf"(?<![^\W_]){re.escape(first[-1])}(?![^\W_])", re.I) if first else None
        wanted.append((m, title, author))
    next_no = lambda k: re.compile(rf"\[{k}\]|(?<=[.\]]\s)\(?{k}[.)]\s*(?=[^\W\d_])")  # noqa: E731  한 문단에 붙은 다음 항목의 번호
    out = []
    for src in materials:
        lines = [_flat(t) for _, t in src["refs"]]
        text = "\n".join(lines)  # 제목이 두 문단에 걸쳐도 찾는다
        numbered = bool(lines and _REF_NO_RE.match(lines[0]))
        for dst, title, author in wanted:
            if dst is src:
                continue
            for hit in title.finditer(text):
                before = text[: hit.start()].rstrip()
                if before and before[-1].isalpha():  # 더 긴 제목의 뒷부분
                    continue
                num, start, at = 0, 0, 0
                row = text.count("\n", 0, hit.start())
                for line in lines[: row + 1]:
                    start, pos = at, at
                    m = _REF_NO_RE.match(line) if numbered else None
                    if m:
                        num, pos = int(next(g for g in m.groups() if g)), at + m.end()
                    # 한 문단에 여러 항목이 붙은 목록: 다음 번호를 차례로 따라간다
                    while num:
                        nx = next_no(num + 1).search(text, pos, min(at + len(line), hit.start() + 1))
                        if not nx:
                            break
                        num, start, pos = num + 1, nx.start(), nx.end()
                    at += len(line) + 1
                start = max(start, hit.start() - 300)
                if author:  # 저자는 제목 앞에 온다
                    names = list(author.finditer(text, start, hit.start()))
                    if not names:
                        continue
                    if not num:  # 저자·연도 목록은 여러 항목이 붙어 있어도 첫 저자부터가 그 항목('Cram, S., …, 2023b. 제목')
                        start = names[-1].start()
                end = hit.end()  # 저자·연도 목록은 연도가 제목 앞이라 제목까지면 된다
                if num:
                    end = min(end + 200, len(text))
                    nx = next_no(num + 1).search(text, hit.end(), end)
                    end = nx.start() if nx else end
                    eol = text.find("\n", hit.end(), end)
                    end = eol if eol >= 0 else end
                entry = unicodedata.normalize("NFC", text[start:end].replace("\n", " ")).strip()
                which = f"reference [{num}]" if num else "a reference (cited by author and year)"
                year = f", {dst['year']}" if dst["year"] else ""
                out.append(f'P{src["n"]} {which} = P{dst["n"]} ("{dst["title"]}"{year}). Entry at P{src["n"]} [{src["refs"][row][0]}]: {entry}')
    return out


def build_context(materials: list[dict], budget: int = 0) -> tuple[str, list[dict]]:
    """논문 자료들을 길이 한도 안의 <papers> 글 하나로. (글, 논문마다 {"n", "summary", "text": full|partial|none})"""
    links = reference_links(materials)
    link_text = "<reference_links>\n" + "\n".join(links) + "\n</reference_links>\n\n" if links else ""
    budget = (budget or MULTI_BUDGET) - len(link_text)
    heads = [len(m["head"]) + 120 for m in materials]
    sums = [m["summary"] for m in materials]
    if materials and sum(heads) + sum(len(s) for s in sums) > budget * SUMMARY_SHARE:
        each = max(1200, int((budget * SUMMARY_SHARE - sum(heads)) / len(materials)))
        sums = [_cut(s, each) for s in sums]
    rest = budget - sum(heads) - sum(len(s) for s in sums)
    # 남는 길이를 본문에 나눠 준다. 짧은 논문은 다 넣고 남은 몫을 긴 논문에 다시 나눈다. 요약이 없는 논문은 본문을 더 받는다
    need = {i: _body_len(m["units"]) for i, m in enumerate(materials)}
    weight = {i: (1.0 if sums[i] else 1.5) for i in need}
    allow: dict[int, int] = {}
    left = dict(need)
    while left and rest > 0:
        unit = rest / sum(weight[i] for i in left)
        small = [i for i in left if left[i] <= unit * weight[i]]
        if not small:
            for i in left:
                allow[i] = int(unit * weight[i])
            break
        for i in small:
            allow[i] = left.pop(i)
            rest -= allow[i]
    blocks, info = [], []
    for i, m in enumerate(materials):
        lines, kind = _pick_units(m["units"], allow.get(i, 0))
        title = m["title"].replace('"', "'")
        parts = [f'<paper n="{m["n"]}" title="{title}" summary="{"yes" if sums[i] else "no"}" text="{kind}">', m["head"]]
        if sums[i]:
            parts += ["<summary>", sums[i], "</summary>"]
        if lines:
            parts += ["<text>", *lines, "</text>"]
        parts.append("</paper>")
        blocks.append("\n".join(parts))
        info.append({"n": m["n"], "summary": bool(sums[i]), "text": kind})
    return "<papers>\n" + link_text + "\n\n".join(blocks) + "\n</papers>", info


# ---------------------------------------------------------------------------
# 관련 논문: 서재 안(낱말 겹침)
# ---------------------------------------------------------------------------

_STOP = set(
    """about above after again against also among analysis and any approach are based been being below between both but can could does doing
    during each effect effects few for from further has have having here how into its itself just may method methods model models more most
    new not novel only other our out over paper present proposed same should show shown some such study than that the their them then there
    these they this those through under using use used very was were what when where which while who will with within without would two one
    three via results result data however thus non well first second given order case cases""".split()
)
_WORD_RE = re.compile(r"[a-z][a-z0-9\-]{2,}")


def _stem(w: str) -> str:
    for suf, keep in (("ies", "y"), ("sses", "ss"), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 4 and not w.endswith(("ss", "us", "is")):
            return w[: len(w) - len(suf)] + keep
    return w


def _terms(paper: dict, abstract: str) -> Counter:
    """논문의 낱말: 키워드 구절(3번 셈), 제목 낱말(2번), 초록 낱말(1번)"""
    c: Counter = Counter()
    for k in paper.get("keywords") or []:
        c["kw:" + " ".join(_stem(w) for w in _WORD_RE.findall(k.lower()))] += 3
        for w in _WORD_RE.findall(k.lower()):
            if w not in _STOP:
                c[_stem(w)] += 2
    for w in _WORD_RE.findall((paper.get("title") or "").lower()):
        if w not in _STOP:
            c[_stem(w)] += 2
    for w in _WORD_RE.findall(abstract.lower()):
        if w not in _STOP:
            c[_stem(w)] += 1
    c.pop("kw:", None)
    return c


def related_in_library(chosen: list[dict], others: list[dict], abstracts: dict[str, str], limit: int = 6) -> list[dict]:
    """대화의 논문들(chosen)과 낱말이 많이 겹치는 서재의 다른 논문. [{"id", "title", "score", "shared": [겹치는 말]}]"""
    every = chosen + others
    if not chosen or not others:
        return []
    terms = {p["id"]: _terms(p, abstracts.get(p["id"], "")) for p in every}
    df: Counter = Counter()
    for c in terms.values():
        df.update(set(c))
    total = len(every)

    def vec(c: Counter) -> dict[str, float]:
        v = {t: (1 + math.log(n)) * math.log(1 + total / df[t]) for t, n in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    vecs = {pid: vec(c) for pid, c in terms.items()}
    profile: Counter = Counter()
    for p in chosen:
        for t, x in vecs[p["id"]].items():
            profile[t] += x / len(chosen)
    surface = {}  # 겹치는 말을 보여 줄 때 쓸 원래 표기(줄기 'respons' 대신 'responses')
    for p in every:
        for k in p.get("keywords") or []:
            surface.setdefault("kw:" + " ".join(_stem(w) for w in _WORD_RE.findall(k.lower())), k)
        for w in _WORD_RE.findall(" ".join([p.get("title") or "", *(p.get("keywords") or []), abstracts.get(p["id"], "")]).lower()):
            surface.setdefault(_stem(w), w)
    out = []
    for p in others:
        v = vecs[p["id"]]
        score = sum(x * profile.get(t, 0.0) for t, x in v.items())
        if score < 0.06:
            continue
        top = sorted((t for t in v if t in profile), key=lambda t: -v[t] * profile[t])
        shared: list[str] = []
        for t in top:
            label = surface.get(t, t[3:] if t.startswith("kw:") else t)
            if label and label.lower() not in (s.lower() for s in shared) and not any(label.lower() in s.lower() for s in shared):
                shared.append(label)
            if len(shared) >= 4:
                break
        out.append({"id": p["id"], "title": p["title"], "score": round(score, 3), "shared": shared})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def suggest_query(chosen: list[dict]) -> str:
    """바깥 검색에 넣어 줄 검색어: 대화의 논문들에 자주 나오는 키워드(쉼표로 나눔). 키워드가 없으면 제목의 낱말"""
    count: Counter = Counter()
    first: dict[str, str] = {}
    for p in chosen:
        for k in dict.fromkeys(k.strip() for k in p.get("keywords") or [] if k.strip()):
            key = k.lower()
            count[key] += 1
            first.setdefault(key, k)
    words = [first[k] for k, _ in sorted(count.items(), key=lambda kv: (-kv[1], list(first).index(kv[0])))][:4]
    if not words:
        c: Counter = Counter()
        for p in chosen:
            c.update(w for w in _WORD_RE.findall((p.get("title") or "").lower()) if w not in _STOP)
        words = [w for w, _ in c.most_common(4)]
    return ", ".join(words)


# ---------------------------------------------------------------------------
# 관련 논문: 바깥(OpenAlex). 사용자가 '찾기'를 누를 때만 검색어를 보낸다
# ---------------------------------------------------------------------------

OPENALEX_URL = "https://api.openalex.org/works"
OPENALEX_FIELDS = "id,doi,title,publication_year,authorships,primary_location,best_oa_location,cited_by_count,abstract_inverted_index"


class SearchError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 검색 오류"""


def openalex_query(text: str) -> str:
    """'a b, c d' → '"a b" OR "c d"' (쉼표로 나눈 말 중 하나라도 든 논문, 많이 든 것부터). 쉼표가 없으면 그대로"""
    parts = [" ".join(p.replace('"', " ").split()) for p in re.split(r"[,;，；\n]", text or "")]
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return parts[0] if parts else ""
    return " OR ".join(f'"{p}"' if " " in p else p for p in parts[:8])


def _fetch_json(url: str, context=None) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "PaperLens (personal paper reader)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25, context=context) as r:
        return json.loads(r.read(8_000_000).decode("utf-8"))


def _abstract(inv: Optional[dict], limit: int = 320) -> str:
    """OpenAlex의 초록(낱말 → 자리 목록)을 글로 되돌린다"""
    if not isinstance(inv, dict):
        return ""
    at: dict[int, str] = {}
    for w, places in inv.items():
        for i in places if isinstance(places, list) else []:
            if isinstance(i, int) and i < 400:
                at[i] = w
    text = " ".join(at[i] for i in sorted(at))
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def _arxiv_pdf(*urls: Optional[str]) -> str:
    for u in urls:
        m = re.match(r"^https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/([^?#]+?)(?:\.pdf)?/?$", u or "")
        if m:
            return f"https://arxiv.org/pdf/{m.group(1)}"
    return ""


def norm_title(t: str) -> str:
    return "".join(c for c in _flat((t or "").lower()) if c.isalnum())  # 한자·가나 제목도 글자로 남긴다


def openalex_search(text: str, library: list[dict], context=None, per_page: int = 10) -> list[dict]:
    """OpenAlex에서 논문을 찾는다. library: 서재 논문들(이미 있는 논문 표시용)"""
    q = openalex_query(text)
    if not q:
        raise SearchError(_msg("search.need_query"))
    url = OPENALEX_URL + "?" + urllib.parse.urlencode({"search": q[:500], "per-page": str(per_page), "select": OPENALEX_FIELDS})
    try:
        data = _fetch_json(url, context)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise SearchError(_msg("search.quota"))
        raise SearchError(_msg("search.http", code=e.code))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SearchError(_msg("search.connect", reason=getattr(e, "reason", e)))
    except ValueError:
        raise SearchError(_msg("search.bad_result"))
    have = {k: p["id"] for p in library if (k := norm_title(p.get("title") or ""))}
    out = []
    for w in data.get("results") or []:
        if not isinstance(w, dict):
            continue
        title = re.sub(r"<[^>]+>", "", w.get("title") or "").strip()
        if not title:
            continue
        names = [((a.get("author") or {}).get("display_name") or "") for a in (w.get("authorships") or [])]
        names = [n for n in names if n]
        prim = w.get("primary_location") or {}
        best = w.get("best_oa_location") or {}
        pdf = _arxiv_pdf(best.get("landing_page_url"), best.get("pdf_url"), prim.get("landing_page_url")) or best.get("pdf_url") or prim.get("pdf_url") or ""
        link = w.get("doi") or prim.get("landing_page_url") or best.get("landing_page_url") or w.get("id") or ""
        out.append(
            {
                "title": title,
                "authors": ", ".join(names[:3]) + (_msg("search.et_al") if len(names) > 3 else ""),
                "year": w.get("publication_year"),
                "venue": ((prim.get("source") or {}).get("display_name") or ""),
                "cited": w.get("cited_by_count") or 0,
                "abstract": _abstract(w.get("abstract_inverted_index")),
                "url": link if str(link).startswith(("http://", "https://")) else "",
                "pdf": pdf if str(pdf).startswith(("http://", "https://")) else "",
                "inLibrary": have.get(norm_title(title)),
            }
        )
    return out
