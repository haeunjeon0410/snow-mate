"""개발·평가 호출의 크레딧 아끼기: 개발 목적일 때만 같은 호출을 디스크에서 되돌려 주고, 서비스(서버) 호출은 늘 새로 부른다."""
from server import config, gateway


def _setup(monkeypatch, tmp_path, purpose):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gateway, "_cache_con", None)
    monkeypatch.setattr(gateway, "_budget_checked", True)
    monkeypatch.setattr(gateway, "_key", lambda: "k")
    monkeypatch.delenv("SNOWMATE_NO_CACHE", raising=False)
    if purpose:
        monkeypatch.setenv("SNOWMATE_PURPOSE", purpose)
    else:
        monkeypatch.delenv("SNOWMATE_PURPOSE", raising=False)
    calls = []
    monkeypatch.setattr(gateway, "_post_uncached", lambda path, payload, timeout=90.0: (calls.append(path) or {"choices": [{"message": {"content": "답"}}], "n": len(calls)}))
    return calls


def test_dev_calls_are_cached(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, "dev")
    msg = [{"role": "user", "content": "질문"}]
    assert gateway.chat(msg) == "답" and gateway.chat(msg) == "답"
    assert len(calls) == 1                                           # 같은 호출은 한 번만 나간다
    gateway.chat([{"role": "user", "content": "다른 질문"}])
    assert len(calls) == 2
    monkeypatch.setenv("SNOWMATE_NO_CACHE", "1")
    gateway.chat(msg)
    assert len(calls) == 3                                           # 새 결과가 필요하면 끌 수 있다


def test_service_calls_are_never_cached(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, None)
    msg = [{"role": "user", "content": "질문"}]
    gateway.chat(msg)
    gateway.chat(msg)
    assert len(calls) == 2
