"""크레딧이 새던 곳을 막은 것들 (11/20 점검): 교수자가 안 볼 때의 미리 계산, 같은 글의 마스킹·글 다듬기·이미지 읽기 되풀이."""
import threading

import pytest

from server import gateway, privacy, qna, report, vision


def test_precompute_runs_only_while_an_instructor_is_around(monkeypatch):
    started = []
    monkeypatch.setattr(report, "warm", lambda vid: started.append(vid))
    report._timers.clear()
    monkeypatch.setattr(report, "_demo_on", lambda: False)
    monkeypatch.setattr(report, "_last_instructor", 0.0)
    report.warm_later("v1", delay=0.01)
    assert report._timers == {}                                   # 교수자가 온 적이 없으면 타이머도 만들지 않는다
    report.touch()
    report.warm_later("v1", delay=0.01)
    assert "v1" in report._timers
    report._timers["v1"].join(1)
    assert started == ["v1"]
    monkeypatch.setattr(report, "_last_instructor", report._last_instructor - report.WARM_ACTIVE_SEC - 5)
    report.warm_later("v2", delay=0.01)
    assert "v2" not in report._timers                              # 오래 안 쓰이면 다시 멈춘다


def test_demo_mode_precomputes_right_after_a_question_without_an_instructor(monkeypatch):
    started = []
    monkeypatch.setattr(report, "warm", lambda vid: started.append(vid))
    report._timers.clear()
    monkeypatch.setattr(report, "_last_instructor", 0.0)
    monkeypatch.setattr(report, "_demo_on", lambda: True)
    monkeypatch.setattr(report, "DEMO_WARM_DELAY", 0.01)
    report.warm_later("v3")                                       # 기본 30초가 아니라 시연용 짧은 기다림을 쓴다
    assert "v3" in report._timers
    report._timers["v3"].join(1)
    assert started == ["v3"]


def test_instructor_requests_mark_the_dashboard_as_in_use(monkeypatch):
    from fastapi.testclient import TestClient
    from server import config
    from server.main import app
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    monkeypatch.setattr(report, "_last_instructor", 0.0)
    assert TestClient(app).get("/videos").status_code == 200
    assert report._instructor_active()


def test_the_same_risky_question_is_masked_by_the_paid_guard_only_once(monkeypatch):
    privacy._guard_cache.clear()
    calls = []
    monkeypatch.setattr(gateway, "guard", lambda texts: (calls.append(1), ["[학번]이에요"])[1])
    a = privacy.mask_question("제 학번은 20201234 이에요 알려주세요 1234567")
    b = privacy.mask_question("제 학번은 20201234 이에요 알려주세요 1234567")      # 질문 기록과 교수자 판정이 각각 가린다
    assert a["text"] == b["text"] and len(calls) == 1


def test_board_post_polish_is_remembered_but_failures_are_not(monkeypatch):
    qna._polish_cache.clear()
    calls = []
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (calls.append(1), "코르티졸이 무엇인가요?\n코르티졸의 정의")[1])
    first = qna.polish("코르티졸 이 뭐야")
    assert qna.polish("코르티졸   이 뭐야") == first and len(calls) == 1
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (_ for _ in ()).throw(gateway.GatewayError("down")))
    assert qna.polish("전혀 다른 질문이에요")[0] == "전혀 다른 질문이에요"                # 실패하면 원문
    assert "전혀 다른 질문이에요" not in qna._polish_cache


def test_an_unreadable_picture_page_is_not_sent_to_the_image_model_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "CACHE_DIR", tmp_path)
    calls = []
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (calls.append(1), "")[1])
    assert vision.describe_page(b"png-bytes") == "" and vision.describe_page(b"png-bytes") == ""
    assert len(calls) == 1


def test_a_pdf_without_readable_text_is_remembered_by_its_hash(tmp_path, monkeypatch):
    import pymupdf
    from server import corpus, ingest
    db = tmp_path / "t.db"
    corpus.save_chunks("v1", "제목", "speech", [{"kind": "speech", "start": 0.0, "end": 5.0, "text": "안녕하세요 오늘 수업"}], __import__("numpy").ones((1, 4), dtype="float32"), db)
    d = pymupdf.open()
    d.new_page()
    data = d.tobytes()
    out1 = ingest.ingest_pdf_bytes("v1", "t", data, db_path=db, describe=lambda png: "")
    assert out1["status"] == "empty"
    out2 = ingest.ingest_pdf_bytes("v1", "t", data, db_path=db, describe=lambda png: pytest.fail("같은 파일을 다시 읽었다"))
    assert out2["status"] == "unchanged"


def test_no_fake_questions_are_generated_for_course_pdfs_and_old_ones_are_purged(tmp_path, monkeypatch):
    from server import corpus, demo_seed
    monkeypatch.setenv("DEMO_SEED", "1")
    db = tmp_path / "t.db"
    corpus.seed_questions("pdf-1-99", [{"t": 1.0, "text": "가짜", "outcome": "answered", "day": "2026-11-01"}], db)
    corpus.log_question("pdf-1-99", 2.0, "진짜 질문", "answered", 0.5, "2026-11-01", db)          # synthetic=0은 건드리지 않는다
    assert demo_seed.maybe("pdf-1-99", chat=lambda m: pytest.fail("자료 pdf에 모델을 불렀다"), db_path=db) is False
    t = threading.Thread(target=lambda: None)
    t.start()
    demo_seed.sweep(db)
    for _ in range(50):
        with corpus.connect(db) as con:
            n = con.execute("SELECT COUNT(*) FROM questions WHERE video_id='pdf-1-99' AND synthetic=1").fetchone()[0]
        if n == 0:
            break
        threading.Event().wait(0.1)
    assert n == 0
    with corpus.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM questions WHERE video_id='pdf-1-99' AND synthetic=0").fetchone()[0] == 1


def test_original_lecture_file_is_kept_and_filled_in_later_without_rereading(tmp_path):
    """보충 자료를 그 자료 모양 그대로 만들려고 원본을 보관한다. 예전에 받아 원본이 없는 자료는 같은 파일이 다시 올 때 원본만 채운다 (모델 호출 없음, ADR-0044)."""
    import numpy as np
    import pymupdf
    from server import corpus, ingest
    db = tmp_path / "s.db"
    corpus.save_chunks("v9", "제목", "speech", [{"kind": "speech", "start": 0.0, "end": 5.0, "text": "안녕하세요 오늘 수업"}], np.ones((1, 4), dtype="float32"), db)
    d = pymupdf.open(); d.new_page(); data = d.tobytes(); d.close()                  # 글이 없는 PDF도 해시는 남는다 (모델 호출 없이 끝나는 길)
    ingest.ingest_pdf_bytes("v9", "t", data, db_path=db, describe=lambda png: "")
    src = ingest.source_path("v9")
    assert src is not None and src.read_bytes() == data and src.suffix == ".pdf"
    src.unlink()
    out = ingest.ingest_pdf_bytes("v9", "t", data, db_path=db, describe=lambda png: pytest.fail("같은 파일을 다시 읽었다"))
    assert out["status"] == "unchanged" and ingest.source_path("v9").read_bytes() == data


def test_precompute_builds_only_the_topics_not_the_report(monkeypatch):
    """리포트·제안은 「PDF 저장」에서만 쓰인다. 질문이 바뀔 때마다 미리 만들면(약 0.87크레딧) 거의 다 버려졌다 (11/26 검토)."""
    from server import insights, report
    calls = []
    monkeypatch.setattr(insights, "insights", lambda v: calls.append("insights"))
    monkeypatch.setattr(report, "report", lambda v: calls.append("report"))
    monkeypatch.setattr(report, "suggestions", lambda v: calls.append("suggestions"))
    report.warm("v1")
    assert calls == ["insights"]


def test_topic_names_from_a_failed_merge_are_not_stored(tmp_path, monkeypatch):
    """묶음 이름 모델이 실패하면 질문 글 조각을 이름으로 쓴다. 이것을 저장하면 리포트·돌아보기·학기말에 질문 조각이 주제로 남았다."""
    from conftest import fake_embed
    from server import config, corpus, gateway, insights
    db = tmp_path / "t.db"
    monkeypatch.setattr(config, "DB_PATH", db)
    corpus.save_chunks("v1", "강의", "speech", [{"text": "한계비용", "start": 0.0, "end": 60.0}], fake_embed(["한계비용"]), db)
    for q in ("한계비용이 뭐예요", "한계 비용 정의", "독점 기업은 왜 가격을 정하나요"):
        corpus.log_question("v1", 10.0, q, "answered", 0.9, "2026-11-26", db)
    monkeypatch.setattr(gateway, "embed", lambda t, model=None: fake_embed(t))
    def boom(*a, **k):
        raise gateway.GatewayError("down")
    monkeypatch.setattr(gateway, "chat", boom)
    monkeypatch.setattr(insights, "_tidy_out", lambda out, db_path=None: None)          # 질문 정돈은 성공한 것으로 둔다 (묶음 이름 실패만 본다)
    monkeypatch.setattr(insights, "_partial", {})
    monkeypatch.setattr(insights, "_result_cache", {})
    out = insights.insights("v1", db_path=db)
    assert out["clusters"] and corpus.cache_get(insights.cache_key("v1", db), db) is None
