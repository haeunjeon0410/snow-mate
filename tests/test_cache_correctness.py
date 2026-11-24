"""저장분·캐시가 바뀐 내용을 놓치거나 남의 결과를 돌려주지 않는지 (11/24 점검에서 찾은 구멍)."""
import json

import numpy as np
import pytest

from server import corpus, faq, gateway, insights, report, slides, terms
from tests.conftest import fake_embed


def test_topic_merge_cache_is_keyed_by_question_text():
    insights._merge_cache.clear()
    calls = []

    def llm_a(m, max_tokens):
        calls.append(1)
        return '[{"label": "재귀", "members": [1]}]'
    first = insights.merge_and_label([[0]], ["재귀가 뭐예요?"], llm=llm_a)
    assert first[0]["label"] == "재귀"
    insights._merge_cache.clear()
    real = insights.gateway.chat
    try:
        insights.gateway.chat = lambda m, **k: '[{"label": "재귀", "members": [1]}]'
        insights.merge_and_label([[0]], ["재귀가 뭐예요?"])
        insights.gateway.chat = lambda m, **k: '[{"label": "독점 시장", "members": [1]}]'
        other = insights.merge_and_label([[0]], ["독점 기업은 왜 생산량을 줄이나요?"])          # 질문 수가 같은 다른 영상
    finally:
        insights.gateway.chat = real
    assert other[0]["label"] == "독점 시장"


def test_unstored_results_and_failures_are_remembered_only_briefly(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "_store", {})
    monkeypatch.setattr(report, "_soft", {})
    monkeypatch.setattr(corpus.config, "DB_PATH", tmp_path / "c.db")
    made = []

    def partial():
        made.append(1)
        return {"items": [], "_store": False}
    report.cached("k1", partial)
    report.cached("k1", partial)
    assert len(made) == 1                                       # 잠깐은 다시 부르지 않는다
    assert corpus.cache_get("k1") is None                       # DB에는 남기지 않는다
    monkeypatch.setattr(report, "SOFT_TTL", -1)
    report.cached("k1", partial)
    assert len(made) == 2                                       # 시간이 지나면 다시 시도한다

    monkeypatch.setattr(report, "SOFT_TTL", 300)
    fails = []

    def boom():
        fails.append(1)
        raise ValueError("요약을 만들지 못했어요")
    for _ in range(3):
        with pytest.raises(ValueError):
            report.cached("k2", boom)
    assert len(fails) == 1                                      # 실패도 여는 사람마다 모델을 다시 부르지 않는다


def test_term_correction_changes_the_chunk_version(tmp_path):
    db = tmp_path / "t.db"
    corpus.save_chunks("v1", "강의", "slide", [{"page": 1, "text": "리스료는 리스이용자가 지급하는 금액이다. " * 12}], np.ones((1, 4), dtype=np.float32), db)
    corpus.save_chunks("v1", "강의", "speech", [{"start": 0.0, "end": 30.0, "text": "오늘은 리스율을 배웁니다 잘 들어 보세요."}], np.ones((1, 4), dtype=np.float32), db)
    before = corpus.chunk_version("v1", db), corpus.chunk_version("v1", db, kind="speech"), corpus.chunk_version("v1", db, kind="slide")

    def chat(messages, **kw):
        if "뽑는다" in messages[0]["content"]:
            return '["리스료"]'
        return '[{"i": 1, "old": "리스율을", "new": "리스료를"}]'
    r = terms.correct_video("v1", db, chat=chat, embedder=lambda ts: np.ones((len(ts), 4), dtype=np.float32))
    assert r["changed"] == 1
    after = corpus.chunk_version("v1", db), corpus.chunk_version("v1", db, kind="speech"), corpus.chunk_version("v1", db, kind="slide")
    assert after[0] != before[0] and after[1] != before[1]      # 고친 대본으로 요약·퀴즈·챕터·벡터 캐시를 새로 만든다
    assert after[2] == before[2]
    chunks, _ = corpus.load_video("v1", db)
    assert [c["text"] for c in chunks if c["kind"] == "speech"] == ["오늘은 리스료를 배웁니다 잘 들어 보세요."]


def test_faq_survives_broken_model_json_and_retries_later(tmp_path):
    db = tmp_path / "f.db"
    ch = [{"kind": "slide", "page": 1, "text": "리스부채는 미래 리스료의 현재가치로 측정한다"}]
    corpus.save_chunks("v1", "리스", "slide", ch, fake_embed([c["text"] for c in ch]), db)
    assert faq._parse('[{"q": "a\\x", "a": "b\\y"') == []        # 고칠 수 없는 JSON은 빈 목록 (500이 아니다)
    calls = []

    def broken(m):
        calls.append(1)
        return "[{oops"
    assert faq.items("v1", llm=broken, db_path=db) == []
    assert faq.items("v1", llm=broken, db_path=db) == []
    assert len(calls) == 1                                      # 곧바로 다시 부르지 않는다
    faq._failed.clear()
    good = lambda m: json.dumps([{"q": "리스부채는 어떻게 측정하나요?", "a": "미래 리스료의 현재가치로 측정해요."}], ensure_ascii=False)
    assert faq.items("v1", llm=good, db_path=db)[0]["q"] == "리스부채는 어떻게 측정하나요?"     # 실패가 빈 목록으로 굳지 않았다


def test_page_render_size_is_capped():
    class Rect:
        def __init__(self, w, h):
            self.width, self.height = w, h

    class Page:
        def __init__(self, w, h):
            self.rect = Rect(w, h)
    z = slides._zoom(Page(2, 14400), slides.IMAGE_WIDTH / 2, slides.MAX_SIDE)
    assert 2 * z <= slides.MAX_SIDE and 14400 * z <= slides.MAX_SIDE      # 아주 좁고 긴 쪽이 수 GB를 쓰지 않는다
    assert slides._zoom(Page(960, 540), slides.IMAGE_WIDTH / 960, slides.MAX_SIDE) == pytest.approx(slides.IMAGE_WIDTH / 960)       # 보통 쪽은 그대로


def test_chat_stream_retries_a_dropped_connection_before_the_first_token(monkeypatch):
    import httpx
    monkeypatch.setattr(gateway.config, "API_KEY", "k")
    monkeypatch.setattr(gateway, "_net_wait", lambda n: None)
    tries = []

    class Resp:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_lines(self):
            yield 'data: {"choices": [{"delta": {"content": "안녕"}}]}'
            yield "data: [DONE]"

    def stream(*a, **k):
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ConnectError("끊김")
        return Resp()
    monkeypatch.setattr(gateway._client, "stream", stream)
    assert list(gateway.chat_stream([{"role": "user", "content": "q"}])) == ["안녕"]
    assert len(tries) == 2
