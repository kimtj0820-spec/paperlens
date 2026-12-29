"""설치판의 PaperLens 창(윈도우): WebView2(엣지 엔진)를 pywebview로 띄운다. 창 하나가 프로세스 하나다.

실행: pythonw.exe -m paperlens.window <주소>  (app_window.open_url이 부른다)
서버와 따로 돌아서 창이 잘못되어도 서버는 산다. WebView2가 없거나 창을 못 띄우면 예전처럼 브라우저로 연다.
창의 저장소(밝기·단축키 등)와 크기·위치·확대는 data\\window에 둔다.
pywebview는 설치판에만 들어 있다(requirements.txt에 없다).
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import traceback
import webbrowser
from ctypes import wintypes

from . import app_window, config
from .desktop import ALREADY_EXISTS, _kernel32, window_names

DIR = config.DATA_DIR / "window"
STATE = DIR / "window.json"
BASE = f"http://{config.HOST}:{config.PORT}"


def is_mine(url: str) -> bool:
    return url == BASE or url.startswith(BASE + "/")


def open_external(url: str) -> None:
    if url.startswith(("https://", "http://", "mailto:")):
        webbrowser.open(url)


class Placement(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("show", wintypes.UINT),
        ("min", wintypes.POINT),
        ("max", wintypes.POINT),
        ("rect", wintypes.RECT),
    ]


def load_state() -> dict:
    """{"rect": [왼쪽, 위, 오른쪽, 아래], "max": 최대화, "zoom": 확대}. 없거나 망가졌으면 빈 값"""
    try:
        s = json.loads(STATE.read_text(encoding="utf-8"))
        left, top, right, bottom = map(int, s["rect"])
        if right - left < 100 or bottom - top < 100:
            return {}
        return {"rect": [left, top, right, bottom], "max": bool(s["max"]), "zoom": min(5.0, max(0.25, float(s["zoom"])))}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def run(url: str) -> None:
    k = _kernel32()
    alive_name, close_name = window_names(config.PORT)
    alive = k.CreateMutexW(None, False, alive_name)  # 놓지 않는다: 창이 하나라도 있으면 이 이름이 있다(desktop.close_windows)
    first = ctypes.get_last_error() != ALREADY_EXISTS
    close = k.CreateEventW(None, True, False, close_name)
    if not alive or not close:
        raise ctypes.WinError(ctypes.get_last_error())

    user32 = ctypes.WinDLL("user32")
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # 배율이 다른 모니터에서도 또렷하게
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PaperLens.App")  # 시작 메뉴 바로 가기(paperlens.iss)와 같은 이름

    import webview
    from webview.platforms import winforms

    if winforms.renderer != "edgechromium":
        raise RuntimeError("WebView2 런타임이 없습니다")
    from webview.platforms.edgechromium import EdgeChrome

    state = load_state()

    def restore() -> None:
        # pywebview의 shown은 딴 스레드에서 불러, 거기서 창을 만지면 서로 기다리다 멈춘다. 폼의 것은 창 스레드에서 돈다
        window.native.Shown += to_front
        if not state:
            return
        off = 0 if first else 32  # 이미 창이 있으면 비껴 놓는다
        p = Placement(length=ctypes.sizeof(Placement), show=3 if state["max"] else 1)
        p.rect = wintypes.RECT(*(v + off for v in state["rect"]))
        user32.SetWindowPlacement(window.native.Handle.ToInt32(), ctypes.byref(p))  # 없어진 모니터의 자리면 윈도우가 화면 안으로 옮긴다

    def save() -> None:
        p = Placement(length=ctypes.sizeof(Placement))
        user32.GetWindowPlacement(window.native.Handle.ToInt32(), ctypes.byref(p))
        r = p.rect
        data = {"rect": [r.left, r.top, r.right, r.bottom], "max": p.show == 3 or bool(p.flags & 2), "zoom": window.native.webview.ZoomFactor}
        try:
            STATE.write_text(json.dumps(data), encoding="utf-8")
        except OSError:  # 자리를 못 적어도 창은 닫힌다
            pass

    def to_front(form, _args) -> None:
        # 확장으로 열면 크롬이 앞에 있어 윈도우가 새 창을 뒤에 둔다. 맨 위로 올렸다가 바로 푼다
        form.TopMost = True
        form.TopMost = False

    def on_new_window(_self, _sender, args) -> None:
        target = str(args.get_Uri())
        if target.startswith("blob:"):  # 피드백에 붙인 이미지 크게 보기: 이 창만 아는 주소라 WebView2의 새 창에 맡긴다
            return
        args.set_Handled(True)
        if is_mine(target):
            app_window.open_url(target)
        else:
            open_external(target)

    def on_leaving(_sender, args) -> None:
        target = str(args.Uri)
        if not is_mine(target):  # 잘못 놓은 파일이나 바깥 주소로 이 창이 넘어가지 않게
            args.Cancel = True
            open_external(target)

    ready = EdgeChrome.on_webview_ready

    def on_ready(self, sender, args) -> None:
        if not args.IsSuccess:
            fallback(url, str(args.InitializationException))
            os._exit(1)  # 폼을 만드는 도중이라 닫으면 .NET 오류로 죽는다
        core = sender.CoreWebView2
        self.webview.NavigationStarting += on_leaving
        core.DocumentTitleChanged += lambda s, _: setattr(self.form, "Text", s.DocumentTitle or "PaperLens")
        ready(self, sender, args)
        core.Settings.AreBrowserAcceleratorKeysEnabled = True  # Ctrl+P·확대·새로 고침(pywebview는 꺼 둔다)
        core.Settings.AreDefaultContextMenusEnabled = True
        self.webview.ZoomFactor = state.get("zoom", 1)

    EdgeChrome.on_webview_ready = on_ready
    EdgeChrome.on_new_window_request = on_new_window
    EdgeChrome.on_download_starting = lambda *_: None  # 크롬처럼 내려받기 폴더로 바로 받는다(pywebview는 막거나 저장 창을 띄운다)
    webview.settings["ALLOW_FILE_URLS"] = False

    window = webview.create_window("PaperLens", url, width=1400, height=900, min_size=(480, 400), text_select=True)
    window.events.before_show += restore
    window.events.closing += save

    def wait_close() -> None:
        k.WaitForSingleObject(close, 0xFFFFFFFF)
        window.events.shown.wait(10)
        window.destroy()

    threading.Thread(target=wait_close, daemon=True).start()
    # private_mode가 기본(켬)이면 창을 닫을 때마다 밝기·단축키가 지워진다
    webview.start(private_mode=False, storage_path=str(DIR), icon=str(config.APP_DIR / "paperlens.ico"))


def fallback(url: str, why: str) -> None:
    """창을 못 띄웠다: 까닭을 적어 두고 브라우저로 연다"""
    try:
        (DIR / "error.log").write_text(why, encoding="utf-8")
    except OSError:
        pass
    if not app_window.open_in_browser(url):
        from .i18n import msg

        app_window.message(msg("desktop.no_browser", url=url))


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else BASE + "/"
    if not is_mine(url):
        return 2
    DIR.mkdir(parents=True, exist_ok=True)
    try:
        run(url)
    except Exception:
        fallback(url, traceback.format_exc())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
