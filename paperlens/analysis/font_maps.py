"""글꼴과 글자 지도: 수식 글꼴 알아보기, 글자 정보가 틀리거나 없는 글꼴의 글자를 바로 읽기."""

from __future__ import annotations

import re

import pymupdf

FONT_SUPERSCRIPT = 1
FONT_ITALIC = 2
FONT_MONO = 8
FONT_BOLD = 16

MATH_FONT_RE = re.compile(
    r"(CMMI|CMSY|CMEX|CMBSY|MSBM|MSAM|EUSM|EUFM|EUEX|EURM|EURB|RSFS|STIX|LMMATH|"
    r"CAMBRIAMATH|CAMBRIA-MATH|MATHEMATICALPI|LUCIDABRIGHTMATH|LUCIDANEWMATH|MTEXTRA|"
    r"MT-EXTRA|MTSY|MTMI|TXSY|TXEX|TXMI|PXSY|PXEX|PXMI|NTXMI|NTXSY|NEWTXMI|ZXLR|ESINT|"
    r"WASY|ASANAMATH|XITSMATH|LATINMODERNMATH|STIXTWOMATH|SYMBOL|EUSB|BBOLD|DSROM|MATHEMATICA|ENGLISHSCRIPT|MATHSCRIPT|CALLIGRAPH|MACMILLANMATH)",
    re.I,
)
DOUBLE_STRUCK_FONT_RE = re.compile(r"(MSBM|BBOLD|DSROM|MATHEMATICA7)", re.I)
FRAKTUR_FONT_RE = re.compile(r"(EUFM|EUFB)", re.I)
SCRIPT_FONT_RE = re.compile(r"(EUSM|EUSB|RSFS|CMSY|CMBSY)", re.I)

DS_UPPER = "𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ"
FRAK_UPPER = "𝔄𝔅ℭ𝔇𝔈𝔉𝔊ℌℑ𝔍𝔎𝔏𝔐𝔑𝔒𝔓𝔔ℜ𝔖𝔗𝔘𝔙𝔚𝔛𝔜ℨ"
FRAK_LOWER = "𝔞𝔟𝔠𝔡𝔢𝔣𝔤𝔥𝔦𝔧𝔨𝔩𝔪𝔫𝔬𝔭𝔮𝔯𝔰𝔱𝔲𝔳𝔴𝔵𝔶𝔷"
SCRIPT_UPPER = "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵"


# 글자 번호를 제 나름대로 매긴 수식 글꼴(글자 정보가 맞지 않음): Elsevier 'Advent'(AdvMacMthSyN 등)는 '='가 '¼', '('가 'ð'처럼,
# Wiley 등의 MathTime 2(MT2SYT 등)는 '='가 'D', '('가 '.'처럼 뽑힌다. 문맥으로 뜻이 확실한 글자만 바꾼다(모르는 글자는 그대로).
# MT2SYT의 N·R·O·Q는 뒤 글자에 얹는 악센트(¯ ¨ ˆ ˜)라 fix_text가 글자와 합친다(¯u → ū).
# 이런 글꼴에서 글자 정보가 아예 없는 기호(−, λ 등)는 PyMuPDF가 U+FFFD로 주므로 □가 되어 원문 그림으로 보인다.
# Mathematical Pi 1: 그리스 문자가 알파벳 순서대로 영문자 자리에 있다(a=α … x=ω, 대문자도 같음). 본문에 'x는 진동수', 'r는 응력'처럼 뽑히던 것
_PI1_GREEK = dict(zip("abcdefghijklmnopqrstuvwx", "αβγδεζηθικλμνξοπρστυφχψω"))
_PI1_GREEK.update(zip("CDHKNPRTUWX", "ΓΔΘΛΞΠΣΥΦΨΩ"))
_PI1_GREEK.update({"/": "ϕ", ".": "ϱ"})

# STIX 수식 글꼴의 필기체 대문자는 사용자 영역(U+E22D부터 A–Z)에 들어 있다. 그대로 두면 번역 때 AI가 빼먹는다('ℒ∞-norm' → '∞-norm')
_STIX_SCRIPT = {chr(0xE22D + i): c for i, c in enumerate("𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵")}
# 대문자 자리에 필기체·겹선체 글자가 든 글꼴(txfonts의 txsy·txbsy, 필기체·겹선체 글꼴): 글자 정보가 보통 대문자로 나온다
_SCRIPT_UPPER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵"))
_DOUBLE_UPPER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ"))
# AIP(JASA)의 Mathematical Pi·Universal 글꼴은 기호를 글자 정보 없는 제어 문자로 넣고, 글꼴의 인코딩 표(/Differences)에 'H9275' 같은
# 글리프 이름을 둔다. 번호는 글꼴(부분 글꼴)마다 달라(6505의 MathematicalPi-One에서 1은 π, 2는 ω) 이름으로 읽는다(_named_glyphs)
AIP_GLYPHS = {
    "H9251": "α", "H9253": "γ", "H9254": "δ", "H9256": "ζ", "H9257": "η", "H9258": "θ", "H9261": "λ", "H9263": "ν", "H9266": "π",
    "H9267": "ρ", "H9268": "σ", "H9270": "τ", "H9274": "ψ", "H9275": "ω", "H9278": "ϕ", "H9280": "ϵ",
    "H9003": "Γ", "H9021": "Φ", "H9023": "Ψ", "H9024": "Ω",
    "H11003": "×", "H11021": "<", "H11349": "≤", "H11350": "≥", "H11509": "∂", "H11032": "′", "H33371": "∪", "H21739": "↦",
    "H20849": "(", "H20850": ")", "H20851": "[", "H20852": "]", "H20853": "{", "H20854": "}", "H20873": "(", "H20874": ")",
    "H20875": "[", "H20876": "]", "H20877": "{", "H20878": "}", "H20841": "|", "H20648": "‖", "H20858": "∑", "H20881": "√", "H20885": "∫",
    "H6018": "\u0332",  # 행렬 이름 밑줄(M̲)
    # 표준(Adobe) 글리프 이름(Elsevier RMTMI 등: /Differences [2 /Omega1 /Gamma1 /partialdiff …]). 제어 문자 자리에만 쓴다
    "Gamma": "Γ", "Gamma1": "Γ",
    "Delta": "Δ", "Delta1": "Δ",
    "Theta": "Θ", "Theta1": "Θ",
    "Lambda": "Λ", "Lambda1": "Λ",
    "Xi": "Ξ", "Xi1": "Ξ",
    "Pi": "Π", "Pi1": "Π",
    "Sigma": "Σ", "Sigma1": "Σ",
    "Phi": "Φ", "Phi1": "Φ",
    "Psi": "Ψ", "Psi1": "Ψ",
    "Omega": "Ω", "Omega1": "Ω",
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "phi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    "partialdiff": "∂",
    "nabla": "∇",
    "infinity": "∞",
    # AFII 번호 이름(Wiley의 MathPackTen·MathPackThirteen: /Differences [2 /afii9838 /afii9825 …]). 원문 그림으로 확인한 것만
    "afii9825": "α", "afii9826": "β", "afii9828": "γ", "afii9829": "δ", "afii9835": "θ", "afii9838": "λ", "afii9839": "μ",
    "afii9840": "ν", "afii9841": "ξ", "afii9843": "π", "afii9845": "ρ", "afii9846": "σ", "afii9852": "ψ", "afii9853": "ω",
    "afii9796": "Γ", "afii9803": "Θ", "afii9806": "Λ", "afii9809": "Ξ", "afii9818": "Φ",
    # TeX 확장 글꼴 이름(MTEX): 글 속의 적분·합 기호
    "integraltext": "∫", "integraldisplay": "∫", "summationtext": "∑",
    "tildewide": "˜",  # 뒤 글자에 얹히는 넓은 물결(g̃): fix_text가 글자와 합친다. □로 두면 물결 그림이 g까지 물어 'g̃g'로 보였다
}
FONT_CHAR_MAPS = {
    "STIXMathCalligraphy-Regu": _STIX_SCRIPT,  # (PDF에 글꼴 이름이 잘려 들어 있다)
    "STIXMathCalligraphy-Regular": _STIX_SCRIPT,
    "txsy": _SCRIPT_UPPER,
    "txbsy": _SCRIPT_UPPER,
    "EnglishScriptEF-DemiBold": _SCRIPT_UPPER,
    "EnglishScriptEF-Regular": _SCRIPT_UPPER,
    "TimesMath-LatinOpenFace": _DOUBLE_UPPER,
    "TimesMath-LightScript": _SCRIPT_UPPER,
    # MathType 'MT Extra'의 사용자 영역 물결표(K̃, 넓은 G̃): 결합 물결표로 바꿔 옆 글자에 붙인다(빠져서 K̃가 K로 보이던 것)
    # 사용자 영역의 윗점(시간 미분 ẇ의 점, U+F026): 결합 윗점으로(빈 수식 조각이 되어 점이 사라지던 것: Wiley 교재)
    "MT-Extra": {"": "̃", "": "̃", "": "̃", "": "̇"},
    "EuclidMathOne": {"": "𝒩"},
    "MathPackEleven": _PI1_GREEK,  # Wiley(IJNME): Mathematical Pi 1과 같은 배열(굵은 그리스 문자, N=Ξ·U=Φ·c=γ·g=η)
    "AdvPSMP10": _PI1_GREEK,
    "AdvPSMP11": _PI1_GREEK,
    "AdvPSMP12": _PI1_GREEK,
    "AdvPSMP13": _PI1_GREEK,
    "AdvPSMP4": {"P": "≥"},
    "AdvPSMPi5": {"–": "≠"},
    "AdvPSMPE2": {"#": "→"},
    "AdvPSMMM-OL": {"N": "ℕ", "R": "ℝ"},
    "AdvPi2": {"K": "κ", "w": "χ", "s": "σ", "m": "μ", "O": "Ω", "o": "ω", "a": "α", "p": "π", "Z": "η"},
    "AdvEls-ent3": {"r": "©"},
    "AdvEls-ent2": {"/": "⟨", "S": "⟩"},
    "AdvEls-Ent1": {"-": "→"},
    "AdvPSSym": {'"': "∀"},
    # ASCE·AIP 학술지의 번호 이름 글꼴(연산자가 숫자로, 그리스 문자가 영문자로 뽑힘: '= 0'이 '5 0', ω가 v)
    "AdvPS586B": {"1": "+", "2": "−", "3": "×", "5": "=", ".": ">", "‘": "∞", "D": "Δ"},
    "AdvP80675": {"6": "±", "7": "∓"},
    "AdvPS3D56D5": {"j": "ξ", "d": "δ", "v": "ω", "p": "π", "$": "≥"},
    "AdvPS7DA6": {"C": "Ψ", "F": "Φ"},
    "AdvPS7DED": {"F": "Φ"},
    "AdvPS3FDD77": {"/": "…"},
    "AdvTTab7e17fd": {"Ä": "⊗"},
    "AdvMacMthSyN": {"ð": "(", "Þ": ")", "¼": "=", "þ": "+", "½": "[", "f": "{", "g": "}", "j": "|", "p": "√", "1": "∞", ":": "¬"},
    "AdvMacMthIt": {";": ",", ":": ".", "=": "/"},
    "MacmillanMath": {";": ",", ":": ".", "!": "ω"},  # TeX cmmi 배열(원문 그림으로 확인: 's = 1, . . . , N'이 '1; : : : ;'로)
    # 같은 Mathematical Pi 글꼴이 번호 이름으로 든 엘스비어 PDF(식 번호가 'ð19Þ'로 뽑혀 식으로 못 알아보던 것)
    "AdvP4C4E74": {
        "ð": "(", "Þ": ")", "¼": "=", "þ": "+", "½": "[", "f": "{", "g": "}", "h": "⟨", "i": "⟩", "j": "|", "p": "√", "1": "∞",
        "2": "∈", "8": "∀", "!": "→", "\\": "∩", "[": "∪", "/": "∝", "r": "∇",
        # 이 글꼴의 대문자는 필기체다(확률 공간 (Ω, ℱ, 𝒫)의 ℱ, 불확실한 매개변수 𝒫가 본문 글자 F, P로 뽑히던 것)
        **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵")),
    },
    # 큰 괄호·합·근호 글꼴(TeX의 cmex와 같은 자리). 괄호 조각이 숫자로 뽑혀('6666664') 식의 글에 숫자가 섞이고, 문장 속 집합의
    # 중괄호는 글자 정보 없는 □가 됐다. 원문 그림으로 확인한 자리만 넣는다
    "AdvP4C4E46": {
        '"': "[", "#": "]", ")": "}", "0": "⎛", "1": "⎞", "2": "⎡", "3": "⎤", "4": "⎣", "5": "⎦", "6": "⎢", "7": "⎥", "8": "⎧", "9": "⎫",
        ":": "⎩", ";": "⎭", "<": "⎨", "=": "⎬", ">": "⎪", "@": "⎝", "A": "⎠", "B": "⎜", "C": "⎟", "P": "∑", "X": "∑", "Z": "∫",
        "h": "[", "i": "]", "n": "{", "o": "}", "p": "√", "u": "√", "v": "√",
    },
    "AdvP4C4E51": {";": ",", ":": ".", "=": "/", "@": "∂", "~": "\u20d7"},  # TeX cmmi 배열: '~'는 벡터 화살표(x⃗)
    # (글자 정보 없는 제어 코드 1~4는 글자 모양으로 확인한 악센트: 1 억음(Lo`eve → Loève), 2·4 윗줄(¯y → ȳ, ¯A → Ā), 3 양음(Poincar´e → Poincaré))
    "AdvP4C4E59": {"^": "ˆ", "~": "˜", "€": "¨", "_": "˙", "\x01": "`", "\x02": "¯", "\x03": "´", "\x04": "¯"},
    "AdvEls-ent4": {"r": "≤", "o": "<", "p": "≤"},
    "AdvEls-ent5": {"Z": "≥", "1": "°", "y": "…"},
    "AdvEls-ent6": {"A": "∈"},
    "AdvPi1": {"4": ">", "G": "Γ", "p": "π"},
    "MT2SYT": {"D": "=", "C": "+", "N": "¯", "R": "¨", "O": "ˆ", "Q": "˜", "2": "∈"},
    "MT2MIT": {".": "(", "/": ")", ";": ",", ":": ".", "=": "/", "!": "ω", "Œ": "["},
    "MT2MIS": {".": "(", "/": ")"},
    "MT2MIF": {".": "(", "/": ")"},
    "MT2BMIT": {"ˆ": "Φ", "ƒ": "Λ"},
}
# TeX 글꼴을 다시 번호 매긴 부분 글꼴(Elsevier 2003 Macmillan…)은 /Differences의 글리프 이름에 원래 TeX 자리 번호를 제어 문자 이름
# ('/FF' = 12)으로 둔다. 글자 정보가 없어 □로 뽑히던 것을 그 자리로 읽는다(_tex_glyphs)
_TEX_CTRL = {n: i for i, n in enumerate("NUL SOH STX ETX EOT ENQ ACK BEL BS HT LF VT FF CR SO SI DLE DC1 DC2 DC3 DC4 NAK SYN ETB CAN EM SUB ESC FS GS RS US".split())}
_TEX_CTRL["DEL"] = 127
_TEX_LIGS = {11: "ff", 12: "fi", 13: "fl", 14: "ffi", 15: "ffl"}  # OT1 이음 글자: 수식 글꼴이 아니면 글꼴을 가리지 않고, 낱말 안에서만
_OT1 = {**dict(enumerate("ΓΔΘΛΞΠΣΥΦΨΩ")), **_TEX_LIGS, **dict(zip(range(16, 32), "ıȷ`´ˇ˘¯˚¸ßæœøÆŒØ")), 127: "¨"}
_OML = dict(enumerate("ΓΔΘΛΞΠΣΥΦΨΩαβγδϵζηθικλμνξπρστυϕχ"))
TEX_FONTS = {"MacmillanRoman": _OT1, "MacmillanItal": _OT1, "Mcmbx": _OT1, "MacmillanMath": _OML, "MacmillanMathBItal": _OML}  # 그리스 글자·악센트는 확인한 글꼴만


# Adobe 글리프 목록의 사용자 영역 괄호 조각(Symbol·CMEX10의 큰 괄호 위·가운데·아래): 표준 괄호 조각 글자로
_ADOBE_PUA = dict(zip((chr(c) for c in range(0xF8EB, 0xF8FF)), "⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪⎮⎞⎟⎠⎤⎥⎦⎫⎬⎭"))


def _map_font_chars(text: str, font: str) -> str:
    """글꼴 탓에 잘못 뽑힌 글자를 바로잡는다. 어느 글꼴이든 제어 문자는 글자 정보가 없는 기호(□)로 본다
    (분석기가 \\x00·\\x01을 표시로 쓰므로 원문에 남기면 안 된다). 글자 수는 그대로다(글자 위치와 짝이 맞아야 함)."""
    table = FONT_CHAR_MAPS.get(_strip_subset(font), {})
    return "".join(table.get(c) or _ADOBE_PUA.get(c) or ("□" if c < " " and c not in "\t\n\r" else c) for c in text)


def _pua_box(text: str) -> str:
    """글꼴 표로 못 바꾼 사용자 영역 문자(MT Extra U+F03D, 아이콘 글꼴 등)는 글자 정보가 없는 기호(□)로: 번역 때 AI가 빼서 빈 수식
    조각이 되던 것(□는 원문 그림으로 보이고, 번역에서 빠지면 흠으로 잡힌다). 이중선 글꼴의 U+F041~F05A는 _map_math_letters가 먼저 바꾼다"""
    return "".join("□" if 0xE000 <= ord(c) <= 0xF8FF else c for c in text)


def _strip_subset(font: str) -> str:
    if "+" in font and len(font.split("+", 1)[0]) == 6:
        return font.split("+", 1)[1]
    return font


def _is_math_font(font: str) -> bool:
    return bool(MATH_FONT_RE.search(_strip_subset(font)))


def _map_math_letters(text: str, font: str) -> str:
    f = _strip_subset(font)
    if DOUBLE_STRUCK_FONT_RE.search(f):
        # 기호 글꼴의 사용자 영역 코드(U+F041~F05A)는 같은 자리의 알파벳으로 본다(ℝ = U+F052)
        text = "".join(chr(ord(c) - 0xF000) if 0xF041 <= ord(c) <= 0xF05A else c for c in text)
        return "".join(DS_UPPER[ord(c) - 65] if "A" <= c <= "Z" else c for c in text)
    if FRAKTUR_FONT_RE.search(f):
        out = []
        for c in text:
            if "A" <= c <= "Z":
                out.append(FRAK_UPPER[ord(c) - 65])
            elif "a" <= c <= "z":
                out.append(FRAK_LOWER[ord(c) - 97])
            else:
                out.append(c)
        return "".join(out)
    if SCRIPT_FONT_RE.search(f):
        return "".join(SCRIPT_UPPER[ord(c) - 65] if "A" <= c <= "Z" else c for c in text)
    return text


def _named_glyphs(page: pymupdf.Page) -> dict:
    """쪽의 글꼴마다 인코딩 표(/Differences)의 글리프 이름으로 읽은 제어 문자 → 글자 {글꼴 이름: {문자: 글자}}(AIP_GLYPHS에 있는 이름만).
    같은 이름의 부분 글꼴이 한 쪽에 둘 있고 같은 번호가 다른 기호면 그 번호는 뺀다"""
    doc, out, bad = page.parent, {}, set()
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return {}
    for fx in fonts:
        try:
            enc = doc.xref_get_key(fx[0], "Encoding")
            if enc[0] != "xref":
                continue
            m = re.search(r"/Differences\s*\[(.*?)\]", doc.xref_object(int(enc[1].split()[0])), re.S)
        except Exception:  # pragma: no cover
            continue
        if not m:
            continue
        name, code = _strip_subset(fx[3]), 0
        for t in re.findall(r"\d+|/[^\s/\[\]]+", m.group(1)):
            if t[0] != "/":
                code = int(t)
                continue
            u = AIP_GLYPHS.get(t[1:])
            if u and code < 32 and out.setdefault(name, {}).setdefault(chr(code), u) != u:
                bad.add((name, chr(code)))
            code += 1
    for name, c in bad:
        out[name].pop(c, None)
    return out


def _tex_glyphs(page: pymupdf.Page) -> dict:
    """제어 문자 이름(TeX 자리 번호)을 글리프 이름으로 둔 글꼴의 {글꼴 이름: {글자 번호: 글자}}(_TEX_LIGS·TEX_FONTS에 있는 것만).
    같은 이름의 부분 글꼴이 한 쪽에 둘 있고 같은 번호가 다른 글자면 그 번호는 뺀다"""
    doc, out, bad = page.parent, {}, set()
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return {}
    for fx in fonts:
        try:
            enc = doc.xref_get_key(fx[0], "Encoding")
            if enc[0] != "xref":
                continue
            m = re.search(r"/Differences\s*\[(.*?)\]", doc.xref_object(int(enc[1].split()[0])), re.S)
        except Exception:  # pragma: no cover
            continue
        if not m:
            continue
        name, code = _strip_subset(fx[3]), 0
        table = TEX_FONTS.get(name) or ({} if "Math" in name or _is_math_font(name) else _TEX_LIGS)
        for t in re.findall(r"\d+|/[^\s/\[\]]+", m.group(1)):
            if t[0] != "/":
                code = int(t)
                continue
            u = table.get(_TEX_CTRL.get(t[1:], -1))
            if u and out.setdefault(name, {}).setdefault(code, u) != u:
                bad.add((name, code))
            code += 1
    for name, c in bad:
        out[name].pop(c, None)
    return out


def _cut_math_glyphs(page: pymupdf.Page) -> dict:
    """글자표(ToUnicode) 없이 글리프 이름 'u1D458'(𝑘)만 둔 글꼴(LaTeX의 NewTXMI): MuPDF가 글자 번호를 16비트로 잘라 한글 '푘'(U+D458)로
    준다. 글꼴 파일·인코딩 표에 적힌 이름으로 {글꼴 이름: {잘린 글자: 제 글자}}를 만든다(수학 글자 U+1D400~1D7FF만)"""
    doc, out = page.parent, {}
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return out
    for fx in fonts:
        try:
            if fx[2] == "Type0" or doc.xref_get_key(fx[0], "ToUnicode")[0] != "null":
                continue
            kind, enc = doc.xref_get_key(fx[0], "Encoding")
            table = doc.xref_object(int(enc.split()[0])) if kind == "xref" else enc
            names = doc.extract_font(fx[0])[3].split(b"eexec")[0] + table.encode()
        except Exception:  # pragma: no cover
            continue
        for h in re.findall(rb"u(1D[4-7][0-9A-F]{2})", names):
            out.setdefault(_strip_subset(fx[3]), {})[chr(int(h, 16) - 0x10000)] = chr(int(h, 16))
    return out


def _blind_fonts(page: pymupdf.Page) -> set:
    """글자표(ToUnicode)가 없고 인코딩 표에 글리프 번호 이름('/g58')만 둔 글꼴: 글자 번호가 그 PDF만의 배열이라 뽑힌 글자가 엉뚱하다
    (MathType이 넣은 SymbolMT 부분 글꼴에서 ξ가 'Ø', Ψ가 '}', 큰 괄호가 '.'·'/'로 뽑혔다). 이런 글꼴의 글자는 모두 글자 정보 없는 기호(□)로 보고
    원문 그림으로 보여 준다"""
    doc, out = page.parent, set()
    try:
        fonts = page.get_fonts()
    except Exception:  # pragma: no cover
        return out
    for fx in fonts:
        try:
            if doc.xref_get_key(fx[0], "ToUnicode")[0] != "null":
                continue
            enc = doc.xref_get_key(fx[0], "Encoding")
            if enc[0] != "xref":
                continue
            m = re.search(r"/Differences\s*\[(.*?)\]", doc.xref_object(int(enc[1].split()[0])), re.S)
        except Exception:  # pragma: no cover
            continue
        if m and re.search(r"/g\d+\b", m.group(1)):
            out.add(_strip_subset(fx[3]))
    return out
