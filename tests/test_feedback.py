"""답에 👍👎 (R12): 👎는 교수자 「확인 필요」에 올라가고 대시보드에 도움이 된 답변 비율이 나온다."""
import pytest
from fastapi.testclient import TestClient

from server import config, corpus, main
from server.main import app


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "f.db")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    corpus.set_meta("v1", course="1", course_title="경제", week=1, title="v1", overwrite=True, path=tmp_path / "f.db")          # 서버가 아는 영상에만 받는다
    main._hits.clear()
    return TestClient(app)


BODY = {"video_id": "v1", "t": 30, "question": "한계비용이 뭐예요?", "answer": "추가로 드는 비용이에요 [S1].", "sources": [{"label": "0:30", "text": "한계비용은 추가 비용"}]}


def test_thumbs_down_goes_to_the_review_queue_once_and_counts(c):
    assert c.post("/feedback", json={**BODY, "verdict": "down"}).json() == {"ok": True, "queued": True}
    assert c.post("/feedback", json={**BODY, "verdict": "down"}).json()["queued"] is False        # 같은 질문은 한 번만 올린다
    assert c.post("/feedback", json={**BODY, "verdict": "up"}).json()["queued"] is False
    rv = c.get("/reviews", params={"video_id": "v1"}).json()
    assert rv["count"] == 1 and rv["items"][0]["question"] == "한계비용이 뭐예요?" and rv["items"][0]["sources"][0]["label"] == "0:30"
    assert corpus.feedback_counts("v1") == {"up": 1, "down": 2, "total": 3}
    ins = c.get("/insights", params={"video_id": "v1", "light": "true"}).json()
    assert ins["helpful"] == {"up": 1, "down": 2, "total": 3}


def test_personal_data_in_a_thumbs_down_question_is_masked_before_it_is_stored(c):
    c.post("/feedback", json={**BODY, "question": "제 학번은 20201234 인데 한계비용이 뭐예요?", "verdict": "down"})
    q = c.get("/reviews", params={"video_id": "v1"}).json()["items"][0]["question"]
    assert "20201234" not in q


def test_a_confirmed_question_is_not_queued_again_and_input_is_validated(c):
    c.post("/feedback", json={**BODY, "verdict": "down"})
    rid = c.get("/reviews", params={"video_id": "v1"}).json()["items"][0]["id"]
    c.post(f"/reviews/{rid}", json={"verdict": "ok"})
    assert c.post("/feedback", json={**BODY, "verdict": "down"}).json()["queued"] is False
    assert c.post("/feedback", json={**BODY, "verdict": "meh"}).status_code == 422
    assert c.post("/feedback", content='{"video_id":"v1","t":NaN,"verdict":"up","question":"q","answer":"a"}', headers={"Content-Type": "application/json"}).status_code == 422
