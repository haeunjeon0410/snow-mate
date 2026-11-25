"""답 판정과 교수자 「확인 필요」 (T62): 판정 이유, 판정 결정, 대기열(묶음·3개 제한), 교수자 결정, 틀린 질문 다시 안 쓰기. 모델은 가짜로 바꾼다."""
import pytest
from fastapi.testclient import TestClient

from server import config, corpus, review


def _run(db, q="질문", verdicts=("supported", "supported"), reason="sample"):
    it = iter(verdicts)
    return review.run("v", 10.0, q, "답이에요 [S1].", [{"label": "강의 0:00~1:00", "text": "근거 글"}], reason, db, ask=lambda m, a, e: next(it))


def test_wanted_only_for_dropped_weak_or_sampled_answers():
    hi = config.MIN_SIMILARITY + 0.3
    assert review.wanted(hi, ["1962"], rand=lambda: 0.99) == "dropped"
    assert review.wanted(config.MIN_SIMILARITY + 0.05, [], rand=lambda: 0.99) == "weak"
    assert review.wanted(hi, [], rand=lambda: 0.01) == "sample"
    assert review.wanted(hi, [], rand=lambda: 0.5) is None                # 대부분의 답은 모델을 부르지 않는다


def test_decide_escalates_only_on_unsupported_or_unanimous_partly():
    assert review.decide(["supported", "supported"]) == "ok"
    assert review.decide(["supported", "partly"]) == "ok"                    # 한 모델의 「일부만」은 올리지 않는다
    assert review.decide(["supported", "error"]) == "ok"                     # 게이트웨이 오류는 근거가 아니다
    assert review.decide(["supported", "unsupported"]) == "needs_check"
    assert review.decide(["partly", "partly"]) == "needs_check"
    assert review.decide(["unsupported", "error"]) == "needs_check"
    assert review.decide(["error", "error"]) == "skipped" and review.decide([]) == "skipped"


def test_queue_dedupes_limits_and_resolves(tmp_path):
    db = tmp_path / "r.db"
    assert _run(db, "통과한 질문") == "ok"
    for q in ("질문 A", "질문 A", "질문 B", "질문 C", "질문 D"):
        assert _run(db, q, ("supported", "unsupported")) == "needs_check"
    p = review.pending("v", db)
    assert p["count"] == 4 and len(p["items"]) == 3                       # 같은 질문은 하나, 한 번에 3개까지
    assert p["items"][0]["question"] == "질문 D" and p["items"][0]["sources"][0]["text"] == "근거 글"
    a = next(i for i in review.pending("v", db, limit=10)["items"] if i["question"] == "질문 A")
    assert review.resolve(a["id"], "ok", db) and review.pending("v", db, limit=10)["count"] == 3
    assert not review.is_rejected("v", "질문 A", db)


def test_wrong_verdict_blocks_the_same_question(tmp_path):
    db = tmp_path / "r.db"
    _run(db, "하노이 탑이 뭐예요?", ("unsupported", "partly"))
    rid = review.pending("v", db)["items"][0]["id"]
    assert review.resolve(rid, "wrong", db) and review.pending("v", db)["count"] == 0
    assert review.is_rejected("v", "  하노이 탑이   뭐예요? ", db) and not review.is_rejected("other", "하노이 탑이 뭐예요?", db)
    with pytest.raises(ValueError):
        review.resolve(rid, "maybe", db)
    assert review.resolve(999, "ok", db) is False


def test_consider_is_silent_in_tests_and_evals(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(review._pool, "submit", lambda f: called.append(f))
    out = {"insufficient": False, "answer": "답 [S1]", "sources": [{"id": 1, "label": "x"}]}
    review.consider("v", 1.0, "질문", out, [{"text": "근거"}], 0.0, ["1962"], db_path=tmp_path / "x.db")      # db_path가 있으면(시험) 하지 않는다
    monkeypatch.setenv("SNOWMATE_NO_RECORD", "1")
    review.consider("v", 1.0, "질문", out, [{"text": "근거"}], 0.0, ["1962"])                                  # 평가 중에는 하지 않는다
    assert called == []


def test_consider_submits_masked_question_and_full_source_text(monkeypatch, tmp_path):
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    monkeypatch.delenv("SNOWMATE_NO_WARM", raising=False)
    jobs, saved = [], []
    monkeypatch.setattr(review._pool, "submit", lambda f: jobs.append(f))
    monkeypatch.setattr(review, "run", lambda *a, **k: saved.append(a) or "ok")
    monkeypatch.setattr(review.privacy, "_cached_guard", lambda texts: texts)          # 실제 /guard(크레딧)를 부르지 않는다: 로컬 규칙이 이미 학번을 가렸다
    out = {"insufficient": False, "answer": "답 [S1]", "sources": [{"id": 1, "label": "강의 0:00~1:00"}]}
    review.consider("v", 5.0, "제 학번은 20201234 인데 이게 뭐예요?", out, [{"text": "아주 긴 근거 전체 글", "kind": "speech", "start": 0.0, "end": 60.0}], 0.1, [])
    assert len(jobs) == 1
    jobs[0]()
    video_id, t, q, ans, sources, reason = saved[0][:6]
    assert "20201234" not in q and sources == [{"label": "강의 0:00~1:00", "text": "아주 긴 근거 전체 글"}] and reason == "weak"


def test_api_requires_instructor_and_roundtrips(tmp_path, monkeypatch):
    from server.main import app
    db = tmp_path / "api.db"
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "k")
    _run(db, "질문", ("unsupported", "unsupported"))
    assert TestClient(app).get("/reviews?video_id=v").status_code == 401
    c = TestClient(app, headers={"X-Snowmate-Key": "k"})
    items = c.get("/reviews?video_id=v").json()
    assert items["count"] == 1
    rid = items["items"][0]["id"]
    assert c.post(f"/reviews/{rid}", json={"verdict": "wrong"}).status_code == 200
    assert c.post(f"/reviews/{rid}", json={"verdict": "nope"}).status_code == 422
    assert c.post("/reviews/999", json={"verdict": "ok"}).status_code == 404
    assert c.get("/reviews?video_id=v").json()["count"] == 0


def test_rejected_question_is_not_answered_again_and_unsupported_numbers_are_dropped(tmp_path, lecture):
    from conftest import fake_embed
    from server import ask as ask_mod
    db = tmp_path / "a.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    llm = lambda messages: "한계비용은 추가로 드는 비용이에요 [S1]. 이 개념은 1962년에 만들어졌어요 [S1]."
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db)
    assert "1962" not in r["answer"] and r["verified"]["dropped"] == ["1962"]          # 근거 밖 숫자가 든 문장만 빠진다
    review.run("v1", 60.0, "한계비용 이 뭐야", r["answer"], [{"label": "x", "text": "y"}], "dropped", db, ask=lambda m, a, e: "unsupported")
    review.resolve(review.pending("v1", db)["items"][0]["id"], "wrong", db)
    again = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: pytest.fail("틀렸다고 한 질문은 모델을 부르지 않는다"), db_path=db)
    assert again["insufficient"] is True


def test_source_labels_for_the_professor_card():
    assert review.source_label({"kind": "speech", "start": 2472.0, "end": 2530.9}) == "강의 41:12~42:10"
    assert review.source_label({"kind": "slide", "page": 7}) == "슬라이드 7쪽"
    assert review.source_label({"kind": "slide", "page": 3, "week": 5}) == "5주차 슬라이드 3쪽"


def test_judging_is_capped_per_hour(monkeypatch):
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    monkeypatch.delenv("SNOWMATE_NO_WARM", raising=False)
    jobs = []
    monkeypatch.setattr(review._pool, "submit", lambda f: jobs.append(f))
    monkeypatch.setattr(review, "_stamps", [])
    out = {"insufficient": False, "answer": "답 [S1]", "sources": [{"id": 1, "label": "x"}]}
    hit = [{"text": "근거", "kind": "slide", "page": 1}]
    for _ in range(review.MAX_JOBS_PER_HOUR + 20):
        review.consider("v", 1.0, "질문", out, hit, 0.0, ["1962"])
    assert len(jobs) == review.MAX_JOBS_PER_HOUR


def _vec(*xs):
    import numpy as np
    v = np.array(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


def test_wrong_verdict_also_blocks_a_close_paraphrase_but_not_a_different_question(tmp_path):
    db = tmp_path / "r.db"
    _run(db, "하노이 탑이 뭐예요?", ("unsupported", "partly"))
    rid = review.pending("v", db)["items"][0]["id"]
    assert review.resolve(rid, "wrong", db, embedder=lambda t: [_vec(1, 0, 0)])
    assert review.is_rejected("v", "하노이탑 문제가 뭔지 알려주세요", db, qvec=_vec(1, 0.1, 0))             # 글은 다르지만 벡터가 매우 가깝다
    assert not review.is_rejected("v", "하노이 탑 이동 횟수는?", db, qvec=_vec(1, 1, 0))                    # 같은 주제의 다른 질문은 막지 않는다
    assert not review.is_rejected("other", "하노이탑 문제가 뭔지 알려주세요", db, qvec=_vec(1, 0.1, 0))        # 다른 영상은 상관없다
    assert not review.is_rejected("v", "하노이탑 문제가 뭔지 알려주세요", db)                                # 벡터가 없으면 글이 같은 것만


def test_embedding_failure_still_resolves_and_blocks_the_same_text(tmp_path):
    db = tmp_path / "r.db"
    _run(db, "질문 X", ("unsupported", "unsupported"))
    rid = review.pending("v", db)["items"][0]["id"]

    def boom(t):
        raise RuntimeError("게이트웨이 오류")
    assert review.resolve(rid, "wrong", db, embedder=boom) and review.is_rejected("v", "질문 X", db)


def test_confirmed_question_is_not_queued_again(tmp_path):
    db = tmp_path / "r.db"
    _run(db, "질문 Y", ("unsupported", "unsupported"))
    review.resolve(review.pending("v", db)["items"][0]["id"], "ok", db)
    assert _run(db, " 질문  Y ", ("unsupported", "partly")) == "ok" and review.pending("v", db)["count"] == 0
    assert _run(db, "질문 Z", ("unsupported", "partly")) == "needs_check"                                   # 다른 질문은 그대로 올린다


def test_ask_blocks_a_paraphrase_of_a_rejected_question(tmp_path, lecture):
    from conftest import fake_embed
    from server import ask as ask_mod
    db = tmp_path / "a.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    review.run("v1", 60.0, "한계비용 이 뭐야", "답", [{"label": "x", "text": "y"}], "sample", db, ask=lambda m, a, e: "unsupported")
    review.resolve(review.pending("v1", db)["items"][0]["id"], "wrong", db, embedder=fake_embed)
    again = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야?!", embedder=fake_embed, llm=lambda m: pytest.fail("같은 뜻의 질문도 모델을 부르지 않는다"), db_path=db)
    assert again["insufficient"] is True


def test_an_answer_citing_a_supplement_can_be_sampled_without_breaking_the_answer(monkeypatch):
    """보충 자료 근거에는 시점(start)이 없다. 판정 표본으로 뽑히면 근거 이름을 짓다가 오류가 나 학생의 답이 「오류가 발생했습니다」로 바뀌었다 (11/26 검토)."""
    from server import review
    assert review.source_label({"kind": "supplement", "week": 3, "start": None, "page": None}) == "3주차 보충 자료"
    monkeypatch.delenv("SNOWMATE_NO_WARM", raising=False)
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    jobs, ran = [], []
    monkeypatch.setattr(review._pool, "submit", lambda fn: jobs.append(fn))
    monkeypatch.setattr(review, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(review.privacy, "mask_question", lambda q, guard=None: {"text": q})
    monkeypatch.setattr(review, "_stamps", [])
    hits = [{"kind": "supplement", "week": 3, "start": None, "end": None, "page": None, "text": "보충 자료 항목"}]
    out = {"answer": "보충 설명입니다 [S1].", "sources": [{"id": 1}], "insufficient": False}
    review.consider("v1", 10.0, "질문", out, hits, 0.9, ["x"], None, rand=lambda: 0.0)        # 아무것도 기다리지 않고 돌아온다
    assert len(jobs) == 1
    jobs[0]()
    assert ran and ran[0][4] == [{"label": "3주차 보충 자료", "text": "보충 자료 항목"}]
