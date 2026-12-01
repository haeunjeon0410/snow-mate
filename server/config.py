"""환경 설정. 키는 .env에서만 읽는다."""
import os
import secrets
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
DEV_API_KEY = os.environ.get("DEV_GATEWAY_API_KEY", "")      # 개발용 키: eval/·tools/ 스크립트(측정, 교차 검증, 영상 받아쓰기 도구)만 쓴다. 서비스(서버)와 사용량을 따로 보려는 것 (/usage/는 키별로 집계된다)
BASE_URL = os.environ.get("GATEWAY_BASE_URL", "https://factchat-cloud.mindlogic.ai/v1/gateway").rstrip("/")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "gpt-6-luna")      # 학생 질문 답변. gpt-5.4-mini는 품질이 같고 첫 글자가 0.4초 빨랐지만 호출당 크레딧이 약 12배라 되돌렸다(ADR-0028)
VISION_MODEL = os.environ.get("VISION_MODEL", "gpt-6-luna")      # 그림만 있는 강의자료 쪽을 읽는 이미지 모델 (ADR-0005). 답변 모델과 따로 정한다
EMBED_MODEL = os.environ.get("EMBED_MODEL", "gemini-embedding-2")      # 근거 검색(영상 대본과 강의자료). 한국어 질문이 영어 강의자료 쪽을 찾는 데 text-embedding-3-small보다 훨씬 낫다(ADR-0012, F69)
CLUSTER_EMBED_MODEL = os.environ.get("CLUSTER_EMBED_MODEL", "text-embedding-3-small")      # 교수자 화면의 질문 묶음. 묶음 기준(MICRO_SIM)이 이 모델의 점수에 맞춰져 있다
# 모델마다 점수 눈금이 달라서 기준값도 모델에 맞춘다 (근거 부족 / 다른 주차 안내 / Q&A에 강의자료 쪽 안내). 값은 알고리즘 질문 103개와 뇌질환 33개로 정했다(소표본, F69)
_THRESH = {"gemini-embedding-2": (0.45, 0.67, 0.66), "text-embedding-3-small": (0.25, 0.45, 0.35)}
_T = _THRESH.get(EMBED_MODEL, _THRESH["gemini-embedding-2"])
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "snowmate.db")))
TRUST_PROXY = os.environ.get("TRUST_PROXY") == "1"      # 프록시 뒤에서 돌 때만 켠다: 사용 한도(rate limit)가 X-Forwarded-For의 첫 주소를 쓴다
OPEN_INSTRUCTOR = os.environ.get("OPEN_INSTRUCTOR") == "1"     # 내 PC 시연용: 접근 코드 없이 교수자 화면을 연다. 배포 서버에서는 켜지 않는다
_DEMO = os.environ.get("DEMO_SEED")
SHOW_DEMO_DEFAULT = _DEMO == "1" if _DEMO in ("0", "1") else OPEN_INSTRUCTOR      # 가상 데이터 스위치의 처음 값: 가상 질문을 만드는 모드(demo_seed.enabled와 같은 기준)면 켠다. 운영 설정에서는 꺼져 실제 교수자가 가상 숫자를 보지 않는다
def _remote_key() -> str:
    """터널 같은 원격 접속으로 교수자 화면을 열 때의 코드: INSTRUCTOR_KEY를 정해 두지 않았을 때 쓴다. data/에 한 번 만들어 두고 계속 쓴다(서버를 다시 켜도 같아서 팀원이 다시 입력하지 않는다)."""
    f = ROOT / "data" / ".remote_key"
    try:
        if f.exists() and f.read_text(encoding="utf-8").strip():
            return f.read_text(encoding="utf-8").strip()
        f.parent.mkdir(exist_ok=True)
        k = secrets.token_urlsafe(6)
        f.write_text(k, encoding="utf-8")
        return k
    except OSError:
        return secrets.token_urlsafe(6)


REMOTE_KEY = _remote_key()
INSTRUCTOR_KEY = os.environ.get("INSTRUCTOR_KEY", "")     # 교수자 화면(집계·전달된 질문·리포트)에 들어가는 접근 코드. 비어 있으면 개발 모드가 아닌 한 모두 막는다
DEV = os.environ.get("SNOWMATE_DEV") == "1"      # 개발 중에만 켠다 (확장 자동 새로고침). 제출용에서는 끈다

STT_MAX_MINUTES = float(os.environ.get("STT_MAX_MINUTES", "150"))     # 한 번에 받아쓰는 영상 길이 상한. 받아쓰기는 분당 6크레딧이라 150분이면 900크레딧 (facts F50)

STT_PAUSE_KEEP_SEC = float(os.environ.get("STT_PAUSE_KEEP_SEC", "1.0"))     # 받아쓰기에 보낼 때 이보다 긴 쉼은 이만큼만 남긴다(말 양쪽에 절반씩). 받아쓰기는 오디오 길이로 과금되고 실제 강의 4개의 긴 쉼이 길이의 8~17%였다(F138). 0이면 줄이지 않는다
NEAR_WINDOW_SEC = float(os.environ.get("NEAR_WINDOW_SEC", "300"))   # 질문 시점 앞뒤로 먼저 찾는 범위
K_NEAR = int(os.environ.get("K_NEAR", "3"))       # 질문 시점 앞뒤에서 고르는 교수님 설명 수 (시점 구간 하나는 따로 늘 넣는다)
K_GLOBAL = int(os.environ.get("K_GLOBAL", "2"))   # 영상 전체에서 보충하는 교수님 설명 수. 근처 2 + 보충 1 + 쪽 3으로 줄이면 답 오류가 늘었다(ADR-0038 재측정)
NEAR_MARGIN = float(os.environ.get("NEAR_MARGIN", "0.05"))   # 근처 조각이 영상 전체의 가장 닮은 조각보다 이만큼 넘게 덜 닮았으면 그 자리를 영상 전체에 준다 (eval/time_anchor_eval.py, F143). 음수면 끈다
K_SLIDE = int(os.environ.get("K_SLIDE", "5"))     # 질문마다 근거로 넣는 강의자료 쪽 수 (eval/answer_eval.py로 비교)
INSIGHT_MODEL = os.environ.get("INSIGHT_MODEL", "gpt-6-luna")      # 교수자 화면(묶음 이름, 리포트, 보충자료)의 글을 쓰는 모델. 11/28 하은 님 결정으로 답변 모델과 같은 gpt-6-luna로(그 전에는 속도 때문에 gemini-3.1-flash-lite, F68): 그 모델은 게이트웨이에서 legacy이고 단가가 2.5~3배였다. 묶음 지시는 luna에 맞춰 다시 쟀다(F130, ADR-0052 덧붙임)
REVIEW_MODELS = [m for m in os.environ.get("REVIEW_MODELS", "gemini-3.1-flash-lite,grok-4-1-fast").split(",") if m]      # 답이 근거에 충실한지 판정하는 모델: 답을 만든 GPT 계열과 다른 계열 둘 (ADR-0009, 0016)
# 게이트웨이가 「그 모델이 없다」고 하면 대신 부를 모델 (gateway.chat). 게이트웨이 모델 목록에서 gemini-3.1-flash-lite와 gpt-5.4-mini가 legacy(deprecated_at 2026-08-18)이고
# replacement가 각각 이 값이다(11/28 /models/ 확인, 종료일은 비어 있다, F128). 꺼지면 첫 판정·보충 자료 판정·용어 보정이 통째로 실패하므로 대비해 둔다(교수자 화면의 글은 같은 날 gpt-6-luna로 옮겼다)
MODEL_FALLBACK = dict(p.split("=", 1) for p in os.environ.get("MODEL_FALLBACK", "gemini-3.1-flash-lite=gemini-3.5-flash-lite,gpt-5.4-mini=gpt-6-luna").split(",") if "=" in p)
KIND_WAIT_SEC = float(os.environ.get("KIND_WAIT_SEC", "6"))      # 학생이 답을 기다리는 동안 질문 갈래 판정을 기다리는 상한(초). 평소 판정은 약 1.1초(F102), 느린 날 13초를 봤다. 넘으면 영상 질문은 강의 밖 보충 설명으로 간다(애매하면 내용, route.py 머리). 판정이 멈추면 질문창이 45초 뒤 실패로 끝나던 것(F134)
VECTOR_CACHE_MB = int(os.environ.get("VECTOR_CACHE_MB", "512"))      # 영상·강좌의 벡터를 메모리에 두는 한도. 넘으면 오래 안 쓴 것부터 버린다 (영상 300개가 쌓이면 약 270MB, F79)
TERMS_MODEL = os.environ.get("TERMS_MODEL", "gpt-5.4-mini")      # 받아쓴 글의 전문 용어를 강의자료 용어로 고치는 모델 (T30d)
MIN_SIMILARITY = float(os.environ.get("MIN_SIMILARITY", _T[0]))    # 이보다 낮으면 근거 부족으로 본다 (측정 후 조정)
ELSEWHERE_MARGIN = float(os.environ.get("ELSEWHERE_MARGIN", 0.05))      # 이 강의의 근거도 강할 때(ELSEWHERE_MIN_SIMILARITY 이상), 다른 주차의 근거가 이만큼 더 닮지 않았으면 이 강의의 근거를 먼저 다시 읽는다 (facts F159, ADR-0062)
ELSEWHERE_MIN_SIMILARITY = float(os.environ.get("ELSEWHERE_MIN_SIMILARITY", _T[1]))    # 다른 주차 자료에 "나온다"고 안내하는 기준. 답변 기준(0.25)보다 높게 둔다: 인접한 주제(병합 정렬 자료 ↔ 퀵 정렬 질문, 0.34)를 같은 내용으로 보지 않으려고. 측정 표본이 작다(facts F59)
SUPPLEMENT_MIN_SIMILARITY = float(os.environ.get("SUPPLEMENT_MIN_SIMILARITY", 0.60 if EMBED_MODEL == "gemini-embedding-2" else _T[0]))      # 올린 보충 자료를 답의 근거로 더하는 기준 (ADR-0047). 관련 질문 0.586~0.811, 다른 주제 질문은 대부분 0.60 아래(F109, eval/supplement_match.py, 표본 작음). 같은 강의의 다루지 않은 내용은 겹쳐서, 관련 질문 표시는 답이 실제로 인용했을 때만 한다
SLIDE_MIN_SIMILARITY = float(os.environ.get("SLIDE_MIN_SIMILARITY", _T[2]))      # Q&A 글에 "강의자료 N쪽"이라고 쓰는 기준 (질문과 그만큼 닮은 쪽이 있을 때만)
# 임베딩 점수에 맞춘 기준값 (모델을 바꾸면 다시 재야 한다. 잰 모델만 적는다)
FOLLOW_SIM = float(os.environ.get("FOLLOW_SIM", "0.84"))      # 직접 친 글을 앞 질문의 이어 질문으로 보는 유사도(답변용 임베딩, gemini-embedding-2). 171쌍에서 재현율 0.526 → 0.702, 잘못 붙임은 늘지 않음(F118)
SAME_QUESTION_SIM = float(os.environ.get("SAME_QUESTION_SIM", "0.92"))      # 「틀렸어요」가 눌린 질문과 같은 질문으로 보는 유사도(답변용 임베딩). 같은 뜻 10쌍 0.72~0.95, 다른 것을 묻는 10쌍 0.61~0.89라 다른 질문을 막지 않는 쪽으로 높게(eval/question_match.py)
MICRO_SIM = float(os.environ.get("MICRO_SIM", "0.6"))      # 교수자 화면 질문 묶음의 1차 기준(CLUSTER_EMBED_MODEL, text-embedding-3-small). 0.4는 한 단원 강의에서 1차부터 질문 70~88%가 한 묶음(eval/insights_eval.py, eval/topic_shape.py)
