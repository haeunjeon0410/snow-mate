"""단일 판정 모델 비교(eval/single_judge.py)의 합격 셈."""
from conftest import import_eval

sj = import_eval("eval.single_judge")


def test_pass_needs_catch_rate_few_false_alarms_and_low_cost():
    assert sj.passes(86, 81, 96, 1, 0.212) == {"catches": True, "few_false_alarms": True, "cheap": True}
    assert sj.passes(85, 76, 96, 5, 0.387) == {"catches": True, "few_false_alarms": False, "cheap": False}
    assert sj.passes(86, 60, 96, 1, 0.1)["catches"] is False
    assert sj.passes(0, 0, 0, 0, 0.1) == {"catches": None, "few_false_alarms": None, "cheap": True}
