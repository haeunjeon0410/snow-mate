"""자료 보며 묻기 (C, 11/26): 크게 보기에서 물은 질문은 보고 있던 쪽(또는 보충 자료)을 근거 맨 앞에 두고, 기록에 쪽을 남기며, 영상 시점 그래프에는 넣지 않는다."""
import os

import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, insights, slides, supplement


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    p = tmp_path / "t.db"
    speech = [{"kind": "speech", "start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"리스 회계 처리 설명 {i}"} for i in range(3)]
    slide = [{"kind": "slide", "page": n, "text": t} for n, t in ((1, "리스의 정의 와 식별"), (2, "리스 부채 의 최초 측정 은 리스료 의 현재 가치"), (3, "사용권 자산 의 감가상각"))]
    for kind, ch in (("speech", speech), ("slide", slide)):
        corpus.save_chunks("v1", "11주차(1)", kind, ch, fake_embed([c["text"] for c in ch]), p)
    corpus.set_meta("v1", course="c1", course_title="재무회계", week=11, title="11주차(1)", overwrite=True, path=p)
    return p


def answer_first(messages):
    """근거 [S1]을 인용하는 가짜 답 모델 (어느 근거가 맨 앞인지 본다)."""
    answer_first.seen = messages[1]["content"]
    return "보고 계신 쪽의 내용이에요 [S1]."


def test_page_from_the_viewer_comes_first_and_is_recorded(db):
    r = ask_mod.ask("v1", 15.0, "이건 왜 그래요?", embedder=fake_embed, llm=answer_first, db_path=db, where={"doc": "v1", "page": 2})
    assert r["sources"][0]["kind"] == "slide" and r["sources"][0]["page"] == 2              # 짧은 질문이라도 보던 쪽으로 답한다
    with corpus.connect(db) as con:
        row = con.execute("SELECT origin, page, sup FROM questions").fetchone()
    assert row == ("page", 2, None)
    data = insights.light("v1", db)
    assert data["heatmap"] == [] and data["pages"] == [{"page": 2, "n": 1, "q": "이건 왜 그래요?"}]          # 시점 그래프에는 넣지 않고 「질문이 몰린 쪽」으로


def test_where_of_another_lecture_is_ignored(db):
    assert ask_mod._where_of("v1", {"doc": "v9", "page": 2}) == (None, None)
    assert ask_mod._where_of("v1", {"doc": "sup-v9-3", "page": 1}) == (None, None)
    assert ask_mod._where_of("v1", {"doc": "sup-v1-3", "page": 1}) == (None, 3)
    assert ask_mod._where_of("v1", None) == (None, None)


def test_question_from_the_supplement_viewer_counts_as_its_reaction(db):
    sid = supplement.save("v1", "리스", "리스 정리", [{"text": "리스 부채 는 리스료 의 현재 가치 로 잰다", "sources": []}], db, embedder=fake_embed)
    r = ask_mod.ask("v1", 0.0, "현재 가치는 어떻게 구해요?", embedder=fake_embed, llm=answer_first, db_path=db, where={"doc": f"sup-v1-{sid}", "page": 1})
    assert r["sources"][0]["kind"] == "supplement"
    assert supplement.result_for("v1", db)["related"] == 1                                       # 인용과 상관없이 그 자료를 보며 물은 질문은 관련 질문
    with corpus.connect(db) as con:
        assert con.execute("SELECT origin, page, sup FROM questions").fetchone() == ("page", None, sid)
    assert insights.light("v1", db)["pages"] == []                                               # 보충 자료에서 물은 것은 강의자료 쪽에 세지 않는다


def test_api_takes_doc_and_page_and_rejects_bad_ones():
    from fastapi.testclient import TestClient
    from server.main import app
    c = TestClient(app)
    bad = c.post("/ask", json={"video_id": "v1", "t": 0, "question": "왜요?", "doc": "../etc", "page": 1})
    assert bad.status_code == 422
    assert c.post("/ask", json={"video_id": "v1", "t": 0, "question": "왜요?", "doc": "v1", "page": 0}).status_code == 422
