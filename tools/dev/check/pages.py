"""웹 체험판의 공개 페이지를 검색 로봇처럼(자바스크립트 없이 원본 HTML만) 받아 본다.

사용: python tools/dev/check/pages.py <주소>     예: http://127.0.0.1:8801, https://paperlens-ai.com
페이지 목록은 frontend/src/welcome/publicPages.ts에서 읽는다. 틀린 것이 있으면 어느 주소의 무엇인지 찍고 1로 끝난다.
"""

import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

SITE = "https://paperlens-ai.com"  # canonical·og:url·hreflang은 어느 주소로 열어도 이 주소다
MIN_FAQ = 7  # 첫 화면(/, /en)의 FAQ 수. 질문을 더하면 올린다
MIN_TEXT = 300  # <main> 안의 글자 수
MIN_TEXT_OF = {"/feedback": 80, "/en/feedback": 150}  # MIN_TEXT보다 적어도 되는 페이지(피드백은 제목과 소개만 찍고 글은 브라우저에서 받는다)
FEATURES = 35  # 기능 페이지의 기능 수

NAVER = "naver2cebd1bc01e3e9ee9b388fa92ff8005c.html"  # 네이버 소유 확인 파일(frontend/public). 공개 페이지 목록에는 없다

LIST = Path(__file__).resolve().parents[3] / "frontend/src/welcome/publicPages.ts"
PAGES = [
    {k: v for k, v in re.findall(r"(path|lang|pair): '([^']+)'", line)}
    for line in LIST.read_text(encoding="utf-8").splitlines()
    if re.match(r"\s*\{ path: '", line)
]


def features(lang: str) -> list[str]:
    """i18n의 'ft.items'에 적힌 이름과 설명(기능 페이지 본문에 모두 있어야 한다)"""
    s = (LIST.parents[1] / f"i18n/{lang}/features.ts").read_text(encoding="utf-8")
    rows = re.findall(r"^\s*'\d\.\d': \[(.*)\],$", s, re.M)
    words = [a or b for row in rows for a, b in re.findall(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", row)]
    assert len(words) == FEATURES * 2, f"{lang} features.ts에서 읽은 글이 {len(words)}개"
    return words


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_a, **_k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def fetch(url: str) -> tuple[int, str, str]:
    """(상태, 본문, 옮겨 갈 주소). 접속이 안 되면 상태 0"""
    try:
        with OPENER.open(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (pages-check)"}), timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace"), ""
    except urllib.error.HTTPError as e:
        return e.code, "", e.headers.get("location", "")
    except OSError as e:
        return 0, str(e), ""


class Page(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.lang = self.title = self.text = ""
        self.meta: dict[str, str] = {}
        self.canonical: list[str] = []
        self.alternate: dict[str, str] = {}
        self.links: list[str] = []
        self.ids: set[str] = set()
        self.details: list[dict] = []  # {"q": 질문, "a": 답}
        self.open: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag not in ("meta", "link", "img", "br", "input", "hr", "source"):
            self.open.append(tag)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "meta":
            self.meta[a.get("name") or a.get("property") or ""] = a.get("content", "")
        elif tag == "details":
            self.details.append({"q": "", "a": ""})
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href", ""))
        elif tag == "link" and a.get("rel") == "alternate":
            self.alternate[a.get("hreflang", "")] = a.get("href", "")
        else:
            self.links += [a[k] for k in ("href", "src", "poster") if a.get(k)]
            self.links += [c.split()[0] for c in a.get("srcset", "").split(",") if c.strip()]

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.open and self.open[-1] == tag:
            self.open.pop()

    def handle_endtag(self, tag):
        if tag in self.open:
            while self.open.pop() != tag:
                pass

    def handle_data(self, data):
        s = data.strip()
        if not s or "script" in self.open or "style" in self.open:
            return
        if "title" in self.open and "head" in self.open:
            self.title += s
        if "main" in self.open:
            self.text += s
        if "details" in self.open:
            self.details[-1]["q" if "summary" in self.open else "a"] += s


def check(base: str) -> list[str]:
    bad: list[str] = []

    def need(ok: bool, where: str, what: str) -> None:
        if not ok:
            bad.append(f"{where}: {what}")

    need(len(PAGES) == 9, "페이지 목록", f"9개가 아니라 {len(PAGES)}개")
    by_path = {p["path"]: p for p in PAGES}
    with ThreadPoolExecutor(6) as pool:
        got = dict(zip(by_path, pool.map(lambda p: fetch(base + p), by_path)))
        pages = {path: Page(html) for path, (status, html, _) in got.items() if status == 200}
        for path, p in by_path.items():
            need(path in pages, path, f"200이 아니라 {got[path][0]} {got[path][2]}")
            if path not in pages:
                continue
            g = pages[path]
            url = SITE + path
            n = len(g.text)
            print(f"{path:14} lang={g.lang} 본문 {n}자  details {len(g.details)}  {g.title}")
            need(bool(g.title), path, "제목이 없음")
            need(("googlesyndication" in got[path][1]) == (not path.endswith("/feedback")), path, "광고 스크립트가 있어야 할 곳에 없거나 없어야 할 곳에 있음")
            need(bool(g.meta.get("description")), path, "설명(meta description)이 없음")
            need(n >= MIN_TEXT_OF.get(path, MIN_TEXT), path, f"본문 글이 적음({n}자)")
            need(g.lang == p["lang"], path, f"lang이 {p['lang']}가 아니라 {g.lang!r}")
            need(g.canonical == [url], path, f"canonical이 {url}가 아니라 {g.canonical}")
            want = {"og:url": url, "og:title": g.title, "og:description": g.meta.get("description"), "og:type": "website", "og:site_name": "PaperLens", "og:locale": {"ko": "ko_KR", "en": "en_US"}[p["lang"]]}
            for k, v in want.items():
                need(g.meta.get(k) == v, path, f"{k}가 {v!r}가 아니라 {g.meta.get(k)!r}")
            pair = by_path.get(p.get("pair", ""))
            langs = {q["lang"]: SITE + q["path"] for q in (p, pair)} if pair else {}
            if pair:
                langs["x-default"] = langs["en"]
            need(g.alternate == langs, path, f"hreflang이 {langs}가 아니라 {g.alternate}")
        for path, p in by_path.items():
            if path.endswith("/features") and path in pages:
                missing = [w for w in features(p["lang"]) if w not in pages[path].text]
                need(not missing, path, f"본문에 없는 기능 글 {len(missing)}개: {missing[:3]}")
                print(f"{path}: 기능 {FEATURES}개의 이름·설명 {FEATURES * 2 - len(missing)}/{FEATURES * 2}")
        for what, of in (("제목", lambda g: g.title), ("설명", lambda g: g.meta.get("description", ""))):
            seen: dict[str, str] = {}
            for path, g in pages.items():
                need(of(g) not in seen, path, f"{what}이 {seen.get(of(g))}와 같음")
                seen.setdefault(of(g), path)
        for path in ("/", "/en"):
            if path in pages:
                d = pages[path].details
                need(len(d) >= MIN_FAQ, path, f"<details>가 {MIN_FAQ}개보다 적음({len(d)}개)")
                for x in d:
                    need(bool(x["q"] and x["a"]), path, f"답이 비어 있음: {x['q']!r}")

        # 안쪽 링크(페이지·그림·파일)와 og:image. 페이지의 자리(#faq)는 그 페이지에 id가 있는지도. 앱 주소(#/…)는 페이지만 본다
        targets: dict[str, str] = {}
        for path, g in pages.items():
            og = g.meta.get("og:image", "")
            need(not og or og.startswith(SITE + "/"), path, f"og:image가 {SITE} 주소가 아님: {og}")
            for link in (*g.links, *([og] if og else [])):
                link = link.removeprefix(SITE) or "/"
                if link.startswith("#"):
                    link = path + link
                if not link.startswith("/") or link.startswith("//"):
                    continue
                url, _, anchor = link.partition("#")
                targets.setdefault(url, path)
                if anchor and not anchor.startswith("/") and url in pages:
                    need(anchor in pages[url].ids, path, f"링크 {link}가 가리키는 자리가 없음")
        for url, (status, _, _) in zip(targets, pool.map(lambda u: fetch(base + u), targets)):
            need(status == 200, targets[url], f"링크 {url}가 열리지 않음({status})")
        print(f"안쪽 링크 {len(targets)}개")

    for path in ("/no-such-page", "/en/no-such-page"):
        need(fetch(base + path)[0] == 404, path, "없는 주소인데 404가 아님")
    for path in by_path:
        if path != "/":
            status, _, to = fetch(base + path + "/")
            need(status == 301 and to.removeprefix(base) == path, path + "/", f"{path}로 옮기지 않음({status} {to})")
    status, text, _ = fetch(f"{base}/{NAVER}")
    need(status == 200 and text == f"naver-site-verification: {NAVER}", f"/{NAVER}", f"네이버 소유 확인 파일이 없거나 내용이 다름({status} {text[:100]!r})")
    print(f"네이버 소유 확인 파일 {status} {len(text)}자")
    status, xml, _ = fetch(base + "/sitemap.xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", xml)
    need(sorted(locs) == sorted(SITE + p for p in by_path), "/sitemap.xml", f"페이지 목록과 다름({status}): {locs}")
    return bad


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    problems = check(sys.argv[1].rstrip("/"))
    for line in problems:
        print("틀림 ", line)
    print(f"실패: {len(problems)}개" if problems else "ok")
    sys.exit(1 if problems else 0)
