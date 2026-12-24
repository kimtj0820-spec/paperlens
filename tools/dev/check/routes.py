"""API 목록 재기: 등록 차례대로 방식·주소·함수 이름·라우트 클래스·응답 종류·받는 값, 그리고 openapi 전체. 보통 모드와 체험판 모드.

사용: routes.py <결과 폴더>
화면 파일(paperlens/static)이 있을 때와 없을 때 서버가 다른 길을 등록하므로, 앱을 임시 폴더에 복사해 빈 화면 파일을 놓은 것(ui)과
없는 것(noui)을 따로 잰다: 작업 폴더에 화면 파일이 있든 없든 결과가 같다.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import ROOT, write_json


def dump() -> dict:
    """(따로 띄운 프로세스에서) 지금 폴더의 앱이 등록한 길들"""
    from fastapi.openapi.utils import get_openapi
    from paperlens import server

    app = server.app
    name = lambda x: f"{x.__name__}" if x is not None else None  # noqa: E731 - 모듈 이름은 옮기면 달라지므로 적지 않는다
    rows = []
    for r in app.router.routes:
        row = {"path": r.path, "methods": sorted(getattr(r, "methods", None) or []), "name": r.name, "class": name(type(r))}
        if hasattr(r, "dependant"):
            d = r.dependant
            rc = getattr(r.response_class, "value", r.response_class)
            row.update(
                handler=name(r.endpoint), response_class=name(rc), status_code=r.status_code, in_schema=r.include_in_schema,
                params={k: [[f.name, str(f.field_info), f.field_info.is_required()] for f in getattr(d, k)] for k in ("path_params", "query_params", "header_params", "cookie_params", "body_params")},
                takes_request=d.request_param_name,
            )
        elif hasattr(r, "app"):
            row["app"] = name(type(r.app))
        rows.append(row)
    return {
        "routes": rows,
        "middleware": [name(m.cls) for m in app.user_middleware],
        "exception_handlers": [name(k) if isinstance(k, type) else k for k in app.exception_handlers],
        "openapi": get_openapi(title="PaperLens", version="0", routes=app.routes),
    }


def main() -> None:
    if sys.argv[1] == "--dump":
        json.dump(dump(), sys.stdout, ensure_ascii=False)
        return
    out = Path(sys.argv[1])
    shutil.rmtree(out, ignore_errors=True)

    def one(job):
        mode, ui = job
        with tempfile.TemporaryDirectory(prefix="pl-routes-") as t:
            shutil.copytree(ROOT / "paperlens", Path(t) / "paperlens", ignore=shutil.ignore_patterns("__pycache__", "static", "static.zip", "*.onnx", "fonts"))
            if ui:
                (Path(t) / "paperlens/static").mkdir()
                (Path(t) / "paperlens/static/index.html").write_text("", encoding="utf-8")
            env = {**os.environ, "PAPERLENS_DATA_DIR": str(Path(t) / "data"), "PAPERLENS_MODE": "demo" if mode == "demo" else "", "PYTHONPATH": t, "PYTHONIOENCODING": "utf-8"}
            r = subprocess.run([sys.executable, __file__, "--dump"], cwd=t, env=env, capture_output=True, text=True, encoding="utf-8")
            if r.returncode:
                sys.exit(r.stderr)
            got = json.loads(r.stdout)
            write_json(out / f"{mode}-{'ui' if ui else 'noui'}.json", got)
            return f"{mode} {'화면 있음' if ui else '화면 없음'}: 길 {len(got['routes'])}개, openapi 주소 {len(got['openapi']['paths'])}개"

    with ThreadPoolExecutor(4) as pool:
        print("\n".join(pool.map(one, [(m, u) for m in ("app", "demo") for u in (True, False)])))


if __name__ == "__main__":
    main()
