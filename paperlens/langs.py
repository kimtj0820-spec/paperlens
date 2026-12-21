"""AI 출력 언어(번역·요약·질문 답·용어). 화면 언어는 i18n.py, 언어 목록은 config.LANGS.

- output_lang(settings): 이번 AI 작업의 언어. settings['_lang'](한 번만 다른 언어로) → outputLanguage → 'auto'면 화면 언어.
- source_lang(structure): 논문 원문의 언어(글자 비율로). 출력 언어와 같으면 번역 기능을 숨긴다(translatable).
- SUMMARY_HEADINGS: 요약의 ## 제목(prompts의 SUMMARY_SYSTEM과 같게). 내보내기·키워드는 어느 언어의 요약이든 ko 이름으로 읽는다.
"""

from __future__ import annotations

import re

from . import config

# 지시문 안에서 부르는 언어 이름(영어로)
NAMES = {"ko": "Korean", "en": "English"}

# 요약 ## 제목: 차례대로 같은 항목(ko가 기준 이름)
SUMMARY_HEADINGS = {
    "ko": ["한 줄 요약", "연구 질문", "기존 연구의 한계", "핵심 아이디어", "방법론", "주요 결과", "한계점", "핵심 용어"],
    "en": ["One-line summary", "Research question", "Limitations of prior work", "Key idea", "Method", "Main results", "Limitations", "Key terms"],
}
# 요약의 ### 작은 제목·표지값, 질문 답의 ### 제목
MARKERS = {
    "ko": {"author_limits": "저자가 밝힌 한계", "ai_obs": "AI 관찰 (논문 외 판단)", "not_found": "논문에서 확인할 수 없음", "none": "없음",
           "background": "배경지식 (논문 외)", "in_paper": "논문에서는"},
    "en": {"author_limits": "Limitations stated by the authors", "ai_obs": "AI observations (beyond the paper)", "not_found": "Not stated in the paper",
           "none": "None", "background": "Background (beyond the paper)", "in_paper": "In the paper"},
}

# 어느 언어의 요약 제목이든 → ko 이름
HEADING_KEY = {h: ko for hs in SUMMARY_HEADINGS.values() for h, ko in zip(hs, SUMMARY_HEADINGS["ko"])}
TERMS_HEADINGS = {hs[-1] for hs in SUMMARY_HEADINGS.values()}


def output_lang(settings: dict | None) -> str:
    s = settings or {}
    lang = s.get("_lang") or s.get("outputLanguage") or "auto"
    if lang == "auto":
        lang = s.get("uiLanguage") or "ko"
    return lang if lang in config.LANGS else "ko"


_HANGUL = re.compile(r"[가-힣]")
_KANA = re.compile(r"[぀-ヿ]")
_HAN = re.compile(r"[一-鿿]")
_LATIN = re.compile(r"[A-Za-z]")


def source_lang(structure: dict | None) -> str:
    """원문 언어: 번역할 문단 글자 가운데 한글이 30% 넘으면 ko, 가나가 있으면 ja, 한자가 많으면 zh, 그 밖은 en.
    shortcut: 글자 비율로만 본다(언어 판별 라이브러리 없음). 라틴 문자 언어는 모두 en으로 친다"""
    text = " ".join(re.sub(r"<m>.*?</m>|<[^>]+>", " ", s.get("text") or "") for s in (structure or {}).get("segments", []) if s.get("translatable"))[:200_000]
    ko, kana, han, lat = (len(r.findall(text)) for r in (_HANGUL, _KANA, _HAN, _LATIN))
    total = ko + kana + han + lat
    if not total:
        return "en"
    if ko / total > 0.3:
        return "ko"
    if kana / total > 0.05:
        return "ja"
    if han / total > 0.3:
        return "zh"
    return "en"
