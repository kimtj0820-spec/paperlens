"""설치된 PaperLens가 도는지 짧게 확인한다(파이썬 기본 기능만, AI 안 부름).

python tools/installer/smoke.py <설치 폴더>          설치된(또는 build_installer.py --stage-only가 만든) 폴더를 임시 자료 폴더로 켜 본다
python tools/installer/smoke.py --setup <Setup.exe>  설치 → 점검 → 켜 둔 채 덮어 설치 → '업데이트' 버튼(성공·작업 중·실패 두 가지)
                                                     → 켜 둔 채 제거 → 자료가 남았는지.
                                                     이 컴퓨터에 진짜로 설치하고 지우므로 GitHub Actions 밖에서는 --really-install이 있어야 돈다.
                                                     --real-download를 붙이면 공개된 최신 판을 GitHub에서 진짜로 받아 설치하는 것까지 본다
포트는 8812(PAPERLENS_PORT로 바꿈). 끝에 ok.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PORT = os.environ.get("PAPERLENS_PORT") or "8812"
URL = f"http://127.0.0.1:{PORT}"
LOCAL = Path(os.environ["LOCALAPPDATA"])
WINDOWS: list[subprocess.Popen] = []  # check_window가 띄운 창
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# 설치된 python.exe 안에서 돈다: 큰 패키지를 모두 불러 보고, 바깥(사용자 site-packages·System32의 VC++ DLL)을 쓰지 않는지 본다
INSIDE = r"""
import os, sys
root = sys.argv[1].lower() + os.sep
import warnings; warnings.simplefilter("ignore")
import fitz, pymupdf, pymupdf4llm, pymupdf.layout, onnxruntime, numpy, fastapi, uvicorn, anthropic, openpyxl, PIL.Image, pystray, webview, psutil, sqlite3, ssl
import paperlens.server.main, paperlens.window
outside = [p for p in sys.path if not os.path.abspath(p).lower().startswith(root)]
assert not outside, f"sys.path outside: {outside}"
foreign = [m.__file__ for m in list(sys.modules.values()) if getattr(m, "__file__", None) and not os.path.abspath(m.__file__).lower().startswith(root)]
assert not foreign, f"modules outside: {foreign[:5]}"
dlls = [m.path for m in psutil.Process().memory_maps() if os.path.basename(m.path).lower().startswith(("msvcp140", "vcruntime140", "concrt140"))]  # msvcp_win.dll은 윈도우 것
assert any(os.path.basename(d).lower() == "msvcp140.dll" for d in dlls), dlls
assert all(d.lower().startswith(root) for d in dlls), f"VC++ DLL outside: {dlls}"
import clr  # 창이 쓰는 .NET. 윈도우의 .NET 폴더를 sys.path에 더하므로 맨 나중에
print("\n".join(dlls))
"""

# 설치된 pythonw.exe 안에서 돈다: 버전을 낮춰 속이고 릴리스 조회와 받기만 바꿔 끼운 채 설치판을 켠다(setup이 비었으면 진짜 GitHub)
DRIVER = r"""
import hashlib, sys, threading, time
setup, tag, current, busy = sys.argv[1:]
import paperlens
paperlens.__version__ = current
from paperlens import desktop, updates
if setup:
    with open(setup, "rb") as f:
        sha, size = hashlib.file_digest(f, "sha256").hexdigest(), f.tell()
    asset = {"name": updates.SETUP_NAME, "browser_download_url": f"{updates.RELEASES}download/{tag}/{updates.SETUP_NAME}", "digest": "sha256:" + sha, "size": size}
    updates.fetch_latest = lambda context=None: {"tag_name": tag, "assets": [asset]}
    updates.open_download = lambda url, context=None: open(setup, "rb")
def work():  # 설치 파일이 실행된 뒤에 시작된 작업
    while updates._install["state"] != "installing":
        time.sleep(0.01)
    from paperlens.jobs import Job
    from paperlens.server import state
    state.jobs.jobs["smoke"] = job = Job("translate", "smoke", "smoke")
    while updates._install["state"] == "installing":
        time.sleep(0.01)
    job.status = "done"
if busy:
    threading.Thread(target=work, daemon=True).start()
sys.argv = ["paperlens.desktop", "--no-browser"]
sys.exit(desktop.main())
"""


def say(msg: str) -> None:
    print(f"[{time.perf_counter() - T0:4.0f}초] {msg}", flush=True)


def call(path: str, data: bytes | None = None, headers: dict | None = None) -> dict:
    with HTTP.open(urllib.request.Request(URL + path, data, headers or {}), timeout=30) as r:
        return json.loads(r.read())


def health() -> dict | None:
    try:
        return call("/api/health")
    except OSError:
        return None


def wait(what: str, check, seconds: int):
    end = time.time() + seconds
    while time.time() < end:
        if got := check():
            return got
        time.sleep(0.5)
    sys.exit(f"{seconds}초를 기다렸지만 안 됨: {what}")


def app_env(data: Path | None) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "PAPERLENS_"))}
    env["PAPERLENS_PORT"] = PORT
    if data:
        env["PAPERLENS_DATA_DIR"] = str(data)
    return env


def has_desktop(root: Path) -> bool:
    return (root / "app" / "paperlens" / "desktop.py").is_file()


def start(root: Path, env: dict, driver: list[str] | None = None) -> subprocess.Popen:
    """바로 가기와 같은 방법(pythonw)으로 켠다. desktop.py가 없는 판은 python -m paperlens로. driver: DRIVER에 줄 값"""
    if health():
        sys.exit(f"포트 {PORT}에 이미 PaperLens가 켜져 있습니다.")
    exe, module = ("pythonw.exe", "paperlens.desktop") if has_desktop(root) else ("python.exe", "paperlens")
    args = ["-c", DRIVER, *driver] if driver else ["-m", module, "--no-browser"]
    p = subprocess.Popen([str(root / "python" / exe), *args], cwd=root / "app", env=env, stdout=subprocess.DEVNULL)
    try:
        wait("켜짐(/api/health)", health, 120)
    except SystemExit:
        p.kill()
        raise
    return p


def quit_app(root: Path, env: dict) -> None:
    code = subprocess.run([str(root / "python" / "pythonw.exe"), "-m", "paperlens.desktop", "--quit"], cwd=root / "app", env=env, timeout=120).returncode
    if code:
        sys.exit(f"--quit의 종료 코드가 {code}")


def stop(root: Path, env: dict, p: subprocess.Popen) -> None:
    if has_desktop(root):
        quit_app(root, env)
    else:
        p.terminate()
    p.wait(30)
    while WINDOWS:
        assert WINDOWS.pop().wait(1) == 0, "창이 함께 닫히지 않음"
        assert (Path(env.get("PAPERLENS_DATA_DIR") or LOCAL / "PaperLens" / "data") / "window" / "window.json").is_file(), "창이 자리를 적지 않고 끝남"
    wait("꺼짐", lambda: not health(), 10)


def check_window(root: Path, env: dict, data: Path) -> None:
    """창(WebView2)을 띄워 화면이 서버에 닿는지 본다. 창은 닫지 않고 둔다: 끌 때(--quit) 함께 닫혀야 한다"""
    p = subprocess.Popen([str(root / "python" / "pythonw.exe"), "-m", "paperlens.window", URL + "/"], cwd=Path.home(), env=env)
    leveldb = data / "window" / "EBWebView" / "Default" / "Local Storage" / "leveldb"
    try:
        wait("창의 저장소", lambda: leveldb.is_dir() or p.poll() is not None, 60)
        time.sleep(3)
        assert p.poll() is None and not (data / "window" / "error.log").exists(), "창이 떠 있지 않음(브라우저로 넘어감)"
    except BaseException:
        p.kill()
        raise
    WINDOWS.append(p)
    say("창 띄움")


def analyze_sample(root: Path) -> None:
    h = health()
    assert h["app"] == "PaperLens" and h["ok"], h
    has_model = any((root / "app" / "paperlens" / "models").glob("*.onnx"))
    assert bool(h["layout"].get("ready")) == has_model, h
    with HTTP.open(URL + "/", timeout=30) as r:
        assert b"/assets/index-" in r.read(), "화면 파일이 없음"
    pdf = (root / "app" / "paperlens" / "static" / "sample" / "kan.pdf").read_bytes()
    body = b'--PLSMOKE\r\nContent-Disposition: form-data; name="file"; filename="kan.pdf"\r\nContent-Type: application/pdf\r\n\r\n' + pdf + b"\r\n--PLSMOKE--\r\n"
    pid = call("/api/papers", body, {"X-PaperLens": "1", "Content-Type": "multipart/form-data; boundary=PLSMOKE"})["paper"]["id"]
    paper = wait("샘플 PDF 분석", lambda: (p := call(f"/api/papers/{pid}")["paper"])["status"] != "analyzing" and p, 180)
    assert paper["status"] == "ready", paper
    s = call(f"/api/papers/{pid}/structure")
    engine = (s.get("layout") or {}).get("engine", "pymupdf")
    assert s["segments"] and (engine == "own") == has_model, (engine, len(s["segments"]))
    say(f"{h['version']}: 샘플 분석 끝, 문단 {len(s['segments'])}개, 레이아웃 {engine}")


def check(root: Path, env: dict) -> None:
    r = subprocess.run([str(root / "python" / "python.exe"), "-c", INSIDE, str(root)], cwd=root / "app", env=env, capture_output=True, text=True, errors="replace")
    if r.returncode:
        sys.exit(f"설치된 파이썬 점검 실패:\n{r.stdout}{r.stderr}")
    say("패키지 불러오기, 바깥 폴더 안 씀, 읽은 VC++ DLL:\n  " + r.stdout.strip().replace("\n", "\n  "))
    p = start(root, env)
    say("켜짐")
    try:
        analyze_sample(root)
        check_window(root, env, Path(env.get("PAPERLENS_DATA_DIR") or LOCAL / "PaperLens" / "data"))
        stop(root, env, p)
    finally:
        if p.poll() is None:
            p.kill()
    say("꺼짐")


def check_update(root: Path, env: dict, data: Path, setup: Path) -> None:
    """'업데이트' 버튼. 진짜 설치 파일이 앱을 끄고, 덮어 설치하고, 다시 켜는지. 실패하면 옛 앱이 그대로인지"""
    version = re.search(r'__version__ = "([^"]+)"', (root / "app" / "paperlens" / "__init__.py").read_text(encoding="utf-8"))[1]
    log = data / "update" / "setup.log"
    olds = [root / f"{n}.old" for n in ("python", "site-packages", "app")]

    def files() -> dict:
        return {f.relative_to(root): f.stat().st_size for n in ("python", "site-packages", "app") for f in (root / n).rglob("*") if f.is_file() and "__pycache__" not in f.parts}

    def press(tag: str, busy: str = "") -> subprocess.Popen:
        log.unlink(missing_ok=True)
        p = start(root, env, [str(setup), tag, "0.0.1", busy])
        assert call("/api/update")["canInstall"] is True
        assert call("/api/update/install", b"", {"X-PaperLens": "1"})["state"] in ("downloading", "installing")
        return p

    def finished() -> None:
        wait("설치 파일이 끝남", lambda: log.is_file() and "Log closed." in log.read_text(encoding="utf-8-sig", errors="replace"), 60)
        wait("받은 설치 파일이 지워짐", lambda: not list((data / "update").glob("PaperLens-*")), 90)
        assert (root / "app" / "installed").is_file() and not any(o.exists() for o in olds), "설치 폴더가 온전하지 않음"
        assert call("/api/papers")["papers"], "논문이 안 보임"

    def reopened(p: subprocess.Popen) -> dict:
        """속인 버전(0.0.1)의 앱이 끝나고 진짜 버전의 앱이 새로 켜질 때까지"""
        p.wait(600)
        wait("다시 켜짐", lambda: (h := health()) and h["version"] == version, 600)
        finished()
        return call("/api/update/install")

    try:
        old = root / "app" / "old-file.txt"
        old.write_text("옛 판에만 있던 파일", encoding="utf-8")
        got = reopened(press("v" + version))
        assert got["state"] == "idle" and not old.exists(), got
        quit_app(root, env)
        say("버튼으로 업데이트함(앱이 꺼지고 새 판이 다시 켜짐)")

        old.write_text("옛 판에만 있던 파일", encoding="utf-8")  # 같은 판을 다시 깔므로, 설치가 되어 버리면 이것만 달라진다
        before = files()
        p = press("v99.0.0", "busy")
        got = wait("작업 중이라 멈춤", lambda: (s := call("/api/update/install"))["state"] == "error" and s, 300)
        finished()
        assert p.poll() is None and health()["version"] == "0.0.1" and files() == before, got
        stop(root, env, p)
        say(f"작업 중에는 앱이 그대로임: {got['error']}")

        held = next((root / "site-packages").rglob("*.py"))
        with open(held, "rb"):  # 옛 폴더를 옮기지 못한다
            got = reopened(press("v99.0.0"))
        assert got["state"] == "error" and files() == before, got
        quit_app(root, env)
        say(f"파일이 잡혀 실패하면 옛 앱이 다시 켜짐: {got['error']}")

        p = press("v99.0.0")
        wait("옛 폴더를 옮김", lambda: olds[2].exists(), 300)
        held.parent.mkdir(parents=True, exist_ok=True)
        with open(held, "wb"):  # 새 파일을 깔다가 이 자리에서 막힌다. 되돌리기가 시작되면(python이 먼저 돌아온다) 놓아준다
            wait("새 파일을 깔다가 실패해 되돌림", lambda: not olds[0].exists(), 600)
        got = reopened(p)
        assert got["state"] == "error" and files() == before, got
        quit_app(root, env)
        say("새 파일을 깔다가 실패해도 옛 앱이 다시 켜짐")
    except BaseException:
        if log.is_file():
            print(log.read_text(encoding="utf-8-sig", errors="replace")[-5000:])
        raise


def check_real_download(root: Path, env: dict, data: Path) -> None:
    """공개된 최신 판을 GitHub에서 진짜로 받아 확인하고 설치한다. 설치된 판이 그 판으로 바뀐다"""
    log = data / "update" / "setup.log"
    log.unlink(missing_ok=True)
    p = start(root, env, ["", "", "0.2.3", ""])
    found = call("/api/update?refresh=true")
    assert found["canInstall"] is True, found
    call("/api/update/install", b"", {"X-PaperLens": "1"})

    def ended() -> bool:
        if p.poll() is None and (s := call("/api/update/install"))["state"] == "error":
            sys.exit(f"업데이트 실패: {s['error']}")
        return p.poll() is not None

    try:
        wait("받아서 확인하고 앱을 끔", lambda: _quiet(ended), 900)
        wait("설치 파일이 끝남", lambda: log.is_file() and "Log closed." in log.read_text(encoding="utf-8-sig", errors="replace"), 300)
    except BaseException:
        p.kill()
        raise
    if "/RELAUNCH=1" in (root / "app" / "paperlens" / "updates.py").read_text(encoding="utf-8"):
        wait("다시 켜짐", health, 120)
    else:  # 0.2.4의 설치 파일은 다시 켜기를 모른다
        p = start(root, env)
    assert health()["version"] == found["latest"] and call("/api/papers")["papers"], (health(), found)
    quit_app(root, env)
    say(f"GitHub에서 {found['latest']}을 진짜로 받아 설치함")


def _quiet(check):
    """앱이 꺼지는 순간에 물어 연결이 끊긴 것은 아직 모르는 것으로 본다"""
    try:
        return check()
    except OSError:
        return None


def check_setup(setup: Path, real_download: bool) -> None:
    root, data = LOCAL / "Programs" / "PaperLens", LOCAL / "PaperLens" / "data"
    shortcut = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "PaperLens" / "PaperLens.lnk"
    if root.exists() or data.exists():
        sys.exit(f"이 컴퓨터에 이미 PaperLens가 있어 시험하지 않습니다: {root}, {data}")
    env = app_env(None)

    def install() -> None:
        log = Path(tempfile.gettempdir()) / "paperlens-setup.log"
        code = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"], env=env, timeout=600).returncode
        if code:
            print(log.read_text(encoding="utf-8-sig", errors="replace")[-5000:])
            sys.exit(f"설치의 종료 코드가 {code}")
        assert (root / "app" / "installed").is_file() and shortcut.is_file()

    install()
    say("설치함")
    check(root, env)
    assert (data / "paperlens.db").is_file(), f"자료가 {data}에 없음"
    assert not (root / "app" / "data").exists()

    old = root / "app" / "old-file.txt"
    old.write_text("옛 판에만 있던 파일", encoding="utf-8")
    p = start(root, env)
    install()
    p.wait(10)
    assert not old.exists(), "옛 파일이 남음"
    assert not list(root.glob("*.old")), "옮겨 둔 옛 폴더가 남음"
    say("켜 둔 채 덮어 설치함(앱이 꺼지고 옛 파일이 지워짐)")

    check_update(root, env, data, setup)
    if real_download:
        check_real_download(root, env, data)

    p = start(root, env)
    assert call("/api/papers")["papers"], "덮어 설치한 뒤 논문이 안 보임"
    code = subprocess.run([str(root / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], env=env, timeout=300).returncode
    assert code == 0, f"제거의 종료 코드가 {code}"
    p.wait(10)
    wait("설치 폴더가 지워짐", lambda: not root.exists(), 60)
    assert not shortcut.exists()
    assert (data / "paperlens.db").is_file() and any((data / "papers").iterdir()), "자료가 지워짐"
    say(f"제거함, 자료는 남아 있음: {data}")


def main() -> None:
    ap = argparse.ArgumentParser(description="설치된 PaperLens 점검")
    ap.add_argument("folder", type=Path, nargs="?")
    ap.add_argument("--setup", type=Path)
    ap.add_argument("--really-install", action="store_true", help="GitHub Actions 밖에서 --setup을 돌린다(버려도 되는 샌드박스에서만)")
    ap.add_argument("--real-download", action="store_true", help="--setup에 더해, 공개된 최신 판을 진짜로 받아 설치해 본다")
    args = ap.parse_args()
    if bool(args.folder) == bool(args.setup):
        ap.error("설치 폴더나 --setup 가운데 하나만 주세요")
    if args.setup:
        if os.environ.get("GITHUB_ACTIONS") != "true" and not args.really_install:
            sys.exit("--setup은 이 컴퓨터에 진짜로 설치합니다. GitHub Actions나 샌드박스에서만 돌리세요(--really-install).")
        check_setup(args.setup.resolve(), args.real_download)
    else:
        with tempfile.TemporaryDirectory(prefix="paperlens-smoke-", ignore_cleanup_errors=True) as tmp:
            check(args.folder.resolve(), app_env(Path(tmp) / "data"))
    say("ok")


T0 = time.perf_counter()
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # GitHub Actions에서는 cp1252라 한글을 못 찍는다
    sys.stderr.reconfigure(encoding="utf-8")
    main()
