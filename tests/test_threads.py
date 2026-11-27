"""대화 줄기 단위로 세기 (A-2, 11/26): 새 질문만 1건, 단추 꼬리 질문은 그 줄기에 「설명 더 원함」(여러 번 눌러도 1, 두 번 넘게는 「계속 막힘」),
말투로 이어 묻는 글은 그 줄기에 「이어서 물음」. 다시 생성은 남기지 않는다."""
import json

import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, insights, supplement

T1, T2 = "aaaa1111bbbb2222", "cccc3333dddd4444"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    p = tmp_path / "t.db"
    speech = [{"kind": "speech", "start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"리스 부채 는 리스료 의 현재 가치 로 측정 한다 {i}"} for i in range(3)]
    corpus.save_chunks("v1", "11주차(1)", "speech", speech, fake_embed([c["text"] for c in speech]), p)
    corpus.set_meta("v1", course="c1", course_title="재무회계", week=11, title="11주차(1)", overwrite=True, path=p)
    return p


def llm(messages):
    return "리스부채는 리스료의 현재가치로 측정해요 [S1]."


def ask(db, q, **kw):
    return ask_mod.ask("v1", 12.0, q, embedder=fake_embed, llm=llm, db_path=db, **kw)


def rows(db):
    with corpus.connect(db) as con:
        return con.execute("SELECT text, thread, signals FROM questions ORDER BY id").fetchall()


def test_buttons_add_signals_to_the_first_question_not_new_rows(db):
    r = ask(db, "리스 부채 는 어떻게 측정 하나요", thread=T1)
    assert r["thread"] == T1
    hist = [{"q": "리스 부채 는 어떻게 측정 하나요", "a": r["answer"]}]
    for _ in range(3):
        ask(db, "리스 부채 는 어떻게 측정 하나요", mode="easier", history=hist, thread=T1)
    ask(db, "리스 부채 는 어떻게 측정 하나요", mode="example", history=hist, thread=T1)
    ask(db, "리스 부채 는 어떻게 측정 하나요", regen=True, thread=T1)
    got = rows(db)
    assert len(got) == 1 and json.loads(got[0][2]) == {"easier": 3, "example": 1}


def test_typed_follow_up_attaches_only_with_a_follow_up_cue(db):
    r = ask(db, "리스 부채 는 어떻게 측정 하나요", thread=T1)
    hist = [{"q": "리스 부채 는 어떻게 측정 하나요", "a": r["answer"]}]
    f = ask(db, "그럼 할인율 은 리스료 의 현재 가치 에 쓰는 거죠?", history=hist, thread=T2, prev=T1)
    assert f["thread"] == T1 and len(rows(db)) == 1                                         # 새 질문으로 세지 않는다
    with corpus.connect(db) as con:
        assert [x[0] for x in con.execute("SELECT text FROM followups")] == ["그럼 할인율 은 리스료 의 현재 가치 에 쓰는 거죠?"]
    n = ask(db, "리스 부채 는 언제 재측정 하나요", history=hist, thread=T2, prev=T1)              # 말투 단서가 없으면 새 질문
    assert n["thread"] == T2 and len(rows(db)) == 2


def test_confused_question_is_a_need_signal(db):
    ask(db, "리스 부채 측정 이 이해가 잘 안 돼요", thread=T1)
    assert json.loads(rows(db)[0][2]) == {"confused": 1}


def test_overlay_counts_questions_once_and_marks_stuck(db):
    for i, th in enumerate(("t000000000000001", "t000000000000002", "t000000000000003")):
        ask(db, f"리스 부채 측정 질문 {i}", thread=th)
    corpus.add_signal("v1", "t000000000000001", "easier", db)
    corpus.add_signal("v1", "t000000000000001", "easier", db)
    corpus.add_signal("v1", "t000000000000002", "detail", db)
    corpus.add_followup("v1", "t000000000000003", "그럼 이건 맞죠?", "2026-11-26", db)
    with corpus.connect(db) as con:
        ids = [x[0] for x in con.execute("SELECT id FROM questions")]
    data = {"clusters": [{"label": "리스부채 측정", "size": 3, "ids": ids}]}
    c = insights.overlay(data, db)["clusters"][0]
    assert (c["need"], c["stuck"], c["asks"], c["follow"]) == (2, 1, {"easier": 1, "detail": 1}, ["그럼 이건 맞죠?"])


def test_draft_hint_names_what_students_pressed_most():
    assert supplement.need_hint([{"asks": {"example": 3, "easier": 1}}]) == "[학생 반응] 답을 받은 뒤 「예시로」 3건, 「더 쉽게」 1건을 눌렀다. 가장 많은 쪽에 맞춰 [근거]에 교수님이 든 예가 있으면 그 예를 넣는다.\n\n"          # 예를 지어내지 않는다: 강의에서 든 예만 (ADR-0053)
    assert supplement.need_hint([{"label": "x"}]) == ""


def test_thread_tokens_are_validated():
    from fastapi.testclient import TestClient
    from server.main import app
    c = TestClient(app)
    assert c.post("/ask", json={"video_id": "v1", "t": 0, "question": "왜요?", "thread": "../../x"}).status_code == 422


def test_change_after_the_supplement_is_shown_as_counts(db, tmp_path, monkeypatch):
    """A-3: 올리기 전 그 주제에서 설명을 더 원한 질문 수와, 올린 뒤 관련 질문 중 설명을 더 원한 수 (관찰, 증명 아님)."""
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    ids = []
    for i, th in enumerate(("t000000000000001", "t000000000000002")):
        ask(db, f"리스 부채 측정 질문 {i}", thread=th)
    corpus.add_signal("v1", "t000000000000001", "easier", db)
    with corpus.connect(db) as con:
        ids = [x[0] for x in con.execute("SELECT id FROM questions")]
    corpus.cache_put("insights:t:v1:q2.2f0.0", json.dumps({"clusters": [{"label": "리스부채 측정", "size": 2, "ids": ids, "representative": "q", "examples": []}]}), db)
    sid = supplement.save("v1", "리스부채 측정", "정리", [{"text": "가", "sources": []}], db)
    qid = corpus.log_question("v1", 30.0, "이후 질문", "answered", 0.6, "2026-11-27", db, thread="t000000000000009")
    corpus.tag_supplement_question(qid, sid, 0.7, db)
    got = supplement.result_for("v1", db)
    assert got["related"] == 1 and "before" not in got          # 올리기 전·뒤 비율은 화면에서 빼면서 서버 계산도 지웠다 (피드백 7차)


def test_similar_typed_follow_up_attaches_and_its_buttons_reach_the_first_question(db):
    """말투 단서가 없어도 앞 질문과 아주 닮았으면 이어 질문 (기록 단계에서). 질문창이 받은 그 답의 표로 오는 단추도 처음 질문에 붙는다 (F118)."""
    r = ask(db, "리스 부채 는 어떻게 측정 하나요", thread=T1)
    hist = [{"q": "리스 부채 는 어떻게 측정 하나요", "a": r["answer"]}]
    f = ask(db, "리스 부채 는 어떻게 측정 하나요 다시", history=hist, thread=T2, prev=T1)
    assert f["thread"] == T2 and len(rows(db)) == 1                                         # 답할 때는 새 표지만, 기록은 처음 질문에 붙었다
    ask(db, "리스 부채 는 어떻게 측정 하나요 다시", mode="example", history=hist, thread=T2)
    assert json.loads(rows(db)[0][2]) == {"followup": 1, "example": 1}


def test_confused_follow_up_marks_the_thread(db):
    r = ask(db, "리스 부채 는 어떻게 측정 하나요", thread=T1)
    hist = [{"q": "리스 부채 는 어떻게 측정 하나요", "a": r["answer"]}]
    ask(db, "그럼 할인율 부분 이 이해가 잘 안 돼요", history=hist, thread=T2, prev=T1)
    got = rows(db)
    assert len(got) == 1 and json.loads(got[0][2]) == {"followup": 1, "confused": 1}          # 이어 물은 「이해가 안 돼요」도 그 줄기의 「설명 더 원함」
