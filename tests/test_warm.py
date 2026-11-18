"""입력을 멈춘 사이의 질문 임베딩 미리 만들기: 보내는 순간 같은 글이면 임베딩을 다시 부르지 않는다."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import ask as ask_mod
from server import config, corpus, gateway


@pytest.fixture
def setup(tmp_path, monkeypatch, lecture):
    db = tmp_path / "w.db"
    monkeypatch.setattr(config, "DB_PATH", db)
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    calls = []

    def counting(texts, model=None):
        calls.append(list(texts))
        return fake_embed(texts)
    monkeypatch.setattr(gateway, "embed", counting)
    ask_mod._qvec_cache.clear()
    return calls


def test_warm_embeds_once_and_the_real_question_reuses_it(setup):
    calls = setup
    assert ask_mod.warm("v1", "한계비용 이 뭐야") is True
    assert len(calls) == 1
    ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", llm=lambda m: "추가로 드는 비용이에요 [S1].", db_path=config.DB_PATH)
    assert len(calls) == 1                                            # 질문 임베딩을 다시 부르지 않았다


def test_warm_ignores_short_text_and_unknown_videos(setup):
    calls = setup
    assert ask_mod.warm("v1", "한계") is False and ask_mod.warm("nope", "한계비용 이 뭐야") is False
    assert calls == []


def test_warm_endpoint_is_open_to_students_and_rate_limited(setup):
    from server import main
    main._hits.clear()
    c = TestClient(main.app)
    assert c.post("/ask/warm", json={"video_id": "v1", "question": "한계비용 이 뭐야"}).json() == {"ok": True}
    assert c.post("/ask/warm", json={"video_id": "v1", "question": ""}).status_code == 422
    codes = [c.post("/ask/warm", json={"video_id": "v1", "question": f"질문 번호 {i} 입니다"}).status_code for i in range(45)]
    assert 429 in codes
    main._hits.clear()
