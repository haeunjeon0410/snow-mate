import contextlib
import json
import logging

from server import config, gateway


class _Resp:
    status_code = 200

    def __init__(self, lines):
        self._lines = lines

    def iter_lines(self):
        yield from self._lines

    def read(self):
        return b""


def _sse(obj):
    return "data: " + json.dumps(obj, ensure_ascii=False)


LINES = [_sse({"choices": [{"delta": {"content": "강의에서 "}, "finish_reason": None}]}),
         _sse({"choices": [{"delta": {"content": "확인되지 않았어요"}, "finish_reason": None}]}),
         _sse({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
         _sse({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13}}),
         "data: [DONE]"]


def _fake(monkeypatch, lines):
    monkeypatch.setattr(config, "API_KEY", "test")
    monkeypatch.setattr(gateway._client, "stream", lambda *a, **kw: contextlib.nullcontext(_Resp(lines)))


def test_stream_yields_the_text_and_ends_after_done(monkeypatch):
    _fake(monkeypatch, LINES)
    assert "".join(gateway.chat_stream([{"role": "user", "content": "x"}])) == "강의에서 확인되지 않았어요"


def test_a_slow_tail_after_the_finish_signal_is_logged(monkeypatch, caplog):
    """모델이 끝을 알린 뒤 연결이 오래 안 닫히면 서버 기록에 남긴다 (11/25 한 번 약 61초, 어디서 멈추는지 보려고, F102)."""
    _fake(monkeypatch, LINES)
    monkeypatch.setattr(gateway, "STREAM_SLOW_TAIL_SEC", -1.0)           # 시험에서는 어떤 꼬리든 「느림」으로
    with caplog.at_level(logging.WARNING, logger="snowmate.gateway"):
        list(gateway.chat_stream([{"role": "user", "content": "x"}]))
    assert any("끝 알림" in r.getMessage() and "초" in r.getMessage() for r in caplog.records)
