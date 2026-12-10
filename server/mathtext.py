"""모델이 LaTeX 표기로 쓴 수식을 읽을 수 있는 글자로 바꾼다 (ADR-0067).
질문창은 서버가 준 글을 글자 그대로만 보인다(textContent). 그래서 「\\(s_{k+1}=L\\)」이 그대로 드러났고, 표기의 명령(dots, leq, text)을 근거 밖 낱말 검증(verify)이
영문 낱말로 보아 그 문장을 답에서 뺐다. 수식을 그리지 않고 글자로 옮긴다: 저장한 답, 북마크, 교수자 화면이 모두 같은 글을 쓰기 때문이다.
표기가 없는 글(역슬래시도 $도 없는 글)은 한 글자도 바꾸지 않는다."""
import re

_SUB = dict(zip("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"))
_SUP = dict(zip("0123456789+-=()nikjmxyabcd", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵏʲᵐˣʸᵃᵇᶜᵈ"))
_GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ", "sigma": "σ",
          "tau": "τ", "phi": "φ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Omega": "Ω"}
_CMD = {"le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "approx": "≈", "equiv": "≡", "times": "×", "cdot": "·", "div": "÷", "pm": "±",
        "dots": "…", "ldots": "…", "cdots": "…", "to": "→", "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒", "Leftrightarrow": "⇔", "implies": "⇒", "iff": "⇔",
        "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩", "emptyset": "∅", "infty": "∞", "forall": "∀", "exists": "∃",
        "sum": "Σ", "prod": "Π", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "langle": "⟨", "rangle": "⟩", "prime": "′", "ldotp": ".", "mid": "|",
        "log": "log", "lg": "lg", "ln": "ln", "min": "min", "max": "max", "mod": "mod", "quad": " ", "qquad": " ",
        "left": "", "right": "", "big": "", "Big": "", "bigl": "", "bigr": "", "displaystyle": "", "limits": "", **_GREEK}
_BARE = ("le", "leq", "ge", "geq", "neq", "times", "cdot", "dots", "ldots", "cdots", "log", "infty", "rightarrow", "Theta", "Omega", "approx", "sum")      # 수식 구분 기호 없이 쓴 명령 가운데 다른 글과 헷갈리지 않는 것
_WRAP = re.compile(r"\\(?:text|textbf|textit|mathrm|mathbf|mathit|mathcal|mathbb|operatorname)\s*\{([^{}]*)\}")
_FRAC = re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_SQRT = re.compile(r"\\sqrt\s*\{([^{}]*)\}")
_SEG = re.compile(r"\\\((.+?)\\\)|\\\[(.+?)\\\]|\$\$(.+?)\$\$|(?<![\\$\w])\$(?=\S)([^$\n가-힣]{1,160}?)(?<=\S)\$(?![\d$])", re.S)
_DISPLAY = re.compile(r"([^\n]?)[ \t]*\n*[ \t]*(\\\[.+?\\\]|\$\$.+?\$\$)[ \t]*\n*[ \t]*(?=(\S{0,3}))", re.S)
_CONT = re.compile(r"^(라고|이라|라는|이라는|이므로|므로|이고|이며|입니다|이다|를|을|은|는|이|가|와|과|로|으로|에서|일 때|인데)")      # 줄을 따로 쓴 수식 뒤에 문장이 이어진다
_BRACED = re.compile(r"(?<![A-Za-z_\\])([A-Za-z]['′]?)([_^])\{([^{}\n]{1,20})\}")
_SHORT = re.compile(r"(?<![A-Za-z_\\])([A-Za-z]['′]?)_(?:\(([^()\n]{1,12})\)|([A-Za-z0-9])(?![A-Za-z0-9_{(]))")      # s_i, S_(i-1): 글자 하나에 붙은 첨자만 (max_weight 같은 변수 이름은 아니다)
_CARET = re.compile(r"(?<=[A-Za-z0-9)\]])\^(?:\(([^()\n]{1,12})\)|([A-Za-z]|\d{1,3})(?![A-Za-z0-9_]))")          # 2^n, n^2, 2^10 (빈칸을 둔 a ^ b는 연산이다)
_MATHY = re.compile(r"[\\_^=<>()+*/]|^[A-Za-z][\w′']*$")


def _script(body: str, table: dict, mark: str) -> str:
    """첨자: 글자가 모두 있고 낱말(글자 둘 이상 이어짐)이 아니면 첨자 글자로, 아니면 풀어서(_(max), a_q)."""
    if body and all(c in table or c == "′" for c in body) and not re.search(r"[A-Za-z]{2}", body):
        return "".join(table.get(c, c) for c in body)
    return f"{mark}{body}" if len(body) == 1 else f"{mark}({body})"


def _group(x: str) -> str:
    return x if re.fullmatch(r"[\w′.]+", x) else f"({x})"


def _math(s: str) -> str:
    s = s.replace("\\{", "\x01").replace("\\}", "\x02")
    s = re.sub(r"\\[,;:! ]", " ", s)
    prev = None
    while prev != s:                                           # 안쪽부터: 글자 묶음, 분수, 제곱근
        prev = s
        s = _WRAP.sub(r"\1", s)
        s = _FRAC.sub(lambda m: f"{_group(m.group(1).strip())}/{_group(m.group(2).strip())}", s)
        s = _SQRT.sub(lambda m: f"√({m.group(1).strip()})", s)
    s = re.sub(r"\\([A-Za-z]+)", lambda m: _CMD.get(m.group(1), m.group(1)), s)
    s = s.replace("'", "′")
    s = re.sub(r"_\{([^{}]*)\}|_([A-Za-z0-9])", lambda m: _script((m.group(1) or m.group(2) or "").replace(" ", ""), _SUB, "_"), s)
    s = re.sub(r"\^\{([^{}]*)\}|\^([A-Za-z0-9])", lambda m: _script((m.group(1) or m.group(2) or "").replace(" ", ""), _SUP, "^"), s)
    s = s.replace("{", "").replace("}", "").replace("\\", "").replace("\x01", "{").replace("\x02", "}")
    return re.sub(r" {2,}", " ", s).strip()


def plain(text: str) -> str:
    """LaTeX 표기를 글자로 바꾼 글. 표기가 없으면 그대로 돌려준다."""
    if not any(c in text for c in "\\$_^"):
        return text
    def display(m):                                            # 줄을 따로 쓴 수식(\[ \]): 문장 가운데면 그 문장에 붙인다. 따로 두면 검증과 화면이 그 줄을 다른 문장으로 보아, 수식이 빠질 때 앞뒤 문장이 끊겼다
        before, after = m.group(1), m.group(3)
        head = f"{before}\n" if before in ".!?:" and before else f"{before} " if before else ""
        return head + m.group(2) + ("" if not after else " " if _CONT.match(after) else "\n")
    text = _DISPLAY.sub(display, text)
    def seg(m):
        body = next(g for g in m.groups() if g is not None)
        if m.group(4) is not None and not _MATHY.search(body):          # $ 한 쌍은 돈 표시일 수 있다: 수식 모양일 때만 바꾼다
            return m.group(0)
        return _math(body)
    out = _SEG.sub(seg, text)
    # 구분 기호 없이 쓴 첨자(s_{i+2}, S_(i-1), s_i, 2^n): 모델이 표기 없이 이렇게 쓰기도 하고, 저장해 둔 단원 정리에 이 꼴이 있었다. 첨자 글자로 옮길 수 없으면(대문자 등) 그대로 둔다
    keep = lambda m, body, table: m.group(0) if (new := _script(body.replace("'", "′").replace(" ", ""), table, "?"))[0] == "?" else new          # noqa: E731
    out = _BRACED.sub(lambda m: m.group(1).replace("'", "′") + _script(m.group(3).replace("'", "′").replace(" ", ""), _SUB if m.group(2) == "_" else _SUP, m.group(2)), out)
    out = _SHORT.sub(lambda m: m.group(0) if (r := keep(m, m.group(2) or m.group(3), _SUB)) == m.group(0) else m.group(1).replace("'", "′") + r, out)
    out = _CARET.sub(lambda m: keep(m, m.group(1) or m.group(2), _SUP), out)
    return re.sub(r"\\(" + "|".join(_BARE) + r")(?![A-Za-z])", lambda m: _CMD[m.group(1)], out)
