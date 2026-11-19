"""근거가 없는 질문의 갈래 (spec 11.2c): 다른 주차에서 다룸 / 확장 질문(Q&A 허용) / 과목과 무관(Q&A 없음)."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import config
from server import corpus


def _seg(text, n=3):
    return [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(n)]


@pytest.fixture(autouse=True)
def loose_threshold(monkeypatch):
    monkeypatch.setattr(config, "ELSEWHERE_MIN_SIMILARITY", 0.25)        # 가짜 임베딩은 단어가 겹쳐도 점수가 낮다. 실제 기준값은 e2e와 eval에서 잰다


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "t.db"
    for vid, title, week, text in [
        ("w3", "3주차 코르티졸", 3, "코르티졸 은 스트레스 호르몬 이고 부신 피질 에서 분비 된다"),
        ("w5", "5주차 배아 발생", 5, "중배엽 은 근육 과 뼈 로 분화 하는 배아 의 중간 층 이다"),
    ]:
        ch = corpus.chunk_segments(_seg(text))
        corpus.save_chunks(vid, title, "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="c1", course_title="현대인의 뇌질환", week=week, path=p)
    return p


def judge_says(word, calls=None):
    def j(messages):
        if calls is not None:
            calls.append(messages)
        return word
    return j


def no_llm(messages):
    raise AssertionError("근거가 없으면 답 LLM을 부르면 안 된다")


def ask(db, q, judge, vid="w3", llm=no_llm, **kw):
    return ask_mod.ask(vid, 5.0, q, embedder=fake_embed, llm=llm, judge=judge, db_path=db, **kw)


def test_question_covered_in_a_later_week_is_answered_from_that_week_with_a_note(db):
    seen = []

    def llm(messages):
        seen.append(messages[1]["content"])
        return "중배엽은 근육과 뼈가 되는 배아의 중간 층이에요 [S1]."
    r = ask(db, "중배엽 분화 근육", judge=lambda m: (_ for _ in ()).throw(AssertionError("다른 주차에서 찾았으면 판정 호출이 필요 없다")), llm=llm)
    assert r["insufficient"] is False and r["route"] == "elsewhere" and r["cited"] is True
    assert "draft" not in r or r["draft"] is None                               # 답했으므로 Q&A 초안은 없다
    assert r["where"]["week"] == 5 and r["where"]["when"] == "later"
    assert "5주차" in r["note"] and "아직 배우지 않은" in r["note"]
    assert "5주차 「5주차 배아 발생」 교수님 설명" in seen[0]                       # 모델이 근거가 어느 주차인지 안다
    s0 = r["sources"][0]
    assert s0["video_id"] == "w5" and s0["week"] == 5 and s0["label"].startswith("5주차 ")      # 칩이 다른 영상의 근거임을 알 수 있다


def test_question_covered_in_an_earlier_week_is_answered_and_says_where_it_was_learned(db):
    r = ask(db, "코르티졸 분비 부신", judge=judge_says("관련"), vid="w5", llm=lambda m: "코르티졸은 부신 피질에서 나오는 스트레스 호르몬이에요 [S1].")
    assert r["route"] == "elsewhere" and r["where"]["when"] == "earlier" and "3주차" in r["note"] and "배웠" in r["note"]
    assert r["insufficient"] is False


def test_follow_up_modes_work_on_an_other_week_answer(db):
    hist = [{"q": "중배엽 분화 근육", "a": "중배엽은 근육과 뼈가 되는 층이에요."}]
    got = []

    def llm(messages):
        got.append(messages[1]["content"])
        return "더 자세히: 중배엽은 배아의 중간 층으로 근육과 뼈로 분화해요 [S1]."
    r = ask(db, "중배엽 분화 근육", judge=judge_says("관련"), llm=llm, mode="detail", history=hist)
    assert r["route"] == "elsewhere" and "더 깊게" in got[0] and "직전 답에 없던" in got[0]


def test_vague_follow_up_typed_by_the_student_is_searched_together_with_the_previous_question(db):
    hist = [{"q": "중배엽 분화 근육", "a": "중배엽은 근육과 뼈가 되는 층이에요."}]
    r = ask(db, "더 자세히 말해줘", judge=judge_says("무관"), llm=lambda m: "중배엽은 근육과 뼈로 분화하는 중간 층이에요 [S1].", history=hist)
    assert r["route"] == "elsewhere" and r["insufficient"] is False         # 직전 질문과 이어서 찾으므로 "무관"으로 막히지 않는다


def test_other_week_answer_that_says_not_found_falls_back_to_extension_not_a_loop(db):
    r = ask(db, "중배엽 분화 근육", judge=judge_says("관련"), llm=lambda m: "그 내용은 강의에서 확인되지 않았어요 [S1].")
    assert r["insufficient"] is True and r["route"] == "extension" and r["draft"]


def test_course_related_but_not_in_any_material_is_an_extension_question_and_gets_a_draft(db):
    calls = []
    r = ask(db, "우울증 약물 작용기전", judge=judge_says("관련", calls))
    assert r["insufficient"] is True and r["route"] == "extension"
    assert r["draft"] and "우울증" in r["draft"]
    assert "현대인의 뇌질환" in calls[0][-1]["content"] or "현대인의 뇌질환" in calls[0][0]["content"]


def test_question_unrelated_to_the_course_hides_qna(db):
    r = ask(db, "장학금 신청 마감일", judge=judge_says("무관"))
    assert r["insufficient"] is True and r["route"] == "unrelated" and r["draft"] is None


def test_judge_failure_is_treated_as_related_so_a_real_question_is_never_blocked(db):
    def boom(messages):
        raise RuntimeError("gateway down")
    r = ask(db, "우울증 약물 작용기전", judge=boom)
    assert r["route"] == "extension" and r["draft"]


def test_ambiguous_judge_answer_is_treated_as_related(db):
    r = ask(db, "우울증 약물 작용기전", judge=judge_says("글쎄요"))
    assert r["route"] == "extension"


def test_video_without_course_keeps_the_old_behaviour(tmp_path, lecture):
    p = tmp_path / "t.db"
    ch = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", ch, fake_embed([c["text"] for c in ch]), p)
    r = ask_mod.ask("v1", 5.0, "zzzz qqqq", embedder=fake_embed, llm=lambda m: "", judge=lambda m: "무관", db_path=p)
    assert r["insufficient"] is True and r["route"] == "extension" and r["draft"]       # 과목 정보가 없으면 막지 않는다


def test_unrelated_questions_are_not_counted_but_answered_and_extension_ones_are(db):
    ask(db, "장학금 신청 마감일", judge=judge_says("무관"))
    ask(db, "중배엽 분화 근육", judge=judge_says("관련"), llm=lambda m: "중배엽은 근육과 뼈가 돼요 [S1].")
    ask(db, "우울증 약물 작용기전", judge=judge_says("관련"))
    rows = corpus.load_questions("w3", db)
    assert sorted(r["outcome"] for r in rows) == ["answered", "insufficient"]       # 강의 밖 질문은 교수자 집계에 없다


def test_meta_is_set_once_by_students_and_only_changed_by_overwrite(db):
    corpus.set_meta("w3", course="other", course_title="다른 과목", week=9, path=db)
    assert corpus.get_meta("w3", db)["course"] == "c1"
    corpus.set_meta("w3", course="c2", course_title="새 과목", week=2, overwrite=True, path=db)
    assert corpus.get_meta("w3", db) == {"course": "c2", "course_title": "새 과목", "week": 2}


def _two_stage_llm(log):
    def llm(messages):
        log.append(messages[1]["content"])
        if "5주차" in messages[1]["content"]:
            return "중배엽은 근육과 뼈로 분화하는 층이에요 [S1]."
        return "그 내용은 강의에서 확인되지 않았어요 [S1]."
    return llm


def test_video_evidence_says_not_covered_but_another_week_has_it_so_it_answers_from_there(db):
    log = []
    r = ask(db, "코르티졸 분비 부신 중배엽 분화 근육", judge=judge_says("관련"), llm=_two_stage_llm(log))
    assert len(log) == 2 and r["route"] == "elsewhere" and r["insufficient"] is False and "5주차" in r["note"]


def test_stream_resets_the_preview_when_it_retries_with_another_week(db):
    log = []

    def stream(messages):
        yield from [_two_stage_llm(log)(messages)]
    ev = list(ask_mod.ask_stream("w3", 5.0, "코르티졸 분비 부신 중배엽 분화 근육", embedder=fake_embed, llm_stream=stream, judge=judge_says("관련"), db_path=db))
    kinds = [k for k, _ in ev]
    assert kinds == ["delta", "reset", "delta", "done"] and ev[-1][1]["route"] == "elsewhere"


def test_unknown_video_is_the_only_thing_reported_as_missing(db):
    with pytest.raises(ask_mod.UnknownVideo):
        ask_mod.ask("nope", 0, "q", embedder=fake_embed, llm=no_llm, db_path=db)


def test_relatedness_judge_is_told_to_judge_the_whole_subject_not_just_the_uploaded_weeks(db):
    seen = []

    def judge(messages):
        seen.append(messages)
        return "관련"
    ask(db, "우울증 약물 작용기전", judge=judge)
    system, user = seen[0][0]["content"], seen[0][-1]["content"]
    assert "과목 전체" in system and "일부 주차" in system and "일부 주차" in user        # 재무회계 11주차(리스)만 올라온 강좌에서 영업권·이연법인세 질문이 "무관"으로 막히던 문제
