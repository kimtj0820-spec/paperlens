"""글의 종류를 알아보는 정규식(캡션·머리글·출판 정보·식 번호·목록 …)과 영역 종류 묶음."""

from __future__ import annotations

import re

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
_EQNUM_ONLY_RE = re.compile(r"^\(\s*(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,3})*[a-z]?\s*\)$")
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


EQNUM_LINE_RE = re.compile(r"\(\s*[A-Z]?\d{1,3}[a-z]?\s*\)$")


CREDIT_ROLE_RE = re.compile(r"\b(?:Writing|Conceptuali[sz]ation|Methodology|Software|Validation|Formal analysis|Investigation|Resources|Data curation|Visuali[sz]ation|Supervision|Project administration|Funding acquisition)\b")
CREDIT_RE = re.compile(r"^[A-Z][\w.\-’' ]{1,40}: (?:Writing|Conceptuali[sz]ation|Methodology|Software|Validation|Formal analysis|Investigation|Resources|Data curation|Visuali[sz]ation|Supervision|Project administration|Funding acquisition)\b")
LIST_ITEM_LINE_RE = re.compile(r"^\s*(\(?\d{1,2}[.)]|\((?:[a-z]|[ivx]{1,4})\)|[A-Z][a-z]+ \d+:)\s")
STEP_LABEL_RE = re.compile(r"^\s*(Step|Stage|Phase|Part|Case)\s+\d+\s*:.*:\s*$")
# 기호 정의 줄: 짧은 기호, '=', 소문자 낱말 설명('N = number of possible realizations')
DEF_LINE_RE = re.compile(r"^\s*[^\s=]{1,6}\s*=\s+[a-z]{2,}|^\s*[A-Za-z][\w/]{0,9}\s+[-–—]\s+[A-Za-z]{2,}")  # (약어 목록 'FE - finite element'도)
