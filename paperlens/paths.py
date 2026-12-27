"""앱 폴더와 자료 폴더가 어디인지. config.py와 open_pdf.pyw(앱 패키지를 불러오지 않는다)가 함께 쓰므로 표준 라이브러리만 쓴다.

설치판(윈도우 설치 파일로 깐 것)은 앱 폴더에 빈 표시 파일 installed가 있다. 설치 폴더는 업데이트·제거 때 통째로 바뀌므로 자료를 밖에 둔다.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent


def is_installed(root: Path) -> bool:
    return (root / "installed").exists()


def data_dir(root: Path) -> Path:
    """PAPERLENS_DATA_DIR > 설치판이면 %LOCALAPPDATA%\\PaperLens\\data > 앱 폴더의 data"""
    if env := os.environ.get("PAPERLENS_DATA_DIR"):
        return Path(env).resolve()
    if is_installed(root):
        local = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return (Path(local) / "PaperLens" / "data").resolve()
    return (root / "data").resolve()


INSTALLED = is_installed(ROOT_DIR)
DATA_DIR = data_dir(ROOT_DIR)
