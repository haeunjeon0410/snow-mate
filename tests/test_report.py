import json

import pytest

from conftest import fake_embed
from server import corpus, insights, report


@pytest.fixture(autouse=True)
def clear_cache():
    insights._merge_cache.clear()


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "r.db"
    rows = [{"t": 600.0 + i, "text": f"코르티솔 은 추가 호르몬 이 뭐예요 {w}", "outcome": "answered", "day": "2026-11-10"} for i, w in enumerate("가나다라마")]
    rows += [{"t": 2000.0 + i, "text": f"편도체 는 공포 역할 이 뭐예요 {w}", "outcome": "insufficient", "day": "2026-11-11"} for i, w in enumerate("가나다")]
    corpus.seed_questions("v1", rows, p)
    chunks = [{"kind": "slide", "page": 8, "text": "코르티솔 은 추가 호르몬 이다"}, {"kind": "slide", "page": 14, "text": "편도체 는 공포 를 조절 한다"}]
    corpus.save_chunks("v1", "제6장", "slide", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


def llm_for(payload):
    return lambda messages, max_tokens=900: payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)


GOOD = {"summary": "질문이 8건 있었고 코르티솔 관련이 5건이었어요.", "repeated": ["코르티솔이 무엇인지 반복해서 물었어요.", "편도체 역할을 물었어요."],
        "review": ["코르티솔 부분을 다시 보세요."], "prep": {"concepts": ["코르티솔"], "discussion": ["편도체는 왜 공포와 연결될까요?"]}}


def test_numbers_in_model_text_must_come_from_the_aggregate():
    allowed = {"8", "5", "3"}
    assert report.numbers_ok({"a": "질문이 8건, 5건"}, allowed)
    assert not report.numbers_ok({"a": ["질문이 9건"]}, allowed)


def test_report_uses_the_model_text_when_its_numbers_match(db):
    out = report.report("v1", embedder=fake_embed, llm=llm_for(GOOD), db_path=db)
    assert out["text_source"] == "model" and out["numbers"]["질문 수"] == 8
    assert out["text"]["summary"].startswith("질문이 8건") and "시연용 가상" in out["markdown"]


def test_report_falls_back_to_code_sentences_when_the_model_invents_a_number(db):
    bad = dict(GOOD, summary="질문이 87건 있었어요.")
    out = report.report("v1", embedder=fake_embed, llm=llm_for(bad), db_path=db)
    assert out["text_source"] == "template" and "87" not in json.dumps(out["text"], ensure_ascii=False)
    assert "8건" in out["text"]["summary"]


def test_report_survives_a_broken_model_answer(db):
    out = report.report("v1", embedder=fake_embed, llm=llm_for("죄송해요"), db_path=db)
    assert out["text_source"] == "template" and out["text"]["prep"]["concepts"]


def test_suggestions_point_at_the_busiest_windows_with_related_pages(db):
    out = report.suggestions("v1", embedder=fake_embed, llm=llm_for("[]"), db_path=db)
    first = out["items"][0]
    assert first["window"] == "10:00~11:00" and first["count"] == 5 and "보충 설명을 권장합니다" in first["sentence"]
    assert 8 in first["pages"] and "신호" in out["note"]


def test_supplement_is_a_draft_grounded_in_evidence_and_marked_for_review(db):
    label_json = lambda m, max_tokens=900: json.dumps([{"label": "코르티솔", "members": [1]}]) if "묶음" in m[0]["content"] else json.dumps(
        {"concept": "코르티솔은 호르몬이에요.", "easy": "쉽게 말해 스트레스 호르몬이에요.", "example": "시험 전에 나와요.", "confusing": ["이름이 코티졸로도 불려요"]})
    out = report.supplement("v1", "코르티솔", embedder=fake_embed, llm=label_json, db_path=db)
    assert out["ok"] and out["draft"]["concept"] and out["evidence"] and "검토용 초안" in out["notice"]
    with pytest.raises(LookupError):
        report.supplement("v1", "없는 주제", embedder=fake_embed, llm=label_json, db_path=db)
