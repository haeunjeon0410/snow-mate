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
    p = d["paragraphs"]
    assert p[0] == "안녕하세요, 교수님." and p[2] == "코르티솔이 무엇인가요?" and p[3] == "감사합니다."
    assert "「뇌질환 제1장」 강의(영상 약 13분 부근)를" in p[1] and "코르티솔의 정의에 대해" in p[1]      # 강의자료에서 못 찾은 주제: 그 강의의 부분이라고 하지 않고 보던 강의와 시점, 궁금한 주제를 말한다
    assert "강의를 듣다가 궁금한 점이 있어" not in p[1]                                       # 예전의 똑같은 틀이 아니다


def test_compose_intro_names_week_and_slide_page_and_varies_wording(tmp_path, monkeypatch):
    from server import ask as ask_mod
    db = tmp_path / "q.db"
    chunks = [{"kind": "slide", "start": None, "end": None, "page": 12, "text": "하노이 탑 시간 복잡도"}]
    corpus.save_chunks("v1", "260915-2-recursion(1)", "slide", chunks, fake_embed([c["text"] for c in chunks]), db)
    corpus.set_meta("v1", course="9", course_title="알고리즘", week=3, path=db)
    monkeypatch.setattr(ask_mod, "_embed_question", lambda q, e: fake_embed([q])[0])
    d = qna.compose("v1", 1930, "하노이 탑 시간 복잡도", chat=model("하노이 탑의 시간 복잡도가 궁금합니다.\n하노이 탑 시간 복잡도"), db_path=db)
    assert "3주차 「2-recursion(1)」 강의의 하노이 탑 시간 복잡도 부분(영상 약 32분, 강의자료 12쪽)" in d["paragraphs"][1]
    assert d["subject"] == "3주차 하노이 탑 시간 복잡도 관련 질문"
    intros = {qna.compose("v1", 60, f"질문 {n}", chat=model("질문입니다?"), db_path=db)["paragraphs"][1].split(" ", 4)[-1][:12] for n in range(12)}
    assert len(intros) == 3                                                          # 말투가 돌아가며 쓰인다 (같은 문장 반복 방지)
    assert qna.compose("v1", 60, "같은 질문", chat=model("질문입니다?"), db_path=db) == qna.compose("v1", 60, "같은 질문", chat=model("질문입니다?"), db_path=db)


def test_where_text_uses_only_what_is_known():
    assert qna.where_text("", None, "", 0, None) == "강의의 내용"
    assert qna.where_text("제2장 강의자료", 2, "편도체", 10, None) == "2주차 「제2장 강의자료」 강의의 편도체 부분"
    assert qna.lecture_name("260924-3-dynamic_programming(1) 콘텐츠메이커") == "3-dynamic_programming(1)"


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
    assert client.post("/qna/draft", json={"video_id": "nope1", "t": 61, "question": "편도체는 뭐 하는 곳이에요?"}).status_code == 404          # 모르는 영상으로 다듬기 호출(크레딧)을 일으키지 못한다
    corpus.set_meta("v1", course="c1", course_title="뇌", week=None, title="v1", overwrite=True)
    r = client.post("/qna/draft", json={"video_id": "v1", "t": 61, "question": "편도체는 뭐 하는 곳이에요?"})
    assert r.status_code == 200
    b = r.json()
    assert b["subject"] == "편도체의 역할 관련 질문" and "편도체의 역할이 무엇인가요?" in b["paragraphs"]


def test_qna_draft_validates(client):
    assert client.post("/qna/draft", json={"video_id": "v1", "t": 0, "question": ""}).status_code == 422
    assert client.post("/qna/draft", json={"video_id": "a b", "t": 0, "question": "q"}).status_code == 422


def test_slide_count(client, tmp_path):
    assert client.get("/slides/v1").json() == {"pages": 0, "title": None}
    d = tmp_path / "slides" / "v1"
    d.mkdir(parents=True)
    for i in (1, 2, 3):
        (d / f"{i}.jpg").write_bytes(b"x")
    assert client.get("/slides/v1").json() == {"pages": 3, "title": None}
