"""설치된 PaperLens가 도는지 짧게 확인한다(파이썬 기본 기능만, AI 안 부름).

python tools/installer/smoke.py <설치 폴더>          설치된(또는 build_installer.py --stage-only가 만든) 폴더를 임시 자료 폴더로 켜 본다
python tools/installer/smoke.py --setup <Setup.exe>  설치 → 점검 → 켜 둔 채 덮어 설치 → 켜 둔 채 제거 → 자료가 남았는지.
                                                     이 컴퓨터에 진짜로 설치하고 지우므로 GitHub Actions 밖에서는 --really-install이 있어야 돈다
포트는 8812(PAPERLENS_PORT로 바꿈). 끝에 ok.
"""

import argparse
import json
import os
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


def start(root: Path, env: dict) -> subprocess.Popen:
    """바로 가기와 같은 방법(pythonw)으로 켠다. desktop.py가 없는 판은 python -m paperlens로."""
    if health():
        sys.exit(f"포트 {PORT}에 이미 PaperLens가 켜져 있습니다.")
    exe, module = ("pythonw.exe", "paperlens.desktop") if has_desktop(root) else ("python.exe", "paperlens")
    p = subprocess.Popen([str(root / "python" / exe), "-m", module, "--no-browser"], cwd=root / "app", env=env, stdout=subprocess.DEVNULL)
    try:
        wait("켜짐(/api/health)", health, 120)
    except SystemExit:
        p.kill()
        raise
    return p


def stop(root: Path, env: dict, p: subprocess.Popen) -> None:
    if has_desktop(root):
        code = subprocess.run([str(root / "python" / "pythonw.exe"), "-m", "paperlens.desktop", "--quit"], cwd=root / "app", env=env, timeout=120).returncode
        if code:
            sys.exit(f"--quit의 종료 코드가 {code}")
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


def check_setup(setup: Path) -> None:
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
    say("켜 둔 채 덮어 설치함(앱이 꺼지고 옛 파일이 지워짐)")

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
    args = ap.parse_args()
    if bool(args.folder) == bool(args.setup):
        ap.error("설치 폴더나 --setup 가운데 하나만 주세요")
    if args.setup:
        if os.environ.get("GITHUB_ACTIONS") != "true" and not args.really_install:
            sys.exit("--setup은 이 컴퓨터에 진짜로 설치합니다. GitHub Actions나 샌드박스에서만 돌리세요(--really-install).")
        check_setup(args.setup.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="paperlens-smoke-", ignore_cleanup_errors=True) as tmp:
            check(args.folder.resolve(), app_env(Path(tmp) / "data"))
    say("ok")


T0 = time.perf_counter()
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # GitHub Actions에서는 cp1252라 한글을 못 찍는다
    sys.stderr.reconfigure(encoding="utf-8")
    main()
