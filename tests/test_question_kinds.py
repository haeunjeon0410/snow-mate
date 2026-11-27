"""질문의 갈래는 기준 하나로 정한다 (ADR-0054, F131): 영상에서 묻든 강좌 홈에서 묻든 내용·운영·막연·무관.
합격 기준: ① 영상에서 물은 막연한 질문(「이해가 안 돼요」)은 「관련 없는 질문」 안내가 아니라 지금 화면의 설명으로 답한다 ② 화면(대본)이 없으면 무엇이 궁금한지 되묻고 기록하지 않는다
③ 영상에서 물은 운영 질문은 공지사항·강의계획서에서 찾아 답하고 ④ 없으면 일반 지식으로 답하지 않고 교수님께 묻는 길만 둔다 ⑤ 운영 질문은 글 없이 개수만 강좌 자리에 남는다(강의 리포트에 넣지 않는다)
⑥ 답 모델이 「확인되지 않았어요」라고 한 뒤에 갈래가 정해져도 같은 길로 간다 ⑦ 영상 질문과 강좌 홈 질문이 같은 판정과 같은 기억을 쓴다 ⑧ 내용·무관 질문은 예전과 같다."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, coursedocs, gateway, route

NOTICE = {"key": "101", "title": "기말 과제 공지", "day": "2026-11-20", "url": "https://snowboard.sookmyung.ac.kr/mod/ubboard/article.php?id=1&bwid=101",
          "text": "기말 과제 제출 마감 은 12월 5일 23:59 이며 사이버캠퍼스 과제 란 에 제출 합니다"}


def _seg(text, n=3):
    return [{"start": 600 + i * 10.0, "end": 600 + i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(n)]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("SNOWMATE_NO_RECORD", raising=False)
    monkeypatch.setenv("SNOWMATE_NO_WARM", "1")
    route._kind_cache.clear()
    p = tmp_path / "t.db"
    ch = corpus.chunk_segments(_seg("동적 계획법 은 작은 문제 의 답 을 표 에 저장 해 다시 쓴다"))
    corpus.save_chunks("w3", "3-dynamic_programming", "speech", ch, fake_embed([c["text"] for c in ch]), p)
    corpus.set_meta("w3", course="c1", course_title="알고리즘", week=3, path=p)
    slide = [{"page": 1, "text": "그래프 탐색 요약"}]
    corpus.save_chunks("w4", "4-graph", "slide", slide, fake_embed([slide[0]["text"]]), p)          # 대본이 없는 강의
    corpus.set_meta("w4", course="c1", course_title="알고리즘", week=4, path=p)
    return p


def judge(word, seen=None):
    def run(messages):
        if seen is not None:
            seen.append(messages)
        return word
    return run


def rows(db, video_id):
    with corpus.connect(db) as con:
        return con.execute("SELECT text, outcome, origin FROM questions WHERE video_id=?", (video_id,)).fetchall()


def ask(db, q, llm, kind, video="w3", t=612.0, **kw):
    return ask_mod.ask(video, t, q, embedder=fake_embed, llm=llm, judge=judge(kind), guard=lambda texts: texts, db_path=db, **kw)


def no_llm(messages):
    raise AssertionError("답 모델을 부르면 안 된다")


# ---------------------------------------------------------------- ①② 막연한 질문
def test_a_vague_question_on_a_video_is_answered_from_what_is_on_screen(db):
    seen = []

    def llm(messages):
        seen.append(messages[-1]["content"])
        return "지금은 동적 계획법에서 작은 문제의 답을 표에 저장해 다시 쓰는 부분이에요 [S1]."
    r = ask(db, "이해가 안 돼요", llm, "막연")
    assert r["insufficient"] is False and r["cited"] is True and r.get("route") is None
    assert "지금 보고 있는 부분" in seen[0] and "동적 계획법" in seen[0]                      # 이 시점의 교수님 설명을 근거로, 화면 질문과 같은 요청으로
    assert [(text, outcome) for text, outcome, _ in rows(db, "w3")] == [("이해가 안 돼요", "answered")]


def test_a_vague_question_without_a_transcript_asks_what_is_unclear_and_is_not_recorded(db):
    r = ask(db, "이해가 안 돼요", no_llm, "막연", video="w4", t=30.0)
    assert r["insufficient"] is True and r["route"] == "vague" and r["answer"] == route.VAGUE_ANSWER and r["draft"] is None
    assert "관련 없는" not in r["answer"] and rows(db, "w4") == []
    home = ask_mod.ask("course-c1", 0.0, "잘 모르겠어요", embedder=fake_embed, llm=no_llm, judge=judge("막연"), db_path=db)      # 강좌 홈에는 가리킬 화면이 없다
    assert home["route"] == "vague" and home["answer"] == route.VAGUE_ANSWER and rows(db, "course-c1") == []


# ---------------------------------------------------------------- ③④⑤ 운영 질문
def test_a_logistics_question_on_a_video_is_answered_from_the_notices(db):
    coursedocs.ingest_notices("c1", "installAAAA", [NOTICE], trusted=True, embedder=fake_embed, path=db)
    seen = []

    def llm(messages):
        seen.append(messages)
        return "기말 과제 제출 마감은 12월 5일 23:59예요 [S1]." if "공지사항 「기말 과제 공지」" in messages[1]["content"] else "강의에서 확인되지 않았어요"
    r = ask(db, "기말 과제 제출 마감 언제", llm, "운영")
    assert r["insufficient"] is False and r["admin"] is True and r["sources"][0]["kind"] == "notice" and r["sources"][0]["url"] == NOTICE["url"]
    assert "강좌 홈" in seen[-1][1]["content"] and "공지사항 「기말 과제 공지」" in seen[-1][1]["content"]      # 강좌 홈 질문과 같은 길(강좌 전체 자료 + 공지사항·강의계획서)로 찾는다
    assert rows(db, "w3") == [] and rows(db, "course-c1") == [(None, "answered", "video")]   # 글 없이 개수만, 강의 리포트에는 넣지 않는다
    assert corpus.count_admin_questions("c1", db) == 1


def test_a_logistics_question_with_no_notice_is_not_answered_from_general_knowledge(db):
    r = ask(db, "출석 인정 기준 몇 퍼센트", no_llm, "운영")
    assert r["insufficient"] is True and r["route"] == "extension" and r["admin"] is True and r["answer"] == route.ADMIN_NOT_FOUND
    assert r["draft"] == "출석 인정 기준 몇 퍼센트" and "관련 없는" not in r["answer"]        # 교수님께 묻는 길은 남긴다
    assert rows(db, "w3") == [] and rows(db, "course-c1") == [(None, "insufficient", "video")]


# ---------------------------------------------------------------- ⑥ 답 모델이 먼저 「확인되지 않았어요」라고 한 경우
def test_kinds_decided_after_the_model_found_nothing_take_the_same_paths(db):
    calls = []

    def llm(messages):
        calls.append(messages[-1]["content"])
        if "지금 보고 있는 부분" in calls[-1]:
            return "지금은 동적 계획법의 표 채우기를 설명하고 있어요 [S1]."
        return "강의에서 확인되지 않았어요"
    r = ask(db, "동적 계획법 표 가 뭔지 모르겠어요 다시", llm, "막연")                         # 근거는 닮았지만 모델이 답하지 못했다 → 갈래 판정 → 화면으로 다시
    assert r["insufficient"] is False and len(calls) >= 2 and "지금 보고 있는 부분" in calls[-1]
    r2 = ask(db, "동적 계획법 문제 시험 범위 인가요", lambda m: "강의에서 확인되지 않았어요", "운영")      # 운영 → 공지사항을 찾아본 뒤에만 「공지에서 찾지 못했어요」
    assert r2["insufficient"] is True and r2["admin"] is True and r2["answer"] == route.ADMIN_NOT_FOUND


# ---------------------------------------------------------------- ⑦ 판정은 하나다
def test_video_and_home_questions_share_one_judge_and_one_memory(db, monkeypatch):
    calls = []
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: (calls.append(messages[0]["content"]), "운영")[1])
    meta = corpus.get_meta("w3", db)
    assert route._kind(meta, "기말고사 언제 봐요", None) == "admin"
    assert route.route("course-c1", "기말고사  언제 봐요", None, db_path=db)["admin"] is True          # 강좌 홈에서 같은 질문: 다시 부르지 않는다
    assert route.route("w3", "기말고사 언제 봐요", fake_embed(["기말고사 언제 봐요"])[0], db_path=db)["admin"] is True
    assert len(calls) == 1 and calls[0] == route.KIND_SYSTEM
    for word, kind in (("내용", "content"), ("운영", "admin"), ("막연", "vague"), ("무관", "unrelated"), ("관련", "content"), ("글쎄요", "content")):
        assert route._judge_kind(meta, "질문", lambda m, w=word: w) == kind                # 애매한 답은 내용으로 (진짜 질문을 막지 않는다)


# ---------------------------------------------------------------- ⑧ 그대로인 것
def test_content_and_unrelated_questions_behave_as_before(db):
    out = ask(db, "퀵 정렬 원리", lambda m: "퀵 정렬은 기준 값을 하나 골라 그보다 작은 것과 큰 것으로 나누기를 되풀이하는 정렬 방법이에요. 나눈 조각마다 같은 일을 다시 해요.", "내용")
    assert out["insufficient"] is False and out["outside"] is True
    no = ask(db, "장학금 신청 방법", no_llm, "무관")
    assert no["route"] == "unrelated" and no["answer"] == route.UNRELATED_ANSWER
    assert [(text, outcome) for text, outcome, _ in rows(db, "w3")] == [("퀵 정렬 원리", "insufficient")]
