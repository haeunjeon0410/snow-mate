"""자료 보며 묻기 (C, 11/26, 피드백 3차): 크게 보기에서도 답은 기본 질문창과 같고, 가리키는 짧은 질문만 보던 쪽을 근거 맨 앞에 둔다.
「강의자료에서 물은 질문」·보충 자료 관련 질문은 답이 그 쪽·그 자료를 인용했을 때만 센다. 영상 시점 그래프에는 넣지 않는다."""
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
    r = ask_mod.ask("v1", 15.0, "이 부분 왜 그래요?", embedder=fake_embed, llm=answer_first, db_path=db, where={"doc": "v1", "page": 2})
    assert r["sources"][0]["kind"] == "slide" and r["sources"][0]["page"] == 2              # 짧은 질문이라도 보던 쪽으로 답한다
    with corpus.connect(db) as con:
        row = con.execute("SELECT origin, page, sup FROM questions").fetchone()
    assert row == ("page", 2, None)
    data = insights.light("v1", db)
    assert data["heatmap"] == [] and data["pages"] == [{"page": 2, "n": 1, "q": "이 부분 왜 그래요?"}]          # 시점 그래프에는 넣지 않고 「질문이 몰린 쪽」으로


def test_where_of_another_lecture_is_ignored(db):
    assert ask_mod._where_of("v1", {"doc": "v9", "page": 2}) == (None, None)
    assert ask_mod._where_of("v1", {"doc": "sup-v9-3", "page": 1}) == (None, None)
    assert ask_mod._where_of("v1", {"doc": "sup-v1-3", "page": 1}) == (None, 3)
    assert ask_mod._where_of("v1", None) == (None, None)


def test_viewer_does_not_trap_other_questions(db):
    """크게 보기에 있어도 그 쪽과 상관없는 질문은 기본처럼 답하고 그 쪽으로 세지 않는다."""
    r = ask_mod.ask("v1", 15.0, "사용권 자산 의 감가상각 은 어떻게 하나요", embedder=fake_embed, llm=answer_first, db_path=db, where={"doc": "v1", "page": 1})
    assert r["sources"][0].get("page") != 1
    with corpus.connect(db) as con:
        assert con.execute("SELECT origin, page, sup FROM questions").fetchone() == ("page", None, None)          # 크게 보기에서 물었다(시점 그래프 밖)는 남기지만 쪽으로는 세지 않는다
    assert insights.light("v1", db)["pages"] == []


def cite_sup(messages):
    """근거 가운데 보충 자료 발췌를 인용하는 가짜 답 모델."""
    n = next((line.split("]")[0][2:] for line in messages[1]["content"].splitlines() if line.startswith("[S") and "보충 자료" in line), None)
    return f"보충 자료 내용이에요 [S{n}]." if n else "강의에서 확인되지 않았어요."


def test_question_from_the_supplement_viewer_counts_when_it_cites_it(db):
    sid = supplement.save("v1", "리스", "리스 정리", [{"text": "리스 부채 는 리스료 의 현재 가치 로 잰다", "sources": []}], db, embedder=fake_embed)
    r = ask_mod.ask("v1", 0.0, "리스 부채 는 리스료 의 현재 가치 로 재나요", embedder=fake_embed, llm=cite_sup, db_path=db, where={"doc": f"sup-v1-{sid}", "page": 1})
    assert any(s["kind"] == "supplement" for s in r["sources"])
    assert supplement.result_for("v1", db)["related"] == 1
    with corpus.connect(db) as con:
        assert con.execute("SELECT origin, page, sup FROM questions").fetchone() == ("page", None, sid)
    assert insights.light("v1", db)["pages"] == []


def test_api_takes_doc_and_page_and_rejects_bad_ones():
    from fastapi.testclient import TestClient
    from server.main import app
    c = TestClient(app)
    bad = c.post("/ask", json={"video_id": "v1", "t": 0, "question": "왜요?", "doc": "../etc", "page": 1})
    assert bad.status_code == 422
    assert c.post("/ask", json={"video_id": "v1", "t": 0, "question": "왜요?", "doc": "v1", "page": 0}).status_code == 422


def test_follow_up_in_the_viewer_carries_its_page_and_supplement_to_the_thread(db):
    """영상에서 시작한 줄기를 크게 보기에서 이어 물어도(새 1건이 아니다) 답이 인용한 쪽과 보충 자료는 그 줄기에 남는다 (11/27)."""
    first = ask_mod.ask("v1", 15.0, "리스 회계 처리 는 어떻게 하나요", embedder=fake_embed, llm=answer_first, db_path=db, thread="aaaa1111bbbb2222")
    hist = [{"q": "리스 회계 처리 는 어떻게 하나요", "a": first["answer"]}]
    f = ask_mod.ask("v1", 15.0, "그럼 이 부분 왜 그래요?", embedder=fake_embed, llm=answer_first, db_path=db, where={"doc": "v1", "page": 2},
                    history=hist, thread="cccc3333dddd4444", prev="aaaa1111bbbb2222")
    assert f["thread"] == "aaaa1111bbbb2222"
    with corpus.connect(db) as con:
        assert con.execute("SELECT origin, page, sup FROM questions").fetchall() == [("video", 2, None)]          # 한 줄기, 시점 그래프와 쪽 둘 다에
    data = insights.light("v1", db)
    assert len(data["heatmap"]) == 1 and data["pages"] == [{"page": 2, "n": 1, "q": "리스 회계 처리 는 어떻게 하나요"}]
    sid = supplement.save("v1", "리스", "리스 정리", [{"text": "리스 부채 는 리스료 의 현재 가치 로 잰다", "sources": []}], db, embedder=fake_embed)
    hist.append({"q": "그럼 이 부분 왜 그래요?", "a": f["answer"]})
    ask_mod.ask("v1", 0.0, "그럼 리스 부채 는 리스료 의 현재 가치 로 재는 거죠?", embedder=fake_embed, llm=cite_sup, db_path=db,
                where={"doc": f"sup-v1-{sid}", "page": 1}, history=hist, thread="eeee5555ffff6666", prev="aaaa1111bbbb2222")
    assert supplement.result_for("v1", db)["related"] == 1          # 이어 질문의 답이 보충 자료를 인용했으면 그 줄기가 관련 질문
