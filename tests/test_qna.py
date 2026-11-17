"""Q&A 글 틀과 강의자료 쪽수: 모델 호출은 가짜로 바꿔 키 없이 시험한다."""
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, corpus, gateway, qna, slides
from server.main import app


def test_polish_uses_model_text():
    out = qna.polish("아 HPA 축 순서가 어떻게 돼?", chat=lambda m, max_tokens=0: "HPA 축의 순서가 어떻게 되는지 궁금합니다.")
    assert out == "HPA 축의 순서가 어떻게 되는지 궁금합니다."


def test_polish_falls_back_when_model_fails_or_output_is_odd():
    def boom(m, max_tokens=0): raise gateway.GatewayError("down")
    assert qna.polish("편도체는   뭐 하는 곳이에요?", chat=boom) == "편도체는 뭐 하는 곳이에요?"
    assert qna.polish("짧은 질문", chat=lambda m, max_tokens=0: "") == "짧은 질문"
    assert qna.polish("짧은 질문", chat=lambda m, max_tokens=0: "가" * 400) == "짧은 질문"


def test_polish_strips_quotes():
    assert qna.polish("질문", chat=lambda m, max_tokens=0: "“코르티솔이 무엇인가요?”") == "코르티솔이 무엇인가요?"


def test_compose_has_template_and_title(tmp_path):
    db = tmp_path / "q.db"
    vecs = fake_embed(["한계비용은 추가로 드는 비용이다"])
    corpus.save_chunks("v1", "뇌질환 제1장", "speech", [{"start": 0, "end": 10, "text": "한계비용은 추가로 드는 비용이다"}], vecs, db)
    d = qna.compose("v1", 754, "코르티솔이 뭐야", chat=lambda m, max_tokens=0: "코르티솔이 무엇인가요?", db_path=db)
    assert d["subject"] == "뇌질환 제1장 강의 질문드립니다"
    assert d["paragraphs"] == ["안녕하세요, 교수님.", "뇌질환 제1장 강의를 듣다가 궁금한 점이 있어 질문드립니다.", "코르티솔이 무엇인가요?", "감사합니다."]
    assert "12:34" not in " ".join(d["paragraphs"]) + d["subject"]               # 시각은 쓰지 않는다


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=700: "편도체의 역할이 무엇인가요?")
    from server import main
    main._hits.clear()
    return TestClient(app)


def test_qna_draft_endpoint(client):
    r = client.post("/qna/draft", json={"video_id": "v1", "t": 61, "question": "편도체는 뭐 하는 곳이에요?"})
    assert r.status_code == 200
    b = r.json()
    assert b["subject"].endswith("강의 질문드립니다") and "편도체의 역할이 무엇인가요?" in b["paragraphs"]


def test_qna_draft_validates(client):
    assert client.post("/qna/draft", json={"video_id": "v1", "t": 0, "question": ""}).status_code == 422
    assert client.post("/qna/draft", json={"video_id": "a b", "t": 0, "question": "q"}).status_code == 422


def test_slide_count(client, tmp_path):
    assert client.get("/slides/v1").json() == {"pages": 0}
    d = tmp_path / "slides" / "v1"; d.mkdir(parents=True)
    for i in (1, 2, 3): (d / f"{i}.jpg").write_bytes(b"x")
    assert client.get("/slides/v1").json() == {"pages": 3}
