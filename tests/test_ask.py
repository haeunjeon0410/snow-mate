import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus
from server.retrieve import retrieve


@pytest.fixture
def db(tmp_path, lecture):
    p = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_video("v1", "경제학", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


def test_retrieve_includes_chunk_at_question_time_and_matching_topic(lecture):
    chunks = corpus.chunk_segments(lecture)
    mat = fake_embed([c["text"] for c in chunks])
    q = fake_embed(["독점 기업 은 가격 을 정한다"])[0]
    r = retrieve(chunks, mat, q, t=100.0)
    wheres = {h["where"] for h in r["hits"]}
    assert "at_time" in wheres                                    # 지금 보는 구간은 항상 포함
    assert any(h["start"] >= 300 for h in r["hits"])              # 앞 구간을 보고 있어도 영상 전체에서 보충
    assert [h["start"] for h in r["hits"]] == sorted(h["start"] for h in r["hits"])


def test_answer_cites_only_sources_actually_used(db):
    def llm(messages):
        assert "[S1]" in messages[1]["content"]
        return "한계비용은 추가로 드는 비용이에요 [S1]."
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db)
    assert r["insufficient"] is False and r["cited"] is True
    assert [s["id"] for s in r["sources"]] == [1]
    assert r["sources"][0]["label"].count(":") == 1


def test_no_evidence_skips_llm_and_drafts_a_question_for_the_professor(db):
    def llm(messages):
        raise AssertionError("근거가 없으면 LLM을 부르면 안 된다")
    r = ask_mod.ask("v1", 125.0, "zzzz qqqq", embedder=fake_embed, llm=llm, db_path=db)
    assert r["insufficient"] is True and r["sources"] == []
    assert "2:05" in r["draft"] and "zzzz qqqq" in r["draft"]


def test_unknown_video_raises(db):
    with pytest.raises(LookupError):
        ask_mod.ask("nope", 0, "q", embedder=fake_embed, llm=lambda m: "", db_path=db)


def test_answer_without_citation_is_flagged(db):
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "모르겠어요", db_path=db)
    assert r["cited"] is False and r["sources"] == []
