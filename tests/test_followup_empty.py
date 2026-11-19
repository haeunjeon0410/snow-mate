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


def test_detail_with_nothing_more_falls_back_to_a_labeled_outside_explanation(db):
    def llm(messages):
        if "[강의 밖 보충]" in messages[-1]["content"]:
            return "한계비용은 생산을 한 단위 늘릴 때 더 드는 비용이에요. 그래서 가격을 정할 때 기준이 돼요."
        return "강의에서 확인되지 않았어요"
    f = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db, mode="detail", history=[{"q": "한계비용 이 뭐야", "a": "추가 비용이에요"}])
    assert f["insufficient"] is False and f["answer"].startswith(ask_mod.OUTSIDE_LABEL) and f["sources"] == [] and f["cited"] is False


def test_outside_explanation_always_carries_the_label_and_other_modes_never_get_one(db):
    calls = []

    def llm(messages):
        calls.append("[강의 밖 보충]" in messages[-1]["content"])
        return "강의에서 확인되지 않았어요" if len(calls) == 1 else "한계비용은 생산을 한 단위 늘릴 때 더 드는 비용이에요. 가격을 정할 때 기준이 돼요."          # 둘째 호출은 라벨을 빠뜨린 답
    f = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db, mode="detail", history=[{"q": "q", "a": "a"}])
    assert f["answer"].startswith(ask_mod.OUTSIDE_LABEL) and calls == [False, True]
    calls.clear()
    g = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: (calls.append(1), "강의에서 확인되지 않았어요")[1], db_path=db, mode="easier", history=[{"q": "q", "a": "a"}])
    assert g["answer"] == ask_mod.FOLLOWUP_EMPTY and len(calls) == 1                 # 더 쉽게·예시로는 강의 밖 보충을 하지 않는다


def test_an_outside_explanation_that_verification_emptied_is_not_sent_as_a_bare_label(db):
    def llm(messages):
        if "[강의 밖 보충]" in messages[-1]["content"]:
            return "강의 밖 보충 설명이에요. 이것은 Dijkstra 와 Kruskal 의 2025 차이예요."          # 근거에 없는 영문·숫자가 든 문장은 검증이 뺀다
        return "강의에서 확인되지 않았어요"
    f = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db, mode="detail", history=[{"q": "q", "a": "a"}])
    assert f["answer"] == ask_mod.FOLLOWUP_EMPTY
