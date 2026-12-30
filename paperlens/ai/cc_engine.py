"""Claude 구독(Claude Code) 엔진.

내 컴퓨터에 설치된 공식 Claude Code CLI를 헤드리스 모드(`claude -p`)로 호출한다.
Claude Code가 사용자의 Claude 계정(Pro/Max 구독)으로 로그인되어 있으면 사용량은 요금제 한도에서
차감되고 API 요금은 들지 않는다.

안전 장치
- `--tools ""`  : 파일 읽기·명령 실행 등 모든 도구를 끈다(글만 주고받음).
- `--safe-mode` : CLAUDE.md, 스킬, 플러그인, 훅, MCP 서버 같은 개인 설정을 불러오지 않는다
                  (인증과 모델 선택은 그대로 동작).
- `--strict-mcp-config`, `--disable-slash-commands`, `--no-session-persistence`
- 환경변수 ANTHROPIC_API_KEY 등은 지우고 실행한다(있으면 API로 과금되므로).
- 작업 폴더는 비어 있는 data/cc-workspace.

출력은 stream-json(줄 단위 JSON)으로 받아 화면에 실시간으로 보낸다.
"""

from __future__ import annotations

import asyncio
import ctypes
import json
import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator, Optional

from ..config import DATA_DIR
from ..i18n import msg as _msg

log = logging.getLogger("paperlens.cc")

# 오류 code: AI 연결 설정이 필요함(설치 안 됨, 로그인 안 됨, 구독 계정 아님, API 키 없음). 화면이 설정으로 안내한다
SETUP = "ai_setup"
# 보낸 글 탓인 오류: 한 번에 보낸 글이 너무 긺, AI가 이 내용에는 답하지 않음
TOO_LONG = "ai_too_long"
REFUSED = "ai_refused"

WORKSPACE = DATA_DIR / "cc-workspace"
PROMPTS_DIR = WORKSPACE / ".prompts"

# 이 변수들이 있으면 구독 대신 API(또는 다른 제공자)로 과금될 수 있으므로 지운다.
STRIP_ENV = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_PROFILE",
    "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_ORGANIZATION_ID",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_ANTHROPIC_AWS",
)

MODEL_ALIASES = ["sonnet", "opus", "haiku", "fable"]


def model_aliases() -> list[dict]:
    """설정 화면의 모델 목록(이름은 화면 언어로)"""
    return [{"id": m, "name": _msg(f"cc.model.{m}")} for m in MODEL_ALIASES]


# 가장 최근에 Claude Code가 알려 준 구독 한도 상태(5시간·주간 사용률). 화면에 보여 주기 위해 기억해 둔다.
LAST_RATE: dict[str, Any] = {"info": None, "at": 0.0}


def rate_summary() -> Optional[dict]:
    """최근 한도 정보를 화면용으로 정리한다(없으면 None)."""
    info = LAST_RATE.get("info")
    if not isinstance(info, dict):
        return None
    win = info.get("unifiedWindows") if isinstance(info.get("unifiedWindows"), dict) else {}

    def w(name):
        d = win.get(name) if isinstance(win.get(name), dict) else None
        if not d:
            return None
        u = d.get("utilization")
        return {"utilization": float(u) if isinstance(u, (int, float)) else None, "resetsAt": d.get("resetsAt")}

    return {
        "status": info.get("status"),
        "type": info.get("rateLimitType"),
        "resetsAt": info.get("resetsAt"),
        "fiveHour": w("five_hour"),
        "sevenDay": w("seven_day"),
        "usingOverage": bool(info.get("isUsingOverage")),
        "overageOff": info.get("overageStatus") == "rejected",
        "checkedAt": LAST_RATE.get("at"),
    }


class CCError(Exception):
    def __init__(self, message: str, fatal: bool = False, code: str = ""):
        super().__init__(message)
        self.fatal = fatal
        self.code = code


# ---------------------------------------------------------------------------
# 실행 파일 찾기 / 상태
# ---------------------------------------------------------------------------


def _is_desktop_app(path: str) -> bool:
    """Claude 데스크톱 앱(이름이 같은 claude.exe)을 Claude Code로 착각하지 않도록 거른다.
    실행하면 앱 창이 뜰 수 있으므로 아예 후보에서 뺀다."""
    p = path.replace("/", "\\").lower()
    return "\\windowsapps\\" in p or "\\anthropicclaude\\" in p or "\\claude desktop\\" in p


def _candidates(custom: str = "") -> list[str]:
    out = []
    if custom:
        out.append(custom)
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    # 다른 프로그램이 HOME 환경변수를 바꿔 둔 PC에서는 공식 설치 프로그램이 HOME 아래에 설치한다
    # (설치 끝에 나오는 Location 줄은 USERPROFILE 기준이라 실제 위치와 다를 수 있다. 윈도우의 Path.home()은 HOME을 보지 않는다)
    homes = [home]
    if os.environ.get("HOME") and Path(os.environ["HOME"]) != home:
        homes.append(Path(os.environ["HOME"]))
    w = shutil.which("claude")
    if sys.platform.startswith("win"):
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        # 공식 설치 위치를 PATH 검색보다 먼저 본다(PATH에는 없을 때가 많다).
        out += [str(h / ".local" / "bin" / "claude.exe") for h in homes]
        if w and not _is_desktop_app(w):
            out.append(w)
        out += [
            str(local / "Microsoft" / "WinGet" / "Links" / "claude.exe"),
            str(local / "Programs" / "claude" / "claude.exe"),
            str(appdata / "npm" / "claude.cmd"),
        ]
    else:
        out += [str(h / ".local" / "bin" / "claude") for h in homes]
        if w:
            out.append(w)
        out += ["/usr/local/bin/claude", "/opt/homebrew/bin/claude"]
    seen, uniq = set(), []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


def find_claude(custom: str = "") -> Optional[str]:
    for c in _candidates(custom):
        if os.path.isfile(c):
            return c
    return None


def clean_env() -> dict:
    env = dict(os.environ)
    for k in STRIP_ENV:
        env.pop(k, None)
    env["DISABLE_AUTOUPDATER"] = "1"  # 앱이 부를 때마다 업데이트 확인을 하지 않도록
    return env


def _is_cmd(exe: str) -> bool:
    return exe.lower().endswith((".cmd", ".bat"))


def _cmd_quote(arg: str) -> str:
    """cmd.exe를 거칠 값 하나: 모두 따옴표 안에 두어 & | < > ^가 명령이 되지 않게 하고, 따옴표는 두 번 적고, %이름%은 풀리지 않게 끊는다
    (%cd:~,%는 늘 빈 글. Rust 표준 라이브러리가 .bat을 켤 때와 같은 방법)"""
    arg = re.sub(r"[\r\n\0]", " ", arg)
    arg = re.sub(r'(\\*)("|$)', lambda m: m[1] * 2 + m[2] * 2, arg)
    return '"' + arg.replace("%", "%%cd:~,%") + '"'


def _argv(exe: str, args: list[str]) -> list[str] | str:
    if _is_cmd(exe):  # /s /c "…": 맨 바깥 따옴표만 벗기고 나머지는 그대로 읽는다(경로의 빈칸)
        return 'cmd.exe /d /e:on /v:off /s /c "' + " ".join(map(_cmd_quote, [exe, *args])) + '"'
    return [exe, *args]


def _popen(exe: str, args: list[str], stdin: int) -> subprocess.Popen:
    """claude를 켠다. 끝낼 때는 꼭 _end로: npm 설치(.cmd)는 cmd.exe 아래에서, 맥의 감싼 스크립트는 sh 아래에서 진짜 claude가 돌아 함께 꺼야 한다"""
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    kw: dict[str, Any] = {"cwd": str(WORKSPACE), "env": clean_env(), "stdin": stdin, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    if not sys.platform.startswith("win"):
        return subprocess.Popen(_argv(exe, args), start_new_session=True, **kw)
    if not _is_cmd(exe):
        return subprocess.Popen(_argv(exe, args), creationflags=subprocess.CREATE_NO_WINDOW, **kw)
    # 멈춘 채로 켜서(CREATE_SUSPENDED) 묶음(job object)에 넣은 뒤 풀어 준다: 그 아래에서 켜지는 것은 모두 묶음에 든다.
    # taskkill /T는 부모 번호만 보아, 번호가 다시 쓰이면 남의 과정을 끌 수 있다
    proc = subprocess.Popen(_argv(exe, args), creationflags=subprocess.CREATE_NO_WINDOW | 0x4, **kw)
    k, handle = _kernel32(), ctypes.c_void_p(int(proc._handle))
    proc.job = ctypes.c_void_p(k.CreateJobObjectW(None, None))
    k.AssignProcessToJobObject(proc.job, handle)
    ctypes.WinDLL("ntdll").NtResumeProcess(handle)
    return proc


def _kernel32():
    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = ctypes.c_void_p
    return k


def _end(proc: subprocess.Popen) -> None:
    """아직 돌면 딸린 과정까지 끈다"""
    job = getattr(proc, "job", None)
    if proc.poll() is None:
        try:
            proc.kill()
            if job:
                _kernel32().TerminateJobObject(job, 1)
            elif proc.pid and not sys.platform.startswith("win"):  # 번호 0(시험의 가짜)은 우리 자신의 묶음이다
                os.killpg(proc.pid, signal.SIGKILL)
        except OSError:  # 그 사이 끝남
            pass
    if job:
        _kernel32().CloseHandle(job)
        proc.job = None


def _run_quick(exe: str, args: list[str], timeout: float = 30) -> tuple[int, str, str]:
    with _popen(exe, args, subprocess.DEVNULL) as p:
        try:
            out, err = p.communicate(timeout=timeout)
        finally:
            _end(p)
    dec = lambda b: (b or b"").decode("utf-8", errors="replace")  # noqa: E731
    return p.returncode, dec(out), dec(err)


def _parse_json_obj(text: str) -> Optional[dict]:
    """출력에 안내 문구가 섞여 있어도 JSON 객체 부분만 읽는다."""
    text = (text or "").strip()
    for cand in (text, text[text.find("{") : text.rfind("}") + 1] if "{" in text else ""):
        if not cand:
            continue
        try:
            v = json.loads(cand)
            if isinstance(v, dict):
                return v
        except Exception:
            pass
    return None


_status_cache: dict[str, Any] = {"at": 0.0, "value": None, "path": None}
_status_lock = threading.Lock()


def status(custom_path: str = "", refresh: bool = False) -> dict:
    """설치 여부, 버전, 로그인 방식. claude를 두 번 실행하므로(수백 ms) async 안에서는 asyncio.to_thread로 부른다"""
    with _status_lock:  # 묶음 여럿이 함께 물어도 한 번만 실행한다
        return _status(custom_path, refresh)


def _status(custom_path: str, refresh: bool) -> dict:
    now = time.time()
    if not refresh and _status_cache["value"] and now - _status_cache["at"] < 60 and _status_cache["path"] == custom_path:
        return _status_cache["value"]
    exe = find_claude(custom_path)
    st: dict[str, Any] = {
        "installed": bool(exe),
        "path": exe,
        "version": None,
        "loggedIn": False,
        "authMethod": None,
        "subscription": False,
        "error": None,
        "envApiKeyIgnored": bool(os.environ.get("ANTHROPIC_API_KEY")),
    }
    if exe:
        try:
            code, out, err = _run_quick(exe, ["--version"], timeout=30)
            st["version"] = (out or err).strip().splitlines()[0][:80] if (out or err).strip() else None
            code, out, err = _run_quick(exe, ["auth", "status"], timeout=30)
            info = _parse_json_obj(out)
            if info is not None:
                st["loggedIn"] = bool(info.get("loggedIn"))
                st["authMethod"] = info.get("authMethod")
                st["apiProvider"] = info.get("apiProvider")
                st["subscriptionType"] = info.get("subscriptionType")
            else:
                st["loggedIn"] = code == 0
                st["error"] = _msg("cc.status_unreadable", detail=(err or out).strip()[:300] or _msg("cc.exit_code", code=code))
        except subprocess.TimeoutExpired:
            st["error"] = _msg("cc.no_response")
        except Exception as e:  # pragma: no cover
            st["error"] = _msg("cc.status_failed", error=e)
    st["subscription"] = st["loggedIn"] and st["authMethod"] in ("claude.ai", "oauth_token")
    _status_cache.update(at=now, value=st, path=custom_path)
    return st


def shell_name() -> str:
    """안내 문구에서 명령을 붙여 넣을 곳"""
    return "PowerShell" if sys.platform.startswith("win") else _msg("cc.terminal")


def ps_command(path: Optional[str], args: str) -> str:
    """PowerShell(맥은 터미널)에 그대로 붙여 넣을 수 있는 명령(전체 경로 사용: PATH에 없어도 동작)."""
    if not path and sys.platform.startswith("win"):
        # 위치를 모를 때: 설치 프로그램이 쓰는 두 위치(USERPROFILE, HOME) 중 있는 쪽을 찾아 실행한다
        return (
            r'$c = @("$env:USERPROFILE\.local\bin\claude.exe", "$env:HOME\.local\bin\claude.exe") | '
            f"Where-Object {{ Test-Path $_ }} | Select-Object -First 1; & $c {args}"
        )
    if sys.platform.startswith("win"):
        return f'& "{path}" {args}'
    return f"{shlex.quote(path) if path else '~/.local/bin/claude'} {args}"


def require_ready(custom_path: str = "") -> str:
    st = status(custom_path)
    if not st["installed"]:
        raise CCError(_msg("cc.not_installed"), fatal=True, code=SETUP)
    if not st["loggedIn"]:
        st = status(custom_path, refresh=True)
        if not st["loggedIn"]:
            raise CCError(_msg("cc.not_logged_in", shell=shell_name(), cmd=ps_command(st["path"], "auth login")), fatal=True, code=SETUP)
    if not st["subscription"]:
        raise CCError(
            _msg(
                "cc.not_subscription",
                method=st["authMethod"],
                shell=shell_name(),
                logout=ps_command(st["path"], "auth logout"),
                login=ps_command(st["path"], "auth login"),
            ),
            fatal=True,
            code=SETUP,
        )
    return st["path"]


# ---------------------------------------------------------------------------
# 호출
# ---------------------------------------------------------------------------

# Claude Code 실행 파일에 든 한도 문구들(2026-12-30 확인): "You've hit your … limit", "You've reached your Fable limit", "You're out of extra usage",
# "You're out of usage credits", "Your org is out of usage", "Fable 5 requires usage credits", "Your seat type doesn't include usage" …
# 'Server is temporarily limiting requests (not your usage limit)'은 잠깐의 혼잡이다. 문구가 또 바뀌면 translation.py의 연속 실패 멈춤이 뒤를 받친다
_LIMIT_RE = re.compile(
    r"((hit|reached) your\b[^·\n]{0,60}\blimit|out of (extra )?usage|(?<!not your )(usage|spend|credit) limit|limit reached|requires usage credits|"
    r"doesn['’]t include (extra )?usage|usage allocation has been disabled|credit balance|사용 한도|rate_limit_error)",
    re.I,
)
_TOO_LONG_RE = re.compile(r"(prompt|input) is too long|request too large|request_too_large", re.I)
_REFUSED_RE = re.compile(r"safeguards flagged|violate our usage policy", re.I)
_LOGIN_RE = re.compile(r"(not logged in|please run /login|login expired|invalid api key|authentication required|"
                       r"failed to authenticate|oauth (token|session) (has )?expired|401)", re.I)
_TEMP_RE = re.compile(r"(overloaded|temporarily limiting|request rejected \(429\)|capacity|529|timed out)", re.I)


def classify_error(text: str) -> CCError:
    t = (text or "").strip()
    short = t[:400]
    if _TOO_LONG_RE.search(t):  # 맨 먼저: 'prompt is too long: 214019 tokens'의 숫자가 아래 401·529에 걸린다
        return CCError(_msg("cc.too_long", detail=short), code=TOO_LONG)
    if _REFUSED_RE.search(t):
        return CCError(_msg("cc.error", detail=short), code=REFUSED)
    if _LIMIT_RE.search(t):
        return CCError(_msg("cc.limit", detail=short), fatal=True)
    if _LOGIN_RE.search(t):
        return CCError(_msg("cc.login_required", shell=shell_name(), cmd=ps_command(find_claude(), "auth login"), detail=short), fatal=True, code=SETUP)
    if _TEMP_RE.search(t):
        return CCError(_msg("cc.busy", detail=short))
    return CCError(_msg("cc.error", detail=short or _msg("cc.unknown_error")))


def _prompt_file(text: str, tag: str = "") -> Path:
    """긴 시스템 프롬프트는 파일로 넘긴다(명령줄 길이 제한 회피). 같은 내용이면 같은 파일.
    논문 내용이 들어가므로 논문 ID를 앞에 붙여 두고, 논문을 지울 때 함께 지운다."""
    import hashlib

    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()[:24]
    safe_tag = re.sub(r"[^0-9a-zA-Z]", "", tag)[:32]
    p = PROMPTS_DIR / (f"{safe_tag}-{h}.txt" if safe_tag else f"{h}.txt")
    if not p.exists():
        tmp = p.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
    return p


def delete_prompts(tag: str = "") -> None:
    """tag(논문 ID)로 시작하는 프롬프트 파일을 지운다. tag가 없으면 전부."""
    if not PROMPTS_DIR.exists():
        return
    safe_tag = re.sub(r"[^0-9a-zA-Z]", "", tag)[:32]
    for p in PROMPTS_DIR.glob("*.txt"):
        if not safe_tag or p.name.startswith(safe_tag + "-"):
            try:
                p.unlink()
            except OSError:
                pass


def cleanup_prompts(max_age_days: float = 14) -> None:
    if not PROMPTS_DIR.exists():
        return
    cutoff = time.time() - max_age_days * 86400
    for p in PROMPTS_DIR.glob("*.txt"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def user_line(text: str, images_png_b64: Optional[list[str]] = None) -> bytes:
    content: list[dict] = []
    for b64 in images_png_b64 or []:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}})
    content.append({"type": "text", "text": text})
    msg = {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}
    return (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")


# 오래된 Claude Code에는 없을 수 있는 선택 옵션. 'unknown option'이 나오면 빼고 한 번 다시 시도한다.
OPTIONAL_FLAGS = ("--safe-mode", "--disable-slash-commands")
_unsupported_flags: set[str] = set()
_UNKNOWN_OPT_RE = re.compile(r"unknown option\s*['\"`]?(--[A-Za-z-]+)", re.I)
# init 이벤트의 apiKeySource가 이런 값이면 API 키(유료)로 실행되는 것이므로 즉시 중단한다.
# 구독(claude.ai) 로그인은 'none'으로 보고된다.
_PAID_SOURCE_RE = re.compile(r"(api[_ ]?key|apikeyhelper|managed key|bedrock|vertex|foundry)", re.I)


def build_args(model: str, effort: str, system_prompt: str, tag: str = "") -> list[str]:
    args = [
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--input-format",
        "stream-json",
        "--tools",
        "",
        "--strict-mcp-config",
        *[f for f in OPTIONAL_FLAGS if f not in _unsupported_flags],
        "--no-session-persistence",
        "--system-prompt-file",
        str(_prompt_file(system_prompt, tag)),
    ]
    if model:
        args += ["--model", model]
    if effort:
        args += ["--effort", effort]
    return args


async def stream(
    exe: str,
    model: str,
    effort: str,
    system_prompt: str,
    user_text: str,
    images_png_b64: Optional[list[str]] = None,
    timeout: float = 900,
    tag: str = "",
) -> AsyncIterator[dict]:
    """Claude Code 한 번 호출. 이벤트: status / text / notice / _final."""
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    args = build_args(model, effort, system_prompt, tag)
    try:
        proc = _popen(exe, args, subprocess.PIPE)
    except OSError as e:
        raise CCError(_msg("cc.launch_failed", error=e), fatal=True, code=SETUP)

    stderr_buf: list[bytes] = []

    def feed():
        try:
            proc.stdin.write(user_line(user_text, images_png_b64))
            proc.stdin.close()
        except Exception as e:  # 프로세스가 먼저 끝난 경우
            log.debug("stdin write failed: %s", e)

    def read_out():
        for raw in iter(proc.stdout.readline, b""):
            loop.call_soon_threadsafe(q.put_nowait, ("line", raw))
        loop.call_soon_threadsafe(q.put_nowait, ("eof", None))

    def read_err():
        for raw in iter(proc.stderr.readline, b""):
            if len(stderr_buf) < 200:
                stderr_buf.append(raw)

    threading.Thread(target=feed, daemon=True).start()
    threading.Thread(target=read_out, daemon=True).start()
    threading.Thread(target=read_err, daemon=True).start()

    text_parts: list[str] = []
    result: Optional[dict] = None
    model_used = None
    key_source = None
    rate_info = None
    deadline = time.time() + timeout
    try:
        while True:
            remain = deadline - time.time()
            if remain <= 0:
                raise CCError(_msg("cc.timeout"))
            try:
                kind, raw = await asyncio.wait_for(q.get(), timeout=min(remain, 30))
            except asyncio.TimeoutError:
                continue
            if kind == "eof":
                break
            line = raw.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            et = ev.get("type")
            if et == "system":
                st = ev.get("subtype")
                if st == "init":
                    model_used = ev.get("model")
                    key_source = ev.get("apiKeySource")
                    if isinstance(key_source, str) and _PAID_SOURCE_RE.search(key_source):
                        # API 키로 과금되는 상태라면 즉시 중단
                        raise CCError(_msg("cc.paid_key", source=key_source), fatal=True, code=SETUP)
                elif st == "api_retry":
                    yield {"type": "status", "status": "retry", "attempt": ev.get("attempt"), "error": ev.get("error")}
                elif st and ("limit" in st or "rate" in st):
                    yield {"type": "notice", "data": ev}
            elif et == "stream_event":
                se = ev.get("event") or {}
                st = se.get("type")
                if st == "content_block_start":
                    cb = se.get("content_block") or {}
                    if cb.get("type") in ("thinking", "redacted_thinking"):
                        yield {"type": "status", "status": "thinking"}
                    elif cb.get("type") == "text":
                        yield {"type": "status", "status": "writing"}
                elif st == "content_block_delta":
                    d = se.get("delta") or {}
                    if d.get("type") == "text_delta" and d.get("text"):
                        text_parts.append(d["text"])
                        yield {"type": "text", "text": d["text"]}
            elif et == "rate_limit_event":
                # 구독 한도 상태(5시간·주간 창). 구독으로 실행 중이라는 확인 신호이기도 하다.
                if isinstance(ev.get("rate_limit_info"), dict):
                    rate_info = ev["rate_limit_info"]
                    LAST_RATE.update(info=rate_info, at=time.time())
                yield {"type": "notice", "data": ev}
            elif et == "result":
                result = ev
    finally:
        _end(proc)
        try:
            await asyncio.get_running_loop().run_in_executor(None, lambda: proc.wait(timeout=10))
        except Exception:
            pass

    stderr_text = b"".join(stderr_buf).decode("utf-8", errors="replace").strip()
    if result is None:
        m = _UNKNOWN_OPT_RE.search(stderr_text)
        if m and not text_parts and m.group(1) in OPTIONAL_FLAGS and m.group(1) not in _unsupported_flags:
            # 이 버전에 없는 선택 옵션 → 빼고 다시 실행
            log.warning("Claude Code가 %s 옵션을 지원하지 않아 빼고 다시 실행합니다.", m.group(1))
            _unsupported_flags.add(m.group(1))
            async for ev2 in stream(exe, model, effort, system_prompt, user_text, images_png_b64, timeout, tag):
                yield ev2
            return
        raise classify_error(stderr_text or _msg("cc.exited_without_result"))
    if result.get("is_error") or (result.get("subtype") not in (None, "success")):
        msg = result.get("result") or result.get("error") or result.get("subtype") or stderr_text
        if isinstance(msg, (list, dict)):
            msg = json.dumps(msg, ensure_ascii=False)
        raise classify_error(str(msg))
    final_text = result.get("result")
    if not isinstance(final_text, str) or not final_text:
        final_text = "".join(text_parts)
    u = result.get("usage") or {}
    usage = {
        "input": int(u.get("input_tokens") or 0),
        "output": int(u.get("output_tokens") or 0),
        "cacheWrite": int(u.get("cache_creation_input_tokens") or 0),
        "cacheRead": int(u.get("cache_read_input_tokens") or 0),
        "costUsd": 0.0,  # 구독 한도에서 차감(별도 청구 없음)
        "apiEquivalentUsd": float(result.get("total_cost_usd") or 0),
    }
    yield {
        "type": "_final",
        "text": final_text,
        "usage": usage,
        "model": model_used,
        "stop": result.get("stop_reason") or "end_turn",
        "keySource": key_source,
        "rateLimit": rate_info,
    }


async def run_final(exe: str, model: str, effort: str, system_prompt: str, user_text: str, images_png_b64: Optional[list[str]] = None, timeout: float = 900, tag: str = "") -> dict:
    final = None
    async for ev in stream(exe, model, effort, system_prompt, user_text, images_png_b64, timeout, tag):
        if ev["type"] == "_final":
            final = ev
    if final is None:
        raise CCError(_msg("cc.no_result"))
    return final


async def run(exe: str, model: str, effort: str, system_prompt: str, user_text: str, images_png_b64: Optional[list[str]] = None, timeout: float = 900, tag: str = "") -> tuple[str, dict, Optional[str]]:
    final = await run_final(exe, model, effort, system_prompt, user_text, images_png_b64, timeout, tag)
    return final["text"], final["usage"], final.get("model")
