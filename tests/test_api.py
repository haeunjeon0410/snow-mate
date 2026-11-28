"""HTTP 계층을 키 없이 시험한다: 게이트웨이 호출만 가짜로 바꾼다."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, gateway
from server.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    from server import slides as _slides
    monkeypatch.setattr(_slides, "IMAGE_DIR", tmp_path / "slides")        # 시험이 실제 data/slides를 건드리지 않게
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=700, info=None: "한계비용은 추가로 드는 비용이에요 [S1].")
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "test-key")
    from server import main
    main._hits.clear()                                   # 사용 한도가 시험끼리 영향을 주지 않게
    return TestClient(app, headers={"X-Snowmate-Key": "test-key"})


SEGS = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": "한계비용 은 추가 로 드는 비용 이다 %d" % i} for i in range(12)]


def test_ingest_then_ask(client):
    r = client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    assert r.status_code == 200 and r.json()["chunks"] >= 2
    r = client.post("/ask", json={"video_id": "yt1", "t": 30, "question": "한계비용 이 뭐야"})
    body = r.json()
    assert r.status_code == 200 and body["insufficient"] is False
    assert body["sources"] and body["sources"][0]["id"] == 1


def test_ask_unknown_video_is_404(client):
    r = client.post("/ask", json={"video_id": "none", "t": 0, "question": "q"})
    assert r.status_code == 404


def test_ask_rejects_empty_or_too_long_question(client):
    assert client.post("/ask", json={"video_id": "a", "t": 0, "question": ""}).status_code == 422
    assert client.post("/ask", json={"video_id": "a", "t": 0, "question": "가" * 501}).status_code == 422


def test_ingest_rejects_empty_transcript(client):
    r = client.post("/ingest", json={"video_id": "x", "title": "", "segments": [{"start": 0, "end": 1, "text": " "}]})
    assert r.status_code == 400


def _events(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.split("\n"))
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_ask_stream_sends_deltas_then_done(client, monkeypatch):
    monkeypatch.setattr(gateway, "chat_stream", lambda messages, max_tokens=700, info=None: iter(["한계비용은 ", "추가 비용이에요 [S1]."]))
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    r = client.post("/ask/stream", json={"video_id": "yt1", "t": 30, "question": "한계비용 이 뭐야"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = _events(r.text)
    assert [k for k, _ in ev] == ["delta", "delta", "done"]
    assert ev[0][1] == {"t": "한계비용은 "} and ev[-1][1]["sources"][0]["id"] == 1


def test_ask_stream_unknown_video_is_an_error_event(client):
    ev = _events(client.post("/ask/stream", json={"video_id": "none", "t": 0, "question": "q"}).text)
    assert ev == [("error", {"status": 404, "error": "이 영상의 강의 맥락이 아직 없습니다"})]


def test_ask_accepts_a_follow_up_mode_and_history_and_rejects_unknown_modes(client):
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    ok = client.post("/ask", json={"video_id": "yt1", "t": 30, "question": "한계비용 이 뭐야", "mode": "steps",
                                   "history": [{"q": "한계비용 이 뭐야", "a": "추가 비용이에요"}]})
    assert ok.status_code == 200 and ok.json()["insufficient"] is False
    assert client.post("/ask", json={"video_id": "yt1", "t": 30, "question": "q", "mode": "bogus"}).status_code == 422
    too_long = [{"q": "a", "a": "b"}] * 3
    assert client.post("/ask", json={"video_id": "yt1", "t": 30, "question": "q", "history": too_long}).status_code == 422


def test_forward_stores_only_masked_text_and_lists_it(client, monkeypatch):
    monkeypatch.setattr(gateway, "guard", lambda texts: [t.replace("010-1234-5678", "[전화번호]") for t in texts])
    assert client.post("/forward", json={"video_id": "yt1", "t": 125, "text": "질문"}).status_code == 404          # 서버가 모르는 영상에는 쌓지 않는다
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    r = client.post("/forward", json={"video_id": "yt1", "t": 125, "text": "교수님 질문이 있어요. 연락처 010-1234-5678 저는 김하나입니다"})
    assert r.status_code == 200
    items = client.get("/forwards", params={"video_id": "yt1"}).json()["items"]
    assert len(items) == 1 and items[0]["t"] == 125
    assert "010-1234-5678" not in items[0]["text"] and "[전화" in items[0]["text"] and "김하나" not in items[0]["text"]


def test_forward_is_refused_and_nothing_is_stored_when_masking_is_unavailable(client, monkeypatch):
    def down(texts):
        raise gateway.GatewayError("down")
    monkeypatch.setattr(gateway, "guard", down)
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    r = client.post("/forward", json={"video_id": "yt1", "t": 1, "text": "질문 있어요. 연락처 010-1234-5678"})        # 식별자 모양이 있어 /guard가 필요한 질문
    assert r.status_code == 503
    assert client.get("/forwards", params={"video_id": "yt1"}).json()["items"] == []


def test_insights_endpoint_returns_counts_and_a_heatmap(client, monkeypatch):
    from server import corpus
    corpus.seed_questions("yt1", [{"t": 65.0, "text": "한계비용 이 뭐예요", "outcome": "answered", "day": "2026-11-10"}] * 4)
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=700: "[]")
    body = client.get("/insights", params={"video_id": "yt1"}).json()
    assert body["total"] == 4 and body["heatmap"] == [{"start": 60, "count": 4, "samples": ["한계비용 이 뭐예요"]}]
    assert body["clusters"] and body["clusters"][0]["size"] == 4


def test_videos_list_and_dashboard_page_are_served(client):
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    items = client.get("/videos").json()["items"]
    assert items[0]["video_id"] == "yt1" and items[0]["title"] == "경제학" and items[0]["questions"] == 0
    page = client.get("/dashboard")
    assert page.status_code == 200 and "학생 질문 리포트" in page.text
    assert client.get("/ext/dashboard.js").status_code == 200


def _pdf_bytes(text="Marginal cost is the extra cost of one more unit of output in a market"):
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def test_pdf_upload_ingests_once_and_skips_the_same_file(client, monkeypatch):
    from server import vision
    calls = []
    monkeypatch.setattr(vision, "describe_page", lambda png: calls.append(1) or "")
    pdf = _pdf_bytes()
    first = client.post("/ingest/pdf", params={"video_id": "yt9", "title": "경제학 1주"}, content=pdf, headers={"Content-Type": "application/pdf"}).json()
    assert first["status"] == "ingested" and first["slides"] == 1 and first["ready"] is True
    again = client.post("/ingest/pdf", params={"video_id": "yt9", "title": "경제학 1주"}, content=pdf, headers={"Content-Type": "application/pdf"}).json()
    assert again["status"] == "unchanged"
    status = client.get("/materials/status", params={"video_id": "yt9"}).json()
    assert status["ready"] and status["slides"] == 1 and status["title"] == "경제학 1주"
    changed = client.post("/ingest/pdf", params={"video_id": "yt9"}, content=_pdf_bytes("Monopoly sets the price itself because it is the only seller in the market"),
                          headers={"Content-Type": "application/pdf"}).json()
    assert changed["status"] == "ingested"


def test_upload_rejects_things_that_are_not_pdfs_and_unknown_videos_are_not_ready(client):
    assert client.post("/ingest/pdf", params={"video_id": "x"}, content=b"hello").status_code == 400
    assert client.get("/materials/status", params={"video_id": "nope"}).json() == {"video_id": "nope", "known": False, "title": None, "slides": 0, "speech": 0, "ready": False, "course": None, "source": False}


def test_instructor_routes_need_the_access_code_but_the_student_ones_do_not(client, monkeypatch):
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    anon = TestClient(app)
    wrong = TestClient(app, headers={"X-Snowmate-Key": "nope"})
    for c in (anon, wrong):
        assert c.get("/videos").status_code == 401
        assert c.get("/insights", params={"video_id": "yt1"}).status_code == 401
        assert c.get("/forwards", params={"video_id": "yt1"}).status_code == 401
        assert c.get("/suggestions", params={"video_id": "yt1"}).status_code == 401
        assert c.post("/report", json={"video_id": "yt1"}).status_code == 401
        assert c.post("/ingest", json={"video_id": "z", "segments": SEGS}).status_code == 401
    assert anon.post("/ask", json={"video_id": "yt1", "t": 30, "question": "한계비용 이 뭐야"}).status_code == 200      # 학생 질문창은 열려 있다
    assert anon.get("/materials/status", params={"video_id": "yt1"}).status_code == 200


def test_instructor_routes_are_closed_when_no_code_is_configured_outside_dev(client, monkeypatch):
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "")
    monkeypatch.setattr(config, "DEV", False)
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", False)
    assert client.get("/videos").status_code == 503
    monkeypatch.setattr(config, "DEV", True)
    assert client.get("/videos").status_code == 200
    monkeypatch.setattr(config, "DEV", False)
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)               # 내 PC 시연: 코드 없이 열린다
    assert client.get("/videos").status_code == 200


def test_a_student_can_add_lecture_slides_once_but_cannot_overwrite_them(client, monkeypatch):
    from server import vision
    monkeypatch.setattr(vision, "describe_page", lambda png: "")
    pdf_headers = {"Content-Type": "application/pdf"}
    student = TestClient(app)
    first = student.post("/ingest/pdf", params={"video_id": "yt7"}, content=_pdf_bytes(), headers=pdf_headers).json()
    assert first["status"] == "ingested"
    evil = student.post("/ingest/pdf", params={"video_id": "yt7", "force": True},
                        content=_pdf_bytes("Totally different content that should never replace the lecture"), headers=pdf_headers).json()
    assert evil["status"] == "exists"                                       # 덮어쓰지 못한다
    assert client.get("/materials/status", params={"video_id": "yt7"}).json()["slides"] == 1
    changed = client.post("/ingest/pdf", params={"video_id": "yt7"}, content=_pdf_bytes("Monopoly sets the price itself because it is the only seller in the market"), headers=pdf_headers).json()
    assert changed["status"] == "ingested"                                  # 교수자(접근 코드)는 바꿀 수 있다


def test_bad_video_ids_are_rejected_and_cors_is_not_open(client):
    assert client.get("/materials/status", params={"video_id": "../etc"}).status_code == 422
    assert client.post("/ask", json={"video_id": "a b", "t": 1, "question": "q"}).status_code == 422
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_one_client_cannot_use_up_the_ask_limit_for_everyone(client, monkeypatch):
    from server import main
    main._hits.clear()
    client.post("/ingest", json={"video_id": "yt1", "title": "경제학", "segments": SEGS})
    codes = [client.post("/ask", json={"video_id": "yt1", "t": 30, "question": "한계비용 이 뭐야"}).status_code for _ in range(32)]
    assert codes[:30] == [200] * 30 and codes[30:] == [429, 429]
    main._hits.clear()


def test_slide_page_images_are_saved_on_upload_and_served(client, monkeypatch):
    from server import vision
    monkeypatch.setattr(vision, "describe_page", lambda png: "")
    client.post("/ingest/pdf", params={"video_id": "yt5"}, content=_pdf_bytes(), headers={"Content-Type": "application/pdf"})
    r = client.get("/slides/yt5/1")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == bytes([0xFF, 0xD8])
    assert client.get("/slides/yt5/2").status_code == 404
    assert client.get("/slides/yt5").json() == {"pages": 1, "title": None}          # 영상 기록이 없으면 이름 없이 쪽수만
    client.post("/ingest", json={"video_id": "yt5", "title": "5주차 수요와 공급", "segments": SEGS})
    assert client.get("/slides/yt5").json()["title"] == "5주차 수요와 공급"
    assert client.get("/slides/yt5/0").status_code == 422
    assert client.get("/slides/..%2Fx/1").status_code in (404, 422)


def test_supplement_evidence_opens_the_slide_page_or_the_speech_at_that_time(client, monkeypatch):
    """보충 자료 항목의 근거 알약을 누르면: 「1쪽」은 그 쪽 그림, 「0:35」는 그 시점의 교수님 설명 (교수자만)."""
    from server import vision
    monkeypatch.setattr(vision, "describe_page", lambda png: "")
    client.post("/ingest/pdf", params={"video_id": "yt6"}, content=_pdf_bytes(), headers={"Content-Type": "application/pdf"})
    client.post("/ingest", json={"video_id": "yt6", "title": "경제학", "segments": SEGS})
    r = client.get("/supplement/evidence", params={"video_id": "yt6", "src": "1쪽"}).json()
    assert r["kind"] == "slide" and r["image"].startswith("data:image/jpeg;base64,")
    r = client.get("/supplement/evidence", params={"video_id": "yt6", "src": "0:35"}).json()
    assert r["kind"] == "speech" and r["start"] <= 35 < r["end"] and "한계비용" in r["text"]
    assert client.get("/supplement/evidence", params={"video_id": "yt6", "src": "9쪽"}).status_code == 404
    assert client.get("/supplement/evidence", params={"video_id": "yt6", "src": "abc"}).status_code == 422
    assert client.get("/supplement/evidence", params={"video_id": "yt6", "src": "1쪽"}, headers={"X-Snowmate-Key": "", "X-Forwarded-For": "203.0.113.9"}).status_code in (401, 403)


def test_course_meta_is_set_once_and_shown_in_status(client):
    body = {"video_id": "meta1", "course": "123", "course_title": "현대인의 뇌질환", "week": 3, "title": "뇌질환 제3장"}
    assert client.post("/materials/meta", json=body, headers={"X-Snowmate-Key": ""}).json() == {"set": True}
    assert client.post("/materials/meta", json={**body, "course": "999"}, headers={"X-Snowmate-Key": ""}).json() == {"set": False}          # 학생이 다른 강좌로 옮길 수 없다
    assert client.get("/materials/status", params={"video_id": "meta1"}).json()["course"] == "123"
    assert client.post("/materials/meta", json={**body, "course": "../x"}).status_code == 422


def test_videos_endpoint_filters_by_course(client):
    for vid, course in (("va", "100"), ("vb", "200")):
        client.post("/ingest", json={"video_id": vid, "title": vid, "segments": SEGS})
        client.post("/materials/meta", json={"video_id": vid, "course": course, "course_title": f"강좌 {course}", "week": 2, "title": vid})
    assert [v["video_id"] for v in client.get("/videos", params={"course": "100"}).json()["items"]] == ["va"]
    assert {v["video_id"] for v in client.get("/videos").json()["items"]} == {"va", "vb"}
    assert client.get("/videos", params={"course": "../x"}).status_code == 422


def test_same_file_on_a_prepared_lecture_only_fills_in_the_original(client):
    """예전에 준비돼 원본이 없는 강의자료: 학생 확장이 같은 파일을 다시 보내면 원본만 보관하고, 다른 파일로는 아무것도 바꾸지 못한다 (ADR-0044)."""
    from server import ingest
    pdf = _pdf_bytes("Marginal cost is the cost of one more unit of output")
    assert client.post("/ingest/pdf", params={"video_id": "src1"}, content=pdf, headers={"Content-Type": "application/pdf"}).json()["status"] == "ingested"
    ingest.source_path("src1").unlink()
    student = {"Content-Type": "application/pdf", "X-Snowmate-Key": ""}                       # 학생 확장(교수자 코드 없음)
    other = client.post("/ingest/pdf", params={"video_id": "src1"}, content=_pdf_bytes("Something else entirely about monopoly pricing"), headers=student).json()
    assert other["status"] == "exists" and ingest.source_path("src1") is None
    same = client.post("/ingest/pdf", params={"video_id": "src1"}, content=pdf, headers=student).json()
    assert same["status"] == "exists" and ingest.source_path("src1").read_bytes() == pdf
