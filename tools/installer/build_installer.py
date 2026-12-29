"""윈도우 설치 파일(PaperLens-Setup.exe) 만들기. 파이썬 3.13(pip 포함)·node·Inno Setup 6이 있는 윈도우에서 돈다(GitHub Actions 포함).

실행: python tools/installer/build_installer.py [--out <폴더, 기본 dist>] [--stage-only] [--model <onnx>] [--no-model]
먼저 frontend에서 npm ci를 해 둔다. 이 컴퓨터에 설치하거나 설정을 바꾸지 않는다.

설치될 모습을 작업 폴더(PAPERLENS_WORK)의 installer\\stage에 그대로 만든 뒤 paperlens.iss로 묶는다:
  python\\         python.org 공식 embeddable + msvcp140.dll 등(python.exe 옆에 두는 app-local 배포라 관리자 권한이 필요 없다)
  site-packages\\  requirements.txt + requirements-desktop.txt(버전은 constraints.txt로 모두 고정, wheel만)
  app\\            paperlens\\(배포판 화면·모델 포함), 크롬 확장, 설명서, 라이선스, 빈 파일 installed(설치판 표시)
받은 파일은 installer\\cache에 두고 다시 쓴다(쓸 때마다 SHA-256 확인).
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))
from build import WORK, build_static_zip  # noqa: E402

BASE = WORK / "installer"
CACHE = BASE / "cache"
STAGE = BASE / "stage"
PY, SP, APP = STAGE / "python", STAGE / "site-packages", STAGE / "app"
SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"

# SHA-256은 python.org의 3.13.17 내려받기 쪽에 적힌 값
PYTHON_ZIP = ("https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip",
              "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38")
# Visual Studio가 없는 PC에서 쓰는 Microsoft 공식 재배포 패키지(aka.ms/vc14/vc_redist.x64.exe가 가리키는 14.52의 고정 주소).
# 실행하지 않고 안의 DLL만 꺼낸다
VC_REDIST = ("https://download.visualstudio.microsoft.com/download/pr/c5d455ba-0384-409f-a5c4-c8faba4b0205/7ACA0477C32519E54D888102ECF02495C8C05F83D61858A73BF75958DDC29835/VC_redist.x64.exe",
             "7aca0477c32519e54d888102ecf02495c8c05f83d61858a73bf75958ddc29835")
VC_DLL = re.compile(r"(msvcp|vcruntime|concrt|vcomp|vccorlib|mfc)\d+.*\.dll$")  # 깨끗한 윈도우에는 없는 것들
SDIST_ONLY = "proxy_tools"  # pywebview가 쓰는 순수 파이썬 패키지. PyPI에 wheel이 없어 따로 받아 만든다
OTHER_ARCH = {"webview", "pythonnet", "clr_loader"}  # .NET DLL과 다른 CPU용 DLL이 섞여 있는 패키지(pywebview는 켤 때 그 폴더들이 다 있어야 한다)
LICENSE_NAME = re.compile(r"licen[sc]e|copying|notice|authors|thirdparty", re.I)
# wheel에 라이선스 글이 없는 패키지: 같은 글이 있는 곳(app\ 기준). 여기 없는 것이 새로 생기면 빌드가 멈춘다
NO_LICENSE_FILE = {
    "proxy_tools": "MIT, (c) Jonathan Tushman, https://github.com/jtushman/proxy_tools",
    "flatbuffers": "Apache-2.0 → licenses/D-FINE-Apache-2.0.txt",
    "pymupdf4llm": "AGPL-3.0 (Artifex) → LICENSE",
    "pymupdf_layout": "AGPL-3.0 (Artifex) → LICENSE",
}


def step(msg: str) -> None:
    print(f"[{time.perf_counter() - T0:5.0f}초] {msg}", flush=True)


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(url: str, want: str) -> Path:
    dest = CACHE / url.rsplit("/", 1)[-1]
    if not (dest.is_file() and sha256(dest) == want):
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=60) as r, tmp.open("wb") as f:
            shutil.copyfileobj(r, f)
        if sha256(tmp) != want:
            sys.exit(f"받은 파일의 SHA-256이 다릅니다: {url}")
        tmp.replace(dest)
    return dest


# ---- 파이썬과 패키지 ----


def stage_python() -> None:
    with zipfile.ZipFile(download(*PYTHON_ZIP)) as z:
        z.extractall(PY)
    # 이 네 곳만 본다: 사용자 site-packages·PYTHONPATH·레지스트리는 안 읽는다
    (PY / "python313._pth").write_text("python313.zip\n.\n..\\app\n..\\site-packages\n", encoding="ascii")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def stage_packages() -> None:
    pin = next(ln for ln in (HERE / "constraints.txt").read_text(encoding="utf-8").splitlines() if ln.startswith(SDIST_ONLY + "=="))
    wheels = BASE / "wheels"
    shutil.rmtree(wheels, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "pip", "wheel", "--disable-pip-version-check", "-q", "--no-deps", "-w", str(wheels), pin], check=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "--no-compile", "--only-binary", ":all:", "--find-links", str(wheels),
                    "--platform", "win_amd64", "--python-version", "3.13", "--implementation", "cp", "--target", str(SP),
                    "-r", str(ROOT / "requirements.txt"), "-r", str(HERE / "requirements-desktop.txt"), "-c", str(HERE / "constraints.txt")], check=True)
    lines = (HERE / "constraints.txt").read_text(encoding="utf-8").splitlines()
    pinned = {norm(ln.split("==")[0]) for ln in lines if "==" in ln}
    if extra := {f"{d.name}=={d.version}" for d in metadata.distributions(path=[str(SP)]) if norm(d.name) not in pinned}:
        sys.exit("constraints.txt에 버전을 적어 주세요: " + ", ".join(sorted(extra)))
    # 앱이 쓰지 않는 것: 명령줄 exe, PyMuPDF로 C++를 짤 때 쓰는 헤더·lib, numpy·networkx의 시험(패키지 자신도 시험 밖에서 부르지 않음)
    for p in [SP / "bin", SP / "pymupdf" / "mupdf-devel", *SP.glob("numpy/**/tests"), *SP.glob("networkx/**/tests")]:
        shutil.rmtree(p)


# ---- Visual C++ 런타임 DLL ----


def is_x64(path: Path) -> bool:
    d = path.read_bytes()
    return struct.unpack_from("<H", d, struct.unpack_from("<I", d, 0x3C)[0] + 4)[0] == 0x8664


def pe_info(path: Path) -> tuple[int, list[str]]:
    """64비트 exe·dll·pyd의 (링커 부 버전, 켤 때 꼭 필요한 DLL 이름들)."""
    d = path.read_bytes()
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    n_sec, opt_size = struct.unpack_from("<H12xH", d, pe + 6)
    opt = pe + 24
    if d[pe:pe + 4] != b"PE\0\0" or d[opt:opt + 2] != b"\x0b\x02":
        sys.exit(f"64비트 실행 파일이 아닙니다: {path}")
    secs = [struct.unpack_from("<8x4I", d, opt + opt_size + 40 * i) for i in range(n_sec)]

    def off(rva: int) -> int:
        return next(raw + rva - va for vsize, va, rsize, raw in secs if va <= rva < va + max(vsize, rsize))

    names = []
    if table := struct.unpack_from("<I", d, opt + 120)[0]:
        i = off(table)
        while rva := struct.unpack_from("<I", d, i + 12)[0]:
            a = off(rva)
            names.append(d[a:d.index(b"\0", a)].decode("ascii").lower())
            i += 20
    return d[opt + 3], names


def missing_dlls() -> dict[str, tuple[int, str]]:
    """설치 폴더 안에도 윈도우에도 없는 DLL: {이름: (부르는 쪽의 가장 높은 링커 버전, 부르는 파일)}."""
    out: dict[str, tuple[int, str]] = {}
    libs = {p.name.lower() for p in SP.glob("*.libs/*.dll")}  # numpy.libs처럼 패키지가 스스로 찾는 폴더
    for f in [p for d in (PY, SP) for p in d.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]:
        if f.is_relative_to(SP) and f.relative_to(SP).parts[0] in OTHER_ARCH and not is_x64(f):
            continue
        minor, names = pe_info(f)
        for n in names:
            inside = (f.parent / n).is_file() or (PY / n).is_file() or n in libs
            windows = n.startswith(("api-ms-win-", "ext-ms-")) or (not VC_DLL.match(n) and (SYSTEM32 / n).is_file())
            if not inside and not windows:
                out[n] = max(out.get(n, (0, "")), (minor, f.name))
    return out


def redist_folder() -> Path:
    """Microsoft가 재배포를 허락한 msvcp140.dll 등이 있는 폴더: Visual Studio의 Redist, 없으면 공식 vc_redist.x64.exe에서 꺼낸 것."""
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if vswhere.is_file():
        found = subprocess.run([str(vswhere), "-latest", "-products", "*", "-find", r"VC\Redist\MSVC\*\x64\Microsoft.VC*.CRT\msvcp140.dll"],
                               capture_output=True, text=True).stdout.split("\n")
        if found := [Path(p.strip()) for p in found if p.strip()]:
            return max(found, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parts[-4])]).parent
    exe = download(*VC_REDIST)
    out = BASE / "vc_redist"
    shutil.rmtree(out, ignore_errors=True)
    (out / "dll").mkdir(parents=True)
    expand = str(SYSTEM32 / "expand.exe")

    def unpack(cab: Path) -> list[Path]:
        to = out / f"{cab.stem}_files"
        to.mkdir()
        subprocess.run([expand, str(cab), "-F:*", str(to)], check=True, capture_output=True)
        return list(to.iterdir())

    # 설치기(WiX) exe 뒤에 cab이 붙어 있고, 그 안의 cab에 msvcp140.dll_amd64 같은 이름으로 들어 있다
    data = exe.read_bytes()
    for m in re.finditer(rb"MSCF\0\0\0\0", data):
        size = struct.unpack_from("<I", data, m.start() + 8)[0]
        if not 1000 < size <= len(data) - m.start():
            continue
        cab = out / f"{m.start()}.cab"
        cab.write_bytes(data[m.start():m.start() + size])
        for f in unpack(cab):
            with f.open("rb") as h:
                inner = h.read(4) == b"MSCF"
            for dll in unpack(f) if inner else []:
                if dll.name.endswith(".dll_amd64"):
                    dll.replace(out / "dll" / dll.name.removesuffix("_amd64"))
    return out / "dll"


def check_microsoft_dll(path: Path, minor: int) -> None:
    """Microsoft 서명이 맞고, 부르는 쪽을 만든 컴파일러보다 오래되지 않았는지(오래된 msvcp140.dll은 켤 때 죽을 수 있다)."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "PL_DLL")}  # PowerShell 7에서 부르면 5.1이 7의 모듈을 읽다 실패한다
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                        "$s = Get-AuthenticodeSignature -LiteralPath $env:PL_DLL; $v = (Get-Item -LiteralPath $env:PL_DLL).VersionInfo;"
                        "\"$($s.Status)|$($s.SignerCertificate.Subject)|$($v.FileMajorPart).$($v.FileMinorPart)\""],
                       env={**env, "PL_DLL": str(path)}, capture_output=True, text=True, encoding="utf-8", errors="replace")
    status, subject, version = (r.stdout.strip().split("|") + ["", "", ""])[:3]
    if status != "Valid" or "O=Microsoft Corporation," not in subject:
        sys.exit(f"Microsoft 서명을 확인하지 못했습니다: {path} ({status or r.stderr.strip()})")
    if [int(n) for n in version.split(".")] < [14, minor]:
        sys.exit(f"{path.name} {version}이 너무 오래되었습니다(14.{minor} 이상 필요).")
    step(f"  {path.name} {version} (Microsoft 서명 확인)")


def stage_vc_dlls() -> None:
    folder = None
    while need := missing_dlls():  # 넣은 DLL이 또 다른 DLL을 부를 수 있어 빠진 것이 없을 때까지
        if bad := {n: v for n, v in need.items() if not VC_DLL.match(n)}:
            sys.exit(f"설치 폴더에 없는 DLL이 필요합니다: {bad}")
        if not folder:
            folder = redist_folder()
            step(f"Visual C++ DLL을 가져오는 곳: {folder}")
        for name, (minor, user) in sorted(need.items()):
            if not (folder / name).is_file():
                sys.exit(f"{name}이 없습니다({user}에 필요). 찾은 곳: {folder}")
            check_microsoft_dll(folder / name, minor)
            shutil.copyfile(folder / name, PY / name)


# ---- 앱 ----


def copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def stage_app(model: Path | None) -> None:
    # git이 관리하는 파일만: 내 data·시험 파일이 섞여 들어가지 않는다
    tracked = subprocess.run(["git", "ls-files", "-z", "paperlens", "browser-extension", "docs/manual", "licenses", "LICENSE", "NOTICE"],
                             cwd=ROOT, check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    for rel in filter(None, tracked):
        if rel == "paperlens/static.zip" or (rel.endswith("/README.md") and not rel.startswith("docs/")):
            continue
        copy(ROOT / rel, APP / rel)
    guide = ROOT / "MANUAL.md"  # 공개 저장소에서는 시작 안내가 MANUAL.md이고 README.md는 저장소 소개다
    copy(guide if guide.is_file() else ROOT / "README.md", APP / "README.md")
    if model:
        layout = json.loads((ROOT / "paperlens" / "models" / "layout.json").read_text(encoding="utf-8"))
        conf = layout["models"][layout["default"]]
        if not model.is_file():
            sys.exit(f"레이아웃 모델이 없습니다: {model} (모델 없이 만들려면 --no-model)")
        if sha256(model) != conf["sha256"][conf["file"]]:
            sys.exit(f"레이아웃 모델의 SHA-256이 layout.json과 다릅니다: {model}")
        copy(model, APP / "paperlens" / "models" / conf["file"])
    (APP / "installed").touch()  # 설치판 표시(자료 폴더를 앱 밖에 둔다)


def stage_static() -> None:
    dest = BASE / "static.zip"
    build_static_zip(dest, {"VITE_PL_REPORTS": "0"})
    with zipfile.ZipFile(dest) as z:
        z.extractall(APP / "paperlens" / "static")
    # make_release.py와 같은 확인: 레이아웃 신고 단추가 꺼진 배포판 화면인가
    js = b"".join(p.read_bytes() for p in (APP / "paperlens" / "static" / "assets").glob("index-*.js"))
    if not re.search(rb"VITE_PL_REPORTS:[\"'`]0[\"'`]", js):
        sys.exit("배포판 화면의 신고 스위치가 꺼지지 않았습니다.")


def stage_licenses() -> None:
    """담은 것마다 라이선스 글을 app\\licenses에 모으고 목록(THIRD-PARTY.txt)을 쓴다."""
    out = APP / "licenses"
    index = ["Third-party software bundled with the PaperLens Windows installer", "(license texts are in the folders next to this file)", ""]
    missing = []
    copy(PY / "LICENSE.txt", out / "Python-LICENSE.txt")
    index.append("Python 3.13 (python.org embeddable package): Python-LICENSE.txt")
    index.append("Microsoft Visual C++ runtime DLLs in python\\ (msvcp140*.dll): redistributable files of Visual Studio, (c) Microsoft Corporation")
    index.append("Microsoft WebView2 SDK DLLs in site-packages\\webview\\lib: WebView2-LICENSE.txt")
    for p in (ROOT / "frontend" / "public" / "licenses").iterdir():
        copy(p, out / "fonts" / p.name)
    index += ["Fonts: fonts\\", "", "Python packages (python\\<name>-<version>\\)"]
    for d in sorted(metadata.distributions(path=[str(SP)]), key=lambda d: d.name.lower()):
        name = f"{d.name}-{d.version}"
        texts = [f for f in d.files or [] if LICENSE_NAME.search(f.name) and f.suffix not in (".py", ".pyi", ".pyc") and (SP / f).is_file()]
        for f in texts:
            copy(SP / f, out / "python" / name / Path(*f.parts[1:]))
        lic = d.metadata.get("License-Expression") or (d.metadata.get("License") or "").strip().split("\n")[0][:100]
        if not texts:
            missing.append(d.name)
            lic = f"{lic} [no license text in the wheel: {NO_LICENSE_FILE.get(d.name.replace('-', '_'), '?')}]".strip()
        index.append(f"  {name}: {lic or 'see folder'}")
    index += ["", "JavaScript packages (javascript\\<name>\\)"]
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    for key, v in lock["packages"].items():
        if not key or v.get("dev") or v.get("optional"):
            continue
        name = key.rsplit("node_modules/", 1)[-1]
        texts = [p for p in (ROOT / "frontend" / key).iterdir() if p.is_file() and LICENSE_NAME.search(p.name)]
        for p in texts:
            copy(p, out / "javascript" / name / p.name)
        if not texts:
            missing.append(name)
        index.append(f"  {name}-{v['version']}: {v.get('license', '')}" + ("" if texts else " [no license text in the package]"))
    (out / "THIRD-PARTY.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    step(f"라이선스 글이 패키지에 없는 것: {', '.join(missing) or '없음'}")
    if new := [n for n in missing if n.replace("-", "_") not in NO_LICENSE_FILE]:
        sys.exit(f"라이선스 글을 찾아 NO_LICENSE_FILE에 적어 주세요: {', '.join(new)}")


# ---- 묶기 ----


def find_iscc() -> str:
    cands = [shutil.which("ISCC")] + [str(Path(os.environ[v]) / sub / "Inno Setup 6" / "ISCC.exe")
                                      for v, sub in (("LOCALAPPDATA", "Programs"), ("ProgramFiles(x86)", ""), ("ProgramFiles", "")) if v in os.environ]
    return next((c for c in cands if c and Path(c).is_file()), None) or sys.exit("Inno Setup 6(ISCC.exe)을 찾지 못했습니다.")


def main() -> None:
    ap = argparse.ArgumentParser(description="PaperLens-Setup.exe 만들기")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--stage-only", action="store_true", help="설치될 폴더까지만 만든다")
    ap.add_argument("--model", type=Path, default=ROOT / "paperlens" / "models" / "full-v4.onnx")
    ap.add_argument("--no-model", action="store_true", help="레이아웃 모델 없이(앱이 PyMuPDF 레이아웃을 쓴다)")
    args = ap.parse_args()
    version = re.search(r'__version__ = "([\d.]+)"', (ROOT / "paperlens" / "__init__.py").read_text(encoding="utf-8")).group(1)
    iscc = None if args.stage_only else find_iscc()  # 오래 걸리는 일 전에 확인

    if STAGE.exists():
        shutil.rmtree(STAGE)
    step(f"PaperLens {version}: 파이썬")
    stage_python()
    step("패키지")
    stage_packages()
    stage_vc_dlls()
    step("앱과 화면")
    stage_app(None if args.no_model else args.model.resolve())
    stage_static()
    stage_licenses()
    files = [p for p in STAGE.rglob("*") if p.is_file()]
    longest = max(len(str(p.relative_to(STAGE))) for p in files)
    step(f"설치될 폴더: {STAGE}  ({len(files)}개, {sum(p.stat().st_size for p in files) / 1e6:.0f}MB, 가장 긴 경로 {longest}자)")
    if args.stage_only:
        return
    out = args.out.resolve()
    subprocess.run([iscc, "/Q", f"/DAppVersion={version}", f"/DStage={STAGE}", f"/O{out}", str(HERE / "paperlens.iss")], check=True)
    exe = out / "PaperLens-Setup.exe"
    step(f"만듦: {exe}  ({exe.stat().st_size / 1e6:.1f}MB)")


T0 = time.perf_counter()
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # GitHub Actions에서는 cp1252라 한글을 못 찍는다
    sys.stderr.reconfigure(encoding="utf-8")
    main()
