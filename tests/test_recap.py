"""지난 강의 돌아보기: 같은 강좌의 바로 앞 강의, 여러 학생이 물어본 주제만, 저장된 집계만 (모델 호출 없음)."""
import json

import numpy as np

from fastapi.testclient import TestClient

from server import corpus, insights, recap
from server.main import app


def _video(p, vid, course, week, title):
    corpus.save_chunks(vid, title, "speech", [{"start": 0, "end": 10, "text": "x"}], np.array([[1.0, 0.0]], dtype=np.float32), p)
    corpus.set_meta(vid, course=course, course_title="재무회계", week=week, title=title, overwrite=True, path=p)


def _store(p, vid, clusters):
    corpus.cache_put(insights.cache_key(vid, p), json.dumps({"clusters": clusters}, ensure_ascii=False), p)


def _c(label, size, q="질문"):
    return {"label": label, "size": size, "representative": q, "bins": {}}


def test_previous_lecture_is_the_one_before_in_week_and_title_order(tmp_path):
    p = tmp_path / "t.db"
    _video(p, "v2b", "c1", 2, "2주차(2)")
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2a", "c1", 2, "2주차(1)")
    _video(p, "other", "c2", 1, "다른 과목")
    assert corpus.previous_video("v2b", p)["video_id"] == "v2a"
    assert corpus.previous_video("v2a", p)["video_id"] == "v1"
    assert corpus.previous_video("v1", p) is None and corpus.previous_video("other", p) is None


def test_recap_shows_only_topics_many_students_asked_from_stored_results(tmp_path):
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    _store(p, "v1", [_c("리스 분류", 12, "리스 분류 기준이 뭔가요?"), _c("혼자 물은 것", 1), _c("내재이자율", 5), _c("잔존가치", 4), _c("사용권자산", 3)])
    out = recap.recap("v2", p)
    assert out["from"]["video_id"] == "v1"
    assert [i["label"] for i in out["items"]] == ["리스 분류", "내재이자율", "잔존가치"]          # 많이 물어본 순 3개, 한 명만 물은 주제는 없다
    assert out["items"][0] == {"label": "리스 분류", "q": "리스 분류 기준이 뭔가요?", "n": 12}


def test_recap_never_computes_when_nothing_is_stored(tmp_path, monkeypatch):
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    monkeypatch.setattr(insights, "_compute", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("학생 화면이 모델을 부르면 안 된다")))
    assert recap.recap("v2", p) == {"from": {"video_id": "v1", "week": 1, "title": "1주차(1)", "label": "1주차(1)"}, "supplements": [], "items": [], "own": []}


def test_recap_uses_the_latest_older_summary_when_the_version_moved(tmp_path):
    """교수자 화면 집계의 판(PROMPT_VERSION)이 올라가면 저장된 것과 키가 달라진다. 돌아보기는 옛 판이라도 그 영상의 가장 나중 집계를 쓴다."""
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    corpus.cache_put("insights:1:v1:q9.9f0.0", json.dumps({"clusters": [_c("예전 주제", 5)]}, ensure_ascii=False), p)
    corpus.cache_put("insights:2:v1:q10.10f0.0", json.dumps({"clusters": [_c("나중 주제", 5)]}, ensure_ascii=False), p)
    corpus.cache_put("insights:2:v10:q1.1f0.0", json.dumps({"clusters": [_c("다른 영상", 9)]}, ensure_ascii=False), p)        # 영상 번호가 앞부분만 같은 다른 영상
    assert [i["label"] for i in recap.recap("v2", p)["items"]] == ["나중 주제"]


def test_recap_route_for_unknown_video_is_empty():
    r = TestClient(app).get("/lecture/no_such_video_x/recap")
    assert r.status_code == 200 and r.json() == {"from": None, "supplements": [], "items": [], "own": []}


def test_a_row_with_no_content_or_questions_is_not_the_previous_lecture(tmp_path):
    """이름만 적힌 영상(강좌·주차는 누구나 적을 수 있다)이 끼어도 진짜 앞 강의를 찾는다."""
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    corpus.set_meta("zz", course="c1", course_title="재무회계", week=1, title="1주차(9)", path=p)
    assert corpus.previous_video("v2", p)["video_id"] == "v1"
    assert corpus.previous_video("zz", p)["video_id"] == "v1"                           # 그 영상 자신에게는 앞 강의가 그대로 있다
