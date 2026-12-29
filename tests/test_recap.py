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
    assert r.status_code == 200 and {k: v for k, v in r.json().items() if k != "demo"} == {"from": None, "supplements": [], "items": [], "own": []}


def test_a_row_with_no_content_or_questions_is_not_the_previous_lecture(tmp_path):
    """이름만 적힌 영상(강좌·주차는 누구나 적을 수 있다)이 끼어도 진짜 앞 강의를 찾는다."""
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    corpus.set_meta("zz", course="c1", course_title="재무회계", week=1, title="1주차(9)", path=p)
    assert corpus.previous_video("v2", p)["video_id"] == "v1"
    assert corpus.previous_video("zz", p)["video_id"] == "v1"                           # 그 영상 자신에게는 앞 강의가 그대로 있다


def _sup(p, vid, points, topics, monkeypatch, tmp_path):
    from conftest import fake_embed
    from server import slides, supplement
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    return supplement.save(vid, "주제", "보충 자료", points, p, embedder=fake_embed, topics=topics)


def test_recap_puts_supplement_points_under_the_question_they_answer(tmp_path, monkeypatch):
    """보충 자료는 많이 나온 질문에 맞춰 엮은 것이다: 복습의 질문 아래에 그 질문에 답하는 항목이 붙는다(많아야 둘, 보이는 그 질문에 답한 항목이 앞)."""
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    a = {**_c("리스 분류", 12, "리스 분류 기준이 뭔가요?"), "examples": ["리스 분류 기준이 뭔가요?", "금융리스는 언제인가요?"], "ids": [1, 2, 3]}
    b = {**_c("내재이자율", 5, "내재이자율이 뭐예요?"), "examples": ["내재이자율이 뭐예요?"], "ids": [4, 5]}
    _store(p, "v1", [b, a])
    sid = _sup(p, "v1", [{"text": "금융리스는 위험과 보상의 대부분을 이전한다.", "sources": ["3쪽"], "q": ["금융리스는 언제인가요?"]},
                         {"text": "분류는 약정일에 한다.", "sources": ["0:10"], "q": ["리스 분류 기준이 뭔가요?"]},
                         {"text": "변경이 있으면 다시 판단한다.", "sources": ["3쪽"], "q": ["리스 분류 기준이 뭔가요?"]},
                         {"text": "교수자가 직접 더한 항목", "sources": []}], [], monkeypatch, tmp_path)
    out = recap.recap("v2", p)
    first, second = out["items"]
    assert first["label"] == "리스 분류" and first["sup"] == {"slide_id": f"sup-v1-{sid}", "points": ["분류는 약정일에 한다.", "변경이 있으면 다시 판단한다."]}
    assert second["label"] == "내재이자율" and "sup" not in second          # 답한 항목이 없는 질문은 지금과 같다


def test_recap_links_older_supplements_by_their_saved_topics(tmp_path, monkeypatch):
    """q 칸이 생기기 전에 올린 자료: 소제목 묶음의 순서로 저장된 주제(질문 번호)를 지금 묶음에서 찾아 잇는다. 이름이 바뀐 묶음도 질문으로 찾는다."""
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    _store(p, "v1", [{**_c("리스료 산정", 9, "P는 어떻게 구하나요?"), "ids": [1, 2, 3, 4]}, {**_c("잔존가치 보증", 6, "반환하면 어떻게 되나요?"), "ids": [7, 8, 9]},
                     {**_c("다루지 않은 주제", 4, "이건 뭔가요?"), "ids": [20, 21]}])
    _sup(p, "v1", [{"text": "고정 리스료의 산정", "sources": [], "head": True}, {"text": "연금의 평가계수를 적용한다.", "sources": ["58:17"]},
                   {"text": "반환 시 잔존가치", "sources": [], "head": True}, {"text": "보증에 따라 지급할 금액을 포함한다.", "sources": ["65:46"]}],
         [{"ids": [1, 2, 3], "qs": []}, {"ids": [8, 9], "qs": []}], monkeypatch, tmp_path)
    got = {i["label"]: (i.get("sup") or {}).get("points") for i in recap.recap("v2", p)["items"]}
    assert got == {"리스료 산정": ["연금의 평가계수를 적용한다."], "잔존가치 보증": ["보증에 따라 지급할 금액을 포함한다."], "다루지 않은 주제": None}


def test_recap_does_not_guess_when_the_topic_order_is_unknown(tmp_path, monkeypatch):
    """소제목 줄 수와 저장된 주제 수가 다르면(항목이 없어 빠진 주제) 순서로 짝짓지 않는다: 틀리게 잇느니 비워 둔다."""
    p = tmp_path / "t.db"
    _video(p, "v1", "c1", 1, "1주차(1)")
    _video(p, "v2", "c1", 2, "2주차(1)")
    _store(p, "v1", [{**_c("리스료 산정", 9), "ids": [1, 2, 3]}, {**_c("잔존가치 보증", 6), "ids": [7, 8, 9]}])
    _sup(p, "v1", [{"text": "소제목 하나", "sources": [], "head": True}, {"text": "항목", "sources": ["1쪽"]}], [{"ids": [1, 2, 3], "qs": []}, {"ids": [8, 9], "qs": []}], monkeypatch, tmp_path)
    assert all("sup" not in i for i in recap.recap("v2", p)["items"])
