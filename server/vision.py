"""그림만 있는 강의자료 쪽을 이미지로 읽어 글로 바꾼다 (검색할 수 있게).
같은 쪽 이미지는 디스크에 캐시해 다시 읽을 때 크레딧을 쓰지 않는다 (../our-snowboard/server/llm.py의 방식, ADR-0005)."""
import base64
import hashlib

from . import config, gateway

PROMPT = ("이 강의 슬라이드 한 장에 보이는 글자와 그림의 핵심을 한국어로 간단히 적어 주세요. "
          "라벨, 화살표 관계, 표의 내용을 포함하고 해설이나 추측은 하지 마세요.")
CACHE_DIR = config.DATA_DIR / "cache" / "vision"


def describe_page(png: bytes, prompt: str = PROMPT, max_tokens: int = 500) -> str:
    """prompt·max_tokens: 강의 슬라이드가 아닌 그림(강의계획서 쪽, coursedocs.py)은 지시와 길이가 다르다. 그림은 PNG나 JPEG."""
    key = hashlib.sha256(prompt.encode() + png).hexdigest()[:40]
    cache = CACHE_DIR / f"{key}.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    b64 = base64.b64encode(png).decode()
    mime = "image/jpeg" if png[:2] == b"\xff\xd8" else "image/png"
    text = gateway.chat([{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
    ]}], max_tokens=max_tokens, model=config.VISION_MODEL)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)              # 빈 결과도 기억한다: 읽을 글이 없는 그림 쪽을 올릴 때마다 모델(이미지)을 다시 부르던 것 (스캔본 PDF를 학생마다 올린다)
    cache.write_text(text or "", encoding="utf-8")
    return text
