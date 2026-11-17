"""질문 로그 집계 (T41, spec 8). 숫자(건수, 구간, 비율)는 모두 코드가 센다. 모델은 "어떤 묶음을 같은 주제로 합칠지"와 이름만 정한다.
- 히트맵: 질문 시점을 구간(기본 60초)으로 나눠 센다. 시점은 항상 기록되어서 슬라이드만 있어도 된다.
- 묶음: 1차로 질문 임베딩이 가까운 것끼리 촘촘히 묶고(MICRO_SIM), 2차로 모델이 같은 주제끼리 합치고 이름을 붙인다.
  묶음 크기가 MIN_CLUSTER 미만이면 숨긴다 (소수 질문으로 개인이 드러나는 것을 막기 위해). 대표 질문은 묶음 중심에 가장 가까운 질문."""
import hashlib
import json
import re

import numpy as np

from . import corpus, gateway

BIN_SEC = 60
MIN_CLUSTER = 3
EXAMPLES = 3
MICRO_SIM = 0.4          # 1차 묶음 기준: 정밀도를 높게 (eval/insights_eval.py)
_merge_cache: dict[str, list] = {}

PROMPT = (
    "학생들이 강의 영상에서 한 질문을 비슷한 것끼리 1차로 묶었어. 1차 묶음은 일부러 잘게 쪼갠 것이라서, 같은 개념(같은 호르몬, 같은 뇌 영역, 같은 약, "
    "같은 질환, 같은 신경계)을 묻는 묶음은 말투나 세부 질문이 달라도 반드시 하나로 합쳐. 보통 전체 주제는 5~10개 안팎이야. 서로 다른 개념만 따로 둬. "
    "합친 묶음마다 12자 안쪽의 짧은 명사구로 이름을 붙여.\n"
    "JSON 배열로만 답해: [{\"label\": \"이름\", \"members\": [묶음 번호들]}]. 모든 번호를 정확히 한 번씩 넣어.\n"
)


def heatmap(rows: list[dict], bin_sec: int = BIN_SEC) -> list[dict]:
    counts: dict[int, int] = {}
    for r in rows:
        b = int(r["t"] // bin_sec)
        counts[b] = counts.get(b, 0) + 1
    return [{"start": b * bin_sec, "count": c} for b, c in sorted(counts.items())]


def cluster_indices(vecs: np.ndarray, thr: float) -> list[list[int]]:
    """가까운 질문끼리 묶는다. 한 번 훑어 묶은 뒤, 모두를 가장 가까운 중심으로 다시 배정해 순서 영향을 줄인다."""
    if len(vecs) == 0:
        return []
    cents: list[np.ndarray] = []
    members: list[list[int]] = []
    for i, v in enumerate(vecs):
        if cents:
            sims = np.array([float(c @ v) for c in cents])
            j = int(sims.argmax())
            if sims[j] >= thr:
                members[j].append(i)
                m = vecs[members[j]].mean(axis=0)
                cents[j] = m / np.linalg.norm(m).clip(min=1e-9)
                continue
        cents.append(v.copy())
        members.append([i])
    for _ in range(2):
        cm = np.vstack(cents)
        assign = (vecs @ cm.T).argmax(axis=1)
        new: list[list[int]] = [[] for _ in cents]
        for i, a in enumerate(assign):
            new[a].append(i)
        members = [m for m in new if m]
        cents = []
        for m in members:
            c = vecs[m].mean(axis=0)
            cents.append(c / np.linalg.norm(c).clip(min=1e-9))
    return members


def _bin_counts(times: list[float]) -> dict:
    """묶음의 질문이 구간(BIN_SEC)별로 몇 건인지. 구간마다 어떤 주제가 많은지 알려 준다."""
    out: dict[int, int] = {}
    for t in times:
        b = int(t // BIN_SEC) * BIN_SEC
        out[b] = out.get(b, 0) + 1
    return out


def merge_and_label(micro: list[list[int]], texts: list[str], llm=None) -> list[dict]:
    """1차 묶음을 모델이 '같은 주제끼리' 합치고 이름을 붙인다. 모델은 묶음 번호만 다루고 건수는 코드가 센다.
    모델 답이 깨졌거나 번호가 빠지면 빠진 묶음은 그대로 두고 이름은 대표 질문을 줄여서 쓴다. 같은 입력은 캐시한다.
    반환: [{"label", "members": [질문 인덱스...]}]"""
    ordered = sorted(micro, key=lambda g: -len(g))
    key = hashlib.sha1("|".join(",".join(map(str, sorted(g))) for g in ordered).encode()).hexdigest()[:20]
    if key in _merge_cache:
        return _merge_cache[key]
    lines = [f"#{n + 1} ({len(g)}건): " + " / ".join(texts[i] for i in g[:3]) for n, g in enumerate(ordered)]
    groups: list[dict] = []
    try:
        text = (llm or gateway.chat)([{"role": "user", "content": PROMPT + "\n".join(lines)}], max_tokens=900)
        data = json.loads(re.search(r"\[.*\]", text, re.S).group(0))
        seen: set[int] = set()
        for item in data:
            nums = []
            for n in item["members"]:
                n = int(n) - 1
                if 0 <= n < len(ordered) and n not in seen and n not in nums:
                    nums.append(n)
            if nums:
                seen.update(nums)
                groups.append({"label": str(item["label"]).strip()[:24], "members": [i for n in nums for i in ordered[n]]})
        for n, g in enumerate(ordered):
            if n not in seen:
                groups.append({"label": texts[g[0]][:14], "members": list(g)})
    except Exception:
        groups = [{"label": texts[g[0]][:14], "members": list(g)} for g in ordered]
    if len(_merge_cache) > 200:                  # 끝없이 자라지 않게
        _merge_cache.clear()
    _merge_cache[key] = groups
    return groups


_vec_cache: dict[str, np.ndarray] = {}


def _embed_cached(texts: list[str], embedder) -> np.ndarray:
    """같은 질문은 다시 임베딩하지 않는다 (대시보드를 열 때마다 몇 초씩 걸리던 것을 줄인다). 새 질문만 요청한다."""
    if len(_vec_cache) > 20000:                  # 끝없이 자라지 않게
        _vec_cache.clear()
    keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
    missing = [i for i, k in enumerate(keys) if k not in _vec_cache]
    for j in range(0, len(missing), 64):
        batch = missing[j:j + 64]
        for i, v in zip(batch, embedder([texts[i] for i in batch])):
            _vec_cache[keys[i]] = np.asarray(v)
    return np.vstack([_vec_cache[k] for k in keys])


def insights(video_id: str, *, embedder=None, llm=None, db_path=None, thr: float | None = None) -> dict:
    rows = corpus.load_questions(video_id, db_path)
    forwarded = len(corpus.list_forwards(video_id, db_path))
    out = {"video_id": video_id, "total": len(rows), "answered": sum(r["outcome"] == "answered" for r in rows),
           "insufficient": sum(r["outcome"] == "insufficient" for r in rows), "forwarded": forwarded,
           "synthetic": any(r["synthetic"] for r in rows), "bin_sec": BIN_SEC, "heatmap": heatmap(rows),
           "clusters": [], "hidden": {"clusters": 0, "questions": 0}}
    if not rows:
        return out
    embedder = embedder or gateway.embed
    texts = [r["text"] for r in rows]
    vecs = _embed_cached(texts, embedder)
    micro = cluster_indices(vecs, MICRO_SIM if thr is None else thr)
    merged = merge_and_label(micro, texts, llm) if thr is None else [{"label": texts[g[0]][:14], "members": g} for g in micro]
    visible = [m for m in merged if len(m["members"]) >= MIN_CLUSTER]
    out["hidden"] = {"clusters": len(merged) - len(visible), "questions": sum(len(m["members"]) for m in merged if len(m["members"]) < MIN_CLUSTER)}
    info = []
    for m in visible:
        g = m["members"]
        c = vecs[g].mean(axis=0)
        c = c / np.linalg.norm(c).clip(min=1e-9)
        order = sorted(g, key=lambda i: -float(vecs[i] @ c))              # 중심에 가까운 순
        ts = sorted(rows[i]["t"] for i in g)
        info.append({"label": m["label"], "size": len(g), "unanswered": sum(rows[i]["outcome"] == "insufficient" for i in g),
                     "representative": texts[order[0]], "examples": [texts[i] for i in order[:EXAMPLES]],
                     "t_median": ts[len(ts) // 2], "t_min": ts[0], "t_max": ts[-1], "share": round(len(g) / len(rows), 3),
                     "bins": _bin_counts([rows[i]["t"] for i in g])})
    info.sort(key=lambda x: -x["size"])
    out["clusters"] = info
    return out
