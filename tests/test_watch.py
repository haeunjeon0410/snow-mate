"""많이 다시 본 구간 (R17): 익명 합계만 모은다."""
import pytest
from fastapi.testclient import TestClient

from server import config, corpus, main
from server.main import app


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "w.db")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    corpus.set_meta("v1", course="1", course_title="경제", week=1, title="v1", overwrite=True, path=tmp_path / "w.db")          # 서버가 아는 영상에만 받는다
    main._hits.clear()
    return TestClient(app)


def test_counts_are_summed_per_30_second_bin_and_kind(c):
    body = {"video_id": "v1", "items": [{"t": 65, "kind": "rewind", "n": 2}, {"t": 80, "kind": "rewind", "n": 1}, {"t": 65, "kind": "pause", "n": 4}, {"t": 400, "kind": "pause", "n": 1}]}
    assert c.post("/watch", json=body).json() == {"ok": True, "added": 4}
    c.post("/watch", json={"video_id": "v1", "items": [{"t": 70, "kind": "rewind", "n": 5}]})
    m = c.get("/watchmap", params={"video_id": "v1"}).json()
    assert m["bin_sec"] == 30 and m["rewind"] == 8 and m["pause"] == 5
    assert m["items"] == [{"start": 60, "rewind": 8, "pause": 4}, {"start": 390 // 30 * 30, "rewind": 0, "pause": 1}]


def test_totals_are_capped_and_input_is_validated(c):
    for _ in range(120):
        corpus.add_watch("v2", [{"t": 5, "kind": "pause", "n": 50}])
    assert c.get("/watchmap", params={"video_id": "v2"}).json()["pause"] == corpus.WATCH_MAX_PER_BIN
    bad = [{"video_id": "v1", "items": [{"t": -1, "kind": "rewind", "n": 1}]}, {"video_id": "v1", "items": [{"t": 1, "kind": "seek", "n": 1}]},
           {"video_id": "v1", "items": [{"t": 1, "kind": "pause", "n": 0}]}, {"video_id": "v1", "items": [{"t": 1, "kind": "pause", "n": 1}] * 41}]
    assert all(c.post("/watch", json=b).status_code == 422 for b in bad)


def test_nothing_about_the_viewer_is_stored(c):
    c.post("/watch", json={"video_id": "v3", "items": [{"t": 10, "kind": "rewind", "n": 1}]}, headers={"CF-Connecting-IP": "1.2.3.4"})
    with corpus.connect() as con:
        cols = [r[1] for r in con.execute("PRAGMA table_info(watch_bins)")]
    assert cols == ["video_id", "bin", "kind", "n"]


def test_unknown_videos_are_rejected(c):
    assert c.post("/watch", json={"video_id": "nope", "items": [{"t": 1, "kind": "pause", "n": 1}]}).status_code == 404
    assert c.post("/feedback", json={"video_id": "nope", "t": 1, "verdict": "up", "question": "한계비용이 뭐예요?", "answer": "답이에요"}).status_code == 404
