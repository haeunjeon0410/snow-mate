"""HTTP 계층을 키 없이 시험한다: 게이트웨이 호출만 가짜로 바꾼다."""
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, gateway
from server.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=700: "한계비용은 추가로 드는 비용이에요 [S1].")
    return TestClient(app)


SEGS = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": "한계비용 은 추가 로 드는 비용 이다 %d" % i} for i in range(12)]


def test_ingest_then_ask(client):
    r = client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    assert r.status_code == 200 and r.json()["chunks"] >= 2
    r = client.post("/ask", json={"video_id": "yt1", "t": 30, "question": "한계비용 이 뭐야"})
    body = r.json()
    assert r.status_code == 200 and body["insufficient"] is False
    assert body["sources"] and body["sources"][0]["id"] == 1


def test_ask_unknown_video_is_404(client):
    r = client.post("/ask", json={"video_id": "none", "t": 0, "question": "q"})
    assert r.status_code == 404


def test_ask_rejects_empty_or_too_long_question(client):
    assert client.post("/ask", json={"video_id": "a", "t": 0, "question": ""}).status_code == 422
    assert client.post("/ask", json={"video_id": "a", "t": 0, "question": "가" * 501}).status_code == 422


def test_ingest_rejects_empty_transcript(client):
    r = client.post("/ingest", json={"video_id": "x", "title": "", "segments": [{"start": 0, "end": 1, "text": " "}]})
    assert r.status_code == 400
