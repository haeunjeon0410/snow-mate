import os
import time

from fastapi.testclient import TestClient

from server import config, dev
from server.main import app


def test_version_changes_when_any_file_changes(tmp_path):
    (tmp_path / "a.js").write_text("one")
    v1 = dev.extension_version(tmp_path)
    assert dev.extension_version(tmp_path) == v1                   # 그대로면 같은 값
    time.sleep(0.01)
    (tmp_path / "a.js").write_text("two!")
    assert dev.extension_version(tmp_path) != v1                   # 내용이 바뀌면 다른 값
    v2 = dev.extension_version(tmp_path)
    (tmp_path / "b.css").write_text("x")
    assert dev.extension_version(tmp_path) != v2                   # 파일이 늘어도 다른 값


def test_endpoint_is_off_unless_dev_mode(monkeypatch):
    monkeypatch.setattr(config, "DEV", False)
    assert TestClient(app).get("/dev/extension-version").json() == {"dev": False}
    monkeypatch.setattr(config, "DEV", True)
    body = TestClient(app).get("/dev/extension-version").json()
    assert body["dev"] is True and len(body["v"]) == 12
