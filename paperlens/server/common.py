"""여러 주소가 함께 쓰는 작은 도우미: 출력 언어, 번호 목록 다듬기, 답 스트림 조각, 맥의 https 인증서."""

from __future__ import annotations

import json
import sys
from typing import Optional

from .. import config, langs


def out_lang(lang: Optional[str] = None) -> str:
    """요청의 ?lang=(언어 목록에 있을 때), 없으면 설정의 출력 언어(langs.output_lang)"""
    return lang if lang in config.LANGS else langs.output_lang(config.load_settings())


def lang_settings(lang: Optional[str] = None) -> dict:
    """AI 작업에 넘길 설정: 이번 작업의 출력 언어를 _lang에 고정한다(작업 도중 설정을 바꿔도 시작한 언어로 저장)"""
    s = config.load_settings()
    return dict(s, _lang=lang if lang in config.LANGS else langs.output_lang(s))


def _https_context():
    """맥의 python.org 파이썬은 맥의 인증서 목록을 쓰지 않아('Install Certificates'를 따로 실행해야 함) https 내려받기가
    CERTIFICATE_VERIFY_FAILED로 실패한다. 맥에서는 truststore로 맥 키체인의 인증서를 쓴다. 윈도우는 그대로."""
    if sys.platform != "darwin":
        return None
    try:
        import ssl

        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return None


def _id_list(v) -> list[str]:
    return list(dict.fromkeys(x for x in v if isinstance(x, str))) if isinstance(v, list) else []


def _sse(obj: dict) -> bytes:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8")
