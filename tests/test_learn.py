"""학생 복습·탐색 기능(R14~R16): 강조 찾기, 영상 후 요약, 확인퀴즈, 챕터, 검색, 먼저 알면 좋은 개념."""
import json
import re

import numpy as np
import pytest

from conftest import fake_embed
from server import corpus, emphasis, learn


def sent(i, text):
    return {"start": i * 10.0, "end": i * 10.0 + 10.0, "text": text}


SEGS = [sent(0, "오늘은 재귀를 배웁니다."), sent(1, "재귀 함수는 자기 자신을 호출하는 함수예요. 그래서 종료 조건이 꼭 필요합니다."),
        sent(2, "여기서 중요한 건 베이스 케이스예요."), sent(3, "이 부분은 중요하지 않으니까 넘어갈게요."), sent(4, "계산 결과가 나올 거예요."),
        sent(5, "이 식을 정리하면 이렇게 됩니다."), sent(6, "이건 시험에 꼭 나와요."), sent(7, "잘 보면."), sent(8, "하노이 탑은 원판을 옮기는 문제입니다."),
        sent(9, "합병 정렬은 배열을 반으로 나눕니다.")] + [sent(10 + i, f"그리고 다음 내용을 계속 설명합니다 {i}.") for i in range(20)]


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "l.db"
    chunks = corpus.chunk_segments(SEGS)
    corpus.save_chunks("v1", "재귀 제2장", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


def test_emphasis_ignores_negations_and_plain_words_but_keeps_real_cues():
    assert emphasis.score("여기서 중요한 건 베이스 케이스예요.")[0] >= 3
    assert emphasis.score("이건 시험에 꼭 나와요.")[0] >= 6
    assert emphasis.score("이 부분은 중요하지 않으니까 넘어갈게요.")[0] == 0           # 부정문
    assert emphasis.score("계산 결과가 나올 거예요.")[0] == 0                             # 「나올」만으로는 강조가 아니다
    assert emphasis.score("합병 정렬은 배열을 반으로 나눕니다.")[0] == 0


def test_candidates_come_from_the_transcript_in_time_order(db):
    c = emphasis.candidates("v1", db)
    assert [x["t"] for x in c] == sorted(x["t"] for x in c) and any("시험에 꼭" in x["text"] for x in c)
    assert all("중요하지 않" not in x["text"] for x in c)
    assert [x["i"] for x in c] == list(range(len(c)))


NAMES = ['스택', '큐', '트리', '그래프', '정렬', '탐색']


def fake_summary_llm(messages, max_tokens):
    text = messages[0]["content"]
    if "필기노트의 한 챕터" in text:                                                       # 챕터 노트 요청
        return json.dumps({"notes": [{"t": 3, "text": "재귀 함수는 자기 자신을 호출하는 함수라는 정의"}, {"t": 12, "text": "종료 조건이 필요한 이유는 호출이 끝나지 않기 때문이라는 설명"},
                                     {"t": 62, "text": "하노이 탑은 원판을 옮기는 문제로 정의되는 예시"}, {"t": 90, "text": "허구의 숫자 12345 가 나오는 문장"},
                                     {"t": 100, "text": "합병 정렬은 배열을 반으로 나누는 방법"}, {"t": 110, "text": "베이스 케이스로 호출이 멈추는 조건"}]}, ensure_ascii=False)
    ids = {int(m.group(1)): m.group(0) for m in re.finditer(r"#(\d+) \[", text)}
    want = [i for i in ids if "시험에 꼭" in text.split(f"#{i} [")[1].split("\n")[0]]
    return json.dumps({"one_line": "재귀 함수와 종료 조건", "terms": [],
                       "emphasis": [{"id": want[0], "label": "시험에 꼭 나와요."}, {"id": 999, "label": "없는 번호"}]}, ensure_ascii=False)


def test_summary_stars_the_points_that_contain_the_professors_emphasis(db):
    s = learn.summary("v1", llm=fake_summary_llm, db_path=db)
    assert [p["t"] for p in s["points"]] == sorted(p["t"] for p in s["points"])
    assert all("12345" not in p["text"] for p in s["points"])                         # 대본에 없는 숫자가 든 문장은 뺀다
    assert len(s["emphasis"]) == 1 and s["emphasis"][0]["quote"].endswith("시험에 꼭 나와요.") and 999 not in [e.get("id") for e in s["emphasis"]]
    star_t = s["emphasis"][0]["t"]
    starred = [p for p in s["points"] if p["star"]]
    assert starred and all(p["t"] <= star_t + learn.STAR_AHEAD for p in starred)


def test_without_speech_or_slides_summary_and_quiz_are_reported_not_invented(tmp_path):
    p = tmp_path / "n.db"
    with pytest.raises(learn.NoSpeech):
        learn.summary("nope", llm=lambda m, max_tokens: "{}", db_path=p)
    with pytest.raises(learn.NoSpeech):
        learn.quiz("nope", llm=lambda m, max_tokens: "{}", db_path=p)


def _slide_only_db(tmp_path):
    p = tmp_path / "sl.db"
    texts = [f"재귀 함수는 자기 자신을 호출하는 함수입니다 {i}" for i in range(4)]
    corpus.save_chunks("s1", "교재만", "slide", [{"kind": "slide", "page": i + 1, "text": t} for i, t in enumerate(texts)], fake_embed(texts), p)
    return p


def test_with_slides_only_summary_and_quiz_come_from_the_slides_without_times(tmp_path):
    p = _slide_only_db(tmp_path)
    pts = [{"text": f"재귀 함수의 호출 {i}"} for i in range(4)] + [{"text": "허구의 숫자 12345"}]
    s = learn.summary("s1", llm=lambda m, max_tokens: json.dumps({"one_line": "재귀 함수의 호출", "points": pts, "terms": []}, ensure_ascii=False), db_path=p)
    assert s["source"] == "slides" and len(s["points"]) == 4 and all(x["t"] is None for x in s["points"]) and s["emphasis"] == []     # 근거 밖 숫자가 든 문장은 뺀다
    good = {"q": "재귀 함수는 무엇을 호출하나요?", "choices": ["자기 자신", "다른 함수", "운영체제", "컴파일러"], "answer": 0, "evidence": "「재귀 함수는 자기 자신을 호출하는 함수입니다」", "t": 0}
    raw = json.dumps({"quiz": [{**good, "q": f"문제 {n} 번은 무엇을 호출하나요?"} for n in range(4)]}, ensure_ascii=False)
    out = learn.quiz("s1", llm=lambda m, max_tokens: raw, db_path=p)["items"]
    assert len(out) == 4 and all(it["t"] is None and not it["emphasized"] for it in out)


def test_a_continued_lecture_without_its_own_material_borrows_the_slides_of_the_same_topic(tmp_path):
    p = tmp_path / "sib.db"
    texts = [f"동적 계획법은 부분 문제의 답을 저장합니다 {i}" for i in range(4)]
    corpus.save_chunks("pdf-1", "3-dynamic_programming", "slide", [{"kind": "slide", "page": i + 1, "text": t} for i, t in enumerate(texts)], fake_embed(texts), p)
    for vid, title in (("pdf-1", "3-dynamic_programming"), ("v-2", "260929-3-dynamic_programming(2)"), ("v-x", "260929-4-greedy(1)")):
        corpus.set_meta(vid, course="c1", week=4, title=title, path=p)
    with corpus.connect(p) as con:
        con.execute("UPDATE videos SET title=? WHERE id='pdf-1'", ("3-dynamic_programming",))
    assert len(corpus.sibling_slides("v-2", p)) == 4 and corpus.sibling_slides("v-x", p) == []       # 이름의 날짜·회차를 뗀 주제가 같은 것만
    pts = [{"text": f"부분 문제의 답 저장 {i}"} for i in range(4)]
    s = learn.summary("v-2", llm=lambda m, max_tokens: json.dumps({"one_line": "동적 계획법", "points": pts, "terms": []}, ensure_ascii=False), db_path=p)
    assert s["source"] == "slides" and len(s["points"]) == 4


def test_quiz_keeps_valid_questions_shuffles_answers_and_drops_ungrounded_ones(db):
    good = {"q": "재귀 함수는 무엇을 호출하나요?", "choices": ["자기 자신", "다른 함수", "운영체제", "컴파일러"], "answer": 0, "why": "재귀 함수는 자기 자신을 호출하는 함수예요.", "t": 12, "emphasized": False}
    items = [good, {**good, "q": "종료 조건은 어떨 때 필요한가요 12345?"}, {**good, "choices": ["같음", "같음", "다름", "또 다름"]}, {**good, "answer": 7}] + \
            [{**good, "q": f"문제 {n} 번은 무엇을 호출하나요?"} for n in range(3)]
    raw = json.dumps({"quiz": items}, ensure_ascii=False)
    out = learn.quiz("v1", llm=lambda m, max_tokens: raw, db_path=db)["items"]
    assert len(out) == 4                                                              # 숫자가 근거 밖인 문제, 보기가 겹치는 문제, 정답 번호가 잘못된 문제는 버린다
    assert all(it["choices"][it["answer"]] == "자기 자신" for it in out)
    assert len({it["answer"] for it in out}) > 1                                      # 정답 자리가 한쪽에 몰리지 않는다
    assert learn.quiz("v1", llm=lambda m, max_tokens: raw, db_path=db) == learn.quiz("v1", llm=lambda m, max_tokens: raw, db_path=db)
    with pytest.raises(ValueError):
        learn.quiz("v1", llm=lambda m, max_tokens: json.dumps({"quiz": [good]}), db_path=db)          # 3개도 안 되면 만들지 않는다


def test_search_finds_exact_phrases_first_and_then_similar_content(db):
    r = learn.search("v1", "하노이 탑", embedder=fake_embed, db_path=db)
    assert r["items"] and r["items"][0]["exact"] is True and abs(r["items"][0]["t"] - 80.0) < 20
    r2 = learn.search("v1", "원판 옮기는 문제", embedder=fake_embed, db_path=db)
    assert any(abs(i["t"] - 80.0) < 30 for i in r2["items"])


def test_a_word_said_everywhere_is_found_across_the_whole_video_not_only_the_start(monkeypatch):
    segs = [{"start": i * 60.0, "text": f"여기서 리스료를 계산합니다 {i}"} for i in range(60)]          # 1시간 동안 1분마다 나오는 낱말
    monkeypatch.setattr(learn.subtitles, "segments", lambda vid, path=None: segs)
    monkeypatch.setattr(learn, "_speech", lambda vid, path=None: ([], np.zeros((0, 4), dtype=np.float32)))
    ts = [i["t"] for i in learn.search("v1", "리스료", db_path="x")["items"]]
    assert len(ts) == 6 and ts[0] == 0.0 and ts[-1] == 59 * 60.0 and ts == sorted(ts)          # 앞 6분이 아니라 처음부터 끝까지 고르게


def test_chapters_split_where_the_topic_changes_and_titles_come_from_one_model_call(tmp_path):
    p = tmp_path / "c.db"
    segs = []
    for i in range(90):
        topic = "한계비용 은 추가 로 드는 비용 이다" if i < 45 else "독점 기업 은 가격 을 직접 정한다"
        segs.append({"start": i * 20.0, "end": i * 20.0 + 20.0, "text": f"{topic} 문장{i}"})
    chunks = corpus.chunk_segments(segs)
    corpus.save_chunks("v2", "경제", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    calls = []

    def llm(m, max_tokens):
        calls.append(1)
        n = int(m[0]["content"].strip().splitlines()[-1].split(".")[0])
        return json.dumps([f"제목{k}" for k in range(n)], ensure_ascii=False)
    out = learn.chapters("v2", llm=llm, db_path=p)["chapters"]
    assert len(calls) == 1 and out[0]["t"] == 0 and len(out) >= 2
    assert any(abs(c["t"] - 900.0) < 200 for c in out[1:])                         # 15분 근처(주제가 바뀌는 곳)에서 나뉜다
    bad = learn.chapters("v2", llm=lambda m, max_tokens: "아무 말", db_path=p)
    assert all(c["title"].endswith("번째 구간") for c in bad["chapters"]) and bad["_store"] is False


def test_prereq_points_to_earlier_weeks_only_and_stays_quiet_without_course_info(tmp_path):
    p = tmp_path / "p.db"
    base = "재귀 함수 베이스 케이스 종료 조건 호출 스택"
    cur = [{"kind": "speech", "start": i * 60.0, "end": i * 60.0 + 60, "text": f"{base} 이번 주 내용 {i}"} for i in range(4)]
    corpus.save_chunks("w3", "재귀 3주", "speech", cur, fake_embed([c["text"] for c in cur]), p)
    old = [{"kind": "slide", "page": k + 1, "text": f"{base} 지난 주 슬라이드 {k}"} for k in range(3)]
    corpus.save_chunks("pdf-1-w1", "함수 기초", "slide", old, fake_embed([c["text"] for c in old]), p)
    later = [{"kind": "slide", "page": 1, "text": f"{base} 나중 주 슬라이드"}]
    corpus.save_chunks("pdf-1-w9", "나중 내용", "slide", later, fake_embed([c["text"] for c in later]), p)
    assert learn.prereq("w3", llm=lambda m, max_tokens: "[]", db_path=p)["items"] == []              # 강좌 정보가 없다
    corpus.set_meta("w3", course="1", course_title="알고리즘", week=3, title="재귀 3주", db_path=p) if False else None
    for vid, wk in (("w3", 3), ("pdf-1-w1", 1), ("pdf-1-w9", 9)):
        corpus.set_meta(vid, course="1", course_title="알고리즘", week=wk, title=vid, overwrite=True, path=p)
    out = learn.prereq("w3", llm=lambda m, max_tokens: json.dumps([{"name": "함수 호출", "recap": ["재귀 함수는 종료 조건에서 멈춤", "호출 스택에 쌓임"]}], ensure_ascii=False), db_path=p)["items"]
    assert [i["video_id"] for i in out] == ["pdf-1-w1"] and out[0]["where"].startswith("1주차") and out[0]["name"] == "함수 호출" and out[0]["recap"] == ["재귀 함수는 종료 조건에서 멈춤", "호출 스택에 쌓임"]


def test_a_star_goes_to_the_point_that_explains_the_emphasis_even_when_it_starts_a_few_seconds_later():
    pts = [{"t": 0.0}, {"t": 229.0}, {"t": 580.0}, {"t": 1000.0}]
    learn.assign_stars(pts, [{"t": 575.0}, {"t": 700.0}])                 # 575초의 말은 곧 시작하는 580초 요약의 내용, 700초는 580초 요약 안
    assert [p["star"] for p in pts] == [False, False, True, False]
    pts = [{"t": 30.0}, {"t": 400.0}]
    learn.assign_stars(pts, [{"t": 5.0}])                                  # 첫 요약보다 앞의 말은 첫 요약에 붙는다
    assert [p["star"] for p in pts] == [True, False]


def test_a_sentence_that_points_back_is_shown_together_with_the_sentence_it_points_to(tmp_path):
    segs = [sent(0, "반환 계약에서는 미래 현금 흐름이 달라집니다."), sent(1, "저 부분에는 꼭 별표 표시를 해 주세요."), sent(2, "다음으로 넘어가겠습니다.")] + [sent(3 + i, f"계속 설명합니다 {i}.") for i in range(10)]
    p = tmp_path / "r.db"
    chunks = corpus.chunk_segments(segs)
    corpus.save_chunks("v9", "t", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    got = [c for c in emphasis.candidates("v9", p) if "별표" in c["text"]]
    assert got and "미래 현금 흐름" in got[0]["text"]


def test_quiz_scene_time_follows_the_quoted_evidence_not_the_models_wrong_time():
    chunks = [{"start": 0.0, "text": "오늘은 재귀를 배웁니다 함수가 자기 자신을 호출합니다"}, {"start": 3000.0, "text": "제공자의 내재 이자율을 모르면 이용자의 증분차입 이자율을 이용합니다"}]
    why = "교수님은 “제공자의 내재 이자율을 모르면 이용자의 증분차입 이자율을 이용합니다”라고 설명하셨어요."
    assert learn._locate(why, chunks, 0.0) == 3000.0                                  # 모델이 0초라고 적어도 인용한 문장이 있는 곳
    assert learn._locate("근거가 따옴표 없이 적혔어요", chunks, 0.0) == 0.0               # 인용이 없으면 모델의 시점
    assert learn._locate("“전혀 다른 내용의 인용 문장이에요 정말로”", chunks, 7.0) == 7.0   # 대본에 없는 인용이면 모델의 시점


def test_every_chapter_gets_its_own_note_request_so_no_part_of_the_video_is_left_empty(tmp_path):
    """한 번에 영상 전체를 쓰게 하면 구간을 비우거나 목차처럼 짧아져서(F88), 챕터마다 따로 요청해 받는다."""
    segs = [sent(i, f"{i}번째 구간의 재귀 개념을 설명합니다. 종료 조건이 필요해요.") for i in range(150)]          # 25분
    p = tmp_path / "g.db"
    chunks = corpus.chunk_segments(segs)
    corpus.save_chunks("g1", "긴 강의", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    calls = []

    def llm(messages, max_tokens):
        text = messages[0]["content"]
        if "필기노트의 한 챕터" not in text:
            calls.append("main")
            return json.dumps({"one_line": "재귀", "terms": [], "emphasis": []}, ensure_ascii=False)
        calls.append("note")
        m = re.search(r"\[대본 [^\]]*\]\n\[(\d+):(\d+)\] ", text)
        t = int(m.group(1)) * 60 + int(m.group(2))
        return json.dumps({"notes": [{"t": t + k, "text": f"노트 {chr(0xAC00 + (t + k) % 2000)}{chr(0xB000 + (t + k) % 1500)} 사례 {chr(0xB800 + (t * 3 + k) % 1700)}{chr(0xC000 + (t + 5 * k) % 1900)}"} for k in range(3)]}, ensure_ascii=False)

    s = learn.summary("g1", llm=llm, db_path=p)
    n_chapters = len(learn._chapter_edges(chunks, fake_embed([c["text"] for c in chunks]))) - 1
    assert calls.count("main") == 1 and calls.count("note") == n_chapters >= 1 and len(s["points"]) == 3 * n_chapters
    assert [x["t"] for x in s["points"]] == sorted(x["t"] for x in s["points"])


def test_a_prereq_without_any_recap_is_dropped_instead_of_listing_only_a_table_of_contents(tmp_path):
    p = tmp_path / "q.db"
    base = "재귀 함수 베이스 케이스 종료 조건 호출 스택"
    cur = [{"kind": "speech", "start": i * 60.0, "end": i * 60.0 + 60, "text": f"{base} 이번 주 {i}"} for i in range(4)]
    corpus.save_chunks("w3", "재귀 3주", "speech", cur, fake_embed([c["text"] for c in cur]), p)
    old = [{"kind": "slide", "page": k + 1, "text": f"{base} 지난 주 슬라이드 {k}"} for k in range(3)]
    corpus.save_chunks("pdf-1-w1", "함수 기초", "slide", old, fake_embed([c["text"] for c in old]), p)
    for vid, wk in (("w3", 3), ("pdf-1-w1", 1)):
        corpus.set_meta(vid, course="1", course_title="알고리즘", week=wk, title=vid, overwrite=True, path=p)
    out = learn.prereq("w3", llm=lambda m, max_tokens: json.dumps([{"name": "함수 호출", "recap": []}], ensure_ascii=False), db_path=p)["items"]
    assert out == []
    # 비슷해 보여도 이 영상을 이해하는 데 필요 없다고 본 개념(needed: false)은 뺀다. needed가 없으면 전처럼 둔다
    recap = ["재귀 함수는 종료 조건에서 멈춤"]
    assert learn.prereq("w3", llm=lambda m, max_tokens: json.dumps([{"name": "가득조건", "recap": recap, "needed": False}], ensure_ascii=False), db_path=p)["items"] == []
    assert [i["name"] for i in learn.prereq("w3", llm=lambda m, max_tokens: json.dumps([{"name": "함수 호출", "recap": recap}], ensure_ascii=False), db_path=p)["items"]] == ["함수 호출"]


def test_the_same_prereq_concept_from_two_materials_is_shown_once(tmp_path):
    p = tmp_path / "d.db"
    bases = {"pdf-1-a": "재귀 함수 베이스 케이스 종료 조건 호출 스택", "pdf-1-b": "부분 집합 백트래킹 가지치기 상태 공간 트리"}          # 앞 주차 자료 두 개가 이 영상의 서로 다른 구간과 닮았다
    cur = [{"kind": "speech", "start": i * 60.0, "end": i * 60.0 + 60, "text": f"{list(bases.values())[i // 2]} 이번 주 {i}"} for i in range(4)]
    corpus.save_chunks("w3", "재귀 3주", "speech", cur, fake_embed([c["text"] for c in cur]), p)
    for vid, base in bases.items():
        old = [{"kind": "slide", "page": k + 1, "text": f"{base} 지난 주 슬라이드 {k}"} for k in range(3)]
        corpus.save_chunks(vid, vid, "slide", old, fake_embed([c["text"] for c in old]), p)
    for vid, wk in (("w3", 3), ("pdf-1-a", 1), ("pdf-1-b", 2)):
        corpus.set_meta(vid, course="1", course_title="알고리즘", week=wk, title=vid, overwrite=True, path=p)
    for names, want in ((["부분집합 합 백트래킹", "부분집합 합의 정확성"], ["부분집합 합 백트래킹"]),          # 11/24 실제로 나온 두 이름
                        (["유효이자율법", "사채 상각표"], ["유효이자율법", "사채 상각표"])):                   # 다른 개념은 둘 다
        reply = json.dumps([{"name": n, "recap": ["재귀 함수는 종료 조건에서 멈춤"]} for n in names], ensure_ascii=False)
        assert [i["name"] for i in learn.prereq("w3", llm=lambda m, max_tokens: reply, db_path=p)["items"]] == want


def test_quiz_keeps_option_notes_in_the_shuffled_order_and_drops_malformed_notes(db):
    notes = ["O. 재귀 함수는 자기 자신을 호출함", "X. 다른 함수를 부르는 것은 일반 호출임", "X. 운영체제가 호출하지 않음", "X. 컴파일러는 호출하지 않음"]
    good = {"q": "재귀 함수는 무엇을 호출하나요?", "choices": ["자기 자신", "다른 함수", "운영체제", "컴파일러"], "answer": 0, "concept": "재귀 함수", "choice_notes": notes,
            "evidence": "「재귀 함수는 자기 자신을 호출하는 함수예요」", "t": 12, "emphasized": False}
    bad = {**good, "q": "재귀 함수는 무엇을 부르나요?", "choice_notes": ["X. 틀림", "O. 맞음", "X. 틀림", "X. 틀림"]}                    # 정답이 아닌 보기에 O가 붙었다
    items = [good, {**good, "q": "재귀 함수가 호출하는 대상은 무엇인가요?"}, {**good, "q": "재귀 호출이 되풀이하는 대상은 무엇인가요?"}, bad]
    out = learn.quiz("v1", llm=lambda m, max_tokens: json.dumps({"quiz": items}, ensure_ascii=False), db_path=db)["items"]
    assert len(out) == 4
    for it in out[:3]:
        assert it["notes"] is not None and it["notes"][it["answer"]].startswith("O.") and sum(n.startswith("O.") for n in it["notes"]) == 1
        assert it["choices"][it["answer"]] == "자기 자신" and it["concept"] == "재귀 함수" and it["why"] == "재귀 함수는 자기 자신을 호출함"
    assert out[3]["notes"] is None                                                       # 해설 형식이 어긋난 문제는 해설 없이 문제만 낸다


def test_summary_keeps_grounded_terms_and_the_one_line(db):
    def llm(messages, max_tokens):
        if "필기노트의 한 챕터" in messages[0]["content"]:
            return json.dumps({"notes": [{"t": 3 + k, "text": f"**재귀 함수**는 {NAMES[k]}를 다루는 정의 {k}번"} for k in range(4)]}, ensure_ascii=False)
        return json.dumps({"one_line": "재귀 함수와 종료 조건",
                           "terms": [{"ko": "베이스 케이스", "en": "", "def": "재귀를 멈추는 조건"}, {"ko": "허구", "en": "", "def": "허구의 숫자 12345"}], "emphasis": []}, ensure_ascii=False)
    s = learn.summary("v1", llm=llm, db_path=db)
    assert s["headline"] == "재귀 함수와 종료 조건" and [t["ko"] for t in s["terms"]] == ["베이스 케이스"]            # 근거 밖 숫자가 든 용어 정의는 뺀다


def test_a_broken_json_answer_is_asked_again_once(db):
    calls = []

    def llm(messages, max_tokens):
        text = messages[-1]["content"]
        if "필기노트의 한 챕터" in text:
            return json.dumps({"notes": [{"t": 3 + k, "text": f"**재귀 함수**는 {NAMES[k]}를 다루는 정의 {k}번"} for k in range(6)]}, ensure_ascii=False)
        calls.append(text)
        if len(calls) == 1:
            return '{"one_line": "끊긴 답'                                                      # 따옴표가 닫히지 않은 답
        return json.dumps({"one_line": "재귀", "terms": [], "emphasis": []}, ensure_ascii=False)
    s = learn.summary("v1", llm=llm, db_path=db)
    assert s["points"] and len(calls) == 2 and "JSON 형식을 정확히" in calls[1] and "JSON 형식을 정확히" not in calls[0]
