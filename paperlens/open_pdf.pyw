"""파일 탐색기에서 PDF를 'PaperLens로 열기'(또는 PaperLens를 기본 앱으로 정한 뒤 두 번 클릭)하면 실행된다.

pythonw.exe로 실행되므로 검은 창이 뜨지 않는다. 하는 일:
1) PaperLens가 꺼져 있으면 start.bat으로 켠다(평소처럼 'PaperLens' 창이 뜬다. 끝낼 때는 그 창을 닫는다).
   설치판은 창 없이 paperlens.desktop으로 켠다(끝낼 때는 트레이 아이콘).
2) PDF를 서재에 올린다. 이미 올린 파일이면(내용이 같으면) 그 논문을 그대로 연다(읽던 자리로).
3) 그 논문을 연다: 크롬·엣지에 PaperLens 앱을 설치했으면 앱 창, 아니면 기본 브라우저 탭.

표준 라이브러리와 같은 폴더의 app_window.py·paths.py만 쓴다(앱 패키지를 불러오지 않는다). 문제가 생기면 메시지 상자로 알리고
자료 폴더의 open_pdf.log 에 짧게 남긴다.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:  # 설치판의 파이썬(embeddable)은 스크립트 폴더를 찾아보지 않는다
    sys.path.insert(0, HERE)

import app_window  # noqa: E402 - 같은 폴더
from app_window import message  # noqa: E402
from paths import DATA_DIR, INSTALLED, ROOT_DIR as ROOT  # noqa: E402

PORT = int(os.environ.get("PAPERLENS_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"
MAX_BYTES = 200 * 1024 * 1024
START_WAIT = 180  # 처음 켤 때 기다리는 최대 시간(초)

# 내 컴퓨터 주소는 프록시를 거치지 않는다
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
IS_WIN = sys.platform == "win32"


def log(msg: str) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        p = DATA_DIR / "open_pdf.log"
        lines = p.read_text(encoding="utf-8").splitlines()[-200:] if p.exists() else []
        lines.append(time.strftime("%Y-%m-%d %H:%M:%S ") + msg)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass


def healthy() -> bool:
    try:
        with _OPENER.open(BASE + "/api/health", timeout=2) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "PaperLens"
    except Exception:
        return False


def port_busy() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


class StartLock:
    """여러 PDF를 한꺼번에 열 때 PaperLens를 한 번만 켜도록 하는 윈도우 뮤텍스."""

    def __enter__(self):
        self.h = None
        if IS_WIN:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.restype = wintypes.HANDLE
            k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            k32.WaitForSingleObject.restype = wintypes.DWORD
            k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            self.k32 = k32
            self.h = k32.CreateMutexW(None, False, "Local\\PaperLens.OpenPdf.Start")
            if self.h:
                k32.WaitForSingleObject(self.h, (START_WAIT + 30) * 1000)
        return self

    def __exit__(self, *exc):
        if self.h:
            self.k32.ReleaseMutex(self.h)
            self.k32.CloseHandle(self.h)
        return False


def ensure_server() -> bool:
    if healthy():
        return True
    with StartLock():
        if healthy():  # 다른 창이 그새 켰을 수 있다
            return True
        if port_busy():
            # 막 켜지는 중일 수 있으니 조금 기다린다
            for _ in range(30):
                time.sleep(0.5)
                if healthy():
                    return True
            message(
                f"포트 {PORT}를 다른 프로그램이 쓰고 있어서 PaperLens를 켜지 못했습니다.\n"
                "그 프로그램을 끄거나, 설명서의 '문제 해결'(docs\\manual\\troubleshooting.md)을 참고해 주세요."
            )
            return False
        bat = ROOT / "start.bat"
        if not INSTALLED and not bat.exists():
            message(f"start.bat을 찾지 못했습니다:\n{bat}")
            return False
        log("PaperLens 켜는 중")
        if INSTALLED:
            p = subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), "-m", "paperlens.desktop", "--no-browser"])
        else:
            flags = subprocess.CREATE_NEW_CONSOLE if IS_WIN else 0  # 평소처럼 'PaperLens' 창이 뜬다
            subprocess.Popen([str(bat), "--no-browser"], cwd=str(ROOT), creationflags=flags)
        t0 = time.time()
        while time.time() - t0 < START_WAIT:
            time.sleep(0.5)
            if healthy():
                return True
            if INSTALLED and p.poll():  # 켜지 못했다는 메시지 상자는 paperlens.desktop이 이미 띄웠다
                return False
        message(
            "PaperLens가 켜지는 데 시간이 너무 오래 걸립니다.\n"
            + (
                f"잠시 뒤 PDF를 다시 열어 주세요. 계속 안 되면 이 파일에 적힌 오류를 확인해 주세요:\n{DATA_DIR / 'paperlens.log'}"
                if INSTALLED
                else "'PaperLens' 창에 나온 내용을 확인하고, 준비되면 PDF를 다시 열어 주세요."
            )
        )
        return False


def upload(path: Path) -> dict:
    data = path.read_bytes()
    boundary = "----PaperLens" + uuid.uuid4().hex
    # 브라우저와 같은 방식: 파일 이름은 UTF-8 그대로, 따옴표·줄바꿈만 바꾼다
    fname = path.name.replace('"', "%22").replace("\r", " ").replace("\n", " ")
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{fname}"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode("utf-8")
    body = head + data + f"\r\n--{boundary}--\r\n".encode("ascii")
    req = urllib.request.Request(
        BASE + "/api/papers",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "X-PaperLens": "1"},
    )
    try:
        with _OPENER.open(req, timeout=180) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8")).get("error")
        except Exception:
            detail = None
        raise RuntimeError(detail or f"PaperLens가 요청을 거절했습니다(오류 {e.code}).") from None


def open_one(path: Path) -> str:
    if not path.is_file():
        raise RuntimeError(f"파일을 찾을 수 없습니다:\n{path}")
    if path.stat().st_size > MAX_BYTES:
        raise RuntimeError("파일이 너무 큽니다(최대 200MB).")
    r = upload(path)
    pid = r["paper"]["id"]
    url = f"{BASE}/#/paper/{pid}"
    log(f"열기: {path.name} → {pid} ({'새로 추가' if r.get('created') else '이미 있음'})")
    app_window.open_url(url)
    return url


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv[1:] if a.strip()]
    if not files:
        message("열 PDF 파일이 없습니다. 파일 탐색기에서 PDF를 'PaperLens로 열기'로 열어 주세요.")
        return 2
    if not ensure_server():
        log("PaperLens를 켜지 못함")
        return 1
    code = 0
    for f in files:
        try:
            open_one(f)
        except Exception as e:
            code = 1
            log(f"실패: {f} — {e}")
            message(f"'{f.name}'을(를) PaperLens로 열지 못했습니다.\n\n{e}")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except SystemExit:
        raise
    except Exception as e:  # pythonw에서는 오류가 보이지 않으므로 상자로 알린다
        log("오류: " + "".join(traceback.format_exception(e)).strip())
        message(f"PaperLens로 PDF를 여는 중 오류가 났습니다.\n\n{e}")
        sys.exit(1)
