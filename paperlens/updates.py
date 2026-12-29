"""새 버전 확인: GitHub의 최신 릴리스를 읽어 지금 버전과 견준다.

설치판에서 사용자가 '업데이트'를 눌렀을 때만 설치 파일을 받아(크기·SHA-256 확인) 묻지 않고 실행한다. 설치 파일이 앱을 끄고 다시 켠다.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from . import __version__, config
from .i18n import msg

log = logging.getLogger("paperlens.updates")

API = "https://api.github.com/repos/kimtj0820-spec/paperlens/releases/latest"
RELEASES = "https://github.com/kimtj0820-spec/paperlens/releases/"  # 화면에 넘기는 주소는 이 아래만
SETUP_NAME = "PaperLens-Setup.exe"
MAX_BYTES = 1_000_000
DAY, HOUR, MINUTE = 86400, 3600, 60  # 읽은 답, 실패, '지금 확인'을 다시 눌렀을 때 기억하는 시간

DOWNLOAD_HOSTS = ("github.com", "release-assets.githubusercontent.com")  # 설치 파일을 받을 때 넘어가도 되는 곳
MAX_SETUP = 500_000_000  # 설치 파일 크기의 상한(0.2.4는 167MB)
ROOM = 600_000_000  # 받은 파일 말고 더 있어야 하는 빈 자리: 새 판(약 370MB)을 까는 동안 옛 판도 남아 있다
DIR = config.DATA_DIR / "update"
SWEEP_LIMIT = 60  # 설치 파일이 아직 끝나는 중이면 지워지지 않아, 이만큼(초) 다시 해 본다

_lock = threading.Lock()
_last: tuple[float, Optional[dict]] | None = None  # (확인한 때, 결과. 실패면 None)

_state_lock = threading.Lock()
_files = threading.Lock()  # update 폴더를 만지는 동안 쥔다(켤 때의 정리와 새로 받기가 겹치지 않게)
_install: dict = {"state": "idle", "done": 0, "total": 0, "error": None}  # error는 i18n의 키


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


def _install_info(asset: Optional[dict], tag: str) -> Optional[dict]:
    """앱이 받아 실행해도 되는 설치 파일이면 주소·sha256·크기. 하나라도 이상하면 None(버튼 없이 링크만)"""
    if not asset:
        return None
    url, digest, size = asset.get("browser_download_url"), asset.get("digest"), asset.get("size")
    if url != f"{RELEASES}download/{tag}/{SETUP_NAME}":
        return None
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        return None
    if type(size) is not int or not 0 < size <= MAX_SETUP:
        return None
    return {"url": url, "sha256": digest[7:].lower(), "size": size}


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
    asset = next((a for a in assets if isinstance(a, dict) and a.get("name") == SETUP_NAME), None) if isinstance(assets, list) else None
    setup = asset.get("browser_download_url") if asset else None
    return {
        "numbers": numbers,
        "latest": tag.removeprefix("v"),
        "page": page if _ours(page) else RELEASES + "latest",
        "setup": setup if _ours(setup) else None,
        "install": _install_info(asset, tag),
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


def _newer(found: Optional[dict], current: str) -> bool:
    return bool(found) and found["numbers"] > (_numbers(current) or ())


def installable(found: Optional[dict], current: str) -> bool:
    return _newer(found, current) and bool(found["install"])


def view(found: Optional[dict], enabled: bool, current: str, installed: bool, desktop: bool = False) -> dict:
    """GET /api/update의 답. desktop: 설치판의 desktop.py로 켜졌는지(그래야 설치 파일이 끄고 다시 켤 수 있다)"""
    newer = _newer(found, current)
    setup = found["setup"] if newer and installed else None
    return {
        "enabled": enabled,
        "current": current,
        "latest": found["latest"] if found else None,
        "newer": newer,
        "url": (setup or found["page"]) if newer else None,
        "notes": found["page"] if newer else None,
        "kind": "setup" if setup else "page",
        "canInstall": desktop and installable(found, current),
    }


# ---------------------------------------------------------------------------
# 받아서 설치하기(설치판). 시작점은 POST /api/update/install 하나다
# ---------------------------------------------------------------------------


class _Stop(Exception):
    """설치를 멈추는 까닭(i18n의 키)"""


class _GitHubOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        to = urllib.parse.urlsplit(newurl)
        if to.scheme != "https" or to.netloc not in DOWNLOAD_HOSTS:
            raise ValueError(f"redirect refused: {to.scheme}://{to.netloc}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_download(url: str, context=None):
    """설치 파일을 받는 연결(시험이 바꿔 끼운다). 주소는 _install_info가 확인한 것이다"""
    opener = urllib.request.build_opener(_GitHubOnly, urllib.request.HTTPSHandler(context=context))
    # shortcut: 30초는 읽기 한 번마다의 제한이다. 아주 느린 연결을 끊거나 취소하게 하려면 따로 만든다
    return opener.open(urllib.request.Request(url, headers={"User-Agent": "PaperLens"}), timeout=30)


def install_view() -> dict:
    """GET·POST /api/update/install의 답"""
    now = dict(_install)
    return {**now, "error": msg(now["error"]) if now["error"] else None}


def installing() -> bool:
    return _install["state"] in ("downloading", "installing")


def start_install(found: dict, busy: Callable[[], bool], context=None) -> dict:
    """받기를 딴 스레드에서 시작한다. 이미 하는 중이면 그대로 둔다"""
    with _state_lock:
        if not installing():
            _install.update(state="downloading", done=0, total=found["install"]["size"], error=None)
            threading.Thread(target=_run, args=(found, busy, context), daemon=True).start()
    return install_view()


def _run(found: dict, busy: Callable[[], bool], context) -> None:
    with _files:
        try:
            exe = _download(found, context)
            if busy():  # 받는 사이에 번역 같은 작업이 시작됨
                raise _Stop("update.busy")
            _install["state"] = "installing"
            code = _launch(exe).wait()
            # 잘 되면 설치 파일이 이 앱을 끄므로 여기까지 오지 않는다(7 = 작업 중이거나 끄지 못함)
            log.error("setup ended without closing the app: exit code %s", code)
            raise _Stop("update.busy" if busy() else "update.failed")
        except _Stop as e:
            error = str(e)
        except Exception:
            log.exception("update failed")
            error = "update.failed"
        _install.update(state="error", error=error)
        _sweep()


def _download(found: dict, context) -> Path:
    want = found["install"]
    DIR.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(DIR).free < want["size"] + ROOM:
        raise _Stop("update.space")
    exe = DIR / f"PaperLens-{found['latest']}.exe"
    part = exe.with_name(exe.name + ".part")
    sha, done = hashlib.sha256(), 0
    try:
        with open_download(want["url"], context) as r, open(part, "wb") as f:
            while done <= want["size"] and (chunk := r.read(1 << 18)):
                f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                _install["done"] = min(done, want["size"])
    except (OSError, ValueError, http.client.HTTPException) as e:
        log.warning("download failed: %s", e)
        raise _Stop("update.download")
    if done != want["size"] or sha.hexdigest() != want["sha256"]:
        log.error("download does not match: %d of %d bytes, sha256 %s", done, want["size"], sha.hexdigest())
        raise _Stop("update.mismatch")
    os.replace(part, exe)
    return exe


def _launch(exe: Path) -> subprocess.Popen:
    # /SILENT: 묻지 않고 진행 창만 보인다. 거기서 취소하면 설치 파일이 옛 판으로 되돌리고 앱을 다시 켠다
    args = [str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH=1", f"/LOG={DIR / 'setup.log'}"]
    try:
        return subprocess.Popen(args, cwd=DIR)  # 윈도우에서는 앱이 끝나도 자식이 살아 있다
    except OSError as e:  # 백신이나 스마트 앱 컨트롤이 막음
        log.error("setup could not start: %s", e)
        raise _Stop("update.launch")


def _leftovers() -> list[tuple[Path, Optional[tuple[int, ...]]]]:
    """우리가 받은 파일과 그 버전(받다 만 것은 None)"""
    found = ((f, re.fullmatch(r"PaperLens-([0-9.]+)\.exe(\.part)?", f.name)) for f in DIR.glob("PaperLens-*"))
    return [(f, None if m[2] else _numbers(m[1])) for f, m in found if m]


def _sweep() -> None:
    end = time.monotonic() + SWEEP_LIMIT
    while files := _leftovers():
        for f, _ in files:
            try:
                f.unlink(missing_ok=True)
            except OSError as e:
                if time.monotonic() > end:
                    log.warning("could not delete %s: %s", f, e)
                    return
        time.sleep(0.2)


def clean_up() -> None:
    """켤 때 한 번: 받은 설치 파일을 지운다. 지금보다 새 판의 것이 남아 있으면 지난번 설치가 안 끝난 것이다"""
    files = _leftovers()
    if any(v and v > (_numbers(__version__) or ()) for _, v in files):
        _install.update(state="error", error="update.unfinished")
    if files:

        def work():
            with _files:
                _sweep()

        threading.Thread(target=work, daemon=True).start()
