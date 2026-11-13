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
