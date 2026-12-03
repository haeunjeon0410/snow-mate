"""답 검증 측정(eval/answer_check.py)의 오류 심기와 셈: 모델을 부르지 않는 부분만."""
from conftest import import_eval

ac = import_eval("eval.answer_check")
from server import verify

POOL = verify.Pool("리스료는 100,000원이고 3년 동안 낸다. Fibo 함수는 mid 값을 쓴다.")


def test_number_is_swapped_for_one_the_evidence_lacks_and_keeps_its_shape():
    text, planted = ac.swap_number("매년 100,000원을 냅니다. [S1]", POOL)
    assert planted == "100,007" and text == "매년 100,007원을 냅니다. [S1]"
    assert verify.trim(text, [{"text": "리스료는 100,000원이다"}])[1] == ["100007"]            # 서비스의 규칙이 보는 숫자로 읽힌다
    assert ac.swap_number("3년 동안 냅니다. [S12]", POOL) is None                             # 한 자리 숫자와 근거 번호는 건드리지 않는다


def test_term_is_swapped_only_for_a_word_the_evidence_lacks():
    text, planted = ac.swap_term("Fibo 함수를 부릅니다. [S1]", POOL, ["mid", "Dijkstra"])
    assert planted == "Dijkstra" and text == "Dijkstra 함수를 부릅니다. [S1]"                 # mid는 근거에 있어 건너뛴다
    assert ac.swap_term("함수를 부릅니다. [S1]", POOL, ["Dijkstra"]) is None


def test_lecture_words_come_most_frequent_first():
    chunks = [{"text": "merge sort, merge step"}, {"text": "Merge again, heap"}]
    assert ac.lecture_words(chunks)[0] == "merge" and "heap" in ac.lecture_words(chunks)


def test_pass_needs_all_three_and_skips_what_was_not_measured():
    kinds = {"clean": {"n": 98, "rule_touched": 1, "model_flagged": 1}, "num": {"n": 19, "rule_caught": 19}, "term_out": {"n": 7, "rule_caught": 7},
             "ko": {"n": 88, "model_flagged": 77}}
    ok = ac.passes(kinds)
    assert ok["rule_catches"] and ok["rule_leaves_clean"] and ok["model_catches"] and ok["rates"]["ko_model"] == 0.875
    kinds["ko"]["model_flagged"] = 60
    assert ac.passes(kinds)["model_catches"] is False                                         # 80%에 못 미침
    kinds["clean"]["rule_touched"] = 9
    assert ac.passes(kinds)["rule_leaves_clean"] is False                                     # 멀쩡한 답의 5% 넘게 건드림
    assert ac.passes({"clean": {"n": 4, "rule_touched": 0, "model_flagged": 0}, "num": {"n": 0, "rule_caught": 0}})["rule_catches"] is None
