"""교수자 화면이 모델을 기다리지 않게 미리 만들어 두기 (12/01, F158).
합격 기준: ① 미리 계산이 묶음뿐 아니라 화면에 바로 보이는 「이번 주 리포트」와 제안도 만든다(질문이 없는 강의는 건너뛴다, 실패는 조용히)
② 강좌의 리포트 화면을 열면 그 강좌의 질문 있는 강의를 차례로 채우고 학기 전체까지 만든다 ③ 같은 강좌는 정해진 시간에 한 번만
④ 시험·평가처럼 미리 계산을 끈 곳(SNOWMATE_NO_WARM)에서는 하지 않는다 ⑤ 강의 목록 주소가 그 강좌의 채우기를 시작한다."""
from fastapi.testclient import TestClient

from server import config, corpus, learn, main, report, review, semester, supplement


def test_warm_also_makes_the_weekly_report_and_suggestions(monkeypatch):
    calls = []
    monkeypatch.setattr(report.ins, "insights", lambda v, **k: {"total": 3 if v == "asked" else 0})
    monkeypatch.setattr(report, "report", lambda v, **k: calls.append(("report", v)))
    monkeypatch.setattr(report, "suggestions", lambda v, **k: calls.append(("suggestions", v)))
    monkeypatch.setattr(review, "pending", lambda v, **k: calls.append(("확인 필요", v)))
    monkeypatch.setattr(supplement, "result_for", lambda v, **k: calls.append(("분석 보기", v)))
    report.warm("asked")
    report.warm("quiet")                                            # 질문이 없는 강의: 쓸 리포트가 없다
    assert calls == [("report", "asked"), ("suggestions", "asked"), ("확인 필요", "asked"), ("분석 보기", "asked")]          # ① 화면이 처음 열 때 모델을 기다리던 것 넷
    monkeypatch.setattr(report, "report", lambda v, **k: (_ for _ in ()).throw(RuntimeError("게이트웨이")))
    calls.clear()
    report.warm("asked")                                            # 하나가 실패해도 조용히 넘어가고 나머지는 만든다
    assert [c[0] for c in calls] == ["suggestions", "확인 필요", "분석 보기"]
    monkeypatch.setattr(corpus, "get_meta", lambda v, *a: {"course": "c1"})
    monkeypatch.setattr(semester, "semester", lambda course, **k: calls.append(("학기 전체", course)))
    calls.clear()
    report.warm("asked")                                            # 묶음이 바뀐 강의의 강좌는 학기 전체도 다시 만들어 둔다
    assert calls[-1] == ("학기 전체", "c1")
    calls.clear()
    report.warm("asked", semester_too=False)                        # 강좌를 훑을 때는 강의마다 하지 않는다 (끝에 한 번)
    assert ("학기 전체", "c1") not in calls


def test_opening_a_course_fills_its_lectures_then_the_semester_once(monkeypatch):
    seen = []
    monkeypatch.delenv("SNOWMATE_NO_WARM", raising=False)
    monkeypatch.setattr(semester.corpus, "list_videos", lambda course, *a: [{"video_id": "a", "questions": 2}, {"video_id": "b", "questions": 0}, {"video_id": "c", "questions": 5}])
    monkeypatch.setattr(semester.report, "warm", lambda v, semester_too=True: seen.append(v) if not semester_too else seen.append("학기 전체를 강의마다 부름"))
    monkeypatch.setattr(semester, "semester", lambda course, **k: seen.append("semester:" + course))
    semester._course_warmed.clear()
    assert semester.warm_course("c1", wait=True) is True
    assert seen == ["a", "c", "semester:c1"]                          # ② 질문 있는 강의만, 그다음 학기 전체
    assert semester.warm_course("c1", wait=True) is False and len(seen) == 3          # ③
    assert semester.warm_course("c2", wait=True) is True              # 다른 강좌는 따로
    monkeypatch.setenv("SNOWMATE_NO_WARM", "1")
    semester._course_warmed.clear()
    assert semester.warm_course("c1", wait=True) is False and semester.warm_course("", wait=True) is False          # ④


def test_the_lecture_list_route_starts_filling_that_course(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    monkeypatch.setattr(main.semester_mod, "warm_course", lambda course, **k: started.append(course))
    c = TestClient(main.app)
    assert c.get("/videos?course=88240").status_code == 200 and started == ["88240"]          # ⑤
    assert c.get("/videos").status_code == 200 and started == ["88240"]                        # 강좌를 모르면 하지 않는다


def test_lecture_names_come_from_stored_chapters_without_loading_the_lecture(tmp_path, monkeypatch):
    """강의 목록의 이름은 저장된 챕터 이름만 읽는다: 강의마다 대본과 벡터를 불러오지 않는다(목록이 화면의 첫 응답이다)."""
    import json

    import numpy as np
    p = tmp_path / "t.db"
    corpus.save_chunks("v1", "7주차(1)", "speech", [{"start": 0, "end": 10, "text": "x"}], np.array([[1.0, 0.0]], dtype=np.float32), p)
    assert learn.chapter_titles("v1", p) == [] and learn.chapter_titles("없는 강의", p) == []
    key = f"learn:chapters:{learn.LEARN_VERSION}:v1:{corpus.chunk_version('v1', p, kind='speech')}"
    corpus.cache_put(key, json.dumps({"chapters": [{"t": 0, "title": "주식기준보상"}, {"t": 60, "title": ""}]}, ensure_ascii=False), p)
    monkeypatch.setattr(corpus, "load_video", lambda *a, **k: (_ for _ in ()).throw(AssertionError("강의를 불러오면 안 된다")))
    assert learn.chapter_titles("v1", p) == ["주식기준보상"]
    assert semester.lecture_name("v1", "7주차(1)", p, week_no=7).startswith("7주차(1)") and "주식기준보상" in semester.lecture_name("v1", "7주차(1)", p, week_no=7)


def test_an_answer_that_leads_to_the_qna_board_polishes_the_question_ahead(monkeypatch):
    """Q&A로 이어지는 답을 주면 글쓰기 화면에 채울 질문 문장을 미리 다듬어 둔다: 단추를 누른 뒤에 모델을 기다리지 않는다. 미리 계산을 끈 곳에서는 하지 않는다."""
    from server import ask, qna
    asked = []
    monkeypatch.setattr(qna, "prefetch", lambda q: asked.append(q))
    out = ask._refusal("시장금리가 크게 바뀌면요?", 30.0)                       # 강의에 없는 질문: Q&A 초안이 붙는다
    assert out["draft"] and asked == ["시장금리가 크게 바뀌면요?"]
    assert ask._refusal("오늘 점심 뭐예요?", 30.0, {"route": "unrelated", "answer": "안내"})["draft"] is None and len(asked) == 1          # Q&A로 가지 않는 답은 다듬지 않는다
    started = []
    monkeypatch.undo()
    monkeypatch.setenv("SNOWMATE_NO_WARM", "1")
    monkeypatch.setattr(qna.threading, "Thread", lambda **k: started.append(k))
    qna.prefetch("질문")
    assert started == []
