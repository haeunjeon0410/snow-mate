"""답이 근거에 없는 내용을 지어내지 않았는지 AI 없이 확인한다 (T62, ADR-0016).
모델이 지어내기 쉬운 것은 근거에 없는 숫자와 영문 낱말(이름, 용어)이다. 답에 있는 그런 낱말이 이 답을 만들 때 준 근거 글 어디에도 없으면 "근거 밖"으로 보고,
그 낱말이 든 문장만 답에서 뺀다 (남는 문장이 없으면 근거 없음으로 처리). 한글 낱말은 쉬운 말로 바꿔 쓰는 일이 많아 보지 않는다.
보증하는 것은 사실 정확도가 아니라 「교수님 자료에 있는 내용인가」다.
영어로 쓰는 글(영어 강의자료의 보충 자료)은 영어가 바꿔 쓰는 말이므로, 영문 낱말 가운데 이름·식별자 모양(문장 중간의 대문자 낱말, RecursionError 같은 낱말, 숫자가 섞인 낱말)만 본다."""
import re

_CITE = re.compile(r"\s*\[S\d+\]")
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_LATIN = re.compile(r"[A-Za-z]{3,}")
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_']*")
_IDENT = re.compile(r"[A-Za-z]*[a-z][A-Z]\w*|[A-Za-z]+\d\w*|\w*_\w+")
MIN_DIGITS = 2                           # 한 자리 숫자는 「두 번째」를 「2번째」로 쓰는 식의 바꿔 쓰기라서 보지 않는다


def _norm(text: str) -> str:
    return re.sub(r"[\s,]", "", text).lower()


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
    bare = _CITE.sub("", answer)
    nums = {n.replace(",", "") for n in _NUM.findall(bare) if len(re.sub(r"\D", "", n)) >= MIN_DIGITS}
    return nums | (_names(bare) if english else {w.lower() for w in _LATIN.findall(bare)})


def unsupported(answer: str, hits: list[dict], question: str = "", english: bool = False) -> list[str]:
    """근거 글에 없는 검사 대상 낱말들. 학생이 질문에 쓴 낱말은 답이 되풀이해도 되므로 근거처럼 본다."""
    pool = _norm(" ".join([h.get("text", "") for h in hits] + [question]))
    return sorted(t for t in tokens(answer, english) if t not in pool)


def trim(answer: str, hits: list[dict], question: str = "", english: bool = False) -> tuple[str, list[str]]:
    """근거 밖 낱말이 든 문장을 뺀 답과 그 낱말들. 뺄 것이 없으면 원문 그대로."""
    bad = unsupported(answer, hits, question, english)
    if not bad:
        return answer, []
    keep = []
    for s in [x for x in _SENT.split(answer) if x.strip()]:
        s_bare = _CITE.sub("", s)
        if not (set(bad) & tokens(s_bare, english)):
            keep.append(s)
    return " ".join(keep).strip(), bad
