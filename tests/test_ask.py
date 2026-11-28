import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus
from server.retrieve import retrieve


@pytest.fixture
def db(tmp_path, lecture):
    p = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


def test_retrieve_includes_chunk_at_question_time_and_matching_topic(lecture):
    chunks = corpus.chunk_segments(lecture)
    mat = fake_embed([c["text"] for c in chunks])
    q = fake_embed(["독점 기업 은 가격 을 정한다"])[0]
    r = retrieve(chunks, mat, q, t=100.0)
    wheres = {h["where"] for h in r["hits"]}
    assert "at_time" in wheres                                    # 지금 보는 구간은 항상 포함
    assert any(h["start"] >= 300 for h in r["hits"])              # 앞 구간을 보고 있어도 영상 전체에서 보충
    assert [h["start"] for h in r["hits"]] == sorted(h["start"] for h in r["hits"])


def test_retrieve_counts_narrow_evidence_but_keep_the_question_time(lecture):
    chunks = corpus.chunk_segments(lecture)
    mat = fake_embed([c["text"] for c in chunks])
    q = fake_embed(["독점 기업 은 가격 을 정한다"])[0]
    wide = retrieve(chunks, mat, q, t=100.0, k_near=3, k_global=2)
    narrow = retrieve(chunks, mat, q, t=100.0, k_near=1, k_global=1)
    assert len(narrow["hits"]) <= len(wide["hits"])
    assert narrow["best"] == wide["best"]                          # 영상 전체에서 하나는 남기므로 「근거 없음」 판단에 쓰는 최고 유사도는 같다
    assert "at_time" in {h["where"] for h in narrow["hits"]}       # 아무리 좁혀도 지금 보는 구간은 남긴다


def test_answer_cites_only_sources_actually_used(db):
    def llm(messages):
        assert "[S1]" in messages[1]["content"]
        return "한계비용은 추가로 드는 비용이에요 [S1]."
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db)
    assert r["insufficient"] is False and r["cited"] is True
    assert [s["id"] for s in r["sources"]] == [1]
    assert r["sources"][0]["label"].count(":") == 1


def test_no_evidence_skips_llm_and_drafts_a_question_for_the_professor(db):
    def llm(messages):
        raise AssertionError("근거가 없으면 LLM을 부르면 안 된다")
    r = ask_mod.ask("v1", 125.0, "zzzz qqqq", embedder=fake_embed, llm=llm, db_path=db)
    assert r["insufficient"] is True and r["sources"] == []
    assert "2:05" in r["draft"] and "zzzz qqqq" in r["draft"]


def test_unknown_video_raises(db):
    with pytest.raises(LookupError):
        ask_mod.ask("nope", 0, "q", embedder=fake_embed, llm=lambda m: "", db_path=db)


def test_answer_without_citation_is_flagged(db):
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "모르겠어요", db_path=db)
    assert r["cited"] is False and r["sources"] == []


def test_slides_only_lecture_answers_with_page_citation(tmp_path):
    """영상 파일을 받기 전에는 강의자료만 있다. 그래도 쪽수로 인용하며 답해야 한다."""
    db = tmp_path / "s.db"
    pages = [{"kind": "slide", "page": 3, "text": "한계비용 은 한 단위 더 만들 때 드는 비용 이다"},
             {"kind": "slide", "page": 4, "text": "독점 기업 은 가격 을 직접 정한다"}]
    corpus.save_chunks("v2", "슬라이드", "slide", pages, fake_embed([p["text"] for p in pages]), db)
    r = ask_mod.ask("v2", 500.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "추가로 드는 비용이에요 [S1].", db_path=db)
    assert r["insufficient"] is False
    assert r["sources"][0]["kind"] == "slide" and r["sources"][0]["label"] == "3쪽"


def test_saving_slides_keeps_existing_speech(tmp_path, lecture):
    db = tmp_path / "m.db"
    speech = corpus.chunk_segments(lecture)
    corpus.save_chunks("v3", "x", "speech", speech, fake_embed([c["text"] for c in speech]), db)
    page = [{"kind": "slide", "page": 1, "text": "표지 한계비용"}]
    corpus.save_chunks("v3", "x", "slide", page, fake_embed([p["text"] for p in page]), db)
    chunks, _ = corpus.load_video("v3", db)
    assert sum(c["kind"] == "speech" for c in chunks) == len(speech)
    assert sum(c["kind"] == "slide" for c in chunks) == 1


def test_model_saying_not_found_without_citation_becomes_a_refusal_with_a_draft(db):
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "강의에서 그 내용은 확인되지 않았어요.", db_path=db)
    assert r["insufficient"] is True and r["sources"] == []
    assert "1:00" in r["draft"] and "한계비용" in r["draft"]


def test_not_found_with_a_cited_partial_answer_stays_an_answer(db):
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed,
                    llm=lambda m: "정확한 값은 확인되지 않았어요. 다만 추가 비용이라고 설명했어요 [S1]", db_path=db)
    assert r["insufficient"] is False and r["cited"] is True


def test_stream_emits_pieces_then_one_final_result_with_citations(db):
    def llm_stream(messages):
        yield from ["한계비용은 ", "추가로 드는 비용이에요 ", "[S1]"]
    ev = list(ask_mod.ask_stream("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm_stream=llm_stream, db_path=db))
    assert [k for k, _ in ev] == ["delta", "delta", "delta", "done"]
    done = ev[-1][1]
    assert done["insufficient"] is False and done["answer"] == "한계비용은 추가로 드는 비용이에요 [S1]"
    assert done["sources"] and done["sources"][0]["id"] == 1


def test_stream_without_evidence_skips_the_model_and_only_sends_done(db):
    def llm_stream(messages):
        raise AssertionError("근거가 없으면 LLM을 부르면 안 된다")
        yield
    ev = list(ask_mod.ask_stream("v1", 125.0, "zzzz qqqq", embedder=fake_embed, llm_stream=llm_stream, db_path=db))
    assert [k for k, _ in ev] == ["done"] and ev[0][1]["insufficient"] is True and "zzzz qqqq" in ev[0][1]["draft"]


def test_stream_not_found_without_citation_ends_as_a_refusal(db):
    ev = list(ask_mod.ask_stream("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed,
                                 llm_stream=lambda m: iter(["그 내용은 ", "확인되지 않았어요."]), db_path=db))
    assert ev[-1][0] == "done" and ev[-1][1]["insufficient"] is True and ev[-1][1]["draft"]


def test_follow_up_sends_the_mode_instruction_and_the_previous_turns_to_the_model(db):
    seen = {}
    def llm(messages):
        seen["user"] = messages[1]["content"]
        return "쉽게 말하면 추가 비용이에요 [S1]"
    hist = [{"q": "한계비용 이 뭐야", "a": "추가로 드는 비용이에요"}, {"q": "예는?", "a": "빵 한 개 더"}, {"q": "셋째", "a": "자르기 대상"}]
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db, mode="easier", history=hist)
    assert r["insufficient"] is False and r["cited"] is True
    assert "[직전 대화]" in seen["user"] and "빵 한 개 더" in seen["user"] and "자르기 대상" in seen["user"]
    assert "추가로 드는 비용이에요" not in seen["user"]          # 직전 2턴만 보낸다
    assert "더 쉽게" in seen["user"] and "[요청]" in seen["user"]


def test_refind_does_not_call_the_model_and_lists_where_it_was_covered(db):
    def llm(messages):
        raise AssertionError("다시 찾기는 모델을 부르지 않는다")
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=llm, db_path=db, mode="refind")
    assert r["insufficient"] is False and 2 <= len(r["sources"]) <= ask_mod.REFIND_MAX
    assert all(s["label"] for s in r["sources"])


def test_follow_ups_are_not_counted_as_new_questions(db):
    import sqlite3
    ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "추가 비용 [S1]", db_path=db,
                guard=lambda t: t)
    ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "쉽게 [S1]", db_path=db, mode="steps", guard=lambda t: t)
    n = sqlite3.connect(db).execute("select count(*) from questions").fetchone()[0]
    assert n == 1


def test_unknown_mode_is_rejected(db):
    with pytest.raises(ValueError):
        ask_mod.ask("v1", 60.0, "q", embedder=fake_embed, llm=lambda m: "", db_path=db, mode="bogus")


def test_the_final_answer_is_sent_before_the_question_is_logged(tmp_path):
    """질문 기록(개인정보 가리기 호출 포함)이 학생이 보는 최종 답을 늦추지 않는다."""
    from server import ask as ask_mod, corpus
    from conftest import fake_embed
    db = tmp_path / "o.db"
    segs = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": "한계비용 은 추가 로 드는 비용 이다 %d" % i} for i in range(12)]
    chunks = corpus.chunk_segments(segs)
    corpus.save_chunks("v", "t", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    order = []
    gen = ask_mod.ask_stream("v", 30, "한계비용 이 뭐야 제 번호는 010-1234-5678", embedder=fake_embed, llm_stream=lambda m: iter(["한계비용은 추가 비용이에요 [S1]."]),
                             guard=lambda texts: order.append("guard") or texts, db_path=db)
    for kind, _ in gen:
        order.append(kind)
    assert order.index("done") < order.index("guard")


def test_short_not_found_answer_with_a_citation_is_still_a_refusal_but_a_partial_answer_is_kept(db):
    short = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "그 내용은 강의에서 확인되지 않았어요 [S1].", db_path=db)
    assert short["insufficient"] is True and short["draft"]
    long = "한계비용은 추가로 드는 비용이에요 [S1]. 다만 그 비용이 언제 줄어드는지는 강의에서 확인되지 않았어요. 한계비용이 생산량에 따라 어떻게 달라지는지도 교수님 설명에 자세히 나와요 [S2]."
    kept = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: long, db_path=db)
    assert kept["insufficient"] is False and kept["cited"] is True


# ---- 모델이 max_tokens에서 답을 끊었을 때 ----
def test_cut_incomplete_drops_only_the_unfinished_last_sentence():
    assert ask_mod.cut_incomplete("첫째 문장이에요. 둘째는 이렇게 시작해서 끊긴") == "첫째 문장이에요."
    assert ask_mod.cut_incomplete("완결된 문장이에요 [S1].") == "완결된 문장이에요 [S1]."          # 끝난 답은 그대로
    assert ask_mod.cut_incomplete("줄 하나\n끊긴 둘째 줄 어디") == "줄 하나"
    assert ask_mod.cut_incomplete("끝 표시가 하나도 없는 글") == "끝 표시가 하나도 없는 글"            # 자를 곳이 없으면 그대로


def test_gateway_reports_truncation_and_ask_drops_the_dangling_sentence(db, monkeypatch):
    from server import gateway

    def fake_chat(messages, max_tokens=1400, model=None, info=None):
        if info is not None:
            info["truncated"] = True                              # finish_reason == "length"
        return "한계비용은 추가로 드는 비용이에요 [S1]. 그리고 이것은 이렇게 이어지다가 끊긴"
    monkeypatch.setattr(gateway, "chat", fake_chat)
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, db_path=db)
    assert r["answer"] == "한계비용은 추가로 드는 비용이에요 [S1]."
    assert [s["id"] for s in r["sources"]] == [1]


def test_complete_answers_are_left_alone_when_not_truncated(db, monkeypatch):
    from server import gateway
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=1400, model=None, info=None: "한계비용은 추가로 드는 비용이에요 [S1]. 끝")
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, db_path=db)
    assert r["answer"].endswith("끝")                                # 끊기지 않았으면 손대지 않는다


def test_regenerated_answers_are_not_counted_again(db):
    """「다시 생성」은 같은 질문을 다시 받는 것이다. 새 질문처럼 기록하면 두 번 누를 때마다 교수자 화면의 질문 수·주제 크기가 늘었다 (11/26 검토)."""
    import sqlite3
    for regen in (False, True, True):
        list(ask_mod.ask_stream("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm_stream=lambda m: iter(["추가 비용 [S1]"]), db_path=db,
                                guard=lambda t: t, regen=regen))
    ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "추가 비용 [S1]", db_path=db, guard=lambda t: t, regen=True)
    assert sqlite3.connect(db).execute("select count(*) from questions").fetchone()[0] == 1


def test_citation_variants_empty_replies_and_decimal_cuts():
    """「[S1, S3]」 표기는 칩이 되고, 빈 답은 답으로 치지 않고, 끊긴 답을 자를 때 소수점에서 자르지 않는다 (11/26 검토)."""
    assert ask_mod.norm_cites("답이다 [S1, S3]. 또 [S2-S4]") == "답이다 [S1][S3]. 또 [S2][S3][S4]"
    assert ask_mod.cut_incomplete("값은 3.5이고 다음 단계는") == "값은 3.5이고 다음 단계는"
    assert ask_mod.cut_incomplete("첫 문장입니다. [S1] 둘째 문장은") == "첫 문장입니다. [S1]"


def test_an_empty_model_reply_is_not_an_answer(db):
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "", db_path=db, guard=lambda t: t)
    assert r["insufficient"] is True


def test_a_follow_up_on_a_short_question_searches_with_the_question_before_it():
    """「왜 그래요?」에 「더 쉽게」를 누르면 질문창은 방금 답한 대화까지 보낸다. 그 앞 질문과 이어서 찾아야 같은 근거로 설명한다 (11/26 검토)."""
    hist = [{"q": "한계비용 이 뭐야", "a": "추가 비용"}, {"q": "왜 그래요?", "a": "..."}]
    assert ask_mod._context_of("왜 그래요?", "easier", hist) == "한계비용 이 뭐야"
    assert ask_mod._context_of("왜 그래요?", None, hist[:1]) == "한계비용 이 뭐야"
    assert ask_mod._context_of("한계비용이 생산량과 어떤 관계인지 자세히 알려 주세요", "easier", hist) == ""


def test_weak_nearby_chunks_give_their_slots_to_the_best_matches_elsewhere():
    """멈춘 곳과 먼 내용을 물으면 근처의 덜 닮은 조각 대신 영상 전체에서 닮은 조각을 더 넣는다 (F142·F143). 근처가 충분히 닮았으면 그대로."""
    import numpy as np
    chunks = [{"kind": "speech", "start": float(s), "end": float(s + 50), "page": None, "text": f"c{s}"} for s in range(0, 1000, 50)]
    mat = np.zeros((len(chunks), 2), dtype=np.float32)
    mat[:, 1] = 1.0
    for i in (15, 16, 17, 18):                                      # 750~950초: 질문과 닮은 곳 (멈춘 곳 100초와 멀다)
        mat[i] = [1.0, 0.1]
    mat /= np.linalg.norm(mat, axis=1, keepdims=True)
    q = np.array([1.0, 0.0], dtype=np.float32)
    old = retrieve(chunks, mat, q, t=100.0, k_near=3, k_global=2, k_slide=0, window=300, margin=-1)
    new = retrieve(chunks, mat, q, t=100.0, k_near=3, k_global=2, k_slide=0, window=300, margin=0.03)
    far = lambda r: sum(1 for h in r["hits"] if h["start"] >= 750)  # noqa: E731
    assert far(old) == 2 and far(new) == 4 and len(new["hits"]) == len(old["hits"])
    assert any(h["where"] == "at_time" for h in new["hits"])        # 멈춘 구간은 늘 넣는다
