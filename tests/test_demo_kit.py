"""시연 묶음(tools/make_extension_zip --demo)의 데이터 추리기 (12/29).
합격 기준: 그 강좌의 가상 데이터와 강좌 홈 질문만 남고, 실제로 친 질문·다른 강좌·올린 보충 자료는 빠지고, 가상 데이터 스위치가 켜진 채로 시작하며,
저장분은 점검이 읽은 것과 이 강좌 영상의 학습 저장분만 남는다."""
import sqlite3

from server import corpus
from tools import make_extension_zip as kit


def test_prune_keeps_only_the_courses_demo_data(tmp_path):
    db = tmp_path / "d.db"
    with corpus.connect(db) as con:
        con.executemany("INSERT INTO videos(id, title, course) VALUES (?, ?, ?)", [("fin1", "재무 1", "88240"), ("algo1", "알고 1", "87542")])
        con.executemany("INSERT INTO questions(video_id, t, text, outcome, day, synthetic) VALUES (?, 1, ?, 'answered', '2026-12-01', ?)",
                        [("fin1", "가상 질문", 1), ("fin1", "리허설에서 친 질문", 0), ("algo1", "다른 강좌", 1), ("course-88240", "기말 언제예요", 1)])
        con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES ('fin1', 'a', 'b', '{}', '2026-12-01')")
        con.executemany("INSERT INTO ai_cache(key, value) VALUES (?, '{}')", [("insights:1:fin1:q1", ), ("learn:summary:1:fin1:c1",), ("learn:summary:1:algo1:c1",), ("semester:2:other",), ("tidy:1:keep",)])
        con.execute("INSERT INTO meta(key, value) VALUES ('faq_basis:algo1', 'speech')")
    con = sqlite3.connect(db)
    ids = kit.demo_prune(con, "88240", {"insights:1:fin1:q1", "tidy:1:keep"})
    con.commit()
    assert ids == ["fin1"]
    assert sorted(r[0] for r in con.execute("SELECT text FROM questions")) == ["가상 질문", "기말 언제예요"]
    assert con.execute("SELECT COUNT(*) FROM supplements").fetchone()[0] == 0 and [r[0] for r in con.execute("SELECT id FROM videos")] == ["fin1"]
    assert sorted(r[0] for r in con.execute("SELECT key FROM ai_cache")) == ["insights:1:fin1:q1", "learn:summary:1:fin1:c1", "tidy:1:keep"]
    assert dict(con.execute("SELECT key, value FROM meta")) == {"show_demo": "1"}
    con.close()
