"""PaperLens 주소를 연다(open_url). 윈도우 설치판은 자기 창(window.py, 새 프로세스)으로 연다.

zip판과 맥, 또는 자기 창을 못 띄운 설치판은 크롬·엣지에 '앱 설치'한 창으로 열고, 그것도 없으면 기본 브라우저 탭으로 연다(open_in_browser).

크롬은 앱을 설치하면 시작 메뉴에 'PaperLens' 바로 가기를 만든다:
    chrome_proxy.exe --profile-directory=Default --app-id=<앱 번호>
여기에 --app-launch-url-for-shortcuts-menu-item=<주소>를 붙여 실행하면 그 앱 창에서 주소가 열린다
(크롬이 작업 표시줄 점프 목록에 쓰는 방식).
다른 사용자 데이터 폴더(--user-data-dir)에 설치된 앱은 쓰지 않는다. 자동화 도구가 띄운 크롬 같은 것이라
평소 크롬과 로그인·설정이 다르고, 그 크롬이 닫히면 창도 함께 닫힌다.

화면(브라우저)이 없을 때 알리는 메시지 상자(message)도 여기 있다. open_pdf.pyw도 쓰므로 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import webbrowser
from pathlib import Path

APP_NAME = "PaperLens"
INSTALLED = (Path(__file__).resolve().parents[1] / "installed").exists()  # paths.INSTALLED와 같다(이 파일은 패키지로도 open_pdf.pyw에서 이름만으로도 불려 와, paths를 한 가지 방법으로 못 부른다)
BROWSERS = {"chrome_proxy.exe", "chrome.exe", "msedge_proxy.exe", "msedge.exe"}


def message(text: str, error: bool = True, ask: bool = False) -> bool:
    """메시지 상자(윈도우). ask면 예/아니요를 묻고 '예'인지 돌려준다"""
    if sys.platform != "win32":
        print(text, file=sys.stderr)
        return False
    import ctypes

    MB_YESNO, MB_ICONERROR, MB_ICONQUESTION, MB_ICONINFORMATION, MB_SETFOREGROUND, MB_TOPMOST = 0x4, 0x10, 0x20, 0x40, 0x10000, 0x40000
    kind = MB_YESNO | MB_ICONQUESTION if ask else MB_ICONERROR if error else MB_ICONINFORMATION
    return ctypes.windll.user32.MessageBoxW(None, text, "PaperLens", kind | MB_SETFOREGROUND | MB_TOPMOST) == 6  # IDYES


def read_shortcut(path: Path) -> tuple[str, str] | None:
    """바로 가기(.lnk)의 (대상 프로그램, 인수). 윈도우 바로 가기 형식(MS-SHLLINK)에서 필요한 부분만 읽는다."""
    b = path.read_bytes()
    if len(b) < 0x4C or struct.unpack_from("<I", b, 0)[0] != 0x4C:
        return None
    flags = struct.unpack_from("<I", b, 0x14)[0]
    unicode = bool(flags & 0x80)
    ansi = "mbcs" if sys.platform == "win32" else "latin-1"
    pos = 0x4C
    if flags & 0x01:  # 대상의 셸 ID 목록: 건너뛴다
        pos += 2 + struct.unpack_from("<H", b, pos)[0]
    target = ""
    if flags & 0x02:  # 대상 경로(LinkInfo): 로컬 경로 + 뒷부분
        size, head, info_flags, _vol, base, _net, suffix = struct.unpack_from("<7I", b, pos)

        def ansi_at(off: int) -> str:
            return b[pos + off : b.index(b"\0", pos + off)].decode(ansi)

        def wide_at(off: int) -> str:
            end = pos + off
            while b[end : end + 2] != b"\0\0":
                end += 2
            return b[pos + off : end].decode("utf-16-le")

        if info_flags & 0x01:
            if head >= 0x24 and struct.unpack_from("<I", b, pos + 28)[0]:
                base_w, suffix_w = struct.unpack_from("<2I", b, pos + 28)
                target = wide_at(base_w) + wide_at(suffix_w)
            else:
                target = ansi_at(base) + ansi_at(suffix)
        pos += size
    args = ""
    for bit in (0x04, 0x08, 0x10, 0x20):  # 설명, 상대 경로, 작업 폴더, 인수 순서로 들어 있다
        if not flags & bit:
            continue
        n = struct.unpack_from("<H", b, pos)[0] * (2 if unicode else 1)
        s = b[pos + 2 : pos + 2 + n].decode("utf-16-le" if unicode else ansi)
        pos += 2 + n
        if bit == 0x20:
            args = s
    return (target, args) if target else None


def find_app() -> tuple[str, str] | None:
    """평소 크롬·엣지에 설치한 PaperLens 앱을 여는 (실행 파일, 인수). 없으면 None"""
    if sys.platform != "win32":
        return None
    start_menu = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    if not start_menu.is_dir():
        return None
    found = []
    for p in start_menu.rglob(APP_NAME + "*.lnk"):
        try:
            r = read_shortcut(p)
        except Exception:  # 읽을 수 없는 바로 가기는 건너뛴다
            continue
        if r and Path(r[0]).name.lower() in BROWSERS and "--app-id=" in r[1] and "--user-data-dir" not in r[1] and Path(r[0]).exists():
            found.append((p.stat().st_mtime, r))
    return max(found)[1] if found else None  # 여럿이면 가장 최근에 만든 것


def open_url(url: str, browser_fallback: bool = True) -> bool:
    """url을 PaperLens 창에서 연다. 설치판의 창은 WebView2가 없으면 스스로 open_in_browser로 넘긴다"""
    if INSTALLED and sys.platform == "win32":
        try:
            # 작업 폴더를 사용자 폴더로: 창이 설치 폴더를 붙잡아 업데이트·제거를 막지 않게
            subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), "-m", "paperlens.window", url], cwd=Path.home(), close_fds=True)
            return True
        except OSError:
            pass
    return open_in_browser(url, browser_fallback)


def open_in_browser(url: str, browser_fallback: bool = True) -> bool:
    """설치한 PaperLens 앱 창에서 url을 연다. 앱이 없거나 실행하지 못하면 기본 브라우저 탭으로 연다(browser_fallback=False면 False).
    둘 다 실행하지 못했으면 False."""
    try:
        app = find_app() if '"' not in url else None
    except Exception:
        app = None
    if app:
        exe, args = app
        try:
            # 바로 가기의 인수는 따옴표까지 그대로 이어 붙인다(프로필 폴더 이름에 빈칸이 있을 수 있다)
            subprocess.Popen(f'"{exe}" {args} --app-launch-url-for-shortcuts-menu-item="{url}"', close_fds=True)
            return True
        except OSError:
            pass
    if not browser_fallback:
        return False
    try:
        return webbrowser.open(url)
    except Exception:
        return False
