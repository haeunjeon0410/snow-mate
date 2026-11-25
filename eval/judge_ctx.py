"""채점 모델에 넘기는 근거의 모양 (ADR-0040). 답 모델이 받은 프롬프트에서 근거 조각을 꺼낸다.
- lump: 프롬프트 한 덩어리 (11/25 처음 방식). DeepEval 충실도는 근거를 이어 붙여 「사실」을 뽑으므로 숫자가 다른 예제가 여럿이면 서로 섞인다.
- split: 조각별 목록 ([S번호] (위치) 글).
- cited: 답이 인용한 조각만. 답의 주장은 인용한 근거로 뒷받침되어야 한다는 뜻(인용 충실도). 인용이 없으면 전부."""
import re

_EXCERPT = re.compile(r"(?m)^(?=\[S\d+\] \()")


def excerpts(prompt: str) -> list[str]:
    body = prompt.split("[근거]\n", 1)[-1]
    body = re.split(r"\n\n\[(?:직전 대화|질문)\]", body, maxsplit=1)[0]
    return [x.strip() for x in _EXCERPT.split(body) if x.strip()]


def cited_numbers(answer: str) -> set[int]:
    return {int(n) for n in re.findall(r"\[S(\d+)\]", answer)}


def context_for(prompt: str, answer: str, mode: str) -> list[str]:
    if mode == "lump":
        return [prompt]
    parts = excerpts(prompt)
    if mode == "split":
        return parts
    if mode == "cited":
        want = cited_numbers(answer)
        picked = [p for p in parts if int(re.match(r"\[S(\d+)\]", p).group(1)) in want]
        return picked or parts
    raise ValueError(mode)


def fix_backslashes(raw: str) -> str:
    """JSON 문자열 안의 이스케이프가 아닌 역슬래시를 두 개로 (채점 모델이 강의자료의 원 표시를 그대로 옮겨 쓸 때)."""
    return re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", raw)


_NUM = re.compile(r"(?<![\dx.,])[1-9][\d,]*(?<!,)(?![\dx.])")          # 금액·기간 같은 정수 (소수, 20x1 같은 연도 표기, 0으로 시작하는 것은 빼고)


def wrong_number(answer: str, context: list[str]) -> str | None:
    """답의 첫 숫자를 근거(context: 모든 조각)에 있는 다른 숫자로 바꾼 답 (검사가 못 잡던 「다른 예제의 숫자」 오류를 흉내 낸다). 근거에 다른 숫자가 없으면 10배. 숫자가 없으면 None."""
    bare = re.sub(r"\s*\[S\d+\]", "", answer)
    m = _NUM.search(bare)
    if not m:
        return None
    old = m.group(0)
    plain = old.replace(",", "")
    pool = sorted({n for n in _NUM.findall(" ".join(context)) if n.replace(",", "") != plain and len(n.replace(",", "")) >= 2},
                  key=lambda n: (abs(len(n.replace(",", "")) - len(plain)), n))                 # 자릿수가 비슷한 다른 숫자부터
    new = pool[0] if pool else f"{int(plain) * 10:,}" if "," in old else str(int(plain) * 10)
    return bare[:m.start()] + new + bare[m.end():]
