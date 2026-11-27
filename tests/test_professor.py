"""교수님 답변 한 번으로 모두에게 (R19): 게시판에서 읽어 온 교수님 답이 같거나 비슷한 질문에 나간다."""
import time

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


def stored(video_id, path):
    """이 영상(또는 같은 강좌)에 저장된 교수님 답을 읽는다."""
    with corpus.connect(path) as con:
        rows = con.execute("SELECT id, question, answer, day, source FROM prof_answers WHERE video_id=? OR course=(SELECT course FROM videos WHERE id=?) ORDER BY id DESC", (video_id, video_id)).fetchall()
    return [{"id": r[0], "question": r[1], "answer": r[2], "day": r[3], "source": r[4]} for r in rows]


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


def test_masking_and_empty_answers(db):
    professor.add("v1", Q, "답 1 제 번호는 20201234 입니다", fake_embed([Q])[0], path=db)
    assert "20201234" not in stored("v1", db)[0]["answer"]
    with pytest.raises(ValueError):
        professor.add("v1", Q, "   ", fake_embed([Q])[0], path=db)


def test_there_is_no_way_to_write_or_delete_answers_through_the_api(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "e.db")
    main._hits.clear()
    c = TestClient(app)
    for method, path in (("post", "/answers"), ("get", "/answers"), ("post", "/answers/1/delete")):      # 답은 SNOWBOARD Q&A 게시판에서만 단다
        assert getattr(c, method)(path).status_code in (404, 405)


# ---- Q&A 게시판에서 가져온 교수님 답 ----
def emb(qs):
    return [fake_embed([q])[0] for q in qs]


BOARD = {"question": "9주차 퀴즈 9번 문제에서 거짓인 부분이 어디인지 알고 싶어요", "answer": "질문 감사드립니다. 마리화나는 중독과는 관계가 없습니다. 김주원 학생도 참고하세요."}


def test_board_answers_from_my_pc_are_live_at_once_names_masked_and_personal_ones_skipped(db):
    out = professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD, {"question": "8주차 출결이 결석으로 나와요 확인 부탁드려요", "answer": "담당자에게 문의하세요 그러면 인정하겠습니다"},
                                                            {"question": "짧", "answer": "짧은 답"}], local=True, embedder=emb, path=db)
    assert out == {"accepted": 1, "live": 1, "skipped": 2}
    got = stored("v1", db)[0]
    assert got["source"] == "board" and "김주원" not in got["answer"] and "학생도 참고하세요" in got["answer"]
    assert got["day"] == time.strftime("%Y-%m-%d")                                                                  # 날짜가 없으면 가져온 날
    r = ask_mod.ask("v2", 30.0, BOARD["question"], embedder=fake_embed, llm=no_llm, db_path=db)                    # 같은 강좌의 다른 영상에서 같은 질문
    assert r["route"] == "professor" and r["professor"]["source"] == "board"


def test_board_answers_over_the_tunnel_need_two_different_installs(db):
    one = professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD], local=False, embedder=emb, path=db)
    assert one == {"accepted": 1, "live": 0, "skipped": 0} and stored("v1", db) == []
    again = professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD], local=False, embedder=emb, path=db)           # 같은 설치가 또 알려도 한 명이다
    assert again["live"] == 0
    two = professor.ingest("1", "v1", "install-bbbbbbbb", [BOARD], local=False, embedder=emb, path=db)
    assert two["live"] == 1 and len(stored("v1", db)) == 1


def test_ingest_endpoint_validates_and_is_trusted_only_from_this_pc(tmp_path, monkeypatch):
    p = tmp_path / "q.db"
    monkeypatch.setattr(config, "DB_PATH", p)
    corpus.set_meta("v1", course="1", course_title="경제", week=1, title="v1", overwrite=True, path=p)
    corpus.set_meta("v2", course="2", course_title="다른", week=1, title="v2", overwrite=True, path=p)
    monkeypatch.setattr(main.gateway, "embed", lambda qs, model=None: fake_embed(qs))
    main._hits.clear()
    c = TestClient(app)
    body = {"video_id": "v1", "course": "1", "reporter": "install-aaaaaaaa", "items": [BOARD]}
    assert c.post("/qa/ingest", json=body).json() == {"accepted": 1, "live": 1, "skipped": 0}                    # 이 PC
    with corpus.connect(p) as con:
        assert "install-aaaaaaaa" not in con.execute("SELECT reporters FROM qa_items").fetchone()[0]              # 설치 번호는 그대로 남기지 않는다 (해시만)
    assert c.post("/qa/ingest", json={**body, "course": "2"}).status_code == 422                                  # 영상의 강좌와 다른 강좌에는 심을 수 없다
    assert c.post("/qa/ingest", json={**body, "video_id": "nope"}).status_code == 422
    tunnel = {"video_id": "v2", "course": "2", "items": [BOARD]}
    one = c.post("/qa/ingest", json={**tunnel, "reporter": "install-bbbbbbbb"}, headers={"CF-Connecting-IP": "1.2.3.4"})
    assert one.json()["live"] == 0                                                                              # 전달 표시가 붙은 요청은 이 PC가 아니다
    forged = c.post("/qa/ingest", json={**tunnel, "reporter": "install-cccccccc"}, headers={"CF-Connecting-IP": "1.2.3.4"})
    assert forged.json()["live"] == 0                                                                           # 같은 곳에서 설치 번호만 바꿔 보내도 한 곳이다
    other = c.post("/qa/ingest", json={**tunnel, "reporter": "install-dddddddd"}, headers={"CF-Connecting-IP": "5.6.7.8"})
    assert other.json()["live"] == 1                                                                            # 서로 다른 두 곳이 알리면 켜진다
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
    assert stored("v1", db)[0]["day"] == "2026-10-02"


def test_board_answer_keeps_the_link_to_the_post_and_a_later_report_fills_a_missing_one(db):
    url = "https://snowboard.sookmyung.ac.kr/mod/ubboard/view.php?id=1&bwid=77"
    professor.ingest("1", "v1", "install-aaaaaaaa", [BOARD], local=True, embedder=emb, path=db)             # 주소를 알기 전에 가져온 답
    hit = professor.lookup("v1", emb([BOARD["question"]])[0], db)
    assert hit["url"] is None
    professor.ingest("1", "v1", "install-aaaaaaaa", [{**BOARD, "url": url}], local=True, embedder=emb, path=db)       # 같은 답을 주소와 함께 다시 알리면 주소만 채운다
    hit = professor.lookup("v1", emb([BOARD["question"]])[0], db)
    assert hit["url"] == url and len(stored("v1", db)) == 1


def test_ingest_endpoint_accepts_the_board_post_address_the_extension_actually_sends(tmp_path, monkeypatch):
    """게시판 글 주소는 article.php?id=&bwid=이다(F106). view.php만 받던 검사가 확장이 보내는 묶음을 모두 422로 막아 11/22 이후 교수님 답변이 하나도 저장되지 않았다."""
    p = tmp_path / "q.db"
    monkeypatch.setattr(config, "DB_PATH", p)
    corpus.set_meta("v1", course="1", course_title="경제", week=1, title="v1", overwrite=True, path=p)
    monkeypatch.setattr(main.gateway, "embed", lambda qs, model=None: fake_embed(qs))
    main._hits.clear()
    c = TestClient(app)
    url = "https://snowboard.sookmyung.ac.kr/mod/ubboard/article.php?id=1&bwid=77"
    r = c.post("/qa/ingest", json={"video_id": "v1", "course": "1", "reporter": "install-aaaaaaaa", "items": [{**BOARD, "url": url}]})
    assert r.status_code == 200 and r.json()["accepted"] == 1
    with corpus.connect(p) as con:
        assert con.execute("SELECT url FROM prof_answers").fetchone()[0] == url
