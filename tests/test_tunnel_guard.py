"""터널을 거친 접속은 시연 모드(OPEN_INSTRUCTOR=1)여도 교수자 코드를 묻는다: 터널은 이 PC의 127.0.0.1로 연결해 주므로 주소로는 구별되지 않아 Host와 전달 표시로 가린다."""
from fastapi.testclient import TestClient

from server import config
from server.main import app


def _client(monkeypatch, key="", open_mode=True):
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", key)
    monkeypatch.setattr(config, "OPEN_INSTRUCTOR", open_mode)
    monkeypatch.setattr(config, "DEV", False)
    monkeypatch.setattr(config, "REMOTE_KEY", "tmpcode")
    return TestClient(app)


def test_local_demo_mode_stays_open(monkeypatch):
    c = _client(monkeypatch)
    for host in ("127.0.0.1:8790", "localhost:8790", "[::1]:8790"):
        assert c.get("/videos", headers={"Host": host}).status_code == 200, host


def test_tunnel_requests_need_the_code_even_in_demo_mode(monkeypatch):
    c = _client(monkeypatch)
    assert c.get("/videos", headers={"Host": "abc123.app.lhr.life"}).status_code == 401                         # 주소 이름이 이 PC의 것이 아니다
    assert c.get("/videos", headers={"Host": "127.0.0.1:8790", "X-Forwarded-For": "1.2.3.4"}).status_code == 401  # 주소를 숨겨도 전달 표시가 붙어 있다
    assert c.get("/videos", headers={"Host": "127.0.0.1:8790", "CF-Connecting-IP": "1.2.3.4"}).status_code == 401
    assert c.get("/videos", headers={"Host": "abc.lhr.life", "X-Snowmate-Key": "wrong"}).status_code == 401
    assert c.get("/videos", headers={"Host": "abc.lhr.life", "X-Snowmate-Key": "tmpcode"}).status_code == 200      # 서버가 켤 때 만든 임시 코드
    assert c.post("/reviews/1", json={"verdict": "ok"}, headers={"Host": "abc.lhr.life"}).status_code == 401
    assert c.post("/report", json={"video_id": "x"}, headers={"Host": "abc.lhr.life"}).status_code == 401           # 크레딧이 드는 교수자 호출도 막힌다
    assert c.put("/lecture/abc/upload?offset=0", content=b"x", headers={"Host": "abc.lhr.life"}).status_code == 401


def test_a_configured_key_is_used_for_tunnels_and_students_stay_open(monkeypatch):
    c = _client(monkeypatch, key="realkey")
    assert c.get("/videos", headers={"Host": "abc.lhr.life", "X-Snowmate-Key": "realkey"}).status_code == 200
    assert c.get("/videos", headers={"Host": "abc.lhr.life", "X-Snowmate-Key": "tmpcode"}).status_code == 401     # 정해 둔 코드가 있으면 임시 코드는 쓰이지 않는다
    assert c.get("/health", headers={"Host": "abc.lhr.life"}).status_code == 200                                # 학생 쪽 주소는 터널에서도 열려 있다
