"""교수자 화면에 보이는 학생 질문을 정돈된 문장으로 바꾼다. 학생은 질문창에 대충("이거 왜 n제곱임??", "리스 기간 뭐임") 쓰지만
교수자 화면에서는 무엇을 묻는지 바로 읽혀야 한다. 저장된 질문(가린 원문)은 그대로 두고 화면에 나갈 글만 바꾼다(묶음·검색은 원문으로 한다).
화면에 보이는 질문만 한 번에 모아 모델을 한 번 부르고, 바꾼 결과는 글마다 DB에 저장해 같은 질문은 다시 보내지 않는다.
뜻을 바꾸거나 새 내용을 더하면 안 되므로, 결과가 비었거나 지나치게 길어지면 원문을 그대로 쓴다. 모델을 쓸 수 없어도 원문으로 보인다."""
import hashlib
import json
import logging
import re

from . import config, corpus, gateway

_log = logging.getLogger("snowmate.tidy")
VERSION = "1"            # 지시를 바꾸면 올린다: 저장된 결과를 다시 만든다
MAX_BATCH = 30              # 한 번에 보내는 질문 수: 응답이 깨지면 그 묶음만 원문으로 돌아간다
SYSTEM = "\n".join([
    "너는 학생이 강의 영상을 보다 질문창에 편하게 쓴 질문을, 교수님이 읽을 목록에 올릴 한 문장으로 정돈한다.",
    "- 뜻을 바꾸거나 새 내용을 더하지 않는다. 질문이 가리키는 대상을 추측해 채우지 않는다.",
    "- 맞춤법과 띄어쓰기를 바로잡고, 반말·줄임말·군더더기(ㅋㅋ, 근데, 혹시, 아, ??)를 걷어 내고, '~인가요?', '~무엇인가요?'처럼 끝맺는 한 문장으로 쓴다.",
    "- 전문 용어, 영어 약어, 수식, 기호는 그대로 둔다. 이미 바른 문장이면 그대로 둔다.",
    "- 입력은 번호가 붙은 질문 목록이다. 같은 순서, 같은 개수의 JSON 문자열 배열 하나만 출력한다.",
])


def _key(text: str) -> str:
    return f"tidy:{VERSION}:" + hashlib.sha1(" ".join(text.split()).encode("utf-8")).hexdigest()[:24]


MAX_STRIKES = 2
_strikes: dict[str, int] = {}          # 정돈 결과를 쓸 수 없었던 횟수 (서버가 켜져 있는 동안만)


def _ok(original: str, out) -> bool:
    if not isinstance(out, str):
        return False
    s = out.strip()
    return bool(s) and len(s) <= max(2.5 * len(original), len(original) + 60) and "\n" not in s


def _parse(raw: str) -> list:
    """모델의 JSON 배열. 수식의 역슬래시(\\log, \\frac)를 그대로 넣어 JSON이 깨지는 일이 있어(11/24 실측) 잘못된 이스케이프는 글자로 바꿔 다시 읽는다."""
    m = re.search(r"\[.*\]", raw, re.S)
    if not m:
        return []
    body = m.group(0)
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return json.loads(re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", body))


def tidy_many(texts: list[str], *, chat=None, db_path=None) -> dict[str, str]:
    """{원문: 정돈한 문장}. 이미 저장된 것은 저장분을 쓰고, 나머지만 한 번에 모델에 보낸다. 실패하거나 이상하면 그 글은 원문 그대로."""
    out: dict[str, str] = {}
    todo: list[str] = []
    uniq = list(dict.fromkeys(x for x in texts if x and x.strip()))
    saved = corpus.cache_get_many([_key(t) for t in uniq], db_path)
    for t in uniq:
        hit = saved.get(_key(t))
        if hit is not None:
            out[t] = hit
        else:
            todo.append(t)
    ask = chat or (lambda m: gateway.chat(m, max_tokens=4000, model=config.INSIGHT_MODEL))
    for i in range(0, len(todo), MAX_BATCH):
        part = todo[i:i + MAX_BATCH]
        user = "\n".join(f"{n}. {' '.join(t.split())}" for n, t in enumerate(part, 1))
        try:
            raw = ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
            arr = _parse(str(raw))
        except Exception:
            _log.exception("질문 정돈에 실패했어요 (원문으로 보여요)")
            arr = []
        if len(arr) != len(part):                                           # 개수가 어긋나면 어느 것이 어느 것인지 믿을 수 없다: 모두 원문
            arr = [None] * len(part)
        for t, s in zip(part, arr):
            if _ok(t, s):
                out[t] = s.strip()
                corpus.cache_put(_key(t), out[t], db_path)                  # 바꾼 것만 저장한다 (실패한 것은 다음에 다시 시도)
            else:
                out[t] = t
                if isinstance(s, str):                                      # 모델이 답은 했는데 쓸 수 없는 문장이다 (너무 길거나 여러 줄)
                    if len(_strikes) > 2000:
                        _strikes.clear()
                    _strikes[_key(t)] = _strikes.get(_key(t), 0) + 1
                    if _strikes[_key(t)] >= MAX_STRIKES:                    # 두 번 그랬으면 원문으로 정한다: 한 문장 때문에 그 강의의 집계가 끝내 저장되지 않고 열 때마다 모델을 불렀다
                        corpus.cache_put(_key(t), t, db_path)
    return out


def cached(texts: list[str], db_path=None) -> dict[str, str]:
    """모델을 부르지 않고 저장분만: 없으면 원문 (AI 없이 먼저 보여 주는 화면용)."""
    saved = corpus.cache_get_many([_key(t) for t in texts if t], db_path)
    return {t: (saved.get(_key(t)) or t) for t in texts if t}


def all_done(texts: list[str], db_path=None) -> bool:
    """화면에 나갈 질문이 모두 정돈되어 저장돼 있는가 (일부 실패한 결과를 오래 남기지 않으려고)."""
    want = [_key(t) for t in texts if t and t.strip()]
    return len(corpus.cache_get_many(want, db_path)) == len(set(want))
