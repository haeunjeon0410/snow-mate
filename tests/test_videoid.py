"""강좌 페이지 영상 번호 읽기(extension/videoid.js)를 시험한다. node가 없으면 건너뛴다."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없어요")
def test_video_id_reader():
    r = subprocess.run(["node", str(ROOT / "tests" / "videoid_check.js")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
