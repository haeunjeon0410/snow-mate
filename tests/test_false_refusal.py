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
