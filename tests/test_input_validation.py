"""입력 검증: 살아 있는 서버를 두드려 찾은 500·502 (NaN 시점, 공백 질문, 깨진 PDF)."""
import pytest
from fastapi.testclient import TestClient

from server import config, main
from server.main import app


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    main._hits.clear()
    return TestClient(app)


@pytest.mark.parametrize("t", ["NaN", "Infinity", "-1", "1e308", "86401"])
def test_odd_times_are_rejected_not_500(c, t):
    for path, body in [("/ask", '{"video_id":"v1","t":%s,"question":"재귀"}'), ("/ask/stream", '{"video_id":"v1","t":%s,"question":"재귀"}'),
                       ("/qna/draft", '{"video_id":"v1","t":%s,"question":"재귀"}'), ("/forward", '{"video_id":"v1","t":%s,"text":"재귀"}')]:
        r = c.post(path, content=body % t, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, (path, t, r.status_code)


@pytest.mark.parametrize("q", ["   ", "\n\t", ""])
def test_blank_questions_are_rejected_before_any_model_call(c, q):
    for path, key in [("/ask", "question"), ("/ask/stream", "question"), ("/ask/warm", "question"), ("/qna/draft", "question"), ("/forward", "text")]:
        r = c.post(path, json={"video_id": "v1", "t": 5, key: q})
        assert r.status_code == 422, (path, r.status_code)


def test_a_broken_pdf_is_a_400_not_a_500(c):
    r = c.post("/ingest/pdf?video_id=brokenpdf1", content=b"%PDF-1.4 garbage", headers={"Content-Type": "application/pdf"})
    assert r.status_code == 400
