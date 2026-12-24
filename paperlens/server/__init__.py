"""PaperLens 로컬 서버 (FastAPI). 127.0.0.1에서만 열린다. 앱을 만드는 곳은 main.py, 화면이 부르는 주소는 routes/."""

from .main import app

__all__ = ["app"]
