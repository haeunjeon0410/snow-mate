"""SNOWCHAT API Gateway 호출 (OpenAI 호환). 임베딩, 채팅, 음성 받아쓰기(STT)."""
import json
import os
import sys
import time

import httpx
import numpy as np

from . import config

STT_MODEL = "stt-async-v5"     # 공식 문서(audio-stt)의 유일한 STT 모델. 비동기: 시작 → 조회 (facts F50)


class GatewayError(RuntimeError):
    pass


_warned = False


def _key() -> str:
    """호출에 쓸 키. 평가·도구 스크립트(SNOWMATE_PURPOSE=dev)는 개발용 키(DEV_GATEWAY_API_KEY)를, 서버는 서비스 키를 쓴다.
    개발용 키가 없으면 서비스 키로 호출하되(동작은 하도록) 한 번 알린다: 이때는 서비스와 개발 사용량이 섞인다."""
    global _warned
    if os.environ.get("SNOWMATE_PURPOSE") == "dev":
        if config.DEV_API_KEY:
            return config.DEV_API_KEY
        if not _warned:
            _warned = True
            print("[주의] DEV_GATEWAY_API_KEY가 없어 서비스 키로 호출합니다. 서비스와 개발 사용량이 섞입니다.", file=sys.stderr)
    return config.API_KEY


# 연결을 재사용한다: 요청마다 새로 연결(TLS)하면 질문 하나에 임베딩·답변·마스킹으로 세 번씩 협상이 든다.
_client = httpx.Client(timeout=90.0, limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=60))

RETRY_STATUS = (429, 502, 503)     # 분당 한도(429)나 일시 오류는 잠깐 기다렸다가 다시 한다
RETRIES = 3


def _post(path: str, payload: dict, timeout: float = 90.0) -> dict:
    if not _key():
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    for attempt in range(RETRIES + 1):
        try:
            r = _client.post(
                f"{config.BASE_URL}{path}",
                json=payload,
                headers={"Authorization": f"Bearer {_key()}"},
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


def embed(texts: list[str], model: str | None = None) -> np.ndarray:
    """문장 목록 → (n, 차원) 벡터. 길이 1로 정규화해 두어 내적이 곧 코사인 유사도가 된다. model: 이 호출만 다른 모델로(없으면 설정의 EMBED_MODEL)."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    data = _post("/embeddings/", {"model": model or config.EMBED_MODEL, "input": texts})["data"]
    vecs = np.array([d["embedding"] for d in sorted(data, key=lambda d: d["index"])], dtype=np.float32)
    return vecs / np.linalg.norm(vecs, axis=1, keepdims=True).clip(min=1e-9)


def chat(messages: list[dict], max_tokens: int = 700, model: str | None = None) -> str:
    """model: 이 호출만 다른 모델로 (교차 검증 평가용). 없으면 설정의 CHAT_MODEL."""
    model = model or config.CHAT_MODEL
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": 0.1}
    if model.startswith("gpt-6"):
        payload["reasoning_effort"] = "none"       # 끄지 않으면 보이지 않는 추론 토큰이 출력으로 과금된다
    data = _post("/chat/completions/", payload)
    return (data["choices"][0]["message"]["content"] or "").strip()


def chat_stream(messages: list[dict], max_tokens: int = 700):
    """채팅 답을 글자 조각 단위로 내보낸다 (SSE). 첫 조각이 일반 호출 전체보다 먼저 온다."""
    if not _key():
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    payload = {"model": config.CHAT_MODEL, "messages": messages, "max_tokens": max_tokens, "temperature": 0.1, "stream": True}
    if config.CHAT_MODEL.startswith("gpt-6"):
        payload["reasoning_effort"] = "none"
    for attempt in range(RETRIES + 1):
        try:
            with _client.stream("POST", f"{config.BASE_URL}/chat/completions/", json=payload,
                              headers={"Authorization": f"Bearer {_key()}"}, timeout=90.0) as r:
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


def _stt_call(method: str, path: str, **kw) -> dict:
    """받아쓰기(STT) 호출 하나. 분당 한도(429)와 일시 오류는 잠깐 기다렸다 다시 한다. 응답 본문을 그대로 돌려준다."""
    if not _key():
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    for attempt in range(RETRIES + 1):
        try:
            r = _client.request(method, f"{config.BASE_URL}{path}", headers={"Authorization": f"Bearer {_key()}"}, timeout=120.0, **kw)
        except httpx.HTTPError as e:
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
        if r.status_code in RETRY_STATUS and attempt < RETRIES:
            time.sleep(min(float(r.headers.get("retry-after", 0) or 0) or 3 * (attempt + 1), 20))
            continue
        if r.status_code >= 400:
            raise GatewayError(f"게이트웨이 오류 {r.status_code}: {r.text[:200]}")
        return r.json()
    raise GatewayError("게이트웨이가 계속 바빠요")


def transcribe(data: bytes, filename: str = "chunk.mp3", *, diarize: bool = True, timeout: float = 900.0,
               first_poll: float = 4.0, poll_every: float = 3.0, sleep=time.sleep) -> dict:
    """오디오 바이트 → {"text", "segments", "duration", "credits"}. 비동기 작업을 시작하고 끝날 때까지 조회한다 (facts F50).
    segments는 [{speaker, text, start_ms, end_ms}]이고, 구간은 화자가 바뀔 때만 나뉜다(쉼으로는 나뉘지 않는다).
    크레딧은 시작할 때 오디오 길이로 한 번 차감된다(분당 6). 실패한 작업은 환불되지 않는다."""
    started = _stt_call("POST", "/audio/transcriptions/", files={"file": (filename, data, "audio/mpeg")},
                        data={"model": STT_MODEL, "language_hints": ["ko", "en"], "enable_speaker_diarization": "true" if diarize else "false"})
    op = started.get("operation_id")
    if not op:
        raise GatewayError("받아쓰기 작업 번호를 받지 못했어요")
    waited = 0.0
    sleep(first_poll); waited += first_poll
    while True:
        res = _stt_call("GET", f"/audio/transcriptions/{op}/")
        if res.get("status") == "completed":
            return {"text": (res.get("text") or "").strip(), "segments": res.get("segments") or [],
                    "duration": float(res.get("duration_seconds") or started.get("duration_seconds") or 0),
                    "credits": float(started.get("credits_charged") or 0)}
        if res.get("status") == "failed":
            raise GatewayError(f"받아쓰기에 실패했어요: {str(res.get('error') or '')[:120]}")
        if waited >= timeout:
            raise GatewayError("받아쓰기가 너무 오래 걸려요")
        sleep(poll_every); waited += poll_every


def guard(texts: list[str]) -> list[str]:
    """개인정보를 가린 글을 돌려준다. 응답의 entities에는 탐지된 원문이 들어 있으므로 버리고 masked_text만 쓴다."""
    data = _post("/guard/", {"input": texts, "mode": "mask"})
    results = sorted(data["results"], key=lambda r: r["index"])
    return [r["masked_text"] for r in results]
