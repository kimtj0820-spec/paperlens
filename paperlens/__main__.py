"""실행: python -m paperlens  (PaperLens 앱 창이 자동으로 열린다. 크롬·엣지에 앱을 설치하지 않았으면 브라우저 탭)"""

from __future__ import annotations

import argparse
import json
import logging
import socket
import sys
import threading
import time
import urllib.request

from .app_window import open_url


def _port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def _is_paperlens(url: str) -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 내 컴퓨터 주소는 프록시를 거치지 않음
        with opener.open(url + "/api/health", timeout=2) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "PaperLens"
    except Exception:
        return False


class _QuietDisconnect(logging.Filter):
    """윈도우 파이썬은 브라우저·휴대폰이 먼저 끊은 연결을 닫을 때 'WinError 10054 … 강제로 끊겼습니다'를 오류처럼 길게 적는다.
    탭을 닫거나 휴대폰이 잠기면 생기는 일이라 앱에는 문제가 없으므로 이 기록만 감춘다(다른 asyncio 오류는 그대로)."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info else None
        return not (isinstance(exc, (ConnectionResetError, ConnectionAbortedError)) and "_call_connection_lost" in record.getMessage())


def quiet_disconnects() -> None:
    logging.getLogger("asyncio").addFilter(_QuietDisconnect())


def setup_logging(**where) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", **where)
    # HTTP 라이브러리의 요청 로그는 끈다(요청 내용이 로그에 남지 않도록)
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "anthropic", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    quiet_disconnects()


def wait_ready(url: str) -> bool:
    # 새 PC에서 처음 켤 때는 백신이 새 파일을 검사해 준비에 30초를 넘기기도 한다(예전에는 30초 뒤 말없이 포기했다)
    for _ in range(1200):  # 최대 10분
        time.sleep(0.5)
        if _is_paperlens(url):
            return True
    return False


def _prepare_static(config) -> None:
    """화면 파일 묶음(static.zip)을 처음 실행할 때나 바뀌었을 때 풀어 둔다."""
    import hashlib
    import shutil
    import zipfile

    zpath = config.APP_DIR / "static.zip"
    if not zpath.exists():
        return
    stamp_path = config.STATIC_DIR / ".stamp"
    digest = hashlib.sha1(zpath.read_bytes()).hexdigest()
    if stamp_path.exists() and stamp_path.read_text(encoding="utf-8").strip() == digest:
        return
    tmp = config.APP_DIR / "static.tmp"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp)
    if config.STATIC_DIR.exists():
        shutil.rmtree(config.STATIC_DIR, ignore_errors=True)
    tmp.rename(config.STATIC_DIR)
    stamp_path.write_text(digest, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(prog="paperlens")
    parser.add_argument("--no-browser", action="store_true", help="앱 창·브라우저를 자동으로 열지 않음")
    parser.add_argument("--port", type=int, default=None, help="포트(기본 8765)")
    args = parser.parse_args()

    from . import config

    if args.port:
        config.PORT = args.port
    host, port = config.HOST, config.PORT
    url = f"http://{host}:{port}"

    setup_logging()

    if _port_in_use(host, port):
        if _is_paperlens(url):
            print(f"PaperLens가 이미 실행 중입니다: {url}")
            if not args.no_browser:
                open_url(url)
            return
        print(f"포트 {port}를 다른 프로그램이 쓰고 있습니다. 환경변수 PAPERLENS_PORT 로 다른 포트를 지정해 주세요.")
        sys.exit(1)

    print("=" * 60)
    print(" PaperLens 논문 읽기 도우미")
    print(f" 주소: {url}   (이 컴퓨터에서만 접속 가능)")
    print(f" 데이터 폴더: {config.DATA_DIR}")
    print(" 끝내려면 이 창을 닫거나 Ctrl+C 를 누르세요.")
    print("=" * 60)

    if not args.no_browser:
        def opener():
            if not wait_ready(url):
                print(f" 준비가 오래 걸리고 있습니다. 위에 오류가 없으면 크롬에서 {url} 을 직접 열어 주세요.")
            elif not open_url(url):
                print(f" 브라우저를 열지 못했습니다. 크롬에서 {url} 을 직접 열어 주세요.")

        threading.Thread(target=opener, daemon=True).start()

    _prepare_static(config)

    import uvicorn

    from .server import app

    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
