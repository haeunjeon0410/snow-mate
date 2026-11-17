"""점검에서 고친 것들: 큰 본문 거절, 질문 벡터 캐시, DB 동시 사용 설정."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import ask, config, corpus, gateway, lecture, main, slides, speech
from server.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "h.db")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "k")
    monkeypatch.setattr(lecture, "_jobs", {})
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    main._hits.clear()
    return TestClient(app, headers={"X-Snowmate-Key": "k"})


def test_oversized_pdf_is_refused_before_reading(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_PDF_BYTES", 100)
    r = client.post("/ingest/pdf?video_id=v1", content=b"%PDF" + b"x" * 500, headers={"Content-Type": "application/pdf"})
    assert r.status_code == 413


def test_pdf_without_declared_size_is_still_capped(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_PDF_BYTES", 100)

    def body():
        yield b"%PDF"
        for _ in range(10):
            yield b"x" * 50                                   # 크기를 미리 알리지 않는 본문 (chunked)
    r = client.post("/ingest/pdf?video_id=v1", content=body(), headers={"Content-Type": "application/pdf"})
    assert r.status_code == 413


def test_oversized_upload_piece_is_refused(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_PIECE", 10)
    client.post("/lecture/v1/prepare", json={"filename": "a.mp4", "size": 1000, "consent": True})
    assert client.put("/lecture/v1/upload?offset=0", content=b"x" * 50).status_code == 413
    assert client.put("/lecture/v1/upload?offset=0", content=b"x" * 5).status_code == 200


def test_same_question_embeds_once_but_other_questions_do_not_share(monkeypatch):
    calls = []

    def counting(texts):
        calls.append(list(texts))
        return fake_embed(texts)
    monkeypatch.setattr(gateway, "embed", counting)
    ask._qvec_cache.clear()
    v1 = ask._embed_question("재귀가 뭐예요?", None)
    v2 = ask._embed_question("재귀가 뭐예요?", None)
    v3 = ask._embed_question("다른 질문", None)
    assert len(calls) == 2 and np.array_equal(v1, v2) and not np.array_equal(v1, v3)


def test_injected_embedder_bypasses_the_cache():
    ask._qvec_cache.clear()
    ask._embed_question("q", fake_embed)
    assert not ask._qvec_cache


def test_db_uses_wal_for_concurrent_readers_and_writers(tmp_path):
    db = tmp_path / "w.db"
    with corpus.connect(db) as con:
        assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
