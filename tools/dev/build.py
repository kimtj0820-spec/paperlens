"""개발 도구가 함께 쓰는 것: 경로와 화면 빌드(frontend → static.zip).

작업 폴더(저장소 밖, 기본은 저장소 옆 PaperLens_work, 환경 변수 PAPERLENS_WORK로 바꿈):
  snapshots\\  data 백업·시험 복사본(snapshot_data.py)
  backups\\    배포 때 바꾸기 전 static.zip(deploy.py)
  build\\, test-app\\  빌드 결과와 시험 서버용 앱 복사본(test_server.py)
"""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
WORK = Path(os.environ.get("PAPERLENS_WORK") or ROOT.parent / "PaperLens_work")


def build_static_zip(dest_zip: Path, env: dict | None = None, out: Path = WORK / "build" / "static") -> str:
    """지금 frontend 소스로 화면을 빌드해 dest_zip(앱이 켤 때 푸는 묶음)으로 쓴다. 새 JS 파일 이름(index-….js)을 돌려준다.
    pdf.js의 글꼴·문자표·wasm은 frontend/node_modules/pdfjs-dist에서 넣는다(막 받은 저장소에는 paperlens/static이 없다). env: 빌드에 더할 환경 변수(VITE_…). out: 빌드하는 폴더"""
    shutil.rmtree(out, ignore_errors=True)
    try:
        subprocess.run(["npx", "vite", "build", "--outDir", str(out)], cwd=ROOT / "frontend", check=True, shell=True, capture_output=True, env={**os.environ, **(env or {})})
    except subprocess.CalledProcessError as e:
        sys.stderr.buffer.write(e.stdout + e.stderr)  # 안 찍으면 Actions 기록에 왜 실패했는지 안 남는다
        raise
    for name in ("cmaps", "standard_fonts", "wasm", "iccs"):  # vite.config.ts의 copyPdfjsAssets와 같은 목록
        shutil.copytree(ROOT / "frontend" / "node_modules" / "pdfjs-dist" / name, out / "pdfjs" / name, dirs_exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for p in out.rglob("*"):
            if p.is_file() and p.name != ".stamp":
                z.write(p, p.relative_to(out).as_posix())
    return next(p.name for p in (out / "assets").glob("index-*.js"))
