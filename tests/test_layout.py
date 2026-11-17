"""영상 위 요소의 자리 계산(extension/layout.js)을 여러 화면 크기에서 시험한다. node가 없으면 건너뛴다."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없어요")
def test_layout_fits_many_screen_sizes():
    r = subprocess.run(["node", str(ROOT / "tests" / "layout_check.js")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
