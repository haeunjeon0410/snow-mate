"""꼬리 질문(더 자세히 등)에서 모델이 근거에 더 없다고 답한 경우."""
from conftest import fake_embed
from server import ask as ask_mod
from server import corpus
import pytest


@pytest.fixture
def db(tmp_path, lecture):
    p = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


def test_followup_with_nothing_more_to_say_does_not_flip_to_no_evidence(db):
    """「더 자세히」에서 모델이 근거에 더 없다고 해도 근거 없음·Q&A 단추로 바뀌지 않고, 새 질문은 예전처럼 거절된다."""
    nothing = lambda messages: "강의에서 확인되지 않았어요"
    f = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=nothing, db_path=db, mode="detail", history=[{"q": "한계비용 이 뭐야", "a": "추가 비용이에요"}])
    assert f["insufficient"] is False and f["answer"] == ask_mod.FOLLOWUP_EMPTY and f["sources"] == []
    fresh = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=nothing, db_path=db)
    assert fresh["insufficient"] is True
