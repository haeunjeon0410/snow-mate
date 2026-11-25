"""평가 실행 전에 크레딧을 어림하고, 상한을 넘으면 시작하지 않는다 (11/25: 평가를 많이 돌려 개발용 키가 817만 남았다, F101).
숫자는 실측 평균이다: 채점 호출 하나 약 0.5크레딧(gemini-3.1-flash-lite 이달 6,121크레딧/12,446회, grok-4-1-fast 약 0.42),
답 하나 약 0.4크레딧(입력 약 3,400토큰, 단가 0.1/1천 토큰, F96 정정). 지표마다 채점 호출 수는 11/25 실행에서 센 값이다.
어림이라 실제와 다를 수 있다. 끝난 뒤의 실제 사용량은 gateway가 잔액 차이로 알린다."""

CREDITS_PER_JUDGE_CALL = 0.5
CREDITS_PER_ANSWER = 0.4               # 강의 안 답 한 번 (강의 밖·무관은 갈래 판정이 하나 더라 0.5로 셈)
CREDITS_PER_OTHER = 0.5
JUDGE_CALLS = {                        # 질문 하나당 채점 호출 수
    "faith": 4.5,                      # 사실 뽑기·주장 뽑기·판정·이유 + 둘째 의견(약 6%)
    "ar": 3.0,                         # 답 관련성
    "cr": 10.0,                        # 근거 관련성: 근거 조각마다 한 번 (조각 약 9개 + 이유)
    "gc": 2.0,                         # 강의 밖 답의 일반 지식(GEval)
}
DEFAULT_MAX_CREDITS = 300.0


def estimate(n_in: int, n_other: int, n_extension: int, metrics: set[str], judge: bool = True) -> float:
    """질문 수와 켠 지표로 이번 실행의 크레딧을 어림한다."""
    total = n_in * CREDITS_PER_ANSWER + n_other * CREDITS_PER_OTHER
    if judge:
        total += n_in * sum(JUDGE_CALLS[m] for m in metrics if m != "gc") * CREDITS_PER_JUDGE_CALL
        if "gc" in metrics:
            total += n_extension * JUDGE_CALLS["gc"] * CREDITS_PER_JUDGE_CALL
    return round(total, 1)


def check(est: float, max_credits: float) -> None:
    """어림이 상한을 넘으면 멈춘다 (모델을 부르기 전에)."""
    print(f"[크레딧 어림] 이번 실행 약 {est:.0f}크레딧 (상한 {max_credits:.0f}, --max-credits로 바꾼다)", flush=True)
    if est > max_credits:
        raise SystemExit(f"어림 {est:.0f}크레딧이 상한 {max_credits:.0f}을 넘어 시작하지 않아요. 질문 수나 지표를 줄이거나 --max-credits를 올리세요.")


def judge_check_estimate(n_cases: int, modes: int, judges: int, repeats: int) -> float:
    """judge_check: 근거 충실도만, 사례 × 근거 모양 × 채점 모델 × 반복."""
    return round(n_cases * modes * judges * repeats * (JUDGE_CALLS["faith"] - 0.5) * CREDITS_PER_JUDGE_CALL, 1)
