"""Q&A 글 틀과 강의자료 쪽수: 모델 호출은 가짜로 바꿔 키 없이 시험한다."""
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, corpus, gateway, qna, slides
from server.main import app


def model(text):
    return lambda m, max_tokens=0: text


def test_polish_returns_sentence_and_headline():
    out = qna.polish("아 HPA 축 순서가 어떻게 돼?", chat=model("HPA 축의 순서가 어떻게 되는지 궁금합니다.\nHPA 축의 순서"))
    assert out == ("HPA 축의 순서가 어떻게 되는지 궁금합니다.", "HPA 축의 순서")


def test_polish_rejects_headline_that_is_not_a_noun_phrase():
    assert qna.polish("q", chat=model("코르티솔이 무엇인가요?\n코르티솔이 무엇인지 질문드립니다"))[1] == ""
    assert qna.polish("q", chat=model("코르티솔이 무엇인가요?\n코르티솔 관련 질문"))[1] == "코르티솔"          # 뒤의 "관련 질문"은 우리가 붙인다
    assert qna.polish("q", chat=model("코르티솔이 무엇인가요?\n제목: 코르티솔의 역할"))[1] == "코르티솔의 역할"
    assert qna.polish("q", chat=model("코르티솔이 무엇인가요?"))[1] == ""


def test_polish_falls_back_when_model_fails_or_output_is_odd():
    def boom(m, max_tokens=0):
        raise gateway.GatewayError("down")
    assert qna.polish("편도체는   뭐 하는 곳이에요?", chat=boom) == ("편도체는 뭐 하는 곳이에요?", "")
    assert qna.polish("짧은 질문", chat=model("")) == ("짧은 질문", "")
    assert qna.polish("짧은 질문", chat=model("가" * 400)) == ("짧은 질문", "")


def test_polish_strips_quotes():
    assert qna.polish("질문", chat=model("“코르티솔이 무엇인가요?”\n코르티솔의 정의"))[0] == "코르티솔이 무엇인가요?"


def seed(db):
    vecs = fake_embed(["한계비용은 추가로 드는 비용이다"])
    corpus.save_chunks("v1", "뇌질환 제1장", "speech", [{"start": 0, "end": 10, "text": "한계비용은 추가로 드는 비용이다"}], vecs, db)


def test_compose_has_template_and_title(tmp_path):
    db = tmp_path / "q.db"
    seed(db)
    d = qna.compose("v1", 754, "코르티솔이 뭐야", chat=model("코르티솔이 무엇인가요?\n코르티솔의 정의"), db_path=db)
    assert d["subject"] == "1장 코르티솔의 정의 관련 질문"
    assert d["paragraphs"] == ["안녕하세요, 교수님.", "강의를 듣다가 궁금한 점이 있어 질문드립니다.", "코르티솔이 무엇인가요?", "감사합니다."]
    assert "12:34" not in " ".join(d["paragraphs"]) + d["subject"]               # 시각은 쓰지 않는다


def test_compose_subject_falls_back_to_lecture_title(tmp_path):
    db = tmp_path / "q.db"
    seed(db)
    assert qna.compose("v1", 0, "질문", chat=model("정중한 질문입니다?"), db_path=db)["subject"] == "1장 강의 내용 관련 질문"
    assert qna.compose("none", 0, "질문", chat=model(""), db_path=db)["subject"] == "강의 내용 관련 질문"
    assert qna.chapter_of("260924-3-dynamic_programming(1)") == "" and qna.chapter_of("4강 내용") == "4강" and qna.chapter_of("2주차 [9월]") == "2주차"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=700: "편도체의 역할이 무엇인가요?\n편도체의 역할")
    from server import main
    main._hits.clear()
    return TestClient(app)


def test_qna_draft_endpoint(client):
    r = client.post("/qna/draft", json={"video_id": "v1", "t": 61, "question": "편도체는 뭐 하는 곳이에요?"})
    assert r.status_code == 200
    b = r.json()
    assert b["subject"] == "편도체의 역할 관련 질문" and "편도체의 역할이 무엇인가요?" in b["paragraphs"]


def test_qna_draft_validates(client):
    assert client.post("/qna/draft", json={"video_id": "v1", "t": 0, "question": ""}).status_code == 422
    assert client.post("/qna/draft", json={"video_id": "a b", "t": 0, "question": "q"}).status_code == 422


def test_slide_count(client, tmp_path):
    assert client.get("/slides/v1").json() == {"pages": 0}
    d = tmp_path / "slides" / "v1"
    d.mkdir(parents=True)
    for i in (1, 2, 3):
        (d / f"{i}.jpg").write_bytes(b"x")
    assert client.get("/slides/v1").json() == {"pages": 3}
