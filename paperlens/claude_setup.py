"""start.bat(맥은 start.command)으로 켤 때 Claude Code 준비를 돕는다: 없으면 설치하고, 로그인이 안 되어 있으면 로그인한다.

실행: python -m paperlens.claude_setup  (start.bat을 더블클릭했을 때 PaperLens를 켜기 직전에 부른다. PDF 열기로 켤 때는 부르지 않음)
설치판은 설치 마지막 화면과 설정 → AI 연결의 단추가 새 콘솔로 띄운다. 그때는 이미 준비되어 있어도 그렇다고 알리고, Enter를 누를 때까지 창을 닫지 않는다.
- 이미 설치·로그인되어 있으면 아무것도 묻지 않는다(로그인 확인은 1초 안쪽).
- 묻는 말에 N을 누르면 이번에는 건너뛴다. PDF 보기는 그대로 되고 번역·요약·질문만 안 된다. 다음에 켤 때 또 묻는다.
- 설치는 공식 명령(irm https://claude.ai/install.ps1 | iex, 맥은 install.sh)을 이 창의 권한 그대로 실행한다.
  관리자 PowerShell에서 따로 설치하면 다른 계정 폴더에 깔려 PaperLens가 찾지 못하는 일이 있었다.
"""

from __future__ import annotations

import subprocess
import sys

from . import config
from .ai import cc_engine

IS_WIN = sys.platform.startswith("win")
INSTALL_CMD = "irm https://claude.ai/install.ps1 | iex"
INSTALL_CMD_MAC = "curl -fsSL https://claude.ai/install.sh | bash"
LAUNCHER = "start.bat" if IS_WIN else "start.command"
PAD = " " * 12
if config.INSTALLED:
    LATER = "건너뜁니다. PaperLens의 설정 → AI 연결에서 이 창을 다시 열 수 있습니다."
    RETRY = "PaperLens의 설정 → AI 연결에서 이 창을 다시 열어 주세요."
else:
    LATER = f"건너뜁니다. 다음에 {LAUNCHER}을 켜면 다시 물어봅니다."
    RETRY = f"{LAUNCHER}을 다시 켜 주세요."


def ask(question: str) -> bool:
    """Enter만 눌러도 '예'. 한글 입력 상태에서 Y 자리를 누른 'ㅛ'도 '예'로 본다."""
    try:
        ans = input(f"{PAD}{question} [Y/n] ").strip().lower()
    except EOFError:
        return False
    return ans in ("", "y", "yes", "ㅛ")


def logged_in(exe: str) -> bool:
    try:
        code, out, _ = cc_engine._run_quick(exe, ["auth", "status"], timeout=30)
    except Exception:
        return True  # 확인하지 못하면 묻지 않는다(설정 화면에서 다시 확인할 수 있다)
    info = cc_engine._parse_json_obj(out)
    return bool(info.get("loggedIn")) if info is not None else code == 0


def main() -> None:
    if not (IS_WIN or sys.platform == "darwin") or not sys.stdin.isatty():
        return
    settings = config.load_settings()
    if settings.get("engine") != "claude_code":  # API 키 방식을 고른 사람에게는 묻지 않는다
        if config.INSTALLED:
            print("[PaperLens] 지금은 API 키로 연결되어 있어 Claude Code가 필요 없습니다.")
        return
    custom = (settings.get("claudeCode") or {}).get("path", "")
    exe = cc_engine.find_claude(custom)
    if not exe:
        print()
        print("[PaperLens] 번역·요약·질문에 쓰는 Claude Code가 이 컴퓨터에 없습니다.")
        print(f"{PAD}공식 설치 명령으로 지금 설치할 수 있습니다(1~2분, 관리자 권한 필요 없음).")
        if not ask("지금 설치할까요?"):
            print(PAD + LATER)
            return
        if IS_WIN:
            subprocess.run(["powershell.exe", "-NoProfile", "-Command", INSTALL_CMD])
        else:
            subprocess.run(["/bin/bash", "-c", INSTALL_CMD_MAC])
        exe = cc_engine.find_claude(custom)
        if not exe:
            print("[PaperLens] 설치한 Claude Code를 찾지 못했습니다. 위에 오류가 있으면 인터넷 연결과 백신 프로그램을 확인하고")
            print(f"{PAD}{RETRY} 직접 설치하는 방법은 docs/manual/ai-connection.md에 있습니다.")
            return
        print(f"[PaperLens] 설치를 확인했습니다: {exe}")
    if logged_in(exe):
        if config.INSTALLED:
            print("[PaperLens] Claude Code가 준비되어 있습니다. 번역·요약·질문을 바로 쓸 수 있습니다.")
        return
    print()
    print("[PaperLens] Claude Code에 아직 로그인하지 않았습니다.")
    print(f"{PAD}브라우저가 열리면 본인 Claude 계정(Pro/Max)으로 로그인하세요.")
    paste = "마우스 오른쪽 클릭으로" if IS_WIN else "Cmd+V로"
    print(f"{PAD}이 창에 승인 코드를 붙여 넣으라고 나오면 {paste} 붙여 넣고 Enter를 누릅니다.")
    if not ask("지금 로그인할까요?"):
        print(PAD + LATER)
        return
    subprocess.run(cc_engine._argv(exe, ["auth", "login", "--claudeai"]), env=cc_engine.clean_env())
    if logged_in(exe):
        print("[PaperLens] 로그인되었습니다.")
    else:
        print("[PaperLens] 로그인을 확인하지 못했습니다. PaperLens의 설정 → AI 연결 방식에서 다시 확인해 주세요.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:  # 준비를 돕는 단계라 실패해도 PaperLens는 그대로 켠다
        print(f"[PaperLens] Claude Code 확인을 건너뜁니다: {e}")
    if config.INSTALLED and sys.stdin.isatty():  # 이 창은 이 프로그램만의 것이라 끝나면 바로 닫힌다
        try:
            input("\n이 창을 닫으려면 Enter를 누르세요. ")
        except (EOFError, KeyboardInterrupt):
            pass
