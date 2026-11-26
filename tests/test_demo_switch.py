"""시연 모드(툴바 팝업의 스위치): 끄면 교수자 화면·학생 돌아보기·학기말 리포트가 실제 기록만 본다. 두 화면의 집계는 따로 저장된다."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, corpus, insights, recap, semester, supplement


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "d.db"
    for vid, week in (("v1", 1), ("v2", 2)):
        ch = [{"kind": "speech", "start": 0.0, "end": 60.0, "text": f"{week}주 설명"}]
        corpus.save_chunks(vid, f"{week}주차", "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="c1", course_title="재무회계", week=week, title=f"{week}주차", overwrite=True, path=p)
    corpus.log_question("v1", 10.0, "리스부채는 어떻게 재나요", "answered", 0.6, "2026-11-01", p)
    corpus.seed_questions("v1", [{"t": 20.0, "text": "가상 질문 하나", "outcome": "answered", "day": "2026-11-01"},
                                 {"t": 30.0, "text": "가상 질문 둘", "outcome": "insufficient", "day": "2026-11-01"}], p)
    corpus.seed_questions("v2", [{"t": 5.0, "text": "가상 질문 셋", "outcome": "answered", "day": "2026-11-02"}], p)
    with corpus.connect(p) as con:
        con.execute("INSERT INTO questions(video_id, t, text, outcome, day, origin, synthetic) VALUES ('course-c1', 0, NULL, 'answered', '2026-11-02', 'home', 1)")
        con.execute("INSERT INTO questions(video_id, t, text, outcome, day, origin) VALUES ('course-c1', 0, NULL, 'answered', '2026-11-02', 'home')")
        con.execute("INSERT INTO forwards(video_id, t, text, day, synthetic) VALUES ('v1', 30, '가상 전달', '2026-11-02', 1)")
        con.execute("INSERT INTO forwards(video_id, t, text, day) VALUES ('v1', 10, '실제 전달', '2026-11-02')")
        sid = con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES ('v1', '리스', '리스 정리', '{}', '2026-11-02')").lastrowid
        for i in range(3):
            con.execute("INSERT INTO supplement_views(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, f"fake{i}", "2026-11-02"))
        con.execute("INSERT INTO supplement_saves(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, "fake0", "2026-11-02"))
    supplement.view(sid, "real-install", p)
    fake_q = corpus.load_questions("v2", p)
    with corpus.connect(p) as con:
        qid = con.execute("SELECT id FROM questions WHERE video_id='v2' AND synthetic=1").fetchone()[0]
        con.execute("INSERT INTO supplement_questions(question_id, sid, score) VALUES (?,?,?)", (qid, sid, 0.7))
    assert fake_q
    return p, sid


def test_default_follows_server_mode_and_the_switch_is_stored(db, monkeypatch):
    p, _ = db
    assert corpus.show_demo(p) is True
    monkeypatch.setattr(config, "SHOW_DEMO_DEFAULT", False)
    assert corpus.show_demo(p) is False                                     # 정하지 않았으면 서버 모드(운영이면 끔)
    corpus.set_show_demo(True, p)
    assert corpus.show_demo(p) is True                                      # 교수자가 정한 값이 남는다


def test_off_shows_only_real_records_everywhere(db):
    p, sid = db
    corpus.set_show_demo(False, p)
    assert [q["text"] for q in corpus.load_questions("v1", p)] == ["리스부채는 어떻게 재나요"]
    assert corpus.load_questions("v2", p) == []
    assert [f["text"] for f in corpus.list_forwards("v1", p)] == ["실제 전달"]
    assert corpus.count_admin_questions("c1", p) == 1
    assert {v["video_id"]: v["questions"] for v in corpus.list_videos("c1", p)} == {"v1": 1, "v2": 0}
    light = insights.light("v1", p)
    assert light["total"] == 1 and light["forwarded"] == 1 and light["synthetic"] is False
    assert supplement.views(sid, p) == 1 and supplement.saves(sid, p) == 0 and supplement.related_count(sid, p) == 0 and supplement.related(sid, p) == []
    agg = semester.aggregate("c1", p)
    assert agg["questions"] == 1 and agg["synthetic"] is False and agg["admin_questions"] == 1
    assert agg["supplements"][0]["views"] == 1


def test_on_counts_virtual_records_too(db):
    p, sid = db
    assert len(corpus.load_questions("v1", p)) == 3 and corpus.count_admin_questions("c1", p) == 2 and len(corpus.list_forwards("v1", p)) == 2
    assert supplement.views(sid, p) == 4 and supplement.saves(sid, p) == 1 and supplement.related_count(sid, p) == 1
    assert insights.light("v1", p)["synthetic"] is True


def test_each_view_keeps_its_own_topic_cache_and_off_never_reads_virtual_topics(db):
    p, _ = db
    on_key = insights.cache_key("v1", p)
    corpus.cache_put(on_key, json.dumps({"clusters": [{"label": "가상 주제", "size": 5, "representative": "가상 질문 하나"}]}, ensure_ascii=False), p)
    assert insights.cached("v1", p)["clusters"][0]["label"] == "가상 주제"
    corpus.set_show_demo(False, p)
    off_key = insights.cache_key("v1", p)
    assert off_key != on_key and ":v1:rq" in off_key
    assert insights.cached("v1", p) is None and insights.cached("v1", p, stale_ok=True) is None          # 끈 화면은 가상 질문으로 만든 주제를 옛 집계로도 쓰지 않는다
    assert recap.recap("v2", p)["items"] == []                                                          # 학생 돌아보기도
    corpus.cache_put(off_key, json.dumps({"clusters": [{"label": "실제 주제", "size": 3, "representative": "리스부채는 어떻게 재나요"}]}, ensure_ascii=False), p)
    assert recap.recap("v2", p)["items"][0]["label"] == "실제 주제"
    corpus.set_show_demo(True, p)
    assert insights.cache_key("v1", p) == on_key and insights.cached("v1", p)["clusters"][0]["label"] == "가상 주제"      # 다시 켜도 다시 계산하지 않는다


def test_seed_force_overrides_the_switch(db, monkeypatch):
    p, _ = db
    corpus.set_show_demo(False, p)
    monkeypatch.setattr(corpus, "FORCE_DEMO", True)
    assert len(corpus.load_questions("v1", p)) == 3


def test_anyone_reads_the_mode_but_only_the_instructor_changes_it(monkeypatch, tmp_path):
    from server.main import app
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", False)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "k")
    monkeypatch.setattr(config, "DEV", False)
    c = TestClient(app)
    assert c.get("/demo").json() == {"on": True}                           # 학생의 「내 학습 기록」도 본다 (예시 항목을 뺄지)
    assert c.post("/demo", json={"on": False}).status_code == 401
    h = {"X-Snowmate-Key": "k"}
    assert c.post("/demo", json={"on": False}, headers=h).json() == {"on": False}
    assert c.get("/demo").json() == {"on": False}
    assert c.post("/demo", json={"on": "maybe"}, headers=h).status_code == 422


def test_virtual_supplements_and_reviews_hide_when_off(db):
    from server import review
    p, _ = db
    with corpus.connect(p) as con:
        fake = con.execute("INSERT INTO supplements(video_id, label, title, body, created, synthetic) VALUES ('v2', '가상', '가상 정리', '{}', '2026-11-02', 1)").lastrowid
        con.execute("INSERT INTO supplement_chunks(sid, part, video_id, text, embedding) VALUES (?, 0, 'v2', '가상 보충 항목', ?)", (fake, fake_embed(["가상 보충 항목"])[0].tobytes()))
        con.execute("INSERT INTO reviews(video_id, t, question, answer, sources, verdicts, status, reason, day, synthetic) VALUES ('v1', 1, '가상 확인', '답', '[]', '[]', 'needs_check', 'sample', '2026-11-02', 1)")
        con.execute("INSERT INTO reviews(video_id, t, question, answer, sources, verdicts, status, reason, day) VALUES ('v1', 2, '실제 확인', '답', '[]', '[]', 'needs_check', 'weak', '2026-11-02')")
    assert [s["title"] for s in supplement.items("v2", p)] == ["가상 정리"] and review.pending("v1", p)["count"] == 2
    assert corpus.load_supplements("c1", p) is not None
    corpus.set_show_demo(False, p)
    assert supplement.items("v2", p) == [] and [s["title"] for s in supplement.for_course("c1", p)] == ["리스 정리"]
    assert [s["title"] for s in supplement.course_summary("c1", p)] == ["리스 정리"]
    assert [i["question"] for i in review.pending("v1", p)["items"]] == ["실제 확인"]
    assert corpus.load_supplements("c1", p) is None                      # 끈 화면에서는 가상 보충 자료가 답의 근거로도 쓰이지 않는다


def test_real_questions_are_recorded_while_demo_mode_is_on(db, monkeypatch):
    """시연 모드가 켜져 있고 가상 데이터가 있어도 실제 질문은 쌓인다 (synthetic=0, 끈 화면에도 보인다). 피드백 3차 7-11."""
    from server import ask as ask_mod
    p, _ = db
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    assert corpus.show_demo(p) is True
    ask_mod.ask("v1", 15.0, "1주 설명 은 무엇 인가요", embedder=fake_embed, llm=lambda m: "설명이에요 [S1].", db_path=p)
    with corpus.connect(p) as con:
        assert con.execute("SELECT synthetic FROM questions WHERE text LIKE '%1주 설명%'").fetchone() == (0,)
    on = {q["text"] for q in corpus.load_questions("v1", p)}
    corpus.set_show_demo(False, p)
    off = {q["text"] for q in corpus.load_questions("v1", p)}
    assert "1주 설명 은 무엇 인가요" in on and "1주 설명 은 무엇 인가요" in off
