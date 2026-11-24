"""교수자 화면의 AI 계산(묶음, 리포트, 제안)이 느리다는 지적(11/17)에 대한 시험: 같은 계산을 다시 하지 않고, 서버를 다시 켜도 남고, 동시에 와도 한 번만 한다."""
import json
import threading

import pytest

from conftest import fake_embed
from server import config, corpus, gateway, insights as ins, report as rp, tidy


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    calls = {"embed": [], "chat": 0, "tidy": 0}

    def embed(texts):
        calls["embed"].append(len(texts))
        return fake_embed(texts)

    def chat(messages, max_tokens=700, model=None):
        text = messages[-1]["content"]
        if messages[0]["content"] == tidy.SYSTEM:                             # 화면에 보일 질문 정돈 (server/tidy.py): 따로 센다
            calls["tidy"] += 1
            return json.dumps([f"정돈 {line.split('. ', 1)[1]}" for line in text.splitlines()], ensure_ascii=False)
        calls["chat"] += 1
        if "JSON 배열" in text:                                           # 묶음 합치기: 모든 묶음을 하나로
            return json.dumps([{"label": "한계비용", "members": [1, 2, 3, 4, 5, 6, 7, 8]}])
        return json.dumps({"summary": "질문 10건이 있었습니다.", "repeated": ["한 줄"], "review": ["복습"], "prep": {"concepts": ["개념"], "discussion": ["토의"]}})
    monkeypatch.setattr(gateway, "embed", embed)
    monkeypatch.setattr(gateway, "chat", chat)
    ch = [{"kind": "speech", "start": 0.0, "end": 60.0, "text": "한계비용 은 추가 비용"}]
    corpus.save_chunks("v1", "경제학", "speech", ch, fake_embed([c["text"] for c in ch]), config.DB_PATH)
    rows = [{"t": 30.0 + i, "text": f"한계비용 이 뭐예요 {w}", "outcome": "answered", "day": "2026-11-10"} for i, w in enumerate("가나다라마바사아자차")]
    corpus.seed_questions("v1", rows, config.DB_PATH)
    for d in (ins._result_cache, ins._vec_cache, ins._merge_cache, rp._store):
        d.clear()
    return calls


def test_questions_are_embedded_in_one_call_not_in_64_sized_pieces(env):
    ins.insights("v1")
    assert env["embed"] == [10]


def test_second_call_costs_nothing_and_survives_a_restart(env):
    ins.insights("v1")
    before = (len(env["embed"]), env["chat"])
    ins.insights("v1")
    assert (len(env["embed"]), env["chat"]) == before                      # 메모리
    for d in (ins._result_cache, ins._vec_cache, ins._merge_cache):       # 서버를 다시 켠 것과 같다
        d.clear()
    out = ins.insights("v1")
    assert (len(env["embed"]), env["chat"]) == before and out["total"] == 10      # DB
    assert all(isinstance(k, int) for c in out["clusters"] for k in c["bins"])      # JSON을 거쳐도 구간 키는 숫자


def test_new_questions_invalidate_the_stored_result(env):
    ins.insights("v1")
    n = env["chat"]
    corpus.log_question("v1", 40.0, "한계비용 새 질문", "answered", 0.5, "2026-11-11", config.DB_PATH)
    ins.insights("v1")
    assert env["chat"] == n + 1                                            # 질문이 바뀌면 새로 만든다
    assert env["embed"][-1] == 1                                           # 임베딩은 새 질문 하나만


def test_shown_questions_are_tidied_once_and_stored(env):
    out = ins.insights("v1")
    assert out["clusters"][0]["representative"].startswith("정돈 ")                        # 교수자 화면에는 정돈한 문장
    assert all(s.startswith("정돈 ") for h in out["heatmap"] for s in h["samples"])
    assert corpus.load_questions("v1", config.DB_PATH)[0]["text"].startswith("한계비용")     # 저장된 질문은 그대로
    n = env["tidy"]
    corpus.log_question("v1", 40.0, "한계비용 새 질문", "answered", 0.5, "2026-11-11", config.DB_PATH)
    ins.insights("v1")
    assert env["tidy"] <= n + 1                                                           # 이미 정돈한 질문은 다시 보내지 않는다
    light = ins.light("v1")
    assert any(s.startswith("정돈 ") for h in light["heatmap"] for s in h["samples"])      # AI 없이 먼저 보이는 그래프도 저장분을 쓴다


def test_concurrent_requests_compute_once(env):
    out = []
    ts = [threading.Thread(target=lambda: out.append(ins.insights("v1"))) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert env["embed"] == [10] and env["chat"] == 1 and len(out) == 5      # 대시보드가 집계·리포트·제안을 동시에 불러도 한 번


def test_light_needs_no_ai(env):
    d = ins.light("v1")
    assert d["total"] == 10 and d["heatmap"] and d["clusters"] == [] and d["pending"] is True
    assert env["embed"] == [] and env["chat"] == 0


def test_report_and_suggestions_are_stored_too(env):
    r1 = rp.report("v1")
    s1 = rp.suggestions("v1")
    before = (len(env["embed"]), env["chat"])
    assert rp.report("v1")["text"] == r1["text"] and rp.suggestions("v1") == s1
    rp._store.clear()
    for d in (ins._result_cache, ins._vec_cache):
        d.clear()
    assert rp.report("v1")["text"] == r1["text"] and rp.suggestions("v1") == s1      # 서버를 다시 켜도
    assert (len(env["embed"]), env["chat"]) == before


def test_template_fallback_text_is_not_stored(env, monkeypatch):
    monkeypatch.setattr(gateway, "chat", lambda m, max_tokens=700, model=None: (_ for _ in ()).throw(gateway.GatewayError("down")))
    for d in (ins._result_cache, ins._merge_cache, rp._store):
        d.clear()
    assert rp.report("v1")["text_source"] == "template"
    assert not any(k.startswith("report:") and corpus.cache_get(k, config.DB_PATH) for k in list(rp._store))      # 모델이 못 쓴 글은 저장하지 않는다


def test_uploading_the_transcript_after_questions_refreshes_the_chart_length(env):
    first = ins.insights("v1")
    assert first["duration_sec"] < 100                                              # 대본이 60초뿐이라 그래프도 짧다
    longer = [{"kind": "speech", "start": 0.0, "end": 3000.0, "text": "한계비용 은 추가 비용"}]
    corpus.save_chunks("v1", "경제학", "speech", longer, fake_embed([c["text"] for c in longer]), config.DB_PATH)
    assert ins.insights("v1")["duration_sec"] == 3000.0                             # 질문은 그대로여도 대본이 바뀌면 새로 계산한다


def test_partial_tidy_is_not_stored(env, monkeypatch):
    monkeypatch.setattr(gateway, "chat", lambda messages, max_tokens=700, model=None: "깨진 응답" if messages[0]["content"] == tidy.SYSTEM
                        else json.dumps([{"label": "한계비용", "members": [1, 2, 3, 4, 5, 6, 7, 8]}]))
    ins.insights("v1")
    assert corpus.cache_get(ins.cache_key("v1", config.DB_PATH), config.DB_PATH) is None          # 정돈이 실패한 결과는 남기지 않아 다음에 다시 시도한다
