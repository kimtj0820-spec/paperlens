"""tests/의 시험 하나를 진짜 AI와 바깥 인터넷을 막은 채 돌린다(시험 파일은 고치지 않는다).

사용: .venv\\Scripts\\python.exe tools\\dev\\check\\run_test.py tests\\test_….py
시험이 스스로 끼운 가짜 답은 그 위에서 그대로 듣는다. 가짜를 빠뜨려 정말 나가려 하면 여기서 막히고,
앱이나 시험이 그 오류를 삼켜 끝에 ok가 찍혀도 실패(끝난 값 1)로 끝난다.
shortcut: 시험이 따로 띄우는 다른 파이썬에는 막기가 없다. 지금은 AI를 부르지 않는 dryrun_reanalyze.py(test_layout_model)뿐이다. AI를 부르는 것을 띄우게 되면 거기서도 install한다.
"""

import runpy
import sys
import time
import traceback
from asyncio import base_events, events
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import fake_ai  # noqa: E402
import nosync  # noqa: E402


def steady_clock() -> None:
    """asyncio의 시계에서 코드가 도는(막혀 있는) 시간을 뺀다. 시험은 가짜 AI의 차례를 asyncio.sleep(0.01) 같은 짧은 쉼으로 정하는데,
    디스크가 바쁘면 파일 하나 읽는 데 수백 ms가 걸려 그 사이 쉼이 끝난 것이 되어 차례가 뒤집힌다. 판정은 그대로다."""
    run = events.Handle._run

    def _run(self):
        loop, t = self._loop, time.monotonic()
        loop._pl_at = t
        try:
            run(self)
        finally:
            loop._pl_lost = getattr(loop, "_pl_lost", 0.0) + time.monotonic() - t
            loop._pl_at = None

    def now(self):  # 코드가 도는 동안에는 멈춰 있다
        return (getattr(self, "_pl_at", None) or time.monotonic()) - getattr(self, "_pl_lost", 0.0)

    events.Handle._run = _run
    base_events.BaseEventLoop.time = now


if __name__ == "__main__":
    fake_ai.install(answer=False, strict=True)
    nosync.install()
    steady_clock()
    sys.argv = sys.argv[1:]
    sys.path[0] = str(Path(sys.argv[0]).resolve().parent)
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    finally:
        if fake_ai.leaks:
            if sys.exception():
                traceback.print_exc()  # 시험이 멈춘 자리도 함께
            sys.exit(f"실패: 가짜로 바꾸지 않은 진짜 AI·바깥 접속 {len(fake_ai.leaks)}번: {fake_ai.leaks[0]}")
