"""환경 설정. 키는 .env에서만 읽는다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)


def _load_env() -> None:
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


_load_env()

API_KEY = os.environ.get("GATEWAY_API_KEY", "")
BASE_URL = os.environ.get("GATEWAY_BASE_URL", "https://factchat-cloud.mindlogic.ai/v1/gateway").rstrip("/")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "gpt-6-luna")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "text-embedding-3-small")
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "snowmate.db")))
TRUST_PROXY = os.environ.get("TRUST_PROXY") == "1"      # 프록시 뒤에서 돌 때만 켠다: 사용 한도(rate limit)가 X-Forwarded-For의 첫 주소를 쓴다
OPEN_INSTRUCTOR = os.environ.get("OPEN_INSTRUCTOR") == "1"     # 내 PC 시연용: 접근 코드 없이 교수자 화면을 연다. 배포 서버에서는 켜지 않는다
INSTRUCTOR_KEY = os.environ.get("INSTRUCTOR_KEY", "")     # 교수자 화면(집계·전달된 질문·리포트)에 들어가는 접근 코드. 비어 있으면 개발 모드가 아닌 한 모두 막는다
PORT = int(os.environ.get("PORT", "8790"))
DEV = os.environ.get("SNOWMATE_DEV") == "1"      # 개발 중에만 켠다 (확장 자동 새로고침). 제출용에서는 끈다

STT_MAX_MINUTES = float(os.environ.get("STT_MAX_MINUTES", "150"))     # 한 번에 받아쓰는 영상 길이 상한. 받아쓰기는 분당 6크레딧이라 150분이면 900크레딧 (facts F50)

NEAR_WINDOW_SEC = float(os.environ.get("NEAR_WINDOW_SEC", "300"))   # 질문 시점 앞뒤로 먼저 찾는 범위
K_SLIDE = int(os.environ.get("K_SLIDE", "5"))     # 질문마다 근거로 넣는 강의자료 쪽 수 (eval/answer_eval.py로 비교)
MIN_SIMILARITY = float(os.environ.get("MIN_SIMILARITY", "0.25"))    # 이보다 낮으면 근거 부족으로 본다 (측정 후 조정)
