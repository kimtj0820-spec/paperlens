"""공개 저장소(https://github.com/kimtj0820-spec/paperlens)로 내보내기. 이 저장소는 비공개 그대로 두고, 공개해도 되는 파일만
새 저장소에 커밋한다(비공개 저장소의 기록은 나가지 않는다). 파이썬 기본 기능과 git만 쓴다.

실행: .venv\\Scripts\\python.exe tools\\publish.py [--push] [--out <폴더>]
- 내보낼 폴더: 기본 ..\\PaperLens_work\\public (공개 저장소를 clone한 폴더. 없으면 clone하고, 빈 저장소면 새로 만든다)
- 고르는 법: git이 관리하는 파일(git ls-files)만 본다 → data\\, .venv, .env, 내 설정처럼 git 밖에 있는 것은 처음부터 빠진다.
  그중 EXCLUDE에 맞는 것을 빼고, tools\\public\\의 파일을 맨 위에 덮는다(README.md는 공개용으로, 원래 README.md는 MANUAL.md로).
  사용 설명서(docs\\manual\\)와 폴더마다의 README.md는 같은 자리로 나가고, docs\\private\\는 EXCLUDE로 빠진다.
- 내보내기 전에 모든 파일에서 API 키·개인 키 모양과 이 PC의 사용자 이름·git 이메일을 찾아, 하나라도 있으면 멈춘다.
- 커밋까지만 하고, --push를 주면 origin main으로 올린다. 비공개 저장소에 커밋하지 않은 변경이 있으면 멈춘다(내보낸 것 = 커밋한 것).
"""

import argparse
import fnmatch
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/kimtj0820-spec/paperlens.git"
# 공개 커밋의 작성자: 개인 이메일 대신 GitHub noreply 주소(공개 저장소의 커밋 기록은 누구나 본다)
AUTHOR = ["-c", "user.name=kimtj0820-spec", "-c", "user.email=344159711+kimtj0820-spec@users.noreply.github.com"]
DEFAULT_OUT = ROOT.parent / "PaperLens_work" / "public"
OVERLAY = "tools/public/"  # 공개 저장소에만 있는 파일(맨 위에 덮어씀)

EXCLUDE = [
    # 개발 기록·내부 계획·Claude Code 작업 설정
    "HANDOFF.md", "CLAUDE.md", "PLAN-*.md", "docs/private/*", ".claude/*", ".mcp.json", "graphify-out/*",
    # 내 사용량 자료, 내 레이아웃 정답 폴더로 내보내는 도구
    "cost_analysis/*", "tools/dev/export_reports.py",
    # 화면 빌드 결과(설치판은 Releases zip, 체험판 서버는 Dockerfile이 빌드한다)
    "paperlens/static.zip",
    # 사용자 자료·비밀값(git 밖에 있어야 하지만, 실수로 들어가도 나가지 않게)
    "data/*", ".env", ".env.*", "*.dpapi", "*.db", "*.onnx", "*.pem", "*.key", "settings.json", "settings.local.json",
]
SECRETS = [
    (r"sk-ant-[A-Za-z0-9_-]{20,}", "Anthropic API 키"),
    (r"AIza[0-9A-Za-z_-]{35}", "Google API 키"),
    (r"gh[pousr]_[A-Za-z0-9]{36}", "GitHub 토큰"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "개인 키"),
    (r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.", "JWT 토큰"),
]


def git(*args, cwd=ROOT, check=True) -> str:
    r = subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        sys.exit(f"git {' '.join(args)} 실패:\n{r.stderr.strip()}")
    return r.stdout


def excluded(rel: str) -> bool:
    return rel.startswith(OVERLAY) or any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(rel.rsplit("/", 1)[-1], p) for p in EXCLUDE)


def personal_patterns() -> list:
    """이 PC의 사용자 이름이 든 경로와 git 이메일. 값을 이 파일에 적지 않고 실행할 때 읽는다(이 파일도 공개되므로)."""
    out = [(r"(?i)(?:Users|home)[\\/]+" + re.escape(Path.home().name) + r"(?![A-Za-z0-9])", "이 PC의 사용자 폴더 경로")]
    for key in ("user.email",):
        if v := git("config", key, check=False).strip():
            out.append((re.escape(v), f"git {key}"))
    return out


def files() -> dict:
    """공개 저장소에 들어갈 {경로: 바이트}."""
    picked = {rel: (ROOT / rel).read_bytes() for rel in git("ls-files", "-z").split("\0") if rel and not excluded(rel) and (ROOT / rel).is_file()}
    picked["MANUAL.md"] = picked.pop("README.md")  # 시작 안내(한국어). 자세한 설명서는 docs/manual/
    for p in sorted((ROOT / OVERLAY).rglob("*")):
        if p.is_file():
            picked[p.relative_to(ROOT / OVERLAY).as_posix()] = p.read_bytes()
    return picked


def scan(picked: dict) -> list:
    pats = [(re.compile(p), why) for p, why in SECRETS + personal_patterns()]
    hits = []
    for rel, data in picked.items():
        text = data.decode("utf-8", "ignore")
        for rx, why in pats:
            if m := rx.search(text):
                line = text.count("\n", 0, m.start()) + 1
                hits.append(f"  {rel}:{line}  {why}")  # 찾은 값은 화면에 찍지 않는다
    return hits


def prepare(out: Path) -> None:
    """out을 공개 저장소의 main으로 맞춘다. 엉뚱한 폴더를 비우지 않게, 공개 저장소가 아닌 폴더면 멈춘다."""
    if (out / ".git").exists():
        if git("remote", "get-url", "origin", cwd=out, check=False).strip() != REPO_URL:
            sys.exit(f"{out}의 origin이 {REPO_URL}이 아닙니다. 다른 폴더를 --out으로 주세요.")
        if git("status", "--porcelain", cwd=out).strip():
            sys.exit(f"{out}에 커밋하지 않은 변경이 있습니다. 확인한 뒤 다시 실행하세요.")
        git("pull", "--ff-only", cwd=out, check=False)  # 빈 저장소면 받을 것이 없어 실패해도 된다
    elif out.exists() and any(out.iterdir()):
        sys.exit(f"{out}은 비어 있지 않은 git 밖 폴더입니다. 빈 폴더나 공개 저장소를 clone한 폴더를 주세요.")
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["git", "clone", REPO_URL, str(out)], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            print(f"clone 실패(인터넷·저장소 확인): 새 저장소로 만듭니다.\n{r.stderr.strip()}")
            out.mkdir(parents=True, exist_ok=True)
            git("init", cwd=out)
            git("remote", "add", "origin", REPO_URL, cwd=out)
    if not git("rev-parse", "--verify", "-q", "HEAD", cwd=out, check=False).strip():
        git("symbolic-ref", "HEAD", "refs/heads/main", cwd=out)  # 빈 저장소: 첫 커밋을 main에(설치된 git의 기본 이름과 상관없이)


def main() -> None:
    ap = argparse.ArgumentParser(description="공개 저장소로 내보내기")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"공개 저장소 폴더(기본 {DEFAULT_OUT})")
    ap.add_argument("--push", action="store_true", help="커밋한 뒤 origin main으로 올린다")
    ap.add_argument("-m", "--message", default="", help="공개 커밋 메시지(기본: 'PaperLens 업데이트 <날짜>')")
    args = ap.parse_args()
    out = args.out.resolve()
    if out == ROOT or ROOT in out.parents:
        sys.exit("내보낼 폴더는 이 저장소 밖이어야 합니다.")

    if git("status", "--porcelain").strip():
        sys.exit("비공개 저장소에 커밋하지 않은 변경이 있습니다. 먼저 커밋하세요(내보내는 것 = 커밋한 것).")
    picked = files()
    if hits := scan(picked):
        sys.exit("공개하면 안 될 것 같은 내용이 있어 멈췄습니다(값은 표시하지 않음):\n" + "\n".join(hits))

    prepare(out)
    for p in out.iterdir():  # .git만 남기고 비운 뒤 새로 쓴다(지운 파일도 공개 저장소에서 지워지게)
        if p.name != ".git":
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    for rel, data in picked.items():
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)  # 바이트 그대로(파일마다 다른 줄 끝을 지킨다. start.command는 LF)

    git("add", "-A", cwd=out)
    changed = git("status", "--porcelain", cwd=out).splitlines()
    print(f"공개 파일 {len(picked)}개 → {out}")
    if not changed:
        print("바뀐 것이 없습니다.")
    else:
        print(f"바뀐 파일 {len(changed)}개:\n" + "\n".join("  " + c for c in changed[:40]) + ("\n  …" if len(changed) > 40 else ""))
        # 비공개 저장소의 커밋 제목은 옮기지 않는다(논문 제목 같은 내 자료 이름이 들어 있을 수 있음)
        git(*AUTHOR, "commit", "-q", "-m", args.message or f"PaperLens 업데이트 {time.strftime('%Y-%m-%d')}", cwd=out)
        print("공개 저장소에 커밋했습니다.")
    if args.push:
        git("push", "-u", "origin", "main", cwd=out)
        print("올렸습니다:", REPO_URL)
    elif changed:
        print(f"올리려면: git -C \"{out}\" push -u origin main   (또는 --push를 붙여 다시 실행)")


if __name__ == "__main__":
    main()
