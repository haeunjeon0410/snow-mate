"""질문을 저장하기 전에 개인정보를 가린다 (spec 7).
1) Gateway /guard: 전화, 이메일, 주민번호 등 8종. 응답의 entities에는 원문이 들어 있으므로 masked_text만 쓴다.
2) 직접 규칙: guard가 잡지 못하는 학번과 이름.
guard를 쓸 수 없으면 질문 글은 저장하지 않는다 (시점과 결과만 남긴다)."""
import re
import threading
import time

from . import gateway

_UNIT = r"(?!\d)(?!\s*(?:원|주|개|명|건|회|%|퍼센트|천|만|억|조|달러|엔|위안|년|월|일|시간|분|초|단위|배|번째|점))"      # 금액·수량 뒤의 단위: 「1000000원」은 학번이 아니다 (재무회계 질문)
_RULES = [
    (re.compile(r"학번\s*(?:은|는|이|가|:)?\s*[0-9A-Za-z-]+"), "[학번]"),
    (re.compile(r"(?<![\d.,])\d{6,10}(?![\d.,])" + _UNIT), "[학번]"),                  # 학번 후보: 숫자 6~10자리 (단위가 붙은 금액·수량은 뺀다)
    (re.compile(r"이름\s*(?:은|는|이|가|:)?\s*[가-힣]{2,3}"), "[이름]"),
    (re.compile(r"(?:저는|제가)\s*[가-힣]{2,3}\s*(?:입니다|이에요|예요|이라고|라고)"), "[이름]"),
]


def apply_rules(text: str) -> str:
    for pat, repl in _RULES:
        text = pat.sub(repl, text)
    return text


# 강의 대본(교수님 말씀): 학생을 부르는 말("민수 학생", "지원 씨")에서 이름을 가린다. 규칙만 쓰고 Gateway는 부르지 않는다(대본 전체를 보내면 비용이 크다).
# 이름이 아닌 말("우리 학생", "모든 학생")은 그대로 둔다. 규칙으로 이름을 완전히 잡을 수는 없으므로, 대본은 교수자만 볼 수 있는 곳에 두고 시연 구간은 사람이 확인한다.
_NOT_NAMES = {"우리", "모든", "이", "그", "저", "한", "각", "여러", "다른", "어떤", "일부", "수강", "재학", "대학", "신입", "같은", "다들", "혹시", "어느", "해당", "다음", "이번", "앞", "뒤", "내", "제", "네", "자", "그럼", "근데", "그리고", "하지만", "여기", "저기"}
_CALL = re.compile(r"(?<![가-힣])([가-힣]{2,4})(\s*)(학생|씨)(?=\s|[은는이가을를에께도의와과,.?!]|$)")        # 뒤에는 조사나 문장부호가 오는 경우만


def _call_repl(m) -> str:
    return m.group(0) if m.group(1) in _NOT_NAMES else m.group(3)


def mask_transcript(text: str) -> str:
    """교수님 말씀 대본에서 학번 모양의 숫자와 학생을 부르는 이름을 가린다."""
    return apply_rules(_CALL.sub(_call_repl, text))


# 로컬에서 먼저 가리는 정해진 모양의 식별자. /guard는 항목당 5크레딧이라(facts F56) 질문마다 부르면 질문 비용의 98%가 마스킹이 된다.
# 그래서 아래 모양과 비슷한 것이 질문에 있을 때만 /guard를 한 번 더 부른다 (결정 11/16).
_STRUCTURED = [
    (re.compile(r"\d{6}\s*[-~]\s*[1-4]\d{6}"), "[주민번호]"),
    (re.compile(r"(?<!\d)01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)"), "[전화]"),
    (re.compile(r"(?<!\d)0\d{1,2}[-\s.]\d{3,4}[-\s.]\d{4}(?!\d)"), "[전화]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[이메일]"),
    (re.compile(r"(?<!\d)(?:\d{4}[-\s]?){3}\d{4}(?!\d)"), "[카드]"),
    (re.compile(r"\b[A-Z]{1,2}\d{7,8}\b"), "[여권]"),
]
_RISKY = re.compile(r"(?<![\d.,])\d{6,}" + _UNIT + r"|\w@\w")          # 로컬 규칙이 놓친 변형(띄어쓰기, 다른 구분 등)을 /guard가 한 번 더 보게 하는 신호 (금액, 「@Override」 같은 코드는 아니다)


def mask_local(text: str) -> str:
    """돈 들지 않는 로컬 가리기만: 정해진 모양의 식별자, 학번·이름 규칙, 그리고 남은 6자리 이상 숫자. 기록이 아니라 개발용 추적(server/trace.py)에 남기는 글에 쓴다."""
    for pat, repl in _STRUCTURED:
        text = pat.sub(repl, text)
    return re.sub(r"(?<![\d.,])\d{6,}" + _UNIT, "[숫자]", apply_rules(text))


_guard_cache: dict[str, str] = {}          # /guard는 항목당 5크레딧이다: 같은 글을 다시 보내지 않는다 (질문 기록과 교수자 판정이 같은 질문을 각각 가려서 두 번 부르던 것)
_guard_lock = threading.Lock()
GUARD_CACHE_MAX = 512


GUARD_PER_HOUR, GUARD_PER_DAY = 20, 100          # /guard는 한 번에 5크레딧: 식별자 모양 질문을 쏟아내도 시간당 100, 하루 500크레딧을 넘지 않게. 넘으면 그 질문의 글은 저장하지 않는다(시점·결과만)
_guard_calls: list[float] = []


def _cached_guard(texts: list[str]) -> list[str]:
    key = texts[0]
    with _guard_lock:
        if key in _guard_cache:
            return [_guard_cache[key]]
        now = time.time()
        _guard_calls[:] = [x for x in _guard_calls if now - x < 86400]
        if len(_guard_calls) >= GUARD_PER_DAY or sum(1 for x in _guard_calls if now - x < 3600) >= GUARD_PER_HOUR:
            raise gateway.GatewayError("가리기 호출 한도를 넘었어요")
        _guard_calls.append(now)
    out = gateway.guard(texts)
    with _guard_lock:
        if len(_guard_cache) >= GUARD_CACHE_MAX:
            _guard_cache.clear()
        _guard_cache[key] = out[0]
    return out


def mask_question(text: str, guard=None) -> dict:
    """반환: {"text": 가린 질문 또는 None, "guard_ok": bool, "guard_used": bool}.
    1) 로컬 규칙(주민번호, 전화, 이메일, 카드, 여권, 학번, 이름)으로 가린다 — 무료.
    2) 식별자 모양이 걸린 질문(긴 숫자, @ 포함, 로컬 규칙이 가린 것)에만 /guard를 한 번 더 부른다. 그때 /guard를 쓸 수 없으면 질문 글은 저장하지 않는다."""
    masked, hit = text, False
    for pat, repl in _STRUCTURED:
        masked, n = pat.subn(repl, masked)
        hit = hit or n > 0
    masked = apply_rules(masked)
    if not (hit or _RISKY.search(text)):
        return {"text": masked, "guard_ok": True, "guard_used": False}
    guard = guard or _cached_guard
    try:
        masked = guard([masked])[0]
    except gateway.GatewayError:
        return {"text": None, "guard_ok": False, "guard_used": True}          # 가릴 수 없으면 저장하지 않는다
    return {"text": apply_rules(masked), "guard_ok": True, "guard_used": True}
