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
    for vid, label, size in (("a1", "재귀", 3), ("a2", "재귀", 2)):                      # 저장된 주제 묶음이 있어야 분석에 학생 질문이 들어간다
        key = ins.cache_key(vid, db)
        old = json.loads(corpus.cache_get(key, db) or '{"clusters": []}')
        old["clusters"].append({"label": label, "size": size, "unanswered": 1, "representative": "베이스 케이스가 왜 필요한가요?", "examples": ["종료 조건은 어떻게 정하나요?"]})
        corpus.cache_put(key, json.dumps(old), db)

    def good(m, max_tokens):
        calls.append(1)
        return json.dumps({"summary": "학생들은 재귀의 종료 조건에서 가장 많이 막혔습니다.",
                           "topics": [{"topic": "재귀", "asked": "**베이스 케이스**가 왜 필요한지 물었습니다.",
                                       "suggestion": "**짧은 예시**로 수업 초반에 다시 짚어 보면 어떨까요?"}]}, ensure_ascii=False)
    out = semester.semester("1", llm=good, db_path=db)
    assert out["text_source"] == "model" and len(calls) == 1
    t = out["text"]["topics"][0]                                                       # 물은 것(사실) · 해석 · 제안을 나눠 받고 굵게 표시는 그대로 (11/28)
    assert t == {"topic": "재귀", "asked": "**베이스 케이스**가 왜 필요한지 물었습니다.", "suggestion": "**짧은 예시**로 수업 초반에 다시 짚어 보면 어떨까요?"}
    assert out["text"]["analysis"] == ["주제: 재귀 — 베이스 케이스가 왜 필요한지 물었습니다."] and "**" not in out["text"]["suggestions"][0]
    assert "findings" not in out                                                       # 숫자만 되풀이하는 문장은 없앴다
    bad = semester.semester("1", llm=lambda m, max_tokens: json.dumps({"summary": "질문 99건이 있었습니다.", "topics": [{"topic": "x", "asked": "y", "suggestion": "z"}]}, ensure_ascii=False), db_path=db)
    assert bad["text_source"] == "template" and "99" not in bad["text"]["summary"]
    assert any("베이스 케이스가 왜 필요한가요?" in t["asked"] for t in bad["text"]["topics"])        # 모델을 못 써도 학생이 실제로 한 질문을 보여 준다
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


def test_semester_gathers_weeks_and_repeat_topics(db):
    for vid, label, size in (("a1", "재귀", 3), ("a2", "재귀", 2)):
        key = ins.cache_key(vid, db)
        old = json.loads(corpus.cache_get(key, db) or '{"clusters": []}')
        old["clusters"].append({"label": label, "size": size})
        corpus.cache_put(key, json.dumps(old), db)
    agg = semester.aggregate("1", db)
    assert agg["weeks"] == [{"week": 2, "questions": 3, "unanswered": 1}, {"week": 3, "questions": 1, "unanswered": 0}]
    assert [t["label"] for t in agg["repeat_topics"]] == ["재귀"]


def test_need_signals_reach_the_prompt(db):
    """추가 설명 요청(A-2)을 모델에 넘긴다: 「어떤 설명을 더 원했는지」를 질문 글로 짐작하지 않게 (11/27)."""
    with corpus.connect(db) as con:
        ids = [r[0] for r in con.execute("SELECT id FROM questions WHERE video_id='a1' ORDER BY id")]
    corpus.add_signal("a1", "x", "easier", db)                                       # 없는 줄기는 무시된다
    with corpus.connect(db) as con:
        con.execute("UPDATE questions SET signals=? WHERE id=?", (json.dumps({"easier": 2}), ids[0]))
        con.execute("UPDATE questions SET signals=? WHERE id=?", (json.dumps({"example": 1}), ids[1]))
    key = ins.cache_key("a1", db)
    corpus.cache_put(key, json.dumps({"clusters": [{"label": "재귀", "size": 2, "ids": ids[:2], "representative": "재귀가 뭐예요"}]}), db)
    agg = semester.aggregate("1", db)
    t = agg["topic_details"][0]
    assert (t["need"], t["stuck"], t["asks"]) == (2, 1, {"easier": 1, "example": 1})
    assert "pages" not in agg
    view = semester._prompt_view(agg)
    assert view["학생들이 많이 물은 주제"][0]["추가 설명 요청"] == {"질문 수": 2, "반복 요청": 1, "종류": {"더 쉽게": 1, "예시로": 1}}
    assert "강의자료에서 질문이 몰린 쪽" not in view


def test_course_aggregate_is_reused_until_something_in_the_course_changes(db):
    """학기 집계는 강좌의 질문·묶음·보충 자료가 그대로면 다시 세지 않는다(매번 0.5초 넘게 걸렸다, 11/27). 질문이 하나 늘면 다시 센다."""
    a = semester.aggregate("1", db)
    assert semester.aggregate("1", db) is a                                            # 바뀐 것이 없으면 같은 결과를 그대로
    corpus.log_question("a2", 20.0, "퀵 정렬은요", "answered", 0.6, "2026-11-04", db)
    b = semester.aggregate("1", db)
    assert b is not a and b["questions"] == a["questions"] + 1
    corpus.log_question("b1", 20.0, "다른 강좌 질문 둘", "answered", 0.6, "2026-11-04", db)
    assert semester.aggregate("1", db) is b                                            # 다른 강좌의 질문은 이 강좌 집계를 바꾸지 않는다


def test_course_version_sees_changes_that_keep_counts_and_lengths(db):
    """개수와 글자 수가 그대로인 바뀜도 학기 집계를 다시 세게 한다 (11/27 점검): 「더 자세히」를 두 번째 누름, 강좌 홈의 운영 질문, 보충 자료의 주제 이름, 영상의 주차."""
    corpus.log_question("a1", 50.0, "기저 사례가 뭐예요", "answered", 0.6, "2026-11-04", db, thread="t1")
    with corpus.connect(db) as con:
        con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES ('a1', '재귀', '재귀 정리', '[]', '2026-11-04')")
    assert corpus.add_signal("a1", "t1", "detail", db)
    seen = [corpus.course_version("1", db)]
    corpus.add_signal("a1", "t1", "detail", db)                                       # {"detail": 1} → {"detail": 2}: 글자 수가 같다
    seen.append(corpus.course_version("1", db))
    corpus.log_question(corpus.COURSE_PREFIX + "1", 0.0, None, "answered", 0.0, "2026-11-04", db, origin="home")          # videos 표에 없는 자리(course-1)에 남는다
    seen.append(corpus.course_version("1", db))
    with corpus.connect(db) as con:
        con.execute("UPDATE supplements SET label='정렬' WHERE video_id='a1'")          # 같은 글자 수, 같은 번호
    seen.append(corpus.course_version("1", db))
    corpus.set_meta("a2", course="1", course_title="알고리즘", week=4, title="정렬", overwrite=True, path=db)
    seen.append(corpus.course_version("1", db))
    assert len(set(seen)) == 5


def test_only_near_identical_topic_names_are_summed_together():
    same = semester._same_topic                                                        # 제출 전 점검: 앞부분만 같은 다른 주제까지 합쳐졌다
    assert same("우선주배당조정", "우선주배당") and same("우선주배당", "우선주배당조정") and same("자본조정", "자본조정")
    assert not same("자기주식", "자기주식취득가정법") and not same("재무제표", "재무제표요소와측정") and not same("재귀", "재귀함수")
