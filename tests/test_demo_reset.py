"""시연 되돌리기 도구: 가상이 아닌 흔적만 지우고 보충 자료를 적어 둔 상태로 되돌린다 (가상 데이터는 그대로)."""
import pytest

from conftest import fake_embed
from server import config, corpus, slides, supplement
from tools import demo_reset


@pytest.fixture
def course(tmp_path, monkeypatch):
    p = tmp_path / "t.db"
    monkeypatch.setattr(config, "DB_PATH", p)
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "sup")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    monkeypatch.setattr(demo_reset, "BASE", tmp_path / "baseline")
    for vid, week in (("v1", 1), ("v2", 2)):
        segs = [{"start": 0.0, "end": 10.0, "text": "재귀 는 함수 가 자기 자신 을 호출 한다"}]
        corpus.save_chunks(vid, f"{week}주차", "speech", segs, fake_embed([s["text"] for s in segs]), p)
        corpus.set_meta(vid, course="c1", course_title="알고리즘", week=week, title=f"{week}주차", overwrite=True, path=p)
    return p


def _counts(p):
    with corpus.connect(p) as con:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("questions", "forwards", "followups", "supplements", "supplement_views", "supplement_saves")}


def test_reset_removes_rehearsal_traces_and_restores_the_saved_supplement(course, capsys):
    p = course
    sid = supplement.save("v1", ["종료 조건"], "시작 상태", [{"text": "가", "sources": []}], p, topics=[{"ids": [1], "qs": ["가"]}], embedder=fake_embed)
    seeded = corpus.log_question("v2", 5.0, "가상 질문", "answered", 0.7, "2026-11-28", p)
    with corpus.connect(p) as con:
        con.execute("UPDATE questions SET synthetic=1 WHERE id=?", (seeded,))
        con.execute("INSERT INTO supplement_views(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, "seed-1", "2026-11-28"))
        con.execute("INSERT INTO supplement_questions(question_id, sid, score) VALUES (?,?,?)", (seeded, sid, 0.8))
    before = _counts(p)
    demo_reset.save("c1", [], apply=True)

    # 리허설: 질문을 치고(강의·강좌 홈), 보충 자료를 고쳐 올리고 열어 북마크하고, 다른 강의에 보충 자료를 하나 더 만든다
    q = corpus.log_question("v1", 3.0, "리허설에서 친 질문", "answered", 0.7, "2026-12-01", p)
    corpus.log_question(corpus.COURSE_PREFIX + "c1", 0.0, None, "answered", 0.7, "2026-12-01", p, origin="home")
    with corpus.connect(p) as con:
        con.execute("INSERT INTO followups(question_id, text, day) VALUES (?,?,?)", (q, "더 쉽게", "2026-12-01"))
        con.execute("INSERT INTO forwards(video_id, t, text, day) VALUES (?,?,?,?)", ("v1", 3.0, "Q&A로 보낸 질문", "2026-12-01"))
    supplement.save("v1", ["종료 조건"], "고쳐 올림", [{"text": "가를 고쳤다", "sources": []}], p, topics=[{"ids": [1], "qs": ["가"]}], embedder=fake_embed)
    supplement.view(sid, "presenter", p)
    supplement.mark(sid, "presenter", True, p)
    extra = supplement.save("v2", ["다른 주제"], "리허설 자료", [{"text": "나", "sources": []}], p, embedder=fake_embed)
    assert _counts(p) != before

    demo_reset.reset("c1", apply=False, warm=False)                      # 미리 보기는 아무것도 바꾸지 않는다
    assert "미리 보기" in capsys.readouterr().out and supplement.items("v1", p)[0]["title"] == "고쳐 올림"

    demo_reset.reset("c1", apply=True, warm=False)
    assert _counts(p) == before                                           # 가상 질문과 가상 열람은 그대로, 리허설 흔적만 사라진다
    got = supplement.items("v1", p)[0]
    assert got["id"] == sid and got["title"] == "시작 상태" and got["views"] == 1 and got["saves"] == 0 and got["related"] == 1
    assert supplement.published(extra, p) is None and not supplement.pdf_path("v2", extra).exists()
    assert supplement.pdf_path("v1", sid).exists()
    assert list(p.parent.glob("t.before-demo-reset-*.db"))               # 바꾸기 전에 백업을 남긴다
    demo_reset.reset("c1", apply=False, warm=False)
    out = capsys.readouterr().out
    assert "강의에서 친 질문 0" in out and "내릴 것 0 · 되돌릴 것 0" in out


def test_reset_needs_a_saved_start_state_and_save_can_drop_rehearsal_supplements(course):
    p = course
    with pytest.raises(SystemExit):
        demo_reset.reset("c1", apply=False, warm=False)
    keep = supplement.save("v1", ["종료 조건"], "남길 것", [{"text": "가", "sources": []}], p, embedder=fake_embed)
    drop = supplement.save("v2", ["다른 주제"], "내릴 것", [{"text": "나", "sources": []}], p, embedder=fake_embed)
    with pytest.raises(SystemExit):
        demo_reset.save("c1", [999], apply=True)
    demo_reset.save("c1", [drop], apply=False)
    assert supplement.published(drop, p) is not None                      # 미리 보기는 내리지 않는다
    demo_reset.save("c1", [drop], apply=True)
    assert supplement.published(drop, p) is None and supplement.published(keep, p) is not None
    demo_reset.reset("c1", apply=True, warm=False)
    assert [s["title"] for s in supplement.items("v1", p)] == ["남길 것"]


def test_recording_takes_the_supplement_down_and_lends_the_virtual_reactions_to_the_new_one(course):
    """보충 자료를 만드는 장면: 올린 자료를 내려 「만들기」 제안이 뜨게 하고, 새로 올린 자료에 시작 상태의 가상 반응을 붙인다. 되돌리기가 모두 되돌린다."""
    p = course
    sid = supplement.save("v1", ["종료 조건"], "시작 상태", [{"text": "가", "sources": []}], p, topics=[{"ids": [1], "qs": ["가"]}], embedder=fake_embed)
    seeded = corpus.log_question("v2", 5.0, "가상 질문", "answered", 0.7, "2026-11-28", p)
    real = corpus.log_question("v2", 6.0, "실제 질문", "answered", 0.7, "2026-11-28", p)
    with corpus.connect(p) as con:
        con.execute("UPDATE questions SET synthetic=1 WHERE id=?", (seeded,))
        con.executemany("INSERT INTO supplement_views(sid, viewer, day, synthetic) VALUES (?,?,?,?)", [(sid, "seed-1", "2026-11-28", 1), (sid, "seed-2", "2026-11-28", 1), (sid, "presenter", "2026-11-28", 0)])
        con.execute("INSERT INTO supplement_saves(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, "seed-1", "2026-11-28"))
        con.executemany("INSERT INTO supplement_questions(question_id, sid, score) VALUES (?,?,?)", [(seeded, sid, 0.8), (real, sid, 0.7)])
    demo_reset.save("c1", [], apply=True)
    before = _counts(p)

    assert demo_reset.take_down("c1", "v1") == sid
    assert supplement.items("v1", p) == [] and demo_reset.take_down("c1", "v1") is None          # 올린 것이 없으면 할 일이 없다
    assert demo_reset.lend_reactions("c1", "v1") == {}                                           # 아직 올린 것이 없다
    new = supplement.save("v1", ["다른 주제"], "새로 만든 자료", [{"text": "나", "sources": []}], p, embedder=fake_embed)
    assert new != sid and supplement.items("v1", p)[0]["views"] == 0
    assert demo_reset.lend_reactions("c1", "v1") == {"views": 2, "saves": 1, "related": 1}      # 가상인 것만: 시연자의 열람과 실제 질문은 옮기지 않는다
    assert demo_reset.lend_reactions("c1", "v1") == {"views": 2, "saves": 1, "related": 1}      # 두 번 불러도 늘지 않는다
    with corpus.connect(p) as con:
        assert {r[0] for r in con.execute("SELECT synthetic FROM supplement_views WHERE sid=?", (new,))} == {1}
    supplement.view(new, "presenter", p)
    assert supplement.items("v1", p)[0]["views"] == 3

    demo_reset.reset("c1", apply=True, warm=False)
    got = supplement.items("v1", p)[0]
    assert _counts(p) == {**before, "questions": before["questions"] - 1}          # 가상이 아닌 질문은 되돌리기가 리허설 흔적으로 지운다
    assert got["id"] == sid and got["title"] == "시작 상태" and got["views"] == 3 and got["related"] == 1
    assert supplement.published(new, p) is None


def test_recording_does_not_take_down_a_supplement_that_reset_could_not_bring_back(course):
    p = course
    demo_reset.save("c1", [], apply=True)                                # 적어 둔 시작 상태에 v2의 보충 자료가 없다
    sid = supplement.save("v2", ["다른 주제"], "적어 두지 않은 자료", [{"text": "나", "sources": []}], p, embedder=fake_embed)
    with pytest.raises(SystemExit):
        demo_reset.take_down("c1", "v2")
    assert supplement.published(sid, p) is not None


def test_reset_brings_back_a_supplement_whose_files_went_missing(course, capsys):
    """줄은 그대로인데 PDF만 사라진 보충 자료(12/09: 다음 강의의 보충 자료 카드가 비어 나왔다)도 되돌릴 것으로 본다."""
    p = course
    sid = supplement.save("v1", ["종료 조건"], "시작 상태", [{"text": "가", "sources": []}], p, embedder=fake_embed)
    demo_reset.save("c1", [], apply=True)
    supplement.pdf_path("v1", sid).unlink()
    demo_reset.reset("c1", apply=False, warm=False)
    assert "파일이 없음" in capsys.readouterr().out
    demo_reset.reset("c1", apply=True, warm=False)
    assert supplement.pdf_path("v1", sid).exists() and supplement.items("v1", p)[0]["id"] == sid



def test_the_popup_reset_overwrites_one_backup_instead_of_adding_a_file_each_time(course):
    p = course
    demo_reset.save("c1", [], apply=True)
    for _ in range(3):                                                    # 부스에서 사람이 바뀔 때마다 누른다
        corpus.log_question("v1", 3.0, "방문객이 친 질문", "answered", 0.7, "2026-12-29", p)
        demo_reset.reset("c1", apply=True, warm=False, rolling=True)
    made = sorted(f.name for f in p.parent.glob("t.before-demo-reset-*"))
    assert made == ["t.before-demo-reset-latest.db"]
    assert _counts(p)["questions"] == 0


def test_take_down_all_starts_the_course_with_no_supplement_and_every_reset_follows(course, capsys):
    """현장 시연(12/28 하은 님): 학생 화면에 「보충」 표시가 하나도 없다가, 시연에서 올린 것만 생긴다. 되돌리면 다시 하나도 없다."""
    p = course
    for vid in ("v1", "v2"):
        supplement.save(vid, ["주제"], f"{vid} 시작 상태", [{"text": "가", "sources": []}], p, embedder=fake_embed)
    demo_reset.save("c1", [], apply=True)
    demo_reset.reset("c1", True, False, "all")
    assert supplement.for_course("c1", p) == [] and demo_reset.staged("c1") == "all"
    supplement.save("v1", ["주제"], "시연에서 올린 것", [{"text": "나", "sources": []}], p, embedder=fake_embed)
    assert [s["title"] for s in supplement.for_course("c1", p)] == ["시연에서 올린 것"]
    demo_reset.reset("c1", True, False)                                  # 팝업의 「처음 상태로」: 적어 둔 선택을 따른다
    assert supplement.for_course("c1", p) == []
    demo_reset.reset("c1", True, False, "none")                          # 선택을 없애면 적어 둔 보충 자료가 모두 돌아온다
    assert sorted(s["title"] for s in supplement.for_course("c1", p)) == ["v1 시작 상태", "v2 시작 상태"]
