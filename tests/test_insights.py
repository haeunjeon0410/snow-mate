import json

import pytest

from conftest import fake_embed
from server import corpus, insights


@pytest.fixture(autouse=True)
def clear_cache():
    insights._merge_cache.clear()


def rows_for(texts_times, outcome="answered"):
    return [{"t": t, "text": x, "outcome": outcome, "day": "2026-11-10"} for x, t in texts_times]


def test_heatmap_counts_questions_per_minute_from_the_recorded_time():
    r = rows_for([("a", 5), ("b", 59), ("c", 61), ("d", 190)])
    assert insights.heatmap(r) == [{"start": 0, "count": 2, "samples": ["a", "b"]}, {"start": 60, "count": 1, "samples": ["c"]}, {"start": 180, "count": 1, "samples": ["d"]}]          # 구간마다 질문 글 몇 개(그래프에 마우스를 올리면 보인다)


def test_clusters_group_similar_questions_and_small_ones_are_kept_and_marked(tmp_path):
    db = tmp_path / "i.db"
    corpus.seed_questions("v1", rows_for([("한계비용 은 추가 비용 이 뭐예요 첫째", 100), ("한계비용 은 추가 비용 이 뭐예요 둘째", 110), ("한계비용 은 추가 비용 이 뭐예요 셋째", 130),
                                          ("독점 기업 가격 은", 900), ("출석 인정 은 어떻게", 50)]), db)
    out = insights.insights("v1", embedder=fake_embed, llm=lambda m, max_tokens=900: "[]", db_path=db)
    assert out["total"] == 5 and out["synthetic"] is True
    assert [c["size"] for c in out["clusters"]] == [3, 1, 1]                 # 질문이 적은 과목에서도 한 건짜리가 사라지지 않는다 (ADR-0014)
    assert [c["small"] for c in out["clusters"]] == [False, True, True] and out["hidden"]["questions"] == 0
    c = out["clusters"][0]
    assert c["t_min"] == 100 and c["t_max"] == 130 and c["share"] == 0.6 and len(c["examples"]) == 3


def test_the_model_only_merges_groups_and_names_them_counts_come_from_code(tmp_path):
    db = tmp_path / "i.db"
    texts = [("코르티솔 이 뭐예요", 10), ("코르티솔 이 뭐예요 정말", 20), ("코르티솔 이 뭐예요 진짜", 30),
             ("스트레스 호르몬 분비 는", 40), ("스트레스 호르몬 분비 는 왜", 50), ("스트레스 호르몬 분비 는 어떻게", 60)]
    corpus.seed_questions("v1", rows_for(texts), db)
    vecs = fake_embed([t for t, _ in texts])
    micro = insights.cluster_indices(vecs, 0.6)
    assert len(micro) >= 2
    calls = []

    def llm(messages, max_tokens=900):
        calls.append(messages[0]["content"])
        return json.dumps([{"label": "코르티솔과 스트레스", "members": list(range(1, len(micro) + 1))}])     # 모두 한 주제로 합친다
    out = insights.insights("v1", embedder=fake_embed, llm=llm, db_path=db, thr=None)
    assert len(out["clusters"]) == 1 and out["clusters"][0]["label"] == "코르티솔과 스트레스" and out["clusters"][0]["size"] == 6
    assert len(calls) == 1 and "#1" in calls[0]


def test_a_broken_model_answer_falls_back_to_the_first_groups_and_loses_no_question(tmp_path):
    db = tmp_path / "i.db"
    texts = [(f"한계비용 질문 {i}", i * 10) for i in range(4)]
    corpus.seed_questions("v1", rows_for(texts), db)
    out = insights.insights("v1", embedder=fake_embed, llm=lambda m, max_tokens=900: "죄송합니다 모르겠어요", db_path=db)
    assert sum(c["size"] for c in out["clusters"]) == 4


def test_off_lecture_questions_are_listed_separately_under_their_topic_names(tmp_path):
    db = tmp_path / "i.db"
    rows = rows_for([("한계비용 은 추가 비용 이 뭐예요 첫째", 100), ("한계비용 은 추가 비용 이 뭐예요 둘째", 110)]) \
        + rows_for([("한계비용 은 추가 비용 이 뭐예요 셋째", 130), ("출석 인정 은 어떻게", 50)], outcome="insufficient")
    corpus.seed_questions("v1", rows, db)
    out = insights.insights("v1", embedder=fake_embed, llm=lambda m, max_tokens=900: "[]", db_path=db)
    assert sum(c["size"] for c in out["outside"]) == 2 == out["insufficient"]          # 강의 밖 질문만, 숫자는 코드가 센다
    big = next(c for c in out["outside"] if "한계비용" in c["label"])
    assert big["size"] == 1 and big["examples"] == ["한계비용 은 추가 비용 이 뭐예요 셋째"]      # 같은 주제의 강의 안 질문은 예시에 섞이지 않는다
    assert insights.light("v1", db)["outside"] == []                                     # AI 없이 먼저 보이는 화면에는 아직 없다


def test_forwarded_count_and_real_questions_are_reported(tmp_path):
    db = tmp_path / "i.db"
    corpus.log_question("v1", 12.0, "질문", "insufficient", 0.1, "2026-11-10", db)
    corpus.add_forward("v1", 12.0, "교수님 질문", "2026-11-10", db)
    out = insights.insights("v1", embedder=fake_embed, llm=lambda m, max_tokens=900: "[]", db_path=db)
    assert out["total"] == 1 and out["insufficient"] == 1 and out["forwarded"] == 1 and out["synthetic"] is False


def test_seeding_replaces_only_synthetic_questions(tmp_path):
    db = tmp_path / "i.db"
    corpus.log_question("v1", 1.0, "진짜 질문", "answered", 0.5, "2026-11-10", db)
    corpus.seed_questions("v1", rows_for([("가상 하나", 5)]), db)
    corpus.seed_questions("v1", rows_for([("가상 둘", 6), ("가상 셋", 7)]), db)
    texts = [r["text"] for r in corpus.load_questions("v1", db)]
    assert "진짜 질문" in texts and "가상 하나" not in texts and len(texts) == 3


def test_heatmap_samples_are_limited_deduped_and_truncated():
    rows = [{"t": 5.0, "text": "같은 질문"}, {"t": 6.0, "text": "같은 질문"}, {"t": 7.0, "text": "가" * 200}, {"t": 8.0, "text": "다른 질문"}, {"t": 9.0, "text": "또 다른 질문"}, {"t": 10.0, "text": None}]
    (b,) = insights.heatmap(rows)
    assert b["count"] == 6 and b["samples"] == ["같은 질문", "가" * 80, "다른 질문"]


def test_bin_size_grows_with_the_video_so_the_chart_keeps_a_readable_bar_count():
    from server import insights as ins
    assert ins.bin_for(20 * 60) == 60 and ins.bin_for(30 * 60) == 60          # 짧은 영상은 1분 단위
    assert ins.bin_for(47.6 * 60) == 120 and ins.bin_for(73.5 * 60) == 180     # 실제 영상 길이(알고리즘 2개)는 2분, 3분 단위
    assert ins.bin_for(100 * 3600) == 1800                                     # 아무리 길어도 상한
    for minutes in (10, 47.6, 73.5, 120, 180):
        bars = (minutes * 60) / ins.bin_for(minutes * 60)
        assert bars <= ins.MAX_BARS + 1e-9                                      # 막대는 30개 이하


def test_non_content_groups_are_not_topics_but_still_counted(tmp_path):
    db = tmp_path / "i.db"
    corpus.seed_questions("v1", rows_for([("한계비용 은 추가 비용 이 뭐예요 첫째", 100), ("한계비용 은 추가 비용 이 뭐예요 둘째", 110),
                                          ("출석 인정 은 어떻게", 50)]), db)

    def llm(messages, max_tokens=900):
        body = messages[0]["content"]
        assert '"kind"' in body                                                    # 이름과 함께 수업 내용인지 가린다
        groups = [line for line in body.splitlines() if line.startswith("#")]
        n_att = next(line.split()[0][1:] for line in groups if "출석" in line)
        n_cost = next(line.split()[0][1:] for line in groups if "한계비용" in line)
        return json.dumps([{"label": "한계비용", "kind": "content", "members": [int(n_cost)]}, {"label": "출석 문의", "kind": "other", "members": [int(n_att)]}], ensure_ascii=False)
    out = insights.insights("v1", embedder=fake_embed, llm=llm, db_path=db)
    assert [c["label"] for c in out["clusters"]] == ["한계비용"] and out["total"] == 3
    assert out["not_content"] == {"clusters": 1, "questions": 1}


def test_instructor_screen_writes_with_the_answer_model_and_a_different_family_checks_supplements():
    # 11/28: 교수자 화면의 글도 gpt-6-luna가 쓴다. 보충 자료 판정은 그와 다른 계열의 첫 판정 모델이 한다(같은 계열은 같은 실수를 놓친다, ADR-0016)
    from server import config, supplement
    assert config.INSIGHT_MODEL == "gpt-6-luna" == config.CHAT_MODEL
    assert supplement.check_model() == config.REVIEW_MODELS[0] and not supplement.check_model().startswith("gpt")
