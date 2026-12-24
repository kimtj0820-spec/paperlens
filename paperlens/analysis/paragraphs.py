"""글 상자를 문단으로 나누고 붙이기: 들여쓰기, 초록·머리글·단계 이름 떼기, 옆 단, 표로 잡힌 본문."""

from __future__ import annotations

import collections
import re
import statistics
from typing import Optional

from .common import Box, Line, PageRaw, _body_size, _line_size, _line_text, _union
from .font_maps import _strip_subset
from .patterns import DEF_LINE_RE, HEADING_NUM_RE, KEYWORDS_LEAD_RE, KEYWORDS_RE, LIST_ITEM_LINE_RE, STEP_LABEL_RE, TERMINAL_RE
from .rich_text import assemble_line


def _looks_like_prose(bx: Box) -> bool:
    """레이아웃 모델이 '표'로 본 영역이 실제로는 글(초록·키워드 상자 등)인지."""
    texts = [assemble_line(ln.spans)[1] for ln in bx.lines]
    texts = [t for t in texts if t]
    if len(texts) < 3:
        return False
    joined = " ".join(texts)
    long_lines = sum(1 for t in texts if len(t) >= 45)
    digits = sum(c.isdigit() for c in joined)
    sentences = len(re.findall(r"[a-z)\]]\.\s+[A-Z]", joined))
    if re.search(r"\b(keywords?|abstract|a b s t r a c t)\b", joined, re.I) and long_lines >= 3:
        return True
    return long_lines >= 0.6 * len(texts) and sentences >= 2 and digits < 0.08 * len(joined)


def _extend_with_heads(out: list, bx: Box, new: list, cols: list) -> None:
    """bx를 단별로 나눈 상자들(new)을 out에 붙인다. 바로 앞의 머리글들(같은 띠, 상자 위 60pt 안)도 함께 단별로 다시 정렬"""
    run = []
    while out and len(run) < 3 and out[-1].cls in ("section-header", "title") and out[-1].bbox[3] <= bx.bbox[1] + 2 and bx.bbox[1] - out[-1].bbox[3] < 60:
        run.insert(0, out.pop())

    def col_of(b):
        best, bi = -1e9, 0
        for i, (a0, a1) in enumerate(cols):
            ov = min(b.bbox[2], a1) - max(b.bbox[0], a0)
            if ov > best:
                best, bi = ov, i
        return bi

    out.extend(sorted(run + new, key=lambda b: (col_of(b), b.bbox[1])))


def _split_prose_tables(pages: list[PageRaw]) -> None:
    """앞쪽(1~2쪽)의 '표'로 잘못 잡힌 글 상자를 단(column)별 본문 영역으로 나눈다.

    Elsevier 형식의 'ARTICLE INFO | ABSTRACT' 상자가 대표적이다. 나눈 영역은 바로 위의
    머리글(ARTICLE INFO, ABSTRACT)과 단별로 짝지어 읽기 순서를 맞춘다."""
    for pr in pages[:2]:
        W = pr.width
        out: list[Box] = []
        for bx in pr.boxes:
            if not (bx.cls == "table" and bx.lines and _looks_like_prose(bx)):
                out.append(bx)
                continue
            # 줄 시작 x로 단 나누기
            lines = sorted(bx.lines, key=lambda l: l.bbox[0])
            groups: list[list[Line]] = []
            for ln in lines:
                if groups and ln.bbox[0] - max(l.bbox[0] for l in groups[-1]) < 0.08 * W:
                    groups[-1].append(ln)
                else:
                    groups.append([ln])
            new = []
            for g in groups:
                g.sort(key=lambda l: (round((l.bbox[1] + l.bbox[3]) / 2 / 3), l.bbox[0]))
                new.append(Box(page=bx.page, bbox=_union([l.bbox for l in g]), cls="text", lines=g))
            _extend_with_heads(out, bx, new, [(b.bbox[0], b.bbox[2]) for b in new])
        pr.boxes = out


def _split_front_table(pages: list[PageRaw]) -> None:
    """1쪽 위쪽의 '표'가 실은 논문 머리(논문 번호·제목·저자·인용 줄)이면 글자 크기가 같은 줄끼리 글 상자로 나눈다.
    예: SAE 기술 논문은 '2020-01-1572 Published …', 제목(16pt), 저자·소속, 인용 줄을 레이아웃 모델이 한 표로 잡는다.
    표는 제목 후보가 아니어서 파일 이름(논문 번호)이 제목이 되었다. 나눈 상자는 다른 논문처럼 제목·저자·머리글로 정리된다.
    본문보다 1.3배 넘게 큰 줄이 있고, 칸이 나란한 행(진짜 표)이 없을 때만 나눈다."""
    body = _body_size([bx for pr in pages for bx in pr.boxes])

    def cells(lines: list) -> bool:
        for i, a in enumerate(lines):
            for b in lines[i + 1 :]:
                ov = min(a.bbox[3], b.bbox[3]) - max(a.bbox[1], b.bbox[1])
                if ov > 0.5 * min(a.bbox[3] - a.bbox[1], b.bbox[3] - b.bbox[1]):
                    return True
        return False

    for pr in pages[:1]:
        out: list[Box] = []
        for bx in pr.boxes:
            sizes = [_line_size(ln) for ln in bx.lines]
            if not (bx.cls == "table" and bx.lines and bx.bbox[1] < 0.4 * pr.height and max(sizes) >= 1.3 * body and not cells(bx.lines)):
                out.append(bx)
                continue
            groups: list[tuple[list, float]] = []
            for ln, s in zip(bx.lines, sizes):
                if groups and abs(s - groups[-1][1]) < 0.5 and ln.bbox[1] - groups[-1][0][-1].bbox[3] < 1.5 * s:
                    groups[-1][0].append(ln)
                else:
                    groups.append(([ln], s))
            out.extend(Box(page=bx.page, bbox=_union([l.bbox for l in g]), cls="text", lines=g) for g, _ in groups)
        pr.boxes = out


def _side_columns(bx: Box, W: float) -> Optional[tuple[list, list]]:
    """글 상자의 줄들이 서로 가로로 겹치지 않는 왼쪽·오른쪽 두 단으로 나란히 놓였으면 (왼쪽 줄들, 오른쪽 줄들).

    한 문단의 줄들은 가로로 서로 겹치므로(같은 단 안에서 왼쪽 끝이 같다) 나뉘지 않는다. 사이가 넓게 비어 있고
    두 단이 세로로 겹칠 때(나란히 놓였을 때)만 나눈다."""
    lines = [ln for ln in bx.lines if "".join(sp.text for sp in ln.spans).strip()]
    if len(lines) < 4:
        return None
    iv = sorted((ln.bbox[0], ln.bbox[2]) for ln in lines)
    cov = iv[0][1]
    best = None
    for a, b in iv[1:]:
        if a > cov and (best is None or a - cov > best[0]):
            best = (a - cov, cov, a)
        cov = max(cov, b)
    if not best or best[0] < 0.04 * W:
        return None
    split = (best[1] + best[2]) / 2
    left = [ln for ln in lines if ln.bbox[2] <= split]
    right = [ln for ln in lines if ln.bbox[0] >= split]
    if not left or len(right) < 2 or len(left) + len(right) != len(lines):
        return None
    ly0, ly1 = min(l.bbox[1] for l in left), max(l.bbox[3] for l in left)
    ry0, ry1 = min(l.bbox[1] for l in right), max(l.bbox[3] for l in right)
    if min(ly1, ry1) - max(ly0, ry0) < 0.5 * min(ly1 - ly0, ry1 - ry0):
        return None
    key = lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0])  # noqa: E731
    return sorted(left, key=key), sorted(right, key=key)


def _split_side_columns(pages: list[PageRaw]) -> None:
    """앞쪽(1~2쪽)에서 레이아웃 모델이 나란한 두 단을 한 글 상자로 묶은 경우 단별로 나눈다.

    Elsevier의 새 형식이 대표적이다: 왼쪽 'Article info' 아래의 편집 정보('Communicated by …')와 키워드 목록,
    오른쪽 'Abstract' 아래의 초록이 한 상자로 잡혀 줄이 번갈아 섞였다. 왼쪽 단은 'Keywords:' 줄과 빈 줄 간격에서
    다시 나누고, 나눈 상자는 바로 위의 머리글(ARTICLE INFO, ABSTRACT)과 단별로 짝지어 읽기 순서를 맞춘다."""
    for pr in pages[:2]:
        W = pr.width
        out: list[Box] = []
        for bx in pr.boxes:
            sides = _side_columns(bx, W) if bx.cls in ("text", "list-item") else None
            if not sides:
                out.append(bx)
                continue
            left, right = sides
            # 왼쪽 단: 'Keywords:' 줄에서, 그리고 줄 간격이 크게 벌어진 곳에서 나눈다
            tops = [l.bbox[1] for l in left]
            steps = sorted(b - a for a, b in zip(tops, tops[1:]) if b > a)
            pitch = steps[len(steps) // 2] if steps else 0
            groups: list[list[Line]] = []
            for i, ln in enumerate(left):
                t = "".join(sp.text for sp in ln.spans).strip()
                gap_break = bool(groups) and pitch > 0 and ln.bbox[1] - left[i - 1].bbox[1] > 1.45 * pitch
                if not groups or KEYWORDS_LEAD_RE.match(t) or KEYWORDS_RE.match(t) or gap_break:
                    groups.append([ln])
                else:
                    groups[-1].append(ln)
            new = [Box(page=bx.page, bbox=_union([l.bbox for l in g]), cls="text", lines=g) for g in groups]
            new.append(Box(page=bx.page, bbox=_union([l.bbox for l in right]), cls=bx.cls, lines=right))
            cols = [(min(l.bbox[0] for l in left), max(l.bbox[2] for l in left)), (min(l.bbox[0] for l in right), max(l.bbox[2] for l in right))]
            _extend_with_heads(out, bx, new, cols)
        pr.boxes = out


def _is_abstract_head(lines: list) -> bool:
    return re.sub(r"[\s:.—–-]", "", "".join(sp.text for ln in lines for sp in ln.spans)).lower() == "abstract"


def _indent_paragraphs(bx: Box, ended: bool = False) -> list[Box]:
    """한 상자에 든 여러 문단을 첫 줄 들여쓰기로 나눈다. 앞 줄이 짧게 끝나고 다음 줄이 들여 쓰였을 때만 새 문단으로 본다.
    ended: 앞 줄이 문장 부호로 끝나야 한다(본문 영역 어디에나 쓸 때: '… is given by' 아래에 들여 놓인 식 줄은 새 문단이 아니다)."""
    ls = bx.lines
    sizes = [sp.size for ln in ls for sp in ln.spans if sp.text.strip()]
    if len(ls) < 3 or not sizes:
        return [bx]
    size = statistics.median(sizes)
    left, right = min(ln.bbox[0] for ln in ls), max(ln.bbox[2] for ln in ls)
    groups = [[ls[0]]]
    # 앞 줄이 오른쪽 끝까지 꽉 차 있어도, 문장 부호로 끝나고 이 영역의 줄 대부분이 왼쪽 끝에 붙어 있으면(내어 쓴 목록·참고문헌이 아니면) 새 문단
    flush = sum(1 for ln in ls if ln.bbox[0] - left <= 0.3 * size) >= 0.7 * len(ls)
    for prev, ln in zip(ls, ls[1:]):
        indented = 0.6 * size < ln.bbox[0] - left < 4 * size and ln.bbox[1] > prev.bbox[1] + 0.5 * size
        done = bool(TERMINAL_RE.search(_line_text(prev)))
        if indented and ((prev.bbox[2] < right - 2 * size and (not ended or done)) or (ended and done and flush and re.match(r"[A-Z]", _line_text(ln)))):
            groups.append([ln])
        else:
            groups[-1].append(ln)
    return [Box(page=bx.page, bbox=_union([ln.bbox for ln in g]), cls=bx.cls, lines=g) for g in groups] if len(groups) > 1 else [bx]


def _split_lead_label(pages: list[PageRaw]) -> None:
    """앞쪽(1~2쪽) 글 상자의 첫 줄이 'Abstract' 머리글뿐이면 따로 뗀다. 엘스비어는 'A B S T R A C T' 아래 가로줄, 그 밑에 초록인데
    레이아웃 모델이 한 상자로 잡는다. 머리글은 소제목이 되어 원문 그대로 보이고, 번역은 가로줄 밑의 문단에만 덮인다.
    머리글 바로 아래 초록 상자에 문단이 여럿이면(들여쓰기, 줄 사이는 붙어 있음) 문단마다 나눈다."""
    for pr in pages[:2]:
        out: list[Box] = []
        for bx in pr.boxes:
            parts = [bx]
            if (
                bx.cls in ("text", "list-item")
                and len(bx.lines) > 1
                and _is_abstract_head(bx.lines[:1])
                and all(l.bbox[1] >= bx.lines[0].bbox[3] - 1 for l in bx.lines[1:])
            ):
                out.append(Box(page=bx.page, bbox=_union([bx.lines[0].bbox]), cls="section-header", lines=bx.lines[:1]))
                parts = [Box(page=bx.page, bbox=_union([l.bbox for l in bx.lines[1:]]), cls=bx.cls, lines=bx.lines[1:])]
            after_head = bool(out) and out[-1].cls == "section-header" and _is_abstract_head(out[-1].lines)
            for b in parts:
                out.extend(_indent_paragraphs(b) if after_head and b.cls == "text" else [b])
        pr.boxes = out


def _split_step_labels(pages: list[PageRaw]) -> None:
    """글 상자 안 첫 줄이 아닌 자리에 단계 이름표 줄('Step 2: First set of PCE and coordinate transformation:')이 있으면 그 줄부터
    따로 뗀다. 표처럼 늘어선 단계 목록에서 앞 항목('3. Create …')의 끝에 붙어 번역되던 것"""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            cuts = [i for i, ln in enumerate(bx.lines) if i and bx.cls in ("text", "list-item") and STEP_LABEL_RE.match(_line_text(ln)) and ln.bbox[0] - bx.bbox[0] < 2]
            # 한 상자에 든 목록 항목('1) …', '(a) …', '(iv) …', 'Plate 2: …')이 두 줄 넘게 같은 자리에서 시작하면 항목마다 나눈다
            # (번호 줄 앞 줄이 문장 끝이거나 짧을 때만: 낱말 'Plate 2:'처럼 이름표인 번호는 그냥). 한 문단으로 번역되어 항목 번호가 줄 가운데에 섞이던 것
            items = [i for i, ln in enumerate(bx.lines) if bx.cls in ("text", "list-item") and LIST_ITEM_LINE_RE.match(_line_text(ln))] if len(bx.lines) >= 2 else []
            xs = [bx.lines[i].bbox[0] for i in items]
            aligned = [i for i, x in zip(items, xs) if sum(1 for y in xs if abs(y - x) <= 3) >= 2 or abs(x - bx.bbox[0]) <= 3]
            # 기호 정의 줄('N = number of possible realizations', 'l = number of values …')이 두 줄 넘게 같은 자리에서 시작하면 줄마다 나눈다
            # (한 문단으로 번역되어 'N = … 수 L = … 수'처럼 정의가 한 줄에 붙던 것)
            defs = [i for i, ln in enumerate(bx.lines) if bx.cls == "text" and DEF_LINE_RE.match(_line_text(ln))]
            dx = [bx.lines[i].bbox[0] for i in defs]
            defs = [i for i, x in zip(defs, dx) if sum(1 for y in dx if abs(y - x) <= 3) >= 2]
            if len(defs) >= 2:
                cuts += [-i for i in defs if i and -i not in cuts]
            if len(aligned) >= 2:
                for i in aligned:
                    prev = bx.lines[i - 1] if i else None
                    named = bool(re.match(r"^\s*[A-Z][a-z]+ \d+:", _line_text(bx.lines[i])))
                    if prev is not None and (named or re.search(r"[.;:)]\s*$", _line_text(prev)) or prev.bbox[2] < bx.bbox[2] - 8) and i not in cuts:
                        cuts.append(-i)  # (음수: 이름표 한 줄만이 아니라 다음 번호 줄까지가 한 항목)
            cuts = sorted(cuts, key=abs)
            if not cuts:
                out.append(bx)
                continue
            starts = [abs(c) for c in cuts]
            for a, b in zip([0] + starts, starts + [len(bx.lines)]):
                for part in ([bx.lines[a:a + 1], bx.lines[a + 1:b]] if a in cuts else [bx.lines[a:b]]):
                    if part:
                        out.append(Box(page=bx.page, bbox=_union([l.bbox for l in part]), cls=bx.cls, level=bx.level, lines=part))
        pr.boxes = out


def _split_title_lead(pages: list[PageRaw]) -> None:
    """1쪽 제목 상자 맨 위에 작은 글자 줄(학회·학술지 이름 등)이 같이 잡히면 따로 뗀다.
    예: Procedia의 'X International Conference …, EURODYN 2017'(12pt) 바로 아래 제목(17pt)을 레이아웃 모델이 한 상자로 잡는다.
    뗀 줄은 제목 위의 글이라 머리글(meta)로 정리된다. 제목 아래 작은 줄은 부제일 수 있어 그대로 둔다.
    그 쪽에서 가장 큰 글자의 상자이고 쪽 위쪽 40% 안에 있을 때만 뗀다(레이아웃 모델이 제목을 그냥 글로 보기도 해서 종류는 보지 않는다)."""

    def size(ln: Line) -> float:
        return max((sp.size for sp in ln.spans if sp.text.strip()), default=0)

    for pr in pages[:1]:
        # (문단 첫 글자를 크게 쓴 드롭캡 'U' 한 글자 줄은 빼고 잰다: SAE 논문에서 제목보다 커서 제목 위의 '2022-01-0951 Published …' 줄을 떼지 못했다)
        top = max((size(ln) for bx in pr.boxes for ln in bx.lines if len(_line_text(ln).strip()) > 2), default=0)
        out: list[Box] = []
        for bx in pr.boxes:
            sizes = [size(ln) for ln in bx.lines]
            big = max(sizes, default=0)
            lead = next((i for i, s in enumerate(sizes) if s >= 0.85 * big), 0)
            # (SAE 논문 번호·게재일 줄 '2022-01-0951 Published 15 Jun 2022'은 제목보다 큰 소제목(18pt)이 있는 쪽에서도 뗀다)
            pub = lead and all(re.search(r"^\s*\d{4}-\d{2}-\d{4}\b|\bPublished\s+\d", _line_text(l)) for l in bx.lines[:lead])
            if lead and bx.cls in ("title", "text", "section-header") and (big >= 0.95 * top or pub) and bx.bbox[1] < 0.4 * pr.height:
                out.append(Box(page=bx.page, bbox=_union([l.bbox for l in bx.lines[:lead]]), cls="text", lines=bx.lines[:lead]))
                out.append(Box(page=bx.page, bbox=_union([l.bbox for l in bx.lines[lead:]]), cls=bx.cls, lines=bx.lines[lead:]))
            else:
                out.append(bx)
        pr.boxes = out


def _promote_styled_headings(pages: list[PageRaw]) -> None:
    """번호 붙은 한 줄 글이 이 논문의 번호 제목과 같은 모양(글꼴·크기, 본문과 다른 모양)이면 제목으로: 레이아웃 모델이 끝에 쌍점이
    붙은 제목('6.6. Experimental Observations:', '6.7. . FEA observations:')을 본문으로 잡았다"""
    def style(bx: Box):
        w = collections.Counter()
        for ln in bx.lines:
            for sp in ln.spans:
                if sp.text.strip():
                    w[(_strip_subset(sp.font), round(sp.size, 1))] += len(sp.text.strip())
        return max(w.items(), key=lambda kv: kv[1])[0] if w else None

    boxes = [bx for pr in pages for bx in pr.boxes]
    body = collections.Counter()
    for bx in boxes:
        if bx.cls in ("text", "list-item"):
            st = style(bx)
            if st:
                body[st] += sum(len(_line_text(l)) for l in bx.lines)
    if not body:
        return
    body_style = body.most_common(1)[0][0]
    head = {style(bx) for bx in boxes if bx.cls == "section-header" and HEADING_NUM_RE.match(" ".join(_line_text(l) for l in bx.lines))}
    head.discard(None)
    head.discard(body_style)
    if not head:
        return
    for bx in boxes:
        if bx.cls not in ("text", "list-item", "orphan") or len(bx.lines) != 1:
            continue
        t = _line_text(bx.lines[0]).strip()
        if len(t) <= 90 and HEADING_NUM_RE.match(t) and not re.search(r"[.!?]$", t) and style(bx) in head:
            bx.cls = "section-header"


def _join_split_paragraphs(pages: list[PageRaw]) -> None:
    """레이아웃 모델이 한 문단을 위아래 두 글 상자로 자른 것을 다시 하나로. 줄 간격이 바뀌는 곳(큰 괄호가 든 줄부터 줄이 벌어짐)에서
    잘려, 두 상자에 번역을 줄 수대로 나눠 넣다 보니 아래 상자 번역이 위 상자 끝줄을 덮었다(0603 27쪽 'Shown in Fig. 21 …').
    잇는 조건: 차례로 붙은 두 글 상자, 같은 단 폭(양 끝 3pt 안), 사이가 반 줄 안(겹쳐도 됨), 위 상자 끝줄이 오른쪽 끝까지 차고,
    아래 상자 첫 줄이 들여 쓰이지 않음(새 문단은 `_indent_paragraphs`가 이미 들여쓰기로 나눴다)."""
    for pr in pages:
        out: list[Box] = []
        for bx in pr.boxes:
            a = out[-1] if out else None
            # (아래 상자가 두 줄 넘게: 단의 오른쪽 끝을 그 줄들로 안다. 한 줄 상자 둘이면 끝줄이 차 있는지 알 수 없다 — 'Plate 2:' 목록 줄, 1쪽 날짜 줄)
            if a is not None and a.cls == bx.cls == "text" and a.lines and len(bx.lines) >= 2 and not getattr(a, "_publication", False) and not getattr(bx, "_publication", False):
                sizes = [sp.size for ln in a.lines + bx.lines for sp in ln.spans if sp.text.strip()]
                size = statistics.median(sizes) if sizes else 0.0
                last = max(a.lines, key=lambda l: l.bbox[3])
                first = min(bx.lines, key=lambda l: l.bbox[1])
                if (
                    size
                    and abs(a.bbox[0] - bx.bbox[0]) <= 3
                    and abs(a.bbox[2] - bx.bbox[2]) <= 3
                    and first.bbox[1] - last.bbox[3] <= 0.5 * size
                    and first.bbox[1] > last.bbox[1] + 0.5 * size
                    and last.bbox[2] >= max(a.bbox[2], bx.bbox[2]) - size
                    and first.bbox[0] - min(a.bbox[0], bx.bbox[0]) <= 0.3 * size
                    # (아래 상자 줄 대부분이 왼쪽 끝에: 내어 쓴 참고문헌은 항목 첫 줄만 왼쪽 끝이라 다음 항목 상자를 잇지 않는다)
                    and sum(1 for l in bx.lines if l.bbox[0] - bx.bbox[0] <= 0.3 * size) >= 0.7 * len(bx.lines)
                ):
                    a.lines = a.lines + bx.lines
                    a.bbox = _union([a.bbox, bx.bbox])
                    continue
            out.append(bx)
        pr.boxes = out
