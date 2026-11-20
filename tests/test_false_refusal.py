"""근거가 강한데 모델이 「확인되지 않았어요」만 쓴 경우(오탐 거절)는 같은 근거를 한 번 다시 읽게 한다. 새 질문에서 근거가 정말 없으면 그래도 거절한다."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import config, corpus


@pytest.fixture
def db(tmp_path, lecture, monkeypatch):
    monkeypatch.setattr(config, "ELSEWHERE_MIN_SIMILARITY", 0.05)                 # 가짜 임베딩은 점수가 낮아서 「근거가 강하다」를 기준을 낮춰 만든다
    p = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


def test_a_second_read_rescues_a_false_refusal(db):
    calls = []

    def llm(messages):
        calls.append(messages[-1]["content"])
        return "한계비용은 추가로 드는 비용이에요 [S1]." if "[다시 확인]" in messages[-1]["content"] else "강의에서 확인되지 않았어요"
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db)
    assert r["insufficient"] is False and r["cited"] is True and len(calls) == 2


def test_refusal_stays_a_refusal_and_the_retry_is_bounded(db):
    calls = []

    def llm(messages):
        calls.append(1)
        return "강의에서 확인되지 않았어요"
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db)
    assert r["insufficient"] is True and len(calls) == 2                            # 다시 읽기는 한 번뿐이다 (이 시험에는 다른 주차 자료가 없다)


def test_streaming_replays_the_preview_on_the_second_read(db):
    def stream(messages):
        yield ("한계비용은 추가로 드는 비용이에요 [S1]." if "[다시 확인]" in messages[-1]["content"] else "강의에서 확인되지 않았어요")
    ev = list(ask_mod.ask_stream("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm_stream=stream, db_path=db))
    assert [k for k, _ in ev] == ["delta", "reset", "delta", "done"] and ev[-1][1]["insufficient"] is False


def test_the_strict_reread_comes_before_the_relatedness_judge_call(db):
    """거절 → 같은 근거 다시 읽기가 먼저고, 다시 읽기로 답이 나오면 관련성 판정(모델 호출)은 부르지 않는다 (크레딧)."""
    judged = []

    def judge(messages, **kw):
        judged.append(1)
        return "관련"

    def llm(messages):
        return "한계비용은 추가로 드는 비용이에요 [S1]." if "[다시 확인]" in messages[-1]["content"] else "강의에서 확인되지 않았어요"
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db, judge=judge)
    assert r["insufficient"] is False and judged == []


def test_relatedness_judgement_is_remembered_for_the_same_course_and_question(monkeypatch):
    from server import gateway, route
    route._related_cache.clear()
    calls = []
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (calls.append(1), "무관")[1])
    monkeypatch.setattr(route.corpus, "course_titles", lambda course: [{"title": "재귀", "week": 2}])
    meta = {"course": "1", "course_title": "알고리즘", "week": 2}
    assert route._related(meta, "장학금   신청은 언제까지예요?", None) is False
    assert route._related(meta, "장학금 신청은 언제까지예요?", None) is False            # 띄어쓰기만 다른 같은 질문
    assert len(calls) == 1
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (_ for _ in ()).throw(RuntimeError("down")))
    assert route._related(meta, "다른 질문이에요 완전히", None) is True                    # 판정 실패는 관련으로 보고 저장하지 않는다
    assert len(route._related_cache) == 1
