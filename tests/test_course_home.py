"""강좌 홈 질문 (R20, ADR-0045): 영상 시점 없이 강좌 전체 자료와 공지사항·강의계획서로 답한다.
합격 기준: ① 어느 주차 자료든 근거로 답하고 주차를 밝힌다 ② 시험·일정은 공지에 적힌 그대로, 작성일·글 주소와 함께 ③ 공지·강의계획서에 없는 운영 질문은 일반 지식으로 지어내지 않는다
④ 강좌 홈 질문은 영상의 교수자 집계에 섞이지 않는다 ⑤ 공지는 믿을 수 있는 곳에서 온 것만 켜지고 개인정보 모양은 가린다 ⑥ 영상 질문의 동작은 그대로다."""
import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import ask as ask_mod
from server import config, corpus, coursedocs, gateway

HOME = "course-c1"


def _seg(text, n=3):
    return [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(n)]


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "t.db"
    for vid, title, week, text in [
        ("w3", "3-dynamic_programming", 3, "동적 계획법 은 작은 문제 의 답 을 표 에 저장 해 다시 쓴다"),
        ("w5", "5-graph", 5, "너비 우선 탐색 은 큐 로 가까운 정점 부터 방문 한다"),
    ]:
        ch = corpus.chunk_segments(_seg(text))
        corpus.save_chunks(vid, title, "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="c1", course_title="알고리즘", week=week, path=p)
    return p


NOTICE = {"key": "101", "title": "중간고사 공지", "day": "2026-10-14", "url": "https://snowboard.sookmyung.ac.kr/mod/ubboard/article.php?id=1&bwid=101",
          "text": "중간고사 일시 는 10월 22일 15:00 이고 장소 는 가상관 101호 이며 시험 범위 는 2장 까지 입니다"}


def add_notice(db, item=NOTICE, **kw):
    return coursedocs.ingest_notices("c1", "installAAAA", [item], trusted=kw.pop("trusted", True), embedder=kw.pop("embedder", fake_embed), path=db, **kw)


def no_llm(messages):
    raise AssertionError("답 모델을 부르면 안 된다")


def ask(db, q, llm, judge=None, **kw):
    return ask_mod.ask(HOME, 0.0, q, embedder=fake_embed, llm=llm, judge=judge, db_path=db, **kw)


# ---------------------------------------------------------------- ① 강좌 전체 자료
def test_home_question_is_answered_from_any_week_and_names_the_week(db):
    seen = []

    def llm(messages):
        seen.append(messages)
        n = next(line.split("]")[0][2:] for line in messages[1]["content"].splitlines() if line.startswith("[S") and "너비 우선" in line)      # 그 내용이 든 발췌의 번호를 인용한다
        return f"너비 우선 탐색은 큐로 가까운 정점부터 방문해요 [S{n}]."
    r = ask(db, "너비 우선 탐색 큐 방문", llm)
    assert r["insufficient"] is False and r["cited"] is True
    cited = r["sources"][0]
    assert "3주차 「3-dynamic_programming」" in seen[0][1]["content"]                                   # 근거는 강좌 전체에서 온다 (주차와 강의 이름이 붙는다)
    assert cited["video_id"] == "w5" and cited["week"] == 5 and cited["label"].startswith("5주차 ")
    assert "강좌 홈" in seen[0][1]["content"] and "부근에서 질문" not in seen[0][1]["content"]        # 영상 시점을 지어내지 않는다
    assert r.get("route") != "elsewhere" and "note" not in r                                          # 「다른 주차」 안내는 영상 질문의 것이다


def test_home_question_about_a_course_without_material_is_unknown(db):
    with pytest.raises(ask_mod.UnknownVideo):
        ask_mod.ask("course-none", 0.0, "아무 질문", embedder=fake_embed, llm=no_llm, db_path=db)


# ---------------------------------------------------------------- ② 공지사항 근거
def test_exam_question_is_answered_from_the_notice_with_its_date_and_link(db):
    add_notice(db)
    seen = []

    def llm(messages):
        seen.append(messages[1]["content"])
        return "중간고사는 10월 22일 15:00에 가상관 101호에서 봐요 [S1]."
    r = ask(db, "중간고사 일시 장소 시험 범위", llm)
    assert r["insufficient"] is False
    src = next(s for s in r["sources"] if s["kind"] == "notice")
    assert src["label"] == "공지 10/14" and src["url"] == NOTICE["url"] and src["day"] == "2026-10-14" and src["title"] == "중간고사 공지"
    assert "공지사항 「중간고사 공지」 2026-10-14 작성" in seen[0]                                        # 모델이 언제 쓴 공지인지 안다
    assert "22일" in r["answer"] and "101호" in r["answer"]                                           # 공지에 있는 숫자는 근거 밖 낱말 검사에 걸리지 않는다


def test_home_question_knows_today_so_past_exams_can_be_left_out(db, monkeypatch):
    """「시험 범위」를 물으면 끝난 중간고사 범위까지 나왔다(F108): 오늘 날짜를 주고 지난 일정은 빼라고 한다. 영상 질문에는 날짜를 주지 않는다."""
    add_notice(db)
    monkeypatch.setattr(ask_mod, "_today", lambda: "2026-11-25")
    seen = []
    ask(db, "중간고사 일시 장소 시험 범위", lambda m: (seen.append(m), "10월 22일이에요 [S1].")[1])
    assert "[오늘] 2026-11-25" in seen[0][1]["content"] and "이미 지난 일" in seen[0][0]["content"]
    video = []
    ask_mod.ask("w3", 5.0, "동적 계획법 표 저장", embedder=fake_embed, llm=lambda m: (video.append(m), "표에 저장해요 [S1].")[1], db_path=db)
    assert "[오늘]" not in video[0][1]["content"] and "이미 지난 일" not in video[0][0]["content"]


def test_status_lists_the_notice_numbers_so_the_extension_reads_only_new_ones(db):
    add_notice(db)
    add_notice(db, {**NOTICE, "key": "102", "title": "휴강 안내", "text": "다음 주 목요일 수업 은 휴강 입니다"})
    assert coursedocs.status("c1", db)["notice_keys"] == ["101", "102"]


def test_a_date_that_is_not_in_the_notice_is_dropped(db):
    add_notice(db)
    r = ask(db, "중간고사 일시 장소 시험 범위", lambda m: "중간고사는 10월 22일이에요 [S1]. 기말고사는 12월 19일이에요 [S1].")
    assert "22일" in r["answer"] and "19일" not in r["answer"]                                          # 지어낸 날짜가 든 문장은 빠진다


def test_irrelevant_notices_are_not_given_as_evidence(db):
    add_notice(db)
    seen = []
    ask(db, "너비 우선 탐색 큐 방문", lambda m: (seen.append(m[1]["content"]), "큐로 방문해요 [S1].")[1])
    assert "공지사항" not in seen[0]                                                                    # 내용 질문에 무관한 공지(날짜)가 섞이지 않는다


def test_a_notice_that_only_shares_a_few_words_stays_out_of_a_content_question(db):
    """기준(MIN_SIMILARITY)은 넘지만 강의 자료보다 훨씬 덜 닮은 공지는 근거에 넣지 않는다 (실제 임베딩에서는 무관한 공지도 기준을 넘는다, F107)."""
    add_notice(db, {**NOTICE, "text": "과제 는 너비 탐색 큐 구현 입니다 제출 은 다음 주 입니다"})
    seen = []
    ask(db, "너비 우선 탐색 큐 방문", lambda m: (seen.append(m[1]["content"]), "큐로 방문해요 [S1].")[1])
    assert "공지사항" not in seen[0] and "교수님 설명" in seen[0]


def test_an_exam_question_is_not_padded_with_unrelated_lecture_pages(db):
    add_notice(db)
    seen = []
    ask(db, "중간고사 일시 장소 시험 범위", lambda m: (seen.append(m[1]["content"]), "10월 22일이에요 [S1].")[1])
    assert "공지사항 「중간고사 공지」" in seen[0] and "교수님 설명" not in seen[0]


def test_newest_notice_comes_first(db):
    add_notice(db)
    add_notice(db, {**NOTICE, "key": "102", "title": "중간고사 장소 변경", "day": "2026-10-20", "text": "중간고사 일시 는 10월 22일 15:00 이고 장소 는 미래관 202호 로 바뀌었습니다 시험 범위 는 2장"})
    seen = []
    ask(db, "중간고사 일시 장소 시험 범위", lambda m: (seen.append(m[1]["content"]), "미래관 202호예요 [S1].")[1])
    assert seen[0].index("중간고사 장소 변경") < seen[0].index("「중간고사 공지」")


# ---------------------------------------------------------------- ③ 근거 없는 질문의 갈래
def test_course_logistics_without_evidence_are_not_answered_from_general_knowledge(db):
    def llm(messages):
        if "넷 중 하나" in messages[0]["content"]:
            return "운영"
        raise AssertionError("운영 질문은 일반 지식으로 답하지 않는다")
    r = ask(db, "기말 프로젝트 제출 마감 언제", llm)
    assert r["insufficient"] is True and r["route"] == "extension" and r["admin"] is True and r["sources"] == []
    assert "공지사항" in r["answer"]


def test_course_topic_without_material_gets_an_outside_answer(db):
    def llm(messages):
        if "넷 중 하나" in messages[0]["content"]:
            return "내용"
        return "퀵 정렬은 기준 값을 하나 골라 그보다 작은 것과 큰 것으로 나누기를 되풀이하는 정렬 방법이에요. 나눈 조각마다 같은 일을 다시 해요."
    r = ask(db, "퀵 정렬 원리", llm)
    assert r["insufficient"] is False and r["outside"] is True and r["answer"].startswith(ask_mod.OUTSIDE_LEAD)


def test_unrelated_question_gets_guidance_only_and_is_not_recorded(db):
    r = ask(db, "장학금 신청 방법", lambda m: "무관")
    assert r["route"] == "unrelated" and r["insufficient"] is True
    with corpus.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0


# ---------------------------------------------------------------- ④ 기록
def test_a_home_content_question_counts_for_the_lecture_it_was_answered_from(db):
    """11/25 바꿈: 강좌 홈의 수업 내용 질문은 근거가 나온 강의의 질문으로 센다(시간 그래프는 빼고). 자세한 규칙은 test_course_home_record.py."""
    def llm(messages):
        n = next(l.split("]")[0][2:] for l in messages[1]["content"].splitlines() if l.startswith("[S") and "너비 우선" in l)
        return f"큐로 방문해요 [S{n}]."
    ask(db, "너비 우선 탐색 큐 방문", llm, judge=lambda m: "내용")
    with corpus.connect(db) as con:
        rows = con.execute("SELECT video_id, origin FROM questions").fetchall()
    assert rows == [("w5", "home")]
    videos = {v["video_id"]: v["questions"] for v in corpus.list_videos("c1", db)}
    assert videos == {"w3": 0, "w5": 1}


# ---------------------------------------------------------------- ⑤ 공지 받기
def test_notice_masks_contact_details(db):
    add_notice(db, {**NOTICE, "text": "시험지 확인 이 어려운 학생 은 메일 (prof@example.ac.kr) 이나 010-1234-5678 로 연락 주세요"})
    chunks, _ = corpus.load_course_docs("c1", db)
    assert "prof@" not in chunks[0]["text"] and "1234" not in chunks[0]["text"]


def test_untrusted_notice_needs_two_reporters(db):
    one = coursedocs.ingest_notices("c1", "ip:aaaa", [NOTICE], trusted=False, embedder=fake_embed, path=db)
    assert one == {"accepted": 1, "live": 0, "skipped": 0} and corpus.load_course_docs("c1", db) is None
    again = coursedocs.ingest_notices("c1", "ip:aaaa", [NOTICE], trusted=False, embedder=fake_embed, path=db)      # 같은 곳이 두 번 알려도 켜지지 않는다
    assert again["live"] == 0
    two = coursedocs.ingest_notices("c1", "ip:bbbb", [NOTICE], trusted=False, embedder=fake_embed, path=db)
    assert two["live"] == 1 and corpus.load_course_docs("c1", db) is not None


def test_unchanged_notice_is_not_embedded_again_and_an_edit_replaces_it(db):
    add_notice(db)

    def boom(texts):
        raise AssertionError("바뀌지 않은 공지는 다시 임베딩하지 않는다")
    assert add_notice(db, embedder=boom) == {"accepted": 0, "live": 0, "skipped": 1}
    add_notice(db, {**NOTICE, "text": "중간고사 일시 는 10월 23일 로 바뀌었습니다"})
    chunks, _ = corpus.load_course_docs("c1", db)
    assert len(chunks) == 1 and "23일" in chunks[0]["text"]


def test_deleted_notice_is_removed_when_a_trusted_reader_no_longer_sees_it(db):
    add_notice(db)
    add_notice(db, {**NOTICE, "key": "102", "title": "휴강 안내", "text": "다음 주 목요일 수업 은 휴강 입니다"}, present=["102"])
    chunks, _ = corpus.load_course_docs("c1", db)
    assert {c["key"] for c in chunks} == {"102"}


def test_syllabus_pages_are_read_once_and_become_evidence(db):
    calls = []

    def reader(png):
        calls.append(png)
        return "평가 방법: 중간고사 30%, 기말고사 40%, 과제 20%, 출석 10%\n교수 연락처: prof@example.ac.kr"
    out = coursedocs.ingest_syllabus("c1", [b"\x89PNG-page-1"], embedder=fake_embed, reader=reader, path=db)
    assert out["chunks"] >= 1 and len(calls) == 1
    assert coursedocs.ingest_syllabus("c1", [b"\x89PNG-page-1"], embedder=fake_embed, reader=reader, path=db)["skipped"] is True and len(calls) == 1
    chunks, _ = corpus.load_course_docs("c1", db)
    assert chunks[0]["kind"] == "syllabus" and "prof@" not in chunks[0]["text"]
    r = ask(db, "평가 방법 중간고사 기말고사 과제 출석", lambda m: "중간고사 30%, 기말고사 40%, 과제 20%, 출석 10%예요 [S1].")
    src = next(s for s in r["sources"] if s["kind"] == "syllabus")
    assert src["label"] == "강의계획서" and "40%" in r["answer"]


def test_qna_draft_from_the_course_home_does_not_invent_a_lecture_or_time(db):
    from server import qna
    out = qna.compose(HOME, 0.0, "기말 프로젝트 마감 언제예요", chat=lambda m, **kw: "기말 프로젝트의 제출 마감이 언제인지 궁금합니다.\n기말 프로젝트 제출 마감", db_path=db)
    assert out["subject"] == "기말 프로젝트 제출 마감 관련 질문"
    text = " ".join(out["paragraphs"])
    assert "영상" not in text and "주차" not in text and "강의를 보다가" not in text


def test_a_table_that_crosses_syllabus_pages_stays_in_one_piece(db):
    """평가표가 쪽을 넘어가면 「평가방법: 중간고사」와 그 비율이 다른 조각에 떨어졌다(F111): 쪽을 이어 붙인 뒤 나눈다."""
    pages = {b"\x89PNG-p1": "평가계획\n평가방법: 중간고사\n평가횟수: 1", b"\x89PNG-p2": "결과처리(Weighing): 40.0\n평가방법: 기말고사\n결과처리(Weighing): 40.0"}
    coursedocs.ingest_syllabus("c1", list(pages), embedder=fake_embed, reader=lambda png: pages[png], path=db)
    chunks = [c["text"] for c in corpus.load_course_docs("c1", db)[0]]
    assert any("평가방법: 중간고사" in t and "40.0" in t for t in chunks)


def test_a_syllabus_stored_page_by_page_is_resplit_without_reading_again(db):
    old = ["강의계획서 (2쪽)\n평가방법: 중간고사\n평가횟수: 1", "강의계획서 (3쪽)\n결과처리(Weighing): 40.0"]
    corpus.save_course_doc("c1", "syllabus", "syllabus", "강의계획서", "2026-11-25", None, "h1", old, fake_embed(old), db)
    assert coursedocs.rechunk_syllabus("c1", embedder=fake_embed, path=db) == 1
    chunks = [c["text"] for c in corpus.load_course_docs("c1", db)[0]]
    assert chunks == ["강의계획서\n평가방법: 중간고사\n평가횟수: 1\n결과처리(Weighing): 40.0"]
    assert coursedocs.rechunk_syllabus("c1", embedder=fake_embed, path=db) == 0                   # 이미 다시 나눴으면 할 일이 없다
    assert coursedocs.status("c1", db)["syllabus"] is True


def test_syllabus_drops_lines_that_name_people(db):
    """실제 강의계획서를 읽은 글에 교수님 실명이 남았다(11/25): 사람 이름 칸은 줄째 빼고, 나머지는 그대로 둔다 (이름은 가상)."""
    text = "담당교수(Professor)\n교수명(Name): 홍길동\n소속(Department): 가상학부\n담당 조교: 김철수\n조교(TA): 이영희\n평가 방법: 중간고사 40%, 기말고사 40%"
    coursedocs.ingest_syllabus("c1", [b"\x89PNG-names"], embedder=fake_embed, reader=lambda png: text, path=db)
    stored = "\n".join(c["text"] for c in corpus.load_course_docs("c1", db)[0])
    assert "홍길동" not in stored and "김철수" not in stored and "이영희" not in stored
    assert "소속(Department): 가상학부" in stored and "기말고사 40%" in stored and "담당교수(Professor)" in stored


# ---------------------------------------------------------------- ⑥ 영상 질문은 그대로
def test_video_question_does_not_use_notices(db):
    add_notice(db)
    r = ask_mod.ask("w3", 5.0, "중간고사 일시 장소 시험 범위", embedder=fake_embed, llm=lambda m: "무관", judge=lambda m: "무관", db_path=db)
    assert r["route"] == "unrelated"                                                                    # 영상 질문창의 갈래는 바꾸지 않았다


# ---------------------------------------------------------------- HTTP
@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(gateway, "chat", lambda messages, **kw: "큐로 가까운 정점부터 방문해요 [S1].")
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "test-key")
    from server import main
    main._hits.clear()
    return TestClient(main.app)


def test_api_home_ask_and_status(client):
    r = client.post("/ask", json={"video_id": HOME, "t": 0, "question": "너비 우선 탐색 큐 방문"})
    assert r.status_code == 200 and r.json()["insufficient"] is False
    assert client.post("/ask", json={"video_id": "course-none", "t": 0, "question": "q"}).status_code == 404
    r = client.post("/course/notices", json={"course": "c1", "reporter": "installAAAA", "items": [NOTICE]})
    assert r.status_code == 200 and r.json()["live"] == 1                                              # 이 PC에서 온 것은 바로 켜진다
    st = client.get("/course/status", params={"course": "c1"}).json()
    assert st["known"] is True and st["notices"] == 1 and st["syllabus"] is False
    remote = {"X-Forwarded-For": "203.0.113.9"}
    assert client.post("/course/notices", json={"course": "nope", "reporter": "installAAAA", "items": [NOTICE]}, headers=remote).status_code == 422      # 터널로 온 요청은 서버가 모르는 강좌에 공지를 심지 못한다


def test_course_without_lectures_answers_from_its_notices(client):
    """강의를 하나도 준비하지 않은 과목도 이 PC에서 받은 공지가 있으면 아는 강좌가 되고, 강좌 홈 질문에 그 공지로 답한다."""
    assert client.get("/course/status", params={"course": "c9"}).json()["known"] is False
    assert client.post("/ask", json={"video_id": "course-c9", "t": 0, "question": "중간고사 언제야"}).status_code == 404
    r = client.post("/course/notices", json={"course": "c9", "reporter": "installAAAA", "items": [NOTICE]})
    assert r.status_code == 200 and r.json()["live"] == 1
    assert client.get("/course/status", params={"course": "c9"}).json()["known"] is True
    r = client.post("/ask", json={"video_id": "course-c9", "t": 0, "question": NOTICE["text"]})
    assert r.status_code == 200 and [s["kind"] for s in r.json()["sources"]] == ["notice"]


def test_api_remote_notice_waits_and_remote_syllabus_needs_the_key(client):
    remote = {"X-Forwarded-For": "203.0.113.9"}
    r = client.post("/course/notices", json={"course": "c1", "reporter": "installAAAA", "items": [NOTICE]}, headers=remote)
    assert r.json()["live"] == 0
    body = {"course": "c1", "pages": ["iVBORw0KGgo="]}
    assert client.post("/course/syllabus", json=body, headers=remote).status_code == 403
    assert client.post("/course/notices", json={"course": "c1", "reporter": "installAAAA", "items": [NOTICE]}, headers={**remote, "X-Snowmate-Key": "test-key"}).json()["live"] == 1


def test_api_notice_url_must_be_a_snowboard_article(client):
    bad = {**NOTICE, "url": "https://evil.example/article.php?id=1"}
    assert client.post("/course/notices", json={"course": "c1", "reporter": "installAAAA", "items": [bad]}).status_code == 422
