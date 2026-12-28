"""시연 모드: 추천 주제의 보충 자료 초안을 미리 만들어 두기 (12/28, ADR-0068).
합격 기준: ① 미리 만드는 주제는 교수자 화면의 제안이 처음 골라 두는 주제와 같다(설명을 더 원한 주제 먼저, 없으면 질문 3개 이상, 둘까지)
② 미리 만든 초안은 「초안 만들기」가 모델을 부르지 않고 한 번만 쓴다(「다시 만들기」는 새로 쓴다) ③ 다른 주제를 고르면 평소처럼 그 자리에서 만든다
④ 질문이 바뀌면 예전 초안을 쓰지 않는다 ⑤ 시연 모드가 아니거나 이미 올린 보충 자료가 있으면 만들지 않는다 ⑥ 만들기가 실패해도 조용히 넘어가고 누를 때 평소처럼 만든다
⑦ 질문 뒤의 미리 계산만 초안을 만든다(강좌를 훑는 채우기는 만들지 않는다)."""
import json

import pytest

from server import corpus, insights, report, supplement

TOPICS = [{"label": "고정 리스료", "size": 5, "need": 0}, {"label": "내재이자율", "size": 4, "need": 3}, {"label": "리스부채", "size": 3, "need": 2}, {"label": "잔존가치", "size": 9, "need": 0}]


@pytest.fixture
def lecture(monkeypatch):
    state = {"clusters": TOPICS, "version": "q5", "made": []}
    monkeypatch.setattr(corpus, "show_demo", lambda *a: True)
    monkeypatch.setattr(insights, "cached", lambda v, db_path=None, stale_ok=False: {"clusters": state["clusters"]})
    monkeypatch.setattr(insights, "cache_key", lambda v, db_path=None: f"insights:{v}:{state['version']}")
    monkeypatch.setattr(supplement, "items", lambda v, db_path=None, counts=True: [])
    monkeypatch.setattr(supplement, "_draft", lambda v, labels, **k: state["made"].append(list(labels)) or {"labels": list(labels), "points": [{"text": "x"}], "n": len(state["made"])})
    supplement._ready.clear()
    yield state
    supplement._ready.clear()


def test_picks_are_the_ones_the_suggestion_preselects():
    assert supplement.default_picks(TOPICS) == ["내재이자율", "리스부채"]                                   # ① 설명을 더 원한 질문이 많은 순
    assert supplement.default_picks([dict(t, need=0) for t in TOPICS]) == ["고정 리스료", "내재이자율"]      # 없으면 질문 3개 이상인 주제를 묶음 순서대로
    assert supplement.default_picks([{"label": "a", "size": 2}]) == []                                      # 제안이 뜨지 않는 강의


def test_a_warmed_draft_is_used_once_without_calling_the_model(lecture):
    supplement.warm_draft("v1")
    assert sorted(lecture["made"]) == sorted([["내재이자율", "리스부채"], ["내재이자율"], ["리스부채"]])      # 처음 골라 둔 둘, 그리고 하나씩만 남긴 경우
    lecture["made"].clear()
    d = supplement.draft("v1", ["내재이자율", "리스부채"], hints=[None, None])
    assert d["labels"] == ["내재이자율", "리스부채"] and lecture["made"] == []                               # ② 모델을 부르지 않았다
    again = supplement.draft("v1", ["내재이자율", "리스부채"])
    assert lecture["made"] == [["내재이자율", "리스부채"]] and again is not d                          # 다시 만들기는 새 초안
    assert supplement.draft("v1", "리스부채")["labels"] == ["리스부채"] and len(lecture["made"]) == 1        # 하나만 고른 경우도 미리 만든 것


def test_another_choice_or_new_questions_fall_back_to_making_it_now(lecture):
    supplement.warm_draft("v1")
    lecture["made"].clear()
    supplement.draft("v1", ["잔존가치"])
    assert lecture["made"] == [["잔존가치"]]                                                                 # ③
    lecture["version"] = "q6"
    supplement.draft("v1", ["내재이자율"])
    assert lecture["made"][-1] == ["내재이자율"]                                                             # ④ 질문이 늘었다: 예전 초안은 쓰지 않는다


def test_nothing_is_warmed_outside_demo_mode_or_when_a_supplement_is_up(lecture, monkeypatch):
    monkeypatch.setattr(corpus, "show_demo", lambda *a: False)
    supplement.warm_draft("v1")
    monkeypatch.setattr(corpus, "show_demo", lambda *a: True)
    monkeypatch.setattr(supplement, "items", lambda v, db_path=None, counts=True: [{"id": 1}])
    supplement.warm_draft("v1")
    assert lecture["made"] == [] and not supplement._ready                                                  # ⑤


def test_a_failed_warm_is_quiet_and_the_click_makes_it(lecture, monkeypatch):
    def boom(v, labels, **k):
        raise ValueError("게이트웨이")
    monkeypatch.setattr(supplement, "_draft", boom)
    supplement.warm_draft("v1")                                                                             # ⑥ 조용히
    assert not supplement._ready
    monkeypatch.setattr(supplement, "_draft", lambda v, labels, **k: {"labels": list(labels)})
    assert supplement.draft("v1", ["내재이자율"])["labels"] == ["내재이자율"]


def test_parts_given_by_a_test_never_touch_the_warmed_drafts(lecture):
    supplement.warm_draft("v1")
    lecture["made"].clear()
    supplement.draft("v1", ["내재이자율"], llm=lambda m: json.dumps({}))                                     # 시험이 부품을 넣은 호출은 저장분을 쓰지 않는다
    assert lecture["made"] == [["내재이자율"]] and ("v1", "insights:v1:q5", ("내재이자율",)) in supplement._ready


def test_only_the_warm_after_a_question_makes_drafts(monkeypatch):
    seen = []
    monkeypatch.setattr(report.ins, "insights", lambda v, **k: {"total": 3 if v != "quiet" else 0})
    for name in ("report", "suggestions"):
        monkeypatch.setattr(report, name, lambda v, **k: None)
    monkeypatch.setattr(supplement, "warm_draft", lambda v: seen.append(v))
    monkeypatch.setattr(supplement, "result_for", lambda v, **k: None)
    monkeypatch.setattr(report, "_demo_on", lambda: True)
    report.warm("v1", semester_too=False)                                                                   # ⑦ 강좌를 훑는 채우기
    assert seen == []
    report.warm_draft("v1")                                                                                 # 질문 뒤의 미리 계산이 부르는 것
    report.warm_draft("quiet")                                                                              # 질문이 없는 강의
    assert seen == ["v1"]
    monkeypatch.setattr(report, "_demo_on", lambda: False)
    report.warm_draft("v1")                                                                                 # 시연 모드가 아니면 묶음도 계산하지 않는다
    assert seen == ["v1"]
    started = []
    monkeypatch.setattr(report, "warm", lambda v: started.append(("warm", v)))
    monkeypatch.setattr(report, "warm_draft", lambda v: started.append(("draft", v)))
    report._after_question("v2")
    import time
    time.sleep(.05)
    assert sorted(started) == [("draft", "v2"), ("warm", "v2")]
