"""터널용 임시 교수자 코드는 data/에 한 번 만들어 두고 계속 쓴다 (서버를 다시 켜도 같다)."""
from server import config


def test_remote_key_is_created_once_and_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    first = config._remote_key()
    assert len(first) >= 6 and (tmp_path / "data" / ".remote_key").read_text(encoding="utf-8") == first
    assert config._remote_key() == first                                  # 다시 켜도 같은 코드
    (tmp_path / "data" / ".remote_key").write_text("", encoding="utf-8")
    assert config._remote_key() != ""                                     # 빈 파일이면 새로 만든다
