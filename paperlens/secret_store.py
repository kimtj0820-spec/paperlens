"""API 키 보관.

우선순위: 환경변수 ANTHROPIC_API_KEY  >  앱에서 저장한 키.
앱에서 저장한 키는 Windows에서는 DPAPI(현재 Windows 사용자 계정으로만 풀 수 있는 암호화)로
data/api_key.dpapi 에 저장한다. 다른 운영체제에서는 권한 600 파일로 저장한다.
키는 브라우저로 보내지 않고 로그에도 남기지 않는다.
"""

from __future__ import annotations

import os
import sys

from .config import DATA_DIR
from .i18n import msg as _msg

ENV_NAME = "ANTHROPIC_API_KEY"
DPAPI_PATH = DATA_DIR / "api_key.dpapi"
PLAIN_PATH = DATA_DIR / "api_key.txt"


class SecretError(Exception):
    pass


def _is_windows() -> bool:
    return sys.platform.startswith("win")


if _is_windows():  # pragma: no cover - Windows 전용
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p
    _CRYPTPROTECT_UI_FORBIDDEN = 0x01

    def _blob_in(data: bytes):
        buf = ctypes.create_string_buffer(data, len(data))
        blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        return blob, buf

    def _dpapi_protect(data: bytes) -> bytes:
        blob, _buf = _blob_in(data)
        out = _DATA_BLOB()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(blob), "PaperLens API key", None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)
        )
        if not ok:
            raise SecretError(_msg("secret.encrypt_failed", code=ctypes.get_last_error()))
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))

    def _dpapi_unprotect(data: bytes) -> bytes:
        blob, _buf = _blob_in(data)
        out = _DATA_BLOB()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(blob), None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)
        )
        if not ok:
            raise SecretError(_msg("secret.decrypt_failed", code=ctypes.get_last_error()))
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def storage_kind() -> str:
    return "dpapi" if _is_windows() else "file"


def validate_key_format(key: str) -> str:
    key = (key or "").strip()
    if not key:
        raise SecretError(_msg("secret.empty"))
    if any(c.isspace() for c in key):
        raise SecretError(_msg("secret.whitespace"))
    if not key.startswith("sk-ant-"):
        raise SecretError(_msg("secret.prefix"))
    if len(key) < 40 or len(key) > 300:
        raise SecretError(_msg("secret.length"))
    return key


def save_key(key: str) -> None:
    key = validate_key_format(key)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _is_windows():
        enc = _dpapi_protect(key.encode("utf-8"))
        tmp = DPAPI_PATH.with_suffix(".tmp")
        tmp.write_bytes(enc)
        os.replace(tmp, DPAPI_PATH)
        if PLAIN_PATH.exists():
            PLAIN_PATH.unlink()
    else:
        fd = os.open(str(PLAIN_PATH), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key)


def delete_key() -> None:
    for p in (DPAPI_PATH, PLAIN_PATH):
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass


def _stored_key() -> str | None:
    try:
        if _is_windows() and DPAPI_PATH.exists():
            return _dpapi_unprotect(DPAPI_PATH.read_bytes()).decode("utf-8").strip() or None
        if PLAIN_PATH.exists():
            return PLAIN_PATH.read_text(encoding="utf-8").strip() or None
    except Exception:
        return None
    return None


def get_key() -> tuple[str | None, str | None]:
    """(키, 출처) — 출처는 'env' 또는 'local'."""
    env = os.environ.get(ENV_NAME, "").strip()
    if env:
        return env, "env"
    k = _stored_key()
    if k:
        return k, "local"
    return None, None


def key_status() -> dict:
    key, source = get_key()
    stored_exists = DPAPI_PATH.exists() or PLAIN_PATH.exists()
    return {
        "configured": bool(key),
        "source": source,  # 'env' | 'local' | None
        "storage": storage_kind(),
        "storedKeyExists": stored_exists,
        "envName": ENV_NAME,
    }
