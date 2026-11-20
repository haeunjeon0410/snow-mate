"""교수님 답변 한 번으로 모두에게 (R19)."""
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import ask as ask_mod
from server import config, corpus, main, professor
from server.main import app


@pytest.fixture
def db(tmp_path, lecture):
    p = tmp_path / "pr.db"
    for vid, week in (("v1", 2), ("v2", 3)):
        ch = corpus.chunk_segments(lecture)
        corpus.save_chunks(vid, "경제학", "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="1", course_title="경제", week=week, title=vid, overwrite=True, path=p)
    corpus.save_chunks("x1", "다른 강좌", "speech", [{"kind": "speech", "start": 0.0, "end": 9.0, "text": "다른 강좌 내용"}], fake_embed(["다른 강좌 내용"]), p)
    corpus.set_meta("x1", course="9", course_title="다른", week=1, title="x1", overwrite=True, path=p)
    return p


Q = "교수님 중간고사 범위가 어디까지예요"


def no_llm(messages):
    raise AssertionError("교수님 답변이 있으면 AI를 부르면 안 된다")


def test_a_matching_question_in_the_same_course_gets_the_professors_answer_without_a_model_call(db):
    professor.add("v1", Q, "중간고사 범위는 3장까지입니다.", fake_embed([Q])[0], path=db)
    for vid in ("v1", "v2"):                                                           # 같은 강좌의 다른 영상에서도
        r = ask_mod.ask(vid, 30.0, Q, embedder=fake_embed, llm=no_llm, db_path=db)
        assert r["route"] == "professor" and r["answer"] == "중간고사 범위는 3장까지입니다." and r["insufficient"] is False and r["sources"] == []
    other = ask_mod.ask("x1", 5.0, Q, embedder=fake_embed, llm=lambda m: "강의에서 확인되지 않았어요", db_path=db)      # 다른 강좌에는 나가지 않는다
    assert other.get("route") != "professor"


def test_different_questions_and_follow_ups_do_not_get_the_professors_answer(db):
    professor.add("v1", Q, "3장까지입니다.", fake_embed([Q])[0], path=db)
    r = ask_mod.ask("v1", 30.0, "한계비용 은 무엇 인가", embedder=fake_embed, llm=lambda m: "한계비용은 추가 비용이에요 [S1].", db_path=db)
    assert r.get("route") != "professor"
    f = ask_mod.ask("v1", 30.0, Q, embedder=fake_embed, llm=lambda m: "강의에서 확인되지 않았어요", db_path=db, mode="easier", history=[{"q": Q, "a": "a"}])
    assert f.get("route") != "professor"                                              # 꼬리 질문은 AI의 일이다


def test_stream_returns_the_answer_directly_and_the_question_is_still_recorded(db):
    professor.add("v1", Q, "3장까지입니다.", fake_embed([Q])[0], path=db)
    ev = list(ask_mod.ask_stream("v1", 30.0, Q, embedder=fake_embed, llm_stream=lambda m: (_ for _ in ()).throw(AssertionError("모델 호출")), db_path=db))
    assert [k for k, _ in ev] == ["done"] and ev[0][1]["route"] == "professor"


def test_remove_and_replace_and_masking(db):
    a = professor.add("v1", Q, "답 1 제 번호는 20201234 입니다", fake_embed([Q])[0], forward_id=5, path=db)
    assert "20201234" not in professor.list_for("v1", db)[0]["answer"]
    b = professor.add("v1", Q, "답 2 입니다", fake_embed([Q])[0], forward_id=5, path=db)       # 같은 질문(forward_id)의 답은 바꾼다
    assert [x["id"] for x in professor.list_for("v1", db)] == [b] and a != b
    assert professor.remove(b, db) is True and professor.remove(b, db) is False
    assert professor.lookup("v1", fake_embed([Q])[0], db) is None
    with pytest.raises(ValueError):
        professor.add("v1", Q, "   ", fake_embed([Q])[0], path=db)


def test_only_the_instructor_can_write_and_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "e.db")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", False)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "k")
    monkeypatch.setattr(config, "DEV", False)
    main._hits.clear()
    c = TestClient(app)
    body = {"video_id": "v1", "question": Q, "answer": "3장까지"}
    assert c.post("/answers", json=body).status_code == 401
    assert c.get("/answers", params={"video_id": "v1"}).status_code == 401
    assert c.post("/answers/1/delete").status_code == 401
    monkeypatch.setattr(main.ask_mod, "_embed_question", lambda q, e: fake_embed([q])[0])
    ok = c.post("/answers", json=body, headers={"X-Snowmate-Key": "k"})
    assert ok.status_code == 200
    assert c.get("/answers", params={"video_id": "v1"}, headers={"X-Snowmate-Key": "k"}).json()["items"][0]["answer"] == "3장까지"
    assert c.post(f"/answers/{ok.json()['id']}/delete", headers={"X-Snowmate-Key": "k"}).json() == {"ok": True}
    assert c.post("/answers", json={**body, "answer": "  "}, headers={"X-Snowmate-Key": "k"}).status_code == 422
