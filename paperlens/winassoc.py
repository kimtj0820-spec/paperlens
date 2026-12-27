"""윈도우 파일 탐색기에서 PDF를 PaperLens로 열 수 있게 등록한다(현재 사용자만, 관리자 권한 필요 없음).

등록하는 것(모두 HKEY_CURRENT_USER 아래):
- Software\\Classes\\PaperLens.PDF        : 'PaperLens로 PDF 열기' 동작(ProgID). 이름·아이콘·실행 명령.
- Software\\Classes\\.pdf\\OpenWithProgids : 위 ProgID를 PDF의 '연결 프로그램' 목록에 올린다.
- Software\\Classes\\SystemFileAssociations\\.pdf\\shell\\PaperLens.Open : 오른쪽 클릭 메뉴의 'PaperLens로 열기'.
- Software\\PaperLens\\Capabilities + Software\\RegisteredApplications : 윈도우 설정 > 기본 앱 목록에 PaperLens가 보이게.

PDF의 '기본 앱'은 윈도우가 프로그램이 직접 바꾸지 못하게 막아 두었으므로, 사용자가
'연결 프로그램 → 항상' 또는 설정 > 기본 앱에서 직접 고른다. 여기서는 고를 수 있게만 해 둔다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import config
from .i18n import msg as _msg

PROGID = "PaperLens.PDF"
APP_NAME = "PaperLens"
VERB_KEY = r"Software\Classes\SystemFileAssociations\.pdf\shell\PaperLens.Open"
PROGID_KEY = rf"Software\Classes\{PROGID}"
OPENWITH_KEY = r"Software\Classes\.pdf\OpenWithProgids"
CAPS_KEY = r"Software\PaperLens\Capabilities"
APP_KEY = r"Software\PaperLens"
REGAPPS_KEY = r"Software\RegisteredApplications"
USERCHOICE_KEYS = (
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.pdf\UserChoiceLatest",
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.pdf\UserChoice",
)

SUPPORTED = sys.platform == "win32"


def launcher_script() -> Path:
    return config.APP_DIR / "open_pdf.pyw"


def icon_path() -> Path:
    return config.APP_DIR / "paperlens.ico"


def pythonw_path() -> Path | None:
    """창 없이 실행하는 파이썬(pythonw.exe). 앱의 .venv 것을 쓴다. 설치판은 .venv가 없고 함께 깔린 파이썬(지금 도는 것)을 쓴다."""
    if config.INSTALLED:
        pw = Path(sys.executable).resolve().with_name("pythonw.exe")
        return pw if pw.exists() else None
    cands = [config.ROOT_DIR / ".venv" / "Scripts" / "pythonw.exe", Path(sys.executable).with_name("pythonw.exe")]
    for c in cands:
        if c.exists():
            return c
    return None


def expected_command() -> str | None:
    pw = pythonw_path()
    if not pw:
        return None
    return f'"{pw}" "{launcher_script()}" "%1"'


# ---------------------------------------------------------------------------
# 레지스트리 도우미
# ---------------------------------------------------------------------------


def _winreg():
    import winreg  # 윈도우에서만 있다

    return winreg


def _read(path: str, name: str = "") -> str | None:
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            v, _t = winreg.QueryValueEx(k, name)
            return v if isinstance(v, str) else None
    except OSError:
        return None


def _set(path: str, values: dict[str, str]) -> None:
    winreg = _winreg()
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as k:
        for name, val in values.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)


def _delete_tree(path: str) -> None:
    """키와 그 아래를 모두 지운다(없으면 그냥 넘어간다)."""
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            subs = []
            i = 0
            while True:
                try:
                    subs.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
        for s in subs:
            _delete_tree(path + "\\" + s)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass


def _delete_value(path: str, name: str) -> None:
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def _notify_shell() -> None:
    """탐색기에 파일 연결이 바뀌었다고 알린다(바로 반영되게)."""
    try:
        import ctypes

        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 상태 / 등록 / 해제
# ---------------------------------------------------------------------------


def status() -> dict:
    if not SUPPORTED:
        return {"supported": False}
    cmd = _read(PROGID_KEY + r"\shell\open\command")
    expected = expected_command()
    registered = cmd is not None
    default_progid = None
    for k in USERCHOICE_KEYS:
        default_progid = _read(k, "ProgId")
        if default_progid:
            break
    return {
        "supported": True,
        "registered": registered,
        # 앱 폴더를 옮기면 등록된 명령이 옛 경로를 가리킨다 → 다시 연결하면 고쳐진다
        "outdated": bool(registered and expected and cmd != expected),
        "isDefault": default_progid == PROGID,
        "defaultProgId": default_progid,
        "ready": bool(expected and launcher_script().exists()),
    }


def registered_here() -> bool:
    """등록된 명령이 이 앱 폴더를 가리키는가(다른 폴더의 PaperLens가 등록한 것이면 아니다)"""
    cmd, mine = _read(PROGID_KEY + r"\shell\open\command"), expected_command()
    return bool(cmd and mine and cmd.casefold() == mine.casefold())


def install() -> dict:
    if not SUPPORTED:
        raise RuntimeError(_msg("winassoc.windows_only"))
    cmd = expected_command()
    if not cmd:
        raise RuntimeError(_msg("winassoc.no_pythonw_installed" if config.INSTALLED else "winassoc.no_pythonw"))
    if not launcher_script().exists():
        raise RuntimeError(_msg("winassoc.no_launcher", path=launcher_script()))
    ico = str(icon_path())
    # 1) PDF를 여는 동작(ProgID): 기본 앱으로 고르면 PDF 파일의 종류 이름·아이콘도 이것을 쓴다(이름은 설치할 때의 화면 언어로)
    _set(PROGID_KEY, {"": _msg("winassoc.pdf_document")})
    _set(PROGID_KEY + r"\DefaultIcon", {"": f"{ico},0"})
    _set(
        PROGID_KEY + r"\Application",
        {
            "ApplicationName": APP_NAME,
            "ApplicationIcon": f"{ico},0",
            "ApplicationDescription": _msg("winassoc.app_description"),
            "ApplicationCompany": APP_NAME,
        },
    )
    _set(PROGID_KEY + r"\shell", {"": "open"})
    _set(PROGID_KEY + r"\shell\open", {"FriendlyAppName": APP_NAME})
    _set(PROGID_KEY + r"\shell\open\command", {"": cmd})
    # 2) PDF의 '연결 프로그램' 목록에 올리기
    _set(OPENWITH_KEY, {PROGID: ""})
    # 3) 오른쪽 클릭 메뉴(윈도우 11에서는 '더 많은 옵션 표시' 안)
    _set(VERB_KEY, {"": _msg("winassoc.open_with"), "Icon": f"{ico},0"})
    _set(VERB_KEY + r"\command", {"": cmd})
    # 4) 설정 > 기본 앱 목록에 PaperLens 올리기
    _set(
        CAPS_KEY,
        {
            "ApplicationName": APP_NAME,
            "ApplicationDescription": _msg("winassoc.app_description"),
            "ApplicationIcon": f"{ico},0",
        },
    )
    _set(CAPS_KEY + r"\FileAssociations", {".pdf": PROGID})
    _set(REGAPPS_KEY, {APP_NAME: CAPS_KEY})
    _notify_shell()
    return status()


def uninstall() -> dict:
    if not SUPPORTED:
        raise RuntimeError(_msg("winassoc.windows_only"))
    _delete_value(OPENWITH_KEY, PROGID)
    _delete_tree(VERB_KEY)
    _delete_value(REGAPPS_KEY, APP_NAME)
    _delete_tree(APP_KEY)
    _delete_tree(PROGID_KEY)
    _notify_shell()
    return status()


def open_default_apps() -> None:
    """윈도우 설정 > 기본 앱 > PaperLens 화면을 연다(윈도우 11). 안 되는 버전에서는 기본 앱 화면이 열린다."""
    if not SUPPORTED:
        raise RuntimeError(_msg("winassoc.windows_only"))
    os.startfile("ms-settings:defaultapps?registeredAppUser=" + APP_NAME)  # type: ignore[attr-defined]
