"""질문 하나가 거치는 단계(준비 → 답 생성 → 확인 → 기록)와 게이트웨이 호출마다 걸린 시간·모델·토큰을 기록한다 (OpenTelemetry, Phoenix로 본다).
켜는 법: 이 PC에서 Phoenix를 띄우고(`tools/phoenix.bat`) 서버를 `SNOWMATE_TRACE=1`로 켠다. 이 PC의 Phoenix(기본 127.0.0.1:6006)로만 보내고 밖으로 나가지 않는다.
꺼져 있거나(기본) `arize-phoenix-otel`이 없으면 모든 함수가 아무것도 하지 않는다: 서비스 동작은 같다.
질문 글은 로컬 가리기(`privacy.mask_local`: 전화·이메일·주민번호 등 모양, 학번·이름, 6자리 이상 숫자)를 거친 뒤에만 남긴다. 크레딧은 응답에 없어 토큰만 남기고, 합계는 측정 스크립트가 잔액 차이로 잰다.
답을 흘려보내는 동안 생성기는 쓰레드를 바꿔 가며 이어지므로 「지금 단계」에 기대지 않고 부모 단계를 명시해서 넘긴다(`child`, `parent_of`)."""
import contextlib
import logging
import os

_log = logging.getLogger(__name__)
_tracer = None
_ready = False
MAX_TEXT = 2000                     # 한 칸에 남기는 글의 최대 길이 (프롬프트 전체를 남기지 않는다)


def _init():
    global _tracer, _ready
    _ready = True
    if os.environ.get("SNOWMATE_TRACE") != "1":
        return
    try:
        from phoenix.otel import register
        provider = register(project_name=os.environ.get("SNOWMATE_TRACE_PROJECT", "snowmate"),
                            endpoint=os.environ.get("PHOENIX_COLLECTOR_ENDPOINT", "http://127.0.0.1:6006/v1/traces"),
                            batch=True, set_global_tracer_provider=False, verbose=False)
        _tracer = provider.get_tracer("snowmate")
        import atexit
        atexit.register(provider.shutdown)                          # 측정 스크립트처럼 곧 끝나는 프로세스도 남은 기록을 보내고 끝낸다
    except Exception as e:                                           # 패키지가 없거나 Phoenix가 꺼져 있어도 서비스는 그대로
        _log.warning("추적을 켜지 못했어요: %s", e)
        _tracer = None


def on() -> bool:
    if not _ready:
        _init()
    return _tracer is not None


def _clean(v):
    if isinstance(v, str):
        return v[:MAX_TEXT]
    if isinstance(v, (bool, int, float)):
        return v
    return str(v)[:MAX_TEXT]


def _apply(span, attrs: dict):
    for k, v in attrs.items():
        if v is None:
            continue
        key = {"kind": "openinference.span.kind", "input": "input.value", "output": "output.value", "model": "llm.model_name",
               "prompt_tokens": "llm.token_count.prompt", "completion_tokens": "llm.token_count.completion", "total_tokens": "llm.token_count.total"}.get(k, k if "." in k else f"snowmate.{k}")
        span.set_attribute(key, _clean(v))


def start(name: str, kind: str = "CHAIN", parent_ctx=None, **attrs):
    """단계를 연다 (끝은 `end`, 「지금 단계」로 두지 않는다). parent_ctx: `parent_of`로 받은 부모. 꺼져 있으면 None."""
    if not on():
        return None
    span = _tracer.start_span(name, context=parent_ctx)
    _apply(span, {"kind": kind, **attrs})
    return span


def end(span, **attrs):
    if span is None:
        return
    _apply(span, attrs)
    span.end()


def set(span, **attrs):
    if span is not None:
        _apply(span, attrs)


def parent_of(span):
    """다른 쓰레드나 생성기 안에서 이 단계를 부모로 쓰게 넘기는 값 (꺼져 있으면 None)."""
    if span is None:
        return None
    from opentelemetry import trace as ot
    return ot.set_span_in_context(span)


@contextlib.contextmanager
def child(parent, name: str, kind: str = "CHAIN", **attrs):
    """parent 아래에 단계를 열고, 이 블록 동안 그 단계를 「지금 단계」로 둔다(안에서 부르는 게이트웨이 호출이 그 아래에 붙는다). 블록 안에서 yield하지 않는다."""
    if parent is None or not on():
        yield None
        return
    from opentelemetry import trace as ot
    with _tracer.start_as_current_span(name, context=ot.set_span_in_context(parent)) as span:
        _apply(span, {"kind": kind, **attrs})
        yield span


@contextlib.contextmanager
def call(name: str, kind: str = "LLM", parent_ctx=None, **attrs):
    """게이트웨이 호출 하나. 부모는 parent_ctx(명시) 또는 지금 단계. 지금 단계가 없으면(서버 밖 스크립트, 백그라운드 일) 혼자 선다."""
    if not on():
        yield None
        return
    with _tracer.start_as_current_span(name, context=parent_ctx) as span:
        _apply(span, {"kind": kind, **attrs})
        yield span


def usage(span, data: dict):
    """게이트웨이 응답의 usage(토큰)를 남긴다."""
    if span is None or not isinstance(data, dict):
        return
    u = data.get("usage") or {}
    _apply(span, {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"), "total_tokens": u.get("total_tokens")})
