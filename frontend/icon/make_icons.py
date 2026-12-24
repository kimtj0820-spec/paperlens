"""앱 아이콘 넣기: 로고 키트(paperlens-logo.zip을 푼 폴더의 kit)에서 앱이 쓰는 파일을 제자리에 복사한다.

실행: .venv\\Scripts\\python.exe frontend\\icon\\make_icons.py <kit 폴더>
- 키트의 PNG·ICO는 키트에서 만든 그대로 쓴다. 사용 규칙은 LOGO-GUIDE.md(키트의 README).
- 크롬 앱(PWA) 아이콘은 사용자 요청으로 배경(타일) 없는 심볼이다: 키트의 web/icon-*.png는 하늘색 타일이 있어 쓰지 않고,
  512는 png/paperlens-symbol.png(1024)를 반으로 줄이고, 192는 svg/paperlens-symbol.svg를 그리고, 32·48은 작은 크기용 favicon을 쓴다.
  아이폰 홈 화면(apple-touch-icon)과 안드로이드(maskable)는 배경이 있어야 해서 키트 것 그대로.
- 이 폴더의 SVG는 원본 보관용: paperlens-symbol(48px 이상), paperlens-symbol-small(16~47px), 각각 -dark(어두운 배경).
  앱 왼쪽 위 로고(src/shared/icons.tsx의 Mark)는 paperlens-symbol-small을 옮겨 그린 것이다.
- 복사한 뒤 index.html·manifest.json의 아이콘 주소 뒤 ?v= 를 올린다(브라우저가 예전 아이콘을 보관하고 있을 수 있다)
"""
import shutil
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
ICONS = HERE.parent / "public" / "icons"
APP = HERE.parents[1] / "paperlens"

kit = Path(sys.argv[1]).resolve()

# 크롬 앱(PWA, 윈도우 바탕화면·작업 표시줄): 배경 없는 심볼
big = pymupdf.Pixmap(str(kit / "png/paperlens-symbol.png"))
assert big.width == 1024 and big.alpha
big.shrink(1)
big.save(str(ICONS / "icon-512.png"))
svg = pymupdf.open(stream=(kit / "svg/paperlens-symbol.svg").read_bytes(), filetype="svg")[0]
svg.get_pixmap(matrix=pymupdf.Matrix(192 / svg.rect.width, 192 / svg.rect.width), alpha=True).save(str(ICONS / "icon-192.png"))

copies = {
    kit / "icons/web/favicon-32.png": ICONS / "icon-32.png",  # 크롬 앱의 작은 크기(작은 크기용 그림)
    kit / "icons/web/favicon-48.png": ICONS / "icon-48.png",
    kit / "icons/web/maskable-512.png": ICONS / "maskable-512.png",  # 안드로이드 등 모양을 깎는 곳
    kit / "icons/web/apple-touch-icon.png": ICONS / "apple-touch-icon.png",  # 아이폰 홈 화면(배경 채움)
    kit / "icons/web/favicon.ico": ICONS / "favicon.ico",  # 브라우저 탭
    kit / "icons/web/favicon.svg": ICONS / "favicon.svg",
    kit / "icons/app/paperlens.ico": APP / "paperlens.ico",  # 윈도우 바로 가기·'PaperLens로 열기'
}
for name in ("paperlens-symbol", "paperlens-symbol-dark", "paperlens-symbol-small", "paperlens-symbol-small-dark"):
    copies[kit / "svg" / f"{name}.svg"] = HERE / f"{name}.svg"
copies[kit / "README.md"] = HERE / "LOGO-GUIDE.md"
for src, dst in copies.items():
    shutil.copyfile(src, dst)
print("만듦: icon-512.png, icon-192.png / 복사함:", ", ".join(d.name for d in copies.values()))
