"""답이 근거에 없는 내용을 지어내지 않았는지 AI 없이 확인한다 (T62, ADR-0016).
모델이 지어내기 쉬운 것은 근거에 없는 숫자와 영문 낱말(이름, 용어)이다. 답에 있는 그런 낱말이 이 답을 만들 때 준 근거 글 어디에도 없으면 "근거 밖"으로 보고,
그 낱말이 든 문장만 답에서 뺀다 (남는 문장이 없으면 근거 없음으로 처리). 한글 낱말은 쉬운 말로 바꿔 쓰는 일이 많아 보지 않는다.
보증하는 것은 사실 정확도가 아니라 「교수님 자료에 있는 내용인가」다.
영어로 쓰는 글(영어 강의자료의 보충 자료)은 영어가 바꿔 쓰는 말이므로, 영문 낱말 가운데 이름·식별자 모양(문장 중간의 대문자 낱말, RecursionError 같은 낱말, 숫자가 섞인 낱말)만 본다."""
import re
import unicodedata

_CITE = re.compile(r"\s*\[S\d+\]")
_LEAD_CITE = re.compile(r"(?:\[S\d+\]\s*)+")
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_LATIN = re.compile(r"[A-Za-z]{3,}")
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_']*")
_IDENT = re.compile(r"[A-Za-z]*[a-z][A-Z]\w*|[A-Za-z]+\d\w*|\w*_\w+")
MATH_WORDS = frozenset({"max", "min", "log", "mod", "lim", "exp", "arg", "gcd", "sin", "cos", "tan"})      # 수식의 연산 이름은 내용 낱말이 아니라 표기다: 「j = max{…}」 한 줄이 빠져 앞뒤 문장이 끊겼다 (ADR-0067)
MIN_DIGITS = 2                           # 한 자리 숫자는 「두 번째」를 「2번째」로 쓰는 식의 바꿔 쓰기라서 보지 않는다


_SCRIPTS = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵏʲᵐˣʸᵃᵇᶜᵈ₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ]+")


def _unscript(text: str) -> str:
    """첨자 글자 앞을 띄운다: 2¹⁰을 210으로, sₖ를 한 낱말 sk로 읽지 않게 (아래에서 보통 글자로 바뀐다)."""
    return _SCRIPTS.sub(lambda m: " " + m.group(0), text)


def _norm(text: str) -> str:
    return re.sub(r"[\s,]", "", unicodedata.normalize("NFKC", text)).lower()


def _stems(w: str) -> set[str]:
    """영문 낱말의 굴절을 뗀 꼴: arrays→array, recursive→recurs, sorted→sort (근거에 다른 꼴로 있는 낱말을 근거 밖으로 보지 않게)."""
    out = {w}
    for suf, rep in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ing", ""), ("ion", ""), ("ive", ""), ("ally", ""), ("ly", ""), ("al", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            out.add(w[: len(w) - len(suf)] + rep)
    return out


_MAG = {"천": 1000, "만": 10000, "억": 100000000}


def _numify(text: str) -> str:
    """숫자 비교 전에: 전각 숫자는 보통 숫자로, 1,000의 쉼표는 떼고, 「100만」「3억」은 값으로 (「1,000,000원」과 「100만 원」을 같은 숫자로 본다)."""
    t = re.sub(r"(?<=\d),(?=\d{3})", "", unicodedata.normalize("NFKC", text))
    def mag(m):
        v = float(m.group(1)) * _MAG[m.group(2)]
        return str(int(v)) if v == int(v) else str(v)
    return re.sub(r"(\d+(?:\.\d+)?)\s*([천만억])(?!\d)", mag, t)


class Pool:
    """근거 글에서 뽑은 숫자 묶음과 영문 낱말 묶음. 글자 이어 붙이기의 부분 일치(「2015」가 「120150」에, 「log」가 「blog」에 들어가는 것)로 통과시키지 않는다."""
    def __init__(self, text: str):
        t = unicodedata.normalize("NFKC", _unscript(text)).lower()
        self.nums = {n.replace(",", "") for n in _NUM.findall(_numify(t))}
        self.words = set(_LATIN.findall(t))
        self.stems = {x for w in self.words for x in _stems(w)}
        self.flat = _norm(text)

    def has(self, tok: str) -> bool:
        if tok[0].isdigit():
            return tok in self.nums
        if tok in self.words or tok in self.flat:              # 붙여 쓴 꼴(강의안의 「nlogn」)도 근거로 본다
            return True
        return bool(_stems(tok) & self.stems) or (len(tok) >= 7 and any(w.startswith(tok[:5]) for w in self.words))


def _names(text: str) -> set[str]:
    """영어 글에서 이름·식별자 모양 낱말 (문장 첫 낱말의 대문자는 이름으로 치지 않는다)."""
    out = set()
    for sent in _SENT.split(text):
        for i, w in enumerate(_WORD.findall(sent)):
            if len(w) >= 3 and ((i > 0 and w[0].isupper()) or _IDENT.fullmatch(w)):
                out.add(w.lower())
    return out


def tokens(answer: str, english: bool = False) -> set[str]:
    """답에서 검사할 낱말: 두 자리 이상 숫자와 알파벳 세 글자 이상 낱말 (english면 이름·식별자 모양 낱말만)."""
    bare = _numify(_unscript(_CITE.sub("", answer)))
    nums = {n.replace(",", "") for n in _NUM.findall(bare) if len(re.sub(r"\D", "", n)) >= MIN_DIGITS}
    return nums | (_names(bare) if english else {w.lower() for w in _LATIN.findall(bare)} - MATH_WORDS)


def unsupported(answer: str, hits: list[dict], question: str = "", english: bool = False) -> list[str]:
    """근거 글에 없는 검사 대상 낱말들. 학생이 질문에 쓴 낱말은 답이 되풀이해도 되므로 근거처럼 본다."""
    pool = Pool(" ".join([h.get("text", "") for h in hits] + [question]))
    return sorted(t for t in tokens(answer, english) if not pool.has(t))


def trim(answer: str, hits: list[dict], question: str = "", english: bool = False) -> tuple[str, list[str]]:
    """근거 밖 낱말이 든 문장을 뺀 답과 그 낱말들. 뺄 것이 없으면 원문 그대로."""
    bad = unsupported(answer, hits, question, english)
    if not bad:
        return answer, []
    parts = re.split(r"((?<=[.!?])\s+|\n+)", answer)           # 문장과 그 뒤의 구분(빈칸·줄바꿈)을 같이 둔다: 뺀 뒤에도 단계·줄 나눔이 한 문단으로 뭉치지 않게
    out, kept = [], False
    for i in range(0, len(parts), 2):
        sent, sep = parts[i], parts[i + 1] if i + 1 < len(parts) else ""
        m = _LEAD_CITE.match(sent) if i else None               # 「…됩니다. [S2] 다음 문장」: 마침표 뒤의 근거 표시는 앞 문장의 것인데, 나누면 다음 조각의 머리에 붙는다
        lead, body = (m.group(0), sent[m.end():]) if m else ("", sent)
        if lead and kept:
            out.append(lead if body.strip() else lead + sep)
        if not body.strip():                                     # 표시만 있는 조각은 앞 문장을 따라갔다: 문장이 빠졌는데 표시만 남아 답이 「[S2]」가 되던 것
            continue
        kept = not (set(bad) & tokens(_CITE.sub("", body), english))
        if kept:
            out.append(body + sep)
    return "".join(out).strip(), bad
