"""SNOWCHAT API Gateway 호출 (OpenAI 호환). 임베딩과 채팅만 쓴다."""
import httpx
import numpy as np

from . import config


class GatewayError(RuntimeError):
    pass


def _post(path: str, payload: dict, timeout: float = 90.0) -> dict:
    if not config.API_KEY:
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    try:
        r = httpx.post(
            f"{config.BASE_URL}{path}",
            json=payload,
            headers={"Authorization": f"Bearer {config.API_KEY}"},
            timeout=timeout,
        )
    except httpx.HTTPError as e:
        raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
    if r.status_code >= 400:
        raise GatewayError(f"게이트웨이 오류 {r.status_code}: {r.text[:200]}")
    return r.json()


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


def guard(texts: list[str]) -> list[str]:
    """개인정보를 가린 글을 돌려준다. 응답의 entities에는 탐지된 원문이 들어 있으므로 버리고 masked_text만 쓴다."""
    data = _post("/guard/", {"input": texts, "mode": "mask"})
    results = sorted(data["results"], key=lambda r: r["index"])
    return [r["masked_text"] for r in results]
