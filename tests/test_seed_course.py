"""다른 과목 교수자 화면을 확인하려고 평가 질문 세트로 가상 질문을 만드는 도구(tools/seed_course_demo.py)."""
from tools.seed_course_demo import build

ITEMS = [{"v": "A", "t": 100 * n, "q": f"질문 {n}", "expect": "in"} for n in range(1, 9)] + [
    {"v": "A", "t": 600, "q": "확장 질문", "expect": "extension"},
    {"v": "B", "t": 50, "q": "다른 영상 질문", "expect": "in"},
    {"v": "A", "t": 600, "q": "학식 메뉴", "expect": "unrelated"},
]


def test_only_the_videos_own_questions_and_extension_ones_become_unanswered():
    rows = build(ITEMS, "A", 7)
    texts = {r["text"].split(" ", 1)[-1] if r["text"][:2] in ("근데", "혹시") else r["text"] for r in rows}
    assert "다른 영상 질문" not in " ".join(r["text"] for r in rows) and "학식 메뉴" not in " ".join(r["text"] for r in rows)
    assert [r["outcome"] for r in rows].count("insufficient") == 1
    assert len(rows) > 9                                            # 몰린 구간(3곳)은 같은 질문이 여러 번 들어간다


def test_same_seed_same_result_and_times_are_valid():
    assert build(ITEMS, "A", 7) == build(ITEMS, "A", 7)
    assert all(r["t"] >= 0 and r["day"].startswith("2026-11-") for r in build(ITEMS, "A", 3))
