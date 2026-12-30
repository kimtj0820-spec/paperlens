"""시험용 가짜 AI와 AI 막기. 앱 모듈의 이름을 전혀 쓰지 않고 그 아래 두 길목에서만 일한다(모듈 자리가 바뀌어도 그대로 듣게).

  Claude 구독:       claude 실행(subprocess.Popen)
  Gemini·Claude API: HTTP 요청(httpx2의 전송 단계)

install()을 부르면 진짜 Claude 실행이나 AI 서버 접속은 어떤 길로도 일어나지 않는다. 버전·로그인 확인에는 늘 '로그인됨'으로 답한다.
  answer=True   정해진 답을 돌려준다(같은 글을 보내면 늘 같은 답). log를 주면 보내려던 글을 한 줄에 하나씩(JSON) 차례로 적는다.
  answer=False  실패시키고 leaks에 적는다: 앱 쪽 막기를 뚫고 여기까지 온 호출이다.
그래도 새는 길(다른 라이브러리로 실행·접속)은 파이썬 감사 훅(sys.addaudithook)이 마지막에 막고 leaks에 적는다.
"""

import asyncio  # noqa: F401 - asyncio가 진짜 subprocess.Popen을 물려받게 먼저 부른다
import hashlib
import ipaddress
import json
import re
import subprocess
import sys
import threading
import time

import httpx2

leaks: list[str] = []  # 진짜 AI로 나가려다 여기서 막힌 것
unknown: list[str] = []  # 가짜 답을 정해 두지 않은 지시문(앞 80자)
_AI_HOST = re.compile(r"(^|\.)(anthropic\.com|claude\.(ai|com)|googleapis\.com)$", re.I)
_CLAUDE = re.compile(r'(?:^|[\\/"\s])claude(?:\.exe|\.cmd|\.bat)?(?:["\s]|$)', re.I)
_REAL_POPEN = subprocess.Popen
_opt = {"answer": False, "log": None, "delay": 0.0, "strict": False}
_lock = threading.Lock()


def _leak(what: str) -> None:
    leaks.append(what)
    print(f"[fake_ai] 막음: {what}", file=sys.stderr, flush=True)


def _audit(event: str, args: tuple) -> None:
    if event in ("subprocess.Popen", "os.system", "os.startfile"):
        cmd = " ".join(a if isinstance(a, str) else subprocess.list2cmdline(map(str, a)) for a in args[:2] if isinstance(a, (str, list, tuple)))
        if _CLAUDE.search(cmd):
            _leak(f"{event} {cmd[:200]}")
            raise PermissionError("시험: 진짜 Claude 실행 금지")
    elif event in ("socket.getaddrinfo", "socket.connect"):
        host = args[0] if event == "socket.getaddrinfo" else args[1][0] if isinstance(args[1], tuple) else ""
        host = host.decode() if isinstance(host, bytes) else str(host or "")
        try:
            outside = not (ipaddress.ip_address(host).is_loopback or ipaddress.ip_address(host).is_unspecified)
        except ValueError:
            outside = host not in ("", "localhost")
        if _AI_HOST.search(host) or (_opt["strict"] and outside):
            _leak(f"{event} {host}")
            raise PermissionError(f"시험: 바깥 접속 금지 {host}")


def install(answer: bool, log=None, delay: float = 0.0, strict: bool = False) -> None:
    """프로세스마다 한 번. log: 보내려던 글을 적을 파일, delay: 답 조각 사이 쉬는 시간(초), strict: AI 서버가 아닌 바깥 접속도 모두 막는다"""
    _opt.update(answer=answer, log=log, delay=delay, strict=strict)
    if log:
        open(log, "w", encoding="utf-8").close()
    subprocess.Popen = _Popen
    httpx2.AsyncHTTPTransport.handle_async_request = _http
    sys.addaudithook(_audit)


def _record(row: dict) -> None:
    if _opt["log"]:
        with _lock, open(_opt["log"], "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _sha(b64: str) -> str:
    return "sha256:" + hashlib.sha256(b64.encode()).hexdigest()


# --------------------------------------------------------------------------- 정해진 답


def _korean(text: str) -> str:
    """'번역': 영어 낱말만 '시험'으로 바꾼다(꼬리표·수식·숫자는 그대로라 앱의 번역 흠 검사를 통과한다)"""
    parts = re.split(r"(<m>.*?</m>|<[^>]+>|&\w+;)", text, flags=re.S)
    return "".join(p if i % 2 else re.sub(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", "시험", p) for i, p in enumerate(parts))


def _summary(ko: bool, ids: list[str]) -> str:
    heads = (
        ["한 줄 요약", "연구 질문", "기존 연구의 한계", "핵심 아이디어", "방법론", "주요 결과", "한계점", "핵심 용어"]
        if ko
        else ["One-line summary", "Research question", "Limitations of prior work", "Key idea", "Method", "Main results", "Limitations", "Key terms"]
    )
    line = "정해진 시험 답입니다" if ko else "This is a fixed test answer"
    return "\n\n".join(f"## {h}\n- {line} {i + 1} [[{ids[i * 3 % len(ids)]}]]" for i, h in enumerate(heads))


def reply(system: str, user: str, images: int = 0) -> str:
    """보낸 글을 보고 정해진 답을 고른다"""
    ko = "Korean" in system
    tr = _korean if ko else (lambda t: t)
    if segs := re.findall(r'<seg id="(s\d+)"[^>]*>(.*?)</seg>', user, re.S):
        return "\n".join(f"<<<{i}>>>\n{tr(t)}" for i, t in segs)
    if user.startswith(("EN:\n", "KO:\n")):  # 밑줄 짝: 답해야 할 언어 문단의 앞부분 그대로
        want = "KO" if user.startswith("EN:") else "EN"
        return " ".join(re.search(rf"\n\n{want}:\n(.*?)\n\nEXCERPT:", user, re.S)[1].split()[:6])
    if system.startswith("You transcribe pieces"):  # Vision LLM 모드(ai/vision.py): '번호: 종류' 줄마다 다른 글
        out = []
        for n, kind in re.findall(r"^(\d+): (\w+)", user, re.M):
            lines = [f"x_{{{n}}} = y_{{{n}}}"] if kind == "formula" else [f"Piece {n} of the scanned page says that the method", f"helps readers follow the argument of part {n}."]
            out.append(f"<<<{n}>>>\n" + "\n".join(lines))
        return "\n".join(out)
    if system.startswith("You transcribe") and images:  # 수식 그림 읽기
        return "\n".join(f"{i + 1}\tx_{{{i + 1}}}" for i in range(images))
    if "terminology list" in system:
        return "vibration => 진동\nuncertainty => 불확실성\nmodel => 모델" if ko else "vibration => vibration\nmodel => model"
    if system.startswith("You help"):
        papers = re.findall(r'<paper n="(\d+)">', user)
        folders = re.findall(r'<folder id="(\d+)"', user)
        if "core method" in system:
            return json.dumps({"methods": [{"paper": int(n), "method": f"시험 방법 {n}", "keywords": ["시험 낱말", "둘째 낱말"], "authors": "Kim Test, Lee Test", "year": "2020"} for n in papers]}, ensure_ascii=False)
        pick = [{"paper": int(n), "folder": int(folders[i % len(folders)]), "reason": "정해진 시험 이유"} for i, n in enumerate(papers)]
        return json.dumps({"suggestions": pick} if papers else {"folder": int(folders[0]), "reason": "정해진 시험 이유"}, ensure_ascii=False)
    if "exactly the two letters OK" in system:
        return "OK"
    if m := re.search(r"(?:\[번역할 선택 부분\]|\[Selected passage to translate\])\n(.*)", user, re.S):
        return tr(m[1])
    ids = re.findall(r"^\[(s\d+)\]", system, re.M)  # 지시문의 보기([[s12]])가 아니라 논문 글 줄머리의 문단 번호
    if "meticulous research analyst" in system:  # 요약
        return _summary(ko, ids or ["s1"])
    if "[질문]" in user or "[요청]" in user or "[Question]" in user or "[Request]" in user:
        mark = f"[[P1:{ids[0]}]]" if "P1:" in system else f"[[{ids[0] if ids else 's1'}]]"
        head = "정해진 시험 답입니다" if ko else "This is a fixed test answer"
        return f"{head} {mark}. **시험** $x^2$\n\n- 첫째\n- 둘째"
    unknown.append(system[:80])
    return "정해 두지 않은 시험 답"


def _pieces(text: str) -> list[str]:
    return [text[i : i + 40] for i in range(0, len(text), 40)] or [""]


# --------------------------------------------------------------------------- Claude Code 실행 흉내


class _Out:
    def __init__(self, proc, lines):
        self.proc, self.lines = proc, lines

    def readline(self) -> bytes:
        self.proc.sent.wait()
        if self.proc.returncode is not None:
            return b""
        line = next(self.lines, b"")
        if line and _opt["delay"]:
            time.sleep(_opt["delay"])
        return line

    def read(self) -> bytes:
        return b"".join(iter(self.readline, b""))


class _Claude:
    """앱이 쓰는 만큼만 흉내 낸 Popen: 버전·로그인 확인, 헤드리스 실행(-p, stream-json)"""

    def __init__(self, args):
        self.argv = args if isinstance(args, str) else subprocess.list2cmdline(map(str, args))
        self.args, self.returncode, self.pid = args, None, 0
        self.sent, self.buf = threading.Event(), b""
        self.stdin, self.stderr = self, _Out(self, iter(()))
        rest = [] if isinstance(args, str) else [str(a) for a in args[1:]]
        if "--version" in rest:
            lines = iter([b"9.9.9 (Claude Code)\n"])
        elif "auth" in rest and "status" in rest:
            lines = iter([json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max"}).encode()])
        elif "-p" in rest and _opt["answer"]:
            self.flags, lines = rest, self._run()
        else:
            _leak(f"claude 실행 {' '.join(rest)[:200]}")
            raise PermissionError("시험: 진짜 Claude 실행 금지")
        if "-p" not in rest:
            self.sent.set()
        self.stdout = _Out(self, lines)

    def write(self, data: bytes) -> int:
        self.buf += data
        return len(data)

    def close(self) -> None:
        self.sent.set()

    def _run(self):
        opt = lambda k: self.flags[self.flags.index(k) + 1] if k in self.flags else ""  # noqa: E731
        path = opt("--system-prompt-file")
        with open(path, encoding="utf-8", newline="") as f:
            system = f.read()
        content = json.loads(self.buf)["message"]["content"]
        user = "".join(c["text"] for c in content if c["type"] == "text")
        images = [_sha(c["source"]["data"]) for c in content if c["type"] == "image"]
        name = re.split(r"[\\/]", path)[-1]
        _record({"to": "claude", "model": opt("--model"), "effort": opt("--effort"), "args": [name if a == path else a for a in self.flags], "system": system, "user": user, "images": images})
        text = reply(system, user, len(images))
        ev = lambda **k: (json.dumps(k, ensure_ascii=False) + "\n").encode()  # noqa: E731
        se = lambda **k: ev(type="stream_event", event=k)  # noqa: E731
        yield ev(type="system", subtype="init", model=opt("--model") + "-fake", apiKeySource="none")
        yield se(type="content_block_start", content_block={"type": "text"})
        for t in _pieces(text):
            yield se(type="content_block_delta", delta={"type": "text_delta", "text": t})
        usage = {"input_tokens": len(user) // 4, "output_tokens": len(text) // 4, "cache_creation_input_tokens": 0, "cache_read_input_tokens": len(system) // 4}
        yield ev(type="result", subtype="success", is_error=False, result=text, usage=usage, total_cost_usd=0.01, stop_reason="end_turn")

    def poll(self):
        return self.returncode

    def kill(self) -> None:
        self.returncode = 1
        self.sent.set()

    terminate = kill

    def wait(self, timeout=None) -> int:
        self.returncode = self.returncode or 0
        return self.returncode

    def communicate(self, input=None, timeout=None):
        out = self.stdout.read()
        self.returncode = 0
        return out, b""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.wait()


class _Popen(_REAL_POPEN):
    def __new__(cls, args, *a, **kw):
        cmd = args if isinstance(args, str) else subprocess.list2cmdline(map(str, args[:6]))  # .cmd면 앞에 cmd.exe /d /s /c가 붙는다
        return _Claude(args) if _CLAUDE.search(cmd) else super().__new__(cls)


# --------------------------------------------------------------------------- HTTP(Gemini, Claude API)

_real_http = httpx2.AsyncHTTPTransport.handle_async_request


def _sse(events: list, named: bool) -> bytes:
    return "".join((f"event: {e['type']}\n" if named else "") + f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode()


def _all_text(v) -> str:
    if isinstance(v, dict):
        return "\n".join(_all_text(x) for k, x in v.items() if k in ("text", "content", "parts", "source", "data") and not (k == "source" and v[k].get("type") == "base64"))
    return "\n".join(map(_all_text, v)) if isinstance(v, list) else v if isinstance(v, str) else ""


async def _http(self, request):
    host = request.url.host
    if not _AI_HOST.search(host):
        return await _real_http(self, request)
    if not _opt["answer"]:
        _leak(f"HTTP {request.method} {request.url}")
        # (연결 오류로 하면 앱이 여러 번 다시 해 보느라 오래 걸린다)
        return httpx2.Response(400, json={"error": {"type": "invalid_request_error", "code": 400, "message": "시험: 진짜 AI 접속 금지"}}, request=request)
    raw = await request.aread()
    body = json.loads(raw) if raw else {}
    # 그림만 해시로 줄여 적는다
    short = re.sub(r'("data"\s*:\s*")([A-Za-z0-9+/=]{200,})"', lambda m: m[1] + _sha(m[2]) + '"', raw.decode("utf-8"))
    _record({"to": host, "path": request.url.path, "body": short})
    if "googleapis" in host:
        c = body["contents"][0]["parts"]
        text = reply(_all_text(body["systemInstruction"]), _all_text(c), sum("inlineData" in p for p in c))
        ev = [{"candidates": [{"content": {"parts": [{"text": t}]}}]} for t in _pieces(text)]
        ev[-1]["candidates"][0]["finishReason"] = "STOP"
        ev[-1]["usageMetadata"] = {"promptTokenCount": len(short) // 4, "candidatesTokenCount": len(text) // 4}
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(ev, False), request=request)
    if request.url.path.endswith("/models"):
        data = [{"type": "model", "id": "claude-test-1", "display_name": "Claude Test 1", "created_at": "2026-01-01T00:00:00Z"}]
        return httpx2.Response(200, json={"data": data, "has_more": False, "first_id": None, "last_id": None}, request=request)
    last = body["messages"][-1]["content"]
    n_img = sum(p.get("type") == "image" for p in last) if isinstance(last, list) else 0
    system = _all_text(body.get("system") or "")
    text = reply(system, _all_text(last), n_img)
    if (body.get("output_config") or {}).get("format"):
        parts = re.split(r"^<<<(s\d+)>>>\n", text, flags=re.M)[1:]
        text = json.dumps({"items": [{"id": i, "ko": t.strip()} for i, t in zip(parts[::2], parts[1::2])]}, ensure_ascii=False)
    usage = {"input_tokens": len(short) // 4, "output_tokens": len(text) // 4, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    msg = {"id": "msg_test", "type": "message", "role": "assistant", "model": body["model"], "stop_reason": None, "stop_sequence": None, "usage": usage}
    if not body.get("stream"):
        return httpx2.Response(200, json={**msg, "content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}, request=request)
    cite = {"type": "content_block_location", "cited_text": "시험 근거", "document_index": 0, "document_title": None, "start_block_index": 0, "end_block_index": 1}
    ev = [{"type": "message_start", "message": {**msg, "content": []}}, {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}]
    ev += [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}} for t in _pieces(text)]
    if '"citations"' in short:
        ev.append({"type": "content_block_delta", "index": 0, "delta": {"type": "citations_delta", "citation": cite}})
    ev += [{"type": "content_block_stop", "index": 0}, {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": usage}, {"type": "message_stop"}]
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(ev, True), request=request)
