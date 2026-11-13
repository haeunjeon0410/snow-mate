"""질문을 저장하기 전에 개인정보를 가린다 (spec 7).
1) Gateway /guard: 전화, 이메일, 주민번호 등 8종. 응답의 entities에는 원문이 들어 있으므로 masked_text만 쓴다.
2) 직접 규칙: guard가 잡지 못하는 학번과 이름.
guard를 쓸 수 없으면 질문 글은 저장하지 않는다 (시점과 결과만 남긴다)."""
import re

from . import gateway

_RULES = [
    (re.compile(r"학번\s*(?:은|는|이|가|:)?\s*[0-9A-Za-z-]+"), "[학번]"),
    (re.compile(r"(?<![\d.])\d{6,10}(?![\d.])"), "[학번]"),                  # 학번 후보: 숫자 6~10자리
    (re.compile(r"이름\s*(?:은|는|이|가|:)?\s*[가-힣]{2,3}"), "[이름]"),
    (re.compile(r"(?:저는|제가)\s*[가-힣]{2,3}\s*(?:입니다|이에요|예요|이라고|라고)"), "[이름]"),
]


def apply_rules(text: str) -> str:
    for pat, repl in _RULES:
        text = pat.sub(repl, text)
    return text


def mask_question(text: str, guard=None) -> dict:
    """반환: {"text": 가린 질문 또는 None, "guard_ok": bool}."""
    guard = guard or gateway.guard
    try:
        masked = guard([text])[0]
    except gateway.GatewayError:
        return {"text": None, "guard_ok": False}          # 가릴 수 없으면 저장하지 않는다
    return {"text": apply_rules(masked), "guard_ok": True}
