"""SNOWCHAT API Gateway 호출 (OpenAI 호환). 임베딩과 채팅만 쓴다."""
import json
import time

import httpx
import numpy as np

from . import config


class GatewayError(RuntimeError):
    pass


# 연결을 재사용한다: 요청마다 새로 연결(TLS)하면 질문 하나에 임베딩·답변·마스킹으로 세 번씩 협상이 든다.
_client = httpx.Client(timeout=90.0, limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=60))

RETRY_STATUS = (429, 502, 503)     # 분당 한도(429)나 일시 오류는 잠깐 기다렸다가 다시 한다
RETRIES = 3


def _post(path: str, payload: dict, timeout: float = 90.0) -> dict:
    if not config.API_KEY:
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    for attempt in range(RETRIES + 1):
        try:
            r = _client.post(
                f"{config.BASE_URL}{path}",
                json=payload,
                headers={"Authorization": f"Bearer {config.API_KEY}"},
                timeout=timeout,
            )
        except httpx.HTTPError as e:
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
        if r.status_code in RETRY_STATUS and attempt < RETRIES:
            time.sleep(min(float(r.headers.get("retry-after", 0) or 0) or 2 * (attempt + 1), 20))
            continue
        if r.status_code >= 400:
            raise GatewayError(f"게이트웨이 오류 {r.status_code}: {r.text[:200]}")
        return r.json()
    raise GatewayError("게이트웨이가 계속 바빠요")


def embed(texts: list[str]) -> np.ndarray:
    """문장 목록 → (n, 차원) 벡터. 길이 1로 정규화해 두어 내적이 곧 코사인 유사도가 된다."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    data = _post("/embeddings/", {"model": config.EMBED_MODEL, "input": texts})["data"]
    vecs = np.array([d["embedding"] for d in sorted(data, key=lambda d: d["index"])], dtype=np.float32)
    return vecs / np.linalg.norm(vecs, axis=1, keepdims=True).clip(min=1e-9)


def chat(messages: list[dict], max_tokens: int = 700) -> str:
    payload = {"model": config.CHAT_MODEL, "messages": messages, "max_tokens": max_tokens, "temperature": 0.1}
    if config.CHAT_MODEL.startswith("gpt-6"):
        payload["reasoning_effort"] = "none"       # 끄지 않으면 보이지 않는 추론 토큰이 출력으로 과금된다
    data = _post("/chat/completions/", payload)
    return (data["choices"][0]["message"]["content"] or "").strip()


def chat_stream(messages: list[dict], max_tokens: int = 700):
    """채팅 답을 글자 조각 단위로 내보낸다 (SSE). 첫 조각이 일반 호출 전체보다 먼저 온다."""
    if not config.API_KEY:
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    payload = {"model": config.CHAT_MODEL, "messages": messages, "max_tokens": max_tokens, "temperature": 0.1, "stream": True}
    if config.CHAT_MODEL.startswith("gpt-6"):
        payload["reasoning_effort"] = "none"
    for attempt in range(RETRIES + 1):
        try:
            with _client.stream("POST", f"{config.BASE_URL}/chat/completions/", json=payload,
                              headers={"Authorization": f"Bearer {config.API_KEY}"}, timeout=90.0) as r:
                if r.status_code in RETRY_STATUS and attempt < RETRIES:       # 첫 글자를 받기 전이므로 다시 시도해도 된다
                    r.read()
                    time.sleep(2 * (attempt + 1))
                    continue
                if r.status_code >= 400:
                    r.read()
                    raise GatewayError(f"게이트웨이 오류 {r.status_code}: {r.text[:200]}")
                for line in r.iter_lines():
                    if not line.startswith("data:") or "[DONE]" in line:
                        continue
                    try:
                        choices = json.loads(line[5:]).get("choices") or []
                    except ValueError:
                        continue
                    piece = choices[0]["delta"].get("content") if choices else None
                    if piece:
                        yield piece
                return
        except httpx.HTTPError as e:
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e


def guard(texts: list[str]) -> list[str]:
    """개인정보를 가린 글을 돌려준다. 응답의 entities에는 탐지된 원문이 들어 있으므로 버리고 masked_text만 쓴다."""
    data = _post("/guard/", {"input": texts, "mode": "mask"})
    results = sorted(data["results"], key=lambda r: r["index"])
    return [r["masked_text"] for r in results]
