"""연구실 사람들에게 나눠 줄 시험판 zip 만들기(파이썬 기본 기능만 쓴다).

실행: .venv\\Scripts\\python.exe tools\\make_release.py [--with-model] [--fixed-names]
- 결과: dist\\PaperLens-Windows-YYYYMMDD-HHMM.zip, dist\\PaperLens-Mac-YYYYMMDD-HHMM.zip
  (풀면 PaperLens 폴더 하나가 나온다. 하루에 여러 번 보내도 판이 구별되게 시각까지 붙인다.
  --fixed-names면 PaperLens-Windows.zip, PaperLens-Mac.zip: 릴리스의 releases/latest/download 주소가 늘 같게)
- 이 저장소와 공개 저장소(tools\\publish.py가 내보낸 것) 어느 쪽에서 돌려도 같은 zip이 나온다
- 넣는 것: paperlens\\(화면 묶음 static.zip 포함), browser-extension\\(크롬 확장), requirements.txt, README.md,
  LICENSE, NOTICE, licenses\\D-FINE-Apache-2.0.txt(레이아웃 모델의 D-FINE 라이선스 전문),
  docs\\manual\\(사용 설명서. README.md가 여기를 가리킨다),
  윈도우용은 start.bat과 READ_ME_FIRST.txt, 맥용은 start.command와 READ_ME_FIRST-mac.txt(zip 안에서는 READ_ME_FIRST.txt)
- 빼는 것: data(내 논문·번역·대화·설정), .venv, 풀어 둔 화면 폴더, __pycache__, 개발 기록(폴더마다 있는 README.md 포함),
  내 레이아웃 모델 파일(paperlens\\models\\*.onnx: 넣을지는 배포할 때 따로 정한다. 넣으려면 --with-model)
- 화면 묶음은 배포판용으로 새로 빌드해 넣는다(VITE_PL_REPORTS=0: 레이아웃 신고 '이상해요'·'신고'를 뺌. 내 앱의 static.zip은 그대로)
"""
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
FILES = ["requirements.txt", "LICENSE", "NOTICE", "licenses/D-FINE-Apache-2.0.txt"]
# 이름: (실행 파일, 안내문 원본, 안내문 줄바꿈). 안내문은 메모장·텍스트 편집기에서 잘 보이게 BOM이 붙은 UTF-8로 넣는다
TARGETS = {
    "Windows": ("start.bat", "READ_ME_FIRST.txt", "\r\n"),
    "Mac": ("start.command", "READ_ME_FIRST-mac.txt", "\n"),
}
SKIP_DIRS = {"__pycache__", "static", "static.tmp"}  # static은 static.zip을 처음 실행할 때 푼다
WITH_MODEL = "--with-model" in sys.argv
FIXED_NAMES = "--fixed-names" in sys.argv
# 시작 안내: 공개 저장소에서는 README.md가 공개용 소개글이고 원래 README.md는 MANUAL.md다(tools/publish.py)
_LAYOUT = json.loads((ROOT / "paperlens" / "models" / "layout.json").read_text(encoding="utf-8"))
MODEL = _LAYOUT["models"][_LAYOUT["default"]]["file"]
README = ROOT / "MANUAL.md" if (ROOT / "MANUAL.md").is_file() else ROOT / "README.md"
sys.path.insert(0, str(ROOT / "tools" / "dev"))
from build import WORK, build_static_zip  # noqa: E402


def app_files():
    yield from sorted(p.relative_to(ROOT) for p in (ROOT / "docs" / "manual").glob("*.md"))
    for p in sorted([*(ROOT / "paperlens").rglob("*"), *(ROOT / "browser-extension").rglob("*")]):
        rel = p.relative_to(ROOT)
        if p.is_file() and not SKIP_DIRS.intersection(rel.parts) and p.name != "README.md" and p.suffix != ".pyc" and rel.as_posix() != "paperlens/static.zip" and (WITH_MODEL or p.suffix != ".onnx"):
            yield rel


# 배포판 화면: 레이아웃 신고('이상해요'·'신고')를 뺀 빌드(내 앱의 paperlens\static.zip은 그대로 둔다)
RELEASE_STATIC = WORK / "build" / "release-static.zip"
RELEASE_STATIC.parent.mkdir(parents=True, exist_ok=True)
print("배포판 화면 빌드:", build_static_zip(RELEASE_STATIC, {"VITE_PL_REPORTS": "0"}))
with zipfile.ZipFile(RELEASE_STATIC) as s:
    js = b"".join(s.read(n) for n in s.namelist() if n.startswith("assets/index-") and n.endswith(".js"))
# 신고 단추의 글자는 언어 사전에 늘 남아 있어 글자를 찾아서는 알 수 없다. 스위치(release.REPORTS)가 '꺼짐'으로 빌드됐는지를 본다
assert re.search(rb"VITE_PL_REPORTS:[\"'`]0[\"'`]", js) and re.search(rb"\.VITE_PL_REPORTS!==[\"'`]0[\"'`]", js), "배포판 화면의 신고 스위치가 꺼지지 않았습니다"

DIST.mkdir(exist_ok=True)
stamp = time.strftime("%Y%m%d-%H%M")
for target, (launcher, guide_name, eol) in TARGETS.items():
    out = DIST / (f"PaperLens-{target}.zip" if FIXED_NAMES else f"PaperLens-{target}-{stamp}.zip")
    guide = (ROOT / "tools" / guide_name).read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", eol)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("PaperLens/READ_ME_FIRST.txt", "﻿" + guide)
        for rel in [Path(launcher)] + [Path(f) for f in FILES] + list(app_files()):
            if rel.suffix == ".command":
                # 맥: 압축을 풀었을 때 두 번 클릭으로 실행되도록 실행 권한(755)을 붙인다. 줄바꿈은 LF여야 한다
                data = (ROOT / rel).read_bytes()
                if b"\r" in data:
                    sys.exit(f"{rel}의 줄바꿈이 CRLF입니다. LF로 저장해 주세요(맥에서 실행되지 않음).")
                info = zipfile.ZipInfo("PaperLens/" + rel.as_posix(), time.localtime((ROOT / rel).stat().st_mtime)[:6])
                info.create_system = 3  # 유닉스에서 만든 것으로 적어야 맥 '압축 풀기'가 아래 권한을 따른다
                info.external_attr = 0o100755 << 16
                z.writestr(info, data, zipfile.ZIP_DEFLATED)
            else:
                z.write(ROOT / rel, "PaperLens/" + rel.as_posix())
        # 화면과 시작 안내는 저장소마다 있는 자리가 달라 따로 넣는다(공개 저장소에는 paperlens\static.zip이 없다)
        z.write(RELEASE_STATIC, "PaperLens/paperlens/static.zip")
        z.write(README, "PaperLens/README.md")
        names = z.namelist()
    assert not any(n.startswith(("PaperLens/data/", "PaperLens/.venv/")) for n in names)
    assert WITH_MODEL or not any(n.endswith(".onnx") for n in names)
    assert not WITH_MODEL or "PaperLens/paperlens/models/" + MODEL in names, f"모델 파일이 없습니다: paperlens\\models\\{MODEL}"
    with zipfile.ZipFile(out) as z, zipfile.ZipFile(io.BytesIO(z.read("PaperLens/paperlens/static.zip"))) as screen:
        assert {"index.html", "pdfjs/wasm/openjpeg.wasm"} <= set(screen.namelist()), "zip에 화면이 빠졌습니다"
        assert "## 켜는 법" in z.read("PaperLens/README.md").decode("utf-8-sig"), "시작 안내가 아닌 README.md가 들어갔습니다"
    print(f"만듦: {out}  ({len(names)}개 파일, {out.stat().st_size / 1e6:.1f}MB)")
