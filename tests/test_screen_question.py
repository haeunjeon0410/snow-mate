"""화면을 가리키는 질문("이 페이지 이해가 안 돼")은 그 시점의 설명으로 답한다 (거절하지 않는다)."""
import pytest

from server import ask


@pytest.mark.parametrize("q", ["이 페이지 이해가 안 돼", "지금 화면 설명해줘", "이 부분 모르겠어요", "여기 뭔 말이에요?", "지금 뭐 하는 거예요", "방금 한 말 다시"])
def test_screen_questions_are_recognized(q):
    assert ask.DEICTIC.search(q) and len(q) <= ask.DEICTIC_MAX_CHARS


@pytest.mark.parametrize("q", ["피보나치 알고리즘 어떻게 만드는 거야?", "메모이제이션이 뭐예요", "재귀 함수에서 종료 조건이 왜 필요해요?", "이 알고리즘의 시간 복잡도는 뭐예요"])
def test_content_questions_are_not_screen_questions(q):
    assert not ask.DEICTIC.search(q)


def test_focus_is_the_speech_around_the_time_and_falls_back_to_the_nearest():
    chunks = [{"kind": "speech", "start": 0, "end": 50, "text": "앞"}, {"kind": "speech", "start": 100, "end": 160, "text": "지금"},
              {"kind": "speech", "start": 170, "end": 230, "text": "다음"}, {"kind": "speech", "start": 900, "end": 960, "text": "멀리"},
              {"kind": "slide", "start": None, "end": None, "page": 3, "text": "슬라이드"}]
    assert ask._focus(chunks, 150) == "지금 다음"
    assert ask._focus(chunks, 500) in ("다음", "멀리")                   # 가까운 말이 없으면 가장 가까운 하나
    assert ask._focus([{"kind": "slide", "start": None, "end": None, "page": 1, "text": "x"}], 10) == ""
