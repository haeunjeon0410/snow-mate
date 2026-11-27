"""근거가 애매한 질문의 강의 밖 답 미리 부르기 (ask._Ahead): 쓰면 한 번만 부르고, 강의 근거로 답하면 끊고, 끄면 전처럼 차례로 부른다."""
import time

import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import config, corpus, gateway
from server import route as route_mod

LECTURE = "코르티졸 은 스트레스 호르몬 이고 부신 피질 에서 분비 된다"
OUTSIDE = ["우울증 약은 ", "신경전달물질 균형을 ", "조절해 기분을 안정시키는 방향으로 작용해요. ", "효과가 나타나기까지 몇 주가 걸리기도 해요."]


@pytest.fixture
def db(tmp_path, monkeypatch):
    p = tmp_path / "t.db"
    ch = corpus.chunk_segments([{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{LECTURE} {i}"} for i in range(3)])
    corpus.save_chunks("w3", "3주차 코르티졸", "speech", ch, fake_embed([c["text"] for c in ch]), p)
    corpus.set_meta("w3", course="c1", course_title="현대인의 뇌질환", week=3, path=p)
    monkeypatch.setattr(config, "MIN_SIMILARITY", -1.0)              # 가짜 임베딩으로 「근거가 애매한 구간」을 만든다: 어떤 질문이든 그 구간에 든다
    monkeypatch.setattr(config, "ELSEWHERE_MIN_SIMILARITY", 0.99)
    monkeypatch.setenv("SNOWMATE_NO_RECORD", "1")
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: "관련")          # 관련성 판정·검토 판정
    monkeypatch.setattr(route_mod, "_kind_cache", {})
    return p


def fake_stream(log, main_text, closed, delay=0.0):
    def stream(messages, max_tokens=1400, info=None):
        outside = "강의 영상과 강의자료에는 나오지 않는다" in messages[0]["content"]
        log.append("outside" if outside else "main")
        try:
            for piece in (OUTSIDE * (40 if delay else 1) if outside else [main_text]):
                if delay:
                    time.sleep(delay)
                yield piece
        finally:
            if outside:
                closed.append(True)
    return stream


def run(db, q="우울증 약물 작용기전"):
    events = list(ask_mod.ask_stream("w3", 5.0, q, embedder=fake_embed, db_path=db))
    return events, events[-1][1]


def test_outside_answer_started_ahead_is_used_once_when_the_lecture_answer_finds_nothing(db, monkeypatch):
    log, closed = [], []
    monkeypatch.setattr(gateway, "chat_stream", fake_stream(log, "강의에서 확인되지 않았어요.", closed))
    events, r = run(db)
    assert r["outside"] is True and r["answer"].startswith(ask_mod.OUTSIDE_LEAD + " 우울증 약은")
    assert sorted(log) == ["main", "outside"]                       # 강의 밖 답은 미리 부른 한 번뿐 (확인되지 않았다고 한 뒤 새로 부르지 않는다)
    assert ("reset", {}) in events                                  # 질문창의 미리 보기를 지우고 이어서 쓴다


def test_ahead_call_is_cut_once_the_lecture_answer_starts_answering(db, monkeypatch):
    log, closed = [], []
    answer = "코르티졸은 스트레스를 받을 때 부신 피질에서 분비되는 호르몬이에요 [S1]. 몸이 위기에 대응하도록 돕습니다."
    monkeypatch.setattr(gateway, "chat_stream", fake_stream(log, answer, closed, delay=0.01))
    _, r = run(db, "코르티졸 은 어디 에서 분비 되나요")
    assert not r.get("outside") and r["cited"] is True
    for _ in range(100):
        if closed:
            break
        time.sleep(0.02)
    assert closed, "강의 근거로 답하기 시작하면 미리 부른 강의 밖 답은 끊는다"


def test_without_ahead_the_outside_answer_is_called_after_the_lecture_answer(db, monkeypatch):
    monkeypatch.setenv("SNOWMATE_NO_AHEAD", "1")
    log, closed = [], []
    monkeypatch.setattr(gateway, "chat_stream", fake_stream(log, "강의에서 확인되지 않았어요.", closed))
    _, r = run(db)
    assert r["outside"] is True and log == ["main", "outside"]


def test_a_failed_ahead_call_falls_back_to_a_new_call(db, monkeypatch):
    log, closed, state = [], [], {"failed": False}
    ok = fake_stream(log, "강의에서 확인되지 않았어요.", closed)

    def stream(messages, max_tokens=1400, info=None):
        if "강의 영상과 강의자료에는 나오지 않는다" in messages[0]["content"] and not state["failed"]:
            state["failed"] = True
            log.append("outside-failed")
            raise RuntimeError("gateway down")
        yield from ok(messages, max_tokens, info)

    monkeypatch.setattr(gateway, "chat_stream", stream)
    events, r = run(db)
    assert r["outside"] is True and r["answer"].startswith(ask_mod.OUTSIDE_LEAD + " 우울증 약은")          # 미리 부른 호출이 실패해도 답은 나온다
    assert sorted(log) == ["main", "outside", "outside-failed"]
    assert not any(kind == "error" for kind, _ in events)


def test_ahead_call_is_cut_when_the_student_leaves_mid_answer(db, monkeypatch):
    log, closed = [], []
    answer = ["코르티졸은 ", "스트레스를 받을 때 ", "부신 피질에서 분비되는 호르몬이에요 [S1]."]

    def stream(messages, max_tokens=1400, info=None):
        if "강의 영상과 강의자료에는 나오지 않는다" in messages[0]["content"]:
            yield from fake_stream(log, "", closed, delay=0.01)(messages, max_tokens, info)
        else:
            log.append("main")
            for piece in answer:
                time.sleep(0.02)
                yield piece

    monkeypatch.setattr(gateway, "chat_stream", stream)
    gen = ask_mod.ask_stream("w3", 5.0, "코르티졸 은 어디 에서 분비 되나요", embedder=fake_embed, db_path=db)
    assert next(gen)[0] == "delta"
    gen.close()                                                    # 학생이 질문창을 닫았다 (연결이 끊겼다)
    for _ in range(100):
        if closed:
            break
        time.sleep(0.02)
    assert closed, "답을 받다가 떠나면 미리 부른 강의 밖 답도 끊는다"


def test_a_stalled_kind_judge_does_not_hold_the_answer_past_the_cap(db, monkeypatch):
    # 판정이 멈춰도 학생은 상한 안에 강의 밖 보충 설명을 받는다. 판정은 뒤에서 끝나 다음 같은 질문에 쓰인다 (F134)
    import threading
    release = threading.Event()
    monkeypatch.setattr(config, "KIND_WAIT_SEC", 0.3)
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (release.wait(5), "무관")[1])
    log, closed = [], []
    monkeypatch.setattr(gateway, "chat_stream", fake_stream(log, "강의에서 확인되지 않았어요.", closed))
    t0 = time.perf_counter()
    events, r = run(db, "멈춘 판정 질문")
    assert time.perf_counter() - t0 < 2.0 and r["outside"] is True              # 기다리지 않고 내용으로 본다 (애매하면 내용)
    release.set()
    deadline = time.time() + 3
    while not route_mod._kind_cache and time.time() < deadline:
        time.sleep(0.02)
    assert list(route_mod._kind_cache.values()) == ["unrelated"]                  # 늦게 온 판정은 버리지 않고 기억한다


def test_kind_without_a_cap_still_waits_for_the_judge(db, monkeypatch):
    # 상한 없이 부르면 판정을 끝까지 기다린다 (강좌 홈 질문의 기록도 이제 상한을 둔다: test_course_home_record)
    meta = corpus.get_meta("w3", db)
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (time.sleep(0.4), "운영")[1])
    assert route_mod._kind(meta, "시험 범위가 어디예요", None) == "admin"
    assert route_mod._kind(meta, "다른 질문이에요", None, wait=0.05) is None
