from server import config, gateway


def _capture(monkeypatch):
    seen = {}
    monkeypatch.setattr(gateway, "_post", lambda path, payload, timeout=90.0: seen.update(p=payload) or {"choices": [{"message": {"content": "ok"}}]})
    return seen


def test_gpt6_models_turn_reasoning_off(monkeypatch):
    seen = _capture(monkeypatch)
    monkeypatch.setattr(config, "CHAT_MODEL", "gpt-6-luna")
    gateway.chat([{"role": "user", "content": "q"}])
    assert seen["p"]["reasoning_effort"] == "none" and seen["p"]["model"] == "gpt-6-luna"


def test_other_models_do_not_get_the_parameter(monkeypatch):
    seen = _capture(monkeypatch)
    monkeypatch.setattr(config, "CHAT_MODEL", "claude-haiku-5-5")
    gateway.chat([{"role": "user", "content": "q"}])
    assert "reasoning_effort" not in seen["p"]


def test_a_rate_limit_answer_is_retried_after_waiting_and_then_succeeds(monkeypatch):
    import httpx
    from server import config, gateway
    monkeypatch.setattr(config, "API_KEY", "k")
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    calls = []

    def fake_post(url, **kw):
        calls.append(url)
        return httpx.Response(429 if len(calls) < 3 else 200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(gateway._client, "post", fake_post)
    assert gateway.embed(["a"]).shape == (1, 2) and len(calls) == 3


def test_it_gives_up_after_the_retries_and_reports_the_status(monkeypatch):
    import httpx
    import pytest
    from server import config, gateway
    monkeypatch.setattr(config, "API_KEY", "k")
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    monkeypatch.setattr(gateway._client, "post", lambda url, **kw: httpx.Response(429, text="limit", request=httpx.Request("POST", url)))
    with pytest.raises(gateway.GatewayError, match="429"):
        gateway.embed(["a"])


def test_dev_scripts_use_the_dev_key_and_the_server_uses_the_service_key(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "service")
    monkeypatch.setattr(config, "DEV_API_KEY", "dev")
    monkeypatch.delenv("SNOWMATE_PURPOSE", raising=False)
    assert gateway._key() == "service"
    monkeypatch.setenv("SNOWMATE_PURPOSE", "dev")
    assert gateway._key() == "dev"


def test_dev_scripts_fall_back_to_the_service_key_with_a_warning(monkeypatch, capsys):
    monkeypatch.setattr(config, "API_KEY", "service")
    monkeypatch.setattr(config, "DEV_API_KEY", "")
    monkeypatch.setenv("SNOWMATE_PURPOSE", "dev")
    monkeypatch.setattr(gateway, "_warned", False)
    assert gateway._key() == "service" and "섞입니다" in capsys.readouterr().err
    gateway._key()
    assert capsys.readouterr().err == ""                   # 경고는 한 번만
