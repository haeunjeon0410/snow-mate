"""저장분·캐시가 바뀐 내용을 놓치거나 남의 결과를 돌려주지 않는지 (11/24 점검에서 찾은 구멍)."""

import numpy as np
import pytest

from server import corpus, gateway, insights, report, slides, terms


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


def test_groups_the_model_skipped_are_asked_about_once_more():
    # 1차 묶음이 많으면 모델이 번호를 빠뜨린다(F130): 빠진 묶음만 이미 정한 주제 이름과 함께 한 번 더 묻는다. 그래도 빠지면 예전처럼 질문 글을 이름으로 두고 저장하지 않는다
    insights._merge_cache.clear()
    texts = ["리스가 뭐예요?", "리스 분류는요?", "사용권자산 상각은 어떻게 해요?", "출석은 어떻게 봐요?"]
    micro = [[0], [1], [2], [3]]
    seen = []

    def llm(m, max_tokens):
        seen.append(m[0]["content"])
        if len(seen) == 1:
            return '[{"label": "리스 개념", "kind": "content", "members": [1]}, {"label": "수업 운영", "kind": "other", "members": [4]}]'
        return '[{"n": 2, "label": "리스 개념"}, {"n": 3, "label": "사용권자산 상각"}]'
    got = insights.merge_and_label(micro, texts, llm=llm)
    assert len(seen) == 2 and "#1부터 #4까지" in seen[0] and "- 리스 개념" in seen[1] and "#2" in seen[1] and "#3" in seen[1] and "#4" not in seen[1].split("[남은 묶음]")[1]
    by = {g["label"]: g for g in got}
    assert sorted(by["리스 개념"]["members"]) == [0, 1] and by["사용권자산 상각"]["members"] == [2] and by["수업 운영"]["other"]
    assert not any(g.get("fallback") for g in got)
    again = []

    def stubborn(m, max_tokens):
        again.append(1)
        return '[{"label": "리스 개념", "kind": "content", "members": [1]}]'
    left = insights.merge_and_label(micro, texts, llm=stubborn)
    assert len(again) == 2 and sum(bool(g.get("fallback")) for g in left) == 3          # 두 번째 답도 못 쓰면 한 번만 더 묻고 끝낸다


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


def test_a_topic_name_with_chinese_characters_is_asked_again_and_never_shown():
    """실제 리포트에 「使用权자산·계약」이 주제 이름으로 나왔다(12/09 시연 흐름 확인). 한 번 더 묻고, 그래도 섞이면 대표 질문을 줄여 쓴다."""
    micro, texts = [[0], [1]], ["사용권자산은 어떻게 상각하나요?", "리스부채는 어떻게 측정하나요?"]
    answers = ['[{"label": "使用权자산", "kind": "content", "members": [1]}, {"label": "리스부채 측정", "kind": "content", "members": [2]}]',
               '[{"label": "사용권자산 상각", "kind": "content", "members": [1]}, {"label": "리스부채 측정", "kind": "content", "members": [2]}]']
    asked = []

    def llm(m, max_tokens):
        asked.append(m[0]["content"])
        return answers[len(asked) - 1]

    got = insights.merge_and_label(micro, texts, llm=llm)
    assert [g["label"] for g in got] == ["사용권자산 상각", "리스부채 측정"] and len(asked) == 2 and "한글로만" in asked[1]

    stubborn = insights.merge_and_label(micro, texts, llm=lambda m, max_tokens: answers[0])
    assert [g["label"] for g in stubborn] == [texts[0][:14], "리스부채 측정"] and stubborn[0].get("fallback")
