"""올린 보충 자료는 답의 근거다 (ADR-0047).
합격 기준: ① 영상 질문은 그 주차까지 올린 보충 자료를 「N주차 보충 자료」로 인용하고 눌러 볼 자리(sid, slide_id)를 준다 ② 뒤 주차의 보충 자료는 쓰지 않는다
③ 강좌 홈 질문은 모든 주차의 보충 자료를 같은 이름표로 쓴다 ④ 보충 자료를 인용한 질문은 그 자료의 관련 질문으로 묶인다 ⑤ 바꿔 쓰거나 내리면 근거와 묶음도 지워진다."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, slides, supplement

SUP = "메모이제이션 은 계산 한 부분 문제 의 값 을 기억 해 같은 계산 을 되풀이 하지 않는다"


def _seg(text, n=3):
    return [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(n)]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    for vid, title, week, text in [
        ("w3", "3-dynamic_programming", 3, "동적 계획법 은 작은 문제 의 답 을 표 에 저장 한다"),
        ("w4", "4-greedy", 4, "탐욕 알고리즘 은 지금 가장 좋아 보이는 것 을 고른다"),
        ("w5", "5-graph", 5, "너비 우선 탐색 은 큐 로 가까운 정점 부터 방문 한다"),
    ]:
        ch = corpus.chunk_segments(_seg(text))
        corpus.save_chunks(vid, title, "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="c1", course_title="알고리즘", week=week, path=p)
    return p


def upload(db, vid="w3", text=SUP, title="메모이제이션 정리"):
    return supplement.save(vid, "메모이제이션", title, [{"text": text, "sources": []}], db, embedder=fake_embed)


def cite(marker):
    """근거 가운데 marker가 든 발췌를 인용하는 가짜 답 모델."""
    seen = []

    def llm(messages):
        seen.append(messages[1]["content"])
        n = next((line.split("]")[0][2:] for line in messages[1]["content"].splitlines() if line.startswith("[S") and marker in line), None)
        return f"같은 계산을 되풀이하지 않아요 [S{n}]." if n else "강의에서 확인되지 않았어요."
    return llm, seen


def test_video_question_cites_an_earlier_week_supplement_by_week(db):
    sid = upload(db)
    llm, seen = cite("보충 자료")
    r = ask_mod.ask("w4", 30.0, "메모이제이션 은 같은 계산 을 되풀이 하지 않는다", embedder=fake_embed, llm=llm, db_path=db)
    assert "3주차 보충 자료 「메모이제이션 정리」" in seen[0]
    src = next(s for s in r["sources"] if s["kind"] == "supplement")
    assert src["label"] == "3주차 보충 자료" and src["sid"] == sid and src["slide_id"] == f"sup-w3-{sid}" and src["page"] == 1
    with corpus.connect(db) as con:
        assert con.execute("SELECT sid FROM supplement_questions").fetchall() == [(sid,)]        # 관련 질문으로 묶였다


def test_a_later_week_supplement_is_not_evidence(db):
    upload(db, vid="w5")
    llm, seen = cite("보충 자료")
    ask_mod.ask("w4", 30.0, "메모이제이션 은 같은 계산 을 되풀이 하지 않는다", embedder=fake_embed, llm=llm, db_path=db)
    assert all("보충 자료" not in s for s in seen)


def test_course_home_question_uses_supplements_with_the_week_label(db):
    upload(db, vid="w5")
    llm, seen = cite("보충 자료")
    r = ask_mod.ask("course-c1", 0.0, "메모이제이션 은 같은 계산 을 되풀이 하지 않는다", embedder=fake_embed, llm=llm, db_path=db)
    assert any(s["kind"] == "supplement" and s["label"] == "5주차 보충 자료" for s in r["sources"])


def test_unrelated_question_does_not_pull_the_supplement(db):
    upload(db)
    llm, seen = cite("보충 자료")
    ask_mod.ask("w4", 30.0, "탐욕 알고리즘 은 지금 가장 좋아 보이는 것 을 고른다", embedder=fake_embed, llm=llm, db_path=db)
    assert all("보충 자료" not in s for s in seen)


def test_replacing_or_removing_clears_evidence_and_tags(db):
    sid = upload(db)
    llm, _ = cite("보충 자료")
    ask_mod.ask("w4", 30.0, "메모이제이션 은 같은 계산 을 되풀이 하지 않는다", embedder=fake_embed, llm=llm, db_path=db)
    new = upload(db, text="부분 문제 의 값 을 표 에 기억 한다", title="고친 정리")
    with corpus.connect(db) as con:
        assert con.execute("SELECT DISTINCT sid FROM supplement_chunks").fetchall() == [(new,)]
        assert [r[0] for r in con.execute("SELECT text FROM supplement_chunks WHERE sid=?", (new,))] != [SUP]            # 근거 조각은 고친 글로 바뀐다
        assert con.execute("SELECT COUNT(*) FROM supplement_questions WHERE sid=?", (sid,)).fetchone()[0] == 1          # 같은 주제로 글만 고쳤다: 관련 질문은 남는다 (ADR-0063)
    other = supplement.save("w3", "다른 주제", "다른 자료", [{"text": "부분 문제 의 값 을 표 에 기억 한다", "sources": []}], db, embedder=fake_embed)
    with corpus.connect(db) as con:
        assert other == sid and con.execute("SELECT COUNT(*) FROM supplement_questions WHERE sid=?", (sid,)).fetchone()[0] == 0      # 주제가 바뀌면 처음부터
    supplement.remove(new, db)
    assert corpus.load_supplements("c1", db) is None


def test_upload_still_works_when_embedding_fails(db):
    def broken(texts):
        raise RuntimeError("게이트웨이 오류")
    sid = supplement.save("w3", "메모이제이션", "정리", [{"text": SUP, "sources": []}], db, embedder=broken)
    assert supplement.published(sid, db) is not None and corpus.load_supplements("c1", db) is None


def test_evidence_texts_carry_the_title_and_the_table():
    out = supplement.evidence_texts("리스", "측정", [{"text": "리스부채는 현재가치로 잰다"}], {"header": ["구분", "값"], "rows": [["A", "1"]]}, [{"text": "글상자"}])
    assert out == ["리스 · 측정: 리스부채는 현재가치로 잰다", "리스 · 측정: 구분 | 값 / A | 1", "리스 · 측정: 글상자"]


def test_course_home_exam_question_is_not_padded_with_a_supplement(db):
    from server import coursedocs
    upload(db, text="중간고사 범위 와 메모이제이션 의 관계 는 강의 에서 다룬다")              # 낱말 몇 개가 겹치는 보충 자료
    coursedocs.ingest_notices("c1", "installAAAA", [{"key": "1", "title": "중간고사 공지", "day": "2026-10-14", "url": "https://snowboard.sookmyung.ac.kr/mod/ubboard/article.php?id=1&bwid=1",
                                                     "text": "중간고사 일시 는 10월 22일 이고 장소 는 가상관 101호 이며 범위 는 2장 까지"}], trusted=True, embedder=fake_embed, path=db)
    llm, seen = cite("공지")
    ask_mod.ask("course-c1", 0.0, "중간고사 일시 와 장소 는 10월 22일 가상관 101호", embedder=fake_embed, llm=llm, db_path=db)
    assert "보충 자료" not in seen[0]                                                       # 공지 쪽이 훨씬 닮았으면 강의 쪽(보충 자료 포함)은 넣지 않는다


def test_bookmarks_count_each_install_once_and_can_be_undone(db):
    sid = upload(db)
    assert supplement.mark(sid, "install-aaaa", True, db) == 1 and supplement.mark(sid, "install-aaaa", True, db) == 1
    assert supplement.mark(sid, "install-bbbb", True, db) == 2 and supplement.mark(sid, "install-aaaa", False, db) == 1
    assert supplement.mark(999, "install-aaaa", True, db) is None
    with corpus.connect(db) as con:
        assert all("install" not in r[0] for r in con.execute("SELECT viewer FROM supplement_saves"))      # 해시만 저장한다


def test_next_lecture_report_gets_views_bookmarks_and_related_questions(db):
    sid = upload(db)
    supplement.view(sid, "install-aaaa", db)
    supplement.mark(sid, "install-aaaa", True, db)
    llm, _ = cite("보충 자료")
    ask_mod.ask("w4", 30.0, "메모이제이션 은 같은 계산 을 되풀이 하지 않는다", embedder=fake_embed, llm=llm, db_path=db)
    prev = supplement.previous_for("w4", db)
    assert prev["id"] == sid and (prev["views"], prev["saves"], prev["related"]) == (1, 1, 1)
    assert prev["questions"][0]["text"].startswith("메모이제이션") and prev["questions"][0]["video_id"] == "w4"


def test_api_bookmark(client_db):
    c, db = client_db
    sid = upload(db)
    assert c.post(f"/supplement/{sid}/save", json={"install": "install-aaaa", "on": True}).json() == {"saves": 1}
    assert c.post("/supplement/999/save", json={"install": "install-aaaa", "on": True}).status_code == 404
    assert c.post(f"/supplement/{sid}/save", json={"install": "x", "on": True}).status_code == 422


def test_api_student_routes_list_open_count_and_download(client_db):
    """학생에게 열린 보충 자료 경로: 강좌 목록, 열람 수(같은 설치는 한 번), PDF 받기. 올리지 않은 번호는 404."""
    c, db = client_db
    sid = upload(db)
    items = c.get("/supplements/course", params={"course": "c1"}).json()["items"]
    assert [(x["id"], x["video_id"], x["week"]) for x in items] == [(sid, "w3", 3)]
    assert c.get("/supplements/course", params={"course": "nope"}).json()["items"] == []
    assert c.post(f"/supplement/{sid}/view", json={"install": "install-aaaa"}).json() == {"views": 1}
    assert c.post(f"/supplement/{sid}/view", json={"install": "install-aaaa"}).json() == {"views": 1}          # 같은 설치는 한 번
    assert c.post(f"/supplement/{sid}/view", json={"install": "install-bbbb"}).json() == {"views": 2}
    assert c.post("/supplement/999/view", json={"install": "install-aaaa"}).status_code == 404
    r = c.get(f"/supplement/{sid}.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-"
    assert c.get("/supplement/999.pdf").status_code == 404


@pytest.fixture
def client_db(db, monkeypatch):
    from fastapi.testclient import TestClient
    from server import config, main
    monkeypatch.setattr(config, "DB_PATH", db)
    return TestClient(main.app), db


def test_related_questions_of_the_last_supplement_go_into_the_next_draft(db):
    import json
    upload(db)
    llm, _ = cite("보충 자료")
    ask_mod.ask("w4", 30.0, "메모이제이션 은 같은 계산 을 되풀이 하지 않는다", embedder=fake_embed, llm=llm, db_path=db)
    corpus.cache_put("insights:t:w4:q1.1f0.0", json.dumps({"clusters": [{"label": "탐욕 선택", "size": 4, "representative": "탐욕 알고리즘 은 왜 지금 좋은 것 을 고르나요",
                                                                          "examples": [], "t_median": 10.0, "bins": {}}]}, ensure_ascii=False), db)
    seen = []

    def draft_llm(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"title": "탐욕", "points": [{"text": "탐욕 알고리즘 은 지금 가장 좋아 보이는 것 을 고른다", "src": [1]}]}, ensure_ascii=False)
    supplement.draft("w4", "탐욕 선택", embedder=fake_embed, llm=draft_llm, checker=lambda m: "{}", db_path=db)
    assert "[지난 보충 자료를 보고도 나온 질문] (지난 보충 자료 「메모이제이션 정리」)" in seen[0] and "- 메모이제이션 은 같은 계산" in seen[0]


def test_upload_does_not_wait_for_the_embedding(db, monkeypatch):
    import threading
    from server import gateway
    gate = threading.Event()

    def slow(texts):
        gate.wait(5)
        return fake_embed(texts)
    monkeypatch.setattr(gateway, "embed", slow)
    sid = supplement.save("w3", "메모이제이션", "정리", [{"text": SUP, "sources": []}], db)        # 임베딩이 끝나기 전에 돌아온다
    assert supplement.published(sid, db) is not None and corpus.load_supplements("c1", db) is None
    gate.set()
    for _ in range(50):
        if corpus.load_supplements("c1", db) is not None:
            break
        threading.Event().wait(0.1)
    assert corpus.load_supplements("c1", db) is not None                                         # 끝나면 근거로 들어간다
