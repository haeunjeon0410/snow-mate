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


def test_global_pdf_cap_applies_across_addresses(monkeypatch):
    """PDF 처리는 크레딧이 드는 일이라, 주소를 바꿔 가며 해도 전체 한도를 넘지 못한다."""
    from fastapi.testclient import TestClient
    from server import main
    main._hits.clear()
    codes = []
    for i in range(34):
        c = TestClient(main.app, client=(f"10.0.0.{i}", 5000))
        codes.append(c.post("/ingest/pdf?video_id=v1", content=b"x").status_code)
    assert codes.count(429) >= 4 and 429 not in codes[:30]              # 30번까지는 주소별 한도에 걸리지 않고, 그 뒤는 전체 한도에 막힌다
    main._hits.clear()


def test_orphan_upload_files_are_removed_at_startup(tmp_path, monkeypatch):
    from server import lecture, speech
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path)
    (tmp_path / "a.upload").write_bytes(b"1")
    (tmp_path / "b.upload").write_bytes(b"2")
    (tmp_path / "keep.txt").write_text("대본")
    assert lecture.cleanup_orphans() == 2 and [p.name for p in tmp_path.iterdir()] == ["keep.txt"]


def test_students_cannot_ingest_into_a_supplement_image_folder(tmp_path, monkeypatch):
    """보충 자료의 쪽 그림은 data/slides/sup-<영상>-<번호>에 있다. 같은 이름으로 PDF를 올리면 교수자가 올린 보충 자료의 그림이 바뀌었다 (11/26 검토)."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    main._hits.clear()
    import pymupdf
    doc = pymupdf.open(); doc.new_page().insert_text((72, 72), "가짜 쪽"); pdf = doc.tobytes()
    r = TestClient(app).post("/ingest/pdf?video_id=sup-v1-1", content=pdf, headers={"Content-Type": "application/pdf"})
    assert r.status_code == 400


def test_oversized_json_bodies_are_refused_before_parsing(tmp_path, monkeypatch):
    """한도(limited)는 본문을 다 읽고 해석한 뒤에 돈다: 아주 큰 JSON은 그 전에 413으로 막는다 (11/26 검토)."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    main._hits.clear()
    big = b'{"video_id": "v1", "t": 0, "question": "' + b"a" * (main.MAX_JSON_BYTES + 10) + b'"}'
    r = TestClient(app).post("/ask", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_posts_from_a_foreign_web_page_are_refused_but_the_extension_and_dashboard_pass(tmp_path, monkeypatch):
    """시연 모드에서는 이 PC의 요청이 교수자로 통한다: 열어 둔 다른 사이트가 몰래 보내는 POST는 막는다 (11/26 검토)."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    main._hits.clear()
    c = TestClient(app)
    body = {"video_id": "v1", "t": 0, "question": "질문"}
    assert c.post("/ask", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/ask", json=body, headers={"Origin": "chrome-extension://abcdefghijklmnop"}).status_code != 403
    assert c.post("/ask", json=body, headers={"Origin": "http://testserver"}).status_code != 403


def test_ipv6_clients_are_grouped_by_their_64_block():
    assert main._net("2001:db8:1:2:aaaa::1") == main._net("2001:db8:1:2:bbbb::9") == "2001:db8:1:2::/64"
    assert main._net("1.2.3.4") == "1.2.3.4"


def test_meta_from_students_only_fills_empty_fields(tmp_path):
    p = tmp_path / "m.db"
    corpus.set_meta("v9", course="c1", course_title=None, week=None, title="v9", path=p)
    assert corpus.set_meta("v9", course="c1", course_title="회계", week=3, path=p) is True          # 처음 알린 쪽이 몰랐던 주차·이름을 채운다
    assert corpus.set_meta("v9", course="c2", course_title="다른", week=9, path=p) is False         # 이미 적힌 것은 학생이 바꿀 수 없다
    m = corpus.get_meta("v9", p)
    assert (m["course"], m["course_title"], m["week"]) == ("c1", "회계", 3)
