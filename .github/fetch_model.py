"""레이아웃 모델 받기(Actions에서): git에 없는 모델을 이 저장소의 릴리스 model-<판>에서 받아 layout.json의 SHA-256과 맞춰 본다.

실행(저장소 맨 위에서): python .github/fetch_model.py   — 값이 다르면 파일을 지우고 멈춘다.
"""

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

models = Path("paperlens/models")
conf = json.loads((models / "layout.json").read_text(encoding="utf-8"))
version = conf["default"]
name = conf["models"][version]["file"]
server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
url = f"{server}/{os.environ['GITHUB_REPOSITORY']}/releases/download/model-{version}/{name}"
print("받기:", url)
urllib.request.urlretrieve(url, models / name)
with open(models / name, "rb") as f:
    got = hashlib.file_digest(f, "sha256").hexdigest()
if got != conf["models"][version]["sha256"][name]:
    (models / name).unlink()
    sys.exit(f"{name}의 SHA-256이 layout.json과 다릅니다: {got}")
print("확인함:", name, got)
