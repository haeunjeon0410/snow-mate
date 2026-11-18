"""자료에서 가상 질문 만들기(tools/seed_from_materials.py): 모델 답 읽기와 질문 배치. 모델은 부르지 않는다."""
from tools import seed_from_materials as S

REPLY = '앞말 {"in":[{"page":3,"q":"재귀가 뭐예요?"},{"page":99,"q":"없는 쪽"},{"page":5,"q":"  "},{"page":7,"q":"스택은 왜 써요?"}],"beyond":["꼬리 재귀는요?", 3, ""]} 뒷말'


def test_parse_keeps_only_valid_pages_and_texts():
    ins, beyond = S.parse(REPLY, {3, 5, 7})
    assert ins == [{"page": 3, "q": "재귀가 뭐예요?"}, {"page": 7, "q": "스택은 왜 써요?"}] and beyond == ["꼬리 재귀는요?"]
    assert S.parse("엉터리", {1}) == ([], [])


def test_build_places_questions_by_page_and_marks_beyond_as_unanswered():
    ins, beyond = S.parse(REPLY, {3, 5, 7})
    rows = S.build(ins, beyond, [3, 5, 7], 3000.0, seed=7, today=1_700_000_000)
    assert all(0 <= r["t"] <= 3000 for r in rows)
    assert sum(r["outcome"] == "insufficient" for r in rows) == 1 and sum(r["outcome"] == "answered" for r in rows) >= 2
    assert rows == S.build(ins, beyond, [3, 5, 7], 3000.0, seed=7, today=1_700_000_000)         # 같은 seed면 같은 결과
    assert all(len(r["day"]) == 10 for r in rows)
