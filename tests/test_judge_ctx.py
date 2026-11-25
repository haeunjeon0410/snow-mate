import json

from eval.judge_ctx import context_for, excerpts, fix_backslashes, wrong_number


def test_stray_backslash_from_slide_won_sign_is_repaired_but_real_escapes_stay():
    raw = '{"a": "행사가액은 \\30,000이다\\n다음 줄 \\"인용\\""}'
    assert json.loads(fix_backslashes(raw))["a"] == '행사가액은 \\30,000이다\n다음 줄 "인용"'

PROMPT = ("[근거]\n[S1] (교수님 설명 1:00~1:30) 행사가액이 3만 원이다\n둘째 줄\n[S2] (슬라이드 19쪽) 매수선택권의 행사가액은 \\30,000\n"
          "[S3] (슬라이드 21쪽) 매수선택권 \\100,000, 20x4년 12월 31일\n\n[질문] (학생이 강의 1:00 부근에서 질문함)\n행사가액은 얼마?")


def test_excerpts_split_by_source_number_and_keep_multiline_text():
    parts = excerpts(PROMPT)
    assert len(parts) == 3 and parts[0].endswith("둘째 줄") and "[질문]" not in parts[-1]


def test_cited_mode_keeps_only_cited_excerpts_and_falls_back_to_all():
    assert context_for(PROMPT, "3만 원입니다. [S2]", "cited") == [excerpts(PROMPT)[1]]
    assert context_for(PROMPT, "3만 원입니다.", "cited") == excerpts(PROMPT)
    assert context_for(PROMPT, "x", "lump") == [PROMPT]


def test_wrong_number_uses_another_number_from_the_evidence_not_years_or_decimals():
    bad = wrong_number("행사가액은 30,000원입니다. [S2]", excerpts(PROMPT))
    assert bad == "행사가액은 100,000원입니다."
    assert wrong_number("숫자가 없어요.", excerpts(PROMPT)) is None
