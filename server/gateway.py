"""SNOWCHAT API Gateway 호출 (OpenAI 호환). 임베딩, 채팅, 음성 받아쓰기(STT)."""
import json
import logging
import os
import re
import sys
import threading
import time

import httpx
import numpy as np

from . import config, trace

STT_MODEL = "stt-async-v5"     # 공식 문서(audio-stt)의 유일한 STT 모델. 비동기: 시작 → 조회 (facts F50)


class GatewayError(RuntimeError):
    status: int | None = None          # 게이트웨이가 준 HTTP 상태 (연결 실패 같은 것은 None)


_warned = False
_log = logging.getLogger("snowmate.gateway")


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

RETRY_STATUS = (429, 500, 502, 503)     # 분당 한도(429)나 일시 오류(11/18에 500 api_error가 간헐적으로 있었다, F75)는 잠깐 기다렸다가 다시 한다
RETRIES = 3
STREAM_SLOW_TAIL_SEC = 5.0             # 모델이 끝을 알린 뒤(또는 마지막 글자 뒤) 연결이 이만큼 넘게 안 닫히면 서버 기록에 남긴다
NET_RETRIES = 2                     # 시간 초과·연결 끊김은 두 번까지만 다시 한다 (11/24: 게이트웨이가 느려 임베딩 한 번이 90초를 넘겨, 받아쓰기를 다 마친 영상 처리가 통째로 실패했다)


def _net_wait(attempt: int) -> None:
    time.sleep(3 * (attempt + 1))


def _dev() -> bool:
    return os.environ.get("SNOWMATE_PURPOSE") == "dev"


# ---- 개발·평가 호출의 크레딧 아끼기 (ADR-0016 보강): 평가 스크립트는 같은 호출을 되풀이하므로 결과를 디스크에 저장해 두고, 남은 크레딧이 기준 아래면 시작하지 않는다.
# 서버(서비스 키)는 영향이 없다. 새 결과가 꼭 필요하면 SNOWMATE_NO_CACHE=1.
_CACHEABLE = ("/chat/completions/", "/embeddings/")
_cache_con = None
_cache_lock = threading.Lock()           # 평가 스크립트는 여러 스레드로 부르므로 캐시 DB 접근을 한 번에 하나씩
_budget_checked = False


def _cache():
    global _cache_con
    if _cache_con is None:
        import sqlite3
        path = config.DATA_DIR / "cache" / "dev_llm.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        _cache_con = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        _cache_con.execute("CREATE TABLE IF NOT EXISTS c(k TEXT PRIMARY KEY, v TEXT)")
    return _cache_con


def _cache_key(path: str, payload: dict) -> str:
    import hashlib
    return hashlib.sha256((path + json.dumps(payload, sort_keys=True, ensure_ascii=False)).encode("utf-8")).hexdigest()


def _require_reserve() -> None:
    """개발 호출을 시작할 때 한 번: 실제로 호출하는 키의 계정에 남은 크레딧이 보호 기준(DEV_CREDIT_RESERVE) 아래면 멈춘다. 끝나면 이번 실행에서 쓴 양을 알린다.
    키마다 계정이 따로다(11/25 확인: 서비스 키와 개발용 키의 사용량이 다르다). 예전에는 서비스 키의 잔액을 읽어 개발용 키가 줄어드는 것을 못 봤다."""
    global _budget_checked
    if _budget_checked:
        return
    _budget_checked = True
    key = _key()
    try:
        r = _client.get(f"{config.BASE_URL}/credits/", headers={"Authorization": f"Bearer {key}"}, timeout=20).json()["total"]
    except Exception:
        return                                           # 잔액을 못 읽어도 호출을 막지는 않는다
    quota = float(os.environ.get("CREDIT_QUOTA", "20000")) if key == config.API_KEY else r["quota"]     # 서비스 키는 화면으로 확인한 한도(11/18)와 API의 quota 중 작은 쪽
    remaining = min(r["remaining"], quota - r["used"])
    reserve = float(os.environ.get("DEV_CREDIT_RESERVE", "2000"))        # 남음이 2,000 아래면 개발 호출을 멈춘다 (11/25 하은 님 결정, 개발도 서비스 키로 쓰는 동안)
    if remaining < reserve:
        raise GatewayError(f"남은 크레딧 {remaining:.0f}이 보호 기준 {reserve:.0f}보다 적어 개발 호출을 하지 않아요 (DEV_CREDIT_RESERVE로 바꿀 수 있어요)")
    start = r["used"]
    import atexit

    def report():
        try:
            now = _client.get(f"{config.BASE_URL}/credits/", headers={"Authorization": f"Bearer {key}"}, timeout=20).json()["total"]["used"]
            which = "개발용 키" if key != config.API_KEY else "서비스 키"
            print(f"[크레딧] 이번 실행에서 {which} 계정 사용량이 {now - start:.1f} 늘었어요 (남음 약 {quota - now:.0f})", file=sys.stderr)
        except Exception:
            pass
    atexit.register(report)


def _preview(path: str, payload: dict):
    """추적에 남길 입력 미리 보기. /guard에 보내는 글은 개인정보를 가리기 전이라 남기지 않는다. 질문이 섞일 수 있어 로컬 개인정보 규칙으로 가린다."""
    if path.startswith("/guard"):
        return f"[{len(payload.get('input') or [])}개 글, 내용은 남기지 않음]"
    from . import privacy                                                   # privacy가 gateway를 부르므로 여기서 불러온다
    if path.startswith("/chat"):
        msgs = payload.get("messages") or []
        last = next((m.get("content") for m in reversed(msgs) if m.get("role") == "user" and isinstance(m.get("content"), str)), "")
        return privacy.mask_local(last)
    if path.startswith("/embeddings"):
        items = payload.get("input") or []
        return f"[{len(items)}개] " + privacy.mask_local(str(items[0]) if items else "")
    return None


def _span_kind(path: str) -> str:
    return "EMBEDDING" if path.startswith("/embeddings") else "GUARDRAIL" if path.startswith("/guard") else "LLM"


def _post(path: str, payload: dict, timeout: float = 90.0) -> dict:
    """게이트웨이 호출 하나 (추적이 켜져 있으면 모델·걸린 시간·토큰을 남긴다, server/trace.py)."""
    with trace.call(f"gateway{path.rstrip('/')}", _span_kind(path), model=payload.get("model"), input=_preview(path, payload) if trace.on() else None) as span:
        out, hit = _post_cached(path, payload, timeout)
        if span is not None:
            trace.usage(span, out)
            trace.set(span, cache_hit=hit or None, output=(out.get("choices") or [{}])[0].get("message", {}).get("content") if path.startswith("/chat") else None)
        return out


def _post_cached(path: str, payload: dict, timeout: float = 90.0) -> tuple[dict, bool]:
    if not _key():
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    use_cache = _dev() and path in _CACHEABLE and not os.environ.get("SNOWMATE_NO_CACHE")
    if _dev() and not os.environ.get("SNOWMATE_NO_CACHE"):
        _require_reserve()
    if use_cache:
        key = _cache_key(path, payload)
        with _cache_lock:
            row = _cache().execute("SELECT v FROM c WHERE k=?", (key,)).fetchone()
        if row:
            return json.loads(row[0]), True
    out = _post_uncached(path, payload, timeout)
    if use_cache:
        with _cache_lock:
            _cache().execute("INSERT OR REPLACE INTO c(k, v) VALUES (?, ?)", (key, json.dumps(out, ensure_ascii=False)))
            _cache().commit()
    return out, False


def _post_uncached(path: str, payload: dict, timeout: float = 90.0) -> dict:
    retried_401, net_tries = False, 0
    for attempt in range(RETRIES + NET_RETRIES + 1):
        try:
            r = _client.post(
                f"{config.BASE_URL}{path}",
                json=payload,
                headers={"Authorization": f"Bearer {_key()}"},
                timeout=timeout,
            )
        except (httpx.TimeoutException, httpx.TransportError) as e:
            if net_tries < NET_RETRIES:
                _net_wait(net_tries); net_tries += 1
                continue
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
        except httpx.HTTPError as e:
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
        if r.status_code == 401 and not retried_401:           # 인증 오류가 한 번 지나가고 같은 키로 다시 되는 일이 있었다(F75): 한 번만 다시 해 본다. 진짜 잘못된 키면 곧 같은 오류로 끝난다
            retried_401 = True
            time.sleep(1)
            continue
        if r.status_code in RETRY_STATUS and attempt < RETRIES:
            time.sleep(min(float(r.headers.get("retry-after", 0) or 0) or 2 * (attempt + 1), 20))
            continue
        if r.status_code >= 400:
            err = GatewayError(f"게이트웨이 오류 {r.status_code}: {r.text[:200]}")
            err.status = r.status_code
            raise err
        return r.json()
    raise GatewayError("게이트웨이가 계속 바빠요")


def embed(texts: list[str], model: str | None = None) -> np.ndarray:
    """문장 목록 → (n, 차원) 벡터. 길이 1로 정규화해 두어 내적이 곧 코사인 유사도가 된다. model: 이 호출만 다른 모델로(없으면 설정의 EMBED_MODEL)."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    data = _post("/embeddings/", {"model": model or config.EMBED_MODEL, "input": texts}, timeout=150.0)["data"]          # 느린 날 묶음 하나가 1분을 넘는 일이 있었다 (F94)
    vecs = np.array([d["embedding"] for d in sorted(data, key=lambda d: d["index"])], dtype=np.float32)
    return vecs / np.linalg.norm(vecs, axis=1, keepdims=True).clip(min=1e-9)


EMBED_BATCH, EMBED_WORKERS = 32, 4         # 긴 목록은 32개씩 동시에: 게이트웨이가 느린 날 지연은 글 개수가 아니라 호출마다 붙었다(1개 15.6초, 8개 64.4초, 32개 66.1초). 64개 한 덩어리는 90초를 넘겨 실패했다 (F94)


def embed_many(texts: list[str], *, batch: int = EMBED_BATCH, workers: int = EMBED_WORKERS, embedder=None, progress=None) -> np.ndarray:
    """긴 글 목록의 임베딩: 작은 묶음으로 나눠 동시에 보내고 원래 순서로 합친다. progress(끝난 묶음 수, 전체 묶음 수)."""
    from concurrent.futures import ThreadPoolExecutor
    fn = embedder or embed
    groups = [texts[i:i + batch] for i in range(0, len(texts), batch)]
    done = [0]
    lock = threading.Lock()

    def one(g):
        v = fn(g)
        with lock:
            done[0] += 1
            if progress:
                progress(done[0], len(groups))
        return v
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        parts = list(pool.map(one, groups))
    return np.vstack(parts) if parts else np.zeros((0, 0), dtype=np.float32)


_retired: dict[str, str] = {}              # 이 서버가 켜진 동안 꺼진 것으로 확인된 모델 → 대신 쓰는 모델


def _model_gone(e: GatewayError) -> bool:
    """게이트웨이가 「그 모델이 없다」고 한 오류인가. 없는 모델 이름에는 404 「Model '…' not found」가 온다(11/28 확인, F128).
    꺼진 legacy 모델에 실제로 어떤 오류가 오는지는 보지 못해서, 모델을 가리키는 400·410도 같은 뜻으로 본다. 바쁨(429)·일시 오류(5xx)·인증(401)은 아니다."""
    msg = str(e)
    if e.status == 404 and re.search(r"model", msg, re.I):
        return True
    return e.status in (400, 410) and bool(re.search(r"model", msg, re.I)) and bool(re.search(r"not found|does not exist|deprecat|retired|shut ?down|no longer|unavailable|unsupported", msg, re.I))


def chat(messages: list[dict], max_tokens: int = 1400, model: str | None = None, info: dict | None = None) -> str:
    """model: 이 호출만 다른 모델로 (교차 검증 평가용). 없으면 설정의 CHAT_MODEL.
    info: 주면 답이 max_tokens에서 끊겼을 때 info["truncated"]=True로 알려 준다 (문장 중간에서 끊긴 답을 다듬는 데 쓴다)."""
    model = model or config.CHAT_MODEL
    model = _retired.get(model, model)

    def payload(m):
        p = {"model": m, "messages": messages, "max_tokens": max_tokens, "temperature": 0.1}
        if m.startswith("gpt-6"):
            p["reasoning_effort"] = "none"       # 끄지 않으면 보이지 않는 추론 토큰이 출력으로 과금된다
        return p
    try:
        data = _post("/chat/completions/", payload(model))
    except GatewayError as e:
        alt = config.MODEL_FALLBACK.get(model)
        if not alt or not _model_gone(e):
            raise
        _log.warning("모델 %s을 쓸 수 없어 %s로 대신 불러요 (%s)", model, alt, str(e)[:120])
        data = _post("/chat/completions/", payload(alt))
        _retired[model] = alt                       # 대체 모델이 답한 뒤에만 기억한다: 다음부터는 없는 모델을 먼저 불러 보지 않는다 (서버를 다시 켜면 다시 확인한다)
    if info is not None and data["choices"][0].get("finish_reason") == "length":
        info["truncated"] = True
    return (data["choices"][0]["message"]["content"] or "").strip()


def chat_stream(messages: list[dict], max_tokens: int = 1400, info: dict | None = None):
    """채팅 답을 글자 조각 단위로 내보낸다 (SSE). 첫 조각이 일반 호출 전체보다 먼저 온다. info: chat()과 같다 (끊기면 info["truncated"]=True)."""
    if not _key():
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    payload = {"model": config.CHAT_MODEL, "messages": messages, "max_tokens": max_tokens, "temperature": 0.1, "stream": True,
               "stream_options": {"include_usage": True}}                   # 마지막 조각에 토큰 수가 온다(11/25 확인, choices는 빈 목록)
    if config.CHAT_MODEL.startswith("gpt-6"):
        payload["reasoning_effort"] = "none"
    span = trace.start("gateway/chat/completions (stream)", "LLM", parent_ctx=(info or {}).get("trace_parent"), model=config.CHAT_MODEL,
                       input=_preview("/chat/", payload) if trace.on() else None)
    try:
        yield from _stream(payload, info, span)
    finally:
        trace.end(span)


def _stream(payload, info, span):
    """chat_stream의 본문. 첫 글자까지와 끝까지 걸린 시간, 토큰을 span에 남긴다."""
    t0, first, chars, finished = time.perf_counter(), None, 0, None
    net_tries, retried_401 = 0, False
    for attempt in range(RETRIES + NET_RETRIES + 1):
        sent = False                                                        # 첫 글자를 내보냈는가: 그 뒤에 끊기면 다시 시도하지 않는다 (화면에 같은 글이 두 번 나온다)
        try:
            with _client.stream("POST", f"{config.BASE_URL}/chat/completions/", json=payload,
                              headers={"Authorization": f"Bearer {_key()}"}, timeout=90.0) as r:
                if r.status_code == 401 and not retried_401:                # 지나가는 인증 오류(F75): 흘려보내지 않는 호출과 같이 한 번만 다시 해 본다
                    retried_401 = True
                    r.read()
                    time.sleep(1)
                    continue
                if r.status_code in RETRY_STATUS and attempt < RETRIES:       # 첫 글자를 받기 전이므로 다시 시도해도 된다
                    r.read()
                    time.sleep(2 * (attempt + 1))
                    continue
                if r.status_code >= 400:
                    r.read()
                    raise GatewayError(f"게이트웨이 오류 {r.status_code}: {r.text[:200]}")
                for line in r.iter_lines():
                    if line.startswith("data:") and line[5:].strip() == "[DONE]":
                        break                                               # 끝 표시를 받으면 바로 끝낸다: 연결이 닫히기를 기다리지 않는다 (끝 무렵 멈춤, F102)
                    if not line.startswith("data:"):
                        continue
                    try:
                        chunk = json.loads(line[5:])
                    except ValueError:
                        continue
                    choices = chunk.get("choices") or []
                    if chunk.get("usage") and span is not None:
                        trace.usage(span, chunk)
                    piece = choices[0]["delta"].get("content") if choices else None
                    if info is not None and choices and choices[0].get("finish_reason") == "length":
                        info["truncated"] = True
                    if choices and choices[0].get("finish_reason") and finished is None:
                        finished = time.perf_counter() - t0                 # 모델이 「끝」을 알린 때. 그 뒤 연결이 닫힐 때까지 오래 걸리는지 본다(11/25 한 번 약 61초 멈춤, F102)
                    if piece:
                        sent = True
                        if first is None:
                            first = time.perf_counter() - t0
                            trace.set(span, first_token_ms=round(first * 1000))
                        chars += len(piece)
                        yield piece
                total = time.perf_counter() - t0
                trace.set(span, total_ms=round(total * 1000), chars=chars, attempts=attempt + 1,
                          finish_ms=round(finished * 1000) if finished is not None else None)
                if total - (finished if finished is not None else (first or 0)) > STREAM_SLOW_TAIL_SEC:
                    _log.warning("답 흘려보내기가 끝 무렵에 오래 멈췄어요: 첫 글자 %.1f초, 끝 알림 %s, 연결 닫힘 %.1f초 (%d자)",
                                 first or -1, f"{finished:.1f}초" if finished is not None else "없음", total, chars)
                return
        except (httpx.TimeoutException, httpx.TransportError) as e:          # 연결이 안 되거나 첫 글자 전에 끊겼다: 일반 호출처럼 잠깐 쉬고 다시 한다
            if not sent and net_tries < NET_RETRIES:
                _net_wait(net_tries); net_tries += 1
                continue
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
        except httpx.HTTPError as e:
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
    raise GatewayError("게이트웨이가 계속 바빠요")


def _stt_call(method: str, path: str, **kw) -> dict:
    """받아쓰기(STT) 호출 하나. 분당 한도(429)와 일시 오류는 잠깐 기다렸다 다시 한다. 응답 본문을 그대로 돌려준다."""
    if not _key():
        raise GatewayError("API 키가 없습니다 (.env의 GATEWAY_API_KEY)")
    net_tries = 0
    for attempt in range(RETRIES + NET_RETRIES + 1):
        try:
            r = _client.request(method, f"{config.BASE_URL}{path}", headers={"Authorization": f"Bearer {_key()}"}, timeout=120.0, **kw)
        except (httpx.TimeoutException, httpx.TransportError) as e:            # 조회(GET)는 다시 해도 안전하다. 시작(POST)은 응답만 늦은 경우 한 번 더 과금될 수 있지만(구간 하나, 약 5크레딧) 구간을 잃는 것보다 낫다
            if net_tries < NET_RETRIES:
                _net_wait(net_tries); net_tries += 1
                continue
            raise GatewayError(f"게이트웨이에 연결하지 못했습니다: {e}") from e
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
               first_poll: float = 3.0, poll_every: float = 1.5, sleep=time.sleep) -> dict:          # 대부분 첫 조회에 끝나서(구간 약 8.5초) 조회 간격을 줄여도 호출은 거의 늘지 않는다 (F93)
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
