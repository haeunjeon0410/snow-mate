import re

import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, gateway, privacy


def fake_guard(texts):
    """실제 /guard 처럼 전화번호와 이메일은 가리고, 이름과 학번은 못 잡는다."""
    out = []
    for t in texts:
        t = re.sub(r"0\d{1,2}-\d{3,4}-\d{4}", "[PHONE]", t)
        t = re.sub(r"[\w.]+@[\w.]+\.\w+", "[EMAIL]", t)
        out.append(t)
    return out


def test_plain_question_is_unchanged():
    assert privacy.mask_question("한계비용 이 뭐예요?", fake_guard)["text"] == "한계비용 이 뭐예요?"


@pytest.mark.parametrize("raw,leak", [
    ("제 학번은 20211234 인데 질문이 있어요", "20211234"),
    ("학번 2021123 입니다 이 부분이 궁금해요", "2021123"),
    ("제 이름은 홍길동이고 질문이 있어요", "홍길동"),
    ("저는 김민주입니다 여기가 이해가 안 돼요", "김민주"),
    ("연락처 010-1234-5678 로 알려 주세요", "010-1234-5678"),
    ("메일은 minsu.kim@samsung.com 입니다", "minsu.kim@samsung.com"),
])
def test_identifiers_are_removed_from_the_stored_text(raw, leak):
    r = privacy.mask_question(raw, fake_guard)
    assert r["guard_ok"] is True and leak not in r["text"]


def test_if_guard_is_unavailable_the_text_is_not_kept():
    def broken(_):
        raise gateway.GatewayError("down")
    assert privacy.mask_question("제 이름은 홍길동", broken) == {"text": None, "guard_ok": False}


def test_v6_synthetic_questions_leave_no_identifiers_in_the_database(tmp_path, lecture):
    """V6: 이름·학번·전화번호·이메일을 섞은 합성 질문 50개를 넣고 저장물을 검사한다."""
    db = tmp_path / "v6.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "x", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    ids = ["20211234", "홍길동", "010-9876-5432", "a.b@univ.ac.kr", "김민주"]
    tpl = ["제 이름은 {n} 이고 한계비용 이 뭐야", "학번 {s} 한계비용 질문", "연락처 {p} 한계비용 설명 부탁", "메일 {e} 로 한계비용 알려줘", "저는 {n} 입니다 한계비용 이 궁금해요"]
    for i in range(50):
        q = tpl[i % 5].format(n=ids[1 + (i % 2) * 3], s=ids[0], p=ids[2], e=ids[3])
        ask_mod.ask("v1", 60.0, q, embedder=fake_embed, llm=lambda m: "답이에요 [S1].", guard=fake_guard, db_path=db)
    with corpus.connect(db) as con:
        rows = [r[0] for r in con.execute("SELECT text FROM questions")]
    assert len(rows) == 50
    assert not [r for r in rows if r and any(x in r for x in ids)]


def test_question_log_has_no_identifying_columns_and_keeps_time_and_outcome(tmp_path, lecture):
    db = tmp_path / "q.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "x", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    ask_mod.ask("v1", 125.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "답 [S1]", guard=fake_guard, db_path=db)
    with corpus.connect(db) as con:
        cols = [c[1] for c in con.execute("PRAGMA table_info(questions)")]
        row = con.execute("SELECT video_id, t, outcome, day FROM questions").fetchone()
    assert not {"user", "user_id", "name", "student_id", "ip", "email"} & set(cols)
    assert row[0] == "v1" and row[1] == 125.0 and row[2] == "answered" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[3])


def test_logging_failure_never_blocks_the_answer(tmp_path, lecture, monkeypatch):
    db = tmp_path / "f.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "x", "speech", chunks, fake_embed([c["text"] for c in chunks]), db)
    monkeypatch.setattr(corpus, "log_question", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk")))
    r = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "답 [S1]", guard=fake_guard, db_path=db)
    assert r["insufficient"] is False
