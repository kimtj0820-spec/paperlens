"""번역 흠 검사: 한자·영어가 남았나, 메모가 섞였나, 다른 문단 것으로 밀렸나, 다시 번역해야 하나."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from ..analysis.migrate import RUNIN_HEAD_RE

_CJK_RE = re.compile("[\u3040-\u30ff\u4e00-\u9fff]")


def stray_cjk(seg: dict, ko: str) -> bool:
    """한국어 번역에 원문에 없는 한자·가나가 섞였는가(모델이 가끔 '규則', '固有진동수'처럼 쓴다)"""
    return bool(_CJK_RE.search(ko or "")) and not _CJK_RE.search(seg.get("text") or "")


_NOTE_RE = re.compile(r"\(\s*(?:원문|역자\s?주|역주|옮긴이)")
_EN_RUN_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*(?:,? [A-Za-z][A-Za-z'’\-]*){3,}")
_EN_FUNC = {"the", "of", "by", "is", "are", "and", "to", "in", "for", "with", "on", "that", "this", "we", "as", "be", "was", "were", "from", "at", "an", "a"}


def left_english(seg: dict, ko: str) -> bool:
    """원문의 영어 구절(기능어가 든 네 낱말 이상)이 번역에 그대로 남았는가('출처' 문장만 'Source: Created by the authors.'로 둔 캡션).
    괄호 안에 덧붙인 원어와 따옴표 안의 제목, 수식은 보지 않는다."""
    plain = re.sub(r"<m>.*?</m>|<[^>]+>|\([^()]*\)|[“\"][^”\"]*[”\"]", " ", ko or "", flags=re.S)
    src = " ".join(re.sub(r"<[^>]+>", "", seg.get("text") or "").split())
    return any(_EN_FUNC & set(re.findall(r"[a-z]+", m.group(0).lower())) and m.group(0) in src for m in _EN_RUN_RE.finditer(" ".join(plain.split())))


# 번역 대신 들어간 AI 메모·정정('(번역 생략)', 'Hmm, let me restate …', '아래가 올바른 s190 번역입니다', '(이 줄은 무시하십시오 …)'):
# 원문에 없는 문단 번호('s123'), 문장 첫머리의 혼잣말, 맨 앞의 '다음은 … 번역입니다'(번역문은 '~다'로 끝나므로 '입니다'는 번역을 두고 하는 말이다)
_MEMO_RE = re.compile(
    r"\bs\d{1,4}\b|(?:^|(?<=[.!?…:(\[])|(?<=[.!?…:] ))(?:wait\s*[,.!…—–]|(?:hmm|let me|i need to)\b)"
    r"|^\W*(?:다음|아래|위|이상|이하|여기)[은는이가의 ][^.:]{0,40}번역(?:문|본)?(?:\s*결과)?입니다",
    re.I,
)
# (메모에 나오는 말, 원문에 이런 말이 있으면 바른 번역일 수 있음): 기계 번역·단백질 번역 논문의 '다음 번역 단계'
_MEMO_WORDS = (
    (
        re.compile(r"번역(?:은|을|이)?\s*(?:생략|누락)|(?:위|아래|다음)(?:의)?\s*번역|이어서 번역|별도로 번역|번역되어야"),
        re.compile(r"translat|\bN?MT\b|übersetz|tradu|번역|翻", re.I),
    ),
    (re.compile(r"이하 수정|정정합니다|검토 필요|무시하십시오"), re.compile(r"correct|errat|revis|modif|review|ignor|disregard|neglect", re.I)),
)


def _memo(src: str, ko: str) -> bool:
    """번역 대신(또는 번역에 붙여) AI가 적은 머리말·메모가 있는가"""
    return any(m.group(0).lower() not in src.lower() for m in _MEMO_RE.finditer(ko)) or any(p.search(ko) and not ok.search(src) for p, ok in _MEMO_WORDS)


def rejected(seg: dict, ko: str, lang: str = "ko") -> bool:
    """저장하면 안 되는 번역인가(묶음 번역에서 모델이 항목을 밀려 적거나 메모를 남긴 것: 교재를 haiku로 번역할 때 나왔다).
    - 번역 대신 메모: 원문에 없는 문단 번호·'세그먼트'·'Wait'·'(번역 생략)' 같은 말, 괄호·대괄호로만 된 번역, 원문이 300자 넘는데 0.2배보다 짧은 번역
    - 제목 번역에 다음 문단이 들어감: 제목 번역이 원문보다 2.5배 넘게 길다"""
    src = " ".join(re.sub(r"<[^>]+>", "", seg.get("text") or "").split())
    ko_plain = " ".join(re.sub(r"<[^>]+>", "", ko or "").split())
    if not ko_plain:
        return False
    if _memo(src, ko_plain):
        return True
    # (괄호 하나로 통째 감싼 번역: '(3) 품질 … (예: …)'처럼 앞 괄호가 중간에 닫히는 목록 항목은 아니다)
    wrapped = lambda t: bool(re.fullmatch(r"\((?:[^()]|\([^()]*\))*\)|\[(?:[^\[\]]|\[[^\[\]]*\])*\]", t))  # noqa: E731
    if wrapped(ko_plain) and not wrapped(src):
        return True
    if len(src) > 300 and len(ko_plain) < 0.2 * len(src):
        return True
    if seg.get("kind") not in ("heading", "title"):
        return False
    # 번호 붙은 제목의 번역에 그 번호가 없음('1.4 Choosing Numerical Methods' → '표 1.1 진동음향 해석 방법들의 …')
    num = re.match(r"(\d+(?:\.\d+)+)\b", src)
    if num and not re.search(r"(?<![\d.])" + re.escape(num.group(1)) + r"(?![\d.]*\d)", ko_plain):
        return True
    # (한국어가 아닌 출력은 원문(한국어 등)보다 글자가 훨씬 길다)
    return len(ko_plain) > (2.5 if lang == "ko" else 4) * len(src) + 10


_SIG_RE = re.compile(r"\d+(?:\.\d+)*|[A-Za-z]{3,}")


def _sig(text: str) -> set:
    """번역이 어느 원문의 것인지 가늠하는 표시: 숫자('15.2', '3')와 세 글자 넘는 라틴 낱말(소문자로)"""
    return {t.lower() for t in _SIG_RE.findall(re.sub(r"<[^>]+>", " ", text or ""))}


def misplaced(segs: list, kos: dict) -> set:
    """번역이 다른 문단 것으로 밀린 문단(segs는 읽는 차례, kos: 문단 ID → 번역). 번역의 숫자·라틴 낱말이 셋 넘고, 앞뒤 두 문단 안의
    이웃 원문과 맞는 비율이 자기 원문과 맞는 비율보다 0.34 넘게 높고 0.5 이상이며, 자기 원문에 없는 그 이웃의 숫자(그림·식 번호 등)가
    번역에 있을 때(Figure 15.1 캡션에 '그림 15.2 …'가 든 것). 제대로 된 번역은 숫자가 다 자기 원문에 있어 걸리지 않는다
    (약어를 풀어 쓴 'CB' → 'Craig–Bampton'처럼 이웃의 낱말만 맞는 것도 아니다)"""
    # (번역에 숫자·라틴 낱말이 한두 개뿐이면: 자기 원문과는 하나도 안 맞고 이웃과는 다 맞으며, 맞는 것이 점 붙은·두 자리 넘는 숫자이거나 둘 넘고,
    #  번역 길이도 이웃 원문 쪽이 이 논문의 보통 길이 비율에 더 가까울 때)
    import math

    out = set()
    sigs = [_sig(s.get("text") or "") for s in segs]
    plain = lambda t: len(" ".join(re.sub(r"<[^>]+>", " ", t or "").split()))  # noqa: E731
    ratios = sorted(plain(kos[s["id"]]) / plain(s.get("text")) for s in segs if kos.get(s["id"]) and plain(s.get("text")) >= 40)
    rmed = ratios[len(ratios) // 2] if ratios else 0.6
    off = lambda ko, src: abs(math.log(max(plain(ko), 1) / max(plain(src), 1) / rmed))  # noqa: E731
    for i, s in enumerate(segs):
        ko = kos.get(s["id"])
        t = _sig(ko) if ko else set()
        if not t:
            continue
        own = len(t & sigs[i]) / len(t)
        # 이웃 하나, 또는 붙은 이웃 둘을 합친 것(제목과 그 아래 문단이 한 번역으로 밀려 든 것: '1.3.5 향후 발전 방향\n\n계속 개발되고 …')
        #  여러 칸 밀리기도 해서 붙은 둘은 네 문단 안까지 보되, 자기 원문에 없는 점 붙은 번호('1.3.5')가 맞을 때만
        near_sets = [(j, sigs[j], False) for j in range(max(0, i - 2), min(len(segs), i + 3)) if j != i]
        if len(t) >= 5:
            near_sets += [(j, sigs[j] | sigs[j + 1], True) for j in range(max(0, i - 4), min(len(segs), i + 5) - 1) if i not in (j, j + 1)]
        for j, sig_j, pair in near_sets:
            hit = t & sig_j
            near = len(hit) / len(t)
            if pair:
                bad = near >= 0.5 and near > own + 0.34 and any(x[0].isdigit() and "." in x for x in hit - sigs[i])
            elif len(t) >= 3:
                bad = near >= 0.5 and near > own + 0.34 and any(x[0].isdigit() for x in hit - sigs[i])
            else:
                # (점 붙은 번호 '15.2'가 이웃 것이면 그것만으로, 아니면 둘 넘게 맞고 길이도 이웃 쪽이 맞을 때)
                bad = own == 0 and near == 1 and (
                    any("." in x for x in hit) or ((len(hit) >= 2 or any(len(x) >= 2 and x.isdigit() for x in hit)) and off(ko, segs[j].get("text")) + 0.4 < off(ko, s.get("text")))
                )
            if bad:
                out.add(s["id"])
                break
    return out


_SCRIPT_M_RE = re.compile(r"(\S?)\s*<m>\s*(<su[bp]>(?:(?!</m>).)*)</m>", re.S)
_LONE_LETTER_RE = re.compile(r"(?<![^\W\d_])[^\W\d_]\s*<m>\s*(<su[bp]>(?:(?!</m>).)*)</m>", re.S)


def _lost_base(src: str, ko: str) -> bool:
    """첨자로 시작하는 수식 조각이 앞의 한 글자를 잃었는가. 분석기가 'N_s + 1'을 'N<m><sub>s</sub> + 1</m>'로 가르면 AI가 조각만 먼저 쓰고
    고쳐 말한다('총 <m>ₛ + 1</m>이 아닌 N<m>ₛ + 1</m>개'). 낱말 뒤의 조각(인용 번호 'analysis<m>¹⁷</m>')은 한국어에서 앞말이 바뀌므로 보지 않는다"""
    key = lambda t: re.sub(r"\s+", "", unicodedata.normalize("NFKC", t))  # noqa: E731
    pairs = lambda t: [(key(a), key(x)) for a, x in _SCRIPT_M_RE.findall(t)]  # noqa: E731
    lone, all_src = Counter(key(x) for x in _LONE_LETTER_RE.findall(src)), pairs(src)
    seen = Counter(x for _, x in all_src)
    return any(lone[x] and lone[x] == seen[x] and (a, x) not in all_src for a, x in pairs(ko))


def flawed(seg: dict, ko: str, lang: str = "ko") -> bool:
    """다시 번역해야 할 흠이 있는 번역인가: 한자가 섞였거나, 입력의 꼬리표(</seg>)가 따라 들어갔거나, 번역자 주석('(원문 수식 … 그대로)')을
    달았거나, 한글 낱말 한가운데에 영문자가 끼어든 것('높Know하기'), 저장하면 안 되는 번역(rejected).
    lang: 번역 언어. 한국어 전용 점검(한글·원문 그대로·영어 제목)은 ko일 때만, 한자·가나 점검은 ja·zh가 아닐 때만"""
    ko = ko or ""
    if (lang not in ("ja", "zh") and stray_cjk(seg, ko)) or re.search(r"</?seg\b", ko) or _NOTE_RE.search(re.sub(r"<m>.*?</m>", "□", ko, flags=re.S)):
        return True
    if rejected(seg, ko, lang):
        return True
    # 키릴 문자('формулation'), LaTeX 표기('A^{-1}', 'w_{□}'), 원문을 화살표로 되풀이('Figure 2.8 Typical … → Figure 2.8 전형적인 …')
    src_raw = seg.get("text") or ""
    if (re.search(r"[Ѐ-ӿ]", ko) and not re.search(r"[Ѐ-ӿ]", src_raw)) or (re.search(r"[_^]\{", ko) and not re.search(r"[_^]\{", src_raw)):
        return True
    if "→" in ko and "→" not in src_raw and re.search(r"(?:[A-Za-z]{2,}\W+){3,}[A-Za-z]*\W*→", re.sub(r"<m>.*?</m>", " ", ko, flags=re.S)):
        return True
    # 수식 꼬리표가 깨짐: 열고 닫는 수가 다르거나 빈 수식(한글이 수식 그림 자리로 들어가거나 수식이 글자로 새어 나온다)
    if ko.count("<m>") != ko.count("</m>") or re.search(r"<m>\s*</m>", ko):
        return True
    if _lost_base(src_raw, ko):
        return True
    # 원문의 □(글자 정보 없는 기호)가 번역에서 빠짐: 화면은 수식 밖 □ 수가 같을 때만 원문 그림과 짝짓는다($…$로 풀어 쓴 번역은 뺌)
    if "□" in src_raw and "$" not in ko:
        out = lambda t: re.sub(r"<m>.*?</m>", " ", t, flags=re.S).count("□")
        if out(src_raw) != out(ko) or src_raw.count("□") > ko.count("□"):
            return True
        # □가 든 수식 조각을 바꿔 씀(괄호를 빼거나 앞 글자를 끌어넣음): 원문 조각과 짝지어지지 않아 화면에 □가 글자로 보인다
        key = lambda t: re.sub(r"\s+", "", unicodedata.normalize("NFKC", re.sub(r"\s+", "", t)))  # noqa: E731  (화면 mathimg.norm과 같게)
        srcm = {key(x) for x in re.findall(r"<m>(.*?)</m>", src_raw, flags=re.S)}
        if any("□" in x and key(x) not in srcm for x in re.findall(r"<m>(.*?)</m>", ko, flags=re.S)):
            return True
    if lang != "ko":
        return False
    # 대괄호 인용 안에 한글을 넣음('[20 참조]': 인용 링크가 안 된다)
    if re.search(r"\[\d+(?:\s*[,–-]\s*\d+)*\s*[가-힣]", ko):
        return True
    src = " ".join(re.sub(r"<[^>]+>", "", seg.get("text") or "").split())
    ko_plain = " ".join(re.sub(r"<[^>]+>", "", ko).split())
    # 캡션·본문 문단을 번역하지 않고 원문 그대로 둠('Fig. 1. Example 1: Sub structured clamped beam.'). 이름·약어 목록
    # ('BIW - Body In White', 'gPC - generalized polynomial chaos')과 짧은 이름표('Table 1')는 원문 그대로가 맞다
    if seg.get("kind") in ("caption", "text", "list", "abstract") and ko_plain == src:
        bare = re.sub(r"<m>.*?</m>", " ", seg.get("text") or "", flags=re.S)
        if len(re.findall(r"[A-Za-z]{2,}", bare)) > 4 and len(re.findall(r"\b[a-z][a-z'’\-]+\b", bare)) >= 3 and (seg.get("kind") == "caption" or re.search(r"[.!?]$", src)):
            return True
    # 문단 첫머리 절 제목('2.3.1. Methodology for … uncertainties.')을 영어 그대로 둠(같은 논문의 다른 절 제목은 번역됨).
    # 기능어 없는 제목('3.2.1. Latin Hypercube sampling.')은 방법 이름이라 영어 그대로가 맞다(흠으로 보면 '남은 문단 번역' 때마다 다시 번역)
    m = RUNIN_HEAD_RE.match(src)
    if m and len(m.group(2).split()) >= 3 and m.group(2) in ko_plain and _EN_FUNC & set(m.group(2).lower().split()):
        return True
    # 한글 낱말이 영문자로 끊김: '높Know하기', '틸de'(틸드). 대문자 약어 앞('형TPA')은 보지 않는다
    return bool(re.search(r"[가-힣][A-Za-z]{2,}[가-힣]|[가-힣][a-z]{2,}(?![A-Za-z])", re.sub(r"<m>.*?</m>|<[^>]+>", " ", ko, flags=re.S)))
