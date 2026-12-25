"""툴바 팝업의 「처음 상태로」가 부르는 POST /demo/reset: 현장 시연을 명령 없이 시작 상태로 되돌린다 (plan.md 12/25)."""
from fastapi.testclient import TestClient

from server import config, corpus, insights, main, report, semester
from tools import demo_reset


def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "")
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", True)
    return TestClient(main.app)


def test_reset_runs_the_tool_and_forgets_what_the_server_remembered(monkeypatch, tmp_path):
    c = client(monkeypatch, tmp_path)
    corpus.set_show_demo(True)
    report._store["k"] = {"a": 1}; insights._result_cache["k"] = {"a": 1}; semester._course_warmed["88240"] = 1.0
    seen = []
    monkeypatch.setattr(demo_reset, "reset_all", lambda: seen.append(dict(semester._course_warmed)) or {"courses": 1})
    r = c.post("/demo/reset", json={})
    assert r.status_code == 200 and r.json() == {"courses": 1}
    assert seen == [{}]                                   # 되돌리기 전에 비운다: 방금 채운 강좌라도 다시 채우기를 건너뛰지 않는다
    assert "k" not in report._store and "k" not in insights._result_cache


def test_reset_is_refused_when_demo_mode_is_off_or_the_request_is_remote(monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr(demo_reset, "reset_all", lambda: called.append(1) or {"courses": 1})
    c = client(monkeypatch, tmp_path)
    corpus.set_show_demo(False)
    assert c.post("/demo/reset", json={}).status_code == 403
    corpus.set_show_demo(True)
    monkeypatch.setattr(config, "REMOTE_KEY", "tunnel-code")
    assert c.post("/demo/reset", json={}, headers={"Host": "abc.trycloudflare.com", "X-Snowmate-Key": "tunnel-code"}).status_code == 403      # 터널로 들어온 교수자
    assert not called


def test_reset_all_touches_nothing_on_another_database(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "other.db")
    monkeypatch.setattr(demo_reset, "reset", lambda *a, **k: (_ for _ in ()).throw(AssertionError("다른 DB를 되돌리면 안 된다")))
    assert demo_reset.reset_all() == {"courses": 0}


def test_take_down_choice_is_remembered_next_to_the_saved_state(monkeypatch, tmp_path):
    monkeypatch.setattr(demo_reset, "BASE", tmp_path / "base")
    assert demo_reset.staged("c1") is None
    (tmp_path / "base" / "c1").mkdir(parents=True)
    (tmp_path / "base" / "c1" / "take_down.txt").write_text("v1", encoding="utf-8")
    assert demo_reset.staged("c1") == "v1"
    (tmp_path / "base" / "c1" / "take_down.txt").write_text("", encoding="utf-8")
    assert demo_reset.staged("c1") is None
