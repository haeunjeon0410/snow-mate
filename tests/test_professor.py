import time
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


# ---- Q&A 게시판에서 가져온 교수님 답 ----
def emb(qs):
    return [fake_embed([q])[0] for q in qs]


BOARD = {"question": "9주차 퀴즈 9번 문제에서 거짓인 부분이 어디인지 알고 싶어요", "answer": "질문 감사드립니다. 마리화나는 중독과는 관계가 없습니다. 김주원 학생도 참고하세요."}


def test_board_answers_from_my_pc_are_live_at_once_names_masked_and_personal_ones_skipped(db):
    out = professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD, {"question": "8주차 출결이 결석으로 나와요 확인 부탁드려요", "answer": "담당자에게 문의하세요 그러면 인정하겠습니다"},
                                                            {"question": "짧", "answer": "짧은 답"}], local=True, embedder=emb, path=db)
    assert out == {"accepted": 1, "live": 1, "skipped": 2}
    got = professor.list_for("v1", db)[0]
    assert got["source"] == "board" and "김주원" not in got["answer"] and "학생도 참고하세요" in got["answer"]
    assert got["day"] == time.strftime("%Y-%m-%d")                                                                  # 날짜가 없으면 가져온 날
    r = ask_mod.ask("v2", 30.0, BOARD["question"], embedder=fake_embed, llm=no_llm, db_path=db)                    # 같은 강좌의 다른 영상에서 같은 질문
    assert r["route"] == "professor" and r["professor"]["source"] == "board"


def test_board_answers_over_the_tunnel_need_two_different_installs_and_removed_ones_stay_removed(db):
    one = professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD], local=False, embedder=emb, path=db)
    assert one == {"accepted": 1, "live": 0, "skipped": 0} and professor.list_for("v1", db) == []
    again = professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD], local=False, embedder=emb, path=db)           # 같은 설치가 또 알려도 한 명이다
    assert again["live"] == 0
    two = professor.ingest("1", "v1", "install-bbbbbbbb", [BOARD], local=False, embedder=emb, path=db)
    assert two["live"] == 1 and len(professor.list_for("v1", db)) == 1
    aid = professor.list_for("v1", db)[0]["id"]
    professor.remove(aid, db)
    gone = professor.ingest("1", "v1", "install-cccccccc", [BOARD], local=True, embedder=emb, path=db)             # 교수자가 지운 것은 다시 켜지 않는다
    assert gone["live"] == 0 and professor.list_for("v1", db) == []


def test_ingest_endpoint_validates_and_is_trusted_only_from_this_pc(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "q.db")
    monkeypatch.setattr(main.ask_mod, "_embed_question", lambda q, e: fake_embed([q])[0])
    main._hits.clear()
    c = TestClient(app)
    body = {"video_id": "v1", "course": "1", "reporter": "install-aaaaaaaa", "items": [BOARD]}
    assert c.post("/qa/ingest", json=body).json() == {"accepted": 1, "live": 1, "skipped": 0}                    # 이 PC
    tunnel = c.post("/qa/ingest", json={**body, "course": "2", "reporter": "install-bbbbbbbb"}, headers={"CF-Connecting-IP": "1.2.3.4"})
    assert tunnel.json()["live"] == 0                                                                           # 전달 표시가 붙은 요청은 이 PC가 아니다
    assert c.post("/qa/ingest", json={**body, "reporter": "x"}).status_code == 422
    assert c.post("/qa/ingest", json={**body, "items": [{"question": "  ", "answer": "답"}]}).status_code == 422
    assert c.post("/qa/ingest", json={**body, "items": [BOARD] * 11}).status_code == 422


def test_board_answers_are_evidence_for_the_ai_when_the_question_is_related_but_not_identical(db, monkeypatch):
    monkeypatch.setattr(professor, "RELATED_MIN_SIMILARITY", 0.3)
    professor.ingest("1", "v1", "install-aaaaaaaa", [{"question": "중간고사 시험 범위 안내 문의입니다 부탁드립니다", "answer": "중간고사 시험 범위는 3장까지이고 4장은 포함되지 않습니다"}], local=True, embedder=emb, path=db)
    seen = []

    def llm(messages):
        seen.append(messages[-1]["content"])
        return "교수님이 Q&A에 중간고사 시험 범위는 3장까지라고 답하셨어요 [S1]."
    r = ask_mod.ask("v2", 30.0, "중간고사 시험 범위가 어디까지인가요", embedder=fake_embed, llm=llm, db_path=db)
    assert r.get("route") != "professor" and "교수님 Q&A 답변" in seen[0] and "3장까지" in seen[0]               # 그대로 내보내지 않고 AI가 읽을 근거로만 넣는다
    assert r["sources"] and r["sources"][0]["kind"] == "qa" and r["sources"][0]["label"] == "교수님 답변"
    off = ask_mod.ask("x1", 5.0, "중간고사 시험 범위가 어디까지인가요", embedder=fake_embed, llm=lambda m: "강의에서 확인되지 않았어요", db_path=db)
    assert not off.get("sources")                                                                      # 다른 강좌에는 쓰이지 않는다


def test_missing_note_embeddings_are_filled_once(db):
    aid = professor.add("v1", "질문 하나 입니다 여기에", "답 하나 입니다 여기에", fake_embed(["질문 하나 입니다 여기에"])[0], path=db, source="board", course="1")
    assert professor.backfill_avec(emb, db) == 1 and professor.backfill_avec(emb, db) == 0 and aid


def test_board_answer_keeps_the_date_the_professor_wrote_it(db):
    professor.ingest("1", "v1", "install-aaaaaaaa", [{**BOARD, "day": "2026-10-02"}], local=True, embedder=emb, path=db)
    assert professor.list_for("v1", db)[0]["day"] == "2026-10-02"
