"""그림만 있는 강의자료 쪽을 이미지로 읽어 글로 바꾼다 (검색할 수 있게).
같은 쪽 이미지는 디스크에 캐시해 다시 읽을 때 크레딧을 쓰지 않는다 (../our-snowboard/server/llm.py의 방식, ADR-0005)."""
import base64
import hashlib

from . import config, gateway

PROMPT = ("이 강의 슬라이드 한 장에 보이는 글자와 그림의 핵심을 한국어로 간단히 적어 주세요. "
          "라벨, 화살표 관계, 표의 내용을 포함하고 해설이나 추측은 하지 마세요.")
CACHE_DIR = config.DATA_DIR / "cache" / "vision"


def describe_page(png: bytes) -> str:
    key = hashlib.sha256(PROMPT.encode() + png).hexdigest()[:40]
    cache = CACHE_DIR / f"{key}.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    b64 = base64.b64encode(png).decode()
    text = gateway.chat([{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
    ]}], max_tokens=500, model=config.VISION_MODEL)
    if text:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8")
    return text
