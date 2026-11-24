"""게이트웨이 호출이 시간 초과·연결 끊김으로 실패하면 두 번까지 다시 한다 (11/24: 느린 게이트웨이 때문에 영상 처리가 통째로 실패했다)."""
import httpx
import pytest

from server import config, gateway


class _Resp:
    status_code = 200
    headers = {}
    def json(self):
        return {"ok": True}


def test_post_retries_timeouts_then_succeeds(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "k"); monkeypatch.setattr(gateway, "_net_wait", lambda a: None)
    calls = []
    def post(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise httpx.ReadTimeout("The read operation timed out")
        return _Resp()
    monkeypatch.setattr(gateway._client, "post", post)
    assert gateway._post_uncached("/embeddings/", {}) == {"ok": True} and len(calls) == 3


def test_post_gives_up_after_two_network_retries(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "k"); monkeypatch.setattr(gateway, "_net_wait", lambda a: None)
    calls = []
    def post(*a, **k):
        calls.append(1); raise httpx.ConnectError("down")
    monkeypatch.setattr(gateway._client, "post", post)
    with pytest.raises(gateway.GatewayError):
        gateway._post_uncached("/embeddings/", {})
    assert len(calls) == 1 + gateway.NET_RETRIES


def test_embed_many_keeps_order_and_reports_progress():
    import numpy as np
    seen, steps = [], []
    def fake(batch):
        seen.append(len(batch))
        return np.array([[float(t)] for t in batch], dtype=np.float32)
    out = gateway.embed_many([str(i) for i in range(37)], batch=16, workers=4, embedder=fake, progress=lambda d, n: steps.append((d, n)))          # 묶음 크기는 인자로
    assert [float(x) for x in out[:, 0]] == list(range(37))            # 동시에 보내도 원래 순서
    assert sorted(seen) == [5, 16, 16] and steps[-1] == (3, 3)
