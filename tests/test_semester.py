"""학기말 리포트 (R18): 강좌의 모든 영상을 합산한다 (모델은 요약 한 번, 저장된 묶음만 쓴다)."""
import json

import pytest

from conftest import fake_embed
from server import config, corpus, insights as ins, semester


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "s.db"
    for vid, title, week in (("a1", "재귀", 2), ("a2", "정렬", 3), ("b1", "다른 강좌 영상", 2)):
        ch = [{"kind": "speech", "start": 0.0, "end": 60.0, "text": f"{title} 설명"}]
        corpus.save_chunks(vid, title, "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="1" if vid != "b1" else "9", course_title="알고리즘", week=week, title=title, overwrite=True, path=p)
    corpus.log_question("a1", 30.0, "재귀가 뭐예요", "answered", 0.6, "2026-11-01", p)
    corpus.log_question("a1", 40.0, "종료 조건이 뭐예요", "answered", 0.6, "2026-11-01", p)
    corpus.log_question("a1", 700.0, "스택 오버플로", "insufficient", 0.2, "2026-11-02", p)
    corpus.log_question("a2", 10.0, "병합 정렬은요", "answered", 0.6, "2026-11-03", p)
    corpus.log_question("b1", 10.0, "다른 강좌 질문", "answered", 0.6, "2026-11-03", p)
    return p


def test_aggregate_sums_only_this_courses_videos_and_sorts_by_questions(db):
    agg = semester.aggregate("1", db)
    assert [v["video_id"] for v in agg["videos"]] == ["a1", "a2"]
    assert agg["questions"] == 4 and agg["answered"] == 3 and agg["rate"] == 75
    assert agg["videos"][0]["questions"] == 3 and agg["videos"][0]["top_start"] == 0 and agg["videos"][0]["rate"] == 67
    assert agg["topics"] == []                                                         # 저장된 묶음이 없으면 모델을 불러 만들지 않는다


def test_stored_topic_clusters_are_merged_across_videos(db):
    for vid, label, size in (("a1", "재귀", 3), ("a2", "재귀", 2), ("a2", "정렬", 1)):
        key = ins.cache_key(vid, db)
        old = json.loads(corpus.cache_get(key, db) or '{"clusters": []}')
        old["clusters"].append({"label": label, "size": size})
        corpus.cache_put(key, json.dumps(old), db)
    agg = semester.aggregate("1", db)
    assert agg["topics"][0] == {"label": "재귀", "size": 5, "videos": 2} and agg["topics"][1]["label"] == "정렬"


def test_text_uses_the_model_once_and_falls_back_when_numbers_do_not_match(db):
    calls = []

    def good(m, max_tokens):
        calls.append(1)
        return json.dumps({"summary": "질문 4건 중 3건이 강의 안에서 해결되었습니다.", "notes": ["「재귀」 영상에서 질문이 가장 많았습니다."]}, ensure_ascii=False)
    out = semester.semester("1", llm=good, db_path=db)
    assert out["text_source"] == "model" and "4건" in out["text"]["summary"] and len(calls) == 1
    bad = semester.semester("1", llm=lambda m, max_tokens: json.dumps({"summary": "질문 99건이 있었습니다.", "notes": []}, ensure_ascii=False), db_path=db)
    assert bad["text_source"] == "template" and "99" not in bad["text"]["summary"] and "4건" in bad["text"]["summary"]
    empty = semester.semester("7", llm=good, db_path=db)
    assert empty["videos"] == [] and empty["text_source"] == "none"


def test_endpoint_needs_the_instructor_code_and_validates_the_course(monkeypatch):
    from fastapi.testclient import TestClient
    from server.main import app
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", False)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "k")
    monkeypatch.setattr(config, "DEV", False)
    c = TestClient(app)
    assert c.get("/semester", params={"course": "1"}).status_code == 401
    assert c.get("/semester", params={"course": "bad course!"}, headers={"X-Snowmate-Key": "k"}).status_code == 422


def test_semester_gathers_weeks_helpfulness_rewatch_and_code_written_findings(db):
    for _ in range(4):
        corpus.add_feedback("a1", "up", "2026-11-02", db)
    corpus.add_feedback("a1", "down", "2026-11-02", db)
    corpus.add_watch("a1", [{"t": 90, "kind": "rewind", "n": 7}, {"t": 600, "kind": "pause", "n": 2}], db)
    for vid, label, size in (("a1", "재귀", 3), ("a2", "재귀", 2)):
        key = ins.cache_key(vid, db)
        old = json.loads(corpus.cache_get(key, db) or '{"clusters": []}')
        old["clusters"].append({"label": label, "size": size})
        corpus.cache_put(key, json.dumps(old), db)
    agg = semester.aggregate("1", db)
    assert agg["weeks"] == [{"week": 2, "questions": 3, "unanswered": 1}, {"week": 3, "questions": 1, "unanswered": 0}]
    assert agg["helpful"] == {"up": 4, "down": 1, "total": 5, "rate": 80}
    assert agg["rewatch"][0]["count"] == 7 and agg["rewatch"][0]["title"] == "재귀"
    assert [t["label"] for t in agg["repeat_topics"]] == ["재귀"]
    f = semester.findings(agg)
    assert any("재귀" in x and "2개 영상" in x for x in f) and any("1:30" in x and "7회" in x for x in f)
    assert not any("답을 찾지 못한" in x for x in f)                                    # 못 찾은 질문이 1건뿐이면 말하지 않는다


def test_helpful_rate_needs_enough_votes(db):
    corpus.add_feedback("a1", "up", "2026-11-02", db)
    assert semester.aggregate("1", db)["helpful"]["rate"] is None
