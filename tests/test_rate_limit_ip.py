"""사용 한도는 접속자마다 센다: 터널은 모두 127.0.0.1로 연결해 주므로 전달 헤더(CF-Connecting-IP 등)로 구별한다.
이 PC가 아닌 곳에서 직접 온 요청의 헤더는 믿지 않는다."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from server import config, main
from server.main import app


def _hit(c, ip=None, n=1, path="/slides/abc"):
    headers = {"CF-Connecting-IP": ip} if ip else {}
    return [c.get(path, headers=headers).status_code for _ in range(n)]


def test_each_tunnel_visitor_has_their_own_limit():
    main._hits.clear()
    c = TestClient(app)
    assert set(_hit(c, "1.1.1.1", 120)) == {200}
    assert _hit(c, "1.1.1.1")[0] == 429                      # 같은 사람은 막힌다
    assert _hit(c, "2.2.2.2")[0] == 200                      # 다른 팀원은 영향이 없다


def test_without_headers_everyone_is_one_visitor():
    main._hits.clear()
    c = TestClient(app)
    assert set(_hit(c, None, 120)) == {200}
    assert _hit(c, None)[0] == 429


def test_headers_from_a_non_local_connection_are_ignored(monkeypatch):
    monkeypatch.setattr(config, "TRUST_PROXY", False)
    req = SimpleNamespace(client=SimpleNamespace(host="8.8.8.8"), headers={"cf-connecting-ip": "9.9.9.9", "x-forwarded-for": "7.7.7.7"})
    assert main._client_key(req) == "8.8.8.8"                # 직접 온 요청이 주소를 속일 수 없다
    monkeypatch.setattr(config, "TRUST_PROXY", True)
    assert main._client_key(req) == "9.9.9.9"                # 프록시 뒤라고 알려 준 서버만 믿는다
