"""용어 보정(T30d): 받아쓰기 오류 교정만 반영하고, 고쳐 쓰기·말 보태기·띄어쓰기만 바꾼 것은 버린다. 모델은 가짜로 바꿔 시험한다."""
import json
import re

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


def test_fix_batch_applies_only_accepted_edits():
    def fake(messages, **kw):          # 맞는 교정, 고쳐 쓰기, 원문에 없는 낱말, 말 보태기를 섞어 제안한다
        return ('```json\n[{"i":1,"old":"리스율","new":"리스료"},{"i":1,"old":"부담","new":"책임"},'
                '{"i":1,"old":"없는말","new":"있는말"},{"i":1,"old":"제공자","new":"리스제공자"}]\n```')
    out = terms.fix_batch(["리스율은 고정 리스율과 제공자의 부담이에요."], ["리스료"], chat=fake)
    assert out == ["리스료은 고정 리스료과 제공자의 부담이에요."]            # 조사는 모델이 짚은 낱말 바깥이라 그대로 둔다


def test_replace_all_does_not_double_an_existing_fix():
    assert terms._replace_all("리스를 하고 리스료를 낸다", "리스", "리스료") == "리스료를 하고 리스료를 낸다"


def test_fix_batch_survives_garbage_and_errors():
    text = "리스율을 계산할 때에는 내재이자율을 사용합니다."
    assert terms.fix_batch([text], ["리스료"], chat=lambda *a, **k: "고칠 곳이 없어요") == [text]
    assert terms.fix_batch([text], ["리스료"], chat=lambda *a, **k: "[1, 2]") == [text]

    def boom(*a, **k):
        raise RuntimeError("게이트웨이 오류")
    assert terms.fix_batch([text], ["리스료"], chat=boom) == [text]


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
        m = re.search(r"\[(\d+)\]\n[^\[]*리스율을", messages[1]["content"])                     # 묶음 호출: 덩어리 번호와 함께 답한다
        return json.dumps([{"i": int(m.group(1)), "old": "리스율을", "new": "리스료를"}]) if m else "[]"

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


def test_batch_applies_edits_to_the_right_chunk_and_ignores_bad_items():
    texts = ["첫 덩어리에는 고칠 것이 없습니다 그냥 문장입니다.", "둘째 덩어리에 리스율은 이렇게 적혔어요 그리고 계속됩니다.", "짧음"]
    reply = json.dumps([{"i": 2, "old": "리스율", "new": "리스료"}, {"i": 9, "old": "없는", "new": "범위밖"}, {"i": 1, "old": "문장", "new": "문단"}, "쓰레기", {"i": "x"}])
    out = terms.fix_batch(texts, ["리스료"], chat=lambda *a, **k: reply)
    assert out[1] == "둘째 덩어리에 리스료은 이렇게 적혔어요 그리고 계속됩니다." and out[0] == texts[0] and out[2] == "짧음"      # 번호가 맞는 교정만, 고쳐 쓰기(문장→문단)와 범위 밖은 버린다
    assert terms.fix_batch(texts, ["리스료"], chat=lambda *a, **k: "고칠 곳 없어요") == texts


def test_fix_many_makes_one_call_per_batch_not_per_chunk():
    calls = []
    texts = [f"이것은 {i}번째 덩어리의 받아쓰기 글입니다 충분히 깁니다." for i in range(12)]
    terms.fix_many(texts, ["용어"], chat=lambda messages, **k: (calls.append(1), "[]")[1], workers=1)
    assert len(calls) == 3                                               # 12개 / 5개씩 = 3번 (전에는 12번)


def test_a_valid_glossary_term_is_never_replaced_by_another_term():
    assert not terms.grounded("연장 선택권에", "종료선택권에", ["연장선택권", "종료선택권", "리스료"])
    assert terms.grounded("릴스료", "리스료", ["연장선택권", "리스료"])


def test_acronym_misheard_as_another_capital_is_fixed_only_toward_a_slide_term():
    t = ["NP-hard", "DAG", "greedy", "그리디"]
    assert terms.is_term_fix("MP", "NP") and terms.grounded("MP", "NP", t)                       # 「NP」를 「MP」로 받아씀
    assert terms.is_term_fix("MP하드니스라는", "NP하드니스라는") and terms.grounded("MP하드니스라는", "NP하드니스라는", t)
    assert terms.is_term_fix("DEG에서", "DAG에서") and terms.grounded("DEG에서", "DAG에서", t)
    assert not terms.grounded("MP", "XP", t)                                                     # 강의자료에 없는 약어로는 바꾸지 않는다
    assert not terms.grounded("BFS", "DFS", ["BFS", "DFS", "DAG"])                              # 이미 용어인 약어를 다른 용어로 바꾸지 않는다 (12/10: BFS 설명이 DFS로 바뀔 뻔했다)
    assert terms.grounded("GFS", "DFS", ["BFS", "DFS", "DAG"])
    assert not terms.is_term_fix("mp", "np")                                                     # 소문자 낱말은 약어 규칙이 아니다
    assert not terms.is_term_fix("MP", "NPC")                                                    # 길이가 다르다
    assert not terms.is_term_fix("MPI", "NPC")                                                   # 두 글자가 다르다
    assert terms.is_term_fix("그리드", "그리디") and terms.grounded("그리드", "그리디", t)          # 영어 용어의 한글 표기도 용어 목록에 있다


def test_fix_batch_corrects_a_misheard_acronym():
    out = terms.fix_batch(["P랑 MP랑 같다는 걸 증명하면 상금을 받아요."], ["NP", "NP-hard"],
                          chat=lambda m, **k: '[{"i": 1, "old": "MP", "new": "NP"}]')
    assert out == ["P랑 NP랑 같다는 걸 증명하면 상금을 받아요."]


def test_long_slides_are_sampled_across_the_whole_deck(tmp_path):
    db = tmp_path / "t.db"
    pages = [{"page": i, "text": ("앞부분 " if i < 50 else "뒷부분 최단경로 ") * 200} for i in range(100)]
    corpus.save_chunks("v", "v", "slide", pages, np.zeros((100, 4), dtype=np.float32), db)
    text = terms._slide_text("v", db)
    assert len(text) <= terms.MAX_SLIDE_CHARS and "최단경로" in text                               # 앞 14,000자만 보던 때는 뒷부분이 빠졌다


def test_an_accepted_acronym_fix_spreads_to_the_whole_lecture():
    texts = ["P랑 MP랑 같은지 증명하면 상금을 받아요 여러분.", "MP 하드니스 단원을 시작합니다 오늘은.", "MPI 라이브러리와는 상관없는 이야기입니다 그렇죠."]

    def chat(messages, **k):                                              # 모델은 첫 덩어리에서만 고칠 곳을 알려 준다
        return '[{"i": 1, "old": "MP랑", "new": "NP랑"}]'
    out = terms.fix_many(texts, ["NP", "NP-hard"], chat=chat, workers=1)
    assert out == ["P랑 NP랑 같은지 증명하면 상금을 받아요 여러분.", "NP 하드니스 단원을 시작합니다 오늘은.", "MPI 라이브러리와는 상관없는 이야기입니다 그렇죠."]
    assert terms.acronym_pair("3SET이", "3SAT이") == ("3SET", "3SAT")
    assert terms.spread_acronyms(["MP MP"], [("MP", "NP"), ("MP", "XP")]) == ["MP MP"]     # 같은 약어를 다른 말로 고친 교정끼리 부딪히면 쓰지 않는다
