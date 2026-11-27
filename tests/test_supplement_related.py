"""보충 자료의 관련 질문: 영상 질문창의 답이 그 보충 자료를 근거로 인용했을 때 센다 (처음 질문도, 이어 질문도 그 줄기에).
크게 보기에서 묻는 기능은 11/27에 뺐다: 예전 기록(origin=page)은 시점 그래프에 넣지 않는다."""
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
    corpus.save_chunks("v1", "11주차(1)", "speech", speech, fake_embed([c["text"] for c in speech]), p)
    corpus.set_meta("v1", course="c1", course_title="재무회계", week=11, title="11주차(1)", overwrite=True, path=p)
    return p


def answer_first(messages):
    return "강의에서 설명한 내용이에요 [S1]."


def cite_sup(messages):
    """근거 가운데 보충 자료 발췌를 인용하는 가짜 답 모델."""
    n = next((line.split("]")[0][2:] for line in messages[1]["content"].splitlines() if line.startswith("[S") and "보충 자료" in line), None)
    return f"보충 자료 내용이에요 [S{n}]." if n else "강의에서 확인되지 않았어요."


def test_an_answer_that_cites_the_supplement_counts_as_its_related_question(db):
    supplement.save("v1", "리스", "리스 정리", [{"text": "리스 부채 는 리스료 의 현재 가치 로 잰다", "sources": []}], db, embedder=fake_embed)
    r = ask_mod.ask("v1", 0.0, "리스 부채 는 리스료 의 현재 가치 로 재나요", embedder=fake_embed, llm=cite_sup, db_path=db)
    assert any(s["kind"] == "supplement" for s in r["sources"])
    assert supplement.result_for("v1", db)["related"] == 1
    with corpus.connect(db) as con:
        assert con.execute("SELECT origin FROM questions").fetchone() == ("video",)


def test_a_follow_up_that_cites_the_supplement_counts_on_its_thread(db):
    first = ask_mod.ask("v1", 15.0, "리스 회계 처리 는 어떻게 하나요", embedder=fake_embed, llm=answer_first, db_path=db, thread="aaaa1111bbbb2222")
    hist = [{"q": "리스 회계 처리 는 어떻게 하나요", "a": first["answer"]}]
    supplement.save("v1", "리스", "리스 정리", [{"text": "리스 부채 는 리스료 의 현재 가치 로 잰다", "sources": []}], db, embedder=fake_embed)
    f = ask_mod.ask("v1", 0.0, "그럼 리스 부채 는 리스료 의 현재 가치 로 재는 거죠?", embedder=fake_embed, llm=cite_sup, db_path=db,
                    history=hist, thread="eeee5555ffff6666", prev="aaaa1111bbbb2222")
    assert f["thread"] == "aaaa1111bbbb2222"
    with corpus.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 1          # 이어 질문은 새 1건이 아니다
    assert supplement.result_for("v1", db)["related"] == 1


def test_old_viewer_questions_stay_out_of_the_time_chart(db):
    corpus.log_question("v1", 15.0, "영상에서 물은 질문", "answered", 0.6, "2026-11-20", db)
    with corpus.connect(db) as con:
        con.execute("INSERT INTO questions(video_id, t, text, outcome, top_score, day, origin, page) VALUES ('v1', 0, '예전에 크게 보기에서 물은 질문', 'answered', 0.6, '2026-11-26', 'page', 2)")
    data = insights.light("v1", db)
    assert data["total"] == 2 and sum(b["count"] for b in data["heatmap"]) == 1 and "pages" not in data


def test_api_ignores_no_longer_used_viewer_fields():
    from fastapi.testclient import TestClient
    from server.main import app
    r = TestClient(app).post("/ask", json={"video_id": "nosuchvideo1", "t": 0, "question": "왜요?", "doc": "v1", "page": 2})
    assert r.status_code != 422                                                       # 예전 확장이 보내도 요청은 받는다 (값은 쓰지 않는다)
