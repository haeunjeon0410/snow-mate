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


def ask(db, q, judge, vid="w3"):
    def llm(messages):
        raise AssertionError("근거가 없으면 답 LLM을 부르면 안 된다")
    return ask_mod.ask(vid, 5.0, q, embedder=fake_embed, llm=llm, judge=judge, db_path=db)


def test_question_covered_in_a_later_week_points_to_that_week_and_offers_no_qna(db):
    r = ask(db, "중배엽 분화 근육", judge=lambda m: (_ for _ in ()).throw(AssertionError("다른 주차에서 찾았으면 판정 호출이 필요 없다")))
    assert r["insufficient"] is True and r["route"] == "elsewhere"
    assert r["draft"] is None
    assert r["where"]["week"] == 5 and r["where"]["when"] == "later"
    assert "5주차" in r["answer"] and "아직" in r["answer"]


def test_question_covered_in_an_earlier_week_says_it_was_covered(db):
    r = ask(db, "코르티졸 분비 부신", judge=judge_says("관련"), vid="w5")
    assert r["route"] == "elsewhere" and r["where"]["when"] == "earlier" and "3주차" in r["answer"] and "다뤘" in r["answer"]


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


def test_routed_away_questions_are_not_counted_as_unanswered(db):
    ask(db, "장학금 신청 마감일", judge=judge_says("무관"))
    ask(db, "중배엽 분화 근육", judge=judge_says("관련"))
    ask(db, "우울증 약물 작용기전", judge=judge_says("관련"))
    rows = corpus.load_questions("w3", db)
    assert [r["outcome"] for r in rows] == ["insufficient"] and "우울증" in rows[0]["text"]       # 교수자 화면에는 확장 질문만 쌓인다


def test_meta_is_set_once_by_students_and_only_changed_by_overwrite(db):
    corpus.set_meta("w3", course="other", course_title="다른 과목", week=9, path=db)
    assert corpus.get_meta("w3", db)["course"] == "c1"
    corpus.set_meta("w3", course="c2", course_title="새 과목", week=2, overwrite=True, path=db)
    assert corpus.get_meta("w3", db) == {"course": "c2", "course_title": "새 과목", "week": 2}
