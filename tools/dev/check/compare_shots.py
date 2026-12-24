"""두 사진 묶음을 점 하나까지 견준다(봐주는 값 없음). 다르면 다른 점의 수를 알리고 차이 그림을 <이번>\\diff\\에 남긴다(다른 점은 빨강, 나머지는 흐리게).

사용: compare_shots.py <기준 폴더> <이번 폴더> [--partial]   --partial: 이번에 찍은 것만 견준다
"""

import sys
from pathlib import Path

import numpy as np
import pymupdf


def pixels(p: Path) -> np.ndarray:
    x = pymupdf.Pixmap(str(p))
    if x.alpha:
        x = pymupdf.Pixmap(x, 0)
    return np.frombuffer(x.samples, np.uint8).reshape(x.h, x.w, x.n)


def compare_shots(base: Path, run: Path, partial: bool = False) -> tuple[bool, list[str]]:
    """(통과, 알림 줄)"""
    a, b = ({p.name for p in d.glob("*.png")} for d in (base, run))
    lines = [f"기준에 없음: {n}" for n in sorted(b - a)] + ([] if partial else [f"이번에 없음: {n}" for n in sorted(a - b)])
    if not a or not b:
        lines.append(f"견줄 것이 없음: {base} {len(a)}장, {run} {len(b)}장")
    for old in (run / "diff").glob("*.png"):
        old.unlink()
    for n in sorted(a & b):
        if (base / n).read_bytes() == (run / n).read_bytes():
            continue
        x, y = pixels(base / n), pixels(run / n)
        if x.shape != y.shape:
            lines.append(f"{n}: 크기가 다름 {x.shape[1]}×{x.shape[0]} → {y.shape[1]}×{y.shape[0]}")
            continue
        diff = (x != y).any(axis=2)
        if not (count := int(diff.sum())):
            continue
        rows, cols = np.where(diff.any(axis=1))[0], np.where(diff.any(axis=0))[0]
        out = (255 - (255 - y.astype(np.uint16)) // 4).astype(np.uint8)
        out[diff] = (220, 0, 0)
        (run / "diff").mkdir(exist_ok=True)
        pymupdf.Pixmap(pymupdf.csRGB, y.shape[1], y.shape[0], out.tobytes(), False).save(run / "diff" / n)
        lines.append(f"{n}: 점 {count}개가 다름 (가로 {cols[0]}~{cols[-1]}, 세로 {rows[0]}~{rows[-1]})")
    return not lines, lines or [f"{len(b)}장 모두 점까지 같음"]


if __name__ == "__main__":
    ok, out = compare_shots(Path(sys.argv[1]), Path(sys.argv[2]), "--partial" in sys.argv)
    print("\n".join(out[:60] + [f"… 그 밖에 {len(out) - 60}줄"] * (len(out) > 60)))
    sys.exit(not ok)
