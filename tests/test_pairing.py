"""영상↔강의자료 짝 맞추기 규칙(extension/pairing.js)을 시험한다. node가 없으면 건너뛴다."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없어요")
def test_pairing_rules():
    r = subprocess.run(["node", str(ROOT / "tests" / "pairing_check.js")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
