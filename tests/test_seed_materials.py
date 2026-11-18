"""자료에서 가상 질문 만들기(server/demo_seed.py): 모델 답 읽기, 질문 배치, 스위치와 안전장치. 모델은 부르지 않는다."""
import numpy as np

from server import corpus
from server import demo_seed as S

REPLY = '앞말 {"in":[{"page":3,"q":"재귀가 뭐예요?"},{"page":99,"q":"없는 쪽"},{"page":5,"q":"  "},{"page":7,"q":"스택은 왜 써요?"}],"beyond":["꼬리 재귀는요?", 3, ""]} 뒷말'


def test_parse_keeps_only_valid_pages_and_texts():
    ins, beyond = S.parse(REPLY, {3, 5, 7})
    assert ins == [{"page": 3, "q": "재귀가 뭐예요?"}, {"page": 7, "q": "스택은 왜 써요?"}] and beyond == ["꼬리 재귀는요?"]
    assert S.parse("엉터리", {1}) == ([], [])


def test_build_places_questions_by_page_and_marks_beyond_as_unanswered():
    ins, beyond = S.parse(REPLY, {3, 5, 7})
    rows = S.build(ins, beyond, [3, 5, 7], 3000.0, seed=7, today=1_700_000_000)
    assert all(0 <= r["t"] <= 3000 for r in rows)
    assert sum(r["outcome"] == "insufficient" for r in rows) == 1 and sum(r["outcome"] == "answered" for r in rows) >= 2
    assert rows == S.build(ins, beyond, [3, 5, 7], 3000.0, seed=7, today=1_700_000_000)         # 같은 seed면 같은 결과
    assert all(len(r["day"]) == 10 for r in rows)


def _db(tmp_path, name, vid):
    db = tmp_path / name
    corpus.save_chunks(vid, "강의", "slide", [{"page": p, "text": f"{p}쪽 재귀 함수의 종료 조건을 설명합니다."} for p in range(1, 9)], np.ones((8, 4), dtype=np.float32), db)
    return db


GOOD = lambda m: '{"in":[{"page":2,"q":"종료 조건이 왜 필요해요?"},{"page":6,"q":"스택은요?"}],"beyond":["꼬리 재귀는요?"]}'


def test_maybe_runs_only_when_enabled_and_only_for_videos_without_questions(tmp_path, monkeypatch):
    db = _db(tmp_path, "a.db", "v1")
    monkeypatch.delenv("DEMO_SEED", raising=False)
    monkeypatch.delenv("OPEN_INSTRUCTOR", raising=False)
    assert S.maybe("v1", chat=GOOD, db_path=db) is False and not S.has_questions("v1", db)                 # 스위치가 꺼져 있으면 아무것도 안 한다
    monkeypatch.setenv("DEMO_SEED", "1")
    assert S.maybe("v1", chat=GOOD, db_path=db) is True and S.has_questions("v1", db)
    assert all(q["synthetic"] for q in corpus.load_questions("v1", db))

    def never(m):
        raise AssertionError("질문이 있으면 모델을 부르지 않는다")
    assert S.maybe("v1", chat=never, db_path=db) is False


def test_real_questions_are_never_overwritten_and_failures_are_swallowed(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_SEED", "1")
    db = _db(tmp_path, "b.db", "v1")
    corpus.log_question("v1", 10.0, "진짜 질문", "answered", 0.6, "2026-11-18", db)

    def never(m):
        raise AssertionError("실제 질문이 있으면 모델을 부르지 않는다")
    assert S.maybe("v1", chat=never, db_path=db) is False
    assert [q["synthetic"] for q in corpus.load_questions("v1", db)] == [False]
    db2 = _db(tmp_path, "c.db", "v2")
    assert S.maybe("v2", chat=lambda m: "엉터리", db_path=db2) is False and not S.has_questions("v2", db2)    # 모델이 못 만들어도 오류를 던지지 않는다
    assert S.maybe("없는영상", chat=GOOD, db_path=db2) is False


def test_default_follows_the_demo_pc_mode_and_can_be_forced(monkeypatch):
    monkeypatch.delenv("DEMO_SEED", raising=False)
    monkeypatch.delenv("OPEN_INSTRUCTOR", raising=False)
    assert S.enabled() is False                                  # 교수자 접근 코드를 쓰는 실제 운영에서는 꺼져 있다
    monkeypatch.setenv("OPEN_INSTRUCTOR", "1")
    assert S.enabled() is True                                   # 내 PC 시연 모드에서는 저절로 켜진다
    monkeypatch.setenv("DEMO_SEED", "0")
    assert S.enabled() is False                                  # 0이면 시연 모드여도 끈다
    monkeypatch.delenv("OPEN_INSTRUCTOR")
    monkeypatch.setenv("DEMO_SEED", "1")
    assert S.enabled() is True
