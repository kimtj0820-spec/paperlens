"""새 버전 확인: GitHub의 최신 릴리스를 읽어 지금 버전과 견준다. 파일을 받거나 실행하지 않고 주소만 알려 준다."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.request
from typing import Optional

log = logging.getLogger("paperlens.updates")

API = "https://api.github.com/repos/kimtj0820-spec/paperlens/releases/latest"
RELEASES = "https://github.com/kimtj0820-spec/paperlens/releases/"  # 화면에 넘기는 주소는 이 아래만
SETUP_NAME = "PaperLens-Setup.exe"
MAX_BYTES = 1_000_000
DAY, HOUR, MINUTE = 86400, 3600, 60  # 읽은 답, 실패, '지금 확인'을 다시 눌렀을 때 기억하는 시간

_lock = threading.Lock()
_last: tuple[float, Optional[dict]] | None = None  # (확인한 때, 결과. 실패면 None)


def fetch_latest(context=None) -> object:
    """네트워크를 만지는 곳은 여기 하나다(시험이 바꿔 끼운다). User-Agent는 이름만: 버전·기기 정보를 보내지 않는다"""
    req = urllib.request.Request(API, headers={"User-Agent": "PaperLens", "Accept": "application/vnd.github+json"})
    # shortcut: 5초는 연결·읽기 한 번마다의 제한이다. 전체 시간 제한이 필요해지면 따로 잰다
    with urllib.request.urlopen(req, timeout=5, context=context) as r:
        body = r.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    return json.loads(body)


def _numbers(version: str) -> Optional[tuple[int, ...]]:
    m = re.fullmatch(r"v?([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})", version)
    return tuple(map(int, m.groups())) if m else None


def _ours(url: object) -> bool:
    return isinstance(url, str) and url.startswith(RELEASES)


def _parse(release: object) -> dict:
    """GitHub의 답에서 쓸 것만. 정식 판(숫자.숫자.숫자)이 아니면 ValueError"""
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        raise ValueError("not a release")
    tag = release.get("tag_name")
    numbers = _numbers(tag) if isinstance(tag, str) else None
    if numbers is None:
        raise ValueError(f"not a version tag: {str(tag)[:40]!r}")
    page = release.get("html_url")
    assets = release.get("assets")
    setup = next((a.get("browser_download_url") for a in assets if isinstance(a, dict) and a.get("name") == SETUP_NAME), None) if isinstance(assets, list) else None
    return {
        "numbers": numbers,
        "latest": tag.removeprefix("v"),
        "page": page if _ours(page) else RELEASES + "latest",
        "setup": setup if _ours(setup) else None,
    }


def latest_release(refresh: bool = False, context=None) -> Optional[dict]:
    """최신 릴리스(실패면 None). 기억해 둔 답이 있으면 쓴다. 잠금을 쥔 채 읽어 동시에 온 요청도 한 번만 조회한다"""
    global _last
    with _lock:
        if _last:
            at, found = _last
            if time.monotonic() - at < (MINUTE if refresh else DAY if found else HOUR):
                return found
        try:
            found = _parse(fetch_latest(context))
        except Exception as e:  # 인터넷 없음, 한도 초과, 이상한 답: 조용히 넘어간다
            log.info("update check failed: %s", e)
            found = None
        _last = (time.monotonic(), found)
        return found


def view(found: Optional[dict], enabled: bool, current: str, installed: bool) -> dict:
    """GET /api/update의 답"""
    newer = bool(found) and found["numbers"] > (_numbers(current) or ())
    setup = found["setup"] if newer and installed else None
    return {
        "enabled": enabled,
        "current": current,
        "latest": found["latest"] if found else None,
        "newer": newer,
        "url": (setup or found["page"]) if newer else None,
        "notes": found["page"] if newer else None,
        "kind": "setup" if setup else "page",
    }
