"""사용자가 준 주소에서 논문 받기: 이 PC와 내부망의 주소로는 잇지 않는다."""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import string
import urllib.parse
import urllib.request

from .common import _https_context

_V6_GLOBAL = ipaddress.ip_network("2000::/3")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # 뒤 32비트가 IPv4 주소. IPv6만 있는 망에서 IPv4 사이트가 이렇게 풀린다
# 일부 VPN은 모든 이름을 이 대역(장비 시험용이라 진짜 컴퓨터가 없다)의 가짜 주소로 풀고 제 쪽에서 다시 잇는다
_FAKE_DNS = ipaddress.ip_network("198.18.0.0/15")

# 숫자로 끝나는데 네 숫자로 적지 않은 호스트(2130706433, 0x7f.1, 0177.0.0.1): 이 PC가 못 풀어도 프록시는 IP로 읽을 수 있다. 진짜 도메인은 숫자로 끝나지 않는다
_ODD_IP = re.compile(r"(?!(0|[1-9]\d*)(\.(0|[1-9]\d*)){3}$)([^:]*\.)?(\d+|0x[\da-f]*)\.?")


class Blocked(Exception):
    """이 PC나 내부망의 주소"""


def ascii_url(url: str) -> str:
    """한글 등이 든 주소를 보낼 수 있는 꼴로: 경로·검색어는 퍼센트 인코딩(이미 된 것은 그대로), 도메인은 퓨니코드. 잘못된 주소면 ValueError"""
    p = urllib.parse.urlsplit(url)
    netloc, port = p.netloc, p.port
    if not netloc.isascii():
        netloc = (p.hostname or "").encode("idna").decode() + (f":{port}" if port else "")
    path, query = (urllib.parse.quote(re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", s), safe=string.punctuation) for s in (p.path, p.query))
    return urllib.parse.urlunsplit((p.scheme, netloc, path, query, ""))


def _is_public(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if a.version == 6:
        v4 = a.ipv4_mapped or (ipaddress.ip_address(int(a) & 0xFFFFFFFF) if a in _NAT64 else None)
        if not v4:
            return a in _V6_GLOBAL and a.is_global
        a = v4
    return a in _FAKE_DNS or (a.is_global and not a.is_multicast)


def _public_ips(host: str, port: int) -> list[str]:
    """이름을 푼 주소들. 하나라도 공개 주소가 아니면 Blocked"""
    ips = list(dict.fromkeys(r[4][0] for r in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    if not all(map(_is_public, ips)):
        raise Blocked(host)
    return ips


def _connect(address, timeout, source_address=None):
    """확인한 바로 그 주소로 잇는다(이름을 다시 풀면 다른 주소가 나올 수 있다: DNS 리바인딩)"""
    host, port = address
    error = None
    for ip in _public_ips(host, port):
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError as e:
            error = e
    raise error or OSError(host)


def _checked(req: urllib.request.Request, cls):
    """urllib이 연결을 만들 때 부르는 것. 넘겨질(redirect) 때마다 새로 부르므로 그때도 확인한다"""
    if req.has_proxy() or req._tunnel_host:
        # 프록시로 가는 연결은 막지 않는다(대개 이 PC나 내부망에 있다). shortcut: 이 PC에서 못 푸는 이름은 프록시가 어디로 잇는지 모른다, 프록시의 규칙에 맡긴다
        url = urllib.parse.urlsplit(req.full_url)
        host = url.hostname or ""
        # 퍼센트가 든 호스트는 urllib과 프록시가 풀어서 잇는다: 본 것과 잇는 곳이 달라지므로 받지 않는다
        if "%" in url.netloc or _ODD_IP.fullmatch(host):
            raise Blocked(host)
        try:
            _public_ips(host, 0)
        except socket.gaierror:
            pass
        return cls

    def make(host, **kw):
        conn = cls(host, **kw)
        conn._create_connection = _connect
        return conn

    return make


class _HTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_checked(req, http.client.HTTPConnection), req)


class _HTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_checked(req, http.client.HTTPSConnection), req, context=self._context)


def get(url: str, limit: int) -> tuple[bytes, str]:
    """(limit+1바이트까지 받은 것, 넘겨진 뒤의 주소). 내부 주소면 Blocked"""
    opener = urllib.request.OpenerDirector()  # build_opener는 ftp·file도 받아 확인을 지나친다
    r = urllib.request
    for h in (r.ProxyHandler(), _HTTP(), _HTTPS(context=_https_context()), r.HTTPRedirectHandler(), r.HTTPDefaultErrorHandler(), r.HTTPErrorProcessor(), r.UnknownHandler()):
        opener.add_handler(h)
    with opener.open(r.Request(url, headers={"User-Agent": "Mozilla/5.0 (PaperLens local paper reader)"}), timeout=60) as resp:
        return resp.read(limit + 1), resp.geturl()
