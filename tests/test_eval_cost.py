import pytest

from eval import cost


def test_default_full_run_fits_the_cap_but_all_metrics_do_not():
    full = dict(n_in=48, n_other=40, n_extension=28)
    assert cost.estimate(**full, metrics={"faith", "gc"}) <= cost.DEFAULT_MAX_CREDITS
    assert cost.estimate(**full, metrics={"faith", "gc", "ar", "cr"}) > cost.DEFAULT_MAX_CREDITS     # 11/25처럼 근거 관련성까지 켜면 상한에서 멈춘다


def test_no_judge_counts_only_answers():
    assert cost.estimate(48, 0, 0, {"faith", "cr"}, judge=False) == pytest.approx(48 * cost.CREDITS_PER_ANSWER)


def test_check_stops_before_any_call_when_over_the_cap():
    with pytest.raises(SystemExit):
        cost.check(301, 300)
    cost.check(299, 300)


def test_judge_check_default_is_much_cheaper_than_the_11_25_run():
    old = cost.judge_check_estimate(71, modes=3, judges=1, repeats=3)
    new = cost.judge_check_estimate(71, modes=1, judges=1, repeats=2)
    assert new < old / 4 and new <= cost.DEFAULT_MAX_CREDITS
