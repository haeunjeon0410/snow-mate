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


def test_transient_500_and_a_single_401_are_retried(monkeypatch):
    import httpx
    from server import config, gateway
    monkeypatch.setattr(config, "API_KEY", "k")
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    monkeypatch.delenv("SNOWMATE_PURPOSE", raising=False)
    codes = iter([500, 401, 200])

    def fake_post(url, **kw):
        c = next(codes)
        return httpx.Response(c, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]} if c == 200 else {"detail": "x"}, request=httpx.Request("POST", url))
    monkeypatch.setattr(gateway._client, "post", fake_post)
    assert gateway.embed(["a"]).shape == (1, 2)


def test_a_persistent_401_gives_up_quickly(monkeypatch):
    import httpx
    import pytest
    from server import config, gateway
    monkeypatch.setattr(config, "API_KEY", "k")
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    monkeypatch.delenv("SNOWMATE_PURPOSE", raising=False)
    calls = []
    monkeypatch.setattr(gateway._client, "post", lambda url, **kw: (calls.append(1), httpx.Response(401, text="no", request=httpx.Request("POST", url)))[1])
    with pytest.raises(gateway.GatewayError, match="401"):
        gateway.embed(["a"])
    assert len(calls) == 2                                              # 한 번 더 해 보고 끝낸다 (잘못된 키로 오래 붙들지 않는다)


def test_chat_reports_when_the_answer_was_cut_at_max_tokens(monkeypatch):
    from server import gateway
    monkeypatch.setattr(gateway, "_key", lambda: "k")
    out = {"choices": [{"message": {"content": "끊긴 답"}, "finish_reason": "length"}]}
    monkeypatch.setattr(gateway, "_post", lambda path, payload, timeout=90.0: out)
    info = {}
    assert gateway.chat([{"role": "user", "content": "q"}], info=info) == "끊긴 답"
    assert info == {"truncated": True}
    out["choices"][0]["finish_reason"] = "stop"
    info2 = {}
    gateway.chat([{"role": "user", "content": "q"}], info=info2)
    assert info2 == {}


def _gone(model):
    e = gateway.GatewayError(f"게이트웨이 오류 404: invalid_request_error - Model '{model}' not found")
    e.status = 404
    return e


def test_a_retired_model_is_replaced_once_and_remembered(monkeypatch):
    # 게이트웨이가 legacy로 표시한 모델(교수자 화면·판정·용어 보정)이 꺼지면 대체 모델로 한 번 더 부르고, 그 뒤로는 바로 대체 모델을 쓴다 (F128)
    monkeypatch.setattr(config, "MODEL_FALLBACK", {"old-model": "gpt-6-luna"})
    monkeypatch.setattr(gateway, "_retired", {})
    calls = []

    def post(path, payload, timeout=90.0):
        calls.append(dict(payload))
        if payload["model"] == "old-model":
            raise _gone("old-model")
        return {"choices": [{"message": {"content": "ok"}}]}
    monkeypatch.setattr(gateway, "_post", post)
    assert gateway.chat([{"role": "user", "content": "q"}], model="old-model") == "ok"
    assert [c["model"] for c in calls] == ["old-model", "gpt-6-luna"] and calls[1]["reasoning_effort"] == "none" and "reasoning_effort" not in calls[0]
    gateway.chat([{"role": "user", "content": "q"}], model="old-model")
    assert [c["model"] for c in calls][2:] == ["gpt-6-luna"]


def test_other_errors_and_models_without_a_replacement_are_not_swapped(monkeypatch):
    import pytest
    monkeypatch.setattr(config, "MODEL_FALLBACK", {"old-model": "gpt-6-luna"})
    monkeypatch.setattr(gateway, "_retired", {})

    def busy(path, payload, timeout=90.0):
        e = gateway.GatewayError("게이트웨이 오류 429: limit")
        e.status = 429
        raise e
    monkeypatch.setattr(gateway, "_post", busy)
    with pytest.raises(gateway.GatewayError, match="429"):
        gateway.chat([{"role": "user", "content": "q"}], model="old-model")          # 바쁜 것은 모델이 없는 것이 아니다
    monkeypatch.setattr(gateway, "_post", lambda path, payload, timeout=90.0: (_ for _ in ()).throw(_gone(payload["model"])))
    with pytest.raises(gateway.GatewayError, match="404"):
        gateway.chat([{"role": "user", "content": "q"}], model="no-replacement")
    assert gateway._retired == {}
