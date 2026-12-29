"""설치판의 시작 파일(윈도우): 검은 창 없이 서버를 켜고 트레이 아이콘을 둔다.

실행: pythonw.exe -m paperlens.desktop [--no-browser] [--quit] [--unregister]
- 이미 켜져 있으면 창만 열고 끝난다. 서버는 뮤텍스로 하나만 뜬다.
- --quit: 켜진 설치판을 끄고 프로세스가 끝날 때까지 기다린다(설치 파일이 업데이트·제거 전에 부른다).
  종료 코드 0 = 꺼짐·안 켜져 있음·켜진 것이 설치판이 아님(그것은 끄지 않는다), 2 = 작업 중이라 안 끔, 1 = 실패.
- --unregister: 탐색기의 PDF 연결이 이 설치판의 것일 때만 지운다(제거할 때 부른다).

pystray·Pillow는 설치판에만 들어 있어(requirements.txt에 없다) 쓸 때 불러온다.
"""

from __future__ import annotations

import argparse
import ctypes
import io
import json
import logging
import os
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

from . import app_window, paths
from .__main__ import _is_paperlens, _port_in_use, setup_logging, wait_ready

LOG_PATH = paths.DATA_DIR / "paperlens.log"
QUIT_LIMIT = 10  # 끄기를 누른 뒤 이만큼(초) 지나도 정리가 안 끝나면 그냥 끝낸다(분석 스레드·열린 연결이 붙잡을 수 있다)
CLOSE_LIMIT = 5  # 열린 창이 스스로 닫히기를 기다리는 시간(초)
MINE = (0, 0x80)  # WaitForSingleObject의 답: 내 것이 됨, 앞 주인이 놓지 않고 끝남
ALREADY_EXISTS = 183


def _kernel32():
    from ctypes import wintypes as w

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, result, args in (
        ("CreateMutexW", w.HANDLE, (w.LPVOID, w.BOOL, w.LPCWSTR)),
        ("OpenMutexW", w.HANDLE, (w.DWORD, w.BOOL, w.LPCWSTR)),
        ("CreateEventW", w.HANDLE, (w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)),
        ("OpenEventW", w.HANDLE, (w.DWORD, w.BOOL, w.LPCWSTR)),
        ("SetEvent", w.BOOL, (w.HANDLE,)),
        ("OpenProcess", w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)),
        ("WaitForSingleObject", w.DWORD, (w.HANDLE, w.DWORD)),
        ("CloseHandle", w.BOOL, (w.HANDLE,)),
    ):
        fn = getattr(k, name)
        fn.restype, fn.argtypes = result, args
    return k


def _mutex_name(port: int) -> str:
    return f"Local\\PaperLens.Desktop.{port}"


def window_names(port: int) -> tuple[str, str]:
    """창(window.py)이 있다는 표시(뮤텍스)와 '닫아라' 신호(이벤트)의 이름"""
    return f"Local\\PaperLens.Window.{port}", f"Local\\PaperLens.Window.{port}.close"


def close_windows(port: int) -> bool:
    """열린 PaperLens 창을 모두 닫고 프로세스가 끝나기를 기다린다. 창은 설치 폴더의 파일을 쓰고 있어, 남으면 업데이트·제거가 막힌다"""
    k = _kernel32()
    SYNCHRONIZE, EVENT_MODIFY_STATE = 0x100000, 0x2
    alive, close = window_names(port)
    end = time.monotonic() + CLOSE_LIMIT
    while held := k.OpenMutexW(SYNCHRONIZE, False, alive):
        k.CloseHandle(held)
        if event := k.OpenEventW(EVENT_MODIFY_STATE, False, close):
            k.SetEvent(event)
            k.CloseHandle(event)
        if time.monotonic() > end:
            return False
        time.sleep(0.1)
    return True


class _ToLog(io.TextIOBase):
    """pythonw에는 stdout·stderr가 없다(None). print와 오류 글을 로그 파일로 보낸다"""

    def write(self, s: str) -> int:
        if s.strip():
            logging.getLogger("paperlens.out").info(s.rstrip())
        return len(s)


class Desktop:
    """트레이 아이콘과 끄기. 서버는 state.desktop으로 이것을 부른다"""

    def __init__(self, url: str):
        import pystray
        from PIL import Image

        from . import config
        from .i18n import msg

        self.url = url
        self.server = None  # 서버를 만들면 채운다
        self.clicked = 0.0
        item = pystray.MenuItem
        self.icon = pystray.Icon(
            "PaperLens",
            Image.open(config.APP_DIR / "paperlens.ico"),
            "PaperLens",
            pystray.Menu(
                item(lambda _: msg("tray.open"), self.open, default=True),
                item(lambda _: msg("tray.data"), lambda: os.startfile(config.DATA_DIR)),
                pystray.Menu.SEPARATOR,
                item(lambda _: msg("tray.quit"), self.ask_quit),
            ),
        )
        self.thread = threading.Thread(target=self.icon.run, daemon=True)
        self.thread.start()

    def open(self) -> None:
        if time.monotonic() - self.clicked < 1:  # pystray는 두 번 클릭을 클릭 두 번으로 알린다
            return
        self.clicked = time.monotonic()
        threading.Thread(target=_open_window, args=(self.url,), daemon=True).start()

    def refresh(self) -> None:
        self.icon.update_menu()

    def ask_quit(self) -> None:
        if self.server:
            from .i18n import msg
            from .server import state

            if state.jobs.busy() and not app_window.message(msg("tray.quit_ask"), ask=True):
                return
        self.quit()

    def quit(self) -> None:
        self.icon.stop()
        if not self.server:  # 아직 서버를 준비하는 중: 연 자료가 없다
            os._exit(0)
        # 창부터 닫는다: 닫히면서 보내는 저장(노트)을 서버가 받아야 한다. 그래서 서버 스레드를 붙잡지 않고 딴 스레드에서 기다린다
        threading.Thread(target=self._finish, daemon=True).start()
        t = threading.Timer(QUIT_LIMIT, os._exit, (0,))
        t.daemon = True
        t.start()

    def _finish(self) -> None:
        from . import config

        try:
            close_windows(config.PORT)
        finally:
            self.server.should_exit = True


def _open_window(url: str) -> None:
    from .i18n import msg

    if not (_is_paperlens(url) or wait_ready(url)):
        app_window.message(msg("desktop.slow", log=LOG_PATH))
    elif not app_window.open_url(url):
        app_window.message(msg("desktop.no_browser", url=url))


def run(browser: bool) -> int:
    from . import config
    from .i18n import msg

    if not config.INSTALLED:  # --quit이 zip판·개발판을 끄는 일이 없게, 이 길로는 설치판만 켠다
        raise RuntimeError("paperlens.desktop은 설치판에서만 씁니다. start.bat으로 켜 주세요.")
    url = f"http://{config.HOST}:{config.PORT}"
    k, name = _kernel32(), _mutex_name(config.PORT)
    opening = None
    if browser:
        # 켜지는 동안 바로 가기를 여러 번 눌러도 창은 하나만 연다
        opening = k.CreateMutexW(None, False, name + ".open")
        if ctypes.get_last_error() == ALREADY_EXISTS:
            return 0
    mutex = k.CreateMutexW(None, False, name)  # 놓지 않는다: 이 프로세스가 끝날 때까지 '켜져 있음'의 표시다
    for _ in range(1200):  # 최대 10분: 먼저 켠 것이 준비되면 창만 열고, 끝나는 중이었으면 이어받아 켠다
        if k.WaitForSingleObject(mutex, 500) in MINE:
            break
        if _is_paperlens(url):
            if browser:
                _open_window(url)
            return 0
    else:
        app_window.message(msg("desktop.slow", log=LOG_PATH))
        return 1

    if _port_in_use(config.HOST, config.PORT):
        if not _is_paperlens(url):
            app_window.message(msg("desktop.port_busy", port=config.PORT))
            return 1
        if browser:  # zip판이 켜져 있다
            _open_window(url)
        return 0

    from logging.handlers import RotatingFileHandler

    config.ensure_dirs()
    logging.raiseExceptions = False  # 로그를 쓰다 난 오류를 stderr(=로그)에 또 적으며 맴돌지 않게
    setup_logging(handlers=[RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=1, encoding="utf-8")])
    sys.stdout = sys.stderr = _ToLog()
    os.chdir(Path.home())  # 여기서 띄운 브라우저가 설치 폴더를 붙잡아 업데이트·제거를 막지 않게

    desktop = Desktop(url)
    try:
        import uvicorn

        from . import updates
        from .server import app, state

        updates.clean_up()

        # log_config=None: uvicorn의 기본 설정은 stdout이 화면(tty)이라고 본다. 기록은 위의 로그 파일로 간다
        desktop.server = uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT, log_level="warning", access_log=False, log_config=None, timeout_graceful_shutdown=3))
        state.desktop = desktop
        if browser:

            def opener():
                _open_window(url)
                k.CloseHandle(opening)

            threading.Thread(target=opener, daemon=True).start()
        desktop.server.run()
    finally:
        desktop.icon.stop()
        desktop.thread.join(2)  # 아이콘이 지워질 때까지
    return 0


def quit_running() -> int:
    from . import config

    url = f"http://{config.HOST}:{config.PORT}"
    k = _kernel32()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    SYNCHRONIZE = 0x100000
    end = time.monotonic() + 60
    while time.monotonic() < end:
        held = k.OpenMutexW(SYNCHRONIZE, False, _mutex_name(config.PORT))
        if not held:  # 켜진 설치판이 없다. 창만 남아 있을 수 있다
            return 0 if close_windows(config.PORT) else 1
        k.CloseHandle(held)
        if _is_paperlens(url):
            try:
                with opener.open(urllib.request.Request(url + "/api/system/quit", method="POST", headers={"X-PaperLens": "1"}), timeout=10) as r:
                    pid = json.loads(r.read())["pid"]
            except urllib.error.HTTPError as e:
                if e.code == 409:
                    return 2
            except OSError:
                pass
            else:
                process = k.OpenProcess(SYNCHRONIZE, False, pid)
                if process:
                    return 0 if k.WaitForSingleObject(process, 30_000) == 0 and close_windows(config.PORT) else 1
        time.sleep(0.5)  # 켜지는 중이거나 끝나는 중
    return 1


def unregister() -> int:
    from . import winassoc

    if winassoc.registered_here():
        winassoc.uninstall()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="paperlens.desktop")
    parser.add_argument("--no-browser", action="store_true", help="창을 열지 않음")
    parser.add_argument("--quit", action="store_true", help="켜진 설치판을 끔")
    parser.add_argument("--unregister", action="store_true", help="탐색기의 PDF 연결을 지움")
    args = parser.parse_args()
    try:
        return quit_running() if args.quit else unregister() if args.unregister else run(not args.no_browser)
    except (Exception, SystemExit) as e:  # uvicorn은 켜지 못하면 SystemExit을 낸다. pythonw에서는 오류가 보이지 않으므로 상자로 알린다
        logging.getLogger("paperlens.desktop").error("".join(traceback.format_exception(e)).strip())
        if not (args.quit or args.unregister):
            app_window.message(f"PaperLens를 켜지 못했습니다.\nPaperLens could not start.\n\n{type(e).__name__}: {e}\n\n{LOG_PATH}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
