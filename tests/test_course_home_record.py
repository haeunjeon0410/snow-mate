"""강좌 홈 질문의 기록 (ADR-0046 「홈 질문을 교수자 리포트에」, 하은 님 11/25).
합격 기준: ① 수업 내용 질문은 답의 근거가 나온 강의에 「강좌 홈에서 온 질문」으로 붙어 그 강의의 질문 수·주제에 든다 ② 시간 그래프에는 들지 않는다(영상 시점이 없다)
③ 강의 자료에 없는 내용 질문은 가장 닮은 강의에 「강의 밖」으로 붙는다 ④ 운영 질문(시험·평가·과제)은 글 없이 개수만 남고 어느 강의에도 붙지 않는다
⑤ 무관한 질문은 남기지 않는다 ⑥ 강의계획서·공지가 아닌 강좌 PDF(pdf-…)에서 답했으면 같은 주차의 강의에 붙는다 ⑦ 영상 질문은 그대로다."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, coursedocs, insights, semester

HOME = "course-c1"


def _seg(text, n=3):
    return [{"start": 600 + i * 10.0, "end": 600 + i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(n)]


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "t.db"
    for vid, title, week, text in [
        ("w3", "3-dynamic_programming", 3, "동적 계획법 은 작은 문제 의 답 을 표 에 저장 해 다시 쓴다"),
        ("w5", "5-graph", 5, "너비 우선 탐색 은 큐 로 가까운 정점 부터 방문 한다"),
    ]:
        ch = corpus.chunk_segments(_seg(text))
        corpus.save_chunks(vid, title, "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="c1", course_title="알고리즘", week=week, path=p)
    pdf = [{"kind": "slide", "page": 1, "text": "다익스트라 알고리즘 은 가중치 가 있는 그래프 의 최단 경로 를 구한다"}]
    corpus.save_chunks("pdf-c1-9", "5-graph-shortest", "slide", pdf, fake_embed([pdf[0]["text"]]), p)
    corpus.set_meta("pdf-c1-9", course="c1", course_title="알고리즘", week=5, path=p)
    return p


def judge(word):
    return lambda messages: word


def rows(db, video_id):
    with corpus.connect(db) as con:
        return con.execute("SELECT t, text, outcome, origin FROM questions WHERE video_id=?", (video_id,)).fetchall()


def ask(db, q, llm, kind):
    return ask_mod.ask(HOME, 0.0, q, embedder=fake_embed, llm=llm, judge=judge(kind), db_path=db)


def cite(word):
    """질문에 맞는 근거 번호를 찾아 인용하는 가짜 답 모델."""
    def llm(messages):
        n = next(l.split("]")[0][2:] for l in messages[1]["content"].splitlines() if l.startswith("[S") and word in l)
        return f"그 내용이에요 [S{n}]."
    return llm


def test_content_question_is_attached_to_the_lecture_its_evidence_came_from(db):
    ask(db, "너비 우선 탐색 큐 방문", cite("너비 우선"), "내용")
    got = rows(db, "w5")
    assert len(got) == 1 and got[0][1] == "너비 우선 탐색 큐 방문" and got[0][2] == "answered" and got[0][3] == "home"
    assert rows(db, HOME) == [] and rows(db, "w3") == []
    assert corpus.load_questions("w5", db)[0]["origin"] == "home"


def test_home_questions_count_in_topics_but_not_in_the_time_chart(db):
    ask(db, "너비 우선 탐색 큐 방문", cite("너비 우선"), "내용")
    corpus.log_question("w5", 615.0, "큐 는 왜 써요", "answered", 0.6, "2026-11-25", db)       # 영상에서 한 질문 하나
    light = insights.light("w5", db)
    assert light["total"] == 2 and light["home"] == 1
    assert sum(b["count"] for b in light["heatmap"]) == 1                                    # 시간 그래프에는 영상 질문만
    full = insights.insights("w5", embedder=fake_embed, llm=lambda m, max_tokens: '[{"label": "너비 우선 탐색", "kind": "content", "members": [1, 2]}]', db_path=db, thr=None)
    assert sum(c["size"] for c in full["clusters"]) == 2                                      # 주제에는 둘 다


def test_topic_made_only_of_home_questions_has_no_time(db):
    ask(db, "너비 우선 탐색 큐 방문", cite("너비 우선"), "내용")
    full = insights.insights("w5", embedder=fake_embed, llm=lambda m, max_tokens: '[{"label": "너비 우선 탐색", "kind": "content", "members": [1]}]', db_path=db)
    c = full["clusters"][0]
    assert c["t_median"] is None and c["bins"] == {} and c["home"] == 1


def test_content_question_outside_the_material_goes_to_the_closest_lecture_as_off_lecture(db):
    ask(db, "너비 우선 탐색 의 시간 복잡도 증명", lambda m: "강의에서 확인되지 않았어요" if "[근거]" in m[1]["content"] else "너비 우선 탐색은 정점과 간선을 한 번씩 보므로 그만큼 시간이 걸린다고 설명할 수 있어요. 큐에 넣고 빼는 일이 정점마다 한 번이에요.", "내용")
    got = rows(db, "w5")
    assert len(got) == 1 and got[0][2] == "insufficient" and got[0][3] == "home"


def test_logistics_questions_are_counted_without_text_and_attached_to_no_lecture(db):
    ask(db, "기말 프로젝트 팀 인원", lambda m: (_ for _ in ()).throw(AssertionError("근거가 없으면 답 모델을 부르지 않는다")), "운영")
    coursedocs.ingest_notices("c1", "installAAAA", [{"key": "1", "title": "중간고사 공지", "day": "2026-10-14", "url": None, "text": "중간고사 일시 는 10월 24일 장소 는 101호"}],
                              trusted=True, embedder=fake_embed, path=db)
    ask(db, "중간고사 일시 장소", cite("중간고사"), "운영")                                      # 공지로 답한 운영 질문도
    got = rows(db, HOME)
    assert len(got) == 2 and all(r[1] is None for r in got)                                  # 글은 남기지 않는다
    assert rows(db, "w3") == [] and rows(db, "w5") == []
    assert semester.aggregate("c1", db)["admin_questions"] == 2


def test_operational_question_answered_from_a_lecture_slide_still_stays_out(db):
    """「성적 평가 비율」은 실제로 1주차 강의 소개 슬라이드로 답했다(F108): 근거가 아니라 질문으로 가른다."""
    ask(db, "너비 우선 탐색 큐 방문", cite("너비 우선"), "운영")
    assert rows(db, "w5") == [] and len(rows(db, HOME)) == 1


def test_unrelated_question_is_not_recorded(db):
    ask(db, "장학금 신청", lambda m: "x", "무관")
    with corpus.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0


def test_answer_from_a_course_pdf_is_attached_to_that_weeks_lecture(db):
    ask(db, "다익스트라 최단 경로 가중치", cite("다익스트라"), "내용")
    assert len(rows(db, "w5")) == 1 and rows(db, "pdf-c1-9") == []


def test_answer_from_a_course_pdf_without_a_lecture_that_week_is_not_pinned_to_another_lecture(db):
    pdf = [{"kind": "slide", "page": 1, "text": "해시 테이블 은 키 를 해시 함수 로 칸 에 나눈다"}]
    corpus.save_chunks("pdf-c1-7", "7-hash", "slide", pdf, fake_embed([pdf[0]["text"]]), db)
    corpus.set_meta("pdf-c1-7", course="c1", course_title="알고리즘", week=7, path=db)
    ask(db, "해시 테이블 해시 함수 칸", cite("해시 테이블"), "내용")
    assert rows(db, "w3") == [] and rows(db, "w5") == []
    got = rows(db, HOME)
    assert len(got) == 1 and got[0][1] == "해시 테이블 해시 함수 칸"                          # 강좌 자리에 글과 함께 (운영 개수에는 들지 않는다)
    assert semester.aggregate("c1", db)["admin_questions"] == 0


def test_video_questions_are_unchanged(db):
    ask_mod.ask("w3", 605.0, "동적 계획법 표 저장", embedder=fake_embed, llm=cite("동적"), db_path=db)
    got = rows(db, "w3")
    assert got == [(605.0, "동적 계획법 표 저장", "answered", "video")]


def test_home_question_goes_to_the_best_matching_cited_lecture_and_survives_a_judge_failure(db):
    """인용 순서는 주차 순이라 앞 주차 강의에 붙던 것, 갈래 판정이 실패하면 강의 자료를 인용한 질문이 글 없이 남던 것 (11/26 검토)."""
    def broken(messages):
        raise RuntimeError("down")
    result = {"insufficient": False, "answer": "답 [S1][S2]", "sources": [
        {"kind": "speech", "video_id": "w3", "start": 600.0, "score": 0.41},
        {"kind": "speech", "video_id": "w5", "start": 610.0, "score": 0.83}]}
    ask_mod._record_home(HOME, "너비 우선 탐색 순서가 헷갈려요", result, 0.83, lambda t: t, db, fake_embed, broken)
    assert rows(db, "w3") == [] and [r[1] for r in rows(db, "w5")] == ["너비 우선 탐색 순서가 헷갈려요"]


def test_slow_kind_judge_does_not_hold_the_home_record(db, monkeypatch):
    """기록은 갈래 판정을 상한(KIND_WAIT_SEC)까지만 기다린다: 게이트웨이가 느린 날 강좌 홈 질문이 강의 질문 수에 늦게(판정 호출 한도인 90초까지) 들던 것 (11/28 E2E 조사)."""
    import threading
    import time
    from server import config, gateway, route
    release = threading.Event()
    calls = []

    def slow_chat(messages, **kw):
        calls.append(1)
        release.wait(5)                                    # 느린 판정: 기록이 이것을 기다리면 5초
        return "내용"
    monkeypatch.setattr(gateway, "chat", slow_chat)
    monkeypatch.setattr(config, "KIND_WAIT_SEC", 0.3)
    route._kind_cache.clear()
    try:
        result = {"insufficient": False, "answer": "그 내용이에요 [S1].", "sources": [{"kind": "speech", "video_id": "w5", "start": 610.0, "score": 0.8}]}
        t0 = time.perf_counter()
        ask_mod._record_home(HOME, "너비 우선 탐색 큐 방문 순서", result, 0.8, lambda t: t, db, fake_embed, None)
        took = time.perf_counter() - t0
        assert took < 2.0 and calls                       # 판정은 불렀지만 기다리지 않았다
        got = rows(db, "w5")
        assert len(got) == 1 and got[0][1] == "너비 우선 탐색 큐 방문 순서" and got[0][3] == "home"      # 인용한 강의 자료의 강의에 바로 남는다
    finally:
        release.set()
        route._kind_cache.clear()
