"""뽑은 글을 믿을 수 있는 쪽인지 판정한다: 글자가 없는 스캔(scan), 글꼴 정보가 깨져 엉뚱한 글자로 뽑힌 쪽(garbled),
스캔 그림 위에 옛 OCR이 넣은 숨은 글자를 쓰게 되는 쪽(ocr).
이미 뽑은 글로만 보고, 더 드는 것(숨은 글자, 레이아웃 모델)은 다른 조건이 맞은 쪽에서만 한다: 정상 논문이 느려지지 않게."""

from __future__ import annotations

import logging
import re
from typing import Optional

import pymupdf

log = logging.getLogger("paperlens.pdf")

_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ɏḀ-ỿ]{2,}")
# 라틴 글자를 쓰는 언어마다의 기능어. 제대로 뽑힌 글이면 어느 쪽에나 있다. 언어마다 따로 센다: 합쳐 세면 깨진 글의 짧은 낱말이 여러 언어에 조금씩 맞는다
_COMMON = [frozenset(s.split()) for s in (
    "the of and to in is are for that with as on by be this we from which can at it an or was were has have not",
    "der die das und ist von den mit zu auf für eine ein im des dem sich nicht werden",
    "le la les des et est une un du dans que pour par sur au aux avec sont en",
    "el los las la de del en es por para con una un se como que y",
    "il la le di che per non della del dei nel in sono gli alla con una un è",
    "o os as um uma de do da dos das em no na para por com que são é ao não como mais",  # 포르투갈
    "de het een van voor met en in is zijn worden wordt niet die dat door op te",  # 네덜란드
    "och att som för till med ett en av den det inte har från vid på og til ikke er",  # 스웨덴·덴마크·노르웨이
    "ja että on ovat sekä tai ei kun joka se",  # 핀란드
    "na do się nie jest oraz przez dla jako od które która przy za ze że po",  # 폴란드
    "na se je pro že jsou která pomocí jako při do byla od nebo",  # 체코·슬로바키아
    "és egy az hogy nem ez meg pedig ezt",  # 헝가리
    "și în de cu la este sunt pentru care din mai sau pe",  # 루마니아
    "ve bir bu için ile olarak daha olan da de",  # 터키
    "dan yang untuk dengan dari pada dalam ini adalah di ke",  # 인도네시아·말레이
    "và của là các được trong cho một với để này có",  # 베트남
)]
TEXT_KINDS = ("text", "list", "abstract", "reference")


def _text_in_picture(page: pymupdf.Page) -> bool:
    """레이아웃 모델이 보기에 쪽 그림 안에 읽을 글이 있는가(글자로도 뽑힌 글은 뺀다). 스캔 쪽과 그림·바탕 그림이 쪽을 덮은 쪽은 글자 수와
    이미지 크기가 같아 이것으로 가른다. 모델이 없으면 스캔으로 본다. 큰 그림 376개를 쪽 가득 넣어 재니 셋만 글이 있다고 했다.
    shortcut: 내 모델 길에서는 같은 쪽에 모델을 두 번 부른다(스캔 한 쪽에 0.3초). 긴 스캔본이 느리면 page_blocks가 찾은 상자를 넘겨받는다."""
    from . import layout_model

    try:
        found = layout_model.detect(page)
    except Exception as exc:  # 모델 파일이 없는 설치본
        log.warning("scan check without layout model: %s", exc)
        return True
    at = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in page.get_text("words")]
    return any(b[4] in TEXT_KINDS and not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for x, y in at) for b in found)


def page_fault(page: pymupdf.Page, text: str, chars: int, cover: float, vectors: int) -> Optional[str]:
    """text: 글꼴별 고침(font_maps)까지 거친 쪽의 글, chars: 그 글자 수, cover: 이미지 넓이의 합이 덮는 비율(최대 1), vectors: 벡터 조각 수(비우기 전).
    → scan / ocr / garbled / picture(글자가 거의 없지만 그림뿐인 듯) / words(기능어만 적음: 표·코드·이름 목록도 이렇다) / None. 뒤의 둘은 ask가 따로 센다."""
    if chars < 40:
        if cover > 0.45 or vectors > 500:  # (벡터 조각: 글자를 선 그림으로 바꿔 넣은 PDF)
            return "scan" if _text_in_picture(page) else "picture"
        return None
    if cover > 0.8:
        trace = page.get_texttrace()  # 비싸서 그림이 쪽을 덮은 쪽에서만 한 번
        hidden = sum(len(t["chars"]) for t in trace if t.get("type") == 3)  # 3: 안 보이게 그린 글자
        # 스캔 그림 위의 옛 OCR 글자는 수식·참고문헌 번호가 틀린다. 보이는 내려받기 도장이 섞여도 걸리게 절반으로 본다
        if hidden > 0.5 * sum(len(t["chars"]) for t in trace):
            return "ocr"
        if chars < 200 and not hidden and _text_in_picture(page):
            return "scan"  # 쪽 번호·도장만 글자로 있는 스캔
    body = [c for c in text if not c.isspace()]
    if sum(c in "\ufffd□" or c < " " or 0xE000 <= ord(c) <= 0xF8FF for c in body) >= 0.25 * len(body):
        return "garbled"
    words = _WORD_RE.findall(text)
    if len(words) < 50 or sum("\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff" or "가" <= c <= "힣" for c in body) >= 0.05 * len(body):
        return None
    low = [w.lower() for w in words]
    hits = max(([w for w in low if w in lang] for lang in _COMMON), key=len)
    # (글자가 밀린 글에서는 'et al.'이 'la hs'가 되어 한 낱말만 잔뜩 맞는다. 정상 논문 70편의 200낱말 넘는 쪽에는 한 언어의 기능어가 6종 이상)
    return "words" if len(hits) < 0.02 * len(words) or (len(words) >= 200 and len(set(hits)) < 4) else None


def ask(pages: list) -> bool:
    """먼저 물을 만큼 불량인가(아니면 분석 정보 탭의 단추만). pages: PageRaw들.
    글꼴이 깨진 PDF는 거의 모든 쪽이 words로 걸리므로, 글이 있는 쪽의 절반을 넘을 때만 센다. 글자가 하나도 없는 문서는 모델이 글을 못 봤어도
    묻는다(손글씨·그림으로 내보낸 발표 자료: 잃을 번역이 없다)."""
    n = {k: sum(p.fault == k for p in pages) for k in ("scan", "ocr", "garbled", "words")}
    bad = n["scan"] + n["ocr"] + n["garbled"] + (n["words"] if n["words"] > 0.5 * sum(p.chars >= 40 for p in pages) else 0)
    return bad >= 5 or bad >= 0.2 * len(pages) or not any(p.chars for p in pages)
