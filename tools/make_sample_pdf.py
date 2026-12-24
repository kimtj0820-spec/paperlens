"""웹 체험판·온보딩 1클릭 즉시 체험용 샘플 논문 PDF와 구조 JSON을 만든다.

KAN: Kolmogorov-Arnold Networks (Liu et al., arXiv:2404.19756, ICLR 2025)의 짧은 발췌를 2쪽 학술 논문 형태로 조판하고,
실제 그려진 글자 상자 좌표(bbox·lay)를 그대로 재어 frontend/src/welcome/samplePaperData.json으로 저장한다.
원 논문은 CC BY 4.0(https://creativecommons.org/licenses/by/4.0/, arXiv에서 2026-12-21 확인): 다시 배포할 수 있지만
출처·라이선스·바꾼 점을 밝혀야 한다(PDF 머리말·꼬리말과 NOTICE). 바꾼 점: 발췌만, 장·식·참고문헌 번호 새로 매김,
따옴표·대시를 ASCII로, Fig. 1은 단순화해 다시 그림, Table 1은 본문 내용으로 새로 정리.
글꼴: 본문은 PDF 기본 글꼴(WinAnsi라 ASCII만), 저자 줄은 Hahmlet(paperlens/fonts, OFL: Soljačić의 č·ć), 수식의 그리스 문자는 Symbol.
"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
OUT_PDF = ROOT / "frontend" / "public" / "sample" / "kan.pdf"
OUT_JSON = ROOT / "frontend" / "src" / "welcome" / "samplePaperData.json"
SERIF = ROOT / "paperlens" / "fonts" / "pl-serif-400.ttf"
SOURCE = (
    "Source: Z. Liu, Y. Wang, S. Vaidya, F. Ruehle, J. Halverson, M. Soljačić, T. Y. Hou, M. Tegmark. KAN: Kolmogorov-Arnold Networks. "
    "arXiv:2404.19756 (ICLR 2025). Licensed under CC BY 4.0 (creativecommons.org/licenses/by/4.0). Changes: short excerpts only; "
    "sections, equations and references renumbered; typography simplified; Fig. 1 redrawn in simplified form; Table 1 compiled from the text."
)


def build() -> None:
    OUT_PDF.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    W, H = 612.0, 792.0  # US Letter
    ML, MR = 64.0, 64.0
    CW = W - ML - MR

    blocks: list[dict] = []
    segments: list[dict] = []
    toc: list[dict] = []
    seg_i = 0
    blk_i = 0

    def add_text_block(
        page,
        pno: int,
        rect,
        text: str,
        kind: str,
        *,
        fontname: str = "tiro",
        fontsize: float = 10.2,
        lineheight: float = 1.32,
        align: int = 0,
        bold: bool = False,
        color=(0.08, 0.08, 0.08),
        translatable: bool = True,
        level: int = 0,
        fontfile=None,
    ) -> float:
        nonlocal seg_i, blk_i
        r = pymupdf.Rect(rect)
        rc = page.insert_textbox(
            r,
            text,
            fontname=fontname,
            fontfile=fontfile,
            fontsize=fontsize,
            lineheight=lineheight,
            align=align,
            color=color,
        )
        if rc < 0:
            raise RuntimeError(f"Text overflow ({rc}) in {kind}: {text[:40]}")
        d = page.get_text("dict", clip=r)
        xs0, ys0, xs1, ys1 = [], [], [], []
        lines = 0
        for b in d["blocks"]:
            if b.get("type") == 0:
                for ln in b["lines"]:
                    lines += 1
                    bx0, by0, bx1, by1 = ln["bbox"]
                    xs0.append(bx0)
                    ys0.append(by0)
                    xs1.append(bx1)
                    ys1.append(by1)
        if xs0:
            tb = [round(min(xs0), 1), round(min(ys0), 1), round(max(xs1), 1), round(max(ys1), 1)]
            bb = [round(r.x0, 1), round(min(ys0) - 1.0, 1), round(r.x1, 1), round(max(ys1) + 1.5, 1)]
        else:
            tb = [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]
            bb = tb[:]
        blk_i += 1
        seg_i += 1
        bid = f"b{blk_i}"
        sid = f"s{seg_i}"
        al_map = {0: "l", 1: "c", 2: "r", 3: "j"}
        lay: dict = {
            "fs": round(fontsize, 1),
            "nl": max(1, lines),
            "lp": round(fontsize * lineheight, 1),
            "al": al_map.get(align, "l"),
            "tb": tb,
        }
        if bold:
            lay["b"] = 1
        blocks.append({"id": bid, "page": pno, "bbox": bb, "kind": kind, "seg": sid, "lay": lay})
        segments.append(
            {
                "id": sid,
                "kind": kind,
                "level": level,
                "page": pno,
                "blocks": [bid],
                "text": text,
                "plain": text,
                "translatable": translatable,
            }
        )
        if kind == "heading":
            toc.append({"title": text, "page": pno, "level": level, "seg": sid})
        return bb[3]

    def add_non_text_block(pno: int, bb: list[float], kind: str, text: str) -> str:
        nonlocal seg_i, blk_i
        blk_i += 1
        seg_i += 1
        bid, sid = f"b{blk_i}", f"s{seg_i}"
        box = [round(v, 1) for v in bb]
        blocks.append({"id": bid, "page": pno, "bbox": box, "kind": kind, "seg": sid})
        segments.append(
            {
                "id": sid,
                "kind": kind,
                "level": 0,
                "page": pno,
                "blocks": [bid],
                "text": text,
                "plain": text,
                "translatable": False,
            }
        )
        return sid

    # ==================== PAGE 1 ====================
    p1 = doc.new_page(width=W, height=H)
    p1.insert_text(
        (ML, 42),
        "Excerpt from arXiv:2404.19756v5 (ICLR 2025)  |  CC BY 4.0  |  Shortened and re-typeset for the PaperLens sample",
        fontname="helv",
        fontsize=7.6,
        color=(0.42, 0.42, 0.45),
    )
    p1.draw_line((ML, 48), (W - MR, 48), color=(0.82, 0.82, 0.85), width=0.6)

    y = add_text_block(
        p1,
        1,
        (ML, 64, W - MR, 108),
        "KAN: Kolmogorov-Arnold Networks",
        "title",
        fontname="tibo",
        fontsize=19,
        lineheight=1.2,
        align=1,
        bold=True,
        translatable=False,
    )
    y = add_text_block(
        p1,
        1,
        (ML + 20, y + 8, W - MR - 20, y + 52),
        "Ziming Liu, Yixuan Wang, Sachin Vaidya, Fabian Ruehle,\n"
        "James Halverson, Marin Soljačić, Thomas Y. Hou, Max Tegmark\n"
        "MIT  |  Caltech  |  Northeastern University  |  NSF IAIFI (2024)",
        "author",
        fontname="serif",
        fontfile=str(SERIF),
        fontsize=8.8,
        lineheight=1.35,
        align=1,
        color=(0.25, 0.25, 0.28),
        translatable=False,
    )
    p1.draw_line((ML, y + 10), (W - MR, y + 10), color=(0.18, 0.18, 0.20), width=0.8)

    y = add_text_block(
        p1,
        1,
        (ML, y + 18, W - MR, y + 42),
        "Abstract",
        "heading",
        fontname="tibo",
        fontsize=11.4,
        align=1,
        bold=True,
        level=1,
        translatable=False,
    )
    y = add_text_block(
        p1,
        1,
        (ML + 18, y + 6, W - MR - 18, y + 135),
        "Inspired by the Kolmogorov-Arnold representation theorem, we propose Kolmogorov-Arnold Networks (KANs) as promising alternatives to Multi-Layer Perceptrons (MLPs). "
        'While MLPs have fixed activation functions on nodes ("neurons"), KANs have learnable activation functions on edges ("weights"). '
        "KANs have no linear weights at all - every weight parameter is replaced by a univariate function parametrized as a spline. "
        "We show that this seemingly simple change makes KANs outperform MLPs in terms of accuracy and interpretability, on small-scale AI + Science tasks.",
        "abstract",
        fontname="tiro",
        fontsize=9.6,
        lineheight=1.36,
        align=3,
    )
    p1.draw_line((ML, y + 10), (W - MR, y + 10), color=(0.82, 0.82, 0.85), width=0.6)

    col_gap = 20.0
    col_w = (CW - col_gap) / 2
    c1x0, c1x1 = ML, ML + col_w
    c2x0, c2x1 = ML + col_w + col_gap, W - MR
    col_top = y + 20

    # Column 1
    y1 = add_text_block(p1, 1, (c1x0, col_top, c1x1, col_top + 24), "1. Introduction", "heading", fontname="tibo", fontsize=11.0, bold=True, level=1)
    y1 = add_text_block(
        p1,
        1,
        (c1x0, y1 + 6, c1x1, y1 + 170),
        "Multi-layer perceptrons (MLPs) [1], also known as fully-connected feedforward neural networks, are foundational building blocks of today's deep learning models. "
        "The importance of MLPs can never be overstated, since they are the default models in machine learning for approximating nonlinear functions, due to their expressive power guaranteed by the universal approximation theorem [2]. "
        "However, are MLPs the best nonlinear regressors we can build?",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )
    y1 = add_text_block(
        p1,
        1,
        (c1x0, y1 + 9, c1x1, y1 + 170),
        "We propose a promising alternative to MLPs, called Kolmogorov-Arnold Networks (KANs). "
        "Whereas MLPs are inspired by the universal approximation theorem, KANs are inspired by the Kolmogorov-Arnold representation theorem [3]. "
        "Like MLPs, KANs have fully-connected structures. "
        'However, while MLPs place fixed activation functions on nodes ("neurons"), KANs place learnable activation functions on edges ("weights"), as illustrated in Fig. 1.',
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )
    y1 = add_text_block(
        p1,
        1,
        (c1x0, y1 + 9, c1x1, y1 + 170),
        "As a result, KANs have no linear weight matrices at all: instead, each weight parameter is replaced by a learnable 1D function parametrized as a spline. "
        "KANs' nodes simply sum incoming signals without applying any non-linearities. "
        "One might worry that KANs are hopelessly expensive, since each MLP's weight parameter becomes KAN's spline function. "
        "Fortunately, KANs usually allow much smaller computation graphs than MLPs.",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )

    # Column 2
    y2 = add_text_block(p1, 1, (c2x0, col_top, c2x1, col_top + 24), "2. Kolmogorov-Arnold Networks", "heading", fontname="tibo", fontsize=11.0, bold=True, level=1)
    y2 = add_text_block(
        p1,
        1,
        (c2x0, y2 + 6, c2x1, y2 + 170),
        "Multi-Layer Perceptrons (MLPs) are inspired by the universal approximation theorem. "
        "We instead focus on the Kolmogorov-Arnold representation theorem, which can be realized by a new type of neural network called Kolmogorov-Arnold networks (KAN). "
        "Since all functions to be learned are univariate functions, we can parametrize each 1D function as a B-spline curve, with learnable coefficients of local B-spline basis functions.",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )

    # Fig. 1: MLP(왼쪽, 노드에 고정 활성화 σ, 엣지는 선형 가중치) 대 KAN(오른쪽, 엣지에 학습하는 1차원 함수, 노드는 합)
    fig_top = y2 + 12
    fig_bot = fig_top + 206
    p1.draw_rect((c2x0, fig_top, c2x1, fig_bot), color=(0.78, 0.80, 0.84), fill=(0.975, 0.98, 0.992), width=0.8)
    ink, blue = (0.25, 0.27, 0.32), (0.15, 0.35, 0.72)
    mid = (c2x0 + c2x1) / 2
    p1.draw_line((mid, fig_top + 10), (mid, fig_bot - 10), color=(0.85, 0.86, 0.89), width=0.6)
    for x0, x1, kan, label, legend in (
        (c2x0 + 6, mid - 6, False, "(a) MLP", "fixed activations on nodes\nlearnable weights on edges"),
        (mid + 6, c2x1 - 6, True, "(b) KAN", "learnable activations on edges\nsum operation on nodes"),
    ):
        pw = x1 - x0
        p1.insert_textbox((x0, fig_top + 9, x1, fig_top + 23), label, fontname="hebo", fontsize=8.1, align=1, color=(0.15, 0.28, 0.56))
        layers = [
            [(x0 + pw * f, fig_top + 150) for f in (0.3, 0.7)],
            [(x0 + pw * f, fig_top + 100) for f in (0.16, 0.5, 0.84)],
            [(x0 + pw * 0.5, fig_top + 48)],
        ]
        for lo, hi in zip(layers, layers[1:]):
            for a in lo:
                for b in hi:
                    p1.draw_line(a, b, color=ink if not kan else (0.55, 0.62, 0.78), width=0.6)
                    if kan:  # 엣지 가운데의 작은 곡선 = 학습하는 1차원 함수(스플라인)
                        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                        p1.draw_rect((mx - 5.5, my - 3.6, mx + 5.5, my + 3.6), color=None, fill=(0.975, 0.98, 0.992))
                        p1.draw_bezier((mx - 5, my + 2.4), (mx - 1.6, my - 6), (mx + 1.6, my + 6), (mx + 5, my - 2.4), color=blue, width=0.9)
        for li, layer in enumerate(layers):
            for x, y in layer:
                if kan:
                    p1.draw_circle((x, y), 4.2, color=ink, fill=(0.3, 0.32, 0.38), width=0.6)
                else:
                    p1.draw_circle((x, y), 7, color=ink, fill=(0.99, 0.93, 0.82) if li == 1 else (1, 1, 1), width=0.7)
                    if li == 1:
                        p1.insert_text((x - 3, y + 2.6), "s", fontname="symb", fontsize=8.5, color=(0.1, 0.1, 0.12))  # Symbol의 s = σ
            if li == 0:
                for i, (x, y) in enumerate(layer):
                    p1.insert_text((x - 4, y + 16), f"x{i + 1}", fontname="tiit", fontsize=7.4, color=(0.2, 0.2, 0.24))
        p1.insert_textbox((x0, fig_top + 176, x1, fig_top + 202), legend, fontname="helv", fontsize=6.6, align=1, color=(0.25, 0.25, 0.3))

    add_non_text_block(1, [c2x0, fig_top, c2x1, fig_bot], "figure", "[Figure 1: MLP vs. KAN]")
    add_text_block(
        p1,
        1,
        (c2x0, fig_bot + 6, c2x1, fig_bot + 60),
        "Fig. 1. Multi-Layer Perceptrons (MLPs) vs. Kolmogorov-Arnold Networks (KANs): fixed activation functions on nodes vs. learnable activation functions on edges (simplified redrawing of the original Figure 0.1).",
        "caption",
        fontname="tiro",
        fontsize=8.5,
        lineheight=1.3,
        align=0,
    )
    p1.insert_text((W / 2 - 4, H - 28), "1", fontname="tiro", fontsize=9.5, color=(0.4, 0.4, 0.42))

    # ==================== PAGE 2 ====================
    p2 = doc.new_page(width=W, height=H)
    p2.insert_text(
        (ML, 42),
        "KAN: Kolmogorov-Arnold Networks  |  PaperLens sample excerpt (CC BY 4.0, changes made: see the note below)",
        fontname="helv",
        fontsize=7.6,
        color=(0.42, 0.42, 0.45),
    )
    p2.draw_line((ML, 48), (W - MR, 48), color=(0.82, 0.82, 0.85), width=0.6)

    def draw_math(page, x, y, parts, size=9.4, color=(0.08, 0.08, 0.1)):
        """수식 한 줄. 조각: (글, 글꼴) = 이어 쓰기, (아래, 위, None) = 앞 기호의 아래·위 첨자를 같은 자리에, ("o",) = 합성 기호 ∘.
        글꼴 'symb'은 Symbol 글꼴의 자리 글자로 쓴다(F = Φ, f = φ, chr(0xE5) = ∑)"""
        for part in parts:
            if len(part) == 1:
                page.draw_circle((x + 3.2, y - size * 0.3), size * 0.17, color=color, width=0.6)
                x += 6.4
            elif len(part) == 3:
                fs, w = size * 0.66, 0.0
                for txt, dy in ((part[0], size * 0.34), (part[1], -size * 0.44)):
                    if txt:
                        page.insert_text((x, y + dy), txt, fontname="tiit", fontsize=fs, color=color)
                        w = max(w, pymupdf.get_text_length(txt, fontname="tiit", fontsize=fs))
                x += w + 1.2
            else:
                txt, font = part
                fs = size * 1.3 if txt == chr(0xE5) else size
                page.insert_text((x, y + (size * 0.12 if txt == chr(0xE5) else 0)), txt, fontname=font, fontsize=fs, color=color)
                x += pymupdf.get_text_length(txt, fontname=font, fontsize=fs)
        return x

    def add_equation(page, pno, top, parts, number, text):
        bot = top + 36
        page.draw_rect((c1x0, top, c1x1, bot), color=(0.90, 0.91, 0.94), fill=(0.985, 0.987, 0.992), width=0.5)
        draw_math(page, c1x0 + 10, top + 22, parts)
        page.insert_text((c1x1 - 18, top + 22), number, fontname="tiro", fontsize=9.2, color=(0.1, 0.1, 0.12))
        add_non_text_block(pno, [c1x0, top, c1x1, bot], "formula", f"{text}   {number}")
        return bot

    # Col 1
    y1 = add_text_block(p2, 2, (c1x0, 62, c1x1, 100), "3. Kolmogorov-Arnold Representation Theorem", "heading", fontname="tibo", fontsize=11.0, bold=True, level=1)
    y1 = add_text_block(
        p2,
        2,
        (c1x0, y1 + 6, c1x1, y1 + 160),
        "Vladimir Arnold and Andrey Kolmogorov established that if f is a multivariate continuous function on a bounded domain, then f can be written as a finite composition of continuous functions of a single variable and the binary operation of addition. "
        "More specifically, a smooth function f on [0,1]^n can be written as Eq. (1), using univariate inner and outer functions.",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )
    sigma = (chr(0xE5), "symb")
    eq1_bot = add_equation(
        p2, 2, y1 + 10,
        [("f(x) = ", "tiit"), sigma, ("q=1", "2n+1", None), ("F", "symb"), ("q", None, None), ("(", "tiro"), sigma, ("p=1", "n", None),
         ("f", "symb"), ("q,p", None, None), ("(x", "tiit"), ("p", None, None), ("))", "tiro")],
        "(1)",
        "f(x) = Σ_{q=1}^{2n+1} Φ_q( Σ_{p=1}^{n} φ_{q,p}(x_p) )",
    )
    y1 = add_text_block(
        p2,
        2,
        (c1x0, eq1_bot + 10, c1x1, eq1_bot + 170),
        "In a sense, they showed that the only true multivariate function is addition, since every other function can be written using univariate functions and sum. "
        "However, these 1D functions can be non-smooth and even fractal, so they may not be learnable in practice [4]. "
        "Because of this pathological behavior, the Kolmogorov-Arnold representation theorem was basically sentenced to death in machine learning, regarded as theoretically sound but practically useless [4].",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )
    y1 = add_text_block(p2, 2, (c1x0, y1 + 14, c1x1, y1 + 38), "4. KAN Architecture", "heading", fontname="tibo", fontsize=11.0, bold=True, level=1)
    y1 = add_text_block(
        p2,
        2,
        (c1x0, y1 + 6, c1x1, y1 + 170),
        "It turns out that a KAN layer with n_in-dimensional inputs and n_out-dimensional outputs can be defined as a matrix of 1D functions. "
        "The Kolmogorov-Arnold representations in Eq. (1) are simply compositions of two KAN layers. "
        "Now it becomes clear what it means to have deeper Kolmogorov-Arnold representations: simply stack more KAN layers! "
        "A general KAN network is a composition of L layers, as in Eq. (2).",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )
    y1 = add_equation(
        p2, 2, y1 + 10,
        [("KAN(x) = (", "tiit"), ("F", "symb"), ("L-1", None, None), ("o",), ("F", "symb"), ("L-2", None, None), ("o",), ("... ", "tiro"), ("o",),
         ("F", "symb"), ("1", None, None), ("o",), ("F", "symb"), ("0", None, None), (") x", "tiit")],
        "(2)",
        "KAN(x) = (Φ_{L-1} ∘ Φ_{L-2} ∘ ... ∘ Φ_1 ∘ Φ_0) x",
    )

    # Col 2
    y2 = add_text_block(
        p2,
        2,
        (c2x0, 62, c2x1, 102),
        "Table 1. MLPs vs. KANs, compiled from the text of the original paper (training speed compared at the same number of parameters).",
        "caption",
        fontname="tiro",
        fontsize=8.6,
        lineheight=1.3,
        align=0,
    )
    tbl_top = y2 + 6
    cols = [c2x0, c2x0 + 58, c2x0 + 144, c2x1]  # 칸 너비: 'Universal approximation'(78pt)·'representation theorem'(76pt)이 한 줄에 들게
    rows = [
        ("", "MLP", "KAN"),
        ("Inspired by", "Universal approximation theorem", "Kolmogorov-Arnold representation theorem"),
        ("Activation functions", "Fixed, on nodes", "Learnable, on edges"),
        ("Linear weights", "Weight matrices", "None (1D splines)"),
        ("Training speed", "Fast", "About 10x slower"),
    ]
    tbl_bot = tbl_top + 20 + 26 * (len(rows) - 1)
    p2.draw_rect((c2x0, tbl_top, c2x1, tbl_bot), color=(0.75, 0.77, 0.82), fill=(0.99, 0.99, 1.0), width=0.6)
    p2.draw_line((c2x0, tbl_top + 20), (c2x1, tbl_top + 20), color=(0.25, 0.25, 0.3), width=0.8)
    for idx, rdata in enumerate(rows):
        ry0 = tbl_top if idx == 0 else tbl_top + 20 + 26 * (idx - 1)
        if idx > 1:
            p2.draw_line((c2x0 + 4, ry0), (c2x1 - 4, ry0), color=(0.88, 0.89, 0.92), width=0.5)
        for ci, txt in enumerate(rdata):
            bold = idx == 0 or ci == 0
            cell = (cols[ci] + 4, ry0 + 6, cols[ci + 1] - 2, ry0 + (20 if idx == 0 else 26))
            if p2.insert_textbox(cell, txt, fontname="hebo" if bold else "helv", fontsize=7.3, lineheight=1.15, color=(0.12, 0.14, 0.2)) < 0:
                raise RuntimeError(f"표 칸에 글이 넘침(그려지지 않음): {txt}")
    add_non_text_block(2, [c2x0, tbl_top, c2x1, tbl_bot], "table", "Table 1: MLP vs. KAN (inspired by, activation functions, linear weights, training speed)")

    y2 = add_text_block(p2, 2, (c2x0, tbl_bot + 16, c2x1, tbl_bot + 40), "5. Should I Use KANs or MLPs?", "heading", fontname="tibo", fontsize=11.0, bold=True, level=1)
    y2 = add_text_block(
        p2,
        2,
        (c2x0, y2 + 6, c2x1, y2 + 170),
        "Currently, the biggest bottleneck of KANs lies in its slow training. "
        "KANs are usually 10x slower than MLPs, given the same number of parameters. "
        "We should be honest that we did not try hard to optimize KANs' efficiency though, so we deem KANs' slow training more as an engineering problem to be improved in the future rather than a fundamental limitation.",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )
    y2 = add_text_block(
        p2,
        2,
        (c2x0, y2 + 9, c2x1, y2 + 170),
        "If one wants to train a model fast, one should use MLPs. "
        "In other cases, however, KANs should be comparable or better than MLPs, which makes them worth trying. "
        "In short, if you care about interpretability and/or accuracy, and slow training is not a major concern, we suggest trying KANs, at least for small-scale AI + Science problems.",
        "text",
        fontname="tiro",
        fontsize=9.5,
        lineheight=1.35,
        align=3,
    )

    y2 = add_text_block(p2, 2, (c2x0, y2 + 14, c2x1, y2 + 36), "References", "heading", fontname="tibo", fontsize=10.8, bold=True, level=1, translatable=False)
    refs = [
        "[1] S. Haykin. Neural Networks: A Comprehensive Foundation. Prentice Hall PTR, 1994.",
        "[2] K. Hornik, M. Stinchcombe, and H. White. Multilayer feedforward networks are universal approximators. Neural Networks, 2(5):359-366, 1989.",
        "[3] A. N. Kolmogorov. On the representation of continuous functions of many variables by superposition of continuous functions of one variable and addition. Doklady Akademii Nauk, 114:953-956, 1957.",
        "[4] F. Girosi and T. Poggio. Representation properties of networks: Kolmogorov's theorem is irrelevant. Neural Computation, 1(4):465-469, 1989.",
    ]
    for rt in refs:
        y2 = add_text_block(p2, 2, (c2x0, y2 + 4, c2x1, y2 + 44), rt, "reference", fontname="tiro", fontsize=8.3, lineheight=1.3, align=0, translatable=False)
    if max(y1, y2) > H - 76:
        raise RuntimeError(f"2쪽 본문이 아래 출처 글과 겹침: {max(y1, y2):.0f}")

    # 출처·라이선스·바꾼 점(CC BY 4.0의 조건). 문단이 아니라 꼬리말이라 구조(blocks)에는 넣지 않는다
    p2.draw_line((ML, H - 70), (W - MR, H - 70), color=(0.82, 0.82, 0.85), width=0.6)
    if p2.insert_textbox((ML, H - 66, W - MR, H - 36), SOURCE, fontname="serif", fontfile=str(SERIF), fontsize=6.6, lineheight=1.3, color=(0.4, 0.4, 0.44)) < 0:
        raise RuntimeError("출처 글이 상자를 넘침")
    p2.insert_text((W / 2 - 4, H - 24), "2", fontname="tiro", fontsize=9.5, color=(0.4, 0.4, 0.42))

    doc.subset_fonts()  # 넣은 Hahmlet은 쓴 글자만 남긴다(통째로면 약 450KB)
    doc.save(OUT_PDF, deflate=True, garbage=3)
    tr_segs = [s for s in segments if s["translatable"]]
    structure = {
        "version": 18,
        "layout": {"engine": "own", "model": "full-v4"},
        "pageCount": 2,
        "pages": [
            {"w": W, "h": H, "rotation": 0, "chars": 2100, "scanned": False, "empty": False, "garbled": False},
            {"w": W, "h": H, "rotation": 0, "chars": 2200, "scanned": False, "empty": False, "garbled": False},
        ],
        "blocks": blocks,
        "segments": segments,
        "toc": toc,
        "title": "KAN: Kolmogorov-Arnold Networks",
        "warnings": [],
        "stats": {
            "bodySize": 9.5,
            "kinds": {
                "heading": sum(1 for b in blocks if b["kind"] == "heading"),
                "caption": sum(1 for b in blocks if b["kind"] == "caption"),
                "footnote": 0,
                "formula": sum(1 for b in blocks if b["kind"] == "formula"),
                "table": sum(1 for b in blocks if b["kind"] == "table"),
                "figure": sum(1 for b in blocks if b["kind"] == "figure"),
            },
            "translatableChars": sum(len(s["text"]) for s in tr_segs),
            "translatableSegments": len(tr_segs),
            "seconds": 0.8,
        },
    }
    OUT_JSON.write_text(json.dumps(structure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"PDF: {OUT_PDF} ({OUT_PDF.stat().st_size} bytes)")
    print(f"JSON: {OUT_JSON} ({len(segments)} segments, {len(tr_segs)} translatable)")
    for s in segments:
        tag = "TR" if s["translatable"] else "--"
        print(f"  {s['id']} [{tag}] p.{s['page']} {s['kind']:9s}: {s['text'][:68]}")


if __name__ == "__main__":
    build()
