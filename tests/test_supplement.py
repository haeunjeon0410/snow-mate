"""보충 자료: 누를 때만 만드는 초안(이 강의 근거만, 근거 밖 숫자는 뺌), 교수자가 올린 것만 학생에게, 돌아보기는 보충 자료를 먼저."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import config, corpus, recap, supplement

CLUSTER = {"label": "종료 조건", "size": 6, "representative": "종료 조건 이 없으면 어떻게 되나요", "examples": ["베이스 케이스 가 뭐예요"], "t_median": 15.0, "bins": {}}


def _lecture(p, vid="v1", week=1, title="1주차(1)"):
    segs = [{"start": 0.0, "end": 10.0, "text": "재귀 는 함수 가 자기 자신 을 호출 한다"},
            {"start": 10.0, "end": 20.0, "text": "종료 조건 베이스 케이스 가 없으면 호출 이 끝없이 이어진다 스택 이 3 단계 쌓인다"}]
    corpus.save_chunks(vid, title, "speech", segs, fake_embed([s["text"] for s in segs]), p)
    corpus.set_meta(vid, course="c1", course_title="알고리즘", week=week, title=title, overwrite=True, path=p)
    corpus.cache_put(f"insights:t:{vid}:q1.1f0.0", json.dumps({"clusters": [CLUSTER]}, ensure_ascii=False), p)


def test_draft_uses_only_lecture_evidence_and_drops_numbers_not_in_it(tmp_path):
    p = tmp_path / "t.db"
    _lecture(p)
    seen = []

    def llm(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"title": "종료 조건 정리", "heading": "재귀가 끝나는 조건", "points": [
            {"text": "종료 조건이 없으면 호출이 끝없이 이어진다.[1]", "src": [1], "keys": ["종료 조건", "없는 용어"]},
            {"text": "스택은 3 단계 쌓인다.", "src": [1]},
            {"text": "보통 1000번 넘게 호출하면 멈춘다.", "src": [1]}]}, ensure_ascii=False)          # 근거는 질문과 닮은 구간 하나뿐이다 (덜 닮은 구간은 근거로 주지 않는다)
    d = supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, db_path=p)
    assert "[근거]" in seen[0] and "종료 조건 베이스 케이스" in seen[0]                     # 이 강의의 근거를 준다
    texts = [x["text"] for x in d["points"]]
    assert "스택은 3 단계 쌓인다." in texts and not any("1000" in t for t in texts) and "1000" in d["dropped"]      # 근거에 있는 숫자는 남고 없는 숫자는 빠진다
    assert d["points"][0]["sources"] and all(":" in s or "쪽" in s for s in d["points"][0]["sources"])
    assert texts[0] == "종료 조건이 없으면 호출이 끝없이 이어진다." and d["heading"] == "재귀가 끝나는 조건" and d["points"][0]["keys"] == ["종료 조건"] and d["table"] is None and d["chart"] is None      # 강조 용어는 그 문장에 있는 것만. 표·그래프를 내지 않으면 없음
    with pytest.raises(LookupError):
        supplement.draft("v1", "없는 주제", embedder=fake_embed, llm=llm, db_path=p)


def test_saved_supplement_comes_first_in_the_next_lecture_recap(tmp_path, monkeypatch):
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")                   # 시험이 실제 data 폴더에 파일을 남기지 않게
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p, "v1", 1, "1주차(1)")
    _lecture(p, "v2", 2, "2주차(1)")
    sid = supplement.save("v1", "종료 조건", "종료 조건 정리", [{"text": "종료 조건이 없으면 끝없이 호출된다.", "sources": ["0:10"]}], p)
    supplement.save("v1", "종료 조건", "고친 제목", [{"text": "고쳐 올림", "sources": []}], p)          # 같은 주제는 바꿔 쓴다
    got = supplement.items("v1", p)
    assert [s["title"] for s in got] == ["고친 제목"] and got[0]["id"] == sid          # 바꿔 써도 번호는 그대로 (학생의 북마크가 계속 가리킨다)
    out = recap.recap("v2", p)
    s0 = out["supplements"][0]
    assert s0["title"] == "고친 제목" and "points" not in s0 and s0["slide_id"] == f"sup-v1-{got[0]['id']}" and s0["pages"] == 1 and out["items"]
    pdf = supplement.pdf_path("v1", got[0]["id"])
    assert pdf.is_file() and pdf.read_bytes()[:4] == b"%PDF" and pdf.stat().st_size < 600_000           # PDF가 생기고, 글꼴은 쓴 글자만 들어간다
    assert supplement.pdf_path("v1", sid).exists()                                                           # 같은 번호에 새 PDF로 바꿔 쓴다
    assert supplement.remove(got[0]["id"], p) and recap.recap("v2", p)["supplements"] == [] and not pdf.exists()


def test_students_cannot_draft_or_upload(monkeypatch):
    from server import main
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "secret")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", False, raising=False)
    c = TestClient(main.app)
    assert c.post("/supplement/draft", json={"video_id": "v1", "label": "x"}).status_code in (401, 403)
    assert c.post("/supplement", json={"video_id": "v1", "label": "x", "title": "t", "points": [{"text": "a"}]}).status_code in (401, 403)
    assert c.get("/supplements?video_id=v1").status_code in (401, 403)


def test_course_list_gives_week_and_title_for_the_week_section(tmp_path, monkeypatch):
    """강좌 페이지가 그 주차 칸에 PDF 항목으로 그릴 목록: 같은 강좌의 올린 것만, 주차와 제목 (F104)."""
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p, "v1", 3, "3주차(1)")
    sid = supplement.save("v1", "종료 조건", "종료 조건 정리", [{"text": "종료 조건이 없으면 끝없이 호출된다.", "sources": []}], p)
    assert supplement.for_course("c1", p) == [{"id": sid, "video_id": "v1", "week": 3, "title": "종료 조건 정리"}]
    assert supplement.for_course("other", p) == []


def test_english_deck_gets_an_english_draft_checked_against_the_whole_deck(tmp_path):
    p = tmp_path / "t.db"
    _lecture(p)
    slides_ = [{"page": 1, "text": "Recursion: a function calls itself. The base case stops the recursion."},
               {"page": 2, "text": "Without a base case the call stack overflows."}]
    corpus.save_chunks("v1", "1", "slide", slides_, fake_embed([s["text"] for s in slides_]), p)
    seen = []

    def llm(messages):
        seen.append(messages)
        return json.dumps({"title": "Base case", "heading": "When recursion stops", "points": [
            {"text": "The base case stops the recursion.", "src": [1], "keys": ["base case"]},
            {"text": "Without a base case the call stack overflows.", "src": [1]},
            {"text": "Python raises RecursionError after 1000 calls.", "src": [1]}]})
    d = supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, db_path=p)
    assert d["lang"] == "en" and "영어" in seen[0][0]["content"] and "[강의자료 문장 예시]" in seen[0][1]["content"]
    texts = [x["text"] for x in d["points"]]
    assert "Without a base case the call stack overflows." in texts                       # 근거 다섯 개 밖이어도 이 강의자료에 있는 영어 낱말은 남는다
    assert not any("RecursionError" in t for t in texts) and "1000" in d["dropped"]        # 자료에 없는 낱말·숫자는 뺀다


def test_table_rows_and_chart_numbers_must_come_from_the_evidence():
    pool = [{"text": "금융리스는 위험과 보상이 대부분 이전된다. 장부금액 2,059,000원에서 1,564,900원으로 줄고 500,000원이 남는다."}]
    t, bad = supplement.clean_table({"header": ["구분", "금융리스"], "rows": [["위험과 보상", "대부분 이전"], ["보증금", "300,000원"], ["남는 금액", "500,000원"]]}, pool, "리스", False)
    assert t["rows"] == [["위험과 보상", "대부분 이전"], ["남는 금액", "500,000원"]] and "300000" in bad        # 근거 밖 숫자가 든 행만 뺀다
    ok, _ = supplement.clean_chart({"type": "bar", "labels": ["처음", "1년 뒤", "끝"], "series": [{"name": "장부금액", "values": [2059000, 1564900, 500000]}]}, pool, "리스", False)
    assert ok and ok["series"][0]["values"] == [2059000, 1564900, 500000]
    no, bad = supplement.clean_chart({"type": "bar", "labels": ["처음", "1년 뒤", "끝"], "series": [{"name": "장부금액", "values": [2059000, 1564900, 123456]}]}, pool, "리스", False)
    assert no is None and "123456" in bad                                                                         # 지어낸 수가 하나라도 있으면 그래프를 버린다
    assert supplement.clean_table({"header": ["하나"], "rows": [["a"], ["b"]]}, pool, "리스", False)[0] is None    # 열이 하나뿐이면 표가 아니다


def test_check_flags_items_the_judge_cannot_find_in_the_evidence():
    seen = []

    def judge(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"items": [{"id": "P1", "verdict": "supported"}, {"id": "P2", "verdict": "unsupported", "why": "조건이 뒤바뀜"},
                                     {"id": "T1", "verdict": "partly", "why": "일부만"}, {"id": "T2", "verdict": "supported"}]})
    pts = [{"text": "가"}, {"text": "나"}]
    table = {"header": ["구분", "기준"], "rows": [["a", "b"], ["c", "d"]]}
    v = supplement.check(pts, table, "[1] 근거", llm=judge)
    assert v["checked"] and v["points"] == [None, "unsupported"] and v["rows"] == ["partly", None] and v["why"]["P2"] == "조건이 뒤바뀜"
    assert "P2) [강의] 나" in seen[0] and "T1) [강의] 구분: a | 기준: b" in seen[0]                      # 항목과 표 행을 한 번에 보낸다
    broken = supplement.check(pts, table, "[1] 근거", llm=lambda m: "판정할 수 없음")
    assert not broken["checked"] and broken["points"] == [None, None]                      # 판정이 없으면 경고를 달지 않는다


def test_judge_is_a_different_family_from_the_draft_model(monkeypatch):
    monkeypatch.setattr(config, "INSIGHT_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setattr(config, "REVIEW_MODELS", ["gemini-3.1-flash-lite", "grok-4-1-fast"])
    assert supplement.check_model() == "grok-4-1-fast"


def test_draft_keeps_only_items_grounded_in_the_lecture(tmp_path):
    """보충 자료는 교수님이 강의에서 한 설명을 다시 정리한 것이다: 근거를 달지 못한 항목(강의 밖 일반 설명)은 싣지 않는다 (ADR-0053, 예전에는 「추가 설명」으로 실었다)."""
    p = tmp_path / "t.db"
    _lecture(p)
    slides_ = [{"page": 1, "text": "재귀 종료 조건 요약"}]
    corpus.save_chunks("v1", "1", "slide", slides_, fake_embed([s_["text"] for s_ in slides_]), p)
    seen = []

    def llm(messages):
        seen.append(messages)
        return json.dumps({"title": "종료 조건", "heading": "왜 끝나야 하나", "points": [
            {"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "src": [1], "q": [1]},
            {"text": "스택에는 함수마다 지역 변수와 돌아갈 곳이 쌓인다.", "src": [], "extra": True},
            {"text": "꼬리 재귀는 스택을 쓰지 않도록 바꿀 수 있다.", "src": [99]},
            {"text": "파이썬은 1000번쯤에서 멈춘다.", "q": [2]}], "uncovered": [1, 2, 7, "x"]}, ensure_ascii=False)
    d = supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    system, user = seen[0][0]["content"], seen[0][1]["content"]
    assert "교수님 설명" in user and user.index("교수님 설명") < user.index("강의안 1쪽")                  # 대본 구간을 먼저, 강의안은 뒤에
    assert "새 내용을 만들지 않는다" in system and "일반 설명으로 채우" not in system and "extra" not in system
    assert "1. 종료 조건 이 없으면 어떻게 되나요" in user and "2. 베이스 케이스 가 뭐예요" in user          # 질문에 번호를 붙여 준다 (다루지 않은 질문을 번호로 받는다)
    assert [x["text"] for x in d["points"]] == ["종료 조건이 없으면 호출이 끝없이 이어진다."] and d["ungrounded"] == 3      # 근거 번호가 없거나 없는 번호를 단 항목은 버린다
    assert all(x["sources"] and "extra" not in x for x in d["points"])
    assert d["uncovered"] == ["베이스 케이스 가 뭐예요"] and d["asked"] == 2                              # 모델이 근거로 답할 수 없다고 한 질문. 실린 항목이 답한 질문(1번)과 범위 밖 번호는 뺀다. 버린 항목이 답한다던 질문(2번)은 남는다
    with pytest.raises(ValueError, match="강의 내용을 찾지 못했어요"):                                    # 실을 항목이 하나도 없으면 빈 자료를 만들지 않는다
        supplement.draft("v1", "종료 조건", embedder=fake_embed, checker=lambda m: "{}", db_path=p,
                         llm=lambda m: json.dumps({"points": [{"text": "강의에 없는 일반 설명이다.", "src": []}]}, ensure_ascii=False))


def test_source_numbers_written_into_the_text_are_removed():
    """근거 번호는 따로 단다: 모델이 글 안에 붙인 번호는 학생이 받는 자료에 남기지 않는다 (11/28: luna가 항목 끝에 「(1, 7, 8)」을 붙였다)."""
    assert supplement.strip_cites("리스총투자는 고정리스료와 잔존가치의 합계임. (1, 7, 8)", 9) == "리스총투자는 고정리스료와 잔존가치의 합계임."
    assert supplement.strip_cites("순투자는 현재가치임[2] (2, 3). 명목 금액과 구분됨 (3)", 9) == "순투자는 현재가치임. 명목 금액과 구분됨"
    assert supplement.strip_cites("내용연수는 (1) 경제적 내용연수와 (2) 기업이 쓰는 기간으로 나뉜다", 9) == "내용연수는 (1) 경제적 내용연수와 (2) 기업이 쓰는 기간으로 나뉜다"      # 본문의 번호 매김은 둔다
    assert supplement.strip_cites("3년(36, 48)개월 기준으로 계산함 (12)", 9) == "3년(36, 48)개월 기준으로 계산함 (12)"                  # 근거 번호가 아닌 수는 둔다


def test_gather_takes_each_questions_best_evidence_in_turn(monkeypatch):
    """질문마다 가장 닮은 근거를 하나씩 돌아가며 고른다: 점수 순으로만 고르면 한 질문의 근거가 자리를 다 차지했다. 기준보다 덜 닮은 것은 근거가 아니고, 그런 질문은 「다루지 않은 질문」이다."""
    import numpy as np
    monkeypatch.setattr(config, "MIN_SIMILARITY", 0.25)
    chunks = [{"kind": "speech", "start": 0.0, "end": 10.0, "page": None, "text": "가1"}, {"kind": "speech", "start": 10.0, "end": 20.0, "page": None, "text": "가2"},
              {"kind": "speech", "start": 20.0, "end": 30.0, "page": None, "text": "가3"}, {"kind": "speech", "start": 500.0, "end": 510.0, "page": None, "text": "나1"},
              {"kind": "slide", "start": None, "end": None, "page": 3, "text": "가 쪽"}, {"kind": "slide", "start": None, "end": None, "page": 9, "text": "나 쪽"}]
    mat = np.array([[0.99, 0.0, 0], [0.95, 0.0, 0], [0.9, 0.0, 0], [0.0, 0.5, 0], [0.8, 0.0, 0], [0.0, 0.4, 0]], dtype=np.float32)
    qa, qb, qc = np.array([1, 0, 0], dtype=np.float32), np.array([0, 1, 0], dtype=np.float32), np.array([0, 0, 1], dtype=np.float32)
    hits, unfound = supplement.gather(chunks, mat, [qa, qb, qc], [5.0, 505.0, 5.0], n_speech=2, n_slide=2)
    assert [h["text"] for h in hits] == ["가1", "나1", "가 쪽", "나 쪽"]            # 둘째 자리는 첫 질문의 둘째 근거(0.95)가 아니라 둘째 질문의 첫 근거(0.5)
    assert unfound == {2}                                                          # 셋째 질문은 닮은 근거가 없다
    assert supplement.gather(chunks, mat, [qc], [5.0]) == ([], {0})


def test_gather_adds_the_solution_page_of_a_worked_example(monkeypatch):
    """예제 문제 쪽을 고르면 같은 예제의 다음 쪽(풀이·조정표)도 근거로 간다 (11/28: 문제 쪽만 가서 표·그래프로 엮을 숫자가 없었다). 다른 예제의 쪽은 붙이지 않는다."""
    import numpy as np
    monkeypatch.setattr(config, "MIN_SIMILARITY", 0.25)
    chunks = [{"kind": "slide", "start": None, "end": None, "page": 29, "text": "[예제19-3] 리스부채의후속측정 고정리스료 매년말 100,000"},
              {"kind": "slide", "start": None, "end": None, "page": 30, "text": "[예제19-3] 리스부채의후속측정 256,198 181,818 100,000 10,000"},
              {"kind": "slide", "start": None, "end": None, "page": 31, "text": "[예제19-4] 리스이용자회계처리"}]
    mat = np.array([[0.9, 0, 0], [0.0, 0, 1], [0.0, 0, 1]], dtype=np.float32)
    hits, _ = supplement.gather(chunks, mat, [np.array([1, 0, 0], dtype=np.float32)], [5.0], n_speech=0, n_slide=1)
    assert [h["page"] for h in hits] == [29, 30]


def test_views_count_each_install_once_and_reset_when_replaced(tmp_path, monkeypatch):
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p, "v1", 1, "1주차(1)")
    sid = supplement.save("v1", "종료 조건", "정리", [{"text": "종료 조건이 없으면 끝없이 호출된다.", "sources": []}], p)
    assert supplement.view(sid, "install-aaaa", p) == 1 and supplement.view(sid, "install-aaaa", p) == 1 and supplement.view(sid, "install-bbbb", p) == 2
    assert supplement.items("v1", p)[0]["views"] == 2 and supplement.view(999, "install-aaaa", p) is None
    with corpus.connect(p) as con:
        assert all("install" not in r[0] for r in con.execute("SELECT viewer FROM supplement_views"))     # 설치 값은 해시만 저장한다
    new = supplement.save("v1", "호출 스택", "다른 주제의 정리", [{"text": "고침", "sources": []}], p)
    assert supplement.views(new, p) == 0 and supplement.views(sid, p) == 0                               # 다른 주제로 바꿔 쓴 자료는 처음부터 센다 (같은 주제면 남는다: 아래 시험)


def test_semester_report_lists_supplements_with_open_counts(tmp_path, monkeypatch):
    from server import semester, slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p, "v1", 3, "3주차(1)")
    sid = supplement.save("v1", "종료 조건", "종료 조건 정리", [{"text": "종료 조건이 없으면 끝없이 호출된다.", "sources": []}], p)
    supplement.view(sid, "install-aaaa", p)
    assert supplement.course_summary("c1", p) == [{"week": 3, "label": "종료 조건", "title": "종료 조건 정리", "views": 1, "saves": 0, "related": 0}]
    assert semester.aggregate("c1", p)["supplements"][0]["views"] == 1


def test_one_supplement_per_lecture_can_cover_two_topics(tmp_path, monkeypatch):
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p)
    second = {**CLUSTER, "label": "호출 스택", "representative": "스택 이 쌓이면 어떻게 되나요", "examples": []}
    corpus.cache_put("insights:t:v1:q1.1f0.0", json.dumps({"clusters": [CLUSTER, second]}, ensure_ascii=False), p)
    seen = []

    def llm(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"title": "재귀 정리", "points": [{"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "src": [1]}]}, ensure_ascii=False)
    d = supplement.draft("v1", ["종료 조건", "호출 스택"], embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    assert d["labels"] == ["종료 조건", "호출 스택"] and "종료 조건 · 호출 스택" in seen[0] and "스택 이 쌓이면" in seen[0]
    assert supplement.draft("v1", ["종료 조건", "없는 주제"], embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)["labels"] == ["종료 조건"]          # 없어진 주제는 빼고 남은 주제로 (11/27)
    with pytest.raises(LookupError):
        supplement.draft("v1", ["없는 주제"], embedder=fake_embed, llm=llm, db_path=p)
    a = supplement.save("v1", ["종료 조건"], "하나", [{"text": "가", "sources": []}], p)
    b = supplement.save("v1", ["종료 조건", "호출 스택"], "둘", [{"text": "나", "sources": []}], p)              # 다른 주제여도 같은 강의면 바꿔 쓴다
    got = supplement.items("v1", p)
    assert [(s["id"], s["label"]) for s in got] == [(b, "종료 조건 · 호출 스택")] and b == a and supplement.pdf_path("v1", b).exists()          # 같은 번호로 바꿔 쓴다


def test_reupload_with_the_same_topics_keeps_reactions_and_a_new_topic_starts_over(tmp_path, monkeypatch):
    """글만 고쳐 다시 올리면 본 학생·북마크·올린 날이 남고, 주제를 바꾸면 처음부터 센다 (ADR-0063)."""
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p)
    hint = {"ids": [1, 2, 3], "qs": ["종료 조건 이 왜 필요한가요"]}
    a = supplement.save("v1", ["종료 조건"], "하나", [{"text": "가", "sources": []}], p, topics=[hint], embedder=fake_embed)
    supplement.view(a, "s1", p)
    supplement.view(a, "s2", p)
    supplement.mark(a, "s1", True, p)
    with corpus.connect(p) as con:
        con.execute("UPDATE supplements SET created='2026-11-01' WHERE id=?", (a,))
    b = supplement.save("v1", ["종료 조건"], "하나 (고침)", [{"text": "가를 고쳤다", "sources": []}], p, topics=[hint], embedder=fake_embed)
    got = supplement.items("v1", p)[0]
    assert b == a and got["title"] == "하나 (고침)" and got["views"] == 2 and got["saves"] == 1 and got["created"] == "2026-11-01"
    renamed = supplement.save("v1", ["재귀의 종료"], "이름만 바뀜", [{"text": "가", "sources": []}], p, topics=[{"ids": [3, 4], "qs": []}], embedder=fake_embed)      # 묶음 이름이 바뀌어도 같은 질문의 주제다
    assert renamed == a and supplement.items("v1", p)[0]["views"] == 2
    other = supplement.save("v1", ["호출 스택"], "다른 주제", [{"text": "나", "sources": []}], p, topics=[{"ids": [9], "qs": ["스택 이 쌓이면"]}], embedder=fake_embed)
    got = supplement.items("v1", p)[0]
    assert other == a and got["views"] == 0 and got["saves"] == 0 and got["created"] != "2026-11-01"
    assert supplement.same_topics("가 · 나", [], "나 · 가", []) and not supplement.same_topics("가", [hint], "가 · 나", [hint, hint])


def test_next_lecture_report_gets_last_lectures_supplement_views(tmp_path, monkeypatch):
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p, "v1", 1, "1주차(1)")
    _lecture(p, "v2", 2, "2주차(1)")
    assert supplement.previous_for("v2", p) == {} and supplement.previous_for("v1", p) == {}
    sid = supplement.save("v1", "종료 조건", "종료 조건 정리", [{"text": "가", "sources": []}], p)
    supplement.view(sid, "install-aaaa", p)
    got = supplement.previous_for("v2", p)
    assert {k: got[k] for k in ("title", "views", "saves", "related", "questions")} == {"title": "종료 조건 정리", "views": 1, "saves": 0, "related": 0, "questions": []}


def test_chart_numbers_must_be_whole_numbers_of_the_evidence():
    """그래프의 수가 근거 글을 이어 붙인 문자열의 일부(「1564900」 안의 「564」)로 통과하던 것 (11/26 검토)."""
    from server import supplement
    pool = [{"text": "리스료 1,564,900원, 이자율 10%, 기간 3년"}]
    chart = {"type": "bar", "labels": ["가", "나", "다"], "series": [{"name": "값", "values": [564, 900, 3]}]}
    assert supplement.clean_chart(chart, pool, "리스", False)[0] is None
    chart["series"][0]["values"] = [1564900, 10, 3]
    assert supplement.clean_chart(chart, pool, "리스", False)[0] is not None
    two = {"type": "bar", "labels": ["가", "나"], "series": [{"name": "값", "values": [1564900, 10]}]}
    assert supplement.clean_chart(two, pool, "리스", False)[0] is None                  # 수가 둘뿐이면 그래프가 아니다 (11/28)


def test_supplement_belongs_to_its_lecture(tmp_path, monkeypatch):
    """보충 자료는 만든 강의에 속한다 (11/26): 성과는 그 강의 리포트에, 다음 강의의 복습 시트는 어느 강의 것인지 밝히고, 그 강의의 질문창은 자기 것만 받는다."""
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p, "v1", 3, "3주차(1)(출석 X): 자본")
    _lecture(p, "v2", 3, "3주차(2)")
    sid = supplement.save("v1", "종료 조건", "종료 조건 정리", [{"text": "가", "sources": []}], p)
    supplement.view(sid, "install-aaaa", p)
    assert supplement.result_for("v1", p)["views"] == 1 and supplement.result_for("v2", p) == {}
    assert supplement.previous_for("v2", p)["id"] == sid
    nxt, own = recap.recap("v2", p), recap.recap("v1", p)
    assert nxt["from"]["label"] == "3주차(1)" and [s["id"] for s in nxt["supplements"]] == [sid] and nxt["own"] == []
    assert [s["id"] for s in own["own"]] == [sid]


def test_reupload_keeps_the_number(tmp_path, monkeypatch):
    """다시 올리면 번호가 그대로다: 학생 브라우저의 북마크(번호 목록)가 계속 가리킨다(번호가 바뀌면 「내 학습 기록」에서 사라졌다)."""
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p)
    sid = supplement.save("v1", "종료 조건", "종료 조건 정리", [{"text": "가", "sources": []}], p, embedder=fake_embed)
    corpus.cache_put("insights:t:v1:q1.1f0.0", json.dumps({"clusters": [{**CLUSTER, "size": 20}]}, ensure_ascii=False), p)
    supplement.insights._result_cache.clear() if hasattr(supplement.insights, "_result_cache") else None
    again = supplement.save("v1", "종료 조건", "종료 조건 정리 (고침)", [{"text": "나", "sources": []}], p, embedder=fake_embed)
    assert again == sid and supplement.result_for("v1", p)["title"] == "종료 조건 정리 (고침)"
    assert supplement.pdf_path("v1", sid).is_file() and (slides.IMAGE_DIR / supplement.slide_id("v1", sid) / "1.jpg").is_file()


def test_topic_names_renamed_by_reclustering_still_match():
    """질문이 늘어 주제 이름이 조금 바뀌어도(띄어쓰기·끝말) 지금 묶음으로 맞춘다: 「이 주제로 다시 만들기」가 「만들지 못했습니다」로 끝나던 것 (11/27)."""
    clusters = [{"label": "리스이용자 회계처리"}, {"label": "리스 식별 및 통제권"}, {"label": "리스 개념 및 사례"}, {"label": "감가상각 및 자산평가"}]
    got = supplement.match_topics(["리스 이용자 회계처리", "리스 개념 및 비교", "리스이용자 회계처리", "전혀 다른 주제 이름"], clusters)
    assert [c["label"] for c in got] == ["리스이용자 회계처리", "리스 개념 및 사례"]          # 같은 주제는 한 번, 안 닮은 이름은 뺀다


def _c(label, ids, rep):
    return {"label": label, "ids": ids, "size": len(ids), "representative": rep, "examples": [], "t_median": 15.0, "bins": {}}


def test_a_renamed_topic_is_found_by_its_questions_not_by_a_similar_sibling_name():
    """「시간 복잡도」가 다시 묶이며 없어졌을 때, 이름이 닮은 「공간 복잡도」(형제 주제)로 만들던 것 (11/27 점검): 고를 때의 질문으로 찾는다."""
    before = _c("시간 복잡도", [1, 2, 3, 4], "빅오 표기법이 뭐예요?")
    now = [_c("공간 복잡도", [7, 8, 9], "메모리를 얼마나 쓰나요?"), _c("점근 표기와 실행 시간", [1, 2, 3, 4, 5], "빅오 표기법이 뭐예요?")]
    hint = supplement.topic_hint(before)
    got = supplement.match_topics(["시간 복잡도"], now, [hint])
    assert [c["label"] for c in got] == ["점근 표기와 실행 시간"]                         # 이름은 안 닮았지만 같은 질문들
    gone = [_c("공간 복잡도", [7, 8, 9], "메모리를 얼마나 쓰나요?")]
    missing = []
    assert supplement.match_topics(["시간 복잡도"], gone, [hint], missing) == [] and missing == ["시간 복잡도"]          # 그 질문들이 어디에도 없으면 형제로 대신하지 않는다
    no_ids = [{**c, "ids": []} for c in now]                                           # 예전 묶음(질문 번호 없음): 대표 질문 글로
    assert [c["label"] for c in supplement.match_topics(["시간 복잡도"], no_ids, [hint])] == ["점근 표기와 실행 시간"]


def test_without_questions_a_name_is_matched_only_when_it_is_clearly_the_closest():
    """질문을 모르는 예전 요청은 이름으로 맞추되, 비슷하게 닮은 이름이 둘이면 고르지 않는다."""
    clusters = [_c("사용권자산 상각", [1], "a"), _c("사용권자산 측정", [2], "b")]
    missing = []
    assert supplement.match_topics(["사용권자산 평가"], clusters, None, missing) == [] and missing == ["사용권자산 평가"]


def test_draft_returns_topic_questions_and_a_saved_supplement_reopens_with_current_names(tmp_path, monkeypatch):
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p)
    first = {**CLUSTER, "ids": [11, 12, 13]}
    corpus.cache_put("insights:t:v1:q1.1f0.0", json.dumps({"clusters": [first]}, ensure_ascii=False), p)
    llm = lambda m: json.dumps({"title": "종료 조건 정리", "points": [{"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "src": [1]}]}, ensure_ascii=False)          # noqa: E731
    d = supplement.draft("v1", ["종료 조건", "없는 주제"], hints=[None, {"ids": [99], "qs": []}], embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    assert d["labels"] == ["종료 조건"] and d["missing"] == ["없는 주제"] and d["topics"][0]["ids"] == [11, 12, 13]
    sid = supplement.save("v1", d["labels"], d["title"], d["points"], p, embedder=fake_embed, topics=d["topics"])
    corpus.cache_put("insights:t:v1:q2.2f0.0", json.dumps({"clusters": [{**first, "label": "재귀의 끝", "ids": [11, 12, 13, 14]}]}, ensure_ascii=False), p)          # 질문이 늘어 이름이 바뀌었다
    it = supplement.items("v1", p)[0]
    assert it["id"] == sid and supplement.labels_now("v1", it["label"], it["topics"], p) == ["재귀의 끝"]


def test_several_topics_are_grouped_under_their_own_headings(tmp_path):
    """다룰 주제를 여럿 고르면 주제마다 소제목 줄 아래에 항목이 모인다 (11/28 하은 님: 소제목이 하나라 무엇이 어느 주제인지 몰랐다).
    소제목 줄의 근거는 그 묶음 항목들의 강의 시점·쪽을 모은 것이다 (교수자 시트의 「주제별 근거」)."""
    p = tmp_path / "t.db"
    _lecture(p)
    second = {"label": "호출 스택", "size": 4, "representative": "스택 이 몇 단계 쌓이나요", "examples": [], "t_median": 15.0, "bins": {}}
    corpus.cache_put("insights:t:v1:q1.1f0.0", json.dumps({"clusters": [CLUSTER, second]}, ensure_ascii=False), p)
    seen = []

    def llm(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"title": "재귀 정리", "heading": "쓰지 않는 소제목", "heads": {"1": "재귀가 끝나는 조건", "2": "스택이 쌓이는 모양"}, "points": [
            {"text": "스택은 3 단계 쌓인다.", "src": [1], "t": 2},
            {"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "src": [1], "t": 1},
            {"text": "베이스 케이스가 종료 조건이다.", "src": [1], "q": [3]}]}, ensure_ascii=False)          # 주제 번호를 안 적은 항목은 답한 질문의 주제로
    d = supplement.draft("v1", ["종료 조건", "호출 스택"], embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    assert "[주제 목록]" in seen[0] and "1. 종료 조건" in seen[0] and "2. 호출 스택" in seen[0]
    rows = [(x.get("head", False), x["text"]) for x in d["points"]]
    assert rows == [(True, "재귀가 끝나는 조건"), (False, "종료 조건이 없으면 호출이 끝없이 이어진다."), (False, "베이스 케이스가 종료 조건이다."),
                    (True, "스택이 쌓이는 모양"), (False, "스택은 3 단계 쌓인다.")]
    assert d["heading"] == "" and d["points"][0]["sources"] and all("topic" not in x for x in d["points"])
    assert supplement._points(d["points"])[0]["head"] is True and "head" not in supplement._points(d["points"])[1]          # 올릴 때도 소제목 표시가 남는다


def test_points_keep_the_questions_they_answer_through_draft_and_upload(tmp_path, monkeypatch):
    """초안의 항목마다 모델이 적은 「답한 질문」(q)이 질문 글로 남고, 올린 뒤에도 그대로다. 소제목 줄과 q가 없는 항목(교수자가 더한 것)에는 칸이 없다."""
    from server import slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    _lecture(p)
    llm = lambda m: json.dumps({"title": "종료 조건 정리", "points": [          # noqa: E731
        {"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "src": [1], "q": [1, 9]},          # 9번 질문은 없다: 버린다
        {"text": "베이스 케이스가 종료 조건이다.", "src": [1]}]}, ensure_ascii=False)
    d = supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    assert d["points"][0]["q"] == ["종료 조건 이 없으면 어떻게 되나요"] and d["points"][1]["q"] == []
    sid = supplement.save("v1", d["labels"], d["title"], d["points"] + [{"text": "소제목", "sources": [], "head": True, "q": ["질문"]}], p, embedder=fake_embed, topics=d["topics"])
    saved = supplement.items("v1", p)[0]
    assert saved["id"] == sid and saved["points"][0]["q"] == ["종료 조건 이 없으면 어떻게 되나요"]
    assert "q" not in saved["points"][1] and "q" not in saved["points"][2]


def test_upload_route_accepts_the_answered_questions(tmp_path, monkeypatch):
    from server import main, slides
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    monkeypatch.setattr(config, "DB_PATH", p)
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    _lecture(p)
    r = TestClient(main.app).post("/supplement", json={"video_id": "v1", "labels": ["종료 조건"], "title": "종료 조건 정리",
                                                       "points": [{"text": "종료 조건이 없으면 끝없이 호출된다.", "sources": ["0:10"], "q": ["종료 조건 이 없으면 어떻게 되나요"]}]})
    assert r.status_code == 200, r.text
    assert supplement.items("v1", p)[0]["points"][0]["q"] == ["종료 조건 이 없으면 어떻게 되나요"]


GOOD = '{"title": "종료 조건 정리", "points": [{"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "src": [1]}]}'


def test_a_broken_json_answer_is_asked_again_once(tmp_path):
    """모델이 낸 JSON이 깨지면(문자열 안의 따옴표) 초안 전체를 실패로 돌리지 않고 한 번 더 받는다. 두 번 다 깨지면 교수자가 읽을 수 있는 말로 실패한다."""
    p = tmp_path / "t.db"
    _lecture(p)
    calls = []

    def llm(messages):
        calls.append(messages)
        return '{"title": "정리", "points": [{"text": "호출이 "끝없이" 이어진다.", "src": [1]}]}' if len(calls) == 1 else GOOD
    d = supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    assert len(calls) == 2 and "JSON이 깨져" in calls[1][-1]["content"] and calls[1][:2] == calls[0]          # 같은 요청에 다시 내 달라는 한 줄만 더한다
    assert [x["text"] for x in d["points"]] == ["종료 조건이 없으면 호출이 끝없이 이어진다."]
    with pytest.raises(ValueError, match="^초안을 만들지 못했어요$"):          # 영문 오류(「Expecting ',' delimiter…」)가 화면에 나가지 않는다
        supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=lambda m: '{"points": [{"text": "깨진 "답"}]}', checker=lambda m: "{}", db_path=p)


def test_backslashes_that_are_not_json_escapes_do_not_break_a_draft(tmp_path):
    """수식 표기의 역슬래시(「\\→」 「\\log」)는 JSON 표기가 아니어도 그 글자로 읽는다: 다시 묻지 않는다."""
    p = tmp_path / "t.db"
    _lecture(p)
    calls = []

    def llm(messages):
        calls.append(1)
        return '{"title": "종료 조건 정리", "points": [{"text": "종료 조건이 없으면 호출이 끝없이 이어진다 \\→ 스택이 쌓인다.", "src": [1]}]}'
    d = supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, checker=lambda m: "{}", db_path=p)
    assert len(calls) == 1 and len(d["points"]) == 1 and "\\→" in d["points"][0]["text"]
    assert supplement._json_object("글만 있음") is None and supplement._json_object("[1, 2]") is None


def test_no_points_at_all_reads_as_not_in_the_lecture(tmp_path):
    """모델이 항목을 하나도 내지 않으면(강의에 없는 주제) 「강의 내용을 찾지 못했어요」로 알린다: 이유 없는 「만들지 못했어요」가 아니다."""
    p = tmp_path / "t.db"
    _lecture(p)
    with pytest.raises(ValueError, match="강의 내용을 찾지 못했어요"):
        supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=lambda m: '{"title": "정리", "points": [], "uncovered": [1, 2]}', checker=lambda m: "{}", db_path=p)
