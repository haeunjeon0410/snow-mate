"""용어 보정(T30d): 받아쓰기 오류 교정만 반영하고, 고쳐 쓰기·말 보태기·띄어쓰기만 바꾼 것은 버린다. 모델은 가짜로 바꿔 시험한다."""
import numpy as np

from server import corpus, terms


def test_is_term_fix_accepts_one_char_errors_and_rejects_rewrites():
    assert terms.is_term_fix("리스율", "리스료")                 # 한 글자
    assert terms.is_term_fix("부의금융", "부외금융")
    assert terms.is_term_fix("리스트", "리스")                   # 한 글자 지움
    assert terms.is_term_fix("유효의자율법", "유효이자율법")
    assert not terms.is_term_fix("특정되는", "식별되는")          # 뜻이 비슷한 다른 말
    assert not terms.is_term_fix("이용자가", "리스이용자가")       # 말 보태기
    assert not terms.is_term_fix("리스 제공자", "리스제공자")      # 띄어쓰기만
    assert not terms.is_term_fix("사용권, 자산", "사용권자산")     # 문장부호만
    assert not terms.is_term_fix("문제들", "문제")                  # 조사·복수 접미사를 지운다
    assert not terms.is_term_fix("고정 리스를", "고정리스료")       # 조사를 지운다
    assert not terms.is_term_fix("p번째", "번째")                  # 한글이 아닌 글자
    assert not terms.is_term_fix("타워를", "탑를")                 # 길이가 다른 두 글자 변경
    assert terms.is_term_fix("리스율을", "리스료를")               # 용어가 바뀌면 조사도 따라 바뀐다
    assert not terms.is_term_fix("고정 리스료를", "고정리스료료를")  # 글자가 겹친다
    assert not terms.is_term_fix("비용이어야", "수익이어야")        # 두 글자가 달라지고 소리가 다르다


def test_fix_text_applies_only_accepted_edits():
    def fake(messages, **kw):          # 맞는 교정, 고쳐 쓰기, 원문에 없는 낱말, 말 보태기를 섞어 제안한다
        return ('```json\n[{"old":"리스율","new":"리스료"},{"old":"부담","new":"책임"},'
                '{"old":"없는말","new":"있는말"},{"old":"제공자","new":"리스제공자"}]\n```')
    out = terms.fix_text("리스율은 고정 리스율과 제공자의 부담이에요.", ["리스료"], chat=fake)
    assert out == "리스료은 고정 리스료과 제공자의 부담이에요."            # 조사는 모델이 짚은 낱말 바깥이라 그대로 둔다


def test_replace_all_does_not_double_an_existing_fix():
    assert terms._replace_all("리스를 하고 리스료를 낸다", "리스", "리스료") == "리스료를 하고 리스료를 낸다"


def test_fix_text_survives_garbage_and_errors():
    text = "리스율을 계산할 때에는 내재이자율을 사용합니다."
    assert terms.fix_text(text, ["리스료"], chat=lambda *a, **k: "고칠 곳이 없어요") == text
    assert terms.fix_text(text, ["리스료"], chat=lambda *a, **k: "[1, 2]") == text

    def boom(*a, **k):
        raise RuntimeError("게이트웨이 오류")
    assert terms.fix_text(text, ["리스료"], chat=boom) == text


def test_correct_video_updates_text_and_reembeds_only_changed_chunks(tmp_path):
    db = tmp_path / "t.db"
    one = np.ones((1, 4), dtype=np.float32)
    slide_text = "리스료는 리스이용자가 리스제공자에게 지급하는 금액이다. " * 12
    corpus.save_chunks("v1", "강의", "slide", [{"page": 1, "text": slide_text}], one, db)
    corpus.save_chunks("v1", "강의", "speech", [{"start": 0.0, "end": 30.0, "text": "오늘은 리스율을 배웁니다 잘 들어 보세요."},
                                                {"start": 30.0, "end": 60.0, "text": "다음 내용으로 넘어갑니다 집중하세요 여러분."}],
                       np.ones((2, 4), dtype=np.float32), db)

    def chat(messages, **kw):
        if "뽑는다" in messages[0]["content"]:
            return "1. 리스료\n2. 리스이용자"
        return '[{"old":"리스율을","new":"리스료를"}]' if "리스율을" in messages[1]["content"] else "[]"

    calls = []

    def embedder(texts):
        calls.append(list(texts))
        return np.zeros((len(texts), 4), dtype=np.float32)

    r = terms.correct_video("v1", db, chat=chat, embedder=embedder)
    assert r["terms"] == ["리스료", "리스이용자"] and r["changed"] == 1
    assert r["changes"][0][1:] == ("리스율을", "리스료를")
    assert len(calls) == 1 and len(calls[0]) == 1                     # 바뀐 청크만 다시 임베딩
    with corpus.connect(db) as con:
        texts = [t for (t,) in con.execute("SELECT text FROM chunks WHERE kind='speech' ORDER BY start")]
    assert texts[0].startswith("오늘은 리스료를") and texts[1] == "다음 내용으로 넘어갑니다 집중하세요 여러분."
    again = terms.correct_video("v1", db, chat=chat, embedder=embedder)
    assert again["changed"] == 0                                       # 두 번째는 바뀔 것이 없다


def test_no_slides_means_no_correction(tmp_path):
    db = tmp_path / "t.db"
    corpus.save_chunks("v2", "강의", "speech", [{"start": 0.0, "end": 30.0, "text": "리스트에 값을 넣습니다 그리고 정렬합니다."}],
                       np.ones((1, 4), dtype=np.float32), db)
    r = terms.correct_video("v2", db, chat=lambda *a, **k: '[{"old":"리스트","new":"리스"}]')
    assert r["terms"] == [] and r["changed"] == 0
