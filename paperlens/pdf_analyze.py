"""PDF 구조 분석.

PyMuPDF Layout(문서 레이아웃 인식 모델)으로 영역 종류와 읽기 순서를 얻고,
텍스트는 직접 추출해 다음을 처리한다.

- 다단 편집의 읽기 순서, 단/페이지를 넘어가는 문단 이어 붙이기
- 제목·소제목·문단·목록·캡션·각주·수식·표·그림·머리말/꼬리말·참고문헌 구분
- 인라인 수식(<m>), 위/아래 첨자(<sup>/<sub>) 보존
- 스캔 페이지, 깨진 글꼴(텍스트 추출 불가) 감지

결과는 JSON으로 저장되어 화면(대조 보기)과 AI 작업에서 함께 쓰인다.
"""

from __future__ import annotations

import collections
import difflib
import logging
import os
import re
import statistics
import time
import dataclasses
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Optional

import pymupdf

from .migrate import RUNIN_HEAD_RE  # 문단 첫머리 절 제목(번역 흠 검사와 같이 씀)

log = logging.getLogger("paperlens.pdf")

ANALYSIS_VERSION = 45  # 45: 문장 괄호(짝 전에 낱말이 오는 여는 괄호)·숫자 뒤 쉼표·"):"는 수식을 가르고, 여러 번호 인용·수식 글꼴 없는 무리는 수식에서 뺀다. 44: 닫는 괄호가 붙은 본문 쉼표·마침표('),')도 수식을 가른다. 43: 세로 글 문단(세로 캡션)은 번역하지 않음. 42: 눕혀 찍은 표·그림의 세로 캡션은 옆에 표·그림이 있으면 캡션(여백 아님), 'Table 3.2 (Continued)'는 같은 번호 캡션으로 세지 않음. 41: 선 그림 기호(□)는 수식, 그 줄에서 수식에 붙은 기울인 한 글자 변수·'/'도 수식, 납작한 '='도 선 그림 기호. 40: 그림과 번호 캡션 사이의 번호 없는 '캡션'은 그림 속 설명 글, 'Plate 2 space-averaged …'처럼 이름표 번호 뒤 소문자 낱말은 캡션 아님, 그림 없이 붙어 쌓인 같은 이름표 캡션('Plate 1: …', 'Plate 2: …')은 목록. 39: 사용자 영역 문자(괄호 조각은 표준 글자로, 나머지는 □), 본문·캡션까지 덮은 그림 영역 줄이기·그림 속 이름표 합치기·묻힌 표/식/둘째 그림 떼기, 캡션 아래 그림(SAE), 쌍점 번호 제목. 38: 선 그림 수식 기호(□)·수식/그림 영역 넓히기·캡션 위 그림 만들기·코드 상자·U+0007 빼기(교재 점검)
# 겹쳐 보기용 정보(블록 글자 크기 lay, 글 속 수식 위치 mb)의 판. 예전 분석 결과에는 이것만 보충할 수 있다.
LAYOUT_VERSION = 6

# 텍스트 추출 플래그: 공백 보존, 합자(ﬁ 등) 풀기, 페이지 밖 텍스트 제외
EXTRACT_FLAGS = (
    pymupdf.TEXT_PRESERVE_WHITESPACE
    | pymupdf.TEXT_MEDIABOX_CLIP
    | pymupdf.TEXT_COLLECT_STYLES
)

FONT_SUPERSCRIPT = 1
FONT_ITALIC = 2
FONT_MONO = 8
FONT_BOLD = 16

MATH_FONT_RE = re.compile(
    r"(CMMI|CMSY|CMEX|CMBSY|MSBM|MSAM|EUSM|EUFM|EUEX|EURM|EURB|RSFS|STIX|LMMATH|"
    r"CAMBRIAMATH|CAMBRIA-MATH|MATHEMATICALPI|LUCIDABRIGHTMATH|LUCIDANEWMATH|MTEXTRA|"
    r"MT-EXTRA|MTSY|MTMI|TXSY|TXEX|TXMI|PXSY|PXEX|PXMI|NTXMI|NTXSY|NEWTXMI|ZXLR|ESINT|"
    r"WASY|ASANAMATH|XITSMATH|LATINMODERNMATH|STIXTWOMATH|SYMBOL|EUSB|BBOLD|DSROM|MATHEMATICA|ENGLISHSCRIPT|MATHSCRIPT|CALLIGRAPH|MACMILLANMATH)",
    re.I,
)
DOUBLE_STRUCK_FONT_RE = re.compile(r"(MSBM|BBOLD|DSROM|MATHEMATICA7)", re.I)
FRAKTUR_FONT_RE = re.compile(r"(EUFM|EUFB)", re.I)
SCRIPT_FONT_RE = re.compile(r"(EUSM|EUSB|RSFS|CMSY|CMBSY)", re.I)

MATH_CHARS = set(
    "∑∏∐∫∬∭∮∂∇∞≤≥≦≧≪≫≠≈≡≢∼≃≅≍∝±∓×÷⋅∘∗⋆√∛∈∉∋∌⊂⊃⊆⊇⊊⊋∪∩⋃⋂∧∨¬∀∃∄∅→←↔⇒⇐⇔↦↪⟶⟹⊕⊖⊗⊙⊥∥∠′″‖"
    "⌊⌋⌈⌉⟨⟩ℝℕℤℚℂℙ𝔼ℓ∆ΔΣΠΩΓΘΛΞΦΨ∖ℏ⊤⊢⊨≺≻⪯⪰∣∤⊎⊓⊔⊑⊒"
    "αβγδεϵζηθϑικλμνξπϖρϱσςτυφϕχψω"
    "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭‖‾χ"
)
MATH_JOIN_RE = re.compile(r"^[\s0-9()\[\]{}=+\-−–,.;:/|<>!'′*^_~]+$")
BULLETS = set("•●○◦▪▫■□◆◇►▶‣⁃∙·–—-*")

DS_UPPER = "𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ"
FRAK_UPPER = "𝔄𝔅ℭ𝔇𝔈𝔉𝔊ℌℑ𝔍𝔎𝔏𝔐𝔑𝔒𝔓𝔔ℜ𝔖𝔗𝔘𝔙𝔚𝔛𝔜ℨ"
FRAK_LOWER = "𝔞𝔟𝔠𝔡𝔢𝔣𝔤𝔥𝔦𝔧𝔨𝔩𝔪𝔫𝔬𝔭𝔮𝔯𝔰𝔱𝔲𝔳𝔴𝔵𝔶𝔷"
SCRIPT_UPPER = "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵"

REFERENCES_RE = re.compile(
    r"^\s*((\d+|[IVX]+)\.?\s+)?(references|bibliography|literature cited|works cited|reference list|참고\s*문헌)\s*$",
    re.I,
)
ABSTRACT_RE = re.compile(r"^\s*(abstract|summary|요\s*약|초\s*록)\b", re.I)
CAPTION_RE = re.compile(
    # 'Fig. 3', 'Table II', 부록의 'Fig. B.30', 'Table A1' 형식까지
    r"^\s*(fig\.?|figure|table|tab\.|algorithm|listing|scheme|chart|plate|그림|표|알고리즘)\s*(?:[A-Z]\.?\s?)?[0-9IVXivx]+[.:\-—–]?",
    re.I,
)
# 캡션이 아니라 본문 문장: 'Figure 11 presents …', 'Fig. 2a shows …'(번호 뒤에 문장부호 없이 소문자 낱말), 'Fig. 9는 …'(번호에 붙은 조사),
# 'Figs. 9 and 10 present …'(그림 여럿)
CAPTION_SENTENCE_RE = re.compile(
    r"^\s*(?:(?i:figs\.?|figures|tables)\s*\d"
    r"|(?i:fig\.?|figure|table|tab\.|algorithm|listing|scheme|chart|plate|그림|표)\s*(?:[A-Z]\.?\s?)?[0-9IVXivx]+(?:\.\d+)*(?:[a-z]|\s?\([a-z]\))?(?:\s+[a-z]{2,}\b|[가-힣]))"
)
# 학술지 머리글(마스트헤드): 'Contents lists available at ScienceDirect', 'journal homepage: ...'
MASTHEAD_RE = re.compile(r"(contents lists available at|journal homepage|sciencedirect|www\.elsevier\.com)", re.I)
# 글자 사이를 띄운 머리글: 'A R T I C L E I N F O', 'A B S T R A C T'
LETTERSPACED_RE = re.compile(r"^(?:[A-Za-z] ){3,}[A-Za-z]$")
LETTERSPACED_WORDS = {
    "articleinfo": "Article info",
    "abstract": "Abstract",
    "keywords": "Keywords",
    "highlights": "Highlights",
    "articlehistory": "Article history",
    "introduction": "Introduction",
    "references": "References",
    "acknowledgments": "Acknowledgments",
    "acknowledgements": "Acknowledgements",
    "graphicalabstract": "Graphical abstract",
}
KEYWORDS_RE = re.compile(r"^\s*(keywords?|key\s+words|index\s+terms)\s*[:.—–-]?\s*$", re.I)
# 1~2쪽의 키워드 목록('Keywords: a; b; c', 'Index Terms—…'): 번역하지 않고 원문 그대로 둔다(keywords)
KEYWORDS_LEAD_RE = re.compile(r"^\s*(author\s+)?(keywords?|key\s+words|index\s+terms)\s*[:.—–-]", re.I)
# 편집 정보('Communicated by H. Ouyang', 'Handling Editor: …', 'Article history: Received …', SAE 'Citation: …'): 출판 정보(meta)
EDITORIAL_RE = re.compile(
    r"^\s*[*†‡§¶]*\s*\[?(communicated by|handled by|handling editor|edited by|recommended by|associate editor|editor\s*:|article history\b|pages?\s*:\s*\d|pacs\b|peer-review under|citation\s*:)", re.I
)
# 접수·수정·게재 이력('Received 21 March 2014; Revised …; Accepted …', 소속 뒤 괄호 안에 든 것도): 출판 정보(meta)
HISTORY_RE = re.compile(r"\b(received|submitted)\b[^.;]{0,40}(19|20)\d\d.{0,160}\b(accepted|revised|published)\b", re.I)
# 이력 한 줄만 따로 뽑힌 것('Accepted: 12 Mar 2026': 옆의 'Received … Revised …'와 다른 상자로 잡혀 이것만 번역되던 것)
HISTORY_ONE_RE = re.compile(r"^\s*(received|revised|accepted|published( online)?)\s*:?\s*\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+(19|20)\d\d\s*$", re.I)
# 1~2쪽 글 상자 끝의 저작권·DOI 줄('© 2025 Acoustical Society of America. https://doi.org/…', ©가 □로 뽑힌 '□ 2010 Elsevier Ltd.'), 맨 앞의 'Pages: 84–98'
COPYRIGHT_LINE_RE = re.compile(r"^\s*(©|ⓒ|\(c\)|c⃝|copyright\b|C\s*V?\s+(19|20)\d\d\b|□\s*(19|20)\d\d\b|\(received\b|\[editor\b|pages?\s*:\s*\d)|doi\.org/", re.I)
# 초록·본문 문단 끝에 같은 줄로 이어 붙은 저작권(·DOI): '… examples. Copyright © 2015 John Wiley & Sons, Ltd.', '… DOI: 10.1061/…. © 2014 ASCE.'
PUB_TAIL_RE = re.compile(r"(?<=[.!?])\s+(?:DOI:\s*\S+\s+)?(?:copyright\s*(?:©|□)?|©|□)\s*(?:19|20)\d\d\b.{0,100}$", re.I | re.S)
# 'Article info' 머리글('A R T I C L E I N F O' 포함): 아래 내용(편집 정보·키워드)을 번역하지 않으므로 머리글도 원문 그대로 둔다
ARTICLE_INFO_PREFIX_RE = re.compile(r"^\s*a\s*r\s*t\s*i\s*c\s*l\s*e\s*i\s*n\s*f\s*o(?:\s*r\s*m\s*a\s*t\s*i\s*o\s*n)?\b\s*:?", re.I)
EQNUM_END_RE = re.compile(r"\(\s*[A-Z]?\.?\d+(?:\.\d+)?[a-z]?\s*\)\s*$")
# 식 번호만 있는 행('(2.13)')
_EQNUM_ONLY_RE = re.compile(r"^\s*\(\s*(?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?\s*\)\s*$")
HEADING_NUM_RE = re.compile(
    r"^\s*((\d+(\.\d+){0,4}\.?)|([IVX]{1,6}\.)|([A-Z]\.)|([A-Z](\.\d+)+\.?)|(§\s*\d+(\.\d+)*))\s+\S"
)
FRONT_STOP_RE = re.compile(r"^\s*(highlights|keywords|key words|a r t i c l e\s+i n f o|article info|introduction|1\.?\s+introduction)\b", re.I)
AFFIL_RE = re.compile(r"(department|university|institute|school of|laboratory|college|faculty|corresponding author|e-?mail|received|accepted|available online|대학교|연구소)", re.I)
FOOTNOTE_HINT_RE = re.compile(r"(corresponding author|e-?mail|doi\.org|https?://|©|\(c\)|all rights reserved|copyright|equal contribution)", re.I)
# 첫 쪽 아래쪽 등의 출판·행정 정보(교신 저자, 이메일, DOI·링크, 접수·게재일, 저작권·사용 허가, 연구비 지원, 주소) —
# 번역하지 않고 원문 그대로 둔다
FORMAL_NOTE_RE = re.compile(
    r"corresponding author|\be-?mail\b|[\w.+-]+@[\w-]+(\.[\w-]+)+|"
    r"doi\.org|\bdoi\s*:|https?://|\bwww\.|"
    r"\b(received|accepted|revised|available online|published online|article history|manuscript received)\b|"
    r"©|\(c\)\s*(19|20)\d\d|c⃝|\bcopyright\b|all rights reserved|creative commons|open access article|"
    r"\blicen[cs]ed? under\b|permission to make digital|\bissn\b|\bisbn\b|\$\s?\d+\.\d\d|"
    r"\bsupported (in part )?by\b|\bfunded by\b|\bgrant (no|number)|\bunder contract\b|"
    r"\bcontributed by\b|statements and opinions|"
    r"\b(department|university|institute|laborator(y|ies)|school of|faculty of|college of)\b|"
    r"\b\d{2,5}\s+[A-Z][a-z]+\s+(ave|avenue|st|street|rd|road|blvd|boulevard|drive|lane|way)\b",
    re.I,
)
BACK_HEAD_RE = re.compile(r"^\s*(data availability( statement)?|acknowledge?ments?|funding|contact information|definitions(/abbreviations)?|declaration of competing interest|conflicts? of interest|credit authorship contribution statement|author contributions)\s*$", re.I)
APPENDIX_RE = re.compile(r"^\s*(appendix|appendices|supplementary|부록)\b", re.I)
# 참고문헌 항목: '[3] Liu X, …', '[4] Van der Seijs MV, …', '[1] A. Peiffer, …'(번호 뒤 이름 낱말 몇 개와 대문자 머리글자). 본문의 '[12] Smith et al.'은 아니다
REF_ENTRY_RE = re.compile(r"(?:^|\s)\[\d{1,3}\]\s+(?:[A-Za-z][\w'’\-]*\s+){0,3}[A-Z]{1,3}[,.]")
FOOTNOTE_START_RE = re.compile(r"^\s*(<sup>[^<]{1,6}</sup>|[0-9]{1,2}\s|[*†‡§¶#]+)")
PAGE_NUM_RE = re.compile(r"^\s*(page\s*)?[0-9ivxlcdm]{1,6}(\s*(of|/)\s*[0-9]+)?\s*$", re.I)
# 표·그림이 다음 쪽으로 이어진다는 안내문
CONTINUED_RE = re.compile(r"^\(?\s*continued(\s+on\s+(the\s+)?(next|following)\s+page)?\s*\)?\.?$", re.I)
# 알고리즘 상자의 줄 번호('1: Input …', '2: for …')
ALGO_STEP_RE = re.compile(r"^\s*(\d{1,2}):")
TERMINAL_RE = re.compile(r"[.!?。:;]['\")\]’”]*\s*$")

# 영역 종류
TRANSLATABLE_KINDS = {"title", "heading", "text", "list", "caption", "footnote", "abstract"}
FLOW_KINDS = {"text", "list", "abstract"}
HIDDEN_KINDS = {"header", "footer", "margin"}


def is_korean(plain: str) -> bool:
    """이미 한국어인 글(한글이 글자의 30% 이상): 번역하지 않고 원문 그대로 보여 준다"""
    ko = len(re.findall(r"[가-힣]", plain))
    return ko > 0 and ko >= 0.3 * (ko + sum(ch.isascii() and ch.isalpha() for ch in plain))


@dataclass
class Span:
    text: str
    font: str
    size: float
    flags: int
    bbox: tuple
    origin: tuple
    chars: tuple = ()  # 공백이 아닌 글자들의 (x0, x1) — 첨자 줄 붙이기에서 가로 겹침 판단용
    color: int = 0  # 글자 색(sRGB 정수) — 겹쳐 보기에서 번역 글자 색으로 쓴다
    cxs: tuple = ()  # 단어로 나눈 조각의 글자 x 위치(수식 위치 찾기에만 쓴다. chars와 달리 줄 배치 판단에 쓰지 않는다)


@dataclass
class Line:
    bbox: tuple
    spans: list
    dir: tuple = (1.0, 0.0)


@dataclass
class Box:
    page: int  # 1-based
    bbox: tuple
    cls: str  # PyMuPDF Layout 분류
    lines: list = field(default_factory=list)
    kind: str = "text"
    level: int = 0
    text: str = ""
    order: int = 0
    table_md: str = ""
    raw: list = field(default_factory=list)  # 행으로 묶기 전의 줄(영역을 다시 나눌 때 쓴다)
    score: Optional[float] = None  # 내 모델 길: 모델이 이 상자에 준 점수(글 규칙·뒤 단계가 만든 상자는 None). 옛 길은 늘 None


class AnalysisCancelled(Exception):
    pass


# 글자 번호를 제 나름대로 매긴 수식 글꼴(글자 정보가 맞지 않음): Elsevier 'Advent'(AdvMacMthSyN 등)는 '='가 '¼', '('가 'ð'처럼,
# Wiley 등의 MathTime 2(MT2SYT 등)는 '='가 'D', '('가 '.'처럼 뽑힌다. 문맥으로 뜻이 확실한 글자만 바꾼다(모르는 글자는 그대로).
# MT2SYT의 N·R·O·Q는 뒤 글자에 얹는 악센트(¯ ¨ ˆ ˜)라 fix_text가 글자와 합친다(¯u → ū).
# 이런 글꼴에서 글자 정보가 아예 없는 기호(−, λ 등)는 PyMuPDF가 U+FFFD로 주므로 □가 되어 원문 그림으로 보인다.
# Mathematical Pi 1: 그리스 문자가 알파벳 순서대로 영문자 자리에 있다(a=α … x=ω, 대문자도 같음). 본문에 'x는 진동수', 'r는 응력'처럼 뽑히던 것
_PI1_GREEK = dict(zip("abcdefghijklmnopqrstuvwx", "αβγδεζηθικλμνξοπρστυφχψω"))
_PI1_GREEK.update(zip("CDHKNPRTUWX", "ΓΔΘΛΞΠΣΥΦΨΩ"))
_PI1_GREEK.update({"/": "ϕ", ".": "ϱ"})

# STIX 수식 글꼴의 필기체 대문자는 사용자 영역(U+E22D부터 A–Z)에 들어 있다. 그대로 두면 번역 때 AI가 빼먹는다('ℒ∞-norm' → '∞-norm')
_STIX_SCRIPT = {chr(0xE22D + i): c for i, c in enumerate("𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵")}
# 대문자 자리에 필기체·겹선체 글자가 든 글꼴(txfonts의 txsy·txbsy, 필기체·겹선체 글꼴): 글자 정보가 보통 대문자로 나온다
_SCRIPT_UPPER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵"))
_DOUBLE_UPPER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ"))
# AIP(JASA)의 Mathematical Pi·Universal 글꼴은 기호를 글자 정보 없는 제어 문자로 넣고, 글꼴의 인코딩 표(/Differences)에 'H9275' 같은
# 글리프 이름을 둔다. 번호는 글꼴(부분 글꼴)마다 달라(6505의 MathematicalPi-One에서 1은 π, 2는 ω) 이름으로 읽는다(_named_glyphs)
AIP_GLYPHS = {
    "H9251": "α", "H9253": "γ", "H9254": "δ", "H9256": "ζ", "H9257": "η", "H9258": "θ", "H9261": "λ", "H9263": "ν", "H9266": "π",
    "H9267": "ρ", "H9268": "σ", "H9270": "τ", "H9274": "ψ", "H9275": "ω", "H9278": "ϕ", "H9280": "ϵ",
    "H9003": "Γ", "H9021": "Φ", "H9023": "Ψ", "H9024": "Ω",
    "H11003": "×", "H11021": "<", "H11349": "≤", "H11350": "≥", "H11509": "∂", "H11032": "′", "H33371": "∪", "H21739": "↦",
    "H20849": "(", "H20850": ")", "H20851": "[", "H20852": "]", "H20853": "{", "H20854": "}", "H20873": "(", "H20874": ")",
    "H20875": "[", "H20876": "]", "H20877": "{", "H20878": "}", "H20841": "|", "H20648": "‖", "H20858": "∑", "H20881": "√", "H20885": "∫",
    "H6018": "\u0332",  # 행렬 이름 밑줄(M̲)
    # 표준(Adobe) 글리프 이름(Elsevier RMTMI 등: /Differences [2 /Omega1 /Gamma1 /partialdiff …]). 제어 문자 자리에만 쓴다
    "Gamma": "Γ", "Gamma1": "Γ",
    "Delta": "Δ", "Delta1": "Δ",
    "Theta": "Θ", "Theta1": "Θ",
    "Lambda": "Λ", "Lambda1": "Λ",
    "Xi": "Ξ", "Xi1": "Ξ",
    "Pi": "Π", "Pi1": "Π",
    "Sigma": "Σ", "Sigma1": "Σ",
    "Phi": "Φ", "Phi1": "Φ",
    "Psi": "Ψ", "Psi1": "Ψ",
    "Omega": "Ω", "Omega1": "Ω",
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "phi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    "partialdiff": "∂",
    "nabla": "∇",
    "infinity": "∞",
    # AFII 번호 이름(Wiley의 MathPackTen·MathPackThirteen: /Differences [2 /afii9838 /afii9825 …]). 원문 그림으로 확인한 것만
    "afii9825": "α", "afii9826": "β", "afii9828": "γ", "afii9829": "δ", "afii9835": "θ", "afii9838": "λ", "afii9839": "μ",
    "afii9840": "ν", "afii9841": "ξ", "afii9843": "π", "afii9845": "ρ", "afii9846": "σ", "afii9852": "ψ", "afii9853": "ω",
    "afii9796": "Γ", "afii9803": "Θ", "afii9806": "Λ", "afii9809": "Ξ", "afii9818": "Φ",
    # TeX 확장 글꼴 이름(MTEX): 글 속의 적분·합 기호
    "integraltext": "∫", "integraldisplay": "∫", "summationtext": "∑",
    "tildewide": "˜",  # 뒤 글자에 얹히는 넓은 물결(g̃): fix_text가 글자와 합친다. □로 두면 물결 그림이 g까지 물어 'g̃g'로 보였다
}
FONT_CHAR_MAPS = {
    "STIXMathCalligraphy-Regu": _STIX_SCRIPT,  # (PDF에 글꼴 이름이 잘려 들어 있다)
    "STIXMathCalligraphy-Regular": _STIX_SCRIPT,
    "txsy": _SCRIPT_UPPER,
    "txbsy": _SCRIPT_UPPER,
    "EnglishScriptEF-DemiBold": _SCRIPT_UPPER,
    "EnglishScriptEF-Regular": _SCRIPT_UPPER,
    "TimesMath-LatinOpenFace": _DOUBLE_UPPER,
    "TimesMath-LightScript": _SCRIPT_UPPER,
    # MathType 'MT Extra'의 사용자 영역 물결표(K̃, 넓은 G̃): 결합 물결표로 바꿔 옆 글자에 붙인다(빠져서 K̃가 K로 보이던 것)
    # 사용자 영역의 윗점(시간 미분 ẇ의 점, U+F026): 결합 윗점으로(빈 수식 조각이 되어 점이 사라지던 것: Wiley 교재)
    "MT-Extra": {"": "̃", "": "̃", "": "̃", "": "̇"},
    "EuclidMathOne": {"": "𝒩"},
    "MathPackEleven": _PI1_GREEK,  # Wiley(IJNME): Mathematical Pi 1과 같은 배열(굵은 그리스 문자, N=Ξ·U=Φ·c=γ·g=η)
    "AdvPSMP10": _PI1_GREEK,
    "AdvPSMP11": _PI1_GREEK,
    "AdvPSMP12": _PI1_GREEK,
    "AdvPSMP13": _PI1_GREEK,
    "AdvPSMP4": {"P": "≥"},
    "AdvPSMPi5": {"–": "≠"},
    "AdvPSMPE2": {"#": "→"},
    "AdvPSMMM-OL": {"N": "ℕ", "R": "ℝ"},
    "AdvPi2": {"K": "κ", "w": "χ", "s": "σ", "m": "μ", "O": "Ω", "o": "ω", "a": "α", "p": "π", "Z": "η"},
    "AdvEls-ent3": {"r": "©"},
    "AdvEls-ent2": {"/": "⟨", "S": "⟩"},
    "AdvEls-Ent1": {"-": "→"},
    "AdvPSSym": {'"': "∀"},
    # ASCE·AIP 학술지의 번호 이름 글꼴(연산자가 숫자로, 그리스 문자가 영문자로 뽑힘: '= 0'이 '5 0', ω가 v)
    "AdvPS586B": {"1": "+", "2": "−", "3": "×", "5": "=", ".": ">", "‘": "∞", "D": "Δ"},
    "AdvP80675": {"6": "±", "7": "∓"},
    "AdvPS3D56D5": {"j": "ξ", "d": "δ", "v": "ω", "p": "π", "$": "≥"},
    "AdvPS7DA6": {"C": "Ψ", "F": "Φ"},
    "AdvPS7DED": {"F": "Φ"},
    "AdvPS3FDD77": {"/": "…"},
    "AdvTTab7e17fd": {"Ä": "⊗"},
    "AdvMacMthSyN": {"ð": "(", "Þ": ")", "¼": "=", "þ": "+", "½": "[", "f": "{", "g": "}", "j": "|", "p": "√", "1": "∞", ":": "¬"},
    "AdvMacMthIt": {";": ",", ":": ".", "=": "/"},
    "MacmillanMath": {";": ",", ":": ".", "!": "ω"},  # TeX cmmi 배열(원문 그림으로 확인: 's = 1, . . . , N'이 '1; : : : ;'로)
    # 같은 Mathematical Pi 글꼴이 번호 이름으로 든 엘스비어 PDF(식 번호가 'ð19Þ'로 뽑혀 식으로 못 알아보던 것)
    "AdvP4C4E74": {
        "ð": "(", "Þ": ")", "¼": "=", "þ": "+", "½": "[", "f": "{", "g": "}", "h": "⟨", "i": "⟩", "j": "|", "p": "√", "1": "∞",
        "2": "∈", "8": "∀", "!": "→", "\\": "∩", "[": "∪", "/": "∝", "r": "∇",
        # 이 글꼴의 대문자는 필기체다(확률 공간 (Ω, ℱ, 𝒫)의 ℱ, 불확실한 매개변수 𝒫가 본문 글자 F, P로 뽑히던 것)
        **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵")),
    },
    # 큰 괄호·합·근호 글꼴(TeX의 cmex와 같은 자리). 괄호 조각이 숫자로 뽑혀('6666664') 식의 글에 숫자가 섞이고, 문장 속 집합의
    # 중괄호는 글자 정보 없는 □가 됐다. 원문 그림으로 확인한 자리만 넣는다
    "AdvP4C4E46": {
        '"': "[", "#": "]", ")": "}", "0": "⎛", "1": "⎞", "2": "⎡", "3": "⎤", "4": "⎣", "5": "⎦", "6": "⎢", "7": "⎥", "8": "⎧", "9": "⎫",
        ":": "⎩", ";": "⎭", "<": "⎨", "=": "⎬", ">": "⎪", "@": "⎝", "A": "⎠", "B": "⎜", "C": "⎟", "P": "∑", "X": "∑", "Z": "∫",
        "h": "[", "i": "]", "n": "{", "o": "}", "p": "√", "u": "√", "v": "√",
    },
    "AdvP4C4E51": {";": ",", ":": ".", "=": "/", "@": "∂", "~": "\u20d7"},  # TeX cmmi 배열: '~'는 벡터 화살표(x⃗)
    # (글자 정보 없는 제어 코드 1~4는 글자 모양으로 확인한 악센트: 1 억음(Lo`eve → Loève), 2·4 윗줄(¯y → ȳ, ¯A → Ā), 3 양음(Poincar´e → Poincaré))
    "AdvP4C4E59": {"^": "ˆ", "~": "˜", "€": "¨", "_": "˙", "\x01": "`", "\x02": "¯", "\x03": "´", "\x04": "¯"},
    "AdvEls-ent4": {"r": "≤", "o": "<", "p": "≤"},
    "AdvEls-ent5": {"Z": "≥", "1": "°", "y": "…"},
    "AdvEls-ent6": {"A": "∈"},
    "AdvPi1": {"4": ">", "G": "Γ", "p": "π"},
    "MT2SYT": {"D": "=", "C": "+", "N": "¯", "R": "¨", "O": "ˆ", "Q": "˜", "2": "∈"},
    "MT2MIT": {".": "(", "/": ")", ";": ",", ":": ".", "=": "/", "!": "ω", "Œ": "["},
    "MT2MIS": {".": "(", "/": ")"},
    "MT2MIF": {".": "(", "/": ")"},
    "MT2BMIT": {"ˆ": "Φ", "ƒ": "Λ"},
}
# TeX 글꼴을 다시 번호 매긴 부분 글꼴(Elsevier 2003 Macmillan…)은 /Differences의 글리프 이름에 원래 TeX 자리 번호를 제어 문자 이름
# ('/FF' = 12)으로 둔다. 글자 정보가 없어 □로 뽑히던 것을 그 자리로 읽는다(_tex_glyphs)
_TEX_CTRL = {n: i for i, n in enumerate("NUL SOH STX ETX EOT ENQ ACK BEL BS HT LF VT FF CR SO SI DLE DC1 DC2 DC3 DC4 NAK SYN ETB CAN EM SUB ESC FS GS RS US".split())}
_TEX_CTRL["DEL"] = 127
_TEX_LIGS = {11: "ff", 12: "fi", 13: "fl", 14: "ffi", 15: "ffl"}  # OT1 이음 글자: 수식 글꼴이 아니면 글꼴을 가리지 않고, 낱말 안에서만
_OT1 = {**dict(enumerate("ΓΔΘΛΞΠΣΥΦΨΩ")), **_TEX_LIGS, **dict(zip(range(16, 32), "ıȷ`´ˇ˘¯˚¸ßæœøÆŒØ")), 127: "¨"}
_OML = dict(enumerate("ΓΔΘΛΞΠΣΥΦΨΩαβγδϵζηθικλμνξπρστυϕχ"))
TEX_FONTS = {"MacmillanRoman": _OT1, "MacmillanItal": _OT1, "Mcmbx": _OT1, "MacmillanMath": _OML, "MacmillanMathBItal": _OML}  # 그리스 글자·악센트는 확인한 글꼴만


# Adobe 글리프 목록의 사용자 영역 괄호 조각(Symbol·CMEX10의 큰 괄호 위·가운데·아래): 표준 괄호 조각 글자로
_ADOBE_PUA = dict(zip((chr(c) for c in range(0xF8EB, 0xF8FF)), "⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪⎮⎞⎟⎠⎤⎥⎦⎫⎬⎭"))


def _map_font_chars(text: str, font: str) -> str:
    """글꼴 탓에 잘못 뽑힌 글자를 바로잡는다. 어느 글꼴이든 제어 문자는 글자 정보가 없는 기호(□)로 본다
    (분석기가 \\x00·\\x01을 표시로 쓰므로 원문에 남기면 안 된다). 글자 수는 그대로다(글자 위치와 짝이 맞아야 함)."""
    table = FONT_CHAR_MAPS.get(_strip_subset(font), {})
    return "".join(table.get(c) or _ADOBE_PUA.get(c) or ("□" if c < " " and c not in "\t\n\r" else c) for c in text)


def _pua_box(text: str) -> str:
    """글꼴 표로 못 바꾼 사용자 영역 문자(MT Extra U+F03D, 아이콘 글꼴 등)는 글자 정보가 없는 기호(□)로: 번역 때 AI가 빼서 빈 수식
    조각이 되던 것(□는 원문 그림으로 보이고, 번역에서 빠지면 흠으로 잡힌다). 이중선 글꼴의 U+F041~F05A는 _map_math_letters가 먼저 바꾼다"""
    return "".join("□" if 0xE000 <= ord(c) <= 0xF8FF else c for c in text)


def _strip_subset(font: str) -> str:
    if "+" in font and len(font.split("+", 1)[0]) == 6:
        return font.split("+", 1)[1]
    return font


def _is_math_font(font: str) -> bool:
    return bool(MATH_FONT_RE.search(_strip_subset(font)))


def _map_math_letters(text: str, font: str) -> str:
    f = _strip_subset(font)
    if DOUBLE_STRUCK_FONT_RE.search(f):
        # 기호 글꼴의 사용자 영역 코드(U+F041~F05A)는 같은 자리의 알파벳으로 본다(ℝ = U+F052)
        text = "".join(chr(ord(c) - 0xF000) if 0xF041 <= ord(c) <= 0xF05A else c for c in text)
        return "".join(DS_UPPER[ord(c) - 65] if "A" <= c <= "Z" else c for c in text)
    if FRAKTUR_FONT_RE.search(f):
        out = []
        for c in text:
            if "A" <= c <= "Z":
                out.append(FRAK_UPPER[ord(c) - 65])
            elif "a" <= c <= "z":
                out.append(FRAK_LOWER[ord(c) - 97])
            else:
                out.append(c)
        return "".join(out)
    if SCRIPT_FONT_RE.search(f):
        return "".join(SCRIPT_UPPER[ord(c) - 65] if "A" <= c <= "Z" else c for c in text)
    return text


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _area(r) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _inter(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def _union(rects):
    rects = [r for r in rects if r]
    if not rects:
        return None
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


# ---------------------------------------------------------------------------
# 1단계: 페이지별 레이아웃 + 원시 텍스트
# ---------------------------------------------------------------------------


def _layout_boxes(doc: pymupdf.Document, pno: int):
    """PyMuPDF Layout으로 (bbox, 분류, 표 마크다운) 목록을 읽기 순서대로 얻는다."""
    from pymupdf4llm.helpers import document_layout as DL  # 무거운 모듈: 필요할 때 로드

    parsed = DL.parse_document(
        doc,
        pages=[pno],
        use_ocr=False,
        force_text=False,
        embed_images=False,
        write_images=False,
        show_progress=False,
    )
    page = parsed.pages[0]
    out = []
    for b in page.boxes:
        md = ""
        if b.boxclass == "table" and b.table:
            md = b.table.get("markdown") or ""
        out.append(((b.x0, b.y0, b.x1, b.y1), b.boxclass, b.header_level or 0, md))
    return out


_COMBINING_ACCENT = {"\u0302": "ˆ", "\u0303": "˜", "\u0304": "¯", "\u0305": "¯", "\u0307": "˙", "\u0308": "¨", "\u030c": "ˇ", "\u0306": "˘"}


def _leading_accents(spans: list) -> list:
    """글자 앞에 따로 적힌 결합 악센트(유니코드 수식 글꼴: 폭 없는 '̂' + 빈칸 + '𝐘')를 뒤 글자 바로 앞의 악센트 글자로 바꾼다.
    그대로 두면 악센트의 자리가 앞 낱말 끝이라, 수식 그림이 앞 낱말의 쉼표·쌍점 끝을 물고(그림 앞의 점) 악센트는 그림에서 빠진다."""
    out = list(spans)
    i = 0
    while i < len(out):
        t = out[i].text.strip()
        k = next((j for j in range(i + 1, len(out)) if out[j].text.strip()), None)
        if len(t) == 1 and t in _COMBINING_ACCENT and k is not None and out[k].text.strip()[:1].isalpha():
            sp, nx = out.pop(i), out[k - 1]
            x0, x1 = nx.chars[0] if nx.chars else (nx.bbox[0], nx.bbox[0] + 0.5 * nx.size)
            bb = (x0 - 0.3, sp.bbox[1], x0 + 0.4 * (x1 - x0), sp.bbox[3])
            acc = Span(text=_COMBINING_ACCENT[t], font=sp.font, size=sp.size, flags=sp.flags, bbox=bb, origin=(bb[0], sp.origin[1]), chars=((bb[0], bb[2]),), color=sp.color)
            if nx.text[:1].isspace():
                # 뒤 조각이 빈칸으로 시작하면(' 𝐩') 빈칸은 악센트 앞에 둔다
                out[k - 1 : k] = [
                    Span(text=" ", font=nx.font, size=nx.size, flags=nx.flags, bbox=(sp.bbox[0], nx.bbox[1], bb[0], nx.bbox[3]), origin=nx.origin, color=nx.color),
                    acc,
                    Span(text=nx.text.lstrip(), font=nx.font, size=nx.size, flags=nx.flags, bbox=(x0, nx.bbox[1], nx.bbox[2], nx.bbox[3]), origin=nx.origin, chars=nx.chars, color=nx.color),
                ]
                i = k + 1
            else:
                out.insert(k - 1, acc)
                i = k
        i += 1
    return out


def _drop_fake_spaces(spans: list) -> list:
    """앞뒤 글자 사이에 틈이 없는데 끼어 있는 빈칸 조각을 뺀다. 글자를 뽑을 때 쓰라고 넣어 둔 빈칸(엘스비어의 'dummy-space')이
    좁은 틈마다 들어가 뒤 글자와 겹쳐 있는 PDF가 있다: 숫자 '1000'이 '10 0 0', 인용 '[48,49]'가 '[4 8,4 9]'로 뽑혔다."""
    out: list = []
    for i, sp in enumerate(spans):
        if not sp.text.strip() and out and i + 1 < len(spans):
            prev, nx = out[-1], spans[i + 1]
            if prev.text.strip() and nx.text.strip() and not prev.text[-1:].isspace() and not nx.text[:1].isspace():
                px1 = prev.chars[-1][1] if prev.chars else prev.bbox[2]
                nx0 = nx.chars[0][0] if nx.chars else nx.bbox[0]
                if nx0 - px1 < 0.12 * max(prev.size, nx.size) and nx0 < (sp.bbox[0] + sp.bbox[2]) / 2:
                    continue
        out.append(sp)
    return out


def _trailing_marks(spans: list) -> list:
    """결합 기호만 든 조각을 가로로 더 많이 겹친 옆 글자 뒤에 붙인다: 앞 글자(행렬 이름 밑줄 'M̲'), 뒤 글자(벡터 화살표가 글자보다
    앞에 찍힌 'x⃗'). 따로 두면 그 기호만 수식 그림이 되어 그 그림이 옆 글자까지 물어 글자가 두 번 보이거나('[MM'), '~x'로 남는다"""
    # 조각 끝에 붙어 나온 폭 없는 결합 기호(' ∂/∂⃗' 다음 'n')는 따로 떼어 아래에서 자리로 판단한다
    split: list = []
    for sp in spans:
        t = sp.text.rstrip()
        if len(t) >= 2 and unicodedata.combining(t[-1]) and not unicodedata.combining(t[-2]) and sp.chars and len(sp.chars) == len(sp.text.replace(" ", "")):
            x = sp.chars[-1][0]
            if sp.chars[-1][1] - x < 0.5:
                split.append(dataclasses.replace(sp, text=t[:-1], bbox=(sp.bbox[0], sp.bbox[1], x, sp.bbox[3]), chars=sp.chars[:-1]))
                split.append(dataclasses.replace(sp, text=t[-1], bbox=(x, sp.bbox[1], x, sp.bbox[3]), chars=(sp.chars[-1],)))
                continue
        split.append(sp)
    spans = split
    out: list = []
    pend = None
    ov = lambda a, b: min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0])  # noqa: E731
    for k, sp in enumerate(spans):
        t = sp.text.strip()
        if t and all(unicodedata.combining(c) for c in t):
            w = max(sp.bbox[2] - sp.bbox[0], 0.1)
            pv = out[-1] if out and out[-1].text.strip() else None
            nx = next((o for o in spans[k + 1 :] if o.text.strip()), None)  # (사이의 빈칸 조각은 건너뛴다: 'vector n⃗')
            op = ov(pv, sp) if pv is not None else 0.0
            on = ov(nx, sp) if nx is not None else 0.0
            if w < 0.5:  # 폭 없는 결합 기호(TeX ec): 놓인 자리의 글자. 다음 글자 첫머리에 있으면 그 글자의 것
                on = w if nx is not None and nx.bbox[0] - 0.45 * sp.size <= sp.bbox[0] <= nx.bbox[2] - 0.3 else 0.0
                op = w if pv is not None and pv.bbox[0] + 0.3 <= sp.bbox[0] < pv.bbox[2] - 0.3 else 0.0
                # (앞 낱말 끝과 다음 글자 사이 빈칸에 찍혔으면 다음 글자의 것: 'if' ⃗ 'y'의 y⃗)
                if not op and not on and nx is not None and pv is not None and pv.bbox[2] - 0.3 <= sp.bbox[0] <= nx.bbox[0] and nx.bbox[0] - sp.bbox[0] < 0.8 * sp.size:
                    on = w
            if max(op, on) >= 0.5 * w:
                if op >= on:
                    out[-1] = dataclasses.replace(pv, text=pv.text.rstrip() + t, bbox=_union([pv.bbox, sp.bbox]), chars=(pv.chars + sp.chars[: len(t)]) if pv.chars else pv.chars)
                else:
                    pend = sp
                continue
        if pend is not None and sp.text.strip():
            m = pend.text.strip()
            j = len(sp.text) - len(sp.text.lstrip()) + 1
            chars = (sp.chars[:1] + pend.chars[: len(m)] + sp.chars[1:]) if sp.chars and pend.chars else sp.chars
            # (상자의 가로는 그대로: 앞 낱말과의 빈칸이 사라지지 않게. 위는 악센트까지: 겹친 악센트의 물결표가 수식 그림에서 잘렸다)
            sp = dataclasses.replace(sp, text=sp.text[:j] + m + sp.text[j:], chars=chars, bbox=(sp.bbox[0], min(sp.bbox[1], pend.bbox[1]), sp.bbox[2], sp.bbox[3]))
            pend = None
        out.append(sp)
    if pend is not None:
        out.append(pend)
    return out


def _x_order(spans: list) -> list:
    """한 줄의 조각을 PDF에 적힌 순서대로 두되, 앞 조각보다 통째로 왼쪽에 있는 조각은 제 x 자리로 옮긴다.
    수식의 '{', '=', '(' 같은 글자를 줄 맨 앞이나 맨 뒤에 따로 적어 둔 PDF가 있다('{In application … X x(1), …} … [6]. = ='):
    그대로 읽으면 문단 앞뒤에 괄호·등호가 떨어져 나오고 식에서는 빠진다. 위아래로 쌓인 첨자·분수처럼 가로로 겹치는 조각은
    그대로 둔다(뒤따르는 공백 조각은 앞 조각과 함께 움직인다)."""
    groups: list[list] = []
    for sp in spans:
        if groups and not sp.text.strip():
            groups[-1].append(sp)
        else:
            groups.append([sp])
    out: list[list] = []
    for g in groups:
        prev = out[-1][0] if out else None
        if prev is not None and g[0].text.strip() and prev.text.strip() and g[0].bbox[2] <= prev.bbox[0] + 0.5:
            k = next((i for i, o in enumerate(out) if o[0].text.strip() and o[0].bbox[0] > g[0].bbox[0]), len(out))
            out.insert(k, g)
        else:
            out.append(g)
    return [sp for g in out for sp in g]


def _named_glyphs(page: pymupdf.Page) -> dict:
    """쪽의 글꼴마다 인코딩 표(/Differences)의 글리프 이름으로 읽은 제어 문자 → 글자 {글꼴 이름: {문자: 글자}}(AIP_GLYPHS에 있는 이름만).
    같은 이름의 부분 글꼴이 한 쪽에 둘 있고 같은 번호가 다른 기호면 그 번호는 뺀다"""
    doc, out, bad = page.parent, {}, set()
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return {}
    for fx in fonts:
        try:
            enc = doc.xref_get_key(fx[0], "Encoding")
            if enc[0] != "xref":
                continue
            m = re.search(r"/Differences\s*\[(.*?)\]", doc.xref_object(int(enc[1].split()[0])), re.S)
        except Exception:  # pragma: no cover
            continue
        if not m:
            continue
        name, code = _strip_subset(fx[3]), 0
        for t in re.findall(r"\d+|/[^\s/\[\]]+", m.group(1)):
            if t[0] != "/":
                code = int(t)
                continue
            u = AIP_GLYPHS.get(t[1:])
            if u and code < 32 and out.setdefault(name, {}).setdefault(chr(code), u) != u:
                bad.add((name, chr(code)))
            code += 1
    for name, c in bad:
        out[name].pop(c, None)
    return out


def _tex_glyphs(page: pymupdf.Page) -> dict:
    """제어 문자 이름(TeX 자리 번호)을 글리프 이름으로 둔 글꼴의 {글꼴 이름: {글자 번호: 글자}}(_TEX_LIGS·TEX_FONTS에 있는 것만).
    같은 이름의 부분 글꼴이 한 쪽에 둘 있고 같은 번호가 다른 글자면 그 번호는 뺀다"""
    doc, out, bad = page.parent, {}, set()
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return {}
    for fx in fonts:
        try:
            enc = doc.xref_get_key(fx[0], "Encoding")
            if enc[0] != "xref":
                continue
            m = re.search(r"/Differences\s*\[(.*?)\]", doc.xref_object(int(enc[1].split()[0])), re.S)
        except Exception:  # pragma: no cover
            continue
        if not m:
            continue
        name, code = _strip_subset(fx[3]), 0
        table = TEX_FONTS.get(name) or ({} if "Math" in name or _is_math_font(name) else _TEX_LIGS)
        for t in re.findall(r"\d+|/[^\s/\[\]]+", m.group(1)):
            if t[0] != "/":
                code = int(t)
                continue
            u = table.get(_TEX_CTRL.get(t[1:], -1))
            if u and out.setdefault(name, {}).setdefault(code, u) != u:
                bad.add((name, code))
            code += 1
    for name, c in bad:
        out[name].pop(c, None)
    return out


def _cut_math_glyphs(page: pymupdf.Page) -> dict:
    """글자표(ToUnicode) 없이 글리프 이름 'u1D458'(𝑘)만 둔 글꼴(LaTeX의 NewTXMI): MuPDF가 글자 번호를 16비트로 잘라 한글 '푘'(U+D458)로
    준다. 글꼴 파일·인코딩 표에 적힌 이름으로 {글꼴 이름: {잘린 글자: 제 글자}}를 만든다(수학 글자 U+1D400~1D7FF만)"""
    doc, out = page.parent, {}
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return out
    for fx in fonts:
        try:
            if fx[2] == "Type0" or doc.xref_get_key(fx[0], "ToUnicode")[0] != "null":
                continue
            kind, enc = doc.xref_get_key(fx[0], "Encoding")
            table = doc.xref_object(int(enc.split()[0])) if kind == "xref" else enc
            names = doc.extract_font(fx[0])[3].split(b"eexec")[0] + table.encode()
        except Exception:  # pragma: no cover
            continue
        for h in re.findall(rb"u(1D[4-7][0-9A-F]{2})", names):
            out.setdefault(_strip_subset(fx[3]), {})[chr(int(h, 16) - 0x10000)] = chr(int(h, 16))
    return out


def _blind_fonts(page: pymupdf.Page) -> set:
    """글자표(ToUnicode)가 없고 인코딩 표에 글리프 번호 이름('/g58')만 둔 글꼴: 글자 번호가 그 PDF만의 배열이라 뽑힌 글자가 엉뚱하다
    (MathType이 넣은 SymbolMT 부분 글꼴에서 ξ가 'Ø', Ψ가 '}', 큰 괄호가 '.'·'/'로 뽑혔다). 이런 글꼴의 글자는 모두 글자 정보 없는 기호(□)로 보고
    원문 그림으로 보여 준다"""
    doc, out = page.parent, set()
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return out
    for fx in fonts:
        try:
            if doc.xref_get_key(fx[0], "ToUnicode")[0] != "null":
                continue
            enc = doc.xref_get_key(fx[0], "Encoding")
            if enc[0] != "xref":
                continue
            m = re.search(r"/Differences\s*\[(.*?)\]", doc.xref_object(int(enc[1].split()[0])), re.S)
        except Exception:  # pragma: no cover
            continue
        if m and re.search(r"/g\d+\b", m.group(1)):
            out.add(_strip_subset(fx[3]))
    return out


def _raw_lines(page: pymupdf.Page) -> tuple[list[Line], list[tuple]]:
    tp = page.get_textpage(flags=EXTRACT_FLAGS)
    # 글자 단위 정보(rawdict)를 쓴다: span의 origin은 첫 글자 기준인데, 아래 첨자 바로 뒤 span은
    # 첫 글자(공백)가 첨자 기준선에 놓여 있는 경우가 많아 본문 기준선을 잘못 알려 준다.
    # 그래서 공백이 아닌 첫 글자의 기준선을 span의 기준선으로 쓴다.
    d = tp.extractRAWDICT()
    # 글자 정보가 없는 기호는 U+FFFD로만 나와 어떤 기호인지 알 수 없다. 그 글꼴의 글자표에 제어 문자 번호(Mathematical Pi의
    # 괄호 '\x01' 등)가 있으면, 이 쪽만 글자 번호를 살려 한 번 더 뽑아 같은 자리의 번호를 쓴다.
    # (글꼴 자체의 배열을 쓰는 Mathematical Pi만: Elsevier의 Adv… 글꼴은 같은 번호가 논문마다 다른 기호라 넣지 않는다)
    named = _named_glyphs(page)
    blind = _blind_fonts(page)
    cut = _cut_math_glyphs(page)
    tex = _tex_glyphs(page)

    def named_for(font: str, table: dict = named) -> dict:
        # (글자 정보의 글꼴 이름은 앞 24자에서 잘린다: 'Universal-GreekwithMathP'는 'Universal-GreekwithMathPi')
        f = _strip_subset(font)
        return table.get(f) or next((v for k, v in table.items() if len(f) >= 12 and k.startswith(f)), {})

    def ctrl_map(font: str) -> bool:
        return bool(named_for(font)) or any(k < " " for k in FONT_CHAR_MAPS.get(_strip_subset(font), {}))

    codes: dict = {}
    tcodes: dict = {}  # TeX \uc790\ub9ac \uae00\uaf34(tex)\uc758 \uae00\uc790 \ubc88\ud638(32 \uc774\uc0c1\ub3c4)
    ufonts = {s.get("font", "") for b in d["blocks"] for l in b.get("lines", []) for s in l.get("spans", []) for c in s.get("chars") or [] if c.get("c") == "\ufffd"}
    need = any(ctrl_map(f) for f in ufonts)
    if need or any(named_for(f, tex) for f in ufonts):
        d2 = page.get_textpage(flags=EXTRACT_FLAGS | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE).extractRAWDICT()
        for b in d2["blocks"]:
            for l in b.get("lines", []):
                for s in l.get("spans", []):
                    for c in s.get("chars") or []:
                        if need and c.get("c", " ") < " ":
                            codes[(s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1))] = c["c"]
                        if c.get("c") and named_for(s.get("font", ""), tex):
                            tcodes[(s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1))] = ord(c["c"][0])
    # 큰 괄호(TeX 확장 글꼴 CMEX의 '{', 'Maths Extension'의 '[')는 글꼴이 알려 주는 상자가 실제 그림의 위쪽 일부뿐이다: 수식 그림이
    # 괄호 위쪽만 잘라 갈고리처럼 보이고, 줄을 고를 때 윗줄에 붙는다. 괄호(글자 정보 없는 기호 포함)만 든 조각은 글자 모양으로 잰
    # 상자를 한 번 더 뽑아, 실제 그림이 상자 밖으로 크게 나가면 그 상자를 쓴다
    def delim(s: dict) -> bool:
        t = "".join(c.get("c", "") for c in s.get("chars") or []).strip()
        return bool(t) and all(ch in BRACKET_MARKS or ch == "�" for ch in t)

    exact: dict = {}
    if any(delim(s) for b in d["blocks"] for l in b.get("lines", []) for s in l.get("spans", [])):
        d3 = page.get_textpage(flags=EXTRACT_FLAGS | pymupdf.TEXT_ACCURATE_BBOXES).extractRAWDICT()
        for b in d3["blocks"]:
            for l in b.get("lines", []):
                for s in l.get("spans", []):
                    for c in s.get("chars") or []:
                        exact[(s.get("font"), round(c["origin"][0], 1), round(c["origin"][1], 1))] = c["bbox"]
    lines: list[Line] = []
    images: list[tuple] = []
    for b in d["blocks"]:
        if b.get("type") == 1:
            images.append(tuple(b["bbox"]))
            continue
        for l in b.get("lines", []):
            spans = []
            lbox = tuple(l["bbox"])
            for s in l.get("spans", []):
                chars = s.get("chars") or []
                # InDesign의 '여기까지 들여쓰기' 문자(U+0007)는 글자가 아니다: □로 보이던 것(그 글꼴이 이 번호를 쓰면 그대로)
                if any(c.get("c") == "\x07" for c in chars) and not (named_for(s.get("font", "")).get("\x07") or FONT_CHAR_MAPS.get(_strip_subset(s.get("font", "")), {}).get("\x07")):
                    chars = [c for c in chars if c.get("c") != "\x07"]
                    if not chars:
                        continue
                sbox = tuple(s.get("bbox"))
                if exact and delim(s):
                    got = [exact.get((s.get("font"), round(c["origin"][0], 1), round(c["origin"][1], 1))) for c in chars if not c.get("c", " ").isspace()]
                    size = float(s.get("size", 0) or 0)
                    if got and all(got):
                        y0, y1 = min(g[1] for g in got), max(g[3] for g in got)
                        if y1 > sbox[3] + 0.15 * size or y0 < sbox[1] - 0.15 * size:
                            sbox = (sbox[0], y0, sbox[2], y1)
                            lbox = (lbox[0], min(lbox[1], y0) if len(l["spans"]) > 1 else y0, lbox[2], max(lbox[3], y1) if len(l["spans"]) > 1 else y1)
                tx = named_for(s.get("font", ""), tex) if tcodes else {}
                if tx:
                    # TeX 자리로 읽은 글자. 이음 글자는 낱말 안에서만, MuPDF가 ﬁ를 풀 때처럼 글자 수만큼 나누고 상자도 가로로 똑같이 나눈다
                    out = []
                    for i, c in enumerate(chars):
                        u = tx.get(tcodes.get((s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1)))) if c.get("c") == "�" else None
                        if u and len(u) > 1 and not any(0 <= j < len(chars) and re.fullmatch(r"[A-Za-z]", chars[j].get("c", "")) for j in (i - 1, i + 1)):
                            u = None
                        if not u:
                            out.append(c)
                            continue
                        x0, y0, x1, y1 = c["bbox"]
                        w = (x1 - x0) / len(u)
                        out += [{**c, "c": ch, "bbox": (x0 + k * w, y0, x0 + (k + 1) * w, y1)} for k, ch in enumerate(u)]
                    chars = out
                if chars and codes:
                    key = lambda c: (s.get("font"), round(c["bbox"][0], 1), round(c["bbox"][1], 1))  # noqa: E731
                    t = "".join(codes.get(key(c), "\ufffd") if c.get("c") == "\ufffd" else c.get("c", "") for c in chars)
                else:
                    t = "".join(c.get("c", "") for c in chars) if chars else s.get("text", "")
                nf = named_for(s.get("font", ""))
                if nf:
                    t = "".join(nf.get(c, c) for c in t)
                fix = named_for(s.get("font", ""), cut)
                if fix:
                    t = "".join(fix.get(c, c) for c in t)
                t = _map_font_chars(t, s.get("font", ""))
                if _strip_subset(s.get("font", "")) in blind:
                    t = "".join(c if c.isspace() else "□" for c in t)
                if not t:
                    continue
                size_ = float(s.get("size", 0) or 0)
                if size_ > 1 and any(0x300 <= ord(c) <= 0x36F for c in t) and sbox[2] - sbox[0] < 0.3 * size_:
                    # 폭 없는 결합 악센트(겹친 악센트 f̃̄): 글꼴이 알려 주는 상자가 실제 악센트보다 낮아(물결표가 3pt 위) 수식 그림이
                    # 악센트를 자르고 덮개 위로 원문 악센트가 비쳤다. 그 자리(악센트가 얹히는 다음 글자 쪽)를 그려 잉크 윗변을 잰다
                    top = _ink_top(page, sbox[0] - 0.1 * size_, sbox[0] + 1.2 * size_, sbox[1] + 0.4 * size_, sbox[3] - 1.6 * size_, 0.3 * size_)
                    if top is not None and top < sbox[1]:
                        sbox = (sbox[0], top, sbox[2], sbox[3])
                first = next((c for c in chars if not c.get("c", " ").isspace()), None)
                if first is not None:
                    origin = tuple(first["origin"])
                else:
                    origin = tuple(s.get("origin", (s["bbox"][0], s["bbox"][3])))
                spans.append(
                    Span(
                        text=t,
                        font=s.get("font", ""),
                        size=float(s.get("size", 0) or 0),
                        flags=int(s.get("flags", 0) or 0),
                        bbox=sbox,
                        origin=origin,
                        chars=tuple((c["bbox"][0], c["bbox"][2]) for c in chars if not c.get("c", " ").isspace()),
                        color=int(s.get("color", 0) or 0),
                    )
                )
            if not spans or not "".join(sp.text for sp in spans).strip():
                continue
            lines.append(Line(bbox=lbox, spans=_trailing_marks(_x_order(_leading_accents(_drop_fake_spaces(spans)))), dir=tuple(l.get("dir", (1, 0)))))
    lines = _drop_radical_bars(lines)
    _drawn_glyphs(page, lines)
    # 선으로 그린 윗줄은 글꼴의 악센트 글자(¯)가 얹힌 것처럼 다룬다: 그 자리에 '¯' 한 글자짜리 줄을 만들어 넣으면
    # 악센트 줄 처리(_accent_lines)가 아래 글자 앞에 붙이고, 글자와 합쳐진다(¯k → k̄)
    # (아래 글자의 글꼴·크기·기준선을 따른다. 자리는 그 글자의 왼쪽 앞부분으로 잡아 줄을 합칠 때 늘 글자 앞에 놓이게 한다:
    #  기울임 글자 위의 막대는 오른쪽으로 치우쳐 있어 막대 자리 그대로 두면 글자 뒤에 붙는다)
    for (_bx0, by0, _bx1, _by1), sp, _under, base, (ux0, ux1) in _overbars(page, lines):
        bb = (ux0 - 0.3, by0 - 0.5, ux0 + 0.4 * (ux1 - ux0), by0 + 0.5 * sp.size)
        lines.append(Line(bbox=bb, spans=[Span(text="¯", font=sp.font, size=sp.size, flags=sp.flags, bbox=bb, origin=(bb[0], base), chars=((bb[0], bb[2]),), color=sp.color)]))
    # 선으로 그린 밑줄(공칭값 x̲, k̲: Wiley IJNME)은 그 글자 바로 뒤에 결합 밑줄(̲)을 넣는다. 빠지면 'x̲'가 그냥 'x'가 되어
    # 'X의 평균값은 x'처럼 변수와 공칭값이 구별되지 않았다
    # (같은 조각에 붙여 'x̲' 한 수식 조각이 되게 한다: 따로 두면 밑줄만 그림이 되어 x 옆에 떨어져 보인다)
    for sp, _ln in _underbars(page, lines):
        tail = len(sp.text) - len(sp.text.rstrip())
        sp.text = sp.text[: len(sp.text) - tail] + "̲" + sp.text[len(sp.text) - tail :]
        sp.chars = tuple(sp.chars) + (sp.chars[-1],)
        if sp.cxs:
            sp.cxs = tuple(sp.cxs) + (sp.cxs[-1],)
    try:
        for info in page.get_image_info():
            bb = tuple(info.get("bbox", ()))
            if len(bb) == 4 and _area(bb) > 0:
                images.append(bb)
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        pass
    return lines, images


def _overbars(page: pymupdf.Page, lines: list) -> list:
    """글자 위에 벡터(가는 가로 막대)로 그린 윗줄: [(막대 영역, 그 아래 글자가 든 줄, 아래 글자들)].
    글꼴의 악센트 글자(¯)가 아니라 선으로 그린 평균 기호(k̄, Ū)는 글자 정보에 없어 'k는 k의 평균'처럼 뜻이 사라진다.
    윗줄: 막대가 글자 기준선 위 0.45~1.15배(글자 크기)에 있고, 막대 너비가 아래 글자들의 너비와 거의 같다.
    분수의 가로줄(막대 바로 아래에 본문 기준선이 있거나 막대 위에 분자가 얹혀 있다)·근호의 윗줄(왼쪽에 √)·표의 괘선은 아니다."""
    try:
        rects = [d.get("rect") for d in page.get_cdrawings()]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return []
    bars = [r for r in rects if r and r[3] - r[1] <= 1.2 and 1.5 <= r[2] - r[0] <= 150]
    if not bars or len(bars) > 400:
        return []
    # (글자, x0, x1, 기준선, 크기, 줄)
    chars = []
    for ln in lines:
        for sp in ln.spans:
            nonsp = [c for c in sp.text if not c.isspace()]
            if len(sp.chars) != len(nonsp):
                continue
            chars.extend((c, x0, x1, sp.origin[1], sp.size, ln, sp) for c, (x0, x1) in zip(nonsp, sp.chars))
    out = []
    for bx0, by0, bx1, by1 in bars:
        by = (by0 + by1) / 2
        near = [c for c in chars if c[2] > bx0 - 3 * c[4] and c[1] < bx1 + 3 * c[4] and abs(c[3] - by) < 2.5 * c[4]]
        under = [c for c in near if bx0 - 0.6 <= (c[1] + c[2]) / 2 <= bx1 + 0.6 and 0.45 * c[4] <= c[3] - by <= 1.15 * c[4]]
        # (식 전체에 걸친 긴 윗줄 'ū(x, y, ζ)'도 받는다. 글자들이 막대 너비의 반은 채워야 한다: 표의 괘선 아래에 드문드문 놓인 글자가 아니다)
        if not under or len(under) > 24 or not under[0][0].isalpha() or sum(c[2] - c[1] for c in under) < 0.5 * (bx1 - bx0):
            continue
        if len(under) > 6 and re.search(r"[A-Za-z]{4,}", "".join(c[0] for c in sorted(under, key=lambda c: c[1]))):
            continue  # 낱말 위에 걸친 긴 줄은 윗줄이 아니다(그림 테두리·표의 줄 아래의 본문 줄)
        size = max(c[4] for c in under)
        base = max(c[3] for c in under)
        under = [c for c in under if c[4] >= 0.95 * size and abs(c[3] - base) < 0.1 * size]
        if not under or bx0 < min(c[1] for c in under) - 0.25 * size or bx1 > max(c[2] for c in under) + 0.25 * size:
            continue
        # 분수: 막대 바로 아래(0.35배 안)에 기준선을 둔 본문 크기 글자가 옆에 있다(막대가 수식 축에 놓임)
        if any(-0.1 * c[4] < c[3] - by < 0.4 * c[4] and c[4] >= 0.8 * size for c in near):
            continue
        # 분수: 막대 위에 짧은 줄(분자)이 얹혀 있다
        if any(0 < by - c[3] < 0.6 * size and bx0 - 0.6 <= (c[1] + c[2]) / 2 <= bx1 + 0.6 and c[5].bbox[2] - c[5].bbox[0] <= (bx1 - bx0) + 2 * size for c in near):
            continue
        # 근호: 막대 왼쪽 끝에 √(또는 글자 정보 없는 기호)가 붙어 있다
        if any(c[0] in "√∛□\ufffd" and -0.6 * size <= bx0 - c[2] <= 0.3 * size and abs(c[3] - base) < 1.2 * size for c in near):
            continue
        first = min(under, key=lambda c: c[1])
        out.append(((bx0, by0, bx1, by1), first[6], "".join(c[0] for c in under), base, (first[1], first[2])))
    return out


def _underbars(page: pymupdf.Page, lines: list) -> list:
    """글자 아래 벡터(가는 가로 막대)로 그린 밑줄이 붙은 한 글자 기호: [(그 글자로 끝나는 조각, 줄)].
    막대가 기준선 아래 0.03~0.4배(글자 크기)에 있고, 그 위의 글자가 알파벳·그리스 문자 한 글자(조각의 끝 글자)이며
    막대 너비가 그 글자 너비와 거의 같다. 링크 밑줄('Table 7')처럼 여러 글자에 걸친 줄은 아니다."""
    try:
        rects = [d.get("rect") for d in page.get_cdrawings()]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return []
    bars = [r for r in rects if r and r[3] - r[1] <= 1.2 and 1.5 <= r[2] - r[0] <= 20]
    if not bars or len(bars) > 400:
        return []
    out, seen = [], set()
    for ln in lines:
        for sp in ln.spans:
            nonsp = [c for c in sp.text if not c.isspace()]
            if not nonsp or len(sp.chars) != len(nonsp) or not nonsp[-1].isalpha() or id(sp) in seen:
                continue
            x0, x1 = sp.chars[-1]
            w = x1 - x0
            for bx0, by0, bx1, by1 in bars:
                dy = (by0 + by1) / 2 - sp.origin[1]
                if 0.03 * sp.size <= dy <= 0.4 * sp.size and abs(bx0 - x0) <= 0.35 * w + 0.5 and abs(bx1 - x1) <= 0.35 * w + 0.5 and bx1 - bx0 <= 1.6 * w + 1:
                    # 옆 글자까지 밑줄이 이어지면(링크·강조 밑줄) 아니다
                    if len(nonsp) >= 2 and sp.chars[-2][1] > bx0 - 0.3:
                        continue
                    # 분수의 분자(글 속 'ω/c'의 ω: 줄 기준선보다 올라가 있고 막대 아래에 분모가 있다)는 아니다
                    main = max((o for o in ln.spans if o.text.strip()), key=lambda o: len(o.text.strip()))
                    if main.origin[1] - sp.origin[1] > 0.3 * sp.size:
                        continue
                    out.append((sp, ln))
                    seen.add(id(sp))
                    break
    return out


def _drawn_glyphs(page: pymupdf.Page, lines: list) -> None:
    """글자 대신 채운 선 그림으로 그린 수식 기호(∂, ∇, ρ, ω, 큰 괄호 …: Wiley 교재 'Engineering Vibroacoustic Analysis')를 그 줄에
    글자 정보 없는 기호(□) 조각으로 넣는다. 글자 정보에 없어 'where ∂/∂n is'가 'where / n is'로 뽑히고 번역에서 기호가 사라졌다.
    □는 화면이 원문 그림으로 보여 준다. 글리프 모양: 채운 도형, 조각 5개 넘음, 폭 1.5~14pt, 높이 3~16pt, 그 자리에 글자가 없고,
    글 줄의 높이 안(가운데가 줄 상자 안)에 있으며 줄 글자 크기의 2.2배를 넘지 않는다. 줄 밖에 홀로 있는 것은 넣지 않는다(그림 속 도형)."""
    try:
        drs = page.get_cdrawings()
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return
    cands = [(tuple(d["rect"]), d.get("fill")) for d in drs if "f" in (d.get("type") or "") and len(d.get("items") or ()) > 5
             and 1.5 <= d["rect"][2] - d["rect"][0] <= 14
             and (3 <= d["rect"][3] - d["rect"][1] <= 16 or 1.5 <= d["rect"][3] - d["rect"][1] < 3 <= d["rect"][2] - d["rect"][0])]  # (납작한 '=': 폭 3pt 넘고 높이 1.5~3pt)
    if not cands:
        return
    occupied = [(x0, sp.bbox[1], x1, sp.bbox[3]) for ln in lines for sp in ln.spans for x0, x1 in sp.chars]
    for g, fill in cands:
        gx, gy = (g[0] + g[2]) / 2, (g[1] + g[3]) / 2
        gw, gh = g[2] - g[0], g[3] - g[1]
        if any(min(g[2], o[2]) - max(g[0], o[0]) > 0.3 * gw and min(g[3], o[3]) - max(g[1], o[1]) > 0.3 * gh for o in occupied):
            continue
        best = None
        for ln in lines:
            sps = [sp for sp in ln.spans if sp.text.strip() and sp.size > 0]
            if not sps or abs(ln.dir[0]) < 0.5 or not (ln.bbox[1] <= gy <= ln.bbox[3]):
                continue
            size = max(sp.size for sp in sps)
            if gh > 2.2 * size or not (ln.bbox[0] - 1.5 * size <= gx <= ln.bbox[2] + 1.5 * size):
                continue
            # 글자와 같은 색으로 칠한 것만(ORCID·Open Access·CrossMark 아이콘, 그래프 범례 표시는 회색·색깔이다)
            col = max(sps, key=lambda sp: len(sp.text.strip())).color
            rgb = ((col >> 16) & 255, (col >> 8) & 255, col & 255)
            if not fill or any(abs(f * 255 - c) > 20 for f, c in zip(fill, rgb)):
                continue
            d = abs(gy - (ln.bbox[1] + ln.bbox[3]) / 2)
            if best is None or d < best[0]:
                best = (d, ln)
        if best is None:
            continue
        ln = best[1]
        out, done = [], False
        for sp in ln.spans:
            if done:
                out.append(sp)
                continue
            if sp.bbox[0] >= gx:  # 이 조각 앞
                out += [_glyph_span(sp, g), sp]
                done = True
                continue
            if not sp.chars or sp.chars[-1][1] <= gx:  # 이 조각 뒤(다음 조각에서 정한다)
                out.append(sp)
                continue
            # 이 조각 안에 들어간다: 기호 앞 글자 수만큼에서 나눈다(뒤따르는 공백은 앞 조각에)
            k = sum(1 for x0, x1 in sp.chars if (x0 + x1) / 2 < gx)
            i, seen = 0, 0
            while i < len(sp.text) and seen < k:
                seen += not sp.text[i].isspace()
                i += 1
            while i < len(sp.text) and sp.text[i].isspace():
                i += 1
            left, right = sp.text[:i], sp.text[i:]
            if left:
                out.append(dataclasses.replace(sp, text=left, chars=sp.chars[:k], bbox=(sp.bbox[0], sp.bbox[1], max(sp.chars[k - 1][1] if k else sp.bbox[0], sp.bbox[0]), sp.bbox[3]), cxs=()))
            out.append(_glyph_span(sp, g))
            if right:
                rx = sp.chars[k][0] if k < len(sp.chars) else g[2]
                out.append(dataclasses.replace(sp, text=right, chars=sp.chars[k:], bbox=(rx, sp.bbox[1], sp.bbox[2], sp.bbox[3]), origin=(rx, sp.origin[1]), cxs=()))
            done = True
        if not done:
            out.append(_glyph_span(ln.spans[-1], g))
        ln.spans = out
        ln.bbox = _union([ln.bbox, g])
        occupied.append(g)


def _grow_formula_boxes(page: pymupdf.Page, boxes: list) -> None:
    """수식 영역을 같은 행의 선 그림 기호(왼쪽 큰 괄호, 좌변, 위아래로 큰 기호)까지 넓힌다: 수식 영역은 레이아웃 모델과 글자 줄로만
    정해져, 선 그림으로 그린 기호가 밖에 남으면 대조·번역 보기의 수식 그림과 식 미리보기에서 잘렸다(Wiley 교재 식 (15.45) 좌변 등).
    채운 도형(폭 1~20pt, 높이 3~80pt)이 영역과 높이가 겹치고 가로로 20pt 안에 있을 때만, 넓힌 영역이 다른 글 영역의 줄을 덮지 않을 때만."""
    formulas = [bx for bx in boxes if bx.cls == "formula"]
    if not formulas:
        return
    try:
        drs = page.get_cdrawings()
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return
    cands = [tuple(d["rect"]) for d in drs if "f" in (d.get("type") or "") and len(d.get("items") or ()) > 3
             and 1 <= d["rect"][2] - d["rect"][0] <= 20 and 3 <= d["rect"][3] - d["rect"][1] <= 80]
    if not cands or len(cands) > 5000:
        return
    body = [ln.bbox for bx in boxes if bx.cls not in ("formula", "picture", "table", "page-header", "page-footer") for ln in bx.lines]
    for bx in formulas:
        for _ in range(3):  # 괄호 → 좌변처럼 이어진 기호
            grown = bx.bbox
            for g in cands:
                gh = g[3] - g[1]
                if min(g[3], grown[3]) - max(g[1], grown[1]) <= 0.3 * gh or g[2] < grown[0] - 20 or g[0] > grown[2] + 20:
                    continue
                if g[0] >= grown[0] and g[2] <= grown[2] and g[1] >= grown[1] and g[3] <= grown[3]:
                    continue
                u = _union([grown, g])
                if any(_inter(u, b) > 0.3 * _area(b) for b in body):
                    continue
                grown = u
            if grown == bx.bbox:
                break
            bx.bbox = grown


def _grow_figure_boxes(page: pymupdf.Page, boxes: list) -> None:
    """그림·표 영역의 가장자리를 가로지르는 선 그림(반은 안, 반은 밖)이 있으면 그 그림까지 넓힌다(이어진 그림도 네 번까지):
    레이아웃 모델이 영역을 글자·이미지로만 정해, 선으로 그린 그림의 일부(오른쪽 절반, 위 25pt, 점선 타원, 표의 위아래 줄)가 밖에
    남아 미리보기·번역 보기에서 잘렸다(Wiley 교재). 쪽 대부분을 덮는 그림·쪽 폭 가로줄은 보지 않고, 넓힌 영역이 다른 글 영역의 줄을
    덮으면 넓히지 않는다."""
    figs = [bx for bx in boxes if bx.cls in ("picture", "table")]
    if not figs:
        return
    W, H = page.rect.width, page.rect.height
    try:
        rects = [tuple(d["rect"]) for d in page.get_cdrawings()]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        return
    # (쪽 밖으로 나간 자르기 틀 같은 그림은 쪽 안으로 자른다)
    # (쪽 가장자리에 닿는 그림(바탕·자르기 틀)도 보지 않는다: 그림 영역이 쪽 왼쪽 끝까지 넓어지던 것)
    rects = [(max(r[0], 0), max(r[1], 0), min(r[2], W), min(r[3], H)) for r in rects]
    rects = [r for r in rects if r[2] - r[0] < 0.8 * W and _area(r) < 0.5 * W * H and r[2] > r[0] - 0.01 and r[3] > r[1] - 0.01
             and r[0] > 2 and r[1] > 2 and r[2] < W - 2 and r[3] < H - 2]
    if not rects:
        return
    body = [ln.bbox for bx in boxes if bx.cls not in ("picture", "table", "page-header", "page-footer") for ln in bx.lines]
    for bx in figs:
        base = max(_area(bx.bbox), 1.0)
        for _ in range(4):
            b = bx.bbox
            # (그 그림보다 훨씬 큰 그림(다른 그림의 바탕·자르기 틀)은 아니다)
            cross = [r for r in rects if min(r[2], b[2]) > max(r[0], b[0]) - 0.5 and min(r[3], b[3]) > max(r[1], b[1]) - 0.5 and _area(r) <= 2 * base
                     and (r[0] < b[0] - 1.5 or r[1] < b[1] - 1.5 or r[2] > b[2] + 1.5 or r[3] > b[3] + 1.5)]
            u = b
            for r in cross:
                v = _union([u, r])
                if _area(v) <= 2.5 * base and not any(_inter(v, lb) > 0.3 * _area(lb) and _inter(b, lb) <= 0.3 * _area(lb) for lb in body):
                    u = v
            if u == b:
                break
            bx.bbox = u


def _glyph_span(ref: Span, g: tuple) -> Span:
    """선 그림 기호 g를 글자 정보 없는 기호(□) 한 글자 조각으로(글꼴·크기·기준선은 옆 조각 ref를 따른다)"""
    return Span(text="□", font=ref.font, size=ref.size, flags=ref.flags | DRAWN_GLYPH, bbox=tuple(g), origin=(g[0], ref.origin[1]), chars=((g[0], g[2]),), color=ref.color)


DRAWN_GLYPH = 1 << 30  # 선 그림 기호로 만든 □ 조각 표시(Span.flags): 그림·표·제목·머리말 영역의 줄에서는 다시 뺀다


def _fallback_boxes(page: pymupdf.Page):
    """레이아웃 모델이 실패했을 때: 블록을 단(column) 기준으로 정렬하는 단순 방식."""
    W = page.rect.width
    d = page.get_text("dict", flags=EXTRACT_FLAGS)
    boxes = []
    for b in d["blocks"]:
        if b.get("type") != 0:
            continue
        bb = tuple(b["bbox"])
        boxes.append((bb, "text", 0, ""))
    full = [bx for bx in boxes if (bx[0][2] - bx[0][0]) > 0.55 * W]
    narrow = [bx for bx in boxes if (bx[0][2] - bx[0][0]) <= 0.55 * W]
    # 전체 폭 블록을 경계로 띠(band)를 나누고, 띠 안에서 왼쪽 단 → 오른쪽 단 순서
    full.sort(key=lambda bx: bx[0][1])
    ordered = []
    cuts = [bx[0][1] for bx in full] + [1e9]
    prev = -1e9
    fi = 0
    for cut in cuts:
        band = [bx for bx in narrow if prev <= bx[0][1] < cut]
        left = sorted([bx for bx in band if (bx[0][0] + bx[0][2]) / 2 < W / 2], key=lambda b: b[0][1])
        right = sorted([bx for bx in band if (bx[0][0] + bx[0][2]) / 2 >= W / 2], key=lambda b: b[0][1])
        ordered += left + right
        if fi < len(full):
            ordered.append(full[fi])
            fi += 1
        prev = cut
    return ordered


def _line_size(ln: Line) -> float:
    w = collections.Counter()
    for sp in ln.spans:
        n = len(sp.text.strip())
        if n:
            w[round(sp.size, 1)] += n
    return max(w.items(), key=lambda kv: kv[1])[0] if w else 0.0


def _merge_script_lines(lines: list) -> list:
    """작은 글씨의 위/아래 첨자가 따로 떨어진 '줄'로 추출된 경우(ℝ^N의 N, x⁽¹⁾의 (1) 등) 같은 높이의
    본문 줄에 붙인다. 붙이지 않으면 첨자가 줄 맨 앞이나 뒤로 가서 읽기 순서가 깨진다."""
    if len(lines) < 2:
        return lines
    sizes = {id(ln): _line_size(ln) for ln in lines}
    # 문단 첫 글자를 크게 쓴 줄(드롭 캡, SAE 논문의 42.9pt 'I')은 본문 줄로 보지 않는다. 기준으로 삼으면
    # 옆의 본문 줄(10pt) 서너 개가 모두 첨자로 붙어 낱말이 뒤섞인다. 상자 왼쪽 끝의 알파벳 1~2자이고 본문의 2배 넘게 클 때만.
    wsz = collections.Counter()
    for ln in lines:
        wsz[sizes[id(ln)]] += len("".join(sp.text for sp in ln.spans).strip())
    body = max(wsz.items(), key=lambda kv: kv[1])[0]
    left = min(ln.bbox[0] for ln in lines)
    caps = set()
    for ln in lines:
        t = "".join(sp.text for sp in ln.spans).strip()
        if t.isalpha() and len(t) <= 2 and sizes[id(ln)] >= 2 * body and ln.bbox[0] <= left + 1:
            caps.add(id(ln))
        # 괄호만 든 조각('( )', 12.6pt)도 기준으로 삼지 않는다: 본문(10pt) 두 줄이 모두 그 첨자로 붙어 낱말이 번갈아 섞였다
        # ('It can be easily shown …' + 'of PDFs that ∫𝒩(f)df = N.' → 'of ItPDFscan bethat …')
        elif t and all(c in BRACKET_MARKS or c in "□" or c.isspace() for c in t) and sizes[id(ln)] > body:
            caps.add(id(ln))
    top = max((v for k, v in sizes.items() if k not in caps), default=0)
    if not top:
        return lines
    mains = [ln for ln in lines if sizes[id(ln)] >= 0.95 * top and id(ln) not in caps]
    main_ids = {id(ln) for ln in mains}
    main_chars = {
        id(m): [xx for sp in m.spans if sp.text.strip() and sp.size >= 0.95 * top for xx in (sp.chars or ((sp.bbox[0], sp.bbox[2]),))]
        for m in mains
    }
    attach: dict[int, list] = collections.defaultdict(list)
    attached: set[int] = set()
    for ln in lines:
        s = sizes[id(ln)]
        if id(ln) in main_ids or not s or s > 0.86 * top:
            continue
        chars = len("".join(sp.text for sp in ln.spans).strip())
        if not chars or chars > 60:
            continue
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        cx = (ln.bbox[0] + ln.bbox[2]) / 2
        pieces = [pc for sp in ln.spans for pc in _split_words(sp) if pc.text.strip()]
        best, best_key = None, None
        for m in mains:
            ov = min(ln.bbox[3], m.bbox[3]) - max(ln.bbox[1], m.bbox[1])
            if ov <= 0.35 * h:
                continue
            # 첨자 조각이 본문 글자 위에 겹쳐 있으면 첨자가 아니라 위아래 다른 줄의 글자다
            bad = 0
            for pc in pieces:
                w = max(pc.bbox[2] - pc.bbox[0], 0.1)
                if any(min(pc.bbox[2], x1) - max(pc.bbox[0], x0) > max(1.2, 0.4 * w) for (x0, x1) in main_chars[id(m)]):
                    bad += 1
            if pieces and bad > 0.3 * len(pieces):
                continue
            inside = m.bbox[0] - 1 <= cx <= m.bbox[2] + 1
            hgap = 0.0 if inside else min(abs(cx - m.bbox[0]), abs(cx - m.bbox[2]))
            key = (0 if inside else 1, hgap, -ov)
            if best_key is None or key < best_key:
                best, best_key = m, key
        if best is not None:
            attach[id(best)].append(ln)
            attached.add(id(ln))
    # 첨자의 첨자(ψ_{α_i}의 i처럼 첨자 아래·위에 더 작게 붙은 글자)는 본문 줄과 거의 겹치지 않아 위에서 붙지 않는다.
    # 이미 붙은(또는 본문 줄 안의) 첨자 글자에 닿아 있으면 그 줄에 붙인다. 그대로 두면 다음 줄로 밀려 엉뚱한 자리에 끼어든다.
    for _ in range(2):
        for ln in lines:
            s = sizes[id(ln)]
            if id(ln) in main_ids or id(ln) in attached or not s or s > 0.86 * top:
                continue
            txt = "".join(sp.text for sp in ln.spans).strip()
            if not txt or len(txt) > 12:
                continue
            h = max(ln.bbox[3] - ln.bbox[1], 0.1)
            best = None
            for m in mains:
                for a in [m] + attach.get(id(m), []):
                    for sp in a.spans:
                        if not sp.text.strip() or sp.size > 0.86 * top:
                            continue
                        ov = min(ln.bbox[3], sp.bbox[3]) - max(ln.bbox[1], sp.bbox[1])
                        gap = max(sp.bbox[0] - ln.bbox[2], ln.bbox[0] - sp.bbox[2], 0.0)
                        if ov > 0.35 * h and gap <= 1.5:
                            best = m
                            break
                    if best is not None:
                        break
                if best is not None:
                    break
            if best is not None:
                attach[id(best)].append(ln)
                attached.add(id(ln))
    if not attached:
        return lines
    result = []
    for ln in lines:
        if id(ln) in attached:
            continue
        add = attach.get(id(ln))
        if not add:
            result.append(ln)
            continue
        # 본문 줄은 단어 조각으로 나누고, 첨자 조각을 x 위치에 맞춰 끼워 넣는다(Aᵀ A, x⁽¹⁾, x⁽²⁾ …)
        pieces = [pc for sp in ln.spans for pc in _split_words(sp)]
        extras = sorted((pc for a in add for sp in a.spans for pc in _split_words(sp) if pc.text.strip()), key=lambda pc: pc.bbox[0])
        for ex in extras:
            at = next((i for i, pc in enumerate(pieces) if (pc.bbox[0] + pc.bbox[2]) / 2 >= ex.bbox[0]), len(pieces))
            pieces.insert(at, ex)
        result.append(Line(bbox=_union([ln.bbox] + [a.bbox for a in add]), spans=pieces, dir=ln.dir))
    return result


def _split_words(sp: Span) -> list:
    """span을 단어/공백 조각으로 나눈다. 글자 위치(chars)가 있으면 정확한 x를 쓴다."""
    parts = [p for p in re.split(r"(\s+)", sp.text) if p]
    if len(parts) <= 1:
        return [sp]
    words = [p for p in parts if not p.isspace()]
    xs = list(sp.chars)
    exact = bool(xs) and sum(len(w) for w in words) == len(xs)
    out: list[Span] = []
    total = max(len(sp.text), 1)
    pos = ci = 0
    for part in parts:
        cs: tuple = ()
        if exact and not part.isspace():
            a, b = xs[ci][0], xs[ci + len(part) - 1][1]
            cs = tuple(xs[ci : ci + len(part)])
            ci += len(part)
        else:
            a = sp.bbox[0] + (sp.bbox[2] - sp.bbox[0]) * pos / total
            b = sp.bbox[0] + (sp.bbox[2] - sp.bbox[0]) * (pos + len(part)) / total
        pos += len(part)
        out.append(Span(part, sp.font, sp.size, sp.flags, (a, sp.bbox[1], b, sp.bbox[3]), sp.origin, color=sp.color, cxs=cs))
    if exact:
        # 공백 조각은 앞뒤 단어 사이로
        for i, pc in enumerate(out):
            if pc.text.isspace():
                a = out[i - 1].bbox[2] if i > 0 else sp.bbox[0]
                b = out[i + 1].bbox[0] if i + 1 < len(out) else sp.bbox[2]
                out[i] = Span(pc.text, pc.font, pc.size, pc.flags, (a, pc.bbox[1], max(a, b), pc.bbox[3]), pc.origin, color=pc.color)
    return out


# 글자 위·아래에 얹히는 표시(악센트·점·물결, 글자 정보 없는 확장 글꼴 기호): 아래 글자와 가로로 겹쳐도
# '다른 줄'의 증거가 아니다(q̇의 점, 𝑴̂의 모자가 따로 뽑혀 식이 줄 끝으로 밀려나던 문제).
_MARK_CHARS = set("˙¨ˆ˜¯`´ˇ˘˚˝¸")
_ACCENT_SOLO = set("˜¯ˆ˙¨ˇ˘")  # 번역문에서 뒤 글자에 합쳐 보여 줄 수 있는 악센트(frontend accents.ts와 같은 것들)


def _is_mark(ch: str, sp: Optional[Span] = None) -> bool:
    """악센트 표시인가. 글자 정보 없는 기호(□)는 키가 보통 글자 정도일 때만(큰 ∑·괄호 같은 확장 글꼴 기호는 아니다)."""
    o = ord(ch)
    if ch in _MARK_CHARS or 0x0300 <= o < 0x0370 or 0x20D0 <= o < 0x2100:
        return True
    if o == 0xFFFD or 0xE000 <= o <= 0xF8FF:
        return sp is None or (sp.bbox[3] - sp.bbox[1]) <= 1.6 * max(sp.size, 1.0)
    return False


def _line_char_xs(ln: Line, min_size: float = 0.0) -> list:
    out: list = []
    for sp in ln.spans:
        if not sp.text.strip() or sp.size < min_size:
            continue
        nonsp = [c for c in sp.text if not c.isspace()]
        if sp.chars and len(sp.chars) == len(nonsp):
            out.extend(xx for c, xx in zip(nonsp, sp.chars) if not _is_mark(c, sp))
        elif sp.chars:
            out.extend(sp.chars)
        elif not all(_is_mark(c, sp) for c in nonsp):
            out.append((sp.bbox[0], sp.bbox[2]))
    return out


# 큰 괄호·묶음 기호의 조각(위·가운데·아래): 이항계수 (M+p 위 p)처럼 두 줄 높이의 괄호는 조각마다 따로 뽑힌다
_DELIM_PIECES = set("⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭⎰⎱⎸⎹")


def _stack_delimiters(lines: list) -> list:
    """큰 괄호의 조각들이 각각 따로 '줄'로 뽑히면 위쪽 조각(⎛ ⎞)이 윗줄로 가서 식이 둘로 나뉘고 그림도 잘린다.
    같은 x에 위아래로 이어진 괄호 조각 줄들을 한 줄로 합친다(합친 줄은 식이 놓인 줄과 같은 행으로 들어간다)."""
    def pure(ln: Line) -> bool:
        t = "".join(sp.text for sp in ln.spans)
        nonsp = [c for c in t if not c.isspace()]
        return bool(nonsp) and all(c in _DELIM_PIECES for c in nonsp)

    frag = [i for i, ln in enumerate(lines) if pure(ln)]
    if len(frag) < 2:
        return lines
    parent = {i: i for i in frag}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a_i, i in enumerate(frag):
        a = lines[i].bbox
        for j in frag[a_i + 1 :]:
            b = lines[j].bbox
            if abs(a[0] - b[0]) > 1.2 or abs(a[2] - b[2]) > 1.2:
                continue
            gap = max(a[1], b[1]) - min(a[3], b[3])  # 음수면 겹침
            if gap <= 2.0:
                parent[find(j)] = find(i)
    groups: dict = collections.defaultdict(list)
    for i in frag:
        groups[find(i)].append(i)
    merged: dict = {}
    drop: set = set()
    for root, members in groups.items():
        if len(members) < 2:
            continue
        members.sort(key=lambda k: lines[k].bbox[1])
        spans = [sp for k in members for sp in lines[k].spans]
        merged[members[0]] = Line(bbox=_union([lines[k].bbox for k in members]), spans=spans, dir=lines[members[0]].dir)
        drop.update(members[1:])
    return [merged.get(i, ln) for i, ln in enumerate(lines) if i not in drop]


def _chars_overlap_x(a: Line, b: Line, body: float = 0.0) -> bool:
    """두 줄의 본문 크기 글자들이 가로로 실제로 겹치는지(글자 상자 기준, 좁은 쪽 폭의 40% 넘게).
    위·아래 첨자는 같은 x에 겹쳐 쓰이므로(Iˢ_d) 작은 글자는 비교하지 않는다. body: 영역의 본문 글자 크기
    (첨자가 많이 붙어 줄의 대표 크기가 첨자 크기가 된 줄끼리도 첨자를 비교하지 않도록)."""
    if min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0]) <= 0:
        return False
    min_size = 0.9 * max(_line_size(a), _line_size(b), body)
    bx = _line_char_xs(b, min_size)
    for x0, x1 in _line_char_xs(a, min_size):
        for y0, y1 in bx:
            ov = min(x1, y1) - max(x0, y0)
            if ov > 0.4 * max(0.5, min(x1 - x0, y1 - y0)):
                return True
    return False


def _seat_accent(pc: Span, mark: Span) -> Optional[Span]:
    """악센트를 조각 pc 안에서 가로로 겹치는 글자 바로 앞에 끼운 조각(겹치는 글자가 없거나 글자 위치를 모르면 None)"""
    xs = pc.cxs or pc.chars
    t = pc.text
    if len(xs) != len(t) or any(c.isspace() for c in t):
        return None
    cx = (mark.bbox[0] + mark.bbox[2]) / 2
    k = next((i for i, (x0, x1) in enumerate(xs) if x0 - 0.3 <= cx <= x1 + 0.3 and t[i].isalpha()), None)
    if k is None:
        return None
    xs = tuple(xs[:k]) + ((mark.bbox[0], mark.bbox[2]),) + tuple(xs[k:])
    return Span(t[:k] + mark.text.strip() + t[k:], pc.font, pc.size, pc.flags, _union([pc.bbox, mark.bbox]), pc.origin, chars=xs if pc.chars else (), color=pc.color, cxs=xs if pc.cxs else ())


def _merge_pieces(a: Line, b: Line) -> list:
    """같은 행의 두 줄을 단어 조각 단위로 x 위치에 맞게 섞는다(COV(𝒴)처럼 사이에 끼는 기호를 제자리에).
    각 줄 안의 순서는 그대로 둔다."""
    pa = [pc for sp in a.spans for pc in _split_words(sp)]
    pb = [pc for sp in b.spans for pc in _split_words(sp)]
    out: list = []
    i = j = 0
    while i < len(pa) and j < len(pb):
        # 글자 위에 얹힌 악센트(ˆ, ¯, ¨)는 조각 안의 제 글자 바로 앞에 끼운다: 조각의 가운데 x로만 견주면 글자 뒤로 가서
        # 다음 낱말의 첫 글자와 합쳐지거나('v̂ the' → 'vt̂he') 합쳐지지 못한다('Mq̈' → 'Mq¨')
        ma, mb = (pc.text.strip() in _ACCENT_SOLO for pc in (pa[i], pb[j]))
        if ma != mb:
            seated = _seat_accent(pb[j], pa[i]) if ma else _seat_accent(pa[i], pb[j])
            if seated is not None:
                if ma:
                    pb[j] = seated
                    i += 1
                else:
                    pa[i] = seated
                    j += 1
                continue
        ca = (pa[i].bbox[0] + pa[i].bbox[2]) / 2
        cb = (pb[j].bbox[0] + pb[j].bbox[2]) / 2
        if ca <= cb:
            out.append(pa[i])
            i += 1
        else:
            out.append(pb[j])
            j += 1
    return out + pa[i:] + pb[j:]


def _mark_line(ln: Line) -> bool:
    """악센트·글자 정보 없는 기호 몇 개(와 거기 붙은 작은 첨자 글자)만 든 줄인가"""
    top = max((sp.size for sp in ln.spans if sp.text.strip()), default=0.0)
    chars = [(c, sp) for sp in ln.spans for c in sp.text if not c.isspace()]
    marks = [c for c, sp in chars if _is_mark(c, sp)]
    others = [sp.size for c, sp in chars if not _is_mark(c, sp)]
    return 0 < len(marks) <= 4 and len(others) <= 6 and all(z < 0.75 * top for z in others)


def _accent_lines(lines: list) -> list:
    """악센트 줄: 본문 크기 글자가 모두 표시·□이고, 바로 아래(또는 위)의 글자에 가로로 겹쳐 얹힌 줄.
    (옆에 따로 선 큰 괄호처럼 겹치는 글자가 없거나 훨씬 큰 것은 아니다)"""
    out = []
    for c in lines:
        if not _mark_line(c):
            continue
        cx0, cx1 = c.bbox[0], c.bbox[2]
        w = max(cx1 - cx0, 0.5)
        h = max(c.bbox[3] - c.bbox[1], 0.1)
        cy = (c.bbox[1] + c.bbox[3]) / 2
        for l in lines:
            if l is c:
                continue
            lh = max(l.bbox[3] - l.bbox[1], 0.1)
            if h > 1.3 * lh:
                continue
            ov = min(l.bbox[3], c.bbox[3]) - max(l.bbox[1], c.bbox[1])
            ly = (l.bbox[1] + l.bbox[3]) / 2
            if ov <= 0.2 * h or abs(ly - cy) <= 0.08 * h:
                continue
            xs = [xx for sp in l.spans if sp.text.strip() for xx in (sp.chars or ((sp.bbox[0], sp.bbox[2]),))]
            if any(min(x1, cx1) - max(x0, cx0) > 0.3 * min(w, max(x1 - x0, 0.5)) for x0, x1 in xs):
                out.append(c)
                break
    return out


def _bracket_line(ln: Line) -> bool:
    """큰 괄호 한 글자에 작은 첨자 몇 글자만 붙은 줄(']ᵀ'): 괄호만 있는 줄처럼 붙어 있는 글자의 행에 붙인다
    (따로 행이 되면 윗줄 끝으로 가서 'q, ]ᵀ where q = [q₁ᵀ q₂ᵀ .'처럼 식이 갈렸다)"""
    top = max((sp.size for sp in ln.spans if sp.text.strip()), default=0.0)
    big = "".join(sp.text for sp in ln.spans if sp.size >= 0.8 * top).replace(" ", "")
    small = "".join(sp.text for sp in ln.spans if sp.size < 0.8 * top).replace(" ", "")
    return len(big) == 1 and big in BRACKET_MARKS and 1 <= len(small) <= 3


def _order_lines(lines: list) -> list:
    """영역 안의 줄을 읽기 순서로: 세로로 반 이상 겹치는 줄은 같은 행으로 보고 왼쪽부터 잇는다.

    MuPDF는 첨자 때문에 한 줄을 여러 '줄'로 나누기도 하는데(…of AᵀA | and AAᵀ are equal), 높이 중심만으로
    정렬하면 뒤쪽 조각이 앞으로 오는 일이 생긴다. 같은 행의 조각은 하나의 줄로 합쳐 조립한다."""
    if len(lines) < 2:
        return lines
    rows: list[list] = []  # [기준 줄 y0, 기준 줄 y1, [lines]] — 기준 줄(처음 들어온 줄)의 높이로만 비교한다
    # 악센트·글자 정보 없는 기호만 든 줄(모자 기호, 필기체 □ 등)은 위로 솟아 있어 행의 기준이 되면 같은 행의
    # 글자가 다른 행으로 밀려난다. 보통 줄로 행을 먼저 만들고, 이런 줄은 나중에 가장 많이 겹치는 행에 붙인다.
    marks = _accent_lines(lines)
    # 따로 뽑힌 기호 한두 글자('{', '=', '(')도 마찬가지다: 확장 글꼴의 괄호는 글자 상자가 제 줄보다 위로 치우쳐 있어 먼저
    # 처리하면 윗줄에 붙는다('… inputs 𝒳' 다음 줄의 '= {x(1), …}'에서 '{'가 윗줄 맨 앞으로 가 '{In application …'이 되던 것)
    seen = {id(ln) for ln in marks}
    for ln in lines:
        t = "".join(sp.text for sp in ln.spans).replace(" ", "")
        if id(ln) not in seen and ((1 <= len(t) <= 2 and not any(c.isalnum() for c in t)) or _bracket_line(ln)):
            marks.append(ln)
    if len(marks) == len(lines):
        marks = []
    mark_ids = {id(ln) for ln in marks}
    # 영역의 본문 글자 크기(글자 수가 가장 많은 크기)
    wsz = collections.Counter()
    for ln in lines:
        for sp in ln.spans:
            n = len(sp.text.strip())
            if n:
                wsz[round(sp.size, 1)] += n
    body = max(wsz.items(), key=lambda kv: (kv[1], kv[0]))[0] if wsz else 0.0
    plain = sorted((l for l in lines if id(l) not in mark_ids), key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
    mid_h = sorted(l.bbox[3] - l.bbox[1] for l in plain)[len(plain) // 2] if plain else 0.0
    for k, ln in enumerate(plain):
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        # 큰 기호(확장 글꼴의 ⟨⟩, 괄호) 때문에 위로 늘어난 조각은 윗행과 반쯤 겹쳐도, 기준선이 같은 다음 줄의 행이다
        # ('basis functions ⟨Ψᵢ²(ξ)⟩.'의 ⟨Ψ²(ξ)⟩ 조각이 윗줄 'squared gPC coefficients' 뒤로 가던 것)
        lsz, lb = _line_main(ln.spans)
        later = 0.86 * body <= lsz < 1.5 * body and h >= 1.25 * mid_h and any(abs(_line_main(o.spans)[1] - lb) < 0.15 * lsz for o in plain[k + 1 : k + 4])
        for row in reversed(rows[-3:]):
            ov = min(ln.bbox[3], row[1]) - max(ln.bbox[1], row[0])
            if ov < 0.5 * min(h, max(row[1] - row[0], 0.1)):
                continue
            if later and all(abs((m := _line_main(o.spans))[0] - lsz) < 0.2 * lsz and abs(m[1] - lb) > 0.3 * lsz for o in row[2]):
                continue
            # 같은 행의 다른 조각과 글자가 가로로 겹치면 다른 줄이다(첫 글자를 크게 쓴 문단 등)
            if any(_chars_overlap_x(ln, o, body) for o in row[2]):
                continue
            row[2].append(ln)
            break
        else:
            above = next((row for row in reversed(rows[-3:]) if _under_numerator(ln, row[2], body, plain[k + 1 : k + 4])), None)
            if above is not None:
                above[2].append(ln)
            else:
                rows.append([ln.bbox[1], ln.bbox[3], [ln]])
    # 높은 괄호·위첨자 조각(']ᵀ')이 먼저 들어와 행의 기준이 되면, 같은 줄의 나머지 조각은 그 낮은 기준과 덜 겹쳐 다른 행으로 떨어진다
    # (한 줄의 수식이 두 토막으로 갈려 글자 순서가 뒤섞인다): 행 전체 높이끼리 서로 반 넘게 겹치고 글자가 가로로 겹치지 않는 이웃 행은 합친다
    k = 0
    while k + 1 < len(rows):
        a, b = rows[k][2], rows[k + 1][2]
        a0, a1, b0, b1 = min(l.bbox[1] for l in a), max(l.bbox[3] for l in a), min(l.bbox[1] for l in b), max(l.bbox[3] for l in b)
        # (기준선이 같은 줄끼리도 한 행이다: 두 줄로 쌓인 벡터 'q = [q_s; q_f]'의 윗행 조각이 기준이 되어 'q ='가 떨어져 나가던 것)
        same_base = any(abs(_line_main(x.spans)[1] - _line_main(y.spans)[1]) < 0.6 for x in a for y in b)
        if (same_base or min(a1, b1) - max(a0, b0) >= 0.5 * max(a1 - a0, b1 - b0, 0.1)) and not any(_chars_overlap_x(x, y, body) for x in a for y in b):
            a.extend(b)
            rows.pop(k + 1)
        else:
            k += 1
    for ln in sorted(marks, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])):
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        best, best_r = None, 0.0
        is_brk = _line_text(ln) in BRACKET_MARKS or _bracket_line(ln)
        is_op = _line_text(ln).strip() in ("+", "−", "-", "=", "×", "±", "∓", "·", "<", ">", "≤", "≥", "≈")
        for row in rows:
            ov = min(ln.bbox[3], row[1]) - max(ln.bbox[1], row[0])
            r = ov / min(h, max(row[1] - row[0], 0.1))
            # 따로 뽑힌 본문 크기 연산 기호는, 기준 줄(처음 들어온 줄)이 작은 첨자 조각이면 본문 크기 줄들의 높이로도 잰다
            # (위첨자 '⁽¹⁾'가 기준이 되어 'Y⁽¹⁾ + Y⁽²⁾'의 '+'가 그 행과 덜 겹쳐 줄 끝으로 밀리던 것. 괄호·쉼표는 첨자 행의 것일 수 있어 그대로)
            if is_op and _line_size(ln) >= 0.86 * body > _line_size(row[2][0]) and (big := [l.bbox for l in row[2] if _line_size(l) >= 0.86 * body]):
                r0, r1 = min(b[1] for b in big), max(b[3] for b in big)
                r = max(r, (min(ln.bbox[3], r1) - max(ln.bbox[1], r0)) / min(h, max(r1 - r0, 0.1)))
            # 괄호가 그 행의 글자에 바로 붙어 있으면 조금만 겹쳐도 그 행이다(큰 대괄호 '[Ū_k(x, y) − 1.5σ_U, …]'의 글자 상자는 위로 치우쳐 덜 겹친다)
            touching = is_brk and any(abs(l.bbox[0] - ln.bbox[2]) < 1.0 or abs(ln.bbox[0] - l.bbox[2]) < 1.0 for l in row[2])
            if r <= (0.0 if touching else 0.3) or r <= best_r:
                continue
            # 행의 글자들과 가로로 너무 멀면(다른 단) 붙이지 않는다
            size = max((sp.size for l in row[2] for sp in l.spans), default=10.0)
            x0 = min(l.bbox[0] for l in row[2])
            x1 = max(l.bbox[2] for l in row[2])
            if ln.bbox[0] > x1 + 3.0 * size or ln.bbox[2] < x0 - 3.0 * size:
                continue
            # 괄호는 그 행의 글자와 가로로 겹치면 그 행이 아니다: 큰 괄호의 글자 상자는 그림보다 위로 치우쳐 윗줄과 더 겹친다
            # ('… orthogonal basis.' 아랫줄의 'ξ̂ = {ξ̂₁, …}'에서 '{'·'}'가 윗줄로 가던 것). 악센트는 글자 위에 얹히므로 보지 않는다
            if is_brk and any(_chars_overlap_x(ln, o, body) for o in row[2]):
                continue
            best, best_r = row, r
        if best is not None:
            best[2].append(ln)
        else:
            rows.append([ln.bbox[1], ln.bbox[3], [ln]])
    rows.sort(key=lambda r: ((r[0] + r[1]) / 2, min(l.bbox[0] for l in r[2])))
    out = []
    for _, _, rl in rows:
        rl.sort(key=lambda l: l.bbox[0])
        if len(rl) == 1:
            out.append(rl[0])
            continue
        # 같은 행이라도 사이가 크게 벌어져 있으면(표의 칸 등) 따로 둔다
        size = max((sp.size for l in rl for sp in l.spans), default=10.0)
        cur = rl[0]
        for nxt in rl[1:]:
            if nxt.bbox[0] - cur.bbox[2] < 3.0 * size and abs(nxt.dir[0] - cur.dir[0]) < 0.1:
                cur = Line(bbox=_union([cur.bbox, nxt.bbox]), spans=_merge_pieces(cur, nxt), dir=cur.dir)
            else:
                out.append(cur)
                cur = nxt
        out.append(cur)
    return out


# 괄호와 근호: 글꼴이 알려 주는 상자가 실제 그림과 어긋나기 쉬워(큰 괄호·근호는 아래로 길다) 실제 글자 모양 상자로 재고, 붙어 있는 글자의 줄에 붙인다
BRACKET_MARKS = set("()[]{}⟨⟩⎧⎨⎩⎫⎬⎭⎡⎣⎤⎦⎛⎝⎞⎠⎢⎥⎜⎟⎪√")


def _arrange(lines: list) -> list:
    """원래 줄(raw)을 영역의 줄로: 괄호 쌓기·첨자 줄 합치기·읽는 차례"""
    return _order_lines(_merge_script_lines(_stack_delimiters(list(lines))))


def _drop_radical_bars(lines: list) -> list:
    """근호의 윗줄을 뺀다: 확장 글꼴(Elsevier AdvP4C4E46 등)은 √ 위 가로줄을 아주 좁은 조각 글자('f', '#')를 이어 그려,
    글자로 두면 'ff] ff] ff'가 찍히고 √와 근호 안 글자가 다른 줄로 갈린다. √ 오른쪽 끝에서 이어지는, 글자 폭이 0.22배(글자 크기)
    이하인 조각만 뺀다(근호 안의 보통 글자는 그보다 넓다)."""
    roots = [sp.bbox for ln in lines for sp in ln.spans if sp.text.strip() == "√"]
    if not roots:
        return lines
    narrow = lambda sp: bool(sp.text.strip()) and len(sp.chars) == len(sp.text.replace(" ", "")) and all(x1 - x0 <= 0.22 * sp.size for x0, x1 in sp.chars)  # noqa: E731
    ends = [[r[2], r] for r in roots]
    drop = set()
    for sp in sorted((sp for ln in lines for sp in ln.spans if narrow(sp)), key=lambda sp: sp.bbox[0]):
        for e in ends:
            r = e[1]
            ov = min(sp.bbox[3], r[3]) - max(sp.bbox[1], r[1])
            if abs(sp.bbox[0] - e[0]) <= 1.0 and ov >= 0.5 * min(sp.bbox[3] - sp.bbox[1], r[3] - r[1]):
                drop.add(id(sp))
                e[0] = max(e[0], sp.bbox[2])
                break
    if not drop:
        return lines
    out = []
    for ln in lines:
        keep = [sp for sp in ln.spans if id(sp) not in drop]
        if len(keep) == len(ln.spans):
            out.append(ln)
        elif keep and "".join(sp.text for sp in keep).strip():
            out.append(Line(bbox=_union([sp.bbox for sp in keep]), spans=keep, dir=ln.dir))
    return out


def _under_numerator(ln: Line, row: list, body: float, nxt: list) -> bool:
    """문장 속 분수·이항계수의 아랫단: 짧은 조각 줄이 본문 기준선보다 내려가 있고, 바로 위에 기준선보다 올라간 글자들(윗단)이
    가로로 겹쳐 있다('∂Ŷ / ∂p_i', '(d+p over p)'). 윗행과 세로로 덜 겹쳐 따로 행이 되면 다음 줄 앞이나 문단 끝에 붙어 윗단만 남는다.
    다음 줄과 반 넘게 겹치는 조각(다음 줄의 위첨자)은 아니다"""
    t = _line_text(ln)
    if not t or len(t) > 12 or re.search(r"[A-Za-z]{3}", t):
        return False
    w, h = max(ln.bbox[2] - ln.bbox[0], 0.1), ln.bbox[3] - ln.bbox[1]
    if any(min(ln.bbox[3], o.bbox[3]) - max(ln.bbox[1], o.bbox[1]) >= 0.5 * min(h, o.bbox[3] - o.bbox[1]) for o in nxt):
        return False
    base = _line_main(max(row, key=lambda l: len(_line_text(l))).spans)[1]
    if _line_main(ln.spans)[1] <= base + 0.2 * body:
        return False
    above = sorted((sp.bbox[0], sp.bbox[2]) for l in row for sp in l.spans
                   if sp.text.strip() and sp.origin[1] < base - 0.2 * body and -0.5 * sp.size <= ln.bbox[1] - sp.bbox[3] <= h)
    runs: list = []
    for a, b in above:
        if runs and a - runs[-1][1] < 0.5:
            runs[-1][1] = max(runs[-1][1], b)
        else:
            runs.append([a, b])
    return any(min(b, ln.bbox[2]) - max(a, ln.bbox[0]) >= 0.6 * w for a, b in runs)


_EQNUM_ONLY_RE = re.compile(r"^\(\s*(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,3})*[a-z]?\s*\)$")


def _line_text(ln: Line) -> str:
    return "".join(sp.text for sp in ln.spans).strip()


def _is_fragment(ln: Line) -> bool:
    """글자 몇 개뿐인 줄: 큰 괄호·적분 기호의 조각('(', '⎡', '∫', 글자 정보 없는 □)이나 따로 놓인 식 번호 '(4)'"""
    t = _line_text(ln)
    core = re.sub(r"\s+", "", t)
    return bool(core) and ((len(core) <= 4 and not re.search(r"[A-Za-z가-힣]{2}", core)) or bool(_EQNUM_ONLY_RE.match(t)))


def _place_fragments(orphans: list, boxes: list, W: float) -> list:
    """어느 영역에도 반 넘게 들지 못한 조각 줄을 제 영역에 넣는다(남은 줄을 돌려준다).

    큰 괄호·적분 기호는 글꼴이 알려 주는 글자 상자가 실제 그림보다 위에 있고, 레이아웃 모델의 영역은 그림에 꼭 맞아서
    조각이 영역 밖으로 반 넘게 나간다. 그대로 두면 '('·'⎤' 같은 조각이 따로 문단이 되거나 앞 문단 끝에 붙는다.
    조각은 걸쳐 있는 영역 중 수식 영역(없으면 가장 많이 걸친 영역)에 넣고, 걸친 곳이 없으면 바로 옆·위아래에 닿은 수식 영역에 넣는다.
    식 번호는 같은 높이의 수식 영역(같은 단)에 넣는다."""
    rest = []
    for ln in orphans:
        if not _is_fragment(ln):
            rest.append(ln)
            continue
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        fs = max((sp.size for sp in ln.spans), default=10.0)
        hit = [(_inter(ln.bbox, bx.bbox), bx) for bx in boxes if _inter(ln.bbox, bx.bbox) > 0]
        formulas = [x for x in hit if x[1].cls == "formula"]
        best = max(formulas or hit, key=lambda x: x[0])[1] if hit else None
        if best is None:
            number = bool(_EQNUM_ONLY_RE.match(_line_text(ln)))
            near = None
            for bx in boxes:
                if bx.cls != "formula":
                    continue
                vov = min(ln.bbox[3], bx.bbox[3]) - max(ln.bbox[1], bx.bbox[1])
                hgap = max(bx.bbox[0] - ln.bbox[2], ln.bbox[0] - bx.bbox[2], 0.0)
                vgap = max(bx.bbox[1] - ln.bbox[3], ln.bbox[1] - bx.bbox[3], 0.0)
                beside = vov >= 0.5 * min(h, bx.bbox[3] - bx.bbox[1]) and hgap <= (0.5 * W if number else 2.0 * fs)
                touching = hgap == 0.0 and vgap <= 0.5 * fs and not number
                if (beside or touching) and (near is None or hgap + vgap < near[0]):
                    near = (hgap + vgap, bx)
            best = near[1] if near else None
        if best is None:
            rest.append(ln)
        else:
            best.lines.append(ln)
    return rest


def _join_formula_numbers(boxes: list, W: float) -> None:
    """식 번호만 든 수식 영역('(4)')을 같은 높이의 왼쪽 수식 영역에 합친다. 레이아웃 모델이 식과 번호를 따로 잡으면
    식에는 번호가 없고 번호는 빈 수식이 되어, 본문의 'Eq. (4)'가 갈 곳을 찾지 못한다."""
    # 쪽 맨 위의 식은 번호가 머리말로 잡히기도 한다: 번호만 든 영역은 종류와 상관없이, 같은 높이 왼쪽에 식이 있으면 그 식의 번호다
    for nb in [b for b in boxes if b.cls not in ("picture", "table") and b.lines and all(_EQNUM_ONLY_RE.match(_line_text(l)) for l in b.lines)]:
        h = max(nb.bbox[3] - nb.bbox[1], 0.1)
        best = None
        for bx in boxes:
            if bx is nb or bx.cls != "formula" or not bx.lines or bx.bbox[0] >= nb.bbox[0]:
                continue
            vov = min(nb.bbox[3], bx.bbox[3]) - max(nb.bbox[1], bx.bbox[1])
            gap = nb.bbox[0] - bx.bbox[2]
            if vov < 0.5 * min(h, bx.bbox[3] - bx.bbox[1]) or (best is not None and gap >= best[0]):
                continue
            # 식과 번호 사이에 다른 글 영역이 끼어 있으면(두 단 쪽에서 옆 단의 식) 그 식의 번호가 아니다
            between = [
                o for o in boxes
                if o is not bx and o is not nb and o.lines and o.bbox[0] >= bx.bbox[2] - 2 and o.bbox[2] <= nb.bbox[0] + 2
                and min(nb.bbox[3], o.bbox[3]) - max(nb.bbox[1], o.bbox[1]) > 0
            ]
            if not between:
                best = (gap, bx)
        if best is None:
            # 식이 글 영역의 한 줄로 잡힌 경우: 같은 높이의 줄이 있는 글 영역에 번호를 넣는다(그 행이 번호 붙은 식으로 떼어진다)
            for bx in boxes:
                if bx.cls != "text" or bx.bbox[0] >= nb.bbox[0] or nb.bbox[0] - bx.bbox[2] > 0.5 * W:
                    continue
                rows = [l for l in bx.lines if min(nb.bbox[3], l.bbox[3]) - max(nb.bbox[1], l.bbox[1]) >= 0.5 * min(h, l.bbox[3] - l.bbox[1]) and l.bbox[2] <= nb.bbox[0]]
                # 그 줄이 번호를 붙였을 때 번호 붙은 식 행이 될 때만(보통 글 줄 옆의 번호는 아니다)
                if rows and _display_row(rows + nb.lines, nb.bbox[2])[0] and (best is None or nb.bbox[0] - bx.bbox[2] < best[0]):
                    best = (nb.bbox[0] - bx.bbox[2], bx)
        if best is None:
            continue
        bx = best[1]
        bx.lines += nb.lines
        bx.bbox = _union([bx.bbox, nb.bbox])
        boxes.remove(nb)


def _join_row_tails(boxes: list) -> None:
    """한 줄이 두 영역으로 갈려 잡힌 것을 잇는다: 한 줄짜리 글 영역이 왼쪽 글 영역의 어느 줄과 같은 높이에서 바로 이어지면
    (사이가 글자 크기의 0.6배 안, 단 사이 간격보다 좁다) 그 줄의 뒷부분이다. 따로 두면 뒷부분이 문단 끝에 가서 붙는다."""
    for tail in [b for b in boxes if b.cls == "text" and len(b.lines) == 1]:
        ln = tail.lines[0]
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        fs = max((sp.size for sp in ln.spans), default=10.0)
        for bx in boxes:
            if bx is tail or bx.cls != "text" or len(bx.lines) < 2:
                continue
            head = [
                l for l in bx.lines
                if min(ln.bbox[3], l.bbox[3]) - max(ln.bbox[1], l.bbox[1]) >= 0.7 * min(h, l.bbox[3] - l.bbox[1])
                and l.bbox[0] < ln.bbox[0] and -1.5 * fs <= ln.bbox[0] - l.bbox[2] <= 0.6 * fs
            ]
            if head:
                bx.lines.append(ln)
                bx.bbox = _union([bx.bbox, ln.bbox])
                boxes.remove(tail)
                break


def _page_gutter(pr) -> Optional[tuple]:
    """두 단 쪽의 단 사이 빈 띠 (왼쪽 단 오른쪽 끝, 오른쪽 단 왼쪽 끝): 한 단짜리 글 영역(세 줄 이상)들에서 구한다. 없으면 None"""
    mid = pr.width / 2
    lefts, rights = [], []
    for b in pr.boxes:
        if b.cls in ("text", "list-item") and len(b.lines) >= 3 and b.bbox[2] - b.bbox[0] < 0.55 * pr.width:
            if b.bbox[2] <= mid + 0.03 * pr.width and b.bbox[0] + b.bbox[2] < 2 * mid:
                lefts.append(b.bbox[2])
            elif b.bbox[0] >= mid - 0.03 * pr.width and b.bbox[0] + b.bbox[2] > 2 * mid:
                rights.append(b.bbox[0])
    if not lefts or not rights:
        return None
    g0, g1 = statistics.median(lefts), statistics.median(rights)
    return (g0, g1) if g1 - g0 >= 4 else None


def _gutters(pages: list) -> tuple[list, list]:
    """쪽마다의 단 사이 빈 띠(없으면 None)와, 여러 쪽에서 흔한 빈 띠들(많은 차례): 빈 띠가 없는 쪽은 흔한 것을 쓴다"""
    own = [_page_gutter(pr) for pr in pages]
    seen = collections.Counter((round(g[0]), round(g[1])) for g in own if g)
    return own, [g for g, _n in seen.most_common()]


EQNUM_LINE_RE = re.compile(r"\(\s*[A-Z]?\d{1,3}[a-z]?\s*\)$")


def _split_cross_column(pages: list) -> None:
    """두 단 논문에서 두 단에 걸쳐 잡힌 영역(왼쪽 단의 식 + 오른쪽 단의 문단)을 단별로 나눈다. 그대로 두면 같은 높이의
    왼쪽 식 줄과 오른쪽 글 줄이 한 행으로 섞이고, 문단이 수식 그림 속에 영어로 남는다.
    단 사이 빈 띠는 그 쪽의 한 단짜리 글 영역들에서 구하고, 그 쪽에 없으면 같은 문서의 다른 쪽 것을 쓴다(홀·짝수 쪽은 여백이 다를 수 있다).
    영역의 모든 줄이 빈 띠의 왼쪽 아니면 오른쪽에 온전히 있고, 어느 한쪽에 문장 줄이 있을 때만 나눈다
    (두 단에 걸친 줄이 하나라도 있거나 쪽 폭 전체를 쓰는 식이면 그대로)."""
    own, common = _gutters(pages)
    if not common:
        return
    for pr, mine in zip(pages, own):
        W = pr.width
        out: list = []
        new: list = []
        changed = False
        for bx in pr.boxes:
            parts = None
            if bx.cls not in ("picture", "table", "page-header", "page-footer") and len(bx.raw) >= 2:
                for g0, g1 in ([mine] if mine else common):
                    if not (bx.bbox[0] < g0 - 0.1 * W and bx.bbox[2] > g1 + 0.1 * W):
                        continue
                    left = [ln for ln in bx.raw if ln.bbox[2] <= g0 + 2]
                    right = [ln for ln in bx.raw if ln.bbox[0] >= g1 - 2]
                    # 문장 줄이 없어도 양쪽에 저마다 식 번호가 있으면 두 단의 서로 다른 식이다(왼쪽 식 (28)과 오른쪽 식 (34)가 한 수식 영역으로
                    # 잡혀 오른쪽 식 위아래의 문장 조각이 한 문단으로 이어지고 번역이 줄 수대로 문장 가운데서 잘리던 것)
                    # (한쪽 식의 나머지 줄이 같은 단 바로 아래의 다른 수식 영역으로 잡혔으면 그 영역의 번호까지 본다)
                    def numbered(part):
                        u = _union([ln.bbox for ln in part])
                        near = [o for o in pr.boxes if o is not bx and o.cls == "formula" and o.raw
                                and (o.bbox[2] <= g0 + 2 or o.bbox[0] >= g1 - 2) == (u[2] <= g0 + 2 or u[0] >= g1 - 2)
                                and min(o.bbox[2], u[2]) > max(o.bbox[0], u[0]) and -2 <= o.bbox[1] - u[3] <= 12]
                        return any(EQNUM_LINE_RE.match(" ".join(sp.text for sp in ln.spans).strip()) for ln in part + [l for o in near for l in o.raw])
                    if left and right and len(left) + len(right) == len(bx.raw) and (
                        any(_row_prose_stats([ln])[1] >= 3 for ln in bx.raw) or (bx.cls == "formula" and numbered(left) and numbered(right))
                    ):
                        parts = (left, right)
                        break
            if parts is None:
                out.append(bx)
                continue
            for part in parts:
                nb = Box(page=bx.page, bbox=_union([ln.bbox for ln in part]), cls=bx.cls, level=bx.level, raw=part)
                nb.lines = _arrange(part)
                out.append(nb)
                new.append(nb)
            changed = True
        if changed:
            # 나눈 조각은 제 단 안에서 높이 차례 자리로(모델은 넓은 영역의 자리에 두었다: 오른쪽 단의 식이 그 위 문단보다 앞에 오면
            # 식 위아래의 문장 조각이 한 문단으로 이어진다)
            for nb in new:
                cy = (nb.bbox[1] + nb.bbox[3]) / 2
                same = [o for o in out if o is not nb and o.cls not in ("page-header", "page-footer")
                        and min(o.bbox[2], nb.bbox[2]) - max(o.bbox[0], nb.bbox[0]) > 0.5 * min(o.bbox[2] - o.bbox[0], nb.bbox[2] - nb.bbox[0])
                        and o.bbox[2] - o.bbox[0] < 0.6 * W]
                below = [o for o in same if (o.bbox[1] + o.bbox[3]) / 2 > cy]
                if below:
                    out.remove(nb)
                    out.insert(min(out.index(o) for o in below), nb)
            _fix_column_order(out, W)
            pr.boxes = out


def _fix_column_order(boxes: list, W: float) -> None:
    """두 단 쪽의 읽기 순서 바로잡기: 레이아웃 모델이 왼쪽 단의 아래쪽 영역을 오른쪽 단 뒤로 보내는 일이 있다
    (왼쪽 단 맨 아래에서 시작한 문단이 오른쪽 단 위로 이어지지 못하고, 절 순서도 뒤바뀐다).

    세 가지 차례를 견준다. (가) 모델이 준 차례, (나) 두 단에 걸친 '글'(한 단짜리 제목·초록 등)이 가르는 띠마다 왼쪽 단 → 오른쪽 단
    (두 단에 걸친 그림·표·알고리즘 상자는 띠를 가르지 않는다: 글은 그 위아래로 왼쪽 단을 다 읽고 오른쪽 단으로 간다),
    (다) 두 단에 걸친 모든 영역이 가르는 띠마다 왼쪽 → 오른쪽.
    이어지는 본문 영역 사이의 이음매를 본다: 끝나지 않은 문장 뒤에 소문자로 시작하는 글이 오면 잘 이어진 것(+1),
    끝나지 않은 문장 뒤에 소제목·대문자 시작이 오거나 끝난 문장 뒤에 소문자 시작이 오면 끊긴 것(−1).
    점수가 가장 높은 차례를 쓰고, 같으면 (나), (다), (가) 순이다. 단 안의 차례와 넓은 영역·머리말의 자리는 모델이 준 그대로 둔다."""
    mid = W / 2
    TEXT = ("text", "list-item", "orphan", "section-header", "title")

    def side(bx: Box) -> str:
        if bx.cls in ("page-header", "page-footer"):
            return ""
        x0, _y0, x1, _y1 = bx.bbox
        if x0 <= mid - 0.15 * W and x1 >= mid + 0.15 * W:
            return "W"
        if x1 - x0 < 0.55 * W and x1 <= mid + 0.03 * W and x0 + x1 < 2 * mid:
            return "L"
        if x1 - x0 < 0.55 * W and x0 >= mid - 0.03 * W and x0 + x1 > 2 * mid:
            return "R"
        return ""

    def ends(bx: Box):
        lines = sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
        return _line_text(lines[0]), _line_text(lines[-1])

    def seam(a: Box, b: Box) -> int:
        if "formula" in (a.cls, b.cls):
            return 0
        done = a.cls in ("section-header", "title") or bool(TERMINAL_RE.search(ends(a)[1]))
        head = b.cls in ("section-header", "title")
        lower = not head and bool(re.match(r"[a-z(,;]", ends(b)[0]))
        if done:
            return -1 if lower else 0  # 끝난 문장 뒤의 새 문장·소제목은 어느 차례에서나 있을 수 있어 증거가 아니다
        # 한글은 대소문자가 없다: 끝나지 않은 문장 뒤 한글로 시작하는 글은 이어짐('… 조건수는 K = 13' | '까지 8.9로 유지되다가 …')
        return 1 if lower or (not head and re.match(r"[가-힣]", ends(b)[0])) else -1

    def score(order: list) -> int:
        flow = [bx for bx in order if bx.lines and (bx.cls in TEXT or bx.cls == "formula") and side(bx)]
        return sum(seam(x, y) for x, y in zip(flow, flow[1:]))

    sides = [side(b) for b in boxes]
    # 오른쪽 단 글의 왼쪽 끝을 넘어 들어간 '왼쪽' 영역은 두 단에 걸친 것이다: 쪽 아래 넓은 표(TABLE IV와 Step 줄들)의 이름표·첫 줄이
    # 짧아 왼쪽 단으로 보이면, 오른쪽 단 맨 위 글(앞 쪽에서 이어지는 문장)이 표 줄들 사이로 끼어 앞 문장과 잇지 못한다
    rx0 = min((b.bbox[0] for b, sd in zip(boxes, sides) if sd == "R" and b.cls in TEXT and len(b.lines) >= 3), default=None)
    if rx0 is not None:
        sides = ["W" if sd == "L" and b.bbox[2] > rx0 + 2 else sd for b, sd in zip(boxes, sides)]

    def arrange(cut_boxes: list) -> list:
        cuts = sorted((b.bbox[1] + b.bbox[3]) / 2 for b in cut_boxes)
        out = list(boxes)
        bands: dict = collections.defaultdict(list)
        for i, (b, sd) in enumerate(zip(boxes, sides)):
            if sd in ("L", "R"):
                y = (b.bbox[1] + b.bbox[3]) / 2
                bands[sum(1 for c in cuts if c < y)].append(i)
        for idxs in bands.values():
            left = [i for i in idxs if sides[i] == "L"]
            right = [i for i in idxs if sides[i] == "R"]
            # 두 단 글이 실제로 있는 띠만(양쪽에 글 줄이 세 줄 이상)
            if min(sum(len(boxes[i].lines) for i in left), sum(len(boxes[i].lines) for i in right)) < 3 or max(left) < min(right):
                continue
            for slot, i in zip(idxs, left + right):
                out[slot] = boxes[i]
        return out

    wide = [b for b, sd in zip(boxes, sides) if sd == "W"]
    by_text = arrange([b for b in wide if b.cls in TEXT and b.lines])
    by_all = arrange(wide)
    best = max((by_text, by_all, list(boxes)), key=score)  # 점수가 같으면 앞의 것
    boxes[:] = best


# ---------------------------------------------------------------------------
# 내 레이아웃 모델 길(engine="own", 6단계): 모델 + 글 규칙(layout_model.py)이 정한 블록과 종류를 그대로 쓰고,
# 옛 모델의 실수를 메우던 규칙은 OWN_STEPS로 고른 것만 부른다. 옛 길(pymupdf)은 이 함수들을 부르지 않는다.
# ---------------------------------------------------------------------------

OWN_CLS = {"heading": "section-header", "list": "list-item", "figure": "picture", "header": "page-header", "footer": "page-footer",
           }  # 내 모델 종류 → cls(옛 이름이 있으면 그 이름). 목차(index)·기호 목록(symbols)은 제 종류로, 번역하지 않음(약속 18·19)
# 내 모델 길에서도 부를 옛 규칙(확인 2, 2026-12-07: 하나씩 켜 보고 dev·lib58 점수가 오른 것만): 1~2쪽 출판 정보·키워드 등(meta),
# 쪽마다 되풀이되는 머리말·꼬리말(repeats), 1쪽 머리(front), 목록 항목 나누기(items). _fix_column_order(colfix)·수식 가르기(formula)·
# 본문 보정(fixes)·그림 속 글(figtext)·참고문헌 절(refs)은 깎았고, 나머지(indent·vertical·capfig·capsplit·grow·mono)는 그대로였다
# 2026-12-08 사용자가 새 논문에서 찾은 것: 알고리즘 상자 하나로(algo), 안 든 줄을 식·본문으로(loose)
OWN_STEPS: set = {"meta", "repeats", "front", "items", "algo", "loose"}


DEFAULT_ENGINE = os.environ.get("PAPERLENS_LAYOUT", "own")  # 새 논문을 분석할 엔진(own = 내 모델, 관문 3 통과 2026-12-08부터 기본 / pymupdf = 옛 모델)


def engine_for(old: Optional[dict]) -> str:
    """이 논문을 분석할 엔진: 처음이면 기본 엔진, 예전 분석 결과가 있으면 그때 쓴 엔진(layout 기록이 없으면 지금 모델).
    그래서 한 논문 안에서 두 모델의 결과가 섞이지 않고(merge_layout도 같은 엔진의 결과끼리), 기본값을 바꿔도 이미 번역한 논문은 그대로다."""
    return DEFAULT_ENGINE if not old else (old.get("layout") or {}).get("engine", "pymupdf")


def analyze_for(path: str, old: Optional[dict], progress=None, cancelled=None) -> Optional[dict]:
    """engine_for(old)로 분석한다. 내 모델 길이 실패하면(모델 파일 없음·깨짐 등) 새 논문은 지금 모델로 다시 하고(결과에 layout이 없어
    지금 모델로 기록됨), 이미 내 모델로 분석한 논문은 None: 다시 분석하지 않고 그대로 둔다(지금 모델로 바뀌면 번역이 버려진다)."""
    engine = engine_for(old)
    # 내 모델로 분석했던 논문은 그때의 판으로(그 판이 layout.json에 없거나 파일이 없으면 아래에서 None: 그대로 둔다)
    model = (old.get("layout") or {}).get("model") if old and engine == "own" else None
    try:
        return analyze_pdf(path, progress, cancelled, engine=engine, model=model)
    except AnalysisCancelled:
        raise
    except Exception:
        if engine != "own":
            raise
        log.exception("own layout failed: %s", path)
        return None if old else analyze_pdf(path, progress, cancelled)


def layout_status() -> dict:
    """상태 확인 주소(/api/health)에 보이는 새 논문용 엔진."""
    if DEFAULT_ENGINE != "own":
        return {"engine": DEFAULT_ENGINE}
    from . import layout_model

    return {**layout_model.info(), "ready": (layout_model.DIR / layout_model.info()["file"]).is_file()}


def _own_info(model=None) -> dict:
    from . import layout_model

    return layout_model.info(model)


def _own_prepare(doc: pymupdf.Document, pno: int) -> list:
    """옛 길의 parse_document가 남기는 흔적을 똑같이(글줄을 같게 뽑으려고): 구조 정보 지우기, 쪽 돌림 풀기, 글자 상자 보정 끄기."""
    from pymupdf import mupdf

    pymupdf.TOOLS.unset_quad_corrections(True)
    if doc.is_pdf:
        root = mupdf.pdf_dict_get(mupdf.pdf_trailer(pymupdf._as_pdf_document(doc)), pymupdf.PDF_NAME("Root"))
        root.pdf_dict_del(pymupdf.PDF_NAME("StructTreeRoot"))
    doc.load_page(pno).remove_rotation()
    return []


def _own_boxes(page: pymupdf.Page, pno: int, lines: list, ctx: dict) -> tuple[list, list]:
    """모델 + 글 규칙의 블록에 글줄을 넣는다(줄마다 가운데점을 품는 가장 작은 블록: 앱 밖 채점과 같은 규칙).
    → (읽는 차례로 늘어놓은 영역, 어느 블록에도 안 든 줄)"""
    from . import layout_model

    blocks = layout_model.page_blocks(page, [(ln.bbox, _line_text(ln)) for ln in lines], pno, ctx)
    boxes = [Box(page=pno + 1, bbox=tuple(b["bbox"]), cls=OWN_CLS.get(b["kind"], b["kind"]), score=b.get("score")) for b in blocks]
    orphans = []
    for ln in lines:
        cx, cy = (ln.bbox[0] + ln.bbox[2]) / 2, (ln.bbox[1] + ln.bbox[3]) / 2
        hit = [bx for bx in boxes if bx.bbox[0] <= cx <= bx.bbox[2] and bx.bbox[1] <= cy <= bx.bbox[3]]
        (min(hit, key=lambda bx: _area(bx.bbox)).lines if hit else orphans).append(ln)
    # 글 규칙이 안 든 줄로 만든 블록이 조각 줄('{'·'(4)')뿐이면 풀어서, 옛 길처럼 _place_fragments가 수식 영역에 넣게 한다
    keep = []
    for bx, b in zip(boxes, blocks):
        if b.get("orphan") and bx.lines and all(_is_fragment(ln) for ln in bx.lines):
            orphans += bx.lines
        elif bx.lines or bx.cls in ("picture", "table", "formula"):
            keep.append(bx)
    if "algo" in OWN_STEPS:
        orphans = _own_algorithms(page, pno, keep, orphans)
    if "loose" in OWN_STEPS:
        orphans = _own_loose(pno, keep, orphans, {id(bx) for bx, b in zip(boxes, blocks) if b.get("orphan")})
    # 조각 줄은 여기서 제 영역에 넣고 그 영역을 그 줄까지 넓힌다(옛 길의 _place_fragments는 넣기만 해서 큰 괄호가 영역 밖에 남았다)
    rest = _place_fragments(orphans, keep, page.rect.width)
    placed = {id(ln) for ln in orphans} - {id(ln) for ln in rest}
    for bx in keep:
        add = [ln.bbox for ln in bx.lines if id(ln) in placed]
        if add:
            bx.bbox = _union([bx.bbox] + add)
    return layout_model.order(keep, page.rect.width), rest


ALGO_CAP_RE = re.compile(r"^\s*algorithm\s+\d+\b", re.I)
ALGO_END_RE = re.compile(r"^\s*end\s+(procedure|function|algorithm)\b", re.I)


def _own_algorithms(page: pymupdf.Page, pno: int, keep: list, orphans: list) -> list:
    """'Algorithm N' 캡션 아래 알고리즘 본문을 code 영역 하나로(약속: 캡션 caption + code, 번역하지 않음). 모델이 알고리즘 상자를
    못 잡으면 그 줄들이 본문·목록·출판 정보로 흩어졌다. 범위: 캡션 바로 밑 가로줄부터 다음 가로줄까지(LaTeX algorithm 꼴),
    가로줄이 없으면 캡션 밑부터 'end procedure' 줄까지. → 남은 안 든 줄"""
    lines = [ln for bx in keep for ln in bx.lines] + orphans
    caps = [ln for ln in lines if ALGO_CAP_RE.match(_line_text(ln)) and not CAPTION_SENTENCE_RE.match(_line_text(ln))]
    if not caps:
        return orphans
    W = page.rect.width
    rules = [g["rect"] for g in page.get_drawings() if g["rect"].height < 2 and g["rect"].width > 0.2 * W]
    for cap in caps:
        x0, x1 = (0.0, W / 2) if cap.bbox[2] <= W / 2 + 5 else ((W / 2, W) if cap.bbox[0] >= W / 2 - 5 else (0.0, W))
        top, bottom = cap.bbox[3], None
        under = [r for r in rules if -1 <= r.y0 - cap.bbox[3] <= 6 and r.x0 <= cap.bbox[0] + 5]
        if under:
            top, x0, x1 = under[0].y0, under[0].x0 - 2, under[0].x1 + 2
            bottom = min((r.y0 for r in rules if r.y0 > top + 10 and min(r.x1, x1) - max(r.x0, x0) > 0.5 * (x1 - x0)), default=None)
        if bottom is None:
            bottom = min((ln.bbox[3] for ln in lines if ALGO_END_RE.match(_line_text(ln)) and ln.bbox[1] > top and x0 <= ln.bbox[0] < x1), default=None)
        if bottom is None:
            continue
        got = [ln for ln in lines if ln is not cap and x0 <= (ln.bbox[0] + ln.bbox[2]) / 2 <= x1 and top <= (ln.bbox[1] + ln.bbox[3]) / 2 <= bottom + 1]
        if not got:
            continue
        ids = {id(ln) for ln in got}
        region = _union([ln.bbox for ln in got])
        for bx in keep:
            if any(id(ln) in ids for ln in bx.lines):
                bx.lines = [ln for ln in bx.lines if id(ln) not in ids]
                if bx.lines and bx.cls not in ("picture", "table", "formula"):
                    bx.bbox = _union([ln.bbox for ln in bx.lines])
            if any(ln is cap for ln in bx.lines) and bx.cls in ("text", "section-header", "list-item"):
                bx.cls = "caption"
        # 알고리즘 안에 따로 잡힌 상자(줄을 다 잃었거나 거의 다 그 안에 든 것)는 버린다
        keep[:] = [bx for bx in keep if any(ln is cap for ln in bx.lines)
                   or ((bx.lines or bx.cls in ("picture", "table", "formula")) and _inter(bx.bbox, region) < 0.8 * _area(bx.bbox))]
        keep.append(Box(page=pno + 1, bbox=region, cls="code", lines=got))
        orphans = [ln for ln in orphans if id(ln) not in ids]
        lines = [ln for ln in lines if id(ln) not in ids]
    return orphans


def _own_loose(pno: int, keep: list, orphans: list, made: set) -> list:
    """어느 블록에도 안 든 줄을 무조건 출판 정보(meta)로 보내지 않는다(사용자: 번역할 곳과 안 할 곳을 잘 가르는 게 가장 중요).
    - 식 꼴 줄(낱말이 거의 없고 수식 글꼴이나 연산자): 위아래 2.5줄 안에 수식 영역이 있으면, 이어진 줄끼리 새 수식 영역 하나로.
      글 규칙이 안 든 식 줄로 만든 글·목록 블록(식 (24c) 조각들)도 풀어서 함께. 큰 괄호·식 번호 조각은 뒤의 _place_fragments가 붙인다.
    - 문장 줄(기능어 둘 이상, 낱말 셋 이상): 본문 글자 크기이고 본문 단 안(글 상자와 가로로 겹침)이며 쪽의 본문 영역들 사이에 있으면
      본문(text). 식과 식 사이의 'By taking a Taylor series expansion …, it is given as' 같은 줄.
    - 그 밖(쪽 가장자리, 그림 밖으로 나온 글자, 소속 줄 등)은 지금처럼 남겨 meta. → 남은 안 든 줄"""
    from . import text_rules

    pool = list(orphans)
    for bx in keep:
        if id(bx) in made and bx.cls in ("text", "list-item") and all(_own_mathy([ln]) for ln in bx.lines if not _is_fragment(ln)):
            pool += bx.lines
            bx.lines = []
    keep[:] = [bx for bx in keep if bx.lines or bx.cls in ("picture", "table", "formula")]
    formulas = [bx for bx in keep if bx.cls == "formula"]
    texts = [bx for bx in keep if bx.cls in ("text", "list-item", "abstract") and bx.lines]
    flow = [bx for bx in keep if bx.cls not in ("page-header", "page-footer", "meta", "footnote", "margin")]
    lo, hi = (min(bx.bbox[1] for bx in flow), max(bx.bbox[3] for bx in flow)) if flow else (0.0, 0.0)
    # 본문 단 안: 글 상자와 가로로 겹치고 쪽의 본문 영역들 사이(쪽 위아래 가장자리가 아님)
    in_body = lambda bb: lo < bb[1] and bb[3] < hi and any(min(t.bbox[2], bb[2]) - max(t.bbox[0], bb[0]) >= 0.6 * (bb[2] - bb[0]) for t in texts)  # noqa: E731
    used: set = set()
    bands: list = []
    for ln in sorted((ln for ln in pool if _own_mathy([ln])), key=lambda l: l.bbox[1]):
        h, fs = max(ln.bbox[3] - ln.bbox[1], 4.0), _own_size([ln])
        b = bands[-1] if bands else None
        if b and ln.bbox[1] <= max(l.bbox[3] for l in b) + 0.6 * h and ln.bbox[0] <= max(l.bbox[2] for l in b) + 3 * fs and ln.bbox[2] >= min(l.bbox[0] for l in b) - 3 * fs:
            b.append(ln)
        else:
            bands.append([ln])
    level = lambda ln, bb: min(ln.bbox[3], bb[3]) - max(ln.bbox[1], bb[1]) >= 0.5 * (ln.bbox[3] - ln.bbox[1])  # noqa: E731  같은 높이
    numbered = lambda ln: bool(_EQNUM_ONLY_RE.match(_line_text(ln).strip()))  # noqa: E731
    for band in bands:
        # (가까운 식을 잴 줄 높이는 가운데값: 큰 괄호 조각의 높이로 재면 멀리 있는 식까지 옆 식이 된다)
        bb, h = _union([l.bbox for l in band]), max(sorted(l.bbox[3] - l.bbox[1] for l in band)[len(band) // 2], 4.0)
        near = [f for f in formulas if min(f.bbox[2], bb[2]) > max(f.bbox[0], bb[0]) and max(f.bbox[1] - bb[3], bb[1] - f.bbox[3]) <= 2.5 * h]
        nums = [ln for ln in pool if id(ln) not in used and numbered(ln) and ln.bbox[0] >= bb[2] - 2 and level(ln, bb)]
        main = any(not _is_fragment(l) for l in band)
        # 식: 조각보다 긴 식 줄이 있고 위아래에 식이나 같은 높이 오른쪽에 식 번호가 있거나, 옆에 식 영역이 없고 식 번호가 있거나
        # 본문 단 안에 식 꼴 조각이 넷 이상 모인 것(모델이 통째로 놓친 행렬 식). 옆에 식 영역이 있으면 조각은 _place_fragments가 그 식에 넣는다
        if (main and (near or nums)) or (not near and (nums or (len(band) >= 4 and in_body(bb)))):
            # 같은 높이의 조각 줄(큰 괄호, 행렬 원소 '𝐊𝑖𝑏', 식 번호 '(23b)')도 이 식으로: 옆 식 영역(없으면 식 번호까지)의 단 너비 안에서
            c0 = min([f.bbox[0] for f in near] + [bb[0]]) - 2
            c1 = max([f.bbox[2] for f in near] + [n.bbox[2] for n in nums] + [bb[2]]) + 2
            while True:  # 괄호에 붙은 위·아래 첨자 줄('𝐟𝑏')은 괄호를 넣은 뒤에야 같은 높이가 된다
                bb = _union([l.bbox for l in band])
                more = [ln for ln in pool if _is_fragment(ln) and id(ln) not in used and ln not in band and c0 <= ln.bbox[0] and ln.bbox[2] <= c1 and level(ln, bb)]
                if not more:
                    break
                band += more
            keep.append(Box(page=pno + 1, bbox=bb, cls="formula", lines=band))
            used |= {id(l) for l in band}
    # 식 번호만 남은 줄('(30a)')은 같은 높이 왼쪽의 가장 가까운 영역이 식이면 그 식에: 짧은 식이면 번호가 단 오른쪽 끝에 멀리 있어
    # _place_fragments(쪽 너비 반까지)가 못 붙였다. 그 영역이 낱말 없는 식 꼴 줄뿐인 글 상자면 모델이 식을 글로 잡은 것이라 수식으로
    for ln in [l for l in pool if id(l) not in used and numbered(l)]:
        left = [bx for bx in keep if bx.lines and bx.bbox[2] <= ln.bbox[0] + 2 and level(ln, bx.bbox)]
        bx = max(left, key=lambda b: b.bbox[2]) if left else None
        if bx is not None and bx.cls in ("text", "list-item") and all(_own_mathy([l]) for l in bx.lines if not _is_fragment(l)):
            bx.cls = "formula"
        if bx is not None and bx.cls == "formula":
            bx.lines.append(ln)
            bx.bbox = _union([bx.bbox, ln.bbox])
            used.add(id(ln))
    if texts and flow:
        body = sorted(_own_size([ln]) for bx in texts for ln in bx.lines)[sum(len(bx.lines) for bx in texts) // 2]
        prose: list = []
        for row in _rows_of([ln for ln in pool if id(ln) not in used and not _is_fragment(ln)]):
            for chunk in _own_chunks(row):
                bb = _union([l.bbox for l in chunk])
                stop, words, pchars, nonsp = _row_prose_stats(chunk)
                if (stop >= 2 and words >= 3 and pchars >= 0.4 * max(nonsp, 1) and 0.85 * body <= _own_size(chunk) <= 1.15 * body
                        and in_body(bb) and not text_rules.AFFIL.search(" ".join(_line_text(l) for l in chunk))):
                    last = prose[-1] if prose else None
                    if last and bb[1] - last.bbox[3] <= 0.8 * (bb[3] - bb[1]) and min(last.bbox[2], bb[2]) > max(last.bbox[0], bb[0]):
                        last.lines += chunk
                        last.bbox = _union([last.bbox, bb])
                    else:
                        prose.append(Box(page=pno + 1, bbox=bb, cls="text", lines=list(chunk)))
                    used |= {id(l) for l in chunk}
        keep += prose
    return [ln for ln in pool if id(ln) not in used]


def _own_size(lines: list) -> float:
    """줄들의 본문 글자 크기(글자 수가 가장 많은 크기)"""
    n: dict = {}
    for ln in lines:
        for sp in ln.spans:
            n[round(sp.size, 1)] = n.get(round(sp.size, 1), 0) + len(sp.text.strip())
    return max(n, key=n.get) if n else 0.0


def _own_mathy(lines: list) -> bool:
    """식 꼴 줄: 낱말(기능어 포함)이 없고, 글자 반 넘게 수식 글꼴이거나 연산자가 있다('Clearly dim H = …'는 글)"""
    stop, words, _pchars, nonsp = _row_prose_stats(lines)
    math = sum(len(sp.text.strip()) for ln in lines for sp in ln.spans if _is_math_font(sp.font))
    return stop + words == 0 and nonsp > 0 and (math >= 0.5 * nonsp or any(c in "=+−×∑∫∂≈≤≥∈→" for ln in lines for c in _line_text(ln)))


def _own_chunks(row: list) -> list:
    """한 행의 줄을 가로 틈(글자 크기 3배 넘게)에서 나눈다: 두 단 쪽에서 같은 높이의 왼쪽·오른쪽 단 줄을 한 덩이로 보지 않게"""
    out: list = []
    for ln in sorted(row, key=lambda l: l.bbox[0]):
        if out and ln.bbox[0] - max(l.bbox[2] for l in out[-1]) <= 3 * max(_own_size([ln]), 4.0):
            out[-1].append(ln)
        else:
            out.append([ln])
    return out


def _own_regions(pages: list) -> None:
    """내 모델 길의 영역 고치기: OWN_STEPS로 고른 옛 단계만, 옛 길(_pp_regions)과 같은 차례로."""
    for name, step in (("capsplit", _split_caption_tails), ("capsplit", _split_float_captions), ("capfig", _caption_figures),
                       ("figtext", _block_labels), ("figtext", _image_labels), ("formula", _split_formula_prose),
                       ("formula", _split_text_display_math), ("formula", _split_formula_at_text)):
        if name in OWN_STEPS:
            step(pages)
    if "items" in OWN_STEPS:
        for pr in pages:
            pr.boxes = [nb for bx in pr.boxes for nb in (_own_items(bx) if bx.cls == "list-item" else [bx])]
    if "indent" in OWN_STEPS:
        for pr in pages:
            pr.boxes = [nb for bx in pr.boxes for nb in (_indent_paragraphs(bx, ended=True) if bx.cls == "text" else [bx])]
        _join_split_paragraphs(pages)
    _insert_rule_bars(pages)


def _own_items(bx: Box) -> list:
    """목록 상자를 글머리(•·1.·(a))로 시작하는 행마다 항목으로 나눈다: 내 모델은 이어진 항목(첫 쪽 Highlights)을 한 상자로 잡기도 한다
    (정답과 옛 모델은 항목마다 상자)."""
    items: list = []
    for row in _rows_of(bx.lines):
        t = _line_text(min(row, key=lambda l: l.bbox[0])).lstrip()
        if not items or t[:1] in "•●○◦▪▫■◆◇►▶‣⁃∙" or LIST_ITEM_LINE_RE.match(t):
            items.append([])
        items[-1] += row
    return [Box(page=bx.page, bbox=_union([l.bbox for l in it]), cls=bx.cls, lines=it) for it in items] if len(items) > 1 else [bx]


def _own_kinds(all_boxes: list) -> None:
    """옛 길에서는 종류 다시 정하기 안에서 하던 것 가운데 내 모델 길에도 늘 필요한 것: 어느 블록에도 안 든 줄, 1~2쪽 글 상자에서
    떼어 낸 출판 정보 줄, '(continued on next page)'는 번역하지 않고 원문 그대로."""
    for bx in all_boxes:
        if bx.cls == "orphan" or getattr(bx, "_publication", False) or (bx.kind in ("text", "list") and CONTINUED_RE.match(bx._plain.strip())):
            bx.kind = "meta"


# 안전장치 1차(7단계): 분석이 이상할 수 있는 쪽을 분석 정보 탭에 '확인해 보세요'로 알린다(번역 동작은 바꾸지 않음).
# 문턱은 PaperLens_layout의 dev·lib58 정답 423쪽으로 맞춤(2026-12-08): 셋 중 하나면 알림 → 35쪽(8%)을 알리고 그중 60%가 번역 구분이
# 실제로 틀린 쪽(아무 쪽이나는 22%), 틀린 쪽의 22%를 알림. 점수 문턱은 종류 문턱(0.5)과 가까운 상자: 0.6 미만
CHECK_ORPHAN = 50  # 어느 상자에도 안 들어 번역하지 않는 원문(meta)으로 돌린 글자(공백 빼고)가 이만큼 넘으면
CHECK_LOW, CHECK_LOW_N = 0.6, 3  # 모델 점수가 CHECK_LOW보다 낮은 상자가 CHECK_LOW_N개 이상이면
CHECK_MATHY = 1  # 낱말 없이 식처럼 보이는 번역할 상자가 이만큼 이상이면


def _own_checks(all_boxes: list) -> dict:
    """쪽 → 이상할 수 있는 까닭들(orphan: 안 든 글이 많음, low: 점수 낮은 상자가 많음, mathy: 식처럼 보이는 번역 문단)."""
    st: dict = collections.defaultdict(collections.Counter)
    for bx in all_boxes:
        s = st[bx.page]
        n = len(re.sub(r"\s", "", getattr(bx, "_plain", "") or ""))
        s["orphan"] += n if bx.cls == "orphan" else 0
        s["low"] += bx.score is not None and bx.score < CHECK_LOW
        s["mathy"] += bool(bx.lines) and bx.kind in TRANSLATABLE_KINDS and _own_mathy(bx.lines)
    out = {}
    for page, s in sorted(st.items()):
        why = [k for k, hit in (("orphan", s["orphan"] > CHECK_ORPHAN), ("low", s["low"] >= CHECK_LOW_N),
                                ("mathy", s["mathy"] >= CHECK_MATHY)) if hit]
        if why:
            out[page] = why
    return out


@dataclass
class PageRaw:
    pno: int
    width: float
    height: float
    rotation: int
    boxes: list  # list[Box]
    lines: list  # 모든 줄
    images: list
    chars: int
    bad_chars: int
    layout_ok: bool
    image_cover: float
    drawings: list = field(default_factory=list)  # 벡터 그림 조각 영역 (x0, y0, x1, y1)


def analyze_page_raw(doc: pymupdf.Document, pno: int, own: Optional[dict] = None) -> PageRaw:
    page = doc.load_page(pno)
    rotation = page.rotation
    layout_ok = True
    try:
        lboxes = _layout_boxes(doc, pno) if own is None else _own_prepare(doc, pno)
    except Exception as exc:  # 모델 실패 → 단순 방식
        if own is not None:
            raise  # 내 모델 길은 쪽마다 단순 방식과 섞지 않는다(논문 전체를 옛 모델로 다시 할지는 부르는 쪽이 정함)
        log.warning("layout failed on page %s: %s", pno + 1, exc)
        lboxes = None
        layout_ok = False
    page = doc.load_page(pno)
    try:
        page.remove_rotation()
    except Exception:
        pass
    lines, images = _raw_lines(page)
    if lboxes is None:
        lboxes = _fallback_boxes(page)

    text_all = "".join(sp.text for ln in lines for sp in ln.spans)
    chars = len(text_all.strip())
    bad = sum(1 for c in text_all if c == "�" or 0xE000 <= ord(c) <= 0xF8FF)

    W, H = page.rect.width, page.rect.height
    img_cover = 0.0
    if images:
        # 큰 이미지 하나가 페이지 대부분을 덮는지(스캔 판별용)
        img_cover = max(_area(im) for im in images) / max(1.0, W * H)

    boxes = [Box(page=pno + 1, bbox=tuple(bb), cls=cls, level=int(hl or 0), table_md=md) for (bb, cls, hl, md) in lboxes]

    # 줄을 영역에 배정
    orphans: list[Line] = []
    if own is not None:
        boxes, orphans = _own_boxes(page, pno, lines, own)
    for ln in lines if own is None else ():  # (내 모델 길은 위에서 넣었음)
        la = max(_area(ln.bbox), 1e-3)
        best, best_ov = None, 0.0
        for bx in boxes:
            ov = _inter(ln.bbox, bx.bbox) / la
            if ov > best_ov:
                best, best_ov = bx, ov
        # 줄이 겹친 두 영역에 거의 다 들면 작은 쪽이 제 영역이다: 큰 그림 영역 안에 따로 잡힌 캡션 영역('Fig. 8. …' 네 줄)의 줄이
        # 영역 끝의 0.1% 차이로 큰 그림 쪽에 가서 캡션이 두 줄만 남고, 나머지가 앞 문단 끝에 붙던 것
        # (작은 영역이 큰 영역 안에 통째로 들어 있을 때만: 옆으로 겹친 두 영역이면 그대로)
        # 그림·표 영역과 글 영역에 똑같이 드는 줄은 글 영역의 줄이다: 큰 그림 영역이 아래 문단 윗부분까지 덮어 문단 첫 줄들이 그림으로
        # 갔다가 따로 떨어져 나오면, 문단 영역이 그 줄들 위까지 덮어 번역이 겹쳐 쓰이고 원문 한 줄이 비쳐 보인다
        if best is not None:
            b0 = best
            tied = [bx for bx in boxes if _inter(ln.bbox, bx.bbox) / la >= best_ov - 0.02]
            # (그림 쪽이 더 크게 품어도 글 영역이 거의 다(90% 넘게) 품으면 글 영역: 줄 맨 앞의 짧은 조각 'δ_Ms'가 오른쪽 단을 덮은
            #  그림 영역 끝보다 0.8pt 왼쪽에 있어 그림으로 가서, 다음 줄 'opt'만 남고 δ가 빠졌다)
            near = [bx for bx in boxes if bx.cls in ("text", "list-item") and _inter(ln.bbox, bx.bbox) / la >= max(0.9, best_ov - 0.05)]
            if b0.cls in ("picture", "table") and (any(bx.cls in ("text", "list-item") for bx in tied) or near):
                b0 = max((bx for bx in tied + near if bx.cls in ("text", "list-item")), key=lambda bx: _inter(ln.bbox, bx.bbox))
                tied = tied + [bx for bx in near if bx not in tied]
            # (그림·표 영역 안에 따로 잡힌 캡션 영역이 줄을 85% 넘게 품으면 캡션: 캡션 둘째 줄이 영역 아래 끝보다 1pt 아래로 나와
            #  그림 쪽으로 가서 영어로 남던 것)
            if b0.cls in ("picture", "table"):
                tied = tied + [bx for bx in boxes if bx.cls == "caption" and bx not in tied and _inter(ln.bbox, bx.bbox) / la >= 0.85 and _inter(bx.bbox, b0.bbox) >= 0.95 * _area(bx.bbox)]
            best = min((bx for bx in tied if bx is b0 or _inter(bx.bbox, b0.bbox) >= 0.95 * _area(bx.bbox)), key=lambda bx: _area(bx.bbox))
        if best is not None and best_ov >= 0.5:
            # 큰 영역 안에 그 줄의 영역이 따로 잡혀 있으면 작은 쪽이 제 영역이다: 수식 영역 안의 글 영역(식과 식 사이의
            # 'Introducing the vector notations' 한 줄), 글·목록 영역 안의 소제목 영역('References')
            wanted = {"formula": ("text", "list-item"), "text": ("section-header",), "list-item": ("section-header",)}.get(best.cls)
            if wanted:
                lw = ln.bbox[2] - ln.bbox[0]
                inner = [
                    bx for bx in boxes
                    if bx.cls in wanted and _area(bx.bbox) < _area(best.bbox) and _inter(bx.bbox, best.bbox) >= 0.5 * _area(bx.bbox)
                    and (
                        _inter(ln.bbox, bx.bbox) / la >= 0.5
                        or (_inter(ln.bbox, bx.bbox) >= 0.6 * _area(bx.bbox) and min(ln.bbox[2], bx.bbox[2]) - max(ln.bbox[0], bx.bbox[0]) >= 0.8 * lw)
                    )
                ]
                if inner:
                    best = min(inner, key=lambda bx: _area(bx.bbox))
            best.lines.append(ln)
            continue
        # 영역이 글자 그림에 꼭 맞게 잡혀 줄 상자(글꼴 높이)의 반을 못 채운 짧은 줄('as' 한 낱말, 쪽 번호, 식 번호):
        # 영역이 거의 통째로 줄 안에 있고 줄의 가로 폭을 다 덮으면 그 영역의 줄이다
        tight = None
        for bx in boxes:
            it = _inter(ln.bbox, bx.bbox)
            hov = min(ln.bbox[2], bx.bbox[2]) - max(ln.bbox[0], bx.bbox[0])
            if it >= 0.6 * max(_area(bx.bbox), 1e-3) and hov >= 0.8 * (ln.bbox[2] - ln.bbox[0]) and (tight is None or it > tight[0]):
                tight = (it, bx)
        if tight is not None:
            tight[1].lines.append(ln)
        else:
            orphans.append(ln)

    orphans = _place_fragments(orphans, boxes, W)
    _join_row_tails(boxes)
    _join_formula_numbers(boxes, W)
    # 1~2쪽 글 상자에 붙어 잡힌 출판 정보 줄(초록 끝의 저작권·DOI·접수 이력·편집자, 단 맨 위의 'Pages: 1513–1525')은 따로 떼어
    # 출판 정보로 둔다. 그대로 두면 초록이나 본문 첫 문단에 섞여 번역된다
    if pno < 2:
        for bx in list(boxes):
            if bx.cls not in ("text", "list-item", "abstract") or len(bx.lines) < 2:
                continue
            rows = sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
            cut = [l for l in rows[:1] if re.match(r"^\s*pages?\s*:\s*\d", _line_text(l), re.I)]
            k = next((i for i, l in enumerate(rows) if i > 0 and COPYRIGHT_LINE_RE.search(_line_text(l))), None)
            if k is not None and len(rows) - k <= 4:
                lo = min(l.bbox[1] for l in rows[k:])
                cut += [l for l in rows if l.bbox[1] >= lo - 0.5 and l not in cut]
            if not cut or len(cut) >= len(rows):
                continue
            keep = [l for l in bx.lines if l not in cut]
            bx.lines, bx.bbox = keep, _union([l.bbox for l in keep])
            nb = Box(page=bx.page, bbox=_union([l.bbox for l in cut]), cls="text", lines=cut)
            nb._publication = True  # type: ignore[attr-defined]
            boxes.append(nb)

    # 배정되지 않은 줄은 가까운 줄끼리 묶어서 새 영역으로 추가
    if orphans:
        orphans.sort(key=lambda l: (round(l.bbox[1]), l.bbox[0]))
        groups: list[list[Line]] = []
        for ln in orphans:
            if groups:
                g = groups[-1]
                gb = _union([x.bbox for x in g])
                same_col = not (ln.bbox[0] > gb[2] or ln.bbox[2] < gb[0])
                if same_col and ln.bbox[1] - gb[3] < max(ln.bbox[3] - ln.bbox[1], 4) * 1.2:
                    g.append(ln)
                    continue
            groups.append([ln])
        for g in groups:
            gb = _union([x.bbox for x in g])
            nb = Box(page=pno + 1, bbox=gb, cls="orphan", lines=g)
            # 읽기 순서에 끼워 넣기: 같은 단에서 바로 위에 있는 영역 다음
            insert_at = len(boxes)
            best_y = -1e9
            for i, bx in enumerate(boxes):
                xo = min(bx.bbox[2], gb[2]) - max(bx.bbox[0], gb[0])
                if xo > 0 and bx.bbox[3] <= gb[1] + 2 and bx.bbox[3] > best_y:
                    best_y = bx.bbox[3]
                    insert_at = i + 1
            if best_y == -1e9:
                # 위에 아무것도 없으면 같은 단의 첫 영역 앞
                for i, bx in enumerate(boxes):
                    xo = min(bx.bbox[2], gb[2]) - max(bx.bbox[0], gb[0])
                    if xo > 0:
                        insert_at = i
                        break
            boxes.insert(insert_at, nb)

    if own is None or "colfix" in OWN_STEPS:  # (옛 종류 이름만 아는 규칙: 내 모델 길에서는 첫 쪽 차례를 뒤섞었다)
        _fix_column_order(boxes, W)
    # 선 그림 기호(□)는 글·수식 영역에서만 쓴다: 그림 속 범례 표시, 제목·머리말 옆 아이콘은 뺀다
    for bx in boxes:
        if bx.cls in ("picture", "table", "title", "section-header", "page-header", "page-footer"):
            for ln in bx.lines:
                if any(sp.flags & DRAWN_GLYPH for sp in ln.spans):
                    ln.spans = [sp for sp in ln.spans if not sp.flags & DRAWN_GLYPH]

    for bx in boxes:
        bx.raw = list(bx.lines)
        bx.lines = _arrange(bx.lines)
    if own is None or "grow" in OWN_STEPS:
        _grow_formula_boxes(page, boxes)
        _grow_figure_boxes(page, boxes)

    try:
        drawings = [_drawing_rect(d) for d in page.get_cdrawings() if d.get("rect")]
    except Exception:  # pragma: no cover - 일부 PDF에서 실패할 수 있음
        drawings = []
    return PageRaw(
        pno=pno,
        width=W,
        height=H,
        rotation=rotation,
        boxes=boxes,
        lines=lines,
        images=images,
        chars=chars,
        bad_chars=bad,
        layout_ok=layout_ok,
        image_cover=img_cover,
        drawings=drawings if len(drawings) <= 5000 else [],
    )


# ---------------------------------------------------------------------------
# 2단계: 텍스트 조립 (수식/첨자 표시, 하이픈 처리)
# ---------------------------------------------------------------------------


def _line_main(spans: list[Span]):
    """줄의 본문 글자 크기와 기준선. 기준선은 그 크기 글자들의 글자 수 가중 중앙값으로 정한다
    (분수 C/H처럼 기준선이 다른 짧은 조각이 섞여도 본문 기준선을 고르기 위해)."""
    weight = collections.Counter()
    bases: dict[float, list] = {}
    for sp in spans:
        n = len(sp.text.strip())
        if not n:
            continue
        key = round(sp.size, 1)
        weight[key] += n
        bases.setdefault(key, []).append((sp.origin[1], n))
    if not weight:
        return (spans[0].size if spans else 10.0), (spans[0].origin[1] if spans else 0.0)
    size = max(weight.items(), key=lambda kv: (kv[1], kv[0]))[0]
    pts = sorted(bases[size])
    half = sum(n for _, n in pts) / 2
    acc = 0
    base = pts[-1][0]
    for y, n in pts:
        acc += n
        if acc >= half:
            base = y
            break
    return size, base


def _script_of(sp: Span, main_size: float, main_base: float) -> str:
    """위/아래 첨자 판정. 글자 크기와 기준선 위치를 우선한다.

    MuPDF의 superscript 표시(flags)는 '앞 글자보다 기준선이 높다'는 뜻이라서, 아래 첨자(Λ_d) 바로 뒤에
    오는 보통 크기의 본문 단어에도 붙는다. 그래서 보통 크기 글자는 실제로 기준선이 올라가 있을 때만
    위 첨자로 본다."""
    if (sp.bbox[3] - sp.bbox[1]) > 1.6 * max(main_size, 1.0):
        return ""  # 문단 첫 글자를 크게 쓴 장식 글자(드롭캡)는 첨자가 아니다
    raised = sp.origin[1] < main_base - 0.12 * main_size
    lowered = sp.origin[1] > main_base + 0.08 * main_size
    if sp.size < 0.86 * main_size:
        if raised:
            return "sup"
        if lowered:
            return "sub"
        if sp.flags & FONT_SUPERSCRIPT:
            return "sup"
        return ""
    if (sp.flags & FONT_SUPERSCRIPT) and raised:
        return "sup"
    return ""


NOT_MATH_TOKENS = {"§", "¶", "†", "‡", "•", "·", "∗", "*", "©", "®", "™"}
MATHY_EXTRA = set("()[]{}=+-−,.0123456789'′ ")
MATH_WORDS = {
    "log", "ln", "exp", "max", "min", "sup", "inf", "lim", "sin", "cos", "tan", "det", "tr", "arg",
    "argmax", "argmin", "mod", "pr", "var", "cov", "dim", "rank", "diag", "sgn", "sign", "softmax",
    "relu", "tanh", "sigmoid", "deg", "gcd", "ker", "im", "span", "poly", "polylog", "o", "e", "d",
}


def _is_mathy_text(t: str) -> bool:
    s = "".join(c for c in t.strip() if c not in _ACCENT_SOLO)  # 글자 앞에 끼운 악센트(¯α)는 판단에서 뺀다
    if not s or s in NOT_MATH_TOKENS:
        return False
    if not any(c in MATH_CHARS for c in s):
        return False
    return all((c in MATH_CHARS) or (c in MATHY_EXTRA) or c.isspace() for c in s) and len(s) <= 12


ACCENT_MAP = {
    "´": "́", "`": "̀", "¨": "̈", "ˆ": "̂", "˜": "̃", "¸": "̧",
    "˚": "̊", "ˇ": "̌", "˘": "̆", "¯": "̄", "˙": "̇", "˝": "̋",
}
_ACCENT_BEFORE_RE = re.compile(r"(?:<sup>)?([´`¨ˆ˜˚ˇ˘¯˙˝])(?:</sup>)?\s?([A-Za-zıȷ])")
_CEDILLA_AFTER_RE = re.compile(r"([cCsStT])\s?[¸‚]")  # ('Sec‚gin': 아래 따옴표 모양으로 찍힌 세디유도)
# 참고문헌 번호 '[7]', '[2,17]', '[3–5]'(뒤 문장부호는 붙어도 됨)와, 그 앞 수식이 이것으로 끝나면 구간 '[1, 2]'로 보는 연산자
_CITE_RE = re.compile(r"^\[[1-9]\d{0,2}(?:\s*[,–-]\s*[1-9]\d{0,2})*\][.,;:)]*$")
_CITE_AFTER_OP = set("=∈∉⊂⊆⊃⊇<>≤≥≪≫+−-×⋅·∙*/,;:([{|→↦≈≡∼")
_CITE_DASHES = {"–", "—", "-", "‐", "‑"}  # 번호 범위의 대시(수식 글꼴로 들어 있기도 하다)
_CLOSE_FOR = {")": "(", "]": "[", "}": "{"}
_OPEN_FOR = {"(": ")", "[": "]", "{": "}"}


def _compose(letter: str, accent: str) -> str:
    base = {"ı": "i", "ȷ": "j"}.get(letter, letter)
    return unicodedata.normalize("NFC", base + ACCENT_MAP[accent])


def fix_text(s: str) -> str:
    """TeX식 분리 악센트(´e → é), 부정 기호(̸= → ≠) 등을 정리한다."""
    s = _ACCENT_BEFORE_RE.sub(lambda m: _compose(m.group(2), m.group(1)), s)
    s = _CEDILLA_AFTER_RE.sub(lambda m: _compose(m.group(1), "¸"), s)
    s = re.sub(r"̸\s?=", "≠", s)
    s = re.sub(r"̸\s?∈", "∉", s)
    s = re.sub(r"̸\s?≡", "≢", s)
    s = re.sub(r"̸\s?⊂", "⊄", s)
    s = s.replace("̸", "")
    # 낱말 안에서 모음 앞에 낀 글자 정보 없는 기호는 그 모음의 악센트다('Lo□eve', 'Poincar□e'). 어떤 악센트인지 알 수 없어 뺀다
    # (그대로 두면 번역이 'Loèeve'처럼 악센트 글자를 하나 더 만든다)
    s = re.sub(r"(?<=[A-Za-z]{2})□(?=[aeiou][a-z])|(?<=[a-z]{2})□(?=[aeiou]\b)", "", s)
    # 줄 끝 소프트 하이픈(U+00AD)으로 나뉜 낱말은 잇는다('in\u00ad dustry', 'Percep\u00ad tron')
    # (줄 끝의 소프트 하이픈은 남겨 두고 줄을 이을 때 뺀다: assemble_box_text)
    s = re.sub(r"(?<=[A-Za-z])\u00ad\s*(?=[a-z])", "", s)
    s = re.sub(r"\u00ad(?!\s*$)", "", s)
    return s


def _balance_math(body: str) -> tuple[str, str, str]:
    lead = trail = ""
    while body and body[-1] in _CLOSE_FOR and body.count(body[-1]) > body.count(_CLOSE_FOR[body[-1]]):
        trail = body[-1] + trail
        body = body[:-1].rstrip()
    while body and body[0] in _OPEN_FOR and body.count(body[0]) > body.count(_OPEN_FOR[body[0]]):
        lead += body[0]
        body = body[1:].lstrip()
    m = re.search(r"([,.;:]+|[-–])$", body)
    if m and not body.endswith("...") and not re.search(r"&(?:lt|gt|amp);$", body):
        trail = m.group(1) + trail
        body = body[: -len(m.group(1))].rstrip()
    # 앞에 붙은 쉼표('<m>, 106–121</m>')는 밖으로: 수식은 쉼표로 시작하지 않는다
    m = re.match(r"[,;]\s*", body)
    if m and lead == "":
        lead, body = m.group(0), body[m.end() :]
    return lead, body, trail


_M_RE = re.compile(r"<m>(.*?)</m>", re.S)
_GREEK_GLUE_RE = re.compile(r"([ΓΔΘΛΞΠΣΦΨΩαβγδεϵζηθϑικλμνξπϖρϱσςτυφϕχψω∆∇∂])(?=[a-z]{2,})")


_SPACE_OPEN_RE = re.compile(r"<m>((?:(?!</m>).)+?)(\s[(\[{])</m>")
_OPEN_TAIL_RE = re.compile(r"<m>((?:(?!</m>).)*?[(\[{])</m>(\s?)([A-Za-z0-9·]{1,2})\s?([)\]}])")


def _absorb_brackets(s: str) -> str:
    """'<m>f(x</m>)' → '<m>f(x)</m>', '(<m>x)</m>' → '<m>(x)</m>' 처럼 괄호 짝을 수식 안으로 맞춘다."""
    # 여는 괄호로 끝난 수식 뒤의 한두 글자와 닫는 괄호('<m>σ(</m> f)')도 수식 안으로: 그대로 두면 수식 그림 'σ('와 글자 'f)'로 갈린다
    s = _OPEN_TAIL_RE.sub(lambda m: f"<m>{m.group(1)}{m.group(3)}{m.group(4)}</m>" if _OPEN_FOR[m.group(1)[-1]] == m.group(4) else m.group(0), s)
    # 그러고도 빈칸 뒤 짝 없이 끝에 남은 여는 괄호('(N/m) <m>∣ (</m>N s/m)')는 밖으로
    s = _SPACE_OPEN_RE.sub(lambda m: f"<m>{m.group(1)}</m>{m.group(2)}" if m.group(1).count(m.group(2)[-1]) >= m.group(1).count(_OPEN_FOR[m.group(2)[-1]]) else m.group(0), s)
    for _ in range(3):
        changed = False

        def fix(m):
            nonlocal changed
            inner = m.group(1)
            after = s_ref[m.end() : m.end() + 1]
            before = s_ref[m.start() - 1 : m.start()] if m.start() > 0 else ""
            res = m.group(0)
            for o, c in (("(", ")"), ("[", "]"), ("{", "}")):
                if inner.count(o) > inner.count(c) and after == c:
                    res = f"<m>{inner}{c}</m>\x00"
                    changed = True
                    break
                if inner.count(c) > inner.count(o) and before == o:
                    res = f"\x01<m>{o}{inner}</m>"
                    changed = True
                    break
            return res

        s_ref = s
        s2 = _M_RE.sub(fix, s)
        # \x00: 바로 뒤 닫는 괄호 제거, \x01: 바로 앞 여는 괄호 제거
        s2 = re.sub(r"\x00[)\]}]", "", s2)
        s2 = re.sub(r"[(\[{]\x01", "", s2)
        s2 = s2.replace("\x00", "").replace("\x01", "")
        s = s2
        if not changed:
            break
    return s


def assemble_line(spans: list[Span]) -> tuple[str, str]:
    """한 줄을 (마크업 텍스트, 일반 텍스트)로 조립한다.

    마크업: <m>문장 속 수식</m>, <sup>위첨자</sup>, <sub>아래첨자</sub>. 나머지는 HTML 이스케이프.
    """
    rich, plain, _, _, _ = assemble_line_ex(spans)
    return rich, plain


def _ink_top(page, x0: float, x1: float, ybot: float, ylim: float, gap: float) -> Optional[float]:
    """쪽의 [x0, x1] 띠에서 ybot부터 위로 잉크가 이어진 맨 윗줄의 y(빈 줄이 gap 넘게 이어지면 멈춘다, ylim 위로는 보지 않는다)."""
    z = 6.0
    try:
        pix = page.get_pixmap(clip=pymupdf.Rect(x0, ylim, x1, ybot), matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
    except Exception:
        return None
    w, h, smp = pix.width, pix.height, pix.samples
    top = None
    blank = 0
    for y in range(h - 1, -1, -1):
        if min(smp[y * w : (y + 1) * w], default=255) < 140:
            top = y
            blank = 0
        elif top is not None:
            blank += 1
            if blank / z > gap:
                break
    return None if top is None else ylim + top / z


def _char_boxes(sp: Span, t: str) -> list:
    """조각 글 t의 공백이 아닌 글자마다 (글자, x0, y0, x1, y1). 글자 위치가 있으면 정확한 값을 쓴다."""
    n = sum(1 for c in t if not c.isspace())
    if not n:
        return []
    y0, y1 = sp.bbox[1], sp.bbox[3]
    if y1 - y0 < 0.8 * sp.size and sp.origin[1] - y0 > 0.3 * sp.size:
        # PDF에 높이를 낮게 적은 글꼴(NewTXMI 0.45배: θ 윗부분이 잘린다)은 보통 글자 높이까지. 기준선이 상자 위 끝인 큰 기호 글꼴(CMEX)은 빼고
        y0, y1 = min(y0, sp.origin[1] - 0.75 * sp.size), max(y1, sp.origin[1] + 0.25 * sp.size)
    exact = sp.cxs if len(sp.cxs) == n else (sp.chars if len(sp.chars) == n else None)
    if exact:
        out = []
        it = iter(exact)
        for c in t:
            if c.isspace():
                continue
            a, b = next(it)
            out.append((c, a, y0, b, y1))
        return out
    total = max(len(t), 1)
    x0, x1 = sp.bbox[0], sp.bbox[2]
    out = []
    for i, c in enumerate(t):
        if c.isspace():
            continue
        out.append((c, x0 + (x1 - x0) * i / total, y0, x0 + (x1 - x0) * (i + 1) / total, y1))
    return out


_RICH_TOKEN_RE = re.compile(r"<(/?)(m|sup|sub)>|&lt;|&gt;|&amp;|[\s\S]")


def _math_hits(rich: str, seq_chars: list, repair: bool = False) -> tuple[list, list]:
    """마크업의 <m>…</m> 조각마다(그리고 수식 밖 □마다) 대응하는 원문 글자들의 번호(seq_chars 안의 위치) 목록.

    조립 과정에서 괄호·문장부호가 수식 안팎으로 옮겨지거나 악센트가 합쳐지므로, 화면 글자 순서와
    원래 글자 순서를 맞춰 본다(difflib).
    repair=True: 순서가 뒤바뀌어(예: T의 위·아래 첨자가 섞여 추출됨) 하나도 맞춰지지 않은 조각은 앞뒤에 맞춰진
    글자 근처에서, 그래도 없으면 어디에도 맞춰지지 않은 글자들 중에서 같은 글자를 찾는다(예전 분석 결과용)."""
    rich_chars: list[str] = []
    rich_piece: list[int] = []
    piece = -1
    bare = 0
    in_m = False
    for m in _RICH_TOKEN_RE.finditer(rich):
        tok = m.group(0)
        if m.group(2):
            if m.group(2) == "m":
                if m.group(1):
                    in_m = False
                else:
                    in_m = True
                    piece += 1
            continue
        ch = {"&lt;": "<", "&gt;": ">", "&amp;": "&"}.get(tok, tok)
        if ch.isspace():
            continue
        rich_chars.append(ch)
        if in_m:
            rich_piece.append(piece)
        elif ch == "□":
            rich_piece.append(-2 - bare)  # 수식 밖의 □: -2, -3, …
            bare += 1
        else:
            rich_piece.append(-1)
    hits: list = [[] for _ in range(piece + 1)]
    bare_hits: list = [[] for _ in range(bare)]
    if (piece < 0 and not bare) or not seq_chars:
        return hits, bare_hits
    sm = difflib.SequenceMatcher(None, rich_chars, list(seq_chars), autojunk=False)
    mapped: dict = {}  # 마크업 글자 번호 → 원문 글자 번호들(repair용)
    for tag, a0, a1, b0, b1 in sm.get_opcodes():
        if tag in ("insert", "delete"):
            continue
        for k in range(a0, a1):
            p = rich_piece[k]
            if p == -1 and not repair:
                continue
            if tag == "equal" or (a1 - a0) == (b1 - b0):
                idxs = [b0 + (k - a0)]
            else:
                lo = b0 + (k - a0) * (b1 - b0) // (a1 - a0)
                hi = b0 + (k - a0 + 1) * (b1 - b0) // (a1 - a0)
                idxs = list(range(lo, max(hi, lo + 1)))
            if repair:
                mapped[k] = idxs
            if p != -1:
                (hits[p] if p >= 0 else bare_hits[-2 - p]).extend(idxs)
    if repair:
        _repair_hits(rich_chars, rich_piece, list(seq_chars), mapped, hits, bare_hits)
    return hits, bare_hits


def _repair_hits(rich_chars: list, rich_piece: list, seq: list, mapped: dict, hits: list, bare_hits: list) -> None:
    """_math_hits의 repair: 맞춰진 글자가 하나도 없는 조각의 글자를 찾는다."""
    taken = {j for idxs in mapped.values() for j in idxs}
    n = len(seq)
    for target, sign in ((hits, 1), (bare_hits, -1)):
        for q, h in enumerate(target):
            if h:
                continue
            code = q if sign == 1 else -2 - q
            ks = [k for k, p in enumerate(rich_piece) if p == code]
            if not ks:
                continue
            chars = [rich_chars[k] for k in ks]
            before = [j for k in range(ks[0] - 1, -1, -1) if k in mapped for j in mapped[k]][:1]
            after = [j for k in range(ks[-1] + 1, len(rich_chars)) if k in mapped for j in mapped[k]][:1]
            a = before[0] if before else -1
            b = after[0] if after else n
            mid = (a + b) / 2
            # 1) 앞뒤에 맞춰진 글자 근처(약간 넘는 범위까지)에서 같은 글자
            lo, hi = max(0, min(a, b) - 8), min(n, max(a, b) + 9)
            found: list = []
            for ch in chars:
                cands = [j for j in range(lo, hi) if seq[j] == ch and j not in taken and j not in found]
                if cands:
                    found.append(min(cands, key=lambda j: abs(j - mid)))
            if len(found) * 2 < len(chars):
                found = []
            # 2) 그래도 없으면(2글자 이상인 조각만) 맞춰지지 않은 글자들이 이어진 곳에서 같은 글자 줄을 찾는다
            if not found and len(chars) >= 2:
                want = "".join(chars)
                best = None
                j = 0
                while j < n:
                    if j in taken:
                        j += 1
                        continue
                    run = []
                    while j < n and j not in taken:
                        run.append(j)
                        j += 1
                    txt = "".join(seq[i] for i in run)
                    pos = txt.find(want)
                    while pos >= 0:
                        start = run[pos]
                        if best is None or abs(start - mid) < abs(best - mid):
                            best = start
                        pos = txt.find(want, pos + 1)
                if best is not None:
                    found = list(range(best, best + len(chars)))
            if found:
                target[q] = sorted(found)
                taken.update(found)


# 글자 상자(글꼴 정보로 정한 높이)보다 실제 모양이 훨씬 큰 기호들(근호·합·적분 등)
_TALL_MATH = set("√∛∜∑∏∐∫∬∭∮∯∰⋃⋂⋁⋀⨁⨂⨀")


def _extend_tall(b: list, chars, base: Optional[float], size: Optional[float]) -> None:
    """근호(√)처럼 글자 상자보다 크게 그려지는 기호가 든 조각은 그림이 잘리지 않도록 줄 높이만큼 넓힌다
    (위아래 줄을 물지 않게 하는 것은 그다음의 _clamp_to_rows가 맡는다)."""
    if base is None or not size:
        return
    chars = list(chars)
    if any(c in _TALL_MATH for c in chars):
        b[1] = min(b[1], base - 0.9 * size)
        b[3] = max(b[3], base + 0.25 * size)
    # 글자 위에 얹힌 악센트(R̂의 모자, M̃의 물결, k̄의 윗줄)는 글자 상자 위에 그려진다: 줄 상자가 낮은 글꼴에서는 그림이 악센트 없이 잘린다
    if any(c in _ACCENT_SOLO or 0x0300 <= ord(c) < 0x0370 or 0x20D0 <= ord(c) <= 0x20FF or (c.isalpha() and len(unicodedata.normalize("NFD", c)) > 1) for c in chars):
        b[1] = min(b[1], base - 1.15 * size)  # 대문자 위의 물결(M̃)은 기준선 위 1.0배를 넘는다. 윗줄을 물지 않게 하는 것은 _clamp_to_rows


def _math_boxes(rich: str, char_seq: list, base: Optional[float] = None, size: Optional[float] = None) -> tuple[list, list]:
    """줄의 마크업에서 <m>…</m> 조각마다 원문 위치(x0, y0, x1, y1)를 찾는다(못 찾으면 None).
    수식 밖에 홀로 있는 □(글자 정보가 없는 기호)의 위치도 순서대로 따로 돌려준다."""
    hits, bare_hits = _math_hits(rich, [c[0] for c in char_seq])
    pieces = [plain_from_rich(m) for m in _M_RE.findall(rich)]

    def union(idxs, text=""):
        b = None
        for j in idxs:
            _, x0, y0, x1, y1 = char_seq[j][:5]
            b = [x0, y0, x1, y1] if b is None else [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
        if b is not None:
            _extend_tall(b, [char_seq[j][0] for j in idxs] + list(text), base, size)
            # 조각 바로 뒤에 붙은 문장 부호(원문 문장의 쉼표·마침표)는 그림에 넣지 않는다: 글자 상자가 조금 겹쳐 있어 그림 끝에
            # 쉼표 조각이 찍힌다('N > 1,인 경우'). 화면에서 그림을 자를 때 옆으로 넓히는 0.3pt(mathimg.ts의 PAD_X)만큼 더 뺀다
            inside = set(idxs)
            for j, c in enumerate(char_seq):
                if j not in inside and c[0] in ",.;:" and b[2] - 1.0 <= c[1] <= b[2] + 0.6 and c[2] > b[2]:
                    b[2] = min(b[2], c[1] - 0.3)
        return b

    return [union(h, pieces[i] if i < len(pieces) else "") for i, h in enumerate(hits)], [union(h) for h in bare_hits]


_MATH_WORD_RE = re.compile(r"<(/?)m>|\s+|[^<\s]+|<")
# 화면(accents.ts)과 같은 규칙: 한 글자 기호와 첨자 사이의 빈칸(N <sup>s</sup> <sub>d</sub>)은 붙여서 한 낱말로 본다
_JOIN_SCRIPT_RES = [
    (re.compile(r"(^|[^A-Za-zΑ-ω])([A-Za-zΑ-ω][̀-ͯ]?) (?=<su[bp]>)"), r"\1\2"),
    (re.compile(r"(^|[^A-Za-zΑ-ω])([A-Za-zΑ-ω][̀-ͯ]?) (?=<m>\s*<su[bp]>)"), r"\1\2"),
    (re.compile(r"(</su[bp]>) (?=<su[bp]>)"), r"\1"),
]


def _math_words(rich: str) -> tuple[str, list]:
    """줄 마크업에서 수식이 든 낱말마다 통째로 <m>…</m>로 감싼 마크업과, 낱말마다 열쇠(빈칸을 뺀 글).

    낱말은 빈칸으로 나뉜 한 덩어리다(수식 조각 안의 빈칸은 낱말 안). 수식 조각(<m>)이 든 낱말, 또는 첨자가 붙은
    짧은 변수(n<sub>s</sub>, C<sup>T</sup>)를 고른다. 끝의 문장부호(, . ; :)는 뺀다. 화면에서 이런 낱말을
    원문 그림 하나로 보여 준다(수식이 일부만 <m>로 잡혀 글자와 그림이 섞이고 줄 끝에서 갈라지던 것)."""
    for rx, rep in _JOIN_SCRIPT_RES:
        rich = rx.sub(rep, rich)
    parts, cur, depth = [], "", 0
    for tok in _MATH_WORD_RE.finditer(rich):
        t = tok.group(0)
        if tok.group(1) is not None:
            depth = max(0, depth + (-1 if tok.group(1) else 1))
        if t.isspace() and depth == 0:
            parts += [cur, t]
            cur = ""
        else:
            cur += t
    parts.append(cur)
    out, keys = [], []
    for w in parts:
        m = re.search(r"[,.;:]+$", w)
        core, trail = (w[: m.start()], m.group(0)) if m else (w, "")
        base_txt = plain_from_rich(re.sub(r"<(su[bp])>[\s\S]*?</\1>", "", core)).strip()
        if core.strip() and ("<m>" in core or (re.search(r"<su[bp]>", core) and len(base_txt) <= 3 and re.search(r"[^\W\d_]", base_txt))):
            body = re.sub(r"</?m>", "", core)
            out.append(f"<m>{body}</m>{trail}")
            keys.append(re.sub(r"\s+", "", plain_from_rich(body)))
        else:
            out.append(w)
    return "".join(out), keys


def assemble_line_ex(spans: list[Span]) -> tuple[str, str, list, list, list]:
    """assemble_line과 같고, <m> 조각마다 원문 위치 [x0, y0, x1, y1, 기준선, 글자 크기](또는 None)와
    수식 밖 □마다 같은 형식의 위치, 수식이 든 낱말마다 [x0, y0, x1, y1, 기준선, 글자 크기, 열쇠](_math_words)도 돌려준다."""
    if not spans:
        return "", "", [], [], []
    rich, pl, char_seq, main_base, main_size = _assemble_line_core(spans)
    boxes: list = []
    bare: list = []
    words: list = []
    if "<m>" in rich or "□" in rich:
        mb, ub = _math_boxes(rich, char_seq, main_base, main_size)
        boxes = [None if b is None else [b[0], b[1], b[2], b[3], main_base, main_size] for b in mb]
        bare = [None if b is None else [b[0], b[1], b[2], b[3], main_base, main_size] for b in ub]
    if "<m>" in rich or "<su" in rich:
        wide, keys = _math_words(rich)
        if keys:
            wb, _ = _math_boxes(wide, char_seq, main_base, main_size)
            words = [[b[0], b[1], b[2], b[3], main_base, main_size, k] for b, k in zip(wb, keys) if b is not None and k]
    words += _bold_letters(spans, main_size, main_base)
    return rich, pl, boxes, bare, words


_BOLD_FONT_RE = re.compile(r"(Bold|Medi|Semibold|Demi|Black|Heavy|-b$|-bi$|BoldItal)", re.I)


def _bold_letters(spans: list, main_size: float, main_base: float) -> list:
    """본문 줄 속 굵은 한 글자 변수('R is the coupling matrix'의 굵은 기울임 R)의 원문 위치 [x0, y0, x1, y1, 기준선, 크기, 글자].
    번역 글꼴은 보통 굵기라 굵은 행렬·벡터 이름이 보통 글자가 된다: 화면이 그 글자를 원문 그림으로 보여 준다(원문 글은 그대로).
    줄의 글자 대부분이 굵으면(제목·굵은 문단) 고르지 않는다."""
    bold = lambda sp: bool(sp.flags & 16) or bool(_BOLD_FONT_RE.search(_strip_subset(sp.font)))  # noqa: E731
    total = sum(len(sp.text.strip()) for sp in spans)
    nbold = sum(len(sp.text.strip()) for sp in spans if bold(sp))
    if not total or nbold > 0.3 * total:
        return []
    out = []
    for k, sp in enumerate(spans):
        t = sp.text.strip()
        if len(t) != 1 or not re.match(r"[A-Za-zΑ-Ωα-ω]", t) or not bold(sp) or _is_math_font(sp.font) or sp.size < 0.85 * main_size:
            continue
        # 낱말 속 한 글자가 아니다(앞뒤 조각이 빈칸·문장 부호로 떨어져 있다)
        prv = spans[k - 1].text if k else " "
        nxt = spans[k + 1].text if k + 1 < len(spans) else " "
        if re.search(r"[A-Za-z]$", prv) or re.match(r"[A-Za-z]", nxt):
            continue
        out.append([sp.bbox[0], sp.bbox[1], sp.bbox[2], sp.bbox[3], main_base, main_size, t])
    return out


def _tall_bracket(sp: Span, main_size: float, main_font: str) -> bool:
    """수식·확장 글꼴의 큰 괄호(본문 글꼴이 아니고 글자 상자가 본문 글자의 1.3배 넘게 높은 것). 본문 글꼴의 괄호는 아니다
    (줄 상자가 높은 글꼴의 인용 번호 '[1]'·'(Huber, 1964)'·'Table 1 (continued)'까지 수식이 되던 것)"""
    f = _strip_subset(sp.font)
    special = _is_math_font(sp.font) or f in FONT_CHAR_MAPS or "ext" in f.lower()
    return special and f != main_font and sp.bbox[3] - sp.bbox[1] >= 1.3 * max(main_size, 1)


def _assemble_line_core(spans: list[Span]) -> tuple[str, str, list, float, float]:
    """한 줄 조립: (마크업 텍스트, 일반 텍스트, 원래 순서의 글자 위치 [(글자, x0, y0, x1, y1)…], 기준선, 글자 크기)"""
    main_size, main_base = _line_main(spans)
    # 긴 span은 단어 단위로 나눈다(본문 글꼴 span 안에 'Φ(' 같은 수식 조각이 섞여 있는 경우)
    pieces: list[Span] = []
    for sp in spans:
        # 'Ωis' 처럼 그리스 문자와 영어 단어가 붙어 추출된 경우 띄어 준다
        txt = _GREEK_GLUE_RE.sub(r"\1 ", sp.text)
        if txt != sp.text:
            sp = Span(txt, sp.font, sp.size, sp.flags, sp.bbox, sp.origin, cxs=sp.cxs or sp.chars)
        # (숫자 뒤 쉼표도 따로: 'P > 300, 𝒟(P)'의 '300,'이 한 조각이면 문장 쉼표로 알아보지 못해 두 수식이 한 조각이 되었다.
        #  낱말 앞 여는 괄호도 따로: '(30 × 3 min)'의 '(30'이 문장 괄호로 빠질 때 30까지 함께 빠졌다)
        parts = [p for p in re.split(r"(\s+|(?<=\d),(?=\s|$))|(?<=\s[(\[{])(?=\S)", sp.text) if p]
        if len(parts) <= 1:
            pieces.append(sp)
            continue
        total = max(len(sp.text), 1)
        x0, x1 = sp.bbox[0], sp.bbox[2]
        exact = sp.cxs or sp.chars
        if len(exact) != sum(1 for c in sp.text if not c.isspace()):
            exact = ()
        pos = ci = 0
        for part in parts:
            a = x0 + (x1 - x0) * pos / total
            pos += len(part)
            b = x0 + (x1 - x0) * pos / total
            k = sum(1 for c in part if not c.isspace())
            cs = tuple(exact[ci : ci + k]) if exact else ()
            ci += k
            pieces.append(Span(part, sp.font, sp.size, sp.flags, (a, sp.bbox[1], b, sp.bbox[3]), sp.origin, cxs=cs))
    spans = pieces
    fc = collections.Counter()
    for sp in spans:
        fc[_strip_subset(sp.font)] += len(sp.text.strip())
    main_font = fc.most_common(1)[0][0] if fc else ""
    toks = []
    char_seq: list = []
    prev_x1 = None
    for i, sp in enumerate(spans):
        t = sp.text.replace("�", "□")  # 문자 정보가 없는 기호
        # 글자 사이 간격이 넓은데 공백 문자가 없으면 공백을 넣는다
        if prev_x1 is not None and toks and t and not t[0].isspace() and not toks[-1]["t"][-1:].isspace():
            gap = sp.bbox[0] - prev_x1
            if gap > 0.18 * max(main_size, 1):
                toks.append({"t": " ", "core": False, "script": "", "math": False, "bb": None, "size": main_size})
        prev_x1 = sp.bbox[2]
        script = _script_of(sp, main_size, main_base)
        core = False
        stripped = t.strip()
        if stripped and not (stripped in BULLETS and i == 0) and stripped not in NOT_MATH_TOKENS:
            core = _is_math_font(sp.font) or _is_mathy_text(t) or bool(sp.flags & DRAWN_GLYPH) or (bool(script) and set(stripped) <= {"□"}) or any(0x20D0 <= ord(c) <= 0x20FF or c == "̲" for c in t)
            # 본문 글자보다 훨씬 높은 괄호(확장 글꼴의 큰 괄호 ']ᵀ')는 수식이다: 글자로 두면 번역 글꼴의 작은 괄호가 되어 짝인 큰 '['와 어긋난다
            tall = len(stripped) == 1 and stripped in BRACKET_MARKS and _tall_bracket(sp, main_size, main_font)
            core = core or tall
            # (첨자에 홀로 든 글자 정보 없는 기호(별표 h₊)는 수식이다: 수식 밖 □ 그림은 첨자 크기로 한 번 더 줄어 점처럼 보인다)
            # (벡터 화살표 x⃗·밑줄 M̲이 붙은 글자도 수식이다: 번역 글꼴에 그 결합 기호가 없어 □로 보인다)
        if core:
            t = _map_math_letters(t, sp.font).replace("�", "□")
        t = _pua_box(t)
        cs0 = len(char_seq)
        char_seq.extend(_char_boxes(sp, t))
        toks.append({"t": t, "core": core, "script": script, "math": core, "bb": sp.bbox, "size": sp.size, "base": sp.origin[1], "font": sp.font, "it": bool(sp.flags & 2) or bool(re.search(r"Ital|Obli", sp.font)), "cs": (cs0, len(char_seq)), "tall": core and stripped in BRACKET_MARKS and _tall_bracket(sp, main_size, main_font)})

    n = len(toks)
    # 뒤에 얹힐 글자 없이 홀로 선 악센트('an overbar (¯) denotes')는 수식으로: 글자로 두면 번역 글꼴에서 '¯'가 보이지 않아 '( )'가 된다
    for k, tk in enumerate(toks):
        if tk["core"] or tk["t"].strip() not in _ACCENT_SOLO or not tk["bb"]:
            continue
        nx = next((o for o in toks[k + 1 :] if o["t"].strip()), None)
        if nx is None or not nx["t"].strip()[0].isalpha():
            tk["core"] = tk["math"] = True
    # 위아래로 쌓인 글자(문장 속 분수·이항계수 '(d+p over p)'): 본문 기준선보다 올라간 글자 무리와 내려간 글자 무리가 가로로 겹치면
    # 둘 다 수식이다(본문 글꼴의 'd', 'p'가 글자로 남으면 수식 그림이 괄호와 '+'만 잘라 보인다). 위아래 첨자(f₂ᶦⁿᵗ)는 아니다
    def offset_runs(sign: int) -> list:
        idx = sorted((k for k, tk in enumerate(toks) if tk["bb"] and tk["t"].strip() and not tk["script"] and sign * (tk["base"] - main_base) > 0.25 * main_size),
                     key=lambda k: toks[k]["bb"][0])
        runs: list = []
        for k in idx:
            if runs and toks[k]["bb"][0] - runs[-1][1] < 0.3 * main_size:
                runs[-1][1] = max(runs[-1][1], toks[k]["bb"][2])
                runs[-1][2].append(k)
            else:
                runs.append([toks[k]["bb"][0], toks[k]["bb"][2], [k]])
        return runs

    for up in offset_runs(-1):
        for down in offset_runs(1):
            if min(up[1], down[1]) - max(up[0], down[0]) > 0:
                for k in up[2] + down[2]:
                    toks[k]["core"] = toks[k]["math"] = True
    # 수식 글꼴의 괄호·숫자만 든 조각이 산문 속에 있으면 수식이 아니다(AIP Mathematical Pi는 본문의 괄호와 연도도 수식 글꼴로 찍는다:
    # '(Ohayon and Soize, 1998; Lighthill, 1978)', 'Panneton, R. (2001). “Energy'). 수식으로 두면 연도·번호가 수식 조각으로 들어가 인용 링크가 걸리지 않는다.
    # 괄호 안쪽(여는 괄호는 오른쪽, 닫는 괄호는 왼쪽, 숫자나 '(2001)'은 양쪽)을 짝 괄호나 줄 끝까지 보아 네 글자 넘는 낱말이 있으면 산문이다.
    # 안쪽에 수식이 있거나 짝 괄호가 수식이면 그대로 두고('[0, 1]', '{30, 50}'), 둘 다 아니면 바깥쪽으로 수식이 먼저인지('d = {30') 낱말이 먼저인지('R. (2004)') 본다(줄이 바뀌어 'Hills' 없이 'et al., 2004). Concerning'만 보이기도 한다).
    # 다른 괄호·숫자 조각은 건너뛰고 본다('June 2008)'의 2008)
    brk = lambda tk: bool(tk["t"].strip()) and all(c in "()[]{}.,;: 0123456789–" for c in tk["t"]) and any(c in "()[]{}0123456789" for c in tk["t"])  # noqa: E731

    def side(i: int, step: int) -> tuple:  # (수식을 만났나(짝 괄호가 수식으로 남았나), 산문 낱말이 있나)
        opens, closes = ("([{", ")]}") if step > 0 else (")]}", "([{")
        depth, got, j, pair = 0, [], i + step, False
        while 0 <= j < n:
            o = toks[j]
            if o["core"] and not brk(o):
                return True, False
            for c in o["t"][::step]:
                if c in closes and not depth:
                    j, pair = n, step < 0 and o["core"]  # 짝 괄호: 여기까지(앞에서 정한 '{30'이 수식이면 '}'도. 뒤 짝은 아직 정하지 않았다)
                    break
                depth += (c in opens) - (c in closes)
                got.append(c if not brk(o) and not o["script"] else " ")  # 첨자(Y_Cbc)는 산문이 아니다
            got.append(" ")
            j += step if j < n else 0
        words = re.findall(r"[^\W\d_]{4,}", "".join(got[::step]))
        return pair, any(w.lower() not in MATH_WORDS for w in words)

    for i, tk in enumerate(toks):
        if tk["core"] and not tk["script"] and brk(tk) and not tk.get("tall"):
            st = tk["t"].strip()
            ins = [1] if st[0] in "([{" and st[-1] not in ")]}" else [-1] if st[-1] in ")]}" and st[0] not in "([{" else [-1, 1]
            looks = [side(i, d) for d in ins]
            if not any(m for m, _ in looks) and (any(p for _, p in looks) or (len(ins) == 1 and side(i, -ins[0])[1])):
                tk["core"] = tk["math"] = False
    # 글자 정보 없는 기호(□)가 바로 옆 글자와 가로로 반 넘게 겹치면 그 글자에 얹힌 악센트다('where Ã is'의 □와 A): 둘을 한 수식
    # 조각으로 둔다. 따로 두면 악센트만 그림으로 잘려 'Ā A'처럼 보인다
    for i, tk in enumerate(toks):
        if not (tk["t"].strip() and set(tk["t"].strip()) <= {"□"} and tk.get("bb")):
            continue
        w = max(tk["bb"][2] - tk["bb"][0], 0.1)
        # (낱말 속 악센트 'Poincar□e'는 아니다: □나 그 글자의 바깥쪽에 글자가 붙어 있다)
        alpha_end = lambda k, last: 0 <= k < n and not toks[k]["script"] and bool(toks[k]["t"]) and not toks[k]["t"][-1 if last else 0].isspace() and toks[k]["t"].strip()[-1 if last else 0:][:1].isalpha()  # noqa: E731
        for j in (i + 1, i - 1):
            o = toks[j] if 0 <= j < n else None
            d = j - i
            if alpha_end(i - d, d > 0) or alpha_end(j + d, d < 0):
                continue
            if o and o.get("bb") and re.fullmatch(r"[A-Za-zΑ-ω]", o["t"].strip()) and min(tk["bb"][2], o["bb"][2]) - max(tk["bb"][0], o["bb"][0]) >= 0.5 * w:
                o["core"] = o["math"] = tk["core"] = tk["math"] = True
                break
    # 악센트가 얹힌 한 글자 변수(k̄, M̃, R̂)는 수식이다: 글자로 두면 번역 글꼴에서 악센트가 글자 옆에 찍히고(k¯), 악센트만 따로
    # 수식 조각이 되면 번역 때 엉뚱한 글자로 옮겨 간다. 낱말 속 글자의 악센트(Poincaré, Müller)는 아니다(앞뒤에 글자가 붙어 있다)
    # (첨자는 낱말의 이어짐이 아니다: λ̄_i의 i)
    glued = lambda j, end: 0 <= j < n and not toks[j]["script"] and bool(toks[j]["t"].strip()) and toks[j]["t"].strip()[-1 if end else 0].isalpha()  # noqa: E731
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if len(s_) == 1 and s_ in _ACCENT_SOLO:
            k = next((j for j in range(i + 1, min(i + 3, n)) if toks[j]["t"].strip()), None)
            nx = toks[k]["t"].strip() if k is not None else ""
            # (글자 정보 없는 기호 □와 이미 악센트가 붙은 글자 ū도: '¯□_i' = λ̄_i, '¨ū')
            if nx and (nx[0].isalpha() or nx[0] == "□") and not nx[1:2].isalpha() and not glued(i - 1, True) and not glued(k + 1, False):
                for j in range(i, k + 1):
                    toks[j]["math"] = True
        elif len(s_) >= 2 and s_[0] in _ACCENT_SOLO and s_[1].isalpha() and not s_[2:3].isalpha() and not glued(i - 1, True) and not glued(i + 1, False):
            tk["math"] = True
    def prose_comma(i: int) -> bool:
        """본문 글꼴의 쉼표 뒤에 빈칸이 오고, 앞의 수식이 연 괄호 안이 아니다(TeX 수식 속 쉼표는 수식 글꼴).
        닫는 괄호가 붙은 쉼표·마침표('W(ξ), λ', 'α(ζ), κ̄'의 '),')도: 두 수식이 한 조각으로 묶여 번역이 나눠 쓴 조각과 짝이 없었다"""
        s = toks[i]["t"].strip()
        # ('(K̄, M): Φ'의 '):'도)
        if not re.fullmatch(r",|\d*[)\]}]+[,.;:]", s) or _is_math_font(toks[i].get("font") or "") or not (i + 1 < n and not toks[i + 1]["t"].strip()):
            return False
        # 숫자 뒤 쉼표는 뒤에 새 식이 올 때만('P > 300, 𝒟(P) is', 'ν = 0.3, ρ = 7754.8': 관계 기호나 함수 꼴). 값 목록 '= 0, π', '{1, 2, …}'은 한 수식
        if s == "," and i and not toks[i - 1]["script"] and re.search(r"\d$", toks[i - 1]["t"].strip()):  # (']0, 1200]', 'π/2, π'도. 첨자 'τ₁₁, τ₁₂'는 아님)
            # 낱말 바로 뒤의 숫자('Equation 13.23, {â}')는 글이다
            pw = next((o["t"].strip() for o in reversed(toks[: i - 1]) if o["t"].strip()), "")
            if re.fullmatch(r"\d+(?:\.\d+)*", toks[i - 1]["t"].strip()) and re.fullmatch(r"[A-Za-z]{2,}\.?", pw) and pw.rstrip(".").lower() not in MATH_WORDS:
                return True
            # 다음이 숫자·줄임표·수식 글자가 아니면 글('N_d = 1, (b)')
            nt = next((o for o in toks[i + 1 :] if o["t"].strip()), None)
            if not (nt and (nt["core"] or re.match(r"[\d.…⋯]", nt["t"].strip()))):
                return True
            c = "".join(o["t"] for o in toks[i + 1 :]).split()[:2] + ["", ""]
            if not (re.search(r"[=<>≤≥≈∈]", c[0] + c[1][:1]) or re.match(r"\S*[^\W\d_]\(", c[0])):
                return False
        depth, j = -sum(c in ")]}" for c in s), i - 1
        while j >= 0 and (toks[j]["math"] or not toks[j]["t"].strip()):
            for c in toks[j]["t"]:
                depth += (c in "([{") - (c in ")]}")
            j -= 1
        return depth < 0 if s[0].isdigit() else depth <= 0  # ('Eq. (13), β'의 '13),': 짝이 수식 밖이면 글. '(1, 2),'의 '2),'는 수식)

    def prose_open(i: int) -> bool:
        """빈칸 뒤 본문 글꼴의 여는 괄호인데, 짝 괄호를 만나기 전에 수식이 아닌 낱말이 온다('Ψ_j (Ghanem and Spanos 1991)',
        '0.66 (∽30−40% different from true values)', '𝐘ᴬᴶᴮ (45 were omitted'): 문장 괄호다. 수식에 붙이면 번역이 떼어 쓴 조각과 짝이 없었다.
        줄 끝까지 짝도 낱말도 없으면 다음 줄로 이어진 식이라 그대로 둔다. 다만 관계식이 숫자로 끝난 뒤의 괄호('c = 0.66 (∽30−40%' 줄 바꿈
        'different …)')는 덧붙인 말이다"""
        s = toks[i]["t"].strip()
        depth = sum(c in "([{" for c in s) - sum(c in ")]}" for c in s)
        if not s or s[0] not in "([{" or depth <= 0 or _is_math_font(toks[i].get("font") or "") or not (i and not toks[i - 1]["t"].strip()):
            return False
        for o in toks[i + 1 :]:
            t = o["t"]
            if "□" in t:
                return False  # 글자 정보 없는 기호가 짝 괄호일 수 있다('ω ∈ [100, 2000□ Hz')
            if t.strip() and not o["math"] and any(w.lower() not in MATH_WORDS for w in re.findall(r"[A-Za-z]{2,}", t)):  # ('(0.5 × COV_ρ)'의 COV는 수식 낱말)
                return True
            depth += sum(c in "([{" for c in t) - sum(c in ")]}" for c in t)
            if depth <= 0:
                return False
        k = i - 2
        while k >= 0 and (toks[k]["math"] or not toks[k]["t"].strip()):
            k -= 1
        left = "".join(o["t"] for o in toks[k + 1 : i - 1])
        return bool(re.search(r"\d$", left.rstrip()) and re.search(r"[=<>≤≥≈]", left))

    def stop_after(i: int) -> bool:
        """앞 수식이 빈칸 앞에서 ':'·';'·마침표로 끝났다('N_d = 1: (a)', 'N_d = 40. (a) GMR'): 그 뒤는 글이다.
        띄어 찍은 점 줄임표('. . .')와 띄어 찍은 소수('0. 12')는 아니다"""
        k = i - 1
        while k >= 0 and not toks[k]["t"].strip():
            k -= 1
        lt = toks[k]["t"].strip() if 0 <= k < i - 1 else ""
        return len(lt) > 1 and lt[-1] in ".:;" and not lt.endswith("..") and not toks[k]["script"] and not (lt[-1] == "." and toks[i]["t"].strip()[:1].isdigit())

    # 수식 덩어리 확장: 수식 사이에 낀 짧은 연산자/숫자, 수식에 붙은 첨자
    drawn = any(sp.flags & DRAWN_GLYPH for sp in spans)
    for _ in range(3):  # (숫자 뒤 쉼표가 따로 떨어져 '1, 2]'가 한 번 더 걸린다)
        for i, tk in enumerate(toks):
            if tk["math"] or not tk["t"].strip():
                continue
            left = next((toks[j] for j in range(i - 1, -1, -1) if toks[j]["t"].strip()), None)
            right = next((toks[j] for j in range(i + 1, n) if toks[j]["t"].strip()), None)
            lm = bool(left and left["math"])
            rm = bool(right and right["math"])
            s = tk["t"].strip()
            if (lm or rm) and tk["script"]:
                tk["math"] = True
            elif lm and rm and (MATH_JOIN_RE.match(s) or s.lower().strip(".,()") in MATH_WORDS) and not prose_comma(i) and not prose_open(i) and not stop_after(i):
                tk["math"] = True
            elif (lm or rm) and MATH_JOIN_RE.match(s) and len(s) <= 6 and (any(c in "=+−<>|^()[]{}" or c.isdigit() or (drawn and c == "/") for c in s) or (s == "," and left and left["t"].strip()[-1:].isdigit())) and not prose_comma(i) and not prose_open(i) and not stop_after(i):
                tk["math"] = True
            # 선 그림 기호(□)가 든 줄에서 수식에 붙은 기울인 한 글자 변수('p (x, t) = ρc u'의 p·x·t·u): 글로 두면 번역 글꼴로 보이고 기호만 그림이 된다
            elif drawn and (lm or rm) and tk["it"] and re.fullmatch(r"[A-Za-z],?", s):  # ('ρ(r, t)'의 'r,')
                tk["math"] = True
    # 위아래로 겹친 첨자(I_d^f의 d와 f)는 함께 둔다: 한쪽만 수식 조각에 들어가면 그 그림이 다른 쪽 글자까지 물어
    # 같은 글자가 두 번 보인다
    for i, tk in enumerate(toks):
        if tk["math"] or not tk["script"] or not tk["t"].strip() or not tk.get("bb"):
            continue
        for j in (i + 1, i - 1, i + 2, i - 2):
            if not (0 <= j < n):
                continue
            o = toks[j]
            if not (o["math"] and o["script"] and o["script"] != tk["script"] and o.get("bb") and o["t"].strip()):
                continue
            a, b = tk["bb"], o["bb"]
            if min(a[2], b[2]) - max(a[0], b[0]) > 0.3 * max(min(a[2] - a[0], b[2] - b[0]), 0.1):
                tk["math"] = True
                break
    # 참고문헌 번호('𝐊ᵀ [7]', 'ℝⁿˣᵏ [2,17,19,33]', 대시만 수식 글꼴인 'literature [15–26]')는 수식에서 뺀다: 수식 조각에 들면 링크가 되지 않는다.
    # 앞 수식이 연산자로 끝나면('x ∈ [1, 2]', '= [0, 1]') 구간이라 그대로 둔다
    for i, tk in enumerate(toks):
        # (수식 글꼴의 대괄호로 찍은 인용 'instance [13–19]).'도: 대괄호만 수식 글꼴이면 인용이다)
        # (대괄호는 글로 정해졌는데 안의 범위 '20–26'만 수식으로 잡힌 인용도: 시작 대괄호가 수식이 아니어도 본다)
        if (tk["core"] and tk["t"].strip() != "[") or not tk["t"].startswith("[") or (i > 0 and toks[i - 1]["t"].strip()):
            continue
        prev = toks[i - 2] if i >= 2 else None
        if prev and prev["math"] and (not prev["t"].strip() or prev["t"].strip()[-1] in _CITE_AFTER_OP):
            continue
        j, s = i, ""
        while j < n and (not toks[j]["core"] or toks[j]["t"].strip() in _CITE_DASHES or toks[j]["t"].strip() in ("[", "]") or re.fullmatch(r"\d+[–—‐‑-]\d+,?", toks[j]["t"].strip())) and "]" not in s and len(s) < 40:
            s += toks[j]["t"]
            j += 1
        # (대괄호가 수식 글꼴이면 번호 하나나 범위만: '[20,70] Hz', '[1, 2]' 같은 구간은 그대로 수식)
        # (번호가 셋 넘거나 범위가 섞인 목록 '[9, 13, 16, 20–26]'도 인용: 구간은 두 수뿐이다)
        if _CITE_RE.match(s) and (not any(toks[k]["core"] for k in range(i, j)) or re.fullmatch(r"\[\s*\d+(?:\s*[–-]\s*\d+)?\s*\]", s)
                                  or len(re.findall(r"\d+", s)) >= 3 or (re.search(r"\d\s*[–-]\s*\d", s) and "," in s)):
            for k in range(i, j):
                toks[k]["math"] = False
    # 인용을 수식에서 뺀 뒤 홀로 남은, 수식에 붙어서만 수식이 된 본문 글꼴 문장부호(']' 뒤의 ').')는 글로 되돌린다
    # (붙어 있던 문장 괄호·번호 무리 ']) (2)'도 통째로: 수식 글꼴 글자가 하나도 없는 수식 무리는 수식이 아니다)
    i = 0
    while i < n:
        if not toks[i]["math"] or not toks[i]["t"].strip():
            i += 1
            continue
        j, run = i, []
        while j < n and (toks[j]["math"] or (not toks[j]["t"].strip() and any(o["math"] for o in toks[j + 1 : j + 2]))):
            if toks[j]["t"].strip():
                run.append(toks[j])
            j += 1
        if not any(o["core"] for o in run) and all(MATH_JOIN_RE.match(o["t"]) and not o["script"] for o in run):
            for o in run:
                o["math"] = False
        i = j
    # 본문 글꼴의 식 참조 번호('Eq. (1),', 'Eqs. (13)–(16)')는 바로 뒤에 수식이 와도 글이다: 번호까지 한 수식 그림이 되어
    # 뒤의 굵은 M_f가 작고 가늘게 보였다. 수식 글꼴로 찍힌 번호는 그대로 둔다
    for i, tk in enumerate(toks):
        if not tk["math"] or not tk["t"].lstrip().startswith("("):
            continue
        prev = next((o["t"] for o in reversed(toks[:i]) if o["t"].strip()), "")
        if not re.search(r"\b(?:Eqs?|Equations?)\.?\s*$", prev):
            continue
        j, s, end = i, "", None
        while j < n and len(s) < 24 and (toks[j]["t"].strip() or j == i):
            s += toks[j]["t"]
            j += 1
            if re.fullmatch(r"\s*\(\d+(?:\.\d+)?[a-z]?\)(?:\s*[–\-—]\s*\(\d+(?:\.\d+)?[a-z]?\))?[.,;:]?\s*", s):
                end = j  # 가장 긴 것('(13)–(16)')
        if end and all(not toks[k]["core"] for k in range(i, end)):
            for k in range(i, end):
                toks[k]["math"] = False
    # 결합 악센트로 시작하는 수식 조각(넓은 물결 Ỹ의 '̃'이 위첨자로 뽑혀 'Y<m>̃_OE</m>')은 바로 앞 한 글자를 함께 넣는다:
    # 수식 그림이 악센트 아래의 Y까지 물어 번역에 'YỸ_OE'처럼 Y가 두 번 보였다
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if tk["math"] and s_ and 0x300 <= ord(s_[0]) <= 0x36F and i and not toks[i - 1]["math"]:
            p = toks[i - 1]["t"]
            if p.strip() and len(p.strip()) <= 2 and p.strip()[-1].isalpha() and not p[-1:].isspace():
                toks[i - 1]["math"] = True
    # 공백 토큰이 수식 사이에 있으면 수식에 포함
    for i, tk in enumerate(toks):
        if not tk["t"].strip() and 0 < i < n - 1 and toks[i - 1]["math"] and toks[i + 1]["math"]:
            tk["math"] = True
    # 바로 뒤 수식 글자 위에 얹힌 악센트(본문 글꼴의 ¯, 선으로 그린 윗줄)는 그 수식 조각에 넣는다: 밖에 두면 '¯'만 글자로 남고
    # 수식 그림은 윗줄 없이 잘린다
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if tk["math"] or len(s_) != 1 or s_ not in _ACCENT_SOLO or not tk.get("bb"):
            continue
        k = next((j for j in range(i + 1, n) if toks[j]["t"].strip()), None)
        if k is not None and toks[k]["math"] and toks[k].get("bb") and tk["bb"][0] < toks[k]["bb"][2] and tk["bb"][2] > toks[k]["bb"][0]:
            for j in range(i, k):
                toks[j]["math"] = True
    # 바로 뒤 (수식 밖) 글자 위에 얹힌 악센트(M̃의 ˜)는 앞 수식 조각에서 떼어 따로 둔다: '<m>Ξ^T ˜</m>M'처럼 붙으면
    # 수식 그림이 M까지 물어 M이 두 번 보이고, 따로 두면 번역문에서 M̃로 합쳐 보여 준다.
    for i, tk in enumerate(toks):
        s_ = tk["t"].strip()
        if not (tk["math"] and len(s_) == 1 and s_ in _ACCENT_SOLO and tk.get("bb")):
            continue
        k = next((j for j in range(i + 1, n) if toks[j]["t"].strip()), None)
        if k is None or toks[k]["math"] or not toks[k].get("bb") or not re.match(r"[A-Za-zΑ-ω]", toks[k]["t"].strip()):
            continue
        cx = (tk["bb"][0] + tk["bb"][2]) / 2
        lx0 = toks[k]["bb"][0]
        fs = toks[k].get("size") or main_size
        if lx0 - 0.3 * fs <= cx <= lx0 + 0.9 * fs:
            tk["solo"] = True

    regrouped = False
    # 위아래로 쌓인 첨자(Φ_det^(i), D_{j−1}^(i))는 가로 위치대로 읽으면 위첨자와 아래첨자 글자가 섞인다('Φ(ⁱdet)'):
    # 위첨자 무리와 아래첨자 무리가 가로로 겹치며 번갈아 나오면 아래첨자를 모두 앞에, 위첨자를 모두 뒤에 둔다
    i = 0
    while i < n:
        if not (toks[i]["script"] and toks[i]["t"].strip()):
            i += 1
            continue
        j = i
        idx: list = []
        while j < n and ((toks[j]["script"] and toks[j]["t"].strip()) or (not toks[j]["t"].strip() and j + 1 < n and toks[j + 1]["script"] and toks[j + 1]["t"].strip())):
            if toks[j]["t"].strip():
                idx.append(j)
            j += 1
        ups = [k for k in idx if toks[k]["script"] == "sup"]
        downs = [k for k in idx if toks[k]["script"] == "sub"]
        if ups and downs and not (max(ups) < min(downs) or max(downs) < min(ups)) and all(toks[k]["bb"] for k in idx) and len({toks[k]["math"] for k in idx}) == 1:
            span_ = lambda ks: (min(toks[k]["bb"][0] for k in ks), max(toks[k]["bb"][2] for k in ks))  # noqa: E731
            (u0, u1), (d0, d1) = span_(ups), span_(downs)
            if min(u1, d1) - max(u0, d0) > 0:
                new = [toks[k] for k in downs] + [toks[k] for k in ups]
                toks[i:j] = new
                n = len(toks)
                i += len(new)
                regrouped = True
                continue
        i = max(j, i + 1)
    if regrouped:
        # 원문 글자 위치 목록도 같은 차례로(수식 그림 자리를 글자 차례로 맞춰 찾는다: 섞인 채면 끝 첨자 '1'이 그림에서 빠졌다)
        old_seq = char_seq
        char_seq = [c for tk in toks if tk.get("cs") for c in old_seq[tk["cs"][0] : tk["cs"][1]]]

    out: list[str] = []
    plain: list[str] = []
    i = 0
    while i < n:
        tk = toks[i]
        if tk["math"]:
            j = i
            parts = []
            while j < n and toks[j]["math"]:
                if toks[j].get("solo") and any(q["t"].strip() for q in parts):
                    break  # 뒤 글자의 악센트는 다음 조각으로
                parts.append(toks[j])
                j += 1
                if parts[-1].get("solo"):
                    break
            inner = []
            for k, p in enumerate(parts):
                if p["script"] and p["t"].strip():
                    inner.append(f"<{p['script']}>{_escape(p['t'].strip())}</{p['script']}>")
                elif not p["t"].strip() and p["script"]:
                    # 같은 첨자 사이의 공백(σ_i j)은 버려서 하나로 잇고(σ_ij), 그 밖의 공백은 그대로 둔다
                    prev_s = next((q["script"] for q in reversed(parts[:k]) if q["t"].strip()), None)
                    next_s = next((q["script"] for q in parts[k + 1 :] if q["t"].strip()), None)
                    if not (prev_s == p["script"] and next_s == p["script"]):
                        inner.append(_escape(p["t"]))
                else:
                    inner.append(_escape(p["t"]))
            body = "".join(inner).replace("</sup><sup>", "").replace("</sub><sub>", "")
            lead_ws = re.match(r"^\s*", body).group(0)
            trail_ws = re.search(r"\s*$", body).group(0)
            lead_p, core_body, trail_p = _balance_math(body.strip())
            if core_body:
                out.append(f"{lead_ws}{lead_p}<m>{core_body}</m>{trail_p}{trail_ws}")
            else:
                out.append(f"{lead_ws}{lead_p}{trail_p}{trail_ws}")
            plain.append("".join(p["t"] for p in parts))
            i = j
            continue
        if tk["script"] and tk["t"].strip():
            out.append(f"<{tk['script']}>{_escape(tk['t'].strip())}</{tk['script']}>")
            plain.append(tk["t"].strip())
        else:
            out.append(_escape(tk["t"]))
            plain.append(tk["t"])
        i += 1
    s = "".join(out)
    s = s.replace("</sup><sup>", "").replace("</sub><sub>", "")
    s = _absorb_brackets(s)
    rich = fix_text(re.sub(r"[ \t]+", " ", s).strip())
    pl = fix_text(re.sub(r"\s+", " ", "".join(plain)).strip())
    return rich, pl, char_seq, main_base, main_size


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]+[A-Za-z]")


class Dehyphenator:
    def __init__(self):
        self.words = collections.Counter()
        self.hyph = collections.Counter()

    def feed(self, text: str):
        for w in _WORD_RE.findall(text):
            lw = w.lower()
            if "-" in lw:
                self.hyph[lw] += 1
            else:
                self.words[lw] += 1

    def join(self, left: str, right: str) -> str:
        """left가 '-'로 끝날 때 다음 줄과 합친다."""
        mL = re.search(r"([A-Za-z]+)-$", left)
        mR = re.match(r"([a-z][A-Za-z]*)", right)
        if not mL or not mR:
            return left + right
        a, b = mL.group(1).lower(), mR.group(1).lower()
        if self.hyph.get(f"{a}-{b}", 0) > self.words.get(a + b, 0):
            return left + right  # 원래 하이픈이 있는 복합어
        return left[:-1] + right


def assemble_box_text(box: Box, dh: Dehyphenator) -> tuple[str, str]:
    rich_parts: list[str] = []
    plain_parts: list[str] = []
    math: list = []
    bare: list = []
    words: list = []
    for ln in box.lines:
        r, p, mb, ub, mw = assemble_line_ex(ln.spans)
        if not p:
            continue
        rich_parts.append(r)
        plain_parts.append(p)
        math.extend(mb)
        bare.extend(ub)
        words.extend(mw)
    box._math = math  # type: ignore[attr-defined]  # 글 속 <m> 조각 순서대로 원문 위치
    box._bare = bare  # type: ignore[attr-defined]  # 수식 밖 □ 순서대로 원문 위치
    box._words = words  # type: ignore[attr-defined]  # 수식이 든 낱말의 원문 위치와 열쇠

    def join(parts):
        acc = ""
        for part in parts:
            if not acc:
                acc = part
            elif re.search(r"[A-Za-z]-$", acc) and re.match(r"[a-z]", part):
                acc = dh.join(acc, part)
            elif re.search(r"[A-Za-z]-$", acc) and re.match(r"[A-Z][a-z]", part):
                acc = acc + part  # \uc904 \ub05d \ud558\uc774\ud508 \ub4a4 \ub300\ubb38\uc790 \ub0b1\ub9d0\uc740 \ud558\uc774\ud508\uc774 \uc788\ub294 \uc774\ub984\u00b7\ubcf5\ud569\uc5b4('Baydoun-' + 'Hidding', 'non-' + 'Gaussian')
            elif re.search(r"[A-Za-z]\u00ad\s*$", acc) and re.match(r"[a-z]", part):
                acc = re.sub(r"\u00ad\s*$", "", acc) + part  # 줄 끝 소프트 하이픈: 낱말이 나뉜 것
            else:
                acc = acc + " " + part
        return acc.replace("\u00ad", "")

    return join(rich_parts), join(plain_parts)


def _grow_math_to_drawings(boxes: list, drawings: dict) -> None:
    """수식 그림 영역 바로 옆에 붙은, 글자 높이만 한 좁은 벡터 그림 조각(선으로 그린 꺾쇠 ⟨ ⟩·근호 등)을 그 영역에 넣는다.
    글자가 아니라 글자 정보에 없어서 수식 그림이 꺾쇠를 빼고 'Ψ²(ξ)'만 잘랐다(원문은 ⟨Ψ²(ξ)⟩)."""
    for bx in boxes:
        rects = drawings.get(bx.page) or []
        if not rects:
            continue
        for b in (getattr(bx, "_math", None) or []) + (getattr(bx, "_words", None) or []):
            if b is None:
                continue
            base, size = b[4], b[5]
            if not size:
                continue
            changed = True
            while changed:
                changed = False
                for r in rects:
                    w, h = r[2] - r[0], r[3] - r[1]
                    if not (w <= 0.6 * size and 0.3 * size <= h <= 2.5 * size and r[1] >= base - 1.4 * size and r[3] <= base + 0.7 * size):
                        continue
                    if r[0] >= b[0] - 0.2 and r[2] <= b[2] + 0.2:
                        continue
                    gap = r[0] - b[2] if r[0] >= b[2] - 0.2 else b[0] - r[2]
                    if -0.5 <= gap <= 0.35 * size and min(r[3], b[3]) - max(r[1], b[1]) > 0.3 * h:
                        b[0], b[1], b[2], b[3] = min(b[0], r[0]), min(b[1], r[1]), max(b[2], r[2]), max(b[3], r[3])
                        changed = True


def _clamp_math_boxes(boxes: list) -> None:
    """수식 그림 영역이 위아래 줄의 글자를 물지 않도록, 같은 쪽의 다른 줄 사이로 자른다.
    윗줄 글자의 아래 끝(기준선 + 0.28em: g·p·y의 꼬리)과 아랫줄 글자의 위 끝(기준선 - 0.76em) 사이."""
    by_page: dict = {}
    for bx in boxes:
        for ln in bx.lines:
            if not any(sp.text.strip() for sp in ln.spans):
                continue
            size, base = _line_main(ln.spans)
            by_page.setdefault(bx.page, []).append((ln.bbox[0], ln.bbox[2], base, size))
    for bx in boxes:
        rows = by_page.get(bx.page, [])
        for b in (getattr(bx, "_math", None) or []) + (getattr(bx, "_bare", None) or []) + (getattr(bx, "_words", None) or []):
            if b is not None:
                _clamp_to_rows(b, rows)


def _clamp_to_rows(b: list, rows: list) -> None:
    """b = [x0, y0, x1, y1, 기준선, 글자 크기]를 rows(같은 쪽 줄들의 (x0, x1, 기준선, 글자 크기)) 사이로 자른다."""
    x0, y0, x1, y1, base, size = b[:6]
    above = [r for r in rows if r[2] < base - 0.6 * size and min(r[1], x1) - max(r[0], x0) > 0]
    below = [r for r in rows if r[2] > base + 0.6 * size and min(r[1], x1) - max(r[0], x0) > 0]
    # 0.2: 화면에서 그림을 자를 때 위아래로 조금 넓히는 여백(mathimg.ts의 PAD_Y)
    if above:
        prev = max(above, key=lambda r: r[2])
        b[1] = max(y0, min(prev[2] + 0.28 * prev[3] + 0.2, base - 0.5 * size))
    if below:
        nxt = min(below, key=lambda r: r[2])
        b[3] = min(y1, max(nxt[2] - 0.76 * nxt[3] - 0.2, base + 0.08 * size))


def plain_from_rich(rich: str) -> str:
    s = re.sub(r"</?(m|sup|sub)>", "", rich)
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


# ---------------------------------------------------------------------------
# 3단계: 문서 전체 분류 보정, 문단 연결, 목차
# ---------------------------------------------------------------------------


def _box_font_stats(box: Box):
    sizes = collections.Counter()
    bold = italic = mono = total = 0
    for ln in box.lines:
        for sp in ln.spans:
            n = len(sp.text.strip())
            if not n:
                continue
            total += n
            sizes[round(sp.size, 1)] += n
            fname = _strip_subset(sp.font).lower()
            # 이름 끝의 -B·-I·-BI·-BO(AdvGulliv-I 등): 글꼴 정보에 굵게·기울임 표시가 없는 PDF의 기울임 소제목('3.2.1. …')
            if sp.flags & FONT_BOLD or "bold" in fname or "medi" in fname or re.search(r"cmbx|cmb\d|black|heavy|semibold|-(b|bd|bi|bo)$", fname):
                bold += n
            if sp.flags & FONT_ITALIC or "ital" in fname or "oblique" in fname or re.search(r"cmti|cmsl|-(i|it|bi|bo)$", fname):
                italic += n
            if sp.flags & FONT_MONO or re.search(r"cmtt|courier|mono|consol|inconsolata|menlo", fname):
                mono += n
    size = max(sizes.items(), key=lambda kv: kv[1])[0] if sizes else 0
    return {
        "size": size,
        "max": max(sizes) if sizes else 0,
        "bold": bold / total if total else 0,
        "italic": italic / total if total else 0,
        "mono": mono / total if total else 0,
        "chars": total,
    }


def _drawing_rect(d: dict) -> tuple:
    """벡터 조각 영역. 굵은 선은 굵기만큼 넓힌다: SAE 캡션 이름표('FIGURE 1')의 색 상자는 굵기 12pt인 가로선이라, 그대로면
    높이 0인 선으로 잡혀 덮개가 상자를 덮어야 하는 줄 몰랐다"""
    r = tuple(d["rect"])
    w = d.get("width") or 0
    if "s" in (d.get("type") or "") and w >= 3 and min(r[2] - r[0], r[3] - r[1]) < w:
        r = (r[0], r[1] - w / 2, r[2], r[3] + w / 2) if r[2] - r[0] >= r[3] - r[1] else (r[0] - w / 2, r[1], r[2] + w / 2, r[3])
    return r


def _label_box(lay: dict, drawings: list) -> list | None:
    """첫 줄 앞머리 뒤에 깔린 이름표 상자(SAE 캡션의 색 상자 'FIGURE 1')의 영역. 겹쳐 보기 덮개는 기준선에서 글자 크기만큼
    위부터 덮는데 상자 윗끝이 꼭 그 자리라, 덮개 끝에 상자 끝이 가는 줄로 남았다(한 줄 캡션은 아래 끝도)"""
    tb, fs, bl = lay.get("tb"), lay.get("fs") or 0, lay.get("bl")
    if not tb or not fs or not bl:
        return None
    for r in drawings:
        h, w = r[3] - r[1], r[2] - r[0]
        if 0.8 * fs <= h <= 2.5 * fs and r[1] < bl < r[3] and abs(r[0] - tb[0]) <= 2 and 2 * fs <= w <= 0.5 * (tb[2] - tb[0]):
            return [round(r[0] - 0.3, 2), round(r[1] - 0.3, 2), round(r[2] + 0.3, 2), round(r[3] + 0.3, 2)]
    return None


def _cover_holes(lay: dict, drawings: list) -> list:
    """번역 덮개 자리(글자 영역, 첫 줄은 기준선에서 글자 크기만큼 위부터)에 바깥에서 걸쳐 들어온 벡터 그림 조각의 겹친 부분.
    겹쳐 보기는 이 자리를 덮지 않아 원문 그림이 비친다(캡션 줄까지 내려온 그림 꼬리표 'u₂ᴬ'의 아래 끝이 덮개에 가려지던 것).
    덮개 안에 통째로 든 조각(글자 밑줄 등)과 덮개를 크게 차지하는 조각(배경 상자·그림 테두리)은 뺀다."""
    tb, fs, bl = lay.get("tb"), lay.get("fs") or 0, lay.get("bl")
    if not tb or not drawings:
        return []
    c = (tb[0] - 1, max(tb[1] - 0.3, bl - fs) if bl else tb[1], tb[2] + 1, tb[3] + 1)  # (겹쳐 보기 덮개처럼 첫 줄은 기준선에서 글자 크기만큼 위부터)
    ca = max((c[2] - c[0]) * (c[3] - c[1]), 1e-3)
    out: list = []
    for r in drawings:
        if r[2] <= c[0] or r[0] >= c[2] or r[3] <= c[1] or r[1] >= c[3]:
            continue
        if not (r[1] < c[1] - 0.5 or r[3] > c[3] + 0.5):
            continue
        h = (max(r[0], c[0]), max(r[1], c[1]), min(r[2], c[2]), min(r[3], c[3]))
        if (h[2] - h[0]) * (h[3] - h[1]) > 0.15 * ca or h[2] - h[0] > 0.3 * (c[2] - c[0]) or h[2] - h[0] < 0.3 or h[3] - h[1] < 0.3:
            continue
        out.append([round(v, 1) for v in h])
        if len(out) >= 12:
            break
    return out


def _clear_rules(lay: dict, drawings: list) -> None:
    """덮개 아래(위) 끝에 걸친 가는 가로줄(SAE 캡션 아래 구분선)이 덮개보다 길면 덮개를 그 줄 앞에서 멈춘다.
    덮개(글자 영역 + 1pt)가 줄의 가운데만 가려 덮개 밖 줄 끝이 캡션 끝의 짧은 선('… δ = 0.4. —')으로 남던 것"""
    tb, fs = lay.get("tb"), lay.get("fs") or 0
    if not tb or not drawings or not fs:
        return
    last = tb[3] - 0.3 * fs  # 마지막 기준선(_block_layout이 그 아래 0.3배까지 잡았다)
    for r in drawings:
        if r[3] - r[1] < 1.5 and r[0] < tb[2] and r[2] > tb[0] and (r[0] < tb[0] - 1 or r[2] > tb[2] + 1):
            # (덮개는 글자 영역 아래로 0.8pt 더 넓다. 줄 두께의 반과 화면 확대 때 번지는 몫까지 띄운다: 덮개 끝이 줄에 살짝 걸리면
            #  덮개 밖 부분만 진하게 보여 캡션 끝의 짧은 선처럼 남았다)
            if tb[3] - 1.0 <= r[1] <= tb[3] + 1.5 and r[1] - 1.6 >= last + 0.1 * fs:
                tb[3] = round(r[1] - 1.6, 2)
            elif tb[3] - 1.0 <= r[1] <= tb[3] + 1.5 and r[0] >= tb[0] - 3 * fs and r[2] <= tb[2] + 3 * fs:
                # 줄이 끝줄 글자 꼬리에 너무 붙어 덮개를 그 앞에서 멈출 수 없으면, 덮개 밖으로 나온 줄 끝까지 덮는다(캡션 끝에 짧은 선으로 남던 것)
                lay.setdefault("ex", []).append([round(r[0] - 0.5, 2), round(r[1] - 1.0, 2), round(r[2] + 0.5, 2), round(r[3] + 1.0, 2)])
            elif tb[1] - 1.5 <= r[3] <= tb[1] + 1.0:
                tb[1] = round(r[3] + 0.1, 2)


def _drop_caps(bx: Box) -> list:
    """문단 첫 글자를 크게 쓴 장식 글자(드롭캡, SAE 논문의 3줄 높이 'U')의 조각들: 상자 왼쪽 끝의 알파벳 1~2자이고 본문의 2배 넘게 큰 것"""
    size = float((getattr(bx, "_fs", None) or _box_font_stats(bx))["size"] or 0)
    if not size or not bx.lines:
        return []
    left = min(ln.bbox[0] for ln in bx.lines)
    return [sp for ln in bx.lines for sp in ln.spans if (t := sp.text.strip()).isalpha() and len(t) <= 2 and sp.size >= 2 * size and sp.bbox[0] <= left + 1]


def _block_layout(bx: Box, caps: list = ()) -> dict:
    """겹쳐 보기(번역을 PDF의 같은 자리에 그리기)에 쓰는 블록 정보.

    fs: 주 글자 크기(pt), nl: 줄 수, lp: 줄 간격(기준선 사이, pt), al: 정렬(j 양쪽·l 왼쪽·c 가운데·r 오른쪽),
    ind: 첫 줄 들여쓰기(pt), b: 굵은 글씨, c: 글자 색(검정이 아니면), tb: 실제 글자가 차지한 영역, bl: 첫 줄 기준선(y, pt).
    caps: 같은 쪽 드롭캡들의 상자. 드롭캡 자체는 줄 높이·기준선에 넣지 않고(넣으면 번역 첫 줄이 셋째 줄 자리로 내려가고
    줄 수가 줄어 글자가 작아졌다), 드롭캡 옆이라 들어간 줄(아래 문단의 첫 줄 포함)은 들여쓰기로 보지 않는다.
    """
    fs = getattr(bx, "_fs", None) or _box_font_stats(bx)
    out: dict = {"fs": round(float(fs["size"] or 0), 1)}
    rows: list[list] = []  # [y0, y1, x0, x1, 기준선]
    colors = collections.Counter()
    own = _drop_caps(bx)
    own_ids = {id(sp) for sp in own}
    fs0 = float(fs["size"] or 10.0)
    for ln in sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])):
        spans = [sp for sp in ln.spans if sp.text.strip() and id(sp) not in own_ids]
        if not spans:
            continue
        n = sum(len(sp.text.strip()) for sp in spans)
        for sp in spans:
            colors[sp.color] += len(sp.text.strip())
        main = max(spans, key=lambda sp: (sp.size, len(sp.text)))
        y0, y1 = ln.bbox[1], ln.bbox[3]
        if any(id(sp) in own_ids for sp in ln.spans):
            y0, y1 = min(sp.bbox[1] for sp in spans), max(sp.bbox[3] for sp in spans)
        h = max(y1 - y0, 0.1)
        for r in rows[-2:]:
            ov = min(y1, r[1]) - max(y0, r[0])
            lim = min(h, max(r[1] - r[0], 0.1))
            # 큰 기호로 위로 늘어난 본문 크기 줄이 윗행과 겨우 반 겹치고 기준선이 반 글자 넘게 다르면 다른 행이다(두 줄이 한 행으로 세어져 줄 간격이 두 배가 되던 것)
            if ov < 0.75 * lim and main.size >= 0.9 * fs0 and abs(main.origin[1] - r[4]) > 0.5 * fs0:
                continue
            if ov >= 0.5 * lim:
                r[0], r[1] = min(r[0], y0), max(r[1], y1)
                r[2], r[3] = min(r[2], ln.bbox[0]), max(r[3], ln.bbox[2])
                # 행의 기준선은 처음 들어온 줄의 것이지만, 그 줄이 따로 뽑힌 큰 괄호(']')나 위첨자 같은 작은 조각이면(뒤에 들어온
                # 줄의 1/4도 안 되는 글자 수) 그 행의 긴 줄 것으로 바꾼다: 조각의 기준선을 쓰면 번역 첫 줄과 덮개가 위로 올라가
                # 윗문단의 마지막 줄을 가린다
                if n > r[6]:
                    r[6] = n
                    if r[5] < 0.25 * n:
                        r[4] = main.origin[1]
                break
        else:
            rows.append([y0, y1, ln.bbox[0], ln.bbox[2], main.origin[1], n, n])
    if not rows:
        return out
    size0 = float(fs["size"] or 0)
    for r in rows:
        for c in list(caps) + [sp.bbox for sp in own]:
            if c[0] < r[2] <= c[2] + 2 * size0 and min(r[1], c[3]) - max(r[0], c[1]) > 0.3 * (r[1] - r[0]):
                r[2] = min(r[2], c[0])
    tb = [min(r[2] for r in rows), min(r[0] for r in rows), max(r[3] for r in rows), max(r[1] for r in rows)]
    for sp in own:  # 덮개가 원문 드롭캡도 가리게
        tb = [min(tb[0], sp.bbox[0]), min(tb[1], sp.bbox[1]), tb[2], max(tb[3], sp.bbox[3])]
    # 줄 상자가 글자보다 낮게 잡히거나 기준선에서 끝나는 글꼴은 괄호·높은 글자의 끝, g·p·y 꼬리가 상자 밖으로 나가
    # 번역을 덮은 자리 위아래에 점처럼 남는다: 글자 영역을 첫 기준선 위 0.8배, 마지막 기준선 아래 0.3배(글자 크기)까지는 잡는다
    size = float(fs["size"] or 0)
    if size > 1:
        tb[1] = min(tb[1], rows[0][4] - 0.8 * size)
        tb[3] = max(tb[3], max(r[4] for r in rows) + 0.3 * size)
    # 첫 줄의 결합 악센트(잉크로 잰 윗변): 줄 상자보다 높이 솟은 겹친 악센트가 덮개 위로 비치지 않게
    acc = [sp.bbox[1] for ln in bx.lines if ln.bbox[1] < rows[0][1] for sp in ln.spans if any(0x300 <= ord(c) <= 0x36F for c in sp.text)]
    if acc:
        tb[1] = min(tb[1], min(acc))
    out["tb"] = [round(v, 2) for v in tb]
    out["bl"] = round(rows[0][4], 2)
    out["nl"] = len(rows)
    if fs["bold"] > 0.6:
        out["b"] = 1
    if colors:
        col = colors.most_common(1)[0][0]
        r_, g_, b_ = (col >> 16) & 255, (col >> 8) & 255, col & 255
        if max(r_, g_, b_) > 60:  # 검정에 가까운 색은 생략
            out["c"] = f"#{col & 0xFFFFFF:06x}"
    if len(rows) >= 2:
        pitches = sorted(b[4] - a[4] for a, b in zip(rows, rows[1:]) if b[4] - a[4] > 0)
        if pitches:
            out["lp"] = round(pitches[len(pitches) // 2], 2)
        W = max(tb[2] - tb[0], 1.0)
        tol = max(1.5, 0.025 * W)
        lefts = [r[2] - tb[0] for r in rows]
        rights = [tb[2] - r[3] for r in rows]
        body = rows[:-1]  # 마지막 줄은 짧을 수 있다
        # 한 블록 안에 문단 끝 줄(짧은 줄)이나 들여 쓴 첫 줄이 몇 개 섞여 있어도 되도록 대부분이면 인정한다
        full_right = sum(1 for r in body if tb[2] - r[3] <= tol)
        # 내어쓰기 목록('(2) The …' 다음 줄들이 번호만큼 들어감)은 둘째 줄부터의 왼쪽 끝을 기준으로 본다(오른쪽 정렬로 잘못 보던 것)
        # (두 줄짜리 가운데 정렬 제목·캡션은 둘째 줄만 들어가 보여 내어쓰기와 닮았으므로 셋째 줄이 있는 글 블록만)
        hang = min(lefts[1:]) if len(rows) >= 3 and bx.kind not in ("title", "heading", "caption") and lefts[0] <= tol < min(lefts[1:]) else 0.0
        flush_left = sum(1 for l in lefts[1:] if l - hang <= tol)
        if full_right >= max(1, 0.75 * len(body)) and flush_left >= 0.75 * len(lefts[1:]):
            out["al"] = "j"
        elif all(abs(l - r) <= 2 * tol for l, r in zip(lefts, rights)) and any(l > 2 * tol for l in lefts):
            out["al"] = "c"
        elif flush_left >= 0.75 * len(lefts[1:]):
            out["al"] = "l"
        elif all(r <= tol for r in rights):
            out["al"] = "r"
        # 첫 줄 들여쓰기(문단 첫머리)
        if lefts[0] > max(2.0, 0.6 * (fs["size"] or 10)) and all(l <= tol for l in lefts[1:]):
            out["ind"] = round(lefts[0], 1)
    return out


CLS_TO_KIND = {
    "title": "title",
    "section-header": "heading",
    "text": "text",
    "list-item": "list",
    "caption": "caption",
    "footnote": "footnote",
    "formula": "formula",
    "table": "table",
    "picture": "figure",
    "page-header": "header",
    "page-footer": "footer",
    "code": "code",
    "orphan": "text",
    "abstract": "abstract",  # 아래는 내 모델(own)에만 있는 종류
    "authors": "authors",
    "keywords": "keywords",
    "reference": "reference",
    "meta": "meta",
    "margin": "margin",
    "index": "index",
    "symbols": "symbols",
}


def _norm_repeat(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip().lower()))[:80]


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9가-힣]", "", (s or "").lower())


def title_hint_from(doc: pymupdf.Document) -> str:
    """PDF 정보(메타데이터 제목, 책갈피 첫 항목)에서 논문 제목 후보를 얻는다(믿을 만할 때만)."""
    cands = [(doc.metadata or {}).get("title") or ""]
    try:
        toc = doc.get_toc(simple=True)
        if toc and int(toc[0][2]) == 1:
            cands.append(toc[0][1])
    except Exception:
        pass
    for c in cands:
        c = re.sub(r"\s+", " ", c or "").strip()
        if len(c) < 12 or len(c.split()) < 3:
            continue
        if re.search(r"(microsoft|\.docx?\b|\.pdf\b|\.tex\b|untitled|^(paper|manuscript|title|article)\b)", c, re.I):
            continue
        return c
    return ""


def _looks_like_prose(bx: Box) -> bool:
    """레이아웃 모델이 '표'로 본 영역이 실제로는 글(초록·키워드 상자 등)인지."""
    texts = [assemble_line(ln.spans)[1] for ln in bx.lines]
    texts = [t for t in texts if t]
    if len(texts) < 3:
        return False
    joined = " ".join(texts)
    long_lines = sum(1 for t in texts if len(t) >= 45)
    digits = sum(c.isdigit() for c in joined)
    sentences = len(re.findall(r"[a-z)\]]\.\s+[A-Z]", joined))
    if re.search(r"\b(keywords?|abstract|a b s t r a c t)\b", joined, re.I) and long_lines >= 3:
        return True
    return long_lines >= 0.6 * len(texts) and sentences >= 2 and digits < 0.08 * len(joined)


def _extend_with_heads(out: list, bx: Box, new: list, cols: list) -> None:
    """bx를 단별로 나눈 상자들(new)을 out에 붙인다. 바로 앞의 머리글들(같은 띠, 상자 위 60pt 안)도 함께 단별로 다시 정렬"""
    run = []
    while out and len(run) < 3 and out[-1].cls in ("section-header", "title") and out[-1].bbox[3] <= bx.bbox[1] + 2 and bx.bbox[1] - out[-1].bbox[3] < 60:
        run.insert(0, out.pop())

    def col_of(b):
        best, bi = -1e9, 0
        for i, (a0, a1) in enumerate(cols):
            ov = min(b.bbox[2], a1) - max(b.bbox[0], a0)
            if ov > best:
                best, bi = ov, i
        return bi

    out.extend(sorted(run + new, key=lambda b: (col_of(b), b.bbox[1])))


def _split_prose_tables(pages: list[PageRaw]) -> None:
    """앞쪽(1~2쪽)의 '표'로 잘못 잡힌 글 상자를 단(column)별 본문 영역으로 나눈다.

    Elsevier 형식의 'ARTICLE INFO | ABSTRACT' 상자가 대표적이다. 나눈 영역은 바로 위의
    머리글(ARTICLE INFO, ABSTRACT)과 단별로 짝지어 읽기 순서를 맞춘다."""
    for pr in pages[:2]:
        W = pr.width
        out: list[Box] = []
        for bx in pr.boxes:
            if not (bx.cls == "table" and bx.lines and _looks_like_prose(bx)):
                out.append(bx)
                continue
            # 줄 시작 x로 단 나누기
            lines = sorted(bx.lines, key=lambda l: l.bbox[0])
            groups: list[list[Line]] = []
            for ln in lines:
                if groups and ln.bbox[0] - max(l.bbox[0] for l in groups[-1]) < 0.08 * W:
                    groups[-1].append(ln)
                else:
                    groups.append([ln])
            new = []
            for g in groups:
                g.sort(key=lambda l: (round((l.bbox[1] + l.bbox[3]) / 2 / 3), l.bbox[0]))
                new.append(Box(page=bx.page, bbox=_union([l.bbox for l in g]), cls="text", lines=g))
            _extend_with_heads(out, bx, new, [(b.bbox[0], b.bbox[2]) for b in new])
        pr.boxes = out


def _body_size(boxes: list) -> float:
    """본문 글자 크기: 글 상자에서 글자 수가 가장 많은 크기"""
    sz = collections.Counter()
    for bx in boxes:
        if bx.cls in ("text", "list-item", "orphan"):
            for ln in bx.lines:
                for sp in ln.spans:
                    n = len(sp.text.strip())
                    if n:
                        sz[round(sp.size, 1)] += n
    return max(sz.items(), key=lambda kv: kv[1])[0] if sz else 10.0


def _split_front_table(pages: list[PageRaw]) -> None:
    """1쪽 위쪽의 '표'가 실은 논문 머리(논문 번호·제목·저자·인용 줄)이면 글자 크기가 같은 줄끼리 글 상자로 나눈다.
    예: SAE 기술 논문은 '2020-01-1572 Published …', 제목(16pt), 저자·소속, 인용 줄을 레이아웃 모델이 한 표로 잡는다.
    표는 제목 후보가 아니어서 파일 이름(논문 번호)이 제목이 되었다. 나눈 상자는 다른 논문처럼 제목·저자·머리글로 정리된다.
    본문보다 1.3배 넘게 큰 줄이 있고, 칸이 나란한 행(진짜 표)이 없을 때만 나눈다."""
    body = _body_size([bx for pr in pages for bx in pr.boxes])

    def cells(lines: list) -> bool:
        for i, a in enumerate(lines):
            for b in lines[i + 1 :]:
                ov = min(a.bbox[3], b.bbox[3]) - max(a.bbox[1], b.bbox[1])
                if ov > 0.5 * min(a.bbox[3] - a.bbox[1], b.bbox[3] - b.bbox[1]):
                    return True
        return False

    for pr in pages[:1]:
        out: list[Box] = []
        for bx in pr.boxes:
            sizes = [_line_size(ln) for ln in bx.lines]
            if not (bx.cls == "table" and bx.lines and bx.bbox[1] < 0.4 * pr.height and max(sizes) >= 1.3 * body and not cells(bx.lines)):
                out.append(bx)
                continue
            groups: list[tuple[list, float]] = []
            for ln, s in zip(bx.lines, sizes):
                if groups and abs(s - groups[-1][1]) < 0.5 and ln.bbox[1] - groups[-1][0][-1].bbox[3] < 1.5 * s:
                    groups[-1][0].append(ln)
                else:
                    groups.append(([ln], s))
            out.extend(Box(page=bx.page, bbox=_union([l.bbox for l in g]), cls="text", lines=g) for g, _ in groups)
        pr.boxes = out


def _side_columns(bx: Box, W: float) -> Optional[tuple[list, list]]:
    """글 상자의 줄들이 서로 가로로 겹치지 않는 왼쪽·오른쪽 두 단으로 나란히 놓였으면 (왼쪽 줄들, 오른쪽 줄들).

    한 문단의 줄들은 가로로 서로 겹치므로(같은 단 안에서 왼쪽 끝이 같다) 나뉘지 않는다. 사이가 넓게 비어 있고
    두 단이 세로로 겹칠 때(나란히 놓였을 때)만 나눈다."""
    lines = [ln for ln in bx.lines if "".join(sp.text for sp in ln.spans).strip()]
    if len(lines) < 4:
        return None
    iv = sorted((ln.bbox[0], ln.bbox[2]) for ln in lines)
    cov = iv[0][1]
    best = None
    for a, b in iv[1:]:
        if a > cov and (best is None or a - cov > best[0]):
            best = (a - cov, cov, a)
        cov = max(cov, b)
    if not best or best[0] < 0.04 * W:
        return None
    split = (best[1] + best[2]) / 2
    left = [ln for ln in lines if ln.bbox[2] <= split]
    right = [ln for ln in lines if ln.bbox[0] >= split]
    if not left or len(right) < 2 or len(left) + len(right) != len(lines):
        return None
    ly0, ly1 = min(l.bbox[1] for l in left), max(l.bbox[3] for l in left)
    ry0, ry1 = min(l.bbox[1] for l in right), max(l.bbox[3] for l in right)
    if min(ly1, ry1) - max(ly0, ry0) < 0.5 * min(ly1 - ly0, ry1 - ry0):
        return None
    key = lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])  # noqa: E731
    return sorted(left, key=key), sorted(right, key=key)


def _split_side_columns(pages: list[PageRaw]) -> None:
    """앞쪽(1~2쪽)에서 레이아웃 모델이 나란한 두 단을 한 글 상자로 묶은 경우 단별로 나눈다.

    Elsevier의 새 형식이 대표적이다: 왼쪽 'Article info' 아래의 편집 정보('Communicated by …')와 키워드 목록,
    오른쪽 'Abstract' 아래의 초록이 한 상자로 잡혀 줄이 번갈아 섞였다. 왼쪽 단은 'Keywords:' 줄과 빈 줄 간격에서
    다시 나누고, 나눈 상자는 바로 위의 머리글(ARTICLE INFO, ABSTRACT)과 단별로 짝지어 읽기 순서를 맞춘다."""
    for pr in pages[:2]:
        W = pr.width
        out: list[Box] = []
        for bx in pr.boxes:
            sides = _side_columns(bx, W) if bx.cls in ("text", "list-item") else None
            if not sides:
                out.append(bx)
                continue
            left, right = sides
            # 왼쪽 단: 'Keywords:' 줄에서, 그리고 줄 간격이 크게 벌어진 곳에서 나눈다
            tops = [l.bbox[1] for l in left]
            steps = sorted(b - a for a, b in zip(tops, tops[1:]) if b > a)
            pitch = steps[len(steps) // 2] if steps else 0
            groups: list[list[Line]] = []
            for i, ln in enumerate(left):
                t = "".join(sp.text for sp in ln.spans).strip()
                gap_break = bool(groups) and pitch > 0 and ln.bbox[1] - left[i - 1].bbox[1] > 1.45 * pitch
                if not groups or KEYWORDS_LEAD_RE.match(t) or KEYWORDS_RE.match(t) or gap_break:
                    groups.append([ln])
                else:
                    groups[-1].append(ln)
            new = [Box(page=bx.page, bbox=_union([l.bbox for l in g]), cls="text", lines=g) for g in groups]
            new.append(Box(page=bx.page, bbox=_union([l.bbox for l in right]), cls=bx.cls, lines=right))
            cols = [(min(l.bbox[0] for l in left), max(l.bbox[2] for l in left)), (min(l.bbox[0] for l in right), max(l.bbox[2] for l in right))]
            _extend_with_heads(out, bx, new, cols)
        pr.boxes = out


def _is_abstract_head(lines: list) -> bool:
    return re.sub(r"[\s:.—–-]", "", "".join(sp.text for ln in lines for sp in ln.spans)).lower() == "abstract"


def _indent_paragraphs(bx: Box, ended: bool = False) -> list[Box]:
    """한 상자에 든 여러 문단을 첫 줄 들여쓰기로 나눈다. 앞 줄이 짧게 끝나고 다음 줄이 들여 쓰였을 때만 새 문단으로 본다.
    ended: 앞 줄이 문장 부호로 끝나야 한다(본문 영역 어디에나 쓸 때: '… is given by' 아래에 들여 놓인 식 줄은 새 문단이 아니다)."""
    ls = bx.lines
    sizes = [sp.size for ln in ls for sp in ln.spans if sp.text.strip()]
    if len(ls) < 3 or not sizes:
        return [bx]
    size = statistics.median(sizes)
    left, right = min(ln.bbox[0] for ln in ls), max(ln.bbox[2] for ln in ls)
    groups = [[ls[0]]]
    # 앞 줄이 오른쪽 끝까지 꽉 차 있어도, 문장 부호로 끝나고 이 영역의 줄 대부분이 왼쪽 끝에 붙어 있으면(내어 쓴 목록·참고문헌이 아니면) 새 문단
    flush = sum(1 for ln in ls if ln.bbox[0] - left <= 0.3 * size) >= 0.7 * len(ls)
    for prev, ln in zip(ls, ls[1:]):
        indented = 0.6 * size < ln.bbox[0] - left < 4 * size and ln.bbox[1] > prev.bbox[1] + 0.5 * size
        done = bool(TERMINAL_RE.search(_line_text(prev)))
        if indented and ((prev.bbox[2] < right - 2 * size and (not ended or done)) or (ended and done and flush and re.match(r"[A-Z]", _line_text(ln)))):
            groups.append([ln])
        else:
            groups[-1].append(ln)
    return [Box(page=bx.page, bbox=_union([ln.bbox for ln in g]), cls=bx.cls, lines=g) for g in groups] if len(groups) > 1 else [bx]


def _split_lead_label(pages: list[PageRaw]) -> None:
    """앞쪽(1~2쪽) 글 상자의 첫 줄이 'Abstract' 머리글뿐이면 따로 뗀다. 엘스비어는 'A B S T R A C T' 아래 가로줄, 그 밑에 초록인데
    레이아웃 모델이 한 상자로 잡는다. 머리글은 소제목이 되어 원문 그대로 보이고, 번역은 가로줄 밑의 문단에만 덮인다.
    머리글 바로 아래 초록 상자에 문단이 여럿이면(들여쓰기, 줄 사이는 붙어 있음) 문단마다 나눈다."""
    for pr in pages[:2]:
        out: list[Box] = []
        for bx in pr.boxes:
            parts = [bx]
            if (
                bx.cls in ("text", "list-item")
                and len(bx.lines) > 1
                and _is_abstract_head(bx.lines[:1])
                and all(l.bbox[1] >= bx.lines[0].bbox[3] - 1 for l in bx.lines[1:])
            ):
                out.append(Box(page=bx.page, bbox=_union([bx.lines[0].bbox]), cls="section-header", lines=bx.lines[:1]))
                parts = [Box(page=bx.page, bbox=_union([l.bbox for l in bx.lines[1:]]), cls=bx.cls, lines=bx.lines[1:])]
            after_head = bool(out) and out[-1].cls == "section-header" and _is_abstract_head(out[-1].lines)
            for b in parts:
                out.extend(_indent_paragraphs(b) if after_head and b.cls == "text" else [b])
        pr.boxes = out


CREDIT_ROLE_RE = re.compile(r"\b(?:Writing|Conceptuali[sz]ation|Methodology|Software|Validation|Formal analysis|Investigation|Resources|Data curation|Visuali[sz]ation|Supervision|Project administration|Funding acquisition)\b")
CREDIT_RE = re.compile(r"^[A-Z][\w.\-’' ]{1,40}: (?:Writing|Conceptuali[sz]ation|Methodology|Software|Validation|Formal analysis|Investigation|Resources|Data curation|Visuali[sz]ation|Supervision|Project administration|Funding acquisition)\b")
LIST_ITEM_LINE_RE = re.compile(r"^\s*(\(?\d{1,2}[.)]|\((?:[a-z]|[ivx]{1,4})\)|[A-Z][a-z]+ \d+:)\s")
STEP_LABEL_RE = re.compile(r"^\s*(Step|Stage|Phase|Part|Case)\s+\d+\s*:.*:\s*$")
# 기호 정의 줄: 짧은 기호, '=', 소문자 낱말 설명('N = number of possible realizations')
DEF_LINE_RE = re.compile(r"^\s*[^\s=]{1,6}\s*=\s+[a-z]{2,}|^\s*[A-Za-z][\w/]{0,9}\s+[-–—]\s+[A-Za-z]{2,}")  # (약어 목록 'FE - finite element'도)


def _split_step_labels(pages: list[PageRaw]) -> None:
    """글 상자 안 첫 줄이 아닌 자리에 단계 이름표 줄('Step 2: First set of PCE and coordinate transformation:')이 있으면 그 줄부터
    따로 뗀다. 표처럼 늘어선 단계 목록에서 앞 항목('3. Create …')의 끝에 붙어 번역되던 것"""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            cuts = [i for i, ln in enumerate(bx.lines) if i and bx.cls in ("text", "list-item") and STEP_LABEL_RE.match(_line_text(ln)) and ln.bbox[0] - bx.bbox[0] < 2]
            # 한 상자에 든 목록 항목('1) …', '(a) …', '(iv) …', 'Plate 2: …')이 두 줄 넘게 같은 자리에서 시작하면 항목마다 나눈다
            # (번호 줄 앞 줄이 문장 끝이거나 짧을 때만: 낱말 'Plate 2:'처럼 이름표인 번호는 그냥). 한 문단으로 번역되어 항목 번호가 줄 가운데에 섞이던 것
            items = [i for i, ln in enumerate(bx.lines) if bx.cls in ("text", "list-item") and LIST_ITEM_LINE_RE.match(_line_text(ln))] if len(bx.lines) >= 2 else []
            xs = [bx.lines[i].bbox[0] for i in items]
            aligned = [i for i, x in zip(items, xs) if sum(1 for y in xs if abs(y - x) <= 3) >= 2 or abs(x - bx.bbox[0]) <= 3]
            # 기호 정의 줄('N = number of possible realizations', 'l = number of values …')이 두 줄 넘게 같은 자리에서 시작하면 줄마다 나눈다
            # (한 문단으로 번역되어 'N = … 수 L = … 수'처럼 정의가 한 줄에 붙던 것)
            defs = [i for i, ln in enumerate(bx.lines) if bx.cls == "text" and DEF_LINE_RE.match(_line_text(ln))]
            dx = [bx.lines[i].bbox[0] for i in defs]
            defs = [i for i, x in zip(defs, dx) if sum(1 for y in dx if abs(y - x) <= 3) >= 2]
            if len(defs) >= 2:
                cuts += [-i for i in defs if i and -i not in cuts]
            if len(aligned) >= 2:
                for i in aligned:
                    prev = bx.lines[i - 1] if i else None
                    named = bool(re.match(r"^\s*[A-Z][a-z]+ \d+:", _line_text(bx.lines[i])))
                    if prev is not None and (named or re.search(r"[.;:)]\s*$", _line_text(prev)) or prev.bbox[2] < bx.bbox[2] - 8) and i not in cuts:
                        cuts.append(-i)  # (음수: 이름표 한 줄만이 아니라 다음 번호 줄까지가 한 항목)
            cuts = sorted(cuts, key=abs)
            if not cuts:
                out.append(bx)
                continue
            starts = [abs(c) for c in cuts]
            for a, b in zip([0] + starts, starts + [len(bx.lines)]):
                for part in ([bx.lines[a:a + 1], bx.lines[a + 1:b]] if a in cuts else [bx.lines[a:b]]):
                    if part:
                        out.append(Box(page=bx.page, bbox=_union([l.bbox for l in part]), cls=bx.cls, level=bx.level, lines=part))
        pr.boxes = out


def _split_title_lead(pages: list[PageRaw]) -> None:
    """1쪽 제목 상자 맨 위에 작은 글자 줄(학회·학술지 이름 등)이 같이 잡히면 따로 뗀다.
    예: Procedia의 'X International Conference …, EURODYN 2017'(12pt) 바로 아래 제목(17pt)을 레이아웃 모델이 한 상자로 잡는다.
    뗀 줄은 제목 위의 글이라 머리글(meta)로 정리된다. 제목 아래 작은 줄은 부제일 수 있어 그대로 둔다.
    그 쪽에서 가장 큰 글자의 상자이고 쪽 위쪽 40% 안에 있을 때만 뗀다(레이아웃 모델이 제목을 그냥 글로 보기도 해서 종류는 보지 않는다)."""

    def size(ln: Line) -> float:
        return max((sp.size for sp in ln.spans if sp.text.strip()), default=0)

    for pr in pages[:1]:
        # (문단 첫 글자를 크게 쓴 드롭캡 'U' 한 글자 줄은 빼고 잰다: SAE 논문에서 제목보다 커서 제목 위의 '2022-01-0951 Published …' 줄을 떼지 못했다)
        top = max((size(ln) for bx in pr.boxes for ln in bx.lines if len(_line_text(ln).strip()) > 2), default=0)
        out: list[Box] = []
        for bx in pr.boxes:
            sizes = [size(ln) for ln in bx.lines]
            big = max(sizes, default=0)
            lead = next((i for i, s in enumerate(sizes) if s >= 0.85 * big), 0)
            # (SAE 논문 번호·게재일 줄 '2022-01-0951 Published 15 Jun 2022'은 제목보다 큰 소제목(18pt)이 있는 쪽에서도 뗀다)
            pub = lead and all(re.search(r"^\s*\d{4}-\d{2}-\d{4}\b|\bPublished\s+\d", _line_text(l)) for l in bx.lines[:lead])
            if lead and bx.cls in ("title", "text", "section-header") and (big >= 0.95 * top or pub) and bx.bbox[1] < 0.4 * pr.height:
                out.append(Box(page=bx.page, bbox=_union([l.bbox for l in bx.lines[:lead]]), cls="text", lines=bx.lines[:lead]))
                out.append(Box(page=bx.page, bbox=_union([l.bbox for l in bx.lines[lead:]]), cls=bx.cls, lines=bx.lines[lead:]))
            else:
                out.append(bx)
        pr.boxes = out


_PROSE_TOKEN_RE = re.compile(r"[A-Za-z]+|[가-힣]+")
# 문장에 흔히 나오는 기능어(이런 낱말이 섞여 있어야 '문장'으로 본다)
_FUNC_WORDS = {
    "the", "of", "and", "is", "are", "where", "which", "that", "with", "for", "to", "in", "by", "as", "be", "this",
    "we", "it", "on", "an", "from", "at", "its", "or", "can", "has", "have", "was", "were", "these", "those", "their",
    "such", "then", "thus", "here", "there", "between", "into", "each", "not", "also", "when", "our", "us", "let",
    "since", "hence", "therefore", "so", "who", "whose", "while", "than", "both", "any", "some", "may", "will",
    "would", "should", "must", "been", "being", "they", "them", "one", "other", "only", "same", "very", "more",
    "most", "about", "after", "before", "under", "over", "through", "same", "but", "however", "because", "called",
    "follows", "following", "given", "obtain", "obtained", "defined", "denotes", "denote", "denoted", "represents",
}
# 수식에 낱말처럼 나오는 함수·연산 이름
_MATH_NAMES = {
    "log", "exp", "sin", "cos", "tan", "sec", "csc", "cot", "max", "min", "lim", "det", "sup", "inf", "arg", "argmin",
    "argmax", "mod", "tr", "trace", "diag", "sgn", "sign", "var", "cov", "erf", "erfc", "deg", "dim", "ker", "rank",
    "span", "sinh", "cosh", "tanh", "arcsin", "arccos", "arctan", "real", "imag", "vec", "vect", "rms", "std", "const",
    "grad", "div", "curl", "rot", "sinc", "floor", "ceil", "gcd", "lcm", "otherwise", "approx", "abs", "proj", "null",
}
_VOWEL_RE = re.compile(r"[aeiouy]", re.I)


def _rows_of(lines: list) -> list[list]:
    """줄을 행으로 묶는다(식과 식 번호처럼 같은 높이의 줄은 한 행)"""
    rows: list[list] = []
    for ln in sorted(lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])):
        h = max(ln.bbox[3] - ln.bbox[1], 0.1)
        if rows:
            r0 = min(l.bbox[1] for l in rows[-1])
            r1 = max(l.bbox[3] for l in rows[-1])
            if min(ln.bbox[3], r1) - max(ln.bbox[1], r0) > 0.5 * min(h, r1 - r0):
                rows[-1].append(ln)
                continue
        rows.append([ln])
    return rows


def _row_prose_stats(lines: list) -> tuple[int, int, int, int]:
    """(기능어 수, 낱말 수, 낱말 글자 수, 공백 아닌 글자 수). 수식 글꼴의 글자는 낱말로 세지 않는다."""
    stop = words = pchars = nonsp = 0
    # 행의 본문 글자 크기: 그 크기 이상의 글자가 행의 1/4 넘게 되는 가장 큰 크기(첨자가 더 많은 식 행, 큰 ∑ 하나가 낀 문장 행 모두에서)
    sized = sorted(((sp.size, len(sp.text.strip())) for ln in lines for sp in ln.spans if sp.text.strip()), reverse=True)
    total, acc, main = sum(n for _z, n in sized), 0, 0.0
    for z, n in sized:
        acc += n
        if acc >= 0.25 * total:
            main = z
            break
    for ln in lines:
        for sp in ln.spans:
            nonsp += sum(1 for c in sp.text if not c.isspace())
            # 첨자로 쓴 이름표(f^int, H^Base)는 문장의 낱말이 아니다
            if _is_math_font(sp.font) or sp.size < 0.86 * main:
                continue
            for t in _PROSE_TOKEN_RE.findall(sp.text):
                lo = t.lower()
                if "가" <= t[0] <= "힣":
                    if len(t) < 2:
                        continue
                    stop += 1  # 한국어 낱말은 조사가 붙어 있어 낱말마다 문장의 증거로 센다
                elif lo in _FUNC_WORDS:
                    stop += 1
                elif lo in _MATH_NAMES or not _VOWEL_RE.search(t):
                    continue
                elif not ((t.islower() and len(t) >= 3) or (len(t) >= 4 and t[0].isupper() and t[1:].islower())):
                    continue
                words += 1
                pchars += len(t)
    return stop, words, pchars, nonsp


def _pure_words(row: list) -> bool:
    """낱말과 문장 부호뿐인 행('and', 'where:', 'weight.', 'for bilinear elements it becomes'): 수식 상자에 들어 있어도 글이다.
    기능어가 있거나 문장 부호로 끝나야 한다(함수 이름 'max', 변수 이름표만 있는 행은 아니다)."""
    text = " ".join(_line_text(l) for l in row).strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z ,.:;’'\-]*", text) or any(_is_math_font(sp.font) for l in row for sp in l.spans if sp.text.strip()):
        return False
    toks = [t.lower() for t in _PROSE_TOKEN_RE.findall(text)]
    return all(len(t) >= 2 and t not in _MATH_NAMES for t in toks) and (any(t in _FUNC_WORDS for t in toks) or text[-1] in ".:,;")


def _split_formula_prose(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 수식과 그 앞뒤의 설명 문장을 한 '수식' 상자로 묶은 경우, 문장 행을 글 상자로 떼어 낸다.
    (예: 식 (17) 아래 'where i = 1, …, and ν is the transformed frequency axis …' 몇 줄이 수식으로 잡혀 번역되지 않던 문제)

    문장 행: 기능어(the, and, where…)와 보통 낱말이 충분하고, 글자의 상당 부분이 낱말이며, 단의 왼쪽 끝에서 시작한다
    (가운데에 놓인 수식 행과 구별). 잘못 떼면 수식이 번역 글자로 덮이므로 기준을 보수적으로 잡는다."""
    for pr in pages:
        texts = [b for b in pr.boxes if b.cls in ("text", "list-item") and b.lines]
        out: list[Box] = []
        for bx in pr.boxes:
            if bx.cls != "formula" or not bx.lines:
                out.append(bx)
                continue
            rows = _rows_of(bx.lines)
            stats = [_row_prose_stats(r) for r in rows]
            if len(rows) == 1:
                # 한 줄 전체가 문장(각주, 수식이 든 목록 항목)인데 수식으로 잡힌 것: 기능어와 낱말이 넉넉하면 글이다
                stop, words, pchars, nonsp = stats[0]
                if (stop >= 2 and words >= 6 and pchars >= 0.5 * max(nonsp, 1)) or _pure_words(rows[0]):
                    bx.cls = "text"
                out.append(bx)
                continue
            cand = [st[0] >= 1 and st[1] >= 3 and st[2] >= 0.35 * max(st[3], 1) for st in stats]
            # 'Where'로 시작하는 설명 행(낱말 사이 빈칸이 없어 'WhereY(1+2)OL=…istheinterface'로 뽑혀 낱말 수가 모자란 것)
            where = [st[0] >= 2 and bool(re.match(r"^\s*[Ww]here(?![a-z])", " ".join(_line_text(l) for l in r))) for st, r in zip(stats, rows)]
            if not any(cand) and not any(where) and not any(_pure_words(r) for r in rows):
                out.append(bx)
                continue
            # 단의 왼쪽 끝: 이 상자와 가로로 크게 겹치는 글 상자들의 왼쪽 끝(가운데값). 없으면 상자 왼쪽 끝.
            ov = [t.bbox[0] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
            col_left = sorted(ov)[len(ov) // 2] if ov else bx.bbox[0]
            prose = [False] * len(rows)
            i = 0
            while i < len(rows):
                if not cand[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < len(rows) and cand[j + 1]:
                    j += 1
                stop = sum(stats[k][0] for k in range(i, j + 1))
                words = sum(stats[k][1] for k in range(i, j + 1))
                frac = sum(stats[k][2] for k in range(i, j + 1)) / max(1, sum(stats[k][3] for k in range(i, j + 1)))
                left = 0
                for k in range(i, j + 1):
                    fs = max((sp.size for l in rows[k] for sp in l.spans), default=10.0)
                    if min(l.bbox[0] for l in rows[k]) - col_left <= max(2.5 * fs, 12.0):
                        left += 1
                if ((stop >= 2 and words >= 5 and frac >= 0.5) or (stop >= 1 and words >= 5 and frac >= 0.75)) and 2 * left >= j - i + 1:
                    for k in range(i, j + 1):
                        prose[k] = True
                i = j + 1
            # 단 왼쪽 끝에서 시작하는 'Where' 설명 행도 글이다
            for k, r in enumerate(rows):
                fs = max((sp.size for l in r for sp in l.spans), default=10.0)
                if not prose[k] and where[k] and min(l.bbox[0] for l in r) - col_left <= max(2.5 * fs, 12.0):
                    prose[k] = True
            # 식과 식 사이의 'and', 'where:'처럼 낱말뿐인 행은 문장 행이 따로 없어도 글이다(떼지 않으면 수식 그림 속에 영어로 남는다)
            prose = [f or _pure_words(r) for f, r in zip(prose, rows)]
            if not any(prose):
                out.append(bx)
                continue
            # 문단의 짧은 마지막 줄('derived as', 'H′, and H′ as'): 문장 행 바로 아래에 같은 줄 간격으로 이어지고 단 왼쪽 끝에서
            # 시작하는 행은 낱말이 적어도 그 문단의 줄이다(번호 붙은 식 행은 아니다). 떼지 않으면 그 줄만 수식 그림 속에 영어로 남는다
            rights = [t.bbox[2] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
            col_right = max(bx.bbox[2], sorted(rights)[len(rights) // 2] if rights else bx.bbox[2])
            base = [_line_main([sp for l in r for sp in l.spans]) for r in rows]
            for k in range(1, len(rows)):
                # (낱말 없는 짧은 줄도, 윗줄 문장이 끝나지 않았으면 그 문장의 끝이다: '… the inverse of the mass matrix' 다음 줄의 'M'. 기호뿐인 '∫ ∮ ∮'은 아니다)
                tail = stats[k][3] <= 3 and bool(re.search(r"[A-Za-z0-9]", "".join(sp.text for l in rows[k] for sp in l.spans))) and not re.search(r"[.:;!?]\s*$", "".join(sp.text for l in rows[k - 1] for sp in l.spans))
                if prose[k] or not prose[k - 1] or (stats[k][0] < 1 and stats[k][1] < 2 and not tail):
                    continue
                size = base[k - 1][0]
                pitch = base[k][1] - base[k - 1][1]
                usual = base[k - 1][1] - base[k - 2][1] if k >= 2 and prose[k - 2] else 1.45 * size
                if (
                    abs(base[k][0] - size) <= 0.05 * size
                    and 0 < pitch <= 1.25 * usual
                    and min(l.bbox[0] for l in rows[k]) - col_left <= 0.5 * size
                    and not _display_row(rows[k], col_right)[0]
                ):
                    prose[k] = True
            # 연속한 같은 종류의 행끼리 상자로(줄 순서는 원래 상자의 읽기 순서를 그대로 따른다)
            row_of = {id(l): k for k, r in enumerate(rows) for l in r}
            groups: list[tuple[bool, set]] = []
            for k in range(len(rows)):
                if groups and groups[-1][0] == prose[k]:
                    groups[-1][1].add(k)
                else:
                    groups.append((prose[k], {k}))
            for f, ks in groups:
                lines = [l for l in bx.lines if row_of.get(id(l)) in ks]
                if not lines:
                    continue
                nb = Box(page=bx.page, bbox=_union([l.bbox for l in lines]), cls="text" if f else "formula", lines=lines)
                if not f:
                    nb.table_md = bx.table_md
                out.append(nb)
        pr.boxes = out


_RELATIONS = set("=≠<>≤≥≈≡≃≅∼∝≪≫∈⊂⊆→↦")
_EQNUM_TAIL_RE = re.compile(r"\((?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,3})*[a-z]?\)$")


def _row_chars(row: list) -> list:
    """행(줄 목록)의 공백 아닌 글자들 (글자, x0, x1, 글꼴 크기, 수식 글꼴인가) — x 순서"""
    out = []
    for ln in row:
        for sp in ln.spans:
            nonsp = [c for c in sp.text if not c.isspace()]
            if not nonsp:
                continue
            if sp.chars and len(sp.chars) == len(nonsp):
                xs = list(sp.chars)
            else:
                w = (sp.bbox[2] - sp.bbox[0]) / len(nonsp)
                xs = [(sp.bbox[0] + k * w, sp.bbox[0] + (k + 1) * w) for k in range(len(nonsp))]
            mf = _is_math_font(sp.font)
            out.extend((c, x[0], x[1], sp.size, mf) for c, x in zip(nonsp, xs))
    out.sort(key=lambda t: (t[1] + t[2]) / 2)
    return out


def _display_row(row: list, col_right: float) -> tuple[bool, bool]:
    """(번호 붙은 식 행인가, 낱말 없는 수식 행인가).
    번호 붙은 식 행: 오른쪽 끝(단의 오른쪽 끝 근처)에 떨어져 있는 '(13)' 같은 번호와, 거의 수식으로만 된 나머지."""
    chars = _row_chars(row)
    # 글자·숫자 없이 기호만 있는 행(따로 뽑힌 적분 기호·큰 괄호, 글자 정보 없는 □)은 수식 행이다
    if chars and not any(c[0].isalnum() for c in chars):
        return False, True
    if len(chars) < 2:
        return False, False
    stop, words, _pc, _ns = _row_prose_stats(row)
    rich, plain = assemble_line([sp for ln in row for sp in ln.spans])
    in_math = sum(len(plain_from_rich(m)) - plain_from_rich(m).count(" ") for m in _M_RE.findall(rich))
    letters = sum(1 for c in chars if c[0].isalpha())
    fs = max((c[3] for c in chars), default=10.0)
    joined = "".join(c[0] for c in chars)
    m = _EQNUM_TAIL_RE.search(joined)
    numbered = False
    if m and stop <= 1 and words <= 1:
        k = len(joined) - len(m.group(0))
        body = chars[:k]
        num = chars[k:]
        if len(body) >= 3:
            gap = num[0][1] - max(c[2] for c in body)
            near_right = num[-1][2] >= col_right - 2.5 * fs
            # 변수를 본문 글꼴(굵은 글씨 등)로 짠 논문은 수식 글꼴 글자가 적다: 낱말이 거의 없고(위에서 걸렀다) 등호·부등호가 있으면 식이다
            mathy = in_math >= 0.5 * len(body) or sum(1 for c in body if c[4]) >= 0.5 * len(body) or any(c[0] in _RELATIONS for c in body)
            numbered = gap >= 1.2 * fs and near_right and mathy
    math_only = stop == 0 and words == 0 and len(chars) >= 2 and (in_math >= 0.6 * len(chars) or (letters <= 1 and in_math > 0))
    return numbered, math_only


def _split_text_display_math(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 번호 붙은 식(본문 사이에 따로 놓인 식 '… (13)')을 본문 상자로 잡거나 앞뒤 문단과 한 상자로 묶은 경우,
    식 행을 수식 상자로 떼어 낸다. 떼어 내지 않으면 식이 번역 문단 속 글자 사이에 끼어 작은 그림으로 들어간다.

    식 행: 행의 오른쪽 끝(단의 오른쪽 끝 근처)에 크게 떨어진 식 번호가 있고 나머지가 거의 수식인 행.
    그 바로 위아래에 붙은, 낱말 없이 수식만 있는 행(여러 줄 식)도 함께 뗀다. 상자 전체가 수식 행뿐이면 상자를 수식으로."""
    for pr in pages:
        texts = [b for b in pr.boxes if b.cls in ("text", "list-item") and b.lines]
        out: list[Box] = []
        pending: list[Box] = []  # 그림 영역에서 뗀 식: 읽는 순서에서 같은 단의 그 아래 첫 상자 앞에 넣는다
        for bx in pr.boxes:
            if bx.cls in ("picture", "table") and 0 < len(bx.lines) <= 120:
                # 그림·표로 잡힌 번호 붙은 식: 모든 행이 번호 붙은 식 행이거나 수식만 있는 행이면 수식이다(표는 번호 행이 둘 이상,
                # 한 행뿐인 표는 그 행이 번호 붙은 식 행이면: 'JY = M(…). (36)'이 표로 잡혀 'equation (36)' 링크가 안 되던 것)
                rows = _rows_of(bx.lines)
                info = [_display_row(r, bx.bbox[2]) for r in rows]
                stats = list(map(_row_prose_stats, rows))
                wordless = [st[0] == 0 and st[1] == 0 for st in stats]
                numbered = sum(n for n, _m in info)
                if len(bx.lines) <= 40 and numbered >= (2 if bx.cls == "table" and len(rows) > 1 else 1) and all(n or m or w for (n, m), w in zip(info, wordless)):
                    bx.cls = "formula"
                    bx.table_md = ""
                elif bx.cls == "table" and numbered >= 1 and sum(1 for st in stats if st[0] >= 2 and st[1] >= 5) >= 3:
                    # 식 번호 '(37)'과 'where: p is a vector of …' 같은 문장이 든 표는 본문이다(번역에서 통째로 빠지던 것)
                    bx.cls = "text"
                    bx.table_md = ""
                elif bx.cls == "picture" and (numbered or any(_EQNUM_ONLY_RE.match(" ".join(_line_text(l) for l in r)) for r in rows)):
                    # 그림 영역이 그 위·아래의 번호 붙은 식까지 넓게 잡힌 쪽(SIX BOUNDARY … 7·8·11쪽 식 (2.8)·(2.13)·(3.5)이 그림 글자로 묻혀
                    # 번역·대조 보기에서 빠지던 것): 번호 붙은 식 행과 위아래로 붙은 수식 행(등호가 있고 낱말이 둘 이하인 행도)을 수식 상자로 떼고,
                    # 식이 그림의 위나 아래 끝이면 그림 영역도 그 앞까지 줄인다
                    top = lambda k: min(l.bbox[1] for l in rows[k])  # noqa: E731
                    bot = lambda k: max(l.bbox[3] for l in rows[k])  # noqa: E731
                    rel = lambda k: any(c in _RELATIONS for l in rows[k] for sp in l.spans for c in sp.text)  # noqa: E731
                    mathrow = lambda k: info[k][1] or (rel(k) and stats[k][1] <= 2)  # noqa: E731
                    # 두 줄 식 사이에 번호만 따로 한 행으로 뽑힌 것('(2.13)'): 그림 오른쪽 끝에 있고 바로 위나 아래 행이 수식 행이면 번호 붙은 식
                    fs0 = max((sp.size for ln in bx.lines for sp in ln.spans), default=10.0)
                    eq = [
                        n or (
                            bool(_EQNUM_ONLY_RE.match(" ".join(_line_text(l) for l in rows[k])))
                            and max(l.bbox[2] for l in rows[k]) >= bx.bbox[2] - 2.5 * fs0
                            and ((k > 0 and mathrow(k - 1) and top(k) - bot(k - 1) <= fs0) or (k + 1 < len(rows) and mathrow(k + 1) and top(k + 1) - bot(k) <= fs0))
                        )
                        for k, (n, _m) in enumerate(info)
                    ]
                    fs = max((sp.size for k, r in enumerate(rows) if eq[k] for ln in r for sp in ln.spans), default=10.0)
                    changed = True
                    while changed:
                        changed = False
                        for k in range(len(rows)):
                            if not eq[k] and mathrow(k) and (
                                (k > 0 and eq[k - 1] and top(k) - bot(k - 1) <= 1.0 * fs) or (k + 1 < len(rows) and eq[k + 1] and top(k + 1) - bot(k) <= 1.0 * fs)
                            ):
                                eq[k] = changed = True
                    keep = [k for k in range(len(rows)) if not eq[k]]
                    if keep and any(eq):  # 번호 모양 행이 있어도 뗄 식이 없으면 그림 그대로(교재 장 PDF가 빈 forms로 멈추던 것)
                        groups: list[list[int]] = []
                        for k in range(len(rows)):
                            if eq[k]:
                                if groups and groups[-1][-1] == k - 1:
                                    groups[-1].append(k)
                                else:
                                    groups.append([k])
                        forms = [Box(page=bx.page, bbox=_union([l.bbox for k in g for l in rows[k]]), cls="formula", lines=[l for k in g for l in rows[k]]) for g in groups]
                        bx.lines = [l for k in keep for l in rows[k]]
                        kt, kb = min(top(k) for k in keep), max(bot(k) for k in keep)
                        x0, y0, x1, y1 = bx.bbox
                        if all(f.bbox[1] >= kb for f in forms):
                            bx.bbox = (x0, y0, x1, max(kb, min(y1, min(f.bbox[1] for f in forms) - 1)))
                        elif all(f.bbox[3] <= kt for f in forms):
                            bx.bbox = (x0, min(kt, max(y0, max(f.bbox[3] for f in forms) + 1)), x1, y1)
                        out.append(bx)
                        pending.extend(forms)
                        continue
                if bx.cls != "text":
                    out.append(bx)
                    continue
            if bx.cls != "text" or not bx.lines:
                out.append(bx)
                continue
            rows = _rows_of(bx.lines)
            ov = [t.bbox[2] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
            col_right = max(bx.bbox[2], sorted(ov)[len(ov) // 2] if ov else bx.bbox[2])
            info = [_display_row(r, col_right) for r in rows]
            eq = [n for n, _m in info]
            fs = max((sp.size for ln in bx.lines for sp in ln.spans), default=10.0)
            top = lambda k: min(l.bbox[1] for l in rows[k])  # noqa: E731
            bot = lambda k: max(l.bbox[3] for l in rows[k])  # noqa: E731
            # 번호 없이 따로 놓인 식: 낱말 없이 수식만 있고 등호가 든 행이 위아래 문장 줄과 줄 간격보다 눈에 띄게 떨어져 있다
            for k in range(len(rows)):
                if len(rows) > 1 and not eq[k] and info[k][1] and any(c in _RELATIONS for l in rows[k] for sp in l.spans for c in sp.text):
                    gaps = ([top(k) - bot(k - 1)] if k else []) + ([top(k + 1) - bot(k)] if k + 1 < len(rows) else [])
                    eq[k] = min(gaps) >= 0.6 * fs
            if not any(eq):
                # 번호 없이 따로 놓인 한 줄 식('E(t, x, y) = Ae^{iωf_L(t,x,y)},')이 제 상자로 잡힌 경우: 단의 왼쪽보다 들여 쓰고 폭이 좁으며,
                # 기능어 없이(낱말 하나까지) 등호·부등호가 있다. 본문으로 두면 다음 문단에 붙어 식이 글자 사이에 작게 들어간다
                lefts = [t.bbox[0] for t in texts if min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.5 * min(t.bbox[2] - t.bbox[0], bx.bbox[2] - bx.bbox[0])]
                col_left = min(bx.bbox[0], sorted(lefts)[len(lefts) // 2] if lefts else bx.bbox[0])
                stop, words, _pc, _ns = _row_prose_stats(rows[0])
                lone = (len(rows) == 1 and stop == 0 and words <= 1 and bx.bbox[0] >= col_left + 1.5 * fs
                        and bx.bbox[2] - bx.bbox[0] <= 0.6 * (col_right - col_left) and any(c in _RELATIONS for l in rows[0] for sp in l.spans for c in sp.text))
                if (all(mo for _n, mo in info) and len(rows) <= 6) or lone:
                    bx.cls = "formula"
                out.append(bx)
                continue
            # 번호 붙은 식 행 위아래로 붙어 있는 수식만 있는 행(여러 줄 식)
            changed = True
            while changed:
                changed = False
                for k in range(len(rows)):
                    if eq[k]:
                        continue
                    if not info[k][1]:
                        continue
                    near = (k > 0 and eq[k - 1] and top(k) - bot(k - 1) <= 1.0 * fs) or (k + 1 < len(rows) and eq[k + 1] and top(k + 1) - bot(k) <= 1.0 * fs)
                    if near:
                        eq[k] = True
                        changed = True
            row_of = {id(l): k for k, r in enumerate(rows) for l in r}
            groups: list[tuple[bool, set]] = []
            for k in range(len(rows)):
                if groups and groups[-1][0] == eq[k]:
                    groups[-1][1].add(k)
                else:
                    groups.append((eq[k], {k}))
            for f, ks in groups:
                lines = [l for l in bx.lines if row_of.get(id(l)) in ks]
                if not lines:
                    continue
                out.append(Box(page=bx.page, bbox=_union([l.bbox for l in lines]), cls="formula" if f else "text", lines=lines))
        for f in pending:
            col = [j for j, o in enumerate(out) if min(o.bbox[2], f.bbox[2]) > max(o.bbox[0], f.bbox[0]) and o.cls not in ("page-header", "page-footer")]
            below = [j for j in col if out[j].bbox[1] >= f.bbox[1] - 1]
            out.insert(below[0] if below else (col[-1] + 1 if col else len(out)), f)
        pr.boxes = out


def _split_formula_at_text(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 위아래 두 식과 그 사이의 글 한 줄을 한 '수식' 영역으로 크게 잡고, 그 글 줄만 따로 글 상자로 잡은 경우
    (식 (9) … 'Introducing the vector notations' … 식 (10)(11)), 수식 상자를 그 글 상자의 위와 아래로 나눈다.
    나누지 않으면 글 상자가 수식 상자 안에 들어가 읽는 순서에서 식이 글 사이에 오지 않고, 식 앞뒤의 문장 조각이 한 문단으로
    이어져 번역이 한쪽에 몰렸다."""
    for pr in pages:
        texts = [b for b in pr.boxes if b.cls in ("text", "list-item") and b.lines]
        out: list[Box] = []
        moves: list[tuple] = []
        used: set = set()
        for bx in pr.boxes:
            parts = [bx]
            between: list = []
            if bx.cls == "formula" and len(bx.lines) >= 2:
                inner = sorted(
                    (t for t in texts if bx.bbox[1] < t.bbox[1] and t.bbox[3] < bx.bbox[3]
                     and min(t.bbox[2], bx.bbox[2]) - max(t.bbox[0], bx.bbox[0]) > 0.3 * (t.bbox[2] - t.bbox[0])),
                    key=lambda t: t.bbox[1],
                )
                for t in inner:
                    if id(t) in used:
                        continue
                    last = parts[-1]
                    cy = lambda l: (l.bbox[1] + l.bbox[3]) / 2  # noqa: E731
                    up = [l for l in last.lines if cy(l) < t.bbox[1]]
                    down = [l for l in last.lines if cy(l) > t.bbox[3]]
                    # 글 줄과 같은 높이에 걸친 수식 줄이 있으면(식 번호, 글 줄 옆의 식) 나누지 않는다
                    if not up or not down or len(up) + len(down) != len(last.lines):
                        continue
                    parts[-1:] = [Box(page=bx.page, bbox=_union([l.bbox for l in ls]), cls="formula", lines=ls) for ls in (up, down)]
                    between.append(t)
                    used.add(id(t))
            out.extend(parts)
            if between:
                moves.append((parts, between))
        # 읽는 순서: 윗식 → 글 줄 → 아랫식 → 글 줄 → …
        for parts, between in moves:
            for x in parts[1:] + between:
                out.remove(x)
            seq = [x for pair in zip(between, parts[1:]) for x in pair]
            i = out.index(parts[0])
            out[i + 1 : i + 1] = seq
        pr.boxes = out


def _header_formulas(pages: list[PageRaw]) -> None:
    """머리말로 잡힌 본문 속 식을 수식으로 되돌린다(Acoustic response variability … 6쪽: 쪽 위쪽 가운데 식 'NR [dB] = excitation
    level [dB] − response level [dB] (1)'이 머리말이라 번역·대조 보기에서 빠지고, 문단이 'defined as'에서 다음 문단으로 넘어갔다).
    같은 쪽의 다른 머리말보다 아래, 본문 글 영역 아래에 있고 식 번호 '(n)'으로 끝나거나 '='가 있을 때만. 읽기 순서는 바로 위 글 영역 다음."""
    for pr in pages:
        for bx in list(pr.boxes):
            if bx.cls != "page-header" or not bx.lines:
                continue
            t = " ".join(_line_text(ln) for ln in bx.lines).strip()
            if not (EQNUM_LINE_RE.search(t) or "=" in t):
                continue
            heads = [o for o in pr.boxes if o is not bx and o.cls == "page-header" and o.bbox[3] <= bx.bbox[1]]
            prev = [o for o in pr.boxes if o.cls in ("text", "list-item") and o.bbox[3] <= bx.bbox[1] + 2 and min(o.bbox[2], bx.bbox[2]) > max(o.bbox[0], bx.bbox[0])]
            if not heads or not prev:
                continue
            bx.cls = "formula"
            pr.boxes.remove(bx)
            p = max(prev, key=lambda o: o.bbox[3])
            pr.boxes.insert(pr.boxes.index(p) + 1, bx)


def _split_caption_tails(pages: list[PageRaw]) -> None:
    """캡션 영역 끝에 붙어 잡힌 본문 줄을 떼어 낸다(A framework for the propagation … 25쪽: Fig. 18 캡션 영역이 바로 아래 본문 한 줄
    'blocked force TPA procedure. …'까지 감싸, 앞 쪽에서 끊긴 문장의 끝이 캡션에 붙어 번역되었다).
    캡션 첫 줄보다 큰 본문 크기 글자이고, 캡션 줄 간격보다 넓게 떨어진 끝 줄들을 글 영역으로 떼어 캡션 바로 뒤에 둔다
    (그러면 앞 쪽에서 끊긴 문단에 이어진다)."""
    body = _body_size([bx for pr in pages for bx in pr.boxes])
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            out.append(bx)
            if bx.cls != "caption" or len(bx.lines) < 2:
                continue
            rows = sorted(bx.lines, key=lambda ln: ((ln.bbox[1] + ln.bbox[3]) / 2, ln.bbox[0]))
            cap = _line_size(rows[0])
            k = len(rows)
            while k > 1 and _line_size(rows[k - 1]) >= cap + 0.8 and abs(_line_size(rows[k - 1]) - body) < 0.5:
                k -= 1
            if k == len(rows) or rows[k].bbox[1] - rows[k - 1].bbox[3] <= cap:
                continue
            tail = rows[k:]
            bx.lines = [ln for ln in bx.lines if all(ln is not t for t in tail)]
            bx.raw = [ln for ln in bx.raw if ln.bbox[1] < tail[0].bbox[1] - 0.5]
            bx.bbox = _union([ln.bbox for ln in bx.lines])
            out.append(Box(page=bx.page, bbox=_union([ln.bbox for ln in tail]), cls="text", lines=tail, raw=list(tail)))
        pr.boxes = out


def _split_merged_tables(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 그림·캡션·표 여럿을 한 '표' 영역으로 묶은 것을 나눈다(Global sensitivity analysis … 12쪽: 왼쪽 단의 Fig. 3
    아래쪽·캡션·Table 5 캡션·표와 오른쪽 단의 Table 6이 한 표 영역이라, 두 캡션이 번역되지 않고 'Fig. 3a'·'Table 5' 링크가 끊겼다).
    - 두 단 쪽에서 단 사이 빈 띠를 가로지르는 표 영역의 줄이 모두 빈 띠 왼쪽 아니면 오른쪽에 있으면 단별로 나눈다.
    - 영역(나눈 단) 안에서 캡션 이름표('Fig. 3.', 'Table 5')로 시작하는 한 줄(칸으로 나뉜 표의 행이 아님)과, 바로 이어지는 같은 크기 줄은
      캡션으로 떼고, 그림 캡션 바로 위 조각은 그림(바로 위에 붙은 그림 영역이 있으면 그 영역을 넓힌다), 나머지 조각은 표로 둔다.
    캡션 줄이 없으면(진짜 넓은 표일 수 있다) 그대로 두고, 단 하나짜리 표 영역은 맨 위가 아닌 곳에 캡션 줄이 있을 때만 나눈다
    (맨 위의 표 캡션은 _split_float_captions가 뗀다). 정리한 표 줄(bx.lines)은 두 단의 같은 높이 칸을 한 줄로 합쳐 두어 원래 줄(raw)로 나눈다."""
    own, common = _gutters(pages)

    def cap_runs(rows: list) -> list:
        """행(같은 높이의 줄 조각들) 목록에서 캡션 행 묶음들. 행은 조각 사이가 8pt 넘게 벌어지지 않은 한 줄(표의 칸들이 아님)이어야 한다"""
        line = lambda row: all(b.bbox[0] - a.bbox[2] <= 8 for a, b in zip(row, row[1:]))  # noqa: E731
        text = lambda row: " ".join(_line_text(ln) for ln in row).strip()  # noqa: E731
        runs, i = [], 0
        while i < len(rows):
            row = rows[i]
            size = _line_size(row[0])
            t = text(row)
            if line(row) and CAPTION_RE.match(t) and not CAPTION_SENTENCE_RE.match(t):
                run = [row]
                for nxt in rows[i + 1 :]:
                    if (line(nxt) and min(ln.bbox[1] for ln in nxt) - max(ln.bbox[3] for ln in run[-1]) <= 0.5 * size
                            and abs(_line_size(nxt[0]) - size) < 0.5 and nxt[0].bbox[0] >= row[0].bbox[0] - 2):
                        run.append(nxt)
                    else:
                        break
                if sum(len(text(r)) for r in run) >= 12:
                    runs.append([ln for r in run for ln in r])
                    i += len(run)
                    continue
            i += 1
        return runs

    for pr, mine in zip(pages, own):
        W = pr.width
        out: list[Box] = []
        for bx in pr.boxes:
            raw = bx.raw or bx.lines
            if bx.cls != "table" or len(raw) < 2:
                out.append(bx)
                continue
            cols = [(list(raw), bx.bbox)]
            for g0, g1 in [mine] if mine else common:
                if not (bx.bbox[0] < g0 - 0.1 * W and bx.bbox[2] > g1 + 0.1 * W):
                    continue
                left = [ln for ln in raw if ln.bbox[2] <= g0 + 2]
                right = [ln for ln in raw if ln.bbox[0] >= g1 - 2]
                if left and right and len(left) + len(right) == len(raw):
                    lx1 = max(g0, max(ln.bbox[2] for ln in left))
                    rx0 = min(g1, min(ln.bbox[0] for ln in right))
                    cols = [(left, (bx.bbox[0], bx.bbox[1], lx1, bx.bbox[3])), (right, (rx0, bx.bbox[1], bx.bbox[2], bx.bbox[3]))]
                    break
            plans = [([sorted(r, key=lambda ln: ln.bbox[0]) for r in _rows_of(lines)], rect) for lines, rect in cols]
            runs = [cap_runs(rows) for rows, _rect in plans]
            if not any(runs) or (len(cols) == 1 and not any(all(r[0] is not ln for ln in plans[0][0][0]) for r in runs[0])):
                out.append(bx)
                continue
            for (rows, rect), col_runs in zip(plans, runs):
                y, rest = rect[1], [ln for row in rows for ln in row]
                for run in col_runs:
                    top = min(ln.bbox[1] for ln in run)
                    above = [ln for ln in rest if (ln.bbox[1] + ln.bbox[3]) / 2 < top]
                    rest = [ln for ln in rest if all(ln is not a for a in above) and all(ln is not r for r in run)]
                    fig = re.match(r"\s*(fig|figure|그림|scheme|chart|plate)", _line_text(run[0]), re.I)
                    if above or (fig and top - y > 10):
                        part = (rect[0], y, rect[2], top - 1)
                        # 그림 캡션 바로 위 조각은 그림: 바로 위에 붙은 그림 영역(그림의 위쪽만 잡힌 것)이 있으면 그 영역을 넓힌다
                        pic = next((o for o in out + pr.boxes if fig and o.cls == "picture" and abs(o.bbox[3] - y) <= 6
                                    and min(o.bbox[2], part[2]) - max(o.bbox[0], part[0]) > 0.5 * min(o.bbox[2] - o.bbox[0], part[2] - part[0])), None)
                        if pic is not None:
                            pic.bbox = _union([pic.bbox, part])
                            pic.raw = pic.raw + above
                            pic.lines = _arrange(pic.raw)
                        else:
                            out.append(Box(page=bx.page, bbox=part, cls="picture" if fig else "table", lines=_arrange(above), raw=list(above)))
                    out.append(Box(page=bx.page, bbox=_union([ln.bbox for ln in run]), cls="caption", lines=_arrange(run), raw=list(run)))
                    y = max(ln.bbox[3] for ln in run) + 1
                if rest:
                    out.append(Box(page=bx.page, bbox=(rect[0], y, rect[2], rect[3]), cls="table", lines=_arrange(rest), raw=list(rest)))
        pr.boxes = out


def _split_float_captions(pages: list[PageRaw]) -> None:
    """그림·표 영역에 묻힌 캡션을 떼어 낸다(떼지 않으면 캡션이 번역되지 않는다).
    - 글자 줄뿐인 작은 '그림' 영역이 'Fig. 20. …'으로 시작하면 캡션이다.
    - '표' 영역의 맨 위 줄이 'Table III. …'으로 시작하면, 줄 간격이 벌어지기 전까지의 줄이 캡션이다."""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            if bx.cls not in ("picture", "table") or not bx.lines:
                out.append(bx)
                continue
            lines = sorted(bx.lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
            first = _line_text(lines[0])
            fs = max((sp.size for sp in lines[0].spans), default=10.0)
            if bx.cls == "picture" and len(lines) > 4:
                # 그림 속 글자(축 이름 등) 아래에 캡션이 함께 잡힌 그림 영역: 맨 아래에서 'Figure 3. …'으로 시작해 끝까지 줄 간격이
                # 고르게 이어지는 줄들을 캡션으로 뗀다
                k = next((i for i in range(len(lines) - 1, max(len(lines) - 6, 0), -1) if CAPTION_RE.match(_line_text(lines[i])) and len(_line_text(lines[i])) >= 12), None)
                if k is not None:
                    tail = lines[k:]
                    size = _line_size(tail[0])
                    even = all(b.bbox[1] - a.bbox[3] <= 0.5 * size and abs(_line_size(b) - size) < 0.5 for a, b in zip(tail, tail[1:]))
                    above = max((l.bbox[3] for l in lines[:k]), default=tail[0].bbox[1])
                    if even and above <= tail[0].bbox[1] + 0.3 * size and not CAPTION_SENTENCE_RE.match(_line_text(tail[0])):
                        bx.lines = [l for l in bx.lines if not any(l is t for t in tail)]
                        bx.bbox = (bx.bbox[0], bx.bbox[1], bx.bbox[2], min(bx.bbox[3], tail[0].bbox[1]))
                        out.append(bx)
                        out.append(Box(page=bx.page, bbox=_union([l.bbox for l in tail]), cls="caption", lines=tail))
                        continue
            if bx.cls == "picture" and len(lines) > 4:
                # 그림 영역 가운데에 묻힌 캡션('FIG. 17. Graph of …' 아래에 다른 식·그래프 글자가 더 잡힌 큰 영역): 캡션 줄과 바로 이어지는
                # 같은 크기 줄들이 한 줄을 통째로 차지하면(같은 높이에 다른 글자가 없음) 캡션으로 뗀다
                k = next((i for i, l in enumerate(lines) if i and CAPTION_RE.match(_line_text(l)) and len(_line_text(l)) >= 12 and not CAPTION_SENTENCE_RE.match(_line_text(l))), None)
                if k is not None:
                    size = _line_size(lines[k])
                    cap = [lines[k]]
                    for l in lines[k + 1:]:
                        if l.bbox[1] - cap[-1].bbox[3] <= 0.5 * size and abs(_line_size(l) - size) < 0.5 and l.bbox[1] > cap[-1].bbox[1] + 0.5 * size and l.bbox[0] >= cap[0].bbox[0] - 2:
                            cap.append(l)
                        else:
                            break
                    x0, x1 = min(l.bbox[0] for l in cap), max(l.bbox[2] for l in cap)
                    alone = not any(
                        all(l is not c for c in cap) and min(l.bbox[2], x1) > max(l.bbox[0], x0) and min(l.bbox[3], c.bbox[3]) - max(l.bbox[1], c.bbox[1]) > 0.3 * size
                        for l in lines for c in cap
                    )
                    # (캡션 말고도 문장 줄이 있는 그림 영역은 _split_text_pictures가 통째로 나눈다)
                    prose = [l for l in lines if all(l is not c for c in cap) and (lambda st: st[0] >= 1 and st[1] >= 4)(_row_prose_stats([l]))]
                    if alone and not prose and sum(len(_line_text(c)) for c in cap) >= 20:
                        bx.lines = [l for l in bx.lines if all(l is not c for c in cap)]
                        out.append(bx)
                        out.append(Box(page=bx.page, bbox=_union([l.bbox for l in cap]), cls="caption", lines=cap))
                        continue
            if not CAPTION_RE.match(first) or len(first) < 12:
                out.append(bx)
                continue
            if bx.cls == "picture":
                if len(lines) <= 4 and bx.bbox[3] - bx.bbox[1] <= 6 * fs:
                    bx.cls = "caption"
                out.append(bx)
                continue
            if not re.match(r"\s*(table|tab\.|표)", first, re.I):
                out.append(bx)
                continue
            n = 1
            while n < len(lines) and lines[n].bbox[1] - lines[n - 1].bbox[3] <= 0.5 * fs and abs(_line_size(lines[n]) - _line_size(lines[0])) < 0.5:
                n += 1
            if n >= len(lines):
                out.append(bx)
                continue
            head, rest = lines[:n], lines[n:]
            out.append(Box(page=bx.page, bbox=_union([l.bbox for l in head]), cls="caption", lines=head))
            bx.lines = [l for l in bx.lines if not any(l is h for h in head)]
            bx.bbox = (bx.bbox[0], min(l.bbox[1] for l in rest), bx.bbox[2], bx.bbox[3])
            out.append(bx)
        pr.boxes = out


def _split_table_over_figure(pages: list[PageRaw]) -> None:
    """표 영역이 바로 밑 그림까지 덮은 것(Bayesian NVH metamodels … 13쪽: Table 2 상자가 Figure 10 그래프까지): 영역 바로 아래가 그림
    캡션이고, 칸으로 나뉜 표 줄 뒤의 넓은 틈에서 표 가로줄이 아닌 선 그림(40pt 넘게 높은 것이 있음)이 시작하면 거기부터는 그림이다.
    선 그림이 없으면(표 주석, 넓은 행) 그대로 둔다."""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            out.append(bx)
            raw = bx.raw or bx.lines
            if bx.cls != "table" or len(raw) < 3 or not pr.drawings:
                continue
            x0, y0, x1, y1 = bx.bbox
            cap = next((c for c in pr.boxes if c.cls not in ("table", "picture") and c.lines and -4 <= c.bbox[1] - y1 <= 20
                        and min(c.bbox[2], x1) > max(c.bbox[0], x0) and CAPTION_RE.match(_line_text(c.lines[0]))
                        and re.match(r"\s*(fig|figure|그림)", _line_text(c.lines[0]), re.I)
                        and not CAPTION_SENTENCE_RE.match(_line_text(c.lines[0]))), None)
            if cap is None:
                continue
            rows = _rows_of(raw)
            for k in range(2, len(rows)):
                last = max(ln.bbox[3] for ln in rows[k - 1])
                below = min(ln.bbox[1] for ln in rows[k])
                if below - last <= 2.5 * _line_size(rows[k - 1][0]) or not any(len(r) > 1 for r in rows[:k]):
                    continue
                rule = lambda d: d[3] - d[1] < 2 and d[2] - d[0] >= 0.8 * (x1 - x0)  # noqa: E731
                under = [d for d in pr.drawings if d[1] >= last and d[3] <= cap.bbox[1] + 2]
                art = [d for d in under if not rule(d) and d[0] < x1 and d[2] > x0]
                if not any(d[3] - d[1] >= 40 for d in art) or min(d[1] for d in art) >= below:
                    continue
                top = min(d[1] for d in art)
                left, right = min(d[0] for d in art), max(d[2] for d in art)
                art += [d for d in under if d[1] >= top and d[0] < right + 20 and d[2] > left - 20]  # 표보다 넓은 그림의 눈금
                upper, lower = [ln for r in rows[:k] for ln in r], [ln for r in rows[k:] for ln in r]
                end = max([last] + [d[3] for d in under if rule(d) and d[3] < top - 2 and d[0] < x1 and d[2] > x0])
                bx.bbox = (x0, y0, x1, end + 1)
                bx.raw, bx.lines = upper, _arrange(upper)
                fig = Box(page=bx.page, bbox=_union([tuple(d) for d in art] + [ln.bbox for ln in lower]), cls="picture", raw=lower)
                fig.lines = _arrange(lower)
                out.append(fig)
                break
        pr.boxes = out


def _figure_labels(pages: list[PageRaw], body: float) -> None:
    """그림 속 이름표·범례가 글·제목으로 잡힌 것(Uncertainty optimization … Fig. 9의 신경망 좌우 이름, Fig. 11의 ①~⑩ 범례): 번역되어
    겹쳐 보기에서 그림을 덮고, 범례는 앞 쪽에서 끊긴 문단에 이어 붙었다. 2쪽부터, 그림 캡션에서 위로 같은 단에 이어진 블록이
    그림 블록과 '본문과 크기가 6% 넘게 다른 여섯 행 이하 글(제목은 본문보다 작은 것만)'뿐일 때, 그 글은 너머에 그림 블록이 있거나
    쪽 맨 위까지 그림뿐이면 그림이다. 그 글은 가장 가까운 그림 블록에 합치고(따로 두면 번역 칸에 조각 그림이 하나씩 나왔다),
    그 블록은 그 글과, 거기 닿은 선 그림까지 넓힌다(신경망 원이 이름표보다 위에서 시작)."""
    def label(b: Box) -> bool:
        size = (getattr(b, "_fs", None) or {}).get("size") or 0
        if b.kind not in ("text", "list", "heading", "orphan") or not size or not b.lines or len(_rows_of(b.lines)) > 6 or CAPTION_RE.match(b._plain.strip()):
            return False
        return size < body * 0.94 if b.kind == "heading" else abs(size / body - 1) > 0.06

    for pr in pages:
        for cap in list(pr.boxes):
            t = getattr(cap, "_plain", "").strip()
            if cap.page < 2 or cap.kind != "caption" or not CAPTION_RE.match(t) or not re.match(r"\s*(fig|figure|그림)", t, re.I):
                continue
            cx = (cap.bbox[0] + cap.bbox[2]) / 2
            col = min((b for b in pr.boxes if b.kind == "text" and b.bbox[0] <= cx <= b.bbox[2]), key=lambda b: b.bbox[2] - b.bbox[0], default=cap)
            x0, x1 = min(cap.bbox[0], col.bbox[0]), max(cap.bbox[2], col.bbox[2])
            # (쪽 맨 위 8% 띠의 글은 머리글로 잡히지 않은 저자 이름 등이라 지나간다)
            chain = sorted((b for b in pr.boxes if b is not cap and b.kind not in HIDDEN_KINDS and b.bbox[3] > 0.08 * pr.height and b.bbox[3] <= cap.bbox[1] + 4 and b.bbox[0] < x1 and b.bbox[2] > x0), key=lambda b: -b.bbox[3])
            found, pending, pic, top = [], [], None, True
            for b in chain:
                if b.kind == "figure":
                    found += pending
                    pending = []
                    pic = pic or b
                elif label(b):
                    pending.append(b)
                else:
                    top = False
                    break
            if top and pic is not None:
                found += pending
            if not found:
                continue
            box = _union([pic.bbox] + [b.bbox for b in found])
            pic.raw = list(pic.raw or pic.lines) + [ln for b in found for ln in (b.raw or b.lines)]
            pic.lines = list(pic.lines) + [ln for b in found for ln in b.lines]
            pic._plain = " ".join(x for x in [getattr(pic, "_plain", "")] + [b._plain for b in found] if x)  # type: ignore[attr-defined]
            pr.boxes = [b for b in pr.boxes if all(b is not f for f in found)]
            for _ in range(20):
                grown = _union([box] + [d for d in pr.drawings if d[3] <= cap.bbox[1] + 2 and d[0] < box[2] + 2 and d[2] > box[0] - 2 and d[1] < box[3] + 2 and d[3] > box[1] - 2])
                if grown == box:
                    break
                box = grown
            pic.bbox = box


def _figure_images(pr: PageRaw) -> list:
    """쪽의 그림 이미지 영역들. 쪽 대부분을 덮는 이미지(스캔·배경)와 좁은 이미지(로고)는 빼고, 쪽 글자 대부분이 이미지 안에
    있으면(조각 이미지 위에 글자 인식 결과를 얹은 스캔한 쪽) 빈 목록이다."""
    W, H = pr.width, pr.height
    ims = [im for im in pr.images if (im[2] - im[0]) * (im[3] - im[1]) < 0.6 * W * H and im[2] - im[0] > 0.2 * W]
    if not ims:
        return []
    n_all = sum(len(_line_text(l)) for l in pr.lines)
    n_in = sum(len(_line_text(l)) for l in pr.lines if _inside_any(l.bbox, ims))
    return [] if n_in > 0.5 * max(n_all, 1) else ims


def _inside_any(b, ims: list, pad: float = 2.0) -> bool:
    return any(b[0] >= im[0] - pad and b[2] <= im[2] + pad and b[1] >= im[1] - pad and b[3] <= im[3] + pad for im in ims)


def _figure_notes(pages: list[PageRaw]) -> None:
    """그림 영역 바로 아래, 번호 캡션('Figure 14.1 …') 바로 위에 낀 번호 없는 '캡션' 영역은 그림 속 설명 글(화살표로 가리키는 풀이)이다:
    레이아웃 모델이 캡션으로 잡아 번역 문단이 되었다(교재 Figure 14.1의 'Joints between overlapping nodes …'). 그림 영역에 합친다."""
    first = lambda b: _line_text(min(b.lines, key=lambda l: (l.bbox[1], l.bbox[0]))).strip()  # noqa: E731
    head = lambda b: b.lines and bool(CAPTION_RE.match(first(b))) and not CAPTION_SENTENCE_RE.match(first(b))  # noqa: E731
    for pr in pages:
        merged: list = []
        for bx in pr.boxes:
            # (작은 그림 캡션 '(a) K=5, vehicle body-type: Sedan'은 캡션 그대로)
            if bx.cls != "caption" or not bx.lines or head(bx) or re.match(r"\(?[a-z]\)\s", first(bx)):
                continue
            size = statistics.median(_line_size(ln) for ln in bx.lines)
            ovl = lambda b: min(b[2], bx.bbox[2]) - max(b[0], bx.bbox[0]) > 0  # noqa: E731
            cap = any(c is not bx and c.cls in ("caption", "text") and head(c) and ovl(c.bbox) and -2 <= c.bbox[1] - bx.bbox[3] <= 2 * size for c in pr.boxes)
            pic = next((p for p in pr.boxes if p.cls == "picture" and not getattr(p, "label", False) and ovl(p.bbox) and -2 <= bx.bbox[1] - p.bbox[3] <= 2 * size), None)
            if not (cap and pic):
                continue
            pic.lines = list(pic.lines) + list(bx.lines)
            pic.raw = list(pic.raw or []) + list(bx.raw or bx.lines)
            pic.bbox = _union([pic.bbox, bx.bbox])
            merged.append(bx)
        if merged:
            pr.boxes = [b for b in pr.boxes if not any(b is m for m in merged)]


def _caption_figures(pages: list[PageRaw]) -> None:
    """그림 캡션('Figure 7.10 …') 위에 그림 영역이 없으면 만든다(Wiley 교재: 레이아웃 모델이 선 그림만 있는 그림을 못 잡거나 수식으로 잡아,
    번역 보기에 그림이 없고 눈금·범례 글이 번역 문단이 되어 그림 위에 칠해졌다).
    - 캡션 바로 위(40pt 안)에 그림·표 영역이 있으면 그대로 둔다. 식 번호 없는 수식 영역이 붙어 있으면 그것을 그림으로 바꾼다.
    - 아니면 캡션 위로 가장 가까운 본문 글(세 줄 넘음)·제목·다른 캡션까지의 빈자리에 있는 선 그림·이미지를 묶어 그림 영역으로 만든다
      (높이 30pt 넘을 때만). 그 안에 든 짧은 글 영역(여섯 줄 이하)은 그림 속 글(이름표)로 둔다.
    - 캡션 위에 그림 조각이 없으면 캡션 아래 빈자리(다음 본문·제목·캡션까지)에서 찾는다(캡션이 그림 위에 오는 SAE 논문)."""
    for pr in pages:
        # (아직 본문으로 잡힌 네 줄 이하의 'FIGURE 1 …' 글도 캡션 후보)
        first = lambda b: _line_text(min(b.lines, key=lambda l: (l.bbox[1], l.bbox[0])))  # noqa: E731
        cap_like = lambda b: b.lines and (b.cls == "caption" or (b.cls == "text" and len(b.lines) <= 4 and bool(CAPTION_RE.match(first(b)))))  # noqa: E731
        claimed: list = []  # 캡션 아래 찾기로 만든 그림(위 캡션의 그림이라 아래 캡션의 '바로 위 그림'으로 치지 않는다)
        # 그림 이미지 위에 얹힌 번호 없는 '캡션'은 그림 속 이름표다(교재 Figure 14.19의 'Conventional hull  Advanced double hull':
        # 캡션 위 그림 찾기가 그 줄에서 멈춰 이미지 한 장인 그림이 통째로 빠졌다)
        noted = lambda b: b.cls == "caption" and b.lines and not CAPTION_RE.match(first(b)) and _inside_any(b.bbox, pr.images)  # noqa: E731
        for cap in [b for b in pr.boxes if cap_like(b) and re.match(r"\s*(fig\.?|figure)\s*\d", first(b), re.I)]:
            t = _line_text(min(cap.lines, key=lambda l: (l.bbox[1], l.bbox[0])))
            if not re.match(r"\s*(fig\.?|figure)\s*\d", t, re.I) or CAPTION_SENTENCE_RE.match(t):
                continue
            over = lambda b: min(b[2], cap.bbox[2]) - max(b[0], cap.bbox[0]) > 0.3 * min(b[2] - b[0], cap.bbox[2] - cap.bbox[0])  # noqa: E731
            near = [b for b in pr.boxes if b is not cap and over(b.bbox) and -2 <= cap.bbox[1] - b.bbox[3] <= 40 and not any(b is c for c in claimed)]
            if any(b.cls in ("picture", "table") for b in near):
                continue
            eq = next((b for b in near if b.cls == "formula" and not any(EQNUM_LINE_RE.search(_line_text(l)) for l in b.lines)), None)
            if eq is not None:
                eq.cls = "picture"
                continue
            if any(b.cls == "formula" for b in near):
                continue
            stop_box = lambda b: b is not cap and over(b.bbox) and not noted(b) and (  # noqa: E731
                (b.cls in ("text", "list-item") and len(b.lines) > 3) or b.cls in ("section-header", "caption", "title", "formula", "table", "picture") or cap_like(b))
            top = max((b.bbox[3] for b in pr.boxes if stop_box(b) and b.bbox[3] <= cap.bbox[1] + 1), default=0.0)
            art = [r for r in pr.drawings + pr.images if r[1] >= max(top, 0) - 1 and r[3] <= cap.bbox[1] + 1 and r[0] >= 0 and r[2] <= pr.width and _area(r) > 0 and over(r)]
            below = False
            if not art or _union(art)[3] - _union(art)[1] < 30:
                # 캡션이 그림 위에 오는 논문(SAE 'FIGURE 1 …' 아래 사진): 캡션 아래 빈자리(바로 아래 40pt 안에 그림·표 영역이 없을 때)
                if any(b.cls in ("picture", "table") and over(b.bbox) and -2 <= b.bbox[1] - cap.bbox[3] <= 40 for b in pr.boxes):
                    continue
                bottom = min((b.bbox[1] for b in pr.boxes if stop_box(b) and b.bbox[1] >= cap.bbox[3] - 1), default=pr.height)
                art = [r for r in pr.drawings + pr.images if r[1] >= cap.bbox[3] - 1 and r[3] <= bottom + 1 and r[0] >= 0 and r[2] <= pr.width and _area(r) > 0 and over(r)]
                below = True
            if not art:
                continue
            u = _union(art)
            # (그 자리에 이미 그림·표 영역이 있으면(조각 그림들) 만들지 않는다)
            if u[3] - u[1] < 30 or any(b.cls in ("picture", "table") and _inter(b.bbox, u) > 0.2 * min(_area(b.bbox), _area(u)) for b in pr.boxes):
                continue
            # (캡션 모양 글과 세로 글(워터마크)은 그림 글로 두지 않는다)
            inner = [b for b in pr.boxes if b is not cap and (b.cls in ("text", "list-item", "section-header", "orphan") or noted(b)) and len(b.lines) <= 6
                     and _inter(b.bbox, u) >= 0.8 * _area(b.bbox) and (noted(b) or not cap_like(b)) and not all(abs(l.dir[0]) < 0.5 for l in b.lines)]
            # (안의 짧은 글은 그 그림의 글자로 합친다: 따로 두면 번역 칸에 이름표만 든 조각 그림이 하나 더 나온다)
            pic = Box(page=cap.page, bbox=_union([u] + [b.bbox for b in inner]), cls="picture",
                      lines=[ln for b in inner for ln in b.lines], raw=[ln for b in inner for ln in (b.raw or b.lines)])
            pr.boxes = [b for b in pr.boxes if not any(b is i for i in inner)]
            pr.boxes.insert(pr.boxes.index(cap) + (1 if below else 0), pic)
            if below:
                claimed.append(pic)


def _block_labels(pages: list[PageRaw]) -> None:
    """그림·표 영역 안에 통째로(90% 넘게) 든 짧은 글 영역(세 줄 이하, 80자 이하: 눈금·축 이름·표 칸 글)은 그림 속 글로 둔다.
    레이아웃 모델이 따로 잡아 번역 문단이 되어 표·그림 위에 칠해졌다(Wiley 교재 Table 3.1의 줄, Figure 9.2 이름표).
    캡션 이름표('Figure 3. …')로 시작하는 글은 그대로 둔다."""
    for pr in pages:
        figs = [b.bbox for b in pr.boxes if b.cls in ("picture", "table") and not getattr(b, "label", False)]
        if not figs:
            continue
        for bx in pr.boxes:
            if bx.cls not in ("text", "list-item", "section-header", "orphan") or not bx.lines or len(bx.lines) > 3:
                continue
            # (세로 글(사진 옆 '© SAE International' 표기)은 그림 글이 아니라 여백이다)
            if all(abs(l.dir[0]) < 0.5 for l in bx.lines):
                continue
            t = " ".join(_line_text(l) for l in bx.lines).strip()
            if len(t) > 80 or (CAPTION_RE.match(t) and not CAPTION_SENTENCE_RE.match(t)):
                continue
            # (기능어가 든 문장 조각은 본문이다: 본문까지 넓게 잡힌 그림 영역 안의 'The interpolation functions ϕ are')
            stop, words, _pc, _ns = _row_prose_stats(bx.lines)
            if stop >= 1 and words >= 3:
                continue
            if any(_inter(bx.bbox, f) >= 0.9 * _area(bx.bbox) for f in figs):
                bx.cls = "picture"
                bx.label = True  # type: ignore[attr-defined]


def _image_labels(pages: list[PageRaw]) -> None:
    """그림 이미지 위에 글자로 얹힌 이름표(흐름도 상자의 글, 범례)를 그림으로 둔다. 레이아웃 모델이 본문으로 잡으면 번역되어
    그림을 덮고, 앞 쪽에서 끊긴 문단이 그 글로 이어지기도 했다. 'Fig. 3. …'으로 시작하는 캡션은 그대로 둔다."""
    for pr in pages:
        ims = _figure_images(pr)
        if not ims:
            continue
        inside = lambda b: _inside_any(b, ims)  # noqa: E731
        for bx in pr.boxes:
            if bx.cls not in ("text", "list-item", "section-header", "orphan") or not bx.lines:
                continue
            first = _line_text(min(bx.lines, key=lambda l: (l.bbox[1], l.bbox[0])))
            x0, y0, x1, y1 = bx.bbox
            if not CAPTION_RE.match(first) and inside(bx.bbox):
                bx.cls = "picture"
                bx.label = True  # type: ignore[attr-defined]


def _split_text_pictures(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 본문을 통째로 '그림'으로 잡은 영역을 글 영역으로 되돌린다(그대로 두면 그 쪽의 문단이 번역되지 않는다).
    그림 속 글자는 짧은 이름표뿐이지만(축 이름, 범례), 본문은 기능어가 든 긴 줄이 이어진다. 본문 크기의 줄을 세로로 이어진
    묶음으로 나눠, 문장 줄이 든 묶음만 글 영역으로 뗀다: 줄 간격이 벌어진 곳과 번호 붙은 굵은 소제목에서 나누고, 들여쓰기로 문단을 나눈다.
    남은 줄(이름표)만 그림에 두고 그림 영역은 그 줄들의 자리로 줄인다(남은 줄이 없으면 영역을 없앤다)."""
    body = _body_size([bx for pr in pages for bx in pr.boxes])

    def is_prose(ln: Line) -> bool:
        # 작은 그림 이름 '(a) Geometry of the model'은 그림에 딸린 글자로 둔다(그림 속 글자는 번역하지 않는다)
        if re.match(r"\(?[a-z]\)\s", _line_text(ln)):
            return False
        stop, words, pchars, nonsp = _row_prose_stats([ln])
        return stop >= 1 and words >= 4 and pchars >= 0.5 * max(nonsp, 1)

    def is_heading(row: list) -> bool:
        spans = [sp for ln in row for sp in ln.spans if sp.text.strip()]
        n = sum(len(sp.text.strip()) for sp in spans)
        bold = sum(len(sp.text.strip()) for sp in spans if sp.flags & FONT_BOLD or re.search(r"bold|cmbx|-bd|black|heavy", sp.font, re.I))
        return bool(spans) and bold >= 0.6 * n and bool(HEADING_NUM_RE.match(" ".join(_line_text(ln) for ln in row)))

    for pr in pages:
        out: list[Box] = []
        swallowed: list[tuple] = []  # 본문을 삼켰던 그림 영역들(나누기 전의 자리)
        ims = _figure_images(pr)
        for bx in pr.boxes:
            # 실제 그림 이미지와 겹치는 그림 영역(흐름도 상자의 글이 이미지 위에 얹힌 것)은 글이 문장 같아도 그림이다
            x0, y0, x1, y1 = bx.bbox
            on_image = any(max(0.0, min(x1, im[2]) - max(x0, im[0])) * max(0.0, min(y1, im[3]) - max(y0, im[1])) >= 0.6 * max((x1 - x0) * (y1 - y0), 1.0) for im in ims)
            big = [ln for ln in bx.lines if _line_size(ln) >= 0.8 * body] if bx.cls == "picture" and not getattr(bx, "label", False) and not on_image else []
            if sum(1 for ln in big if is_prose(ln)) < (1 if len(bx.lines) <= 2 else 2):
                out.append(bx)
                continue
            swallowed.append(bx.bbox)
            rows = _rows_of(big)
            top = lambda r: min(l.bbox[1] for l in r)  # noqa: E731
            bot = lambda r: max(l.bbox[3] for l in r)  # noqa: E731
            steps = sorted(top(b) - top(a) for a, b in zip(rows, rows[1:]) if top(b) > top(a))
            pitch = steps[len(steps) // 4] if steps else 1.3 * body  # 보통 줄 간격(아래쪽 값: 문단·식 사이 간격에 끌려가지 않게)
            groups: list[list] = []  # 세로로 이어진 행 묶음(문단 하나 또는 식 하나)
            for r in rows:
                near = groups and top(r) - top(groups[-1][-1]) <= 1.3 * pitch and not is_heading(r) and not is_heading(groups[-1][-1])
                if near:
                    groups[-1].append(r)
                else:
                    groups.append([r])
            # 문장 줄이 든 묶음과, 그런 묶음들 사이에 낀 묶음(문단 사이의 식·소제목)만 글로 뗀다
            # (한 행뿐인 묶음은 문장 끝 부호가 있거나 열 낱말 넘을 때만: 그림 제목 'Noise reduction at driver’s ear (from engine source)'를
            #  문장으로 보면 그 아래 그림의 이름표까지 글로 떼어졌다)
            #  (소문자로 시작하는 문장 조각 'for bilinear elements it becomes'는 문장이다)
            one = lambda g, t=None: (lambda t: re.search(r"[.:;?]$", t) or re.match(r"[a-z]", t) or len(t.split()) >= 10)(" ".join(_line_text(l) for l in g[0]).strip())  # noqa: E731
            has = [any(is_prose(l) for r in g for l in r) and (len(g) > 1 or bool(one(g))) for g in groups]
            first, last = (has.index(True), len(has) - 1 - has[::-1].index(True)) if any(has) else (0, -1)
            taken: list = []
            for k, g in enumerate(groups):
                if not (first <= k <= last):
                    continue
                lines = [l for r in g for l in r]
                taken += lines
                cls = "section-header" if len(g) == 1 and is_heading(g[0]) else "text"
                nb = Box(page=bx.page, bbox=_union([l.bbox for l in lines]), cls=cls, lines=lines)
                out.extend(_indent_paragraphs(nb) if cls == "text" else [nb])
            rest = [l for l in bx.lines if not any(l is t for t in taken)]
            # 쪽 가장자리의 세로 글(내려받은 곳 표기 등)과 쪽 맨 위·아래 띠(8%)의 머리말·쪽 번호 줄은 그림이 아니다: 남기면 그림 영역이
            # 쪽 끝부터 본문 아래까지 커진다(뒤에서 여백·머리말이 된다)
            band = lambda l: "page-header" if l.bbox[3] < 0.08 * pr.height else "page-footer" if l.bbox[1] > 0.92 * pr.height else ""  # noqa: E731
            edge = [l for l in rest if _edge_vertical(l, pr.width) or band(l)]
            if edge:
                # (줄이 모두 그런 줄이면 상자째: 머리말 한 줄만 '그림'으로 잡힌 것)
                rest = [l for l in rest if not any(l is e for e in edge)]
                for l in edge:
                    out.append(Box(page=bx.page, bbox=l.bbox, cls=band(l) or "text", lines=[l]))
            if rest:
                # 남은 줄에 닿은 글자 없는 그림 조각(선 그림·이미지)까지 넓힌다: 줄만 모으면 그림 윗부분의 상자 그림이 영역에서 빠졌다
                # (교재 Figure 6.7 (a)). 떨어진 조각(머리 영역의 로고)이나 다른 글 영역에 걸친 조각(배경 띠)은 넣지 않는다
                gx0, gy0, gx1, gy1 = bx.bbox
                busy = [l.bbox for l in taken] + [b.bbox for b in pr.boxes if b is not bx and b.cls != "picture"]
                art = [
                    r for r in list(pr.drawings) + list(ims)
                    if gx0 <= (r[0] + r[2]) / 2 <= gx1 and gy0 <= (r[1] + r[3]) / 2 <= gy1 and not any(_inter(r, t) > 0 for t in busy) and _area(r) < 0.9 * _area(bx.bbox)
                ]
                box = _union([l.bbox for l in rest])
                for _ in range(50):
                    touch = [r for r in art if r[0] <= box[2] + 6 and r[2] >= box[0] - 6 and r[1] <= box[3] + 6 and r[3] >= box[1] - 6]
                    grown = _union([box] + touch)
                    if grown == box:
                        break
                    box = grown
                bx.lines = rest
                bx.bbox = box
                out.append(bx)
        # 그 그림 영역 안에 있던 영역들(떼어 낸 글, 모델이 따로 잡은 식·캡션·목록)은 차례가 뒤섞여 있다: 한 영역 안이므로 위에서 아래로 놓는다
        for x0, y0, x1, y1 in swallowed:
            idx = [
                i for i, b in enumerate(out)
                if b.cls not in ("page-header", "page-footer") and y0 <= (b.bbox[1] + b.bbox[3]) / 2 <= y1 and min(b.bbox[2], x1) > max(b.bbox[0], x0)
                and not (b.lines and all(_edge_vertical(l, pr.width) for l in b.lines))
            ]
            for i, b in zip(idx, sorted((out[i] for i in idx), key=lambda b: b.bbox[1])):
                out[i] = b
        pr.boxes = out


def _edge_vertical(ln: Line, width: float) -> bool:
    """쪽 가장자리의 세로 글 줄인가: 가장자리 12% 안의 세로 줄, 또는 쪽 끝(5%)에 닿은 세로 방향 줄(돌린 글의 줄 영역은 가로로 넓게
    나오기도 한다: SIX BOUNDARY … 'J. Comp. Acous.' [0, 244, 478, 494]). 행으로 묶은 줄은 방향 정보가 없어 모양으로도 본다"""
    vertical = abs(ln.dir[0]) < 0.5
    tall = ln.bbox[3] - ln.bbox[1] > 2 * (ln.bbox[2] - ln.bbox[0])
    if (vertical or tall) and (ln.bbox[2] < 0.12 * width or ln.bbox[0] > 0.88 * width):
        return True
    return vertical and (ln.bbox[0] < 0.05 * width or ln.bbox[2] > 0.95 * width)


def _fit_pictures(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 그림 영역을 캡션·본문·식까지 크게 잡은 것(교재 Figure 8.1: 그림 아래 캡션과 'where T0 …' 문단, 식 (8.4)까지)을
    그림 내용의 자리로 줄인다. 그림 영역 안에 따로 잡힌 문장 글·캡션·제목 영역이 있을 때만, 그 영역들과 겹치지 않는 그림 글자·선 그림·
    이미지를 모은 자리로(그 영역들 위아래로 떨어진 그림 조각은 그 영역들보다 위에 있는 쪽만 남긴다).
    그림 안의 문장 아닌 글(눈금 '100 1 000 10 000', 축 이름, 그림으로 그린 표의 칸 글)은 그림 글로 그 그림에 합친다(번역 문단이 되어
    그림을 덮었고, 따로 두면 번역 칸에 조각 그림이 하나씩 나온다). 맨 위 문장·캡션 영역보다 위에 있는 것만('6.4.3 Random Response'
    같은 그 아래 제목은 본문 쪽)."""
    for pr in pages:
        merged: list = []
        for bx in list(pr.boxes):
            if bx.cls != "picture" or getattr(bx, "label", False) or any(bx is m for m in merged):
                continue
            # (그림보다 넓은 캡션도: 위아래로 그림 영역 안에 있고 가로로 절반 넘게 겹치면 안에 든 것)
            inner = lambda b, a=bx.bbox: _inter(b, a) >= 0.7 * max(_area(b), 1e-6) or (  # noqa: E731
                b[1] >= a[1] - 1 and b[3] <= a[3] + 1 and min(b[2], a[2]) - max(b[0], a[0]) >= 0.5 * max(b[2] - b[0], 1e-6))
            others = [
                o for o in pr.boxes
                if o is not bx and o.cls in ("text", "caption", "section-header", "list-item", "footnote", "formula", "orphan") and inner(o.bbox)
            ]
            # 줄이는 근거(문장 영역): 번호 캡션, 번호 제목, 마침표로 끝나는 문장이 든 글. 그림 속 긴 이름표('Sound quality annoyance of TRS
            # noise at driver’s seat': Uncertainty optimization … Fig. 9)는 기능어가 있어도 문장이 아니다
            def is_prose(o: Box) -> bool:
                t = " ".join(_line_text(l) for l in o.lines).strip()
                if o.cls == "caption" or CAPTION_RE.match(t):
                    return bool(CAPTION_RE.match(t)) and not CAPTION_SENTENCE_RE.match(t)
                if o.cls == "section-header":
                    return bool(HEADING_NUM_RE.match(t))
                st = _row_prose_stats(o.lines)
                # (문장 끝이 없어도 쪽 너비 절반 넘게 넓은 글 줄이면 본문: 그림 이름표는 좁다. 같은 행의 왼쪽·오른쪽 이름표가 한 줄로
                #  묶인 것은 사이가 크게 벌어져 있어 넓어도 본문이 아니다: Uncertainty optimization … Fig. 9)
                def gappy(ln: Line) -> bool:
                    sps = sorted((sp for sp in ln.spans if sp.text.strip()), key=lambda sp: sp.bbox[0])
                    return any(b.bbox[0] - a.bbox[2] > 2.5 * max(a.size, 1.0) for a, b in zip(sps, sps[1:]))

                wide = any(ln.bbox[2] - ln.bbox[0] >= 0.5 * pr.width for ln in o.lines) and not any(gappy(ln) for ln in o.lines)
                return o.cls != "formula" and st[0] >= 2 and st[1] >= 6 and (wide or bool(re.search(r"[a-z)\]]{2}[.?!](\s|$)", t)))

            # 이름표 줄과 캡션 첫 줄이 한 영역으로 묶인 것('(e) (d) Figure 6.8 Structural‐…')은 캡션 줄부터 뗀다
            for o in list(others):
                if o.cls not in ("text", "list-item", "orphan") or len(o.lines) < 2:
                    continue
                rows = sorted(o.lines, key=lambda l: (l.bbox[1], l.bbox[0]))
                k = next((i for i, l in enumerate(rows) if i and CAPTION_RE.match(_line_text(l).strip())), None)
                if k is None:
                    continue
                cut = rows[k].bbox[1] - 1
                head = Box(page=o.page, bbox=_union([l.bbox for l in rows[k:]]), cls="caption", lines=rows[k:])
                head.raw = [l for l in (o.raw or o.lines) if (l.bbox[1] + l.bbox[3]) / 2 >= cut]
                o.raw = [l for l in (o.raw or o.lines) if (l.bbox[1] + l.bbox[3]) / 2 < cut]
                o.lines = rows[:k]
                o.bbox = _union([l.bbox for l in o.lines])
                pr.boxes.insert(pr.boxes.index(o) + 1, head)
                others.append(head)

            prose = [o for o in others if is_prose(o)]
            top = min((o.bbox[1] for o in prose), default=1e9)
            labels = []
            for o in others:
                t = " ".join(_line_text(l) for l in o.lines).strip()
                kind_ok = o.cls in ("text", "list-item", "orphan") or (o.cls == "caption" and bool(CAPTION_SENTENCE_RE.match(t)))
                if kind_ok and o.lines and len(t) <= 300 and not is_prose(o) and (o.bbox[1] + o.bbox[3]) / 2 < top:
                    stop, words, _pc, _ns = _row_prose_stats(o.lines)
                    if stop < max(2, 0.1 * words):
                        labels.append(o)
            others = [o for o in others if not any(o is lb for lb in labels)]
            if prose:
                _fit_picture(pr, bx, others, top)
            if labels:
                bx.lines = list(bx.lines) + [ln for o in labels for ln in o.lines]
                bx.raw = list(bx.raw or []) + [ln for o in labels for ln in (o.raw or o.lines)]
                bx.bbox = _union([bx.bbox] + [o.bbox for o in labels])
                merged += labels
        if merged:
            pr.boxes = [b for b in pr.boxes if not any(b is m for m in merged)]


def _fit_picture(pr: PageRaw, bx: Box, others: list, top: float) -> None:
    """_fit_pictures: 그림 영역을 안에 든 다른 영역(others)과 겹치지 않는 그림 글자·선 그림·이미지의 자리로(맨 위 문장·캡션 영역(top)보다
    위쪽만). 그 아래 다른 영역들 사이에 남은 그림 줄(그림·캡션·표를 한 그림으로 잡은 쪽의 표 몸통: SIX BOUNDARY … Table 4)은 따로 떼어,
    바로 위 캡션이 'Table N'이면 표, 아니면(다른 영역과 겹치지 않는 그림 조각일 때) 그림 영역으로 둔다(그대로 두면 표·그림이 앞 그림 속에
    숨어 번역 보기에서 사라진다)."""
    x0, y0, x1, y1 = bx.bbox
    block = [o.bbox for o in others]
    free = lambda r: not any(_inter(r, b) > 0.3 * max(_area(r), 1e-6) for b in block)  # noqa: E731
    # (쪽 가장자리의 세로 글(내려받은 곳 표기)은 그림 내용이 아니다)
    edge = lambda ln: _edge_vertical(ln, pr.width)  # noqa: E731
    lines = [ln for ln in bx.lines if free(ln.bbox) and not edge(ln)]
    art = [r for r in list(pr.drawings) + list(pr.images) if x0 - 1 <= (r[0] + r[2]) / 2 <= x1 + 1 and y0 - 1 <= (r[1] + r[3]) / 2 <= y1 + 1 and free(r) and _area(r) < 0.9 * _area(bx.bbox)]
    up = lambda r: (r[1] + r[3]) / 2 < top  # noqa: E731
    content = [ln.bbox for ln in lines if up(ln.bbox)] + [r for r in art if up(r)]
    if not content:
        content = [ln.bbox for ln in lines] + art
        low_lines, low_art = [], []
    else:
        low_lines = [ln for ln in lines if not up(ln.bbox)]
        low_art = [r for r in art if not up(r)]
    nb = _union(content)
    if not nb:
        return
    if not art:
        # 그림 조각이 하나도 안 잡히는 그림(PDF 이미지 목록에 없는 그림: SIX BOUNDARY … Fig. 12)은 이름표만으로는 그림 자리를 모른다:
        # 원래 영역을 맨 위 문장·캡션 영역 바로 위까지만 둔다(쪽 끝에 닿은 가로 범위는 이름표 자리 둘레로)
        lx0 = x0 if x0 > 0.05 * pr.width else max(x0, nb[0] - 15)
        lx1 = x1 if x1 < 0.95 * pr.width else min(x1, nb[2] + 15)
        nb = (lx0, y0, lx1, max(nb[3], min(y1, top - 2)))
    nb = (max(nb[0], x0), max(nb[1], y0), min(nb[2], x1), min(nb[3], y1))
    if not (nb[2] - nb[0] > 5 and nb[3] - nb[1] > 5 and _area(nb) < 0.95 * _area(bx.bbox)):
        return
    bx.bbox = nb
    # (줄이 적어도 큰 그림 조각(사진)이 있으면 뗀다: 캡션이 그림 위에 오는 SAE 논문의 'FIGURE 3' 사진)
    big = [r for r in low_art if r[2] - r[0] >= 30 and r[3] - r[1] >= 30]
    if len(low_lines) < 3 and not big:
        return
    lb = _union([ln.bbox for ln in low_lines] + [r for r in low_art if not low_lines or r[1] >= min(l.bbox[1] for l in low_lines) - 2])
    cap_text = lambda o: " ".join(_line_text(l) for l in o.lines).strip()  # noqa: E731
    cap = max((o for o in others if o.bbox[3] <= lb[1] + 4 and CAPTION_RE.match(cap_text(o))), key=lambda o: o.bbox[3], default=None)
    is_table = cap is not None and re.match(r"\s*(table|tab\.)\s*[0-9IVX]", cap_text(cap), re.I)
    # (표가 아니면 다른 영역과 겹치지 않을 때만: 식 번호가 든 줄은 수식(교재 식 (8.4)가 그림 줄로만 잡혀 숨던 것), 아니면 그림 조각이
    #  있을 때 그림(캡션 사이에 낀 두 번째 그림))
    is_eq = not is_table and any(EQNUM_END_RE.search(_line_text(l)) or _EQNUM_ONLY_RE.match(_line_text(l)) for l in low_lines)
    if not is_table and (not (is_eq or low_art) or any(_inter(lb, b.bbox) > 0.1 * _area(lb) for b in pr.boxes if b is not bx)):
        return
    bx.lines = [ln for ln in bx.lines if not any(ln is l for l in low_lines)]
    if bx.raw:
        bx.raw = [ln for ln in bx.raw if not any(ln is l for l in low_lines)]
    nbx = Box(page=bx.page, bbox=lb, cls="table" if is_table else "formula" if is_eq else "picture", lines=low_lines)
    nbx.raw = list(low_lines)
    # 읽기 차례: 표는 제 캡션 바로 뒤, 식·그림은 같은 단에서 그 아래 첫 영역 앞
    if is_table and cap in pr.boxes:
        at = pr.boxes.index(cap) + 1
    else:
        col = [(i, b) for i, b in enumerate(pr.boxes) if b is not bx and b.cls not in ("page-header", "page-footer") and min(b.bbox[2], lb[2]) > max(b.bbox[0], lb[0])]
        below = [i for i, b in col if b.bbox[1] >= lb[1] - 2]
        above = [i for i, b in col if b.bbox[3] <= lb[1] + 2]
        at = min(below) if below else max(above) + 1 if above else pr.boxes.index(bx) + 1
    pr.boxes.insert(at, nbx)


def _promote_styled_headings(pages: list[PageRaw]) -> None:
    """번호 붙은 한 줄 글이 이 논문의 번호 제목과 같은 모양(글꼴·크기, 본문과 다른 모양)이면 제목으로: 레이아웃 모델이 끝에 쌍점이
    붙은 제목('6.6. Experimental Observations:', '6.7. . FEA observations:')을 본문으로 잡았다"""
    def style(bx: Box):
        w = collections.Counter()
        for ln in bx.lines:
            for sp in ln.spans:
                if sp.text.strip():
                    w[(_strip_subset(sp.font), round(sp.size, 1))] += len(sp.text.strip())
        return max(w.items(), key=lambda kv: kv[1])[0] if w else None

    boxes = [bx for pr in pages for bx in pr.boxes]
    body = collections.Counter()
    for bx in boxes:
        if bx.cls in ("text", "list-item"):
            st = style(bx)
            if st:
                body[st] += sum(len(_line_text(l)) for l in bx.lines)
    if not body:
        return
    body_style = body.most_common(1)[0][0]
    head = {style(bx) for bx in boxes if bx.cls == "section-header" and HEADING_NUM_RE.match(" ".join(_line_text(l) for l in bx.lines))}
    head.discard(None)
    head.discard(body_style)
    if not head:
        return
    for bx in boxes:
        if bx.cls not in ("text", "list-item", "orphan") or len(bx.lines) != 1:
            continue
        t = _line_text(bx.lines[0]).strip()
        if len(t) <= 90 and HEADING_NUM_RE.match(t) and not re.search(r"[.!?]$", t) and style(bx) in head:
            bx.cls = "section-header"


def _first_line_indented(bx: Box) -> bool:
    """여러 줄 글 상자의 첫 줄이 나머지 줄보다 들여 쓰였나(글자 크기의 0.8배 넘게)"""
    lines = sorted((ln for ln in bx.lines if ln.spans), key=lambda l: l.bbox[1])
    sizes = [sp.size for ln in lines for sp in ln.spans if sp.text.strip()]
    if len(lines) < 2 or not sizes:
        return False
    return lines[0].bbox[0] - min(l.bbox[0] for l in lines[1:]) > 0.8 * statistics.median(sizes)


def _join_split_paragraphs(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 한 문단을 위아래 두 글 상자로 자른 것을 다시 하나로. 줄 간격이 바뀌는 곳(큰 괄호가 든 줄부터 줄이 벌어짐)에서
    잘려, 두 상자에 번역을 줄 수대로 나눠 넣다 보니 아래 상자 번역이 위 상자 끝줄을 덮었다(0603 27쪽 'Shown in Fig. 21 …').
    잇는 조건: 차례로 붙은 두 글 상자, 같은 단 폭(양 끝 3pt 안), 사이가 반 줄 안(겹쳐도 됨), 위 상자 끝줄이 오른쪽 끝까지 차고,
    아래 상자 첫 줄이 들여 쓰이지 않음(새 문단은 `_indent_paragraphs`가 이미 들여쓰기로 나눴다)."""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            a = out[-1] if out else None
            # (아래 상자가 두 줄 넘게: 단의 오른쪽 끝을 그 줄들로 안다. 한 줄 상자 둘이면 끝줄이 차 있는지 알 수 없다 — 'Plate 2:' 목록 줄, 1쪽 날짜 줄)
            if a is not None and a.cls == bx.cls == "text" and a.lines and len(bx.lines) >= 2 and not getattr(a, "_publication", False) and not getattr(bx, "_publication", False):
                sizes = [sp.size for ln in a.lines + bx.lines for sp in ln.spans if sp.text.strip()]
                size = statistics.median(sizes) if sizes else 0.0
                last = max(a.lines, key=lambda l: l.bbox[3])
                first = min(bx.lines, key=lambda l: l.bbox[1])
                if (
                    size
                    and abs(a.bbox[0] - bx.bbox[0]) <= 3
                    and abs(a.bbox[2] - bx.bbox[2]) <= 3
                    and first.bbox[1] - last.bbox[3] <= 0.5 * size
                    and first.bbox[1] > last.bbox[1] + 0.5 * size
                    and last.bbox[2] >= max(a.bbox[2], bx.bbox[2]) - size
                    and first.bbox[0] - min(a.bbox[0], bx.bbox[0]) <= 0.3 * size
                    # (아래 상자 줄 대부분이 왼쪽 끝에: 내어 쓴 참고문헌은 항목 첫 줄만 왼쪽 끝이라 다음 항목 상자를 잇지 않는다)
                    and sum(1 for l in bx.lines if l.bbox[0] - bx.bbox[0] <= 0.3 * size) >= 0.7 * len(bx.lines)
                ):
                    a.lines = a.lines + bx.lines
                    a.bbox = _union([a.bbox, bx.bbox])
                    continue
            out.append(bx)
        pr.boxes = out


def _insert_rule_bars(pages: list[PageRaw]) -> None:
    """글 속 절댓값·노름의 세로줄을 선으로 그린 PDF(MathType: '∑ₙ |v_O,n|²'의 '|'가 글자가 아니라 짧은 세로선)에서, 글 줄 안
    조각 사이에 짝으로 놓인 줄 높이만 한 세로선을 '|' 글자로 넣는다. 넣지 않으면 번역에 'v_O,n ²'만 남아 세로줄이 사라졌다.
    짝(80pt 안에 둘)이고 조각과 조각 사이(또는 줄 끝)에 있을 때만: 표의 칸 선은 글 상자가 아니라 표에 들어 있어 보지 않는다."""
    for pr in pages:
        vbars = [d for d in pr.drawings if d[2] - d[0] < 0.8 and d[3] - d[1] > 3]
        if not vbars:
            continue
        for bx in pr.boxes:
            if bx.cls not in ("text", "list-item"):
                continue
            for ln in bx.lines:
                spans = [sp for sp in ln.spans if sp.text.strip()]
                if len(spans) < 2:
                    continue
                size = _line_size(ln) or max(sp.size for sp in spans)  # 본문 글자 크기(큰 ∑ 하나에 끌리지 않게)
                h = ln.bbox[3] - ln.bbox[1]
                xs = sorted(
                    (d[0] + d[2]) / 2
                    for d in vbars
                    if ln.bbox[0] < d[0] < ln.bbox[2] and 0.6 * min(h, 1.6 * size) <= d[3] - d[1] <= 2.2 * size
                    and min(d[3], ln.bbox[3]) - max(d[1], ln.bbox[1]) >= 0.6 * (d[3] - d[1])
                )
                xs = [x for i, x in enumerate(xs) if (i and x - xs[i - 1] < 80) or (i + 1 < len(xs) and xs[i + 1] - x < 80)]
                if len(xs) < 2 or len(xs) % 2:
                    continue
                gaps = []
                for x in xs:
                    k = next((i for i in range(len(ln.spans) + 1) if (i == 0 or ln.spans[i - 1].bbox[2] <= x + 0.6) and (i == len(ln.spans) or ln.spans[i].bbox[0] >= x - 0.6)), None)
                    if k is None:
                        break
                    gaps.append((k, x))
                if len(gaps) != len(xs):
                    continue
                for k, x in reversed(gaps):
                    ref = ln.spans[min(k, len(ln.spans) - 1)]
                    base = max(spans, key=lambda s: (abs(s.size - size) < 0.5, len(s.text))).origin[1]
                    ln.spans.insert(k, Span(text="|", font=ref.font, size=size, flags=0, bbox=(x - 0.4, base - 0.75 * size, x + 0.4, base + 0.25 * size), origin=(x - 0.4, base), chars=((x - 0.4, x + 0.4),), color=ref.color))


def postprocess(pages: list[PageRaw], dh: Dehyphenator, title_hint: str = "", own: bool = False) -> dict:
    # 옛 길은 아래 단계를 모두 차례로 부른다. 내 모델 길(own)은 OWN_STEPS로 고른 옛 규칙만(모델이 정한 종류를 덮어쓰지 않게)
    _own_regions(pages) if own else _pp_regions(pages)
    st = (pages, dh, title_hint, *_pp_text(pages, dh, own))
    for name, step in (("vertical", _pp_vertical), ("repeats", _pp_repeats), ("front", _pp_front), ("fixes", _pp_fixes),
                       ("figtext", _pp_figure_text), ("meta", _pp_meta)):
        if not own or name in OWN_STEPS:
            step(*st)
    if own:
        _own_kinds(st[3])
        checks = _own_checks(st[3])
    _pp_levels(*st)
    if not own or "refs" in OWN_STEPS:
        _pp_refs(*st)
    out = _pp_export(*st)
    if own:
        out["checks"] = checks
    return out


def _pp_regions(pages: list[PageRaw]) -> None:
    _split_cross_column(pages)
    _header_formulas(pages)
    _split_merged_tables(pages)
    _split_caption_tails(pages)
    _split_float_captions(pages)
    _split_table_over_figure(pages)
    _caption_figures(pages)
    _block_labels(pages)
    _image_labels(pages)
    _split_text_pictures(pages)
    _figure_notes(pages)  # (그림 글 나누기 뒤: 문장 같은 설명 글이 든 그림을 본문을 삼킨 영역으로 보고 다시 나눴다)
    _fit_pictures(pages)
    _split_front_table(pages)  # (초록 상자 나누기보다 먼저: 제목이 '… Modeling Abstract'인 SAE 머리 표가 초록 상자로 보여 제목·저자·인용 줄이 한 문단이 되던 것)
    _split_prose_tables(pages)
    _split_side_columns(pages)
    _split_lead_label(pages)
    _split_step_labels(pages)
    _split_title_lead(pages)
    _split_formula_prose(pages)
    _split_text_display_math(pages)
    _split_formula_at_text(pages)
    _promote_styled_headings(pages)
    # 레이아웃 모델이 한 영역으로 묶은 여러 문단(번역이 한 문단으로 붙어 원문의 문단 나눔과 어긋난다)
    for pr in pages:
        pr.boxes = [nb for bx in pr.boxes for nb in (_indent_paragraphs(bx, ended=True) if bx.cls == "text" else [bx])]
    _join_split_paragraphs(pages)
    _insert_rule_bars(pages)
def _pp_text(pages: list[PageRaw], dh: Dehyphenator, own: bool = False) -> tuple:
    all_boxes: list[Box] = [bx for pr in pages for bx in pr.boxes]
    body = _body_size(all_boxes)

    for bx in all_boxes:
        bx.kind = CLS_TO_KIND.get(bx.cls, "text")
        # 고정폭 글꼴(Courier 등)이 대부분인 여러 줄 글은 코드(원문 그대로): 교재의 MATLAB 코드가 본문으로 번역되고 줄이 한 문단으로 합쳐졌다
        if bx.kind in ("text", "list") and len(bx.lines) >= 2 and (not own or "mono" in OWN_STEPS):
            n = mono = 0
            for ln in bx.lines:
                for sp in ln.spans:
                    k = len(sp.text.strip())
                    n += k
                    mono += k if (sp.flags & 8 or re.search(r"courier|mono|consolas|menlo", sp.font, re.I)) else 0
            if n and mono >= 0.7 * n:
                bx.kind = "code"
        rich, plain = assemble_box_text(bx, dh)
        # 글머리 기호가 두 번('• •Young’s modulus': 기호 글꼴의 •와 글자 •가 겹쳐 찍힌 PDF)이면 하나로. 번역에 '• •'가 남던 것
        rich, plain = (re.sub(r"^(\s*)([•●▪◦‣∙])\s*\2\s*", r"\1\2 ", s) for s in (rich, plain))
        bx.text = rich
        bx._plain = plain  # type: ignore[attr-defined]
        bx._fs = _box_font_stats(bx)  # type: ignore[attr-defined]
        t = plain.strip()
        # 'A R T I C L E I N F O' → 'Article info' (알려진 머리글만; 암호문 같은 글자 나열은 그대로 둔다)
        if LETTERSPACED_RE.match(t) and t.replace(" ", "").lower() in LETTERSPACED_WORDS:
            bx.text = bx._plain = LETTERSPACED_WORDS[t.replace(" ", "").lower()]  # type: ignore[attr-defined]
            bx._math = bx._bare = bx._words = None  # type: ignore[attr-defined]
        # 'Keywords:' 아래 한 줄에 하나씩 적힌 키워드 → 'Keywords: a; b; c'
        elif len(bx.lines) >= 3:
            parts = [assemble_line(ln.spans) for ln in bx.lines]
            parts = [p for p in parts if p[1]]
            if parts and KEYWORDS_RE.match(parts[0][1]) and all(
                len(p[1]) < 70 and not re.search(r"[;,]$", p[1]) and re.match(r"[A-Z0-9(]", p[1]) for p in parts[1:]
            ):
                head = parts[0][1].strip().rstrip(":.—–-").strip()
                bx.text = f"{head}: " + "; ".join(p[0] for p in parts[1:])
                bx._math = bx._bare = bx._words = None  # type: ignore[attr-defined]
                bx._plain = f"{head}: " + "; ".join(p[1] for p in parts[1:])  # type: ignore[attr-defined]

    _grow_math_to_drawings(all_boxes, {pr.pno + 1: pr.drawings for pr in pages})
    _clamp_math_boxes(all_boxes)

    page_dims = {pr.pno + 1: (pr.width, pr.height) for pr in pages}
    page_drawings = {pr.pno + 1: pr.drawings for pr in pages}
    return all_boxes, body, page_dims, page_drawings

def _pp_vertical(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 세로 방향 텍스트(arXiv 여백 표기 등) → 여백
    for bx in all_boxes:
        if bx.lines and bx.kind in ("text", "header", "footer", "orphan"):
            vertical = sum(1 for ln in bx.lines if abs(ln.dir[0]) < 0.5)
            if vertical >= max(1, len(bx.lines) * 0.6):
                bx.kind = "margin"
                # 눕혀 찍은 표·그림의 세로 캡션('Table 3.2 …', 교재): 바로 옆(30pt 안)에 높이가 겹치는 표·그림 영역이 있으면 캡션이다(여백으로 버려 링크가 없었다)
                if CAPTION_RE.match(bx._plain or "") and any(
                    o.page == bx.page and o.kind in ("table", "figure") and min(o.bbox[3], bx.bbox[3]) - max(o.bbox[1], bx.bbox[1]) > 0.5 * (bx.bbox[3] - bx.bbox[1])
                    and -2 < max(o.bbox[0] - bx.bbox[2], bx.bbox[0] - o.bbox[2]) < 30 for o in all_boxes):
                    bx.kind = "caption"

def _pp_repeats(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 반복되는 머리말/꼬리말
    rep = collections.Counter()
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        # 레이아웃 모델이 어떤 쪽에서는 머리말로, 어떤 쪽에서는 본문으로 본 것도 함께 센다
        if bx.kind in FLOW_KINDS | {"heading", "header", "footer"} and (bx.bbox[3] < 0.09 * H or bx.bbox[1] > 0.91 * H):
            rep[_norm_repeat(bx._plain)] += 1
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        in_margin = bx.bbox[3] < 0.09 * H or bx.bbox[1] > 0.91 * H
        if not in_margin or bx.kind not in FLOW_KINDS | {"heading"}:
            continue
        t = bx._plain.strip()
        if (len(pages) >= 3 and rep[_norm_repeat(t)] >= 3) or PAGE_NUM_RE.match(t):
            bx.kind = "header" if bx.bbox[3] < 0.09 * H else "footer"
    # 쪽 맨 위에 다른 표시(내려받기 도장 등)가 있어 머리말 줄이 위 9% 밖으로 내려간 논문: 다른 쪽들에서 머리말로 잡힌 것과 같은 글이
    # 쪽 위·아래 15% 안에 짧게(두 줄까지) 있으면 머리말이다(본문으로 보면 쪽을 넘는 문장 한가운데에 머리말이 이어 붙는다)
    heads = collections.Counter(_norm_repeat(bx._plain) for bx in all_boxes if bx.kind in ("header", "footer") and bx._plain.strip())
    # 쪽 위·아래 15% 안에서 세 쪽 넘게 되풀이되는 짧은 글(아래 여백이 넓은 Wiley 논문의 'Copyright 2009 John Wiley & Sons, Ltd. Int. J. …'가
    # 각주로 잡혀 번역 대상이 되던 것). 그 글의 일부만 따로 뽑힌 조각('Int. J. Numer. Meth. Engng 2010; 81:939–970')도 머리말이다:
    # 본문으로 두면 다음 쪽 문단 앞에 이어 붙었다
    def edge(bx) -> bool:
        H = page_dims[bx.page][1]
        return bx.bbox[3] < 0.15 * H or bx.bbox[1] > 0.85 * H

    # (두 행까지: 왼쪽 저작권과 오른쪽 학술지 이름이 한 행에 따로 뽑혀 줄은 셋인 Wiley 꼬리말. 수식·참고문헌으로 잡힌 쪽,
    #  캡션 이름표 없이 캡션으로 잡힌 JASA 꼬리말 'J. Acoust. Soc. Am. 153 (4), April 2023'도)
    short = lambda bx: len(_rows_of(bx.lines)) <= 2  # noqa: E731
    repeatable = lambda bx: bx.kind in FLOW_KINDS | {"heading", "footnote", "formula", "reference"} or (bx.kind == "caption" and not CAPTION_RE.match(bx._plain))  # noqa: E731
    rep15 = collections.Counter(_norm_repeat(bx._plain) for bx in all_boxes if (repeatable(bx) or bx.kind in ("header", "footer")) and short(bx) and edge(bx) and bx._plain.strip())
    rep15 = {k: c for k, c in rep15.items() if c >= 3 and len(k) >= 12}
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        t = bx._plain.strip()
        n = _norm_repeat(t)
        if repeatable(bx) and short(bx) and len(t) >= 8 and edge(bx) and not CONTINUED_RE.match(t) and (
            (bx.kind != "footnote" and heads[n] >= 2)
            or (len(pages) >= 3 and (n in rep15 or (len(n) >= 12 and bx.bbox[1] > 0.5 * H and any(n in k for k in rep15))))
            # (조각 맞추기는 쪽 아래만: 1쪽 위 학술지 이름 'Mechanical Systems and Signal Processing'이 매 쪽 머리말의 일부라 숨겨지던 것)
        ):
            bx.kind = "header" if bx.bbox[3] < 0.5 * H else "footer"

def _pp_front(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 학술지 머리글(마스트헤드): 'Contents lists available at …'와 'journal homepage: …' 사이의 학술지 이름 등
    first = [bx for bx in all_boxes if bx.page == 1 and bx.kind not in HIDDEN_KINDS]
    if first:
        H1 = page_dims[1][1]
        marks = [i for i, b in enumerate(first) if b.bbox[1] < 0.3 * H1 and MASTHEAD_RE.search(b._plain)]
        if marks:
            for b in first[marks[0] : marks[-1] + 1]:
                if b.kind in ("text", "heading", "title", "list") and b.bbox[1] < 0.3 * H1:
                    b.kind = "meta"

    # 제목: PDF 정보(메타데이터·책갈피)의 제목과 같은 글이 1쪽에 있으면 그것, 아니면 1쪽 상단의 가장 큰 글자
    first = [bx for bx in first if bx.kind != "meta"]
    hinted = None
    if title_hint and first:
        H1 = page_dims[1][1]
        nh = _norm_key(title_hint)
        # 레이아웃 모델이 1쪽 위쪽의 큰 제목을 머리말(header)로 보기도 한다. 위 여백(9%) 밖에 있으면 제목 후보로도 본다
        tops = [bx for bx in all_boxes if bx.page == 1 and bx.kind == "header" and bx.bbox[3] >= 0.09 * H1]
        for bx in first + tops:
            if bx.kind not in ("heading", "text", "title", "list", "header") or bx.bbox[1] > 0.5 * H1:
                continue
            nb = _norm_key(bx._plain)
            if len(nb) >= 12 and (nb == nh or (nb in nh and len(nb) >= 0.6 * len(nh)) or (nh in nb and len(nh) >= 0.8 * len(nb))):
                hinted = bx
                break
    if hinted is not None:
        for bx in first:
            if bx.kind == "title" and bx is not hinted:
                bx.kind = "heading"
        hinted.kind = "title"
    elif first and not any(bx.kind == "title" for bx in first):
        H1 = page_dims[1][1]
        # 'Abstract', '1 Introduction' 같은 절 제목은 크게 써도 논문 제목이 아니다
        cands = [
            bx
            for bx in first
            if bx.bbox[1] < 0.4 * H1
            and bx.kind in ("heading", "text")
            and bx._fs["size"] >= body * 1.25
            and len(bx._plain) < 300
            and not (ABSTRACT_RE.match(bx._plain) or FRONT_STOP_RE.match(bx._plain) or HEADING_NUM_RE.match(bx._plain))
        ]
        if cands:
            top = max(cands, key=lambda b: (b._fs["size"], -b.bbox[1]))
            top.kind = "title"
        else:
            # 옛 학술지: 본문과 같은 크기의 대문자로만 쓴 제목(1쪽 위쪽의 첫 대문자 글). 제목이 본문으로 잡히면 번역되어 원문 제목이 가려진다
            caps = next(
                (
                    bx for bx in first
                    if bx.bbox[1] < 0.4 * H1 and bx.kind in ("heading", "text") and 20 <= len(bx._plain.strip()) < 300
                    and sum(c.isupper() for c in bx._plain) >= 0.9 * max(1, sum(c.isalpha() for c in bx._plain))
                    and not (ABSTRACT_RE.match(bx._plain) or FRONT_STOP_RE.match(bx._plain) or HEADING_NUM_RE.match(bx._plain) or MASTHEAD_RE.search(bx._plain))
                ),
                None,
            )
            if caps is not None:
                caps.kind = "title"
    # 여러 개로 나뉜 제목 합치기 표시는 생략(각각 title)

    # 초록
    for bx in all_boxes:
        if bx.page <= 2 and bx.kind == "text" and ABSTRACT_RE.match(bx._plain) and len(bx._plain) > 150:
            bx.kind = "abstract"

    # 1쪽 앞부분(front matter) 정리
    #  - 제목보다 위: 학술지 이름, 로고 옆 글, URL 등 → meta(번역하지 않음)
    #  - 제목 다음 ~ 초록/하이라이트/첫 절 이전: 저자, 소속, 투고·게재 날짜 → authors(번역하지 않음)
    if first:
        W1, H1 = page_dims[1]
        p1 = [b for b in all_boxes if b.page == 1]
        title_idx = next((i for i, b in enumerate(p1) if b.kind == "title"), None)
        if title_idx is not None:
            title_box = p1[title_idx]
            for b in p1[:title_idx]:
                if b.kind in ("text", "heading", "list") and b.bbox[3] <= title_box.bbox[1] + 2:
                    b.kind = "meta"
            for b in p1[title_idx + 1 :]:
                t = b._plain.strip()
                # 이름 머리글자로 시작하는 저자 줄('K. Sepahvand a,⇑, M. Scheffler b')은 'A. 소제목'이 아니다(쉼표·위첨자·다른 머리글자가 있다)
                names = bool(re.match(r"[A-Z]\.\s", t)) and ("," in t or "<sup>" in b.text or bool(re.search(r"\s[A-Z]\.\s", t)))
                if b.kind == "abstract" or (b.kind == "heading" and (ABSTRACT_RE.match(t) or FRONT_STOP_RE.match(t) or (HEADING_NUM_RE.match(t) and not names))):
                    break
                if b.kind == "text" and len(t) < 40 and (ABSTRACT_RE.match(t) or FRONT_STOP_RE.match(t)):
                    break  # 아직 본문으로 잡혀 있는 'Abstract' 머리글(아래에서 소제목이 된다)
                if b.kind == "text" and len(t) > 300 and not AFFIL_RE.search(t):
                    break
                if b.kind in ("text", "heading", "list"):
                    b.kind = "authors"

def _pp_fixes(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 본문(text)으로 분류된 각주 / 소제목 / 캡션 보정
    for bx in all_boxes:
        W, H = page_dims[bx.page]
        fs = bx._fs
        t = bx._plain.strip()
        # 캡션 이름표('FIGURE 1 …')로 시작하고 그림·표 블록에 위아래로 맞닿은 각주·본문 블록은 캡션(쪽 아래의 작은 글씨라 각주로 잡히던 것)
        if (
            bx.kind in ("footnote", "text", "list")
            and CAPTION_RE.match(t)
            and len(t) < 600
            and not CAPTION_SENTENCE_RE.match(t)
            and any(
                o.page == bx.page and o.kind in ("figure", "table") and min(o.bbox[2], bx.bbox[2]) > max(o.bbox[0], bx.bbox[0])
                and (-4 < o.bbox[1] - bx.bbox[3] < 14 or -4 < bx.bbox[1] - o.bbox[3] < 14)
                for o in all_boxes
            )
        ):
            bx.kind = "caption"
            continue
        if bx.kind in ("text", "list") and bx.bbox[1] > 0.70 * H and fs["size"] and fs["size"] < body * 0.92 and len(t) < 600:
            # 아래쪽의 작은 글씨: 각주(교신저자, 이메일, DOI·저작권 표기 포함)
            if FOOTNOTE_START_RE.match(bx.text) or bx.text.startswith("<sup>") or bx.page == 1 or FOOTNOTE_HINT_RE.search(t):
                bx.kind = "footnote"
                continue
        if bx.kind in ("text", "list") and CONTINUED_RE.match(t):
            # '(continued on next page)': 본문 흐름에 끼면 쪽을 넘어 이어지는 문단과 한 문단이 된다
            bx.kind = "meta"
            continue
        if bx.kind == "text":
            if CAPTION_RE.match(t) and len(t) < 600 and not CAPTION_SENTENCE_RE.match(t):
                # 'Figure 3: ...' 로 시작하는 짧은 블록('Figure 11 presents the …'처럼 번호 뒤에 바로 소문자 낱말이 오는 본문 문장은 아니다)
                bx.kind = "caption"
                continue
            nlines = len(bx.lines)
            ends_sentence = t.endswith((".", "!", "?", ";")) and len(t) > 40
            if nlines <= 2 and 2 < len(t) <= 120 and not ends_sentence:
                strong = fs["bold"] > 0.6 or (fs["size"] >= body * 1.08)
                numbered = bool(HEADING_NUM_RE.match(t)) and (fs["bold"] > 0.5 or fs["italic"] > 0.6 or fs["size"] >= body * 1.05)
                if (strong or numbered) and not t.endswith(","):
                    bx.kind = "heading"
                    if not bx.level:
                        bx.level = 3
        if bx.kind == "heading" and not t:
            bx.kind = "text"
        if bx.kind in ("heading",) and len(t) > 200:
            bx.kind = "text"
        if bx.kind == "code" and fs["mono"] < 0.3:
            bx.kind = "text"
        if bx.kind in ("text", "list"):
            # 줄 번호를 1:, 2:, 3: … 차례로 매긴 알고리즘 상자는 코드처럼 원문 그대로 둔다(번역해 다시 흘리면 줄 구조가 무너진다)
            steps = [int(m.group(1)) for m in (ALGO_STEP_RE.match(_line_text(l)) for l in bx.lines) if m]
            # (줄 번호가 없어도 'Require:'·'Input:'으로 시작하는 세 줄 넘는 의사코드 상자도)
            first = _line_text(min(bx.lines, key=lambda l: (l.bbox[1], l.bbox[0]))) if bx.lines else ""
            if steps[:3] == [1, 2, 3] or (len(bx.lines) >= 4 and re.match(r"^\s*(Require|Ensure|Input|Output)\s*:", first)):
                bx.kind = "code"

    # 식 영역 안이나 두 식 사이에 홀로 놓인 연결어 줄('and', 'or')은 식의 일부로 원문 그대로 둔다(앞 문단에 이어 붙으면 번역이
    # 식 앞 문단 끝에 '그리고'로 붙는다)
    for bx in all_boxes:
        if bx.kind not in ("text", "heading") or len(bx.lines) != 1 or not re.fullmatch(r"(and|or|and hence|or equivalently|then|resp\.)[,.]?", bx._plain.strip()):
            continue
        cy = (bx.bbox[1] + bx.bbox[3]) / 2
        forms = [o for o in all_boxes if o.page == bx.page and o.kind == "formula"]
        inside = any(o.bbox[1] <= cy <= o.bbox[3] for o in forms)
        h = bx.bbox[3] - bx.bbox[1]
        between = any(o.bbox[3] <= bx.bbox[1] + 1 and bx.bbox[1] - o.bbox[3] < 2.5 * h for o in forms) and any(o.bbox[1] >= bx.bbox[3] - 1 and o.bbox[1] - bx.bbox[3] < 2.5 * h for o in forms)
        if inside or between:
            bx.kind = "formula"

def _pp_figure_text(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 그림·표 영역 안에 통째로 든 짧은 한 줄(문장 끝 없음)은 그 그림·표의 글자다(표 머리 칸 'fmax/Hz and Elements Per Wavelength'이
    # 본문으로 잡혀 번역되던 것)
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind != "text" or len(bx.lines) != 1 or not t or len(t.split()) > 12 or TERMINAL_RE.search(t) or re.match(r"[a-z]+(?:\s|$)", t):  # (문장 조각 'i are', 'and in terms of h as'는 빼고, 기호로 시작하는 'fmax/Hz and …'는)
            continue
        if any(o.page == bx.page and o.kind in ("figure", "table") and o.bbox[0] - 1 <= bx.bbox[0] and bx.bbox[2] <= o.bbox[2] + 1 and o.bbox[1] - 1 <= bx.bbox[1] and bx.bbox[3] <= o.bbox[3] + 1 for o in all_boxes):
            bx.kind = "figure"

    _figure_labels(pages, body)
    kept = {id(b) for pr in pages for b in pr.boxes}
    all_boxes[:] = [b for b in all_boxes if id(b) in kept]  # 그림에 합쳐진 글 블록

def _pp_meta(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 첫 쪽의 'Highlights' 이름표와 CRediT 저자 역할 문단('Sophie Cram: Writing – review & editing, …')은 출판·저자 정보다(원문 그대로)
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind in ("text", "heading") and ((bx.page <= 2 and re.fullmatch(r"(?i)highlights|graphical abstract", t)) or (CREDIT_RE.match(t) and len(CREDIT_ROLE_RE.findall(t)) >= 2)):
            bx.kind = "meta"
        # 어느 쪽이든 저작권 고지('… All rights reserved. No part of this publication …')와 ORCID 목록('ORCID', 'Sophie Cram https://orcid.org/…')
        elif bx.kind in ("text", "heading", "list", "footnote") and t and len(t) < 900 and (
            re.search(r"(?i)all rights reserved", t) or re.fullmatch(r"(?i)orcid(?: ids?)?", t) or len(re.sub(r"https?://orcid\.org/\S+", "", t)) < 0.5 * len(t)
        ):
            bx.kind = "meta"
        # 책 장 PDF 첫 쪽의 책 정보 줄('Engineering Vibroacoustic Analysis: …, First Edition. Edited by …')은 출판 정보(각주로 번역되던 것)
        elif bx.page == 1 and bx.kind in ("text", "footnote") and len(t) < 400 and re.search(r"\b(?:first|second|third|\d+(?:st|nd|rd|th))\s+edition\b.*\bedited by\s+[A-Z]", t, re.I):
            bx.kind = "meta"

    # 1~2쪽에서 글자를 하나씩 띄어 쓴 머리글(Elsevier 'a r t i c l e  i n f o  a b s t r a c t')은 출판 정보 이름표다: 번역하지 않고
    # 원문 그대로 둔다(번역하면 두 머리글이 '논문 정보 및 초록' 하나로 합쳐져 한쪽 자리에만 보인다)
    for bx in all_boxes:
        toks = bx._plain.split()
        if bx.page <= 2 and bx.kind in ("text", "heading", "list") and len(toks) >= 6 and all(len(t) == 1 and t.isalpha() for t in toks):
            bx.kind = "meta"

    # 1~2쪽의 출판·행정 정보 각주(교신 저자, 이메일, DOI·링크, 접수·게재일, 저작권·사용 허가, 연구비 지원, 주소)는
    # 번역하지 않고 원문 그대로 둔다(meta). 내용을 설명하는 각주는 그대로 번역한다.
    for bx in all_boxes:
        if bx.page > 2 or bx.kind not in ("footnote", "text", "list"):
            continue
        t = bx._plain.strip()
        if not t or len(t) > 900:
            continue
        if bx.kind != "footnote":
            # 본문으로 잡힌 것은 1쪽 아래쪽의 작은 글씨만
            H = page_dims[bx.page][1]
            if bx.page != 1 or bx.bbox[1] < 0.6 * H or not bx._fs["size"] or bx._fs["size"] >= body * 0.97:
                continue
        if FORMAL_NOTE_RE.search(t):
            bx.kind = "meta"

    # 1~2쪽의 키워드 목록은 번역하지 않고 원문 그대로 둔다(keywords). 편집 정보('Communicated by …',
    # 'Article history: Received …')와 'Article info' 머리글은 출판 정보(meta)로 둔다.
    # 'A R T I C L E I N F O'가 아래 내용과 한 블록으로 잡혔으면 그 머리글을 떼고 판단한다.
    for i, bx in enumerate(all_boxes):
        if bx.page > 2 or bx.kind not in ("text", "list", "heading", "abstract", "authors", "footnote"):
            continue
        t = bx._plain.strip()
        if not t or len(t) > 600:
            continue
        # 떼어 낸 출판 정보 줄, 접수 이력('Received …; Accepted …'), 저작권·DOI로 시작하는 짧은 상자
        if getattr(bx, "_publication", False) or (len(t) < 400 and HISTORY_RE.search(t)) or HISTORY_ONE_RE.match(t) or (len(t) < 300 and COPYRIGHT_LINE_RE.match(t)) or (len(t) < 200 and re.search(r"creativecommons\.org|\blicen[cs]e\s*\(https?://", t)):
            bx.kind = "meta"
            continue
        m = ARTICLE_INFO_PREFIX_RE.match(t)
        rest = t[m.end() :].strip() if m else t
        if KEYWORDS_LEAD_RE.match(rest):
            bx.kind = "keywords"
        elif KEYWORDS_RE.match(rest):
            # 'Keywords' 머리글만 따로 잡힌 경우: 바로 아래의 짧은 목록도 키워드
            bx.kind = "keywords"
            nx = next((b for b in all_boxes[i + 1 :] if b.kind not in HIDDEN_KINDS), None)
            if (
                nx is not None
                and nx.page == bx.page
                and nx.kind in ("text", "list", "authors")
                and len(nx._plain) < 400
                and not re.search(r"[a-z]{2}\.\s+[A-Z]", nx._plain)
                and 0 <= nx.bbox[1] - bx.bbox[3] < 30
            ):
                nx.kind = "keywords"
        elif EDITORIAL_RE.match(rest):
            bx.kind = "meta"
        elif m and not rest and bx.kind in ("heading", "authors", "text"):
            bx.kind = "meta"

    # 논문 첫 쪽(1~2쪽)에서 초록·서론 머리글 앞의 짧은 저자 줄('Caglar Gurbuz,a) Martin Eser, … and Steffen Marburg')과 소속 줄
    # ('Acoustic Division, PSA Peugeot-Citroën, …, France')은 저자 정보다(번역하지 않음). JASA는 표지 다음 쪽이 첫 쪽이다
    names = re.compile(r"^\s*([A-Z][\w'’\-]+\.?\s+){1,3}[A-Z][\w'’\-]+\s*(<sup>[^<]*</sup>)?\s*(,|\band\b)")
    affil = re.compile(r"\b(division|laboratoire|laborator(y|ies)|department|university|universit[éa]|institute|centre|center|corporation|school of|faculty)\b", re.I)
    for pg in (1, 2):
        idx = [i for i, b in enumerate(all_boxes) if b.page == pg]
        stop = next((i for i in idx if all_boxes[i].kind == "heading" and re.match(r"^\s*(abstract|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t|summary|i\.\s|1\.?\s+introduction|introduction)", all_boxes[i]._plain.strip(), re.I)), None)
        for i in idx:
            if stop is None or i >= stop:
                break
            b = all_boxes[i]
            if b.kind == "text" and len(b._plain.strip()) < 400 and (names.match(b.text or "") or affil.search(b._plain)):
                b.kind = "authors"

    # 책 장 PDF: 큰 장 번호('3')만 제목이 되면 바로 아래의 큰 글(장 이름 'Interior and Exterior Sound')이 제목이다(저자로 잡혀 있었다).
    # 장 번호는 원문 그대로 두는 출판 정보로
    tb = next((b for b in all_boxes if b.page == 1 and b.kind == "title"), None)
    if tb is not None and re.fullmatch(r"\d{1,3}", tb._plain.strip()):
        i = all_boxes.index(tb)
        nx = next((b for b in all_boxes[i + 1 : i + 4] if b.page == 1 and b.kind in ("authors", "text", "heading") and b._fs["size"] >= 1.3 * body), None)
        if nx is not None:
            tb.kind, nx.kind = "meta", "title"

    # 'Contact Information' 머리글 바로 아래의 연락처(소속·주소·이메일)는 저자 정보다
    for i, b in enumerate(all_boxes[:-1]):
        if b.kind == "heading" and re.match(r"^\s*(contact information|author information|corresponding author)\s*$", b._plain.strip(), re.I):
            for nx in all_boxes[i + 1 : i + 5]:
                if nx.kind == "reference" or nx.page != b.page or REFERENCES_RE.match(nx._plain.strip()) or APPENDIX_RE.match(nx._plain.strip()):
                    break
                if nx.kind == "text" and len(nx._plain) < 400:
                    nx.kind = "authors"

    # 그림 출처 표기('© SAE International and VIF.')는 원문 그대로. 목록으로 잡힌 번호 소제목('B.1.1. Convergence of …')과
    # 뒷부분 머리글('Data availability')은 소제목이다(번역하지 않고 원문으로 둔다).
    # 숫자 번호 소제목('2. Variance-based methods and Sobol’ decomposition')은 다른 번호 소제목과 글꼴(이름·크기)이 같을 때만
    # (본문 목록의 '1. Mesh generation'과 가르기 위해)
    def font_key(bx):
        c = collections.Counter()
        for ln in bx.lines:
            for sp in ln.spans:
                c[(_strip_subset(sp.font), round(sp.size))] += len(sp.text.strip())
        return c.most_common(1)[0][0] if c else None

    head_fonts = {font_key(b) for b in all_boxes if b.kind == "heading" and re.match(r"^\s*\d+(\.\d+)*\.?\s+[A-Z]", b._plain)}
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind in ("caption", "text") and len(t) < 120 and re.match(r"^\s*(©|ⓒ)", t):
            bx.kind = "meta"
        elif bx.kind == "list" and len(bx.lines) == 1 and len(t) < 90 and not re.search(r"[.:;,]\s*$", t) and (
            re.match(r"^\s*[A-Z](\.\d+){1,3}\.?\s+[A-Z]", t) or BACK_HEAD_RE.match(t)
            or (re.match(r"^\s*\d+(\.\d+){0,3}\.?\s+[A-Z]", t) and font_key(bx) in head_fonts)
        ):
            num = re.match(r"^\s*(\d+(?:\.\d+)*)", t)
            bx.kind, bx.level = "heading", len(num.group(1).split(".")) if num else 3

    # 소제목으로 잘못 잡힌 것 바로잡기
    #  - 'Fig. B.30.', 'Algorithm 2. …' → 캡션
    #  - 식 번호 '(15)'로 끝나거나 대부분 수식인 줄 → 수식
    #  - 소문자로 시작하는 짧은 조각('domain:') → 본문
    for bx in all_boxes:
        if bx.kind != "heading" or getattr(bx, "_is_ref_head", False):
            continue
        t = bx._plain.strip()
        if REFERENCES_RE.match(t) or APPENDIX_RE.match(t):
            continue
        if CAPTION_RE.match(t):
            bx.kind = "caption"
            continue
        math_len = sum(len(plain_from_rich(m)) for m in re.findall(r"<m>(.*?)</m>", bx.text))
        if (EQNUM_END_RE.search(t) and not HEADING_NUM_RE.match(t)) or math_len >= 0.4 * max(1, len(t)):
            bx.kind = "formula"
            continue
        # 변수를 본문 글꼴로 짠 번호 없는 식('v_Cb = Y_Cbc f̄_Sc', 번호 '(2)'는 따로 잡힘): 기능어 없이(낱말 하나까지) 등호·부등호가 있다
        if not HEADING_NUM_RE.match(t) and any(c in _RELATIONS for c in t) and bx.lines:
            stop, words, _pc, _ns = _row_prose_stats(bx.lines)
            if stop == 0 and words <= 1:
                bx.kind = "formula"
                continue
        # 쌍점으로 끝나는 여러 낱말 줄('Step 3: Interpolation and second set of PCE:')은 아래 목록을 여는 본문이다: 제목으로 두면 원문 그대로
        # 남아(다른 'Step' 줄은 번역됨) 바로 밑 번역 줄과 겹친다. 'ABSTRACT:' 같은 한 낱말 머리글은 제목 그대로
        # (번호로 시작하는 짧은 제목 '6.6. Experimental Observations:', '3. Materials and Methods:'는 제목 그대로)
        numbered_head = bool(re.match(r"^\d+(\.\d+)*\.?[\s.]+[A-Z]", t)) and len(t.split()) <= 8
        if (re.match(r"^[a-z]", t) and not re.match(r"^[a-z][.)]\s", t)) or (re.search(r"[:：]\s*$", t) and len(t.split()) >= 3 and not numbered_head):
            bx.kind = "text"
        # 한국어 문장('면 커버에 분포한다.': 단 맨 위로 넘어간 문장 끝)은 소제목이 아니다(한국어 소제목은 '…다.'로 끝나지 않는다)
        elif re.search(r"[가-힣]다\.$", t):
            bx.kind = "text"

    # 본문 문장으로 시작하는 캡션('Fig. 2a shows …', 'Figs. 9 and 10 present …', 'Fig. 9는 …')은 본문이다(레이아웃 모델이 캡션으로 잡던 것)
    for bx in all_boxes:
        if bx.kind == "caption" and CAPTION_SENTENCE_RE.match(bx._plain):
            bx.kind = "text"

    # 같은 이름표의 캡션이 그림·표 없이 위아래로 바로 붙어 쌓이면 캡션이 아니라 목록 줄이다('Plate 1: dimensions …', 'Plate 2: …':
    # 'plate'가 캡션 이름표 낱말이라 본문의 자료 목록이 캡션이 되었다). 캡션은 저마다 그림·표에 딸려 있어 둘이 바로 붙지 않는다
    caps = [bx for bx in all_boxes if bx.kind == "caption" and bx.lines]
    lab = lambda bx: (lambda m: m and m.group(1).lower().rstrip("."))(CAPTION_RE.match(bx._plain))  # noqa: E731
    stacked: list = []
    for a in caps:
        for b in caps:
            if a is b or a.page != b.page or not lab(a) or lab(a) != lab(b):
                continue
            size = max(bx._fs["size"] or 0 for bx in (a, b)) or 10.0
            if abs(a.bbox[0] - b.bbox[0]) <= size and 0 <= b.bbox[1] - a.bbox[3] <= 0.8 * size:
                stacked += [a, b]
    for bx in stacked:
        bx.kind = "list"

    # 같은 번호의 캡션이 둘이면('TABLE 8 Average …'와 표 아래 'Table 8. We see that …') 본문 글꼴로 짠 쪽은 본문이다:
    # 단을 넘어 이어지는 문장의 뒷부분이 캡션이 되어 앞 문장이 엉뚱한 다음 문단과 이어졌다
    def main_font(bx):
        c = collections.Counter()
        for ln in bx.lines:
            for sp in ln.spans:
                c[_strip_subset(sp.font)] += len(sp.text.strip())
        return c.most_common(1)[0][0] if c else ""

    body_font = collections.Counter()
    for bx in all_boxes:
        if bx.kind == "text":
            body_font[main_font(bx)] += len(bx._plain)
    body_font = body_font.most_common(1)[0][0] if body_font else ""
    labels = collections.defaultdict(list)
    for bx in all_boxes:
        m = bx.kind == "caption" and re.match(r"^\s*(fig\.?|figure|table|tab\.)\s*([A-Z]?\.?\s?[0-9IVXivx]+)", bx._plain, re.I)
        if m and not re.search(r"\(\s*cont(?:inued|'d)?\b", bx._plain, re.I):  # 다음 쪽으로 이어진 표의 'Table 3.2 (Continued)'는 같은 번호로 세지 않는다
            labels[("fig" if m.group(1).lower().startswith("fig") else "tab", m.group(2).replace(" ", "").upper())].append(bx)
    for group in labels.values():
        fonts = [main_font(bx) for bx in group]
        if len(group) > 1 and body_font and any(f != body_font for f in fonts):
            for bx, f in zip(group, fonts):
                if f == body_font:
                    bx.kind = "text"

def _pp_levels(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 소제목 수준: 번호 깊이 우선, 없으면 글자 크기
    head_sizes = sorted(
        {round(bx._fs["size"]) for bx in all_boxes if bx.kind == "heading" and bx.cls == "section-header"},
        reverse=True,
    )
    for bx in all_boxes:
        if bx.kind != "heading":
            continue
        t = bx._plain.strip()
        m = re.match(r"^\s*(?:§\s*)?(\d+(?:\.\d+)*)\.?\s", t)
        ma = re.match(r"^\s*[A-Z]((?:\.\d+)+)\.?\s", t)  # 부록 번호 'A.1.', 'B.1.2.'
        if m:
            bx.level = min(4, m.group(1).count(".") + 1)
        elif ma:
            bx.level = min(4, ma.group(1).count(".") + 1)
        elif APPENDIX_RE.match(t):
            bx.level = 1
        elif re.match(r"^\s*[IVX]+\.\s", t):
            bx.level = 1
        elif re.match(r"^\s*[A-Z]\.\s", t):
            bx.level = 2
        elif bx.cls == "section-header" and head_sizes:
            try:
                bx.level = min(3, head_sizes.index(round(bx._fs["size"])) + 1)
            except ValueError:
                bx.level = 2
        else:
            bx.level = 3

def _pp_refs(pages: list[PageRaw], dh: Dehyphenator, title_hint: str, all_boxes: list, body: float, page_dims: dict, page_drawings: dict):
    # 참고문헌 구간
    in_refs = False
    for bx in all_boxes:
        t = bx._plain.strip()
        if bx.kind in ("heading", "title", "text") and REFERENCES_RE.match(t):
            bx.kind = "heading"
            bx.level = bx.level or 1
            in_refs = True
            bx._is_ref_head = True  # type: ignore[attr-defined]
            continue
        if in_refs:
            if bx.kind == "heading":
                # 부록·감사의 글(SAE 논문은 참고문헌 뒤에 'Acknowledgments'가 온다) 등 새 절이 시작되면 참고문헌 구간 종료
                if APPENDIX_RE.match(t) or BACK_HEAD_RE.match(t) or re.match(r"^\s*([A-Z]|\d+)(\.\d+)*\.?\s+[A-Z]", t):
                    in_refs = False
                else:
                    bx.kind = "reference"
                continue
            if bx.kind in ("text", "list", "orphan", "footnote", "authors"):
                bx.kind = "reference"
    # 'References' 제목을 읽지 못한 논문(제목 글자가 비어 뽑힘): 끝쪽에 참고문헌 항목으로 시작하는 글 상자가 셋 넘게 이어지면
    # 그 묶음(쪽이 한 쪽 넘게 끊기지 않는 것)의 첫 항목부터 참고문헌으로 본다(부록 등 새 절 제목에서 멈춤).
    # 같은 쪽에서 그 앞에 있어도 항목이 든 상자('Data availability [2] El Khatiri W, …'처럼 옆 단과 붙어 뽑힌 것)는 참고문헌
    if not any(getattr(bx, "_is_ref_head", False) for bx in all_boxes):
        body_kinds = ("text", "list", "orphan", "footnote")
        starts = [i for i, bx in enumerate(all_boxes) if bx.kind in body_kinds and REF_ENTRY_RE.match(bx._plain.strip())]
        k = len(starts) - 1
        while k > 0 and all_boxes[starts[k - 1]].page >= all_boxes[starts[k]].page - 1:
            k -= 1
        if len(starts) - k >= 3:
            first, p0 = starts[k], all_boxes[starts[k]].page
            for i, bx in enumerate(all_boxes):
                t = bx._plain.strip()
                if i < first:
                    if bx.page == p0 and bx.kind in body_kinds and REF_ENTRY_RE.search(t):
                        bx.kind = "reference"
                    continue
                if bx.kind == "heading" and (APPENDIX_RE.match(t) or BACK_HEAD_RE.match(t) or re.match(r"^\s*([A-Z]|\d+)(\.\d+)*\.?\s+[A-Z]", t)):
                    break
                if bx.kind in body_kinds:
                    bx.kind = "reference"

    # 제목도 대괄호 번호도 없는 참고문헌 목록(AIP 형식의 위첨자 번호 '1S. Li, …', '12. Author …'): 번호가 1부터 차례로 이어지는
    # 항목이 다섯 넘게 문서 끝쪽까지 가고 대부분에 연도가 있으면 참고문헌이다(본문의 번호 목록은 짧고 연도가 없다)
    if not any(bx.kind == "reference" for bx in all_boxes):
        body_kinds = ("text", "list", "orphan", "footnote")
        num_re = re.compile(r"^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)]?)\s*(?=[A-Z])")
        cand = []
        for i, bx in enumerate(all_boxes):
            m = num_re.match(bx._plain) if bx.kind in body_kinds else None
            if m:
                cand.append((i, int(m.group(1) or m.group(2) or m.group(3))))
        start = next((k for k in range(len(cand) - 1, -1, -1) if cand[k][1] == 1), None)
        chain = cand[start:] if start is not None else []
        steady = all(0 < b[1] - a[1] <= 3 for a, b in zip(chain, chain[1:]))
        dated = sum(1 for i, _n in chain if re.search(r"\b(?:19|20)\d{2}\b", all_boxes[i]._plain))
        if len(chain) >= 5 and steady and dated >= 0.6 * len(chain) and all_boxes[chain[-1][0]].page >= len(pages) - 1:
            for bx in all_boxes[chain[0][0] :]:
                t = bx._plain.strip()
                if bx.kind == "heading" and (APPENDIX_RE.match(t) or BACK_HEAD_RE.match(t) or re.match(r"^\s*([A-Z]|\d+)(\.\d+)*\.?\s+[A-Z]", t)):
                    break
                if bx.kind in body_kinds:
                    bx.kind = "reference"

    # 제목도 번호도 없는 저자·연도 참고문헌 목록(JASA 형식 'Soize, C. (2000). “…”'): '성, 이름 머리글자. … (연도)'로 시작하는 항목이
    # 다섯 넘게 이어져 문서 끝쪽까지 가면 첫 항목부터 참고문헌이다. 항목 사이에는 짧은 이어짐 조각('5th ed. …')이나 그림·머리말만 낀다.
    # (본문으로 남으면 목록이 번역되고, 본문의 '(Soize, 2000)' 인용을 이을 곳이 없다)
    if not any(bx.kind == "reference" for bx in all_boxes):
        body_kinds = ("text", "list", "orphan", "footnote")
        entry = re.compile(r"^\s*[A-Z][\w'’\-]*[a-zà-ÿ][\w'’\-]*(?:[ \-][A-Z][\w'’\-]+)*,\s+(?:[A-Z][a-z]?\.[\s\-]?)+")
        dated = re.compile(r"\((?:19|20)\d{2}[a-z]?\)|,\s*(?:19|20)\d{2}[a-z]?\.")
        idx = [i for i, bx in enumerate(all_boxes) if bx.kind in body_kinds and entry.match(bx._plain) and dated.search(bx._plain[:300])]
        run: list = []
        for i in reversed(idx):
            if run:
                between = [b for b in all_boxes[i + 1 : run[0]] if b.kind in body_kinds]
                if any(len(b._plain) > 400 for b in between):  # 단을 넘어간 항목의 이어지는 조각은 끊지 않는다
                    break
            run.insert(0, i)
        if len(run) >= 5 and all_boxes[run[-1]].page >= len(pages) - 1:
            for bx in all_boxes[run[0] :]:
                if bx.kind == "heading" and APPENDIX_RE.match(bx._plain.strip()):
                    break
                if bx.kind in body_kinds:
                    bx.kind = "reference"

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


def _clip_under_rules(boxes: list, drawings: dict) -> list:
    """수식 조각 자리([쪽, x0, y0, x1, y1, 기준선, …])의 아래 끝을, 기준선 아래로 지나가는 조각보다 긴 가는 가로줄(SAE 캡션 아래 구분선) 위에서
    멈춘다. 그대로면 원문 그림으로 보이는 수식에 그 줄 토막이 딸려 와 번역 속 'δ = 0.1'에 밑줄이 그어졌다"""
    out = []
    for bx in boxes:
        if bx and len(bx) > 5:
            for r in drawings.get(bx[0]) or ():
                if r[3] - r[1] < 1.2 and r[0] < bx[1] - 2 and r[2] > bx[3] + 2 and bx[5] < r[1] < bx[4]:
                    bx = list(bx)
                    bx[4] = round(max(bx[5] + 0.5, r[1] - 0.9), 2)  # (줄 굵기의 반, 화면이 그림을 자를 때 더하는 0.2pt, 번짐까지)
        out.append(bx)
    return out


def _same_formula(b: list, c: list) -> bool:
    """두 수식 조각(원문 위치 [쪽, x0, y0, x1, y1, 기준선, 글자 크기])이 원문에서 한 식을 이루는가.
    거의 같은 자리를 차지하거나(악센트 줄이 따로 뽑힌 경우), 위아래로 맞닿아 쌓인 경우(첨자 줄, 모자 기호 등)."""
    if b[0] != c[0]:
        return False
    ix = min(b[3], c[3]) - max(b[1], c[1])
    iy = min(b[4], c[4]) - max(b[2], c[2])
    if ix <= 0 or iy <= 0:
        return False
    wb, wc = b[3] - b[1], c[3] - c[1]
    small = min(wb * (b[4] - b[2]), wc * (c[4] - c[2]))
    if small > 0 and ix * iy > 0.5 * small:
        return True
    big = max(b[6], c[6])
    stacked = min(b[6], c[6]) < 0.8 * big or abs(b[5] - c[5]) < 0.9 * big  # 첨자 줄이거나 같은 줄 높이 안
    return iy > 0.3 and ix > 0.25 * min(wb, wc) and stacked


def _group_math_boxes(mb: list, ub: Optional[list] = None) -> tuple[list, Optional[list]]:
    """수식 조각 위치 목록을 정리한다. 원문에서 한 식을 이루는 조각들(악센트·첨자 줄이 따로 추출된 경우 등)은
    하나로 묶어, 묶음 전체 영역을 모든 조각에 주고 대표(첫) 조각 번호를 적는다. 그런 식 위에 겹친 수식 밖 □도
    식에 흡수한다(표시하지 않음).
    결과: (항목 [쪽, x0, y0, x1, y1, 기준선, 글자 크기, 묶음 번호] 또는 None 목록,
           수식 밖 □ 목록 — 흡수된 □는 8번째 값이 -1)"""
    out: list = [None if b is None else list(b) + [i] for i, b in enumerate(mb)]
    changed = True
    while changed:
        changed = False
        for i, b in enumerate(out):
            if b is None or b[7] != i:
                continue
            for j in range(i + 1, len(out)):
                c = out[j]
                if c is None or c[7] != j or not _same_formula(b, c):
                    continue
                b[1], b[2], b[3], b[4] = min(b[1], c[1]), min(b[2], c[2]), max(b[3], c[3]), max(b[4], c[4])
                for k, d in enumerate(out):
                    if d is not None and (k == j or d[7] == j):
                        d[7] = i
                changed = True
    bare_out = None
    if ub is not None:
        bare_out = [None if b is None else list(b) + [0] for b in ub]
        for u in bare_out:
            if u is None:
                continue
            for i, b in enumerate(out):
                if b is not None and b[7] == i and _same_formula(b, u):
                    b[1], b[2], b[3], b[4] = min(b[1], u[1]), min(b[2], u[2]), max(b[3], u[3]), max(b[4], u[4])
                    u[7] = -1
                    break
    for i, b in enumerate(out):
        if b is not None and b[7] != i:
            b[1:5] = out[b[7]][1:5]
    rnd = lambda b: None if b is None else [b[0]] + [round(v, 2) for v in b[1:7]] + [b[7]]  # noqa: E731
    return [rnd(b) for b in out], (None if bare_out is None else [rnd(b) for b in bare_out])


def build_toc(doc: pymupdf.Document, segments: list[dict]) -> list[dict]:
    toc = []
    try:
        outline = doc.get_toc(simple=True)
    except Exception:
        outline = []
    heads = [s for s in segments if s["kind"] in ("heading", "title")]

    if outline and len(outline) >= 2:
        for lvl, title, pg in outline:
            entry = {"title": title.strip(), "page": max(1, int(pg)), "level": int(lvl), "seg": None}
            nt = _norm_key(title)
            for h in heads:
                nh = _norm_key(h["plain"])
                # 절 이름이 논문 제목 안에 들어 있어도('Polynomial Chaos Expansion') 제목 문단으로 잇지 않는다
                if h["page"] in (pg, pg - 1, pg + 1) and nt and ((nt in nh and h["kind"] != "title") or nh in nt):
                    entry["seg"] = h["id"]
                    break
            toc.append(entry)
        # 책갈피가 절 제목이 아니라 문서 안 자리 이름이면('s1', 'l', 'n1', 'd1' …: JASA PDF) 쓰지 않고 아래처럼 제목 문단으로 만든다:
        # 제목 대부분이 세 글자 이하이거나, 제목 문단이 셋 넘게 있는데 어느 것과도 맞지 않을 때
        short = sum(1 for _lvl, title, _pg in outline if len(title.strip()) <= 3)
        if not (2 * short > len(outline) or (len(heads) > 3 and not any(e["seg"] for e in toc))):
            return toc
        toc = []
    # 문단 첫머리 절 제목('2.3.1. Methodology for … uncertainties. The …')도 넣는다: 번호의 윗자리('2.3')가 앞에 나온 절일 때만
    # (본문 목록의 '1.1. Compute …'는 넣지 않는다).
    # 번호 붙은 제목의 층은 번호 모양이 처음 나온 차례로 정한다(JASA: 'IV.' → 1, 'A.' → 2, '1.' → 3. 보통 논문: '2.' → 1, '2.3' → 2).
    # 레이아웃 모델의 층은 'A.' 아래의 '1.'을 1층으로 두기도 해 목차 들여쓰기가 거꾸로 되었다.
    # 번호 없는 뒷부분 제목('ACKNOWLEDGMENTS', 'Data availability', 'AUTHOR DECLARATIONS')은 1층이고, 대문자로만 쓴 뒷부분 제목 바로 아래의
    # 대문자만이 아닌 제목('Conflict of Interest')은 그 아래 2층이다(글자 크기로 정한 층은 마지막 절 아래 2층으로 들어갔다: JASA)
    styles: list[str] = []

    def level_of(s: dict) -> Optional[int]:
        """번호 붙은 제목의 층(번호가 없으면 None)"""
        t = s["plain"]
        m = re.match(r"^\s*(?:([IVX]+)|([A-Z])|(\d+(?:\.\d+)*))\.?\s", t)
        st = "" if not m else "roman" if m.group(1) else "upper" if m.group(2) else "arabic"
        if not st or (st != "arabic" and not re.match(r"^\s*[A-Z]+\.\s", t)):  # 글자 번호는 'A. …'·'IV. …'처럼 마침표가 있어야
            return None
        if st not in styles:
            styles.append(st)
        return styles.index(st) + 1 + (m.group(3).count(".") if st == "arabic" else 0)

    nums: set[str] = set()
    under_back = False  # 대문자로만 쓴 뒷부분 제목 바로 아래인가
    section = 1  # 지금 번호 붙은 절의 층
    for s in segments:
        if s["kind"] == "heading":
            t = s["plain"].strip()
            # 교재의 예제 제목('Example 3.1')은 그 예제가 든 절 한 층 아래, 풀이 제목('Solution')은 목차에 넣지 않는다
            # (글자 크기로 정한 층이라 절보다 바깥에 나오고 'Solution'이 여러 번 되풀이되었다)
            if re.match(r"^\s*solutions?\s*:?\s*$", t, re.I):
                continue
            if re.match(r"^\s*example\s+\d+(?:\.\d+)*\b", t, re.I):
                toc.append({"title": t[:120], "page": s["page"], "level": section + 1, "seg": s["id"]})
                continue
            level = level_of(s)
            if level is not None:
                under_back = False
                section = level
            else:
                caps = t.upper() == t and any(c.isalpha() for c in t)
                if under_back and not caps:
                    level = 2
                else:
                    back = bool(BACK_HEAD_RE.match(t) or re.match(r"^\s*author declarations?\s*$", t, re.I))
                    level = 1 if back else (s["level"] or 1)
                    under_back = back and caps
            toc.append({"title": t[:120], "page": s["page"], "level": level, "seg": s["id"]})
            m = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s", s["plain"])
            if m:
                nums.add(m.group(1))
        elif s["kind"] in ("text", "list"):
            m = RUNIN_HEAD_RE.match(s["plain"])
            if m and m.group(1).rsplit(".", 1)[0] in nums:
                nums.add(m.group(1))
                toc.append({"title": f"{m.group(1)}. {m.group(2)}"[:120], "page": s["page"], "level": level_of(s), "seg": s["id"]})
    return toc


def _unknown_symbols_message(n: int) -> str:
    return (
        f"수식 기호 약 {n}곳이 PDF 안에 문자 정보 없이 모양만 들어 있습니다. 화면(겹쳐 보기·번역 칸)에서는 원문을 잘라 낸 그림으로 "
        "보여 주지만, AI에게 보내는 글에는 □로 들어갑니다. 그 기호가 들어간 식의 뜻은 '영역 질문'으로 원문 이미지를 보여 주고 물어보세요."
    )


def analyze_pdf(
    path: str,
    progress: Optional[Callable[[int, int], None]] = None,
    cancelled: Optional[Callable[[], bool]] = None,
    engine: str = "pymupdf",
    model: Optional[str] = None,
) -> dict:
    """model: 내 모델 길에서 쓸 판(None = layout.json의 기본 판)."""
    t0 = time.time()
    if engine not in ("pymupdf", "own"):
        raise ValueError(f"모르는 레이아웃 엔진: {engine}")
    own = ({"model": model} if model else {}) if engine == "own" else None  # 내 모델 길: 글 규칙이 논문 하나 동안 이어 쓰는 ctx(+ 쓸 판)
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("암호가 걸린 PDF는 지원하지 않습니다. 암호를 해제한 PDF를 올려 주세요.")
    if not doc.is_pdf:
        raise ValueError("PDF 파일이 아닙니다.")
    n = doc.page_count
    if n == 0:
        raise ValueError("페이지가 없는 PDF입니다.")

    pages: list[PageRaw] = []
    dh = Dehyphenator()
    for pno in range(n):
        if cancelled and cancelled():
            raise AnalysisCancelled()
        pr = analyze_page_raw(doc, pno, own)
        pages.append(pr)
        for ln in pr.lines:
            dh.feed("".join(sp.text for sp in ln.spans))
        if progress:
            progress(pno + 1, n)

    result = postprocess(pages, dh, title_hint=title_hint_from(doc), own=own is not None)

    # 페이지 정보와 경고
    warnings = []
    page_info = []
    scanned_pages, garbled_pages, nolayout_pages = [], [], []
    for pr in pages:
        scanned = pr.chars < 40 and pr.image_cover > 0.45
        empty = pr.chars < 40 and not scanned
        garbled = pr.chars >= 40 and pr.bad_chars / max(pr.chars, 1) > 0.05
        if scanned:
            scanned_pages.append(pr.pno + 1)
        if garbled:
            garbled_pages.append(pr.pno + 1)
        if not pr.layout_ok:
            nolayout_pages.append(pr.pno + 1)
        page_info.append(
            {
                "w": round(pr.width, 2),
                "h": round(pr.height, 2),
                "rotation": pr.rotation,
                "chars": pr.chars,
                "scanned": scanned,
                "empty": empty,
                "garbled": garbled,
            }
        )

    segs = result["segments"]
    kinds = collections.Counter(s["kind"] for s in segs)
    formula_inline = sum(s["text"].count("<m>") for s in segs if s["translatable"])

    def pages_str(ps):
        if len(ps) > 12:
            return ", ".join(map(str, ps[:12])) + f" 외 {len(ps) - 12}쪽"
        return ", ".join(map(str, ps))

    if scanned_pages:
        ratio = len(scanned_pages) / n
        warnings.append(
            {
                "code": "scanned",
                "level": "error" if ratio > 0.5 else "warn",
                "pages": scanned_pages,
                "message": (
                    f"스캔(이미지) 페이지 {len(scanned_pages)}쪽 ({pages_str(scanned_pages)}): 글자 정보가 없어 번역·요약·텍스트 선택이 되지 않습니다. "
                    "이 페이지는 '영역 질문'(이미지로 AI에게 질문)으로만 다룰 수 있습니다. OCR은 아직 지원하지 않습니다."
                ),
            }
        )
    if garbled_pages:
        warnings.append(
            {
                "code": "garbled",
                "level": "warn",
                "pages": garbled_pages,
                "message": (
                    f"글자가 깨져 추출되는 페이지 {len(garbled_pages)}쪽 ({pages_str(garbled_pages)}): PDF 글꼴에 문자 정보가 없어 일부 문장이 잘못 번역될 수 있습니다. "
                    "해당 부분은 영역 질문을 이용하세요."
                ),
            }
        )
    if nolayout_pages:
        warnings.append(
            {
                "code": "layout_fallback",
                "level": "warn",
                "pages": nolayout_pages,
                "message": f"레이아웃 인식에 실패해 단순 방식으로 읽은 페이지: {pages_str(nolayout_pages)}. 읽기 순서가 어긋날 수 있습니다.",
            }
        )
    if kinds.get("table"):
        warnings.append(
            {
                "code": "tables",
                "level": "info",
                "message": f"표 {kinds['table']}개: 표는 원문 이미지로 보여 주고 캡션만 번역합니다. 셀 단위 번역은 지원하지 않습니다.",
            }
        )
    if kinds.get("formula") or formula_inline:
        parts = []
        if kinds.get("formula"):
            parts.append(f"수식 블록 {kinds['formula']}개는 원문 이미지로 보존")
        if formula_inline:
            parts.append(f"문장 속 수식·기호 {formula_inline}곳은 원문 기호 그대로 유지(복잡한 첨자·분수·큰 연산자는 정확히 재현되지 않을 수 있음)")
        warnings.append({"code": "formulas", "level": "info", "message": "수식: " + ", ".join(parts) + "."})
    # 문자 정보가 없는 기호(PDF 글꼴에 유니코드 대응이 없음) — 화면과 번역문에 □로 남는다
    unknown = sum(s["text"].count("□") + s["text"].count("�") for s in segs if s["translatable"])
    if unknown >= 10:
        warnings.append(
            {
                "code": "unknown_symbols",
                "level": "warn",
                "message": _unknown_symbols_message(unknown),
            }
        )
    if kinds.get("figure"):
        warnings.append(
            {
                "code": "figures",
                "level": "info",
                "message": f"그림 {kinds['figure']}개: 그림 안의 글자는 번역하지 않습니다. 그림 내용은 '영역 질문'으로 물어볼 수 있습니다.",
            }
        )
    if kinds.get("reference"):
        warnings.append(
            {
                "code": "references",
                "level": "info",
                "message": "참고문헌 목록은 번역하지 않고 원문 그대로 보여 줍니다.",
            }
        )
    if result.get("checks"):  # 내 모델 길만. info: 번역 칸 위 띠·탭 점 없이 분석 정보 탭에만
        why_ko = {"orphan": "어느 문단에도 안 든 글이 많음", "low": "모델이 자신 없는 영역이 많음", "mathy": "식처럼 보이는 글을 번역함"}
        warnings.append(
            {
                "code": "check_pages",
                "level": "info",
                "message": f"확인해 보세요: 분석이 이상할 수 있는 쪽이 있습니다({pages_str(list(result['checks']))}쪽). 이상하면 신고해 주세요.",
                "pages": list(result["checks"]),
                "detail": {str(p): ", ".join(why_ko[w] for w in ws) for p, ws in result["checks"].items()},
            }
        )
    translatable = [s for s in segs if s["translatable"]]
    if not translatable:
        warnings.append(
            {
                "code": "no_text",
                "level": "error",
                "message": "번역할 수 있는 글자를 찾지 못했습니다. 스캔본이거나 글자가 이미지로 들어간 PDF일 수 있습니다.",
            }
        )

    meta = doc.metadata or {}
    title_seg = next((s for s in segs if s["kind"] == "title"), None)
    title = (title_seg["plain"].strip() if title_seg else "") or (meta.get("title") or "").strip()
    toc = build_toc(doc, segs)
    doc.close()

    return {
        "version": ANALYSIS_VERSION,
        "layoutVersion": LAYOUT_VERSION,
        "pageCount": n,
        "pages": page_info,
        "blocks": result["blocks"],
        "segments": segs,
        "toc": toc,
        "title": title[:300],
        "warnings": warnings,
        "stats": {
            "bodySize": result["body_size"],
            "kinds": dict(kinds),
            "translatableChars": sum(len(s["plain"]) for s in translatable),
            "translatableSegments": len(translatable),
            "seconds": round(time.time() - t0, 1),
        },
        **({"layout": _own_info(model)} if own is not None else {}),  # 내 모델로 분석했을 때만
    }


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
    return int(struct.get("layoutVersion") or 0) >= LAYOUT_VERSION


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
    by_page: dict = {}
    for b in new.get("blocks", []):
        if "lay" in b:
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
    old["layoutVersion"] = LAYOUT_VERSION
    return n
