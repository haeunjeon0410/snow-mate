"""강의 준비 상태와 올리기: 실제 받아쓰기는 가짜로 바꿔 키 없이 시험한다 (처리 본체는 test_speech.py)."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, gateway, lecture, speech
from server.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "lec.db")
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "test-key")
    monkeypatch.setattr(lecture, "_jobs", {})
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    from server import main
    main._hits.clear()
    return TestClient(app, headers={"X-Snowmate-Key": "test-key"})


def fake_prepare(stages=(("extract", 1, 1), ("transcribe", 2, 4), ("index", 1, 1)), stats=None, error=None):
    def run(video_id, title, src, *, progress=None, **kw):
        for s in stages:
            progress(*s)
        if error:
            raise error
        return stats or {"chunks": 3, "credits": 1.5}
    return run


def body(size=10):
    return {"filename": "algo.mp4", "size": size, "consent": True}


def wait_for(client, vid, states, timeout=20, stage=None):
    end = time.time() + timeout
    while time.time() < end:
        s = client.get(f"/lecture/{vid}/status").json()
        if s["state"] in states and (stage is None or s["stage"] == stage):          # 단계까지 기다린다: running은 음성 추출 단계에서도 이미 참이다
            return s
        time.sleep(0.02)
    raise AssertionError(f"기다린 상태가 오지 않았어요: {s}")


def test_unknown_video_is_idle(client):
    s = client.get("/lecture/nothing/status").json()
    assert s["state"] == "idle" and s["progress"] == 0 and s["simulated"] is False


def test_prepare_needs_consent_and_instructor_key(client):
    assert client.post("/lecture/v1/prepare", json={**body(), "consent": False}).status_code == 400
    assert TestClient(app).post("/lecture/v1/prepare", json=body()).status_code == 401
    assert TestClient(app).put("/lecture/v1/upload?offset=0", content=b"x").status_code == 401
    assert client.get("/lecture/v1/status").json()["state"] == "idle"       # 거절된 요청은 아무것도 시작하지 않는다


def test_status_is_open_to_students(client):
    assert TestClient(app).get("/lecture/v1/status").status_code == 200


def test_prepare_rejects_bad_size(client):
    assert client.post("/lecture/v1/prepare", json=body(0)).status_code == 400
    assert client.post("/lecture/v1/prepare", json=body(lecture.MAX_UPLOAD + 1)).status_code == 400


def test_upload_in_pieces_then_process_to_ready(client, monkeypatch):
    monkeypatch.setattr(speech, "prepare", fake_prepare())
    r = client.post("/lecture/v1/prepare", json=body(10))
    assert r.status_code == 202 and r.json()["state"] == "running" and r.json()["stage"] == "upload" and r.json()["progress"] == 0
    r = client.put("/lecture/v1/upload?offset=0", content=b"01234")
    assert r.status_code == 200 and r.json()["stage"] == "upload" and 0 < r.json()["progress"] < 0.15
    assert client.put("/lecture/v1/upload?offset=5", content=b"56789").status_code == 200
    s = wait_for(client, "v1", {"ready", "error"})
    assert s["state"] == "ready" and s["progress"] == 1.0 and s["stats"]["chunks"] == 3 and s["simulated"] is False
    assert not (speech.RAW_DIR / "v1.upload").exists()                       # 받은 원본은 처리 뒤에 지운다


def test_upload_order_and_size_are_checked(client):
    client.post("/lecture/v1/prepare", json=body(10))
    assert client.put("/lecture/v1/upload?offset=3", content=b"abc").status_code == 409      # 순서가 어긋남
    assert client.put("/lecture/v1/upload?offset=0", content=b"x" * 11).status_code == 409     # 약속한 크기를 넘음
    assert client.put("/lecture/v1/upload?offset=0", content=b"").status_code == 409
    assert client.put("/lecture/none/upload?offset=0", content=b"a").status_code == 409        # 시작하지 않은 영상


def test_new_prepare_restarts_an_unfinished_upload(client):
    client.post("/lecture/v1/prepare", json=body(10))
    client.put("/lecture/v1/upload?offset=0", content=b"01234")
    r = client.post("/lecture/v1/prepare", json=body(10))                     # 올리다 끊겼다면 처음부터 다시
    assert r.status_code == 202 and r.json()["progress"] == 0
    assert client.put("/lecture/v1/upload?offset=0", content=b"01234").status_code == 200
    assert client.post("/lecture/v1/reset").json()["state"] == "idle"          # 올리다 만 것은 치울 수 있다
    assert not (speech.RAW_DIR / "v1.upload").exists()


def test_prepare_and_reset_are_refused_while_processing(client, monkeypatch):
    import threading
    gate = threading.Event()

    def slow(video_id, title, src, *, progress=None, **kw):
        progress("transcribe", 1, 4)
        gate.wait(5)
        return {"chunks": 1}
    monkeypatch.setattr(speech, "prepare", slow)
    client.post("/lecture/v1/prepare", json=body(4))
    client.put("/lecture/v1/upload?offset=0", content=b"abcd")
    s = wait_for(client, "v1", {"running"}, stage="transcribe")
    assert s["stage"] == "transcribe" and "1/4" in s["stage_label"]
    assert client.post("/lecture/v1/prepare", json=body(4)).status_code == 409
    assert client.post("/lecture/v1/reset").status_code == 409
    gate.set()
    assert wait_for(client, "v1", {"ready", "error"})["state"] == "ready"


def test_pipeline_error_is_reported_without_leaking_internals(client, monkeypatch):
    monkeypatch.setattr(speech, "prepare", fake_prepare(error=speech.PipelineError("받아쓰기에 실패한 구간이 너무 많아요")))
    client.post("/lecture/v1/prepare", json=body(4))
    client.put("/lecture/v1/upload?offset=0", content=b"abcd")
    s = wait_for(client, "v1", {"error", "ready"})
    assert s["state"] == "error" and "너무 많아요" in s["error"]
    assert client.post("/lecture/v1/reset").json()["state"] == "idle"          # 실패는 치우고 다시 할 수 있다
    assert client.post("/lecture/v1/prepare", json=body(4)).status_code == 202


def test_unexpected_error_hides_details(client, monkeypatch):
    monkeypatch.setattr(speech, "prepare", fake_prepare(error=KeyError("secret-internal")))
    client.post("/lecture/v1/prepare", json=body(4))
    client.put("/lecture/v1/upload?offset=0", content=b"abcd")
    s = wait_for(client, "v1", {"error", "ready"})
    assert s["state"] == "error" and "secret-internal" not in s["error"]


def test_real_speech_chunks_mean_ready(client):
    segs = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": "한계비용 은 추가 로 드는 비용 이다 %d" % i} for i in range(12)]
    client.post("/ingest", json={"video_id": "v2", "title": "t", "segments": segs})
    s = client.get("/lecture/v2/status").json()
    assert s["state"] == "ready" and s["simulated"] is False and s["speech"] >= 1


def test_bad_video_id_is_rejected(client):
    assert client.get("/lecture/a b/status").status_code in (404, 422)


def test_status_gives_the_file_name_and_error_text_only_to_the_instructor(client):
    lecture._jobs["v9"] = {"state": "error", "stage": "transcribe", "done": 0, "total": 1, "filename": "홍길동_3주차.mp4", "path": None, "error": "받아쓰기 실패", "stats": None}
    mine = client.get("/lecture/v9/status").json()
    assert mine["state"] == "error" and mine["filename"] == "홍길동_3주차.mp4" and mine["error"] == "받아쓰기 실패"
    theirs = TestClient(app).get("/lecture/v9/status").json()                          # 접근 코드 없이 (학생 화면)
    assert theirs["state"] == "error" and "filename" not in theirs and "error" not in theirs and "stats" not in theirs
