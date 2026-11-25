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
    assert privacy.mask_question("연락처 010-1234-5678 입니다", broken) == {"text": None, "guard_ok": False, "guard_used": True}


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


def test_plain_questions_never_call_the_paid_guard():
    """/guard는 항목당 5크레딧(F56)이라, 식별자 모양이 없는 질문에는 부르지 않는다."""
    calls = []
    for q in ["한계비용 이 뭐예요?", "하노이 탑 수행 시간이 왜 2의 n제곱이에요?", "제 이름은 홍길동이고 종료 조건이 궁금해요"]:
        r = privacy.mask_question(q, lambda t: calls.append(t) or t)
        assert r["guard_ok"] is True and r["guard_used"] is False
    assert calls == [] and "홍길동" not in privacy.mask_question("제 이름은 홍길동이고 종료 조건이 궁금해요", lambda t: t)["text"]


@pytest.mark.parametrize("raw,leak,tag", [
    ("연락처 010-1234-5678 로 알려 주세요", "010-1234-5678", "[전화]"),
    ("전화 02-123-4567 입니다", "02-123-4567", "[전화]"),
    ("메일은 minsu.kim@samsung.com 입니다", "minsu.kim@samsung.com", "[이메일]"),
    ("주민번호 990101-2345678 질문", "990101-2345678", "[주민번호]"),
    ("카드 1234-5678-9012-3456 문의", "1234-5678-9012-3456", "[카드]"),
    ("여권 M12345678 확인", "M12345678", "[여권]"),
])
def test_structured_identifiers_are_masked_locally_even_if_guard_misses_them(raw, leak, tag):
    r = privacy.mask_question(raw, lambda t: t)            # /guard가 아무것도 못 잡는 최악의 경우
    assert leak not in r["text"] and tag in r["text"] and r["guard_used"] is True


def test_guard_is_called_once_for_a_risky_question_and_gets_the_locally_masked_text():
    seen = []
    privacy.mask_question("번호 010-1234-5678 입니다", lambda t: seen.append(t) or t)
    assert len(seen) == 1 and "010-1234-5678" not in seen[0]       # 원문을 외부로 보내지 않는다


def test_amounts_and_counts_are_not_student_numbers_and_do_not_call_guard():
    """재무회계 질문의 「1000000원」「100000주」는 학번이 아니다: [학번]으로 바뀌어 교수자 화면에서 뜻이 사라지고, 질문마다 /guard(5크레딧)를 불렀다."""
    from server import privacy
    calls = []
    out = privacy.mask_question("리스료가 1000000원이고 100000주를 발행하면?", guard=lambda t: calls.append(t) or t)
    assert out["text"] == "리스료가 1000000원이고 100000주를 발행하면?" and calls == []
    assert privacy.mask_question("제 학번은 2412345예요", guard=lambda t: t)["text"].count("[학번]") == 1
    assert privacy.mask_question("@Override 는 언제 붙여요?", guard=lambda t: calls.append(t) or t)["guard_used"] is False


def test_guard_spending_is_capped_and_over_the_cap_the_text_is_not_stored(monkeypatch):
    """식별자 모양 질문을 쏟아내도 /guard 비용이 시간당 한도를 넘지 않는다. 넘으면 질문 글은 저장하지 않는다 (가리지 못한 것과 같다)."""
    from server import gateway, privacy
    sent = []
    monkeypatch.setattr(gateway, "guard", lambda texts: sent.append(texts) or texts)
    monkeypatch.setattr(privacy, "_guard_calls", [])
    monkeypatch.setattr(privacy, "_guard_cache", {})
    outs = [privacy.mask_question(f"메일 user{i}@mail 로 보내도 돼요?") for i in range(privacy.GUARD_PER_HOUR + 5)]
    assert len(sent) == privacy.GUARD_PER_HOUR
    assert all(o["text"] for o in outs[:privacy.GUARD_PER_HOUR]) and all(o["text"] is None for o in outs[privacy.GUARD_PER_HOUR:])
