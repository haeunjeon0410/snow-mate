"""세 방식 비교(eval/baseline_compare.py)의 셈과 가리기: 모델을 부르지 않는 부분만."""
from conftest import import_eval

bc = import_eval("eval.baseline_compare")
from server import ask as ask_mod


def test_pass_needs_order_share_and_gap():
    ok = bc.passes(48, mate=46, slides=27, plain=14)
    assert ok == {"order": True, "mate_enough": True, "mate_need": 40, "gap_enough": True, "gap": 19}
    assert bc.passes(48, mate=39, slides=27, plain=14)["mate_enough"] is False          # 5/6에 못 미침
    assert bc.passes(48, mate=46, slides=37, plain=14)["gap_enough"] is False           # 강의안만 준 쪽과 10개 차이가 안 남
    assert bc.passes(48, mate=46, slides=14, plain=27)["order"] is False


def test_judge_cannot_tell_the_arm_from_the_answer_text():
    assert bc.strip_answer("리스기간은 3년입니다. [S1][S4]") == "리스기간은 3년입니다."
    assert bc.strip_answer(ask_mod.OUTSIDE_LEAD + " 일반적으로는 이렇습니다.") == "일반적으로는 이렇습니다."


def test_answer_order_is_shuffled_per_question_but_repeatable():
    a, b = bc.order_for("질문 하나"), bc.order_for("질문 하나")
    assert a == b and sorted(a) == sorted(bc.ARMS)
    assert len({tuple(bc.order_for(f"질문 {i}")) for i in range(30)}) > 1                 # 늘 같은 자리에 놓이지 않는다


def test_count_takes_both_judges_for_a_match():
    rows = [{"verdicts": {"mate": ["match", "match"]}}, {"verdicts": {"mate": ["match", "partial"]}},
            {"verdicts": {"mate": ["conflict", "none"]}}, {"verdicts": {"mate": ["none", "none"]}}]
    got = bc.count(rows, "mate")
    assert (got["n"], got["match_both"], got["match_any"], got["conflict_any"], got["none_both"]) == (4, 1, 2, 1, 1)
