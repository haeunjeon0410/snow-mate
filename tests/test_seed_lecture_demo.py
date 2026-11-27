"""대본에서 만드는 시연용 가상 질문 (tools/seed_lecture_demo.py, ADR-0055).
합격 기준: ① 질문의 시점은 그 질문을 낳은 대본 구간 안이다 ② 이야기 구간(인사·공지)에는 질문이 없고 가장 어려운 예제 구간에 몰린다 ③ 같은 글은 한 번만, 수업 운영 질문과 그 구간에 없는 숫자를 쓴 글은 버린다
④ 강의 밖 심화 질문만 「강의 밖」으로 남는다 ⑤ 물은 날은 강의가 올라온 날과 오늘 사이다 ⑥ 실제 질문은 건드리지 않는다 ⑦ 같은 입력이면 같은 결과."""
import datetime as dt
import json
import random

import pytest

from conftest import fake_embed
from server import corpus
from tools import seed_lecture_demo as demo


def _chunks(n=12, sec=60.0):
    return [{"kind": "speech", "start": i * sec, "end": (i + 1) * sec, "text": f"구간 {i} 설명 리스료 {100 + i}원"} for i in range(n)]


def test_windows_group_the_transcript_in_time_order():
    wins = demo.windows(list(reversed(_chunks())) + [{"kind": "slide", "page": 1, "text": "쪽", "start": None, "end": None}])
    assert [(w["start"], w["end"]) for w in wins] == [(0.0, 180.0), (180.0, 360.0), (360.0, 540.0), (540.0, 720.0)]          # 3분쯤씩, 강의안 쪽은 빼고
    assert wins[0]["text"].startswith("구간 0") and "구간 2" in wins[0]["text"] and "구간 3" not in wins[0]["text"]
    assert demo.windows([{"kind": "slide", "page": 1, "text": "쪽", "start": None, "end": None}]) == []


def test_quotas_leave_talk_empty_and_pile_up_on_the_hardest_examples():
    marks = [{"kind": "talk", "hard": 0, "topic": ""}, {"kind": "concept", "hard": 1, "topic": ""}, {"kind": "concept", "hard": 2, "topic": ""},
             {"kind": "example", "hard": 3, "topic": ""}, {"kind": "talk", "hard": 1, "topic": ""}, {"kind": "example", "hard": 1, "topic": ""}]
    got = demo.quotas(marks, 14, random.Random(1))
    assert sum(got) == 14 and got[0] == 0 and got[4] == 0                       # 인사·공지 구간에는 질문이 없다
    assert got[3] == max(got) and got[3] > got[2] > got[1] and got[3] <= demo.MAX_PER_WINDOW
    assert demo.quotas([{"kind": "talk", "hard": 0, "topic": ""}], 10, random.Random(1)) == [0]
    assert max(demo.quotas(marks, 200, random.Random(1))) <= demo.MAX_PER_WINDOW      # 한 구간에 한없이 몰리지 않는다


def test_slots_fix_shape_tone_and_length_for_each_question():
    marks = [{"kind": "concept", "hard": 2, "topic": ""}, {"kind": "example", "hard": 3, "topic": ""}, {"kind": "talk", "hard": 2, "topic": ""}]
    plan = demo.slots(marks, [3, 6, 1], random.Random(3))
    assert [s["id"] for s in plan] == [f"s{i}" for i in range(1, 11)] and [s["w"] for s in plan] == [1] * 3 + [2] * 6 + [3]
    assert not any(s["shape"] == "step" for s in plan if s["w"] != 2)                # 계산 단계를 묻는 꼴은 예제 풀이 구간에서만
    assert [s["same"] for s in plan if s["w"] == 2] == [True, True, True, False, False, False] and not any(s["same"] for s in plan if s["w"] != 2)
    assert not any(s["shape"] in ("vague", "beyond") for s in plan if s["same"])      # 같은 점을 묻는 자리는 무엇을 묻는지 드러난다
    assert sum(s["shape"] == "beyond" for s in plan) == 1 and all(s["tone"] in ("반말", "존댓말") for s in plan)
    assert not any(s["shape"] == "beyond" for s in plan if s["w"] == 3)                # 이야기 구간에는 심화 질문도 두지 않는다


def test_parse_keeps_only_questions_that_come_from_their_segment():
    plan = [{"id": f"s{i}", "w": 1, "shape": shape, "note": "", "tone": "반말", "length": "", "same": False}
            for i, shape in enumerate(["what", "why", "step", "beyond", "what", "what", "vague", "what"], 1)]
    wins = [{"start": 0.0, "end": 180.0, "text": "잔존가치보증이 15,000원일 때 10% 로 할인한다"}]
    reply = json.dumps({"questions": [
        {"id": "s1", "q": "잔존가치보증이 뭐야", "pos": 0.2},
        {"id": "s2", "q": "잔존가치보증이 뭐야?", "pos": 0.4},                      # 문장부호만 다른 같은 글
        {"id": "s3", "q": "15,000원은 어떻게 나와요?", "pos": 2},
        {"id": "s4", "q": "IFRS 16에서는 어떻게 해요?", "pos": 0.5},                # 강의 밖 심화: 구간에 없는 숫자도 된다
        {"id": "s5", "q": "기말 시험에 나와요?", "pos": 0.5},                        # 수업 운영 질문
        {"id": "s6", "q": "371,904원은 뭐예요", "pos": 0.5},                         # 이 구간의 대본에 없는 숫자
        {"id": "s7", "q": "여기 이해가 안 돼요", "pos": "x"},
        {"id": "s8", "q": "租赁付款은 뭐예요", "pos": 0.5},                           # 다른 언어가 섞였다
        {"id": "s99", "q": "없는 자리", "pos": 0.5}]}, ensure_ascii=False)
    got = demo.parse_questions(reply, plan, wins)
    assert [(g["q"], g["beyond"]) for g in got] == [("잔존가치보증이 뭐야", False), ("15,000원은 어떻게 나와요?", False), ("IFRS 16에서는 어떻게 해요?", True), ("여기 이해가 안 돼요", False)]
    assert [g["pos"] for g in got] == [0.2, 1.0, 0.5, 0.5]                            # 자리는 0~1로, 못 읽으면 가운데
    assert demo.parse_questions("모델이 JSON을 내지 않았다", plan, wins) == []


def test_build_places_each_question_inside_its_segment_and_between_release_and_today():
    wins = demo.windows(_chunks())
    items = [{"w": w, "q": f"질문 {w}-{k}", "pos": k / 4, "beyond": k == 3, "shape": "what"} for w in range(1, 5) for k in range(5)]
    released, today = dt.date(2026, 11, 20), dt.date(2026, 11, 24)
    rows = demo.build(items, wins, released, 7, today)
    for r, it in zip(rows, items):
        w = wins[it["w"] - 1]
        assert w["start"] <= r["t"] <= min(w["end"] + demo.ASK_DELAY[1], wins[-1]["end"])          # 그 말을 듣고 조금 뒤, 영상 끝을 넘지 않는다
        assert released.isoformat() <= r["day"] <= today.isoformat()
        assert r["outcome"] == ("insufficient" if it["beyond"] else "answered")
    assert rows == demo.build(items, wins, released, 7, today) and rows != demo.build(items, wins, released, 8, today)


@pytest.fixture
def db(tmp_path, monkeypatch):
    p = tmp_path / "t.db"
    monkeypatch.setattr(corpus.config, "DB_PATH", p)
    ch = _chunks()
    corpus.save_chunks("v1", "11주차(1)", "speech", ch, fake_embed([c["text"] for c in ch]), p)
    corpus.set_meta("v1", course="c1", course_title="재무회계", week=11, path=p)
    return p


def test_generate_asks_twice_and_every_question_lands_in_the_segment_it_was_written_from(db):
    calls = []

    def chat(messages, max_tokens):
        calls.append(messages)
        if len(calls) == 1:                                                     # ① 구간의 종류
            return json.dumps({"windows": [{"w": 1, "kind": "talk", "hard": 0, "topic": "공지"}, {"w": 2, "kind": "concept", "hard": 1, "topic": "개념"},
                                           {"w": 3, "kind": "example", "hard": 3, "topic": "예제"}, {"w": 4, "kind": "concept", "hard": 2, "topic": "정리"}]}, ensure_ascii=False)
        ids = [line.split()[0] for line in messages[1]["content"].split("[자리]")[1].splitlines() if line.strip().startswith("s")]
        return json.dumps({"questions": [{"id": i, "q": f"리스료가 뭐예요 {chr(0xAC00 + int(i[1:]))}", "pos": 0.5} for i in ids]}, ensure_ascii=False)          # 자리마다 다른 글 (숫자는 쓰지 않는다: 구간에 없는 숫자는 버려진다)
    items, wins, marks = demo.generate("v1", 12, 7, chat=chat, db_path=db)
    assert len(calls) == 2 and "[W1 0:00~3:00]" in calls[0][1]["content"] and "W1:" not in calls[1][1]["content"].split("[자리]")[1]      # 이야기 구간에는 자리를 주지 않는다
    assert len(items) == 12 and not any(it["w"] == 1 for it in items) and max(sum(it["w"] == w for it in items) for w in (2, 3, 4)) == sum(it["w"] == 3 for it in items)
    rows = demo.build(items, wins, dt.date(2026, 11, 20), 7, dt.date(2026, 11, 28))
    assert all(wins[r["w"] - 1]["start"] <= r["t"] <= wins[-1]["end"] for r in rows)
    corpus.log_question("v1", 5.0, "실제 질문", "answered", 0.8, "2026-11-27", db)
    corpus.seed_questions("v1", [{"text": "예전 가상 질문", "t": 1.0, "outcome": "answered", "day": "2026-11-20"}], db)
    assert corpus.seed_questions("v1", rows, db) == 12
    with corpus.connect(db) as con:
        got = con.execute("SELECT text, synthetic FROM questions WHERE video_id='v1' ORDER BY id").fetchall()
    assert ("실제 질문", 0) in got and ("예전 가상 질문", 1) not in got and sum(s for _, s in got) == 12          # 예전 가상 질문만 바뀌고 실제 질문은 그대로


def test_a_lecture_without_a_transcript_is_refused(tmp_path):
    p = tmp_path / "t.db"
    corpus.save_chunks("v2", "자료만", "slide", [{"page": 1, "text": "리스 요약"}], fake_embed(["리스 요약"]), p)
    with pytest.raises(ValueError, match="대본"):
        demo.generate("v2", 10, 7, chat=lambda m, max_tokens: "{}", db_path=p)
    with pytest.raises(ValueError, match="강의 내용이 없어요"):
        demo.generate("none", 10, 7, chat=lambda m, max_tokens: "{}", db_path=p)
