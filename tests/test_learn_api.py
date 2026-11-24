"""복습·탐색 API: 오류 응답과 사용 한도 (모델은 부르지 않는다)."""
import pytest
from fastapi.testclient import TestClient

from server import gateway, learn, main
from server.main import app


@pytest.fixture
def c():
    main._hits.clear()
    return TestClient(app)


def test_each_route_maps_errors_to_404_and_502(c, monkeypatch):
    for route, fn in [("chapters", "chapters"), ("summary", "summary")]:
        monkeypatch.setattr(learn, fn, lambda vid, **kw: (_ for _ in ()).throw(learn.NoSpeech(vid)))
        assert c.get(f"/lecture/v1/{route}").status_code == 404
        monkeypatch.setattr(learn, fn, lambda vid, **kw: (_ for _ in ()).throw(ValueError("깨진 JSON")))
        r = c.get(f"/lecture/v1/{route}")
        assert r.status_code == 502 and "깨진" not in r.text                         # 내부 오류 내용은 내보내지 않는다
        monkeypatch.setattr(learn, fn, lambda vid, **kw: (_ for _ in ()).throw(gateway.GatewayError("게이트웨이 오류 500")))
        assert c.get(f"/lecture/v1/{route}").status_code == 502
        monkeypatch.setattr(learn, fn, lambda vid, **kw: {"ok": route})
        assert c.get(f"/lecture/v1/{route}").json() == {"ok": route}


def test_search_validates_the_query_and_the_video_id(c, monkeypatch):
    monkeypatch.setattr(learn, "search", lambda vid, q, **kw: {"items": [], "q": q})
    assert c.get("/lecture/v1/search", params={"q": "하노이"}).json()["q"] == "하노이"
    assert c.get("/lecture/v1/search", params={"q": "   "}).status_code == 422
    assert c.get("/lecture/v1/search", params={"q": "x" * 101}).status_code == 422
    assert c.get("/lecture/v1/search").status_code == 422
    assert c.get("/lecture/..%2Fx/summary").status_code in (404, 422)


def test_model_backed_routes_are_rate_limited_per_visitor(c, monkeypatch):
    monkeypatch.setattr(learn, "summary", lambda vid, **kw: {"ok": 1})
    codes = [c.get("/lecture/v1/summary", headers={"CF-Connecting-IP": "9.9.9.9"}).status_code for _ in range(32)]
    assert codes.count(200) == 30 and codes.count(429) == 2
    assert c.get("/lecture/v1/summary", headers={"CF-Connecting-IP": "8.8.8.8"}).status_code == 200


def test_quiz_and_prerequisite_routes_are_gone(c):
    """확인 퀴즈와 먼저 알면 좋은 개념은 11/25에 뺐다 (plan 결정 로그): 주소가 남아 모델을 부르지 않게."""
    for route in ("quiz", "prereq"):
        assert c.get(f"/lecture/v1/{route}").status_code == 404
