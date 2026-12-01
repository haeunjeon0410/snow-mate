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
