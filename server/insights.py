"""질문 로그 집계 (T41, spec 8). 숫자(건수, 구간, 비율)는 모두 코드가 센다. 모델은 "어떤 묶음을 같은 주제로 합칠지"와 이름만 정한다.
- 히트맵: 질문 시점을 구간(기본 60초)으로 나눠 센다. 시점은 항상 기록되어서 슬라이드만 있어도 된다.
- 묶음: 1차로 질문 임베딩이 가까운 것끼리 촘촘히 묶고(MICRO_SIM), 2차로 모델이 같은 주제끼리 합치고 이름을 붙인다.
  묶음 크기가 SMALL_CLUSTER 미만이어도 숨기지 않고 small로 표시한다 (ADR-0014). 대표 질문은 묶음 중심에 가장 가까운 질문."""
import hashlib
import json
import logging
import re
import threading
import time

import numpy as np

from . import config, corpus, gateway, tidy

_log = logging.getLogger("snowmate.insights")

BIN_SEC = 60              # 짧은 영상의 구간 단위(초)
BIN_STEPS = (60, 120, 180, 300, 600, 900, 1200, 1800)      # 긴 영상은 이 중에서 고른다
MAX_BARS = 30            # 그래프의 막대는 이 수를 넘지 않게: 영상이 길면 구간 단위를 넓힌다 (1분 단위 막대 70개는 머리카락처럼 가늘어 어디가 몰렸는지 보이지 않는다)


def bin_for(duration: float) -> int:
    """영상 길이(초)에 맞는 구간 단위: 막대가 MAX_BARS개 이하가 되는 가장 작은 단위."""
    for step in BIN_STEPS:
        if duration / step <= MAX_BARS:
            return step
    return BIN_STEPS[-1]


def video_duration(video_id: str, rows: list[dict], db_path=None) -> float:
    """그래프의 가로 길이: 받아쓴 대본의 끝과 마지막 질문 시점 중 큰 값 (대본이 없는 영상은 질문 시점으로만)."""
    end = max((r["t"] for r in rows if timed(r)), default=0.0)
    try:
        with corpus.connect(db_path) as con:
            row = con.execute("SELECT MAX(end) FROM chunks WHERE video_id=? AND kind='speech'", (video_id,)).fetchone()
        if row and row[0]:
            end = max(end, float(row[0]))
    except Exception:
        pass
    return end
SMALL_CLUSTER = 3         # 이보다 작은 묶음은 지우지 않고 "소수 질문"으로 표시한다 (예전에는 숨겼다)
EXAMPLES = 4
MICRO_SIM = config.MICRO_SIM          # 1차 묶음 기준: 잘게 쪼개고 모델이 합친다 (근거는 config)
_merge_cache: dict[str, list] = {}
PROMPT_VERSION = "11"      # 묶음 이름 프롬프트나 모델을 바꾸면 올린다: 저장된 결과를 다시 만든다 (11: 모델을 gpt-6-luna로, 합치기 지시를 그에 맞춤, 빠진 묶음 한 번 더 묻기)
_result_cache: dict[str, dict] = {}
_partial: dict[str, tuple] = {}          # 일부 실패한 집계: 저장하지 않고 PARTIAL_TTL 동안만 기억한다
PARTIAL_TTL = 300
_flight: dict[str, threading.Lock] = {}      # 같은 계산을 동시에 여러 요청이 시작하지 않게(대시보드가 집계·리포트·제안을 한꺼번에 불러서 같은 계산이 세 번 돌던 것)
_flight_guard = threading.Lock()

PROMPT = (
    # 「주제를 먼저 정하고 모든 묶음을 그중 하나에 넣는다」: gpt-6-luna는 「같은 개념은 합쳐」만으로는 거의 합치지 않았다(가상 질문 F1 0.84, 실제 강의 주제 11~25개).
    # 이 순서로 바꾸니 F1 0.94~0.97(5회), 주제 9~12개(gemini-3.1-flash-lite + 예전 지시는 0.71~0.90, 5~13개. eval/topic_merge_tune.py, F130)
    "학생들이 강의 영상에서 한 질문을 비슷한 것끼리 1차로 묶었어. 1차 묶음은 일부러 아주 잘게 쪼갠 것이라서 그대로 두면 안 되고, 주제로 다시 합쳐야 해. "
    "① 먼저 묶음 전체를 훑어보고 학생들이 물은 개념(주제)을 5~10개로 정해. 같은 개념(같은 호르몬, 같은 뇌 영역, 같은 약, 같은 용어, 같은 알고리즘, 같은 법칙)을 묻는 묶음은 "
    "말투나 세부 질문(정의, 이유, 계산, 예제)이 달라도 한 주제야. ② 모든 1차 묶음을 그 주제 가운데 가장 가까운 하나에 넣어. 1~2건짜리 묶음도 따로 두지 말고 가까운 주제에 넣고, "
    "어느 주제와도 개념이 다를 때만 따로 둬. 주제는 많아도 12개를 넘기지 마. "
    "강의 전체가 한 단원(예: 리스)이면 그 단원 이름 하나로 모두 합치지 말고, 학생이 실제로 헷갈린 하위 개념(예: 리스 분류, 리스부채 측정, 사용권자산 상각)끼리 나눠. "
    "합친 묶음마다 12자 안쪽의 짧은 명사구로 이름을 붙여. "
    "그리고 kind를 정해: 수업 내용(개념·풀이·사례)을 묻는 묶음은 \"content\", 강의 화면·재생·플랫폼 사용·과제 제출·출석 같은 수업 운영 문의, 시험에 나오는지·얼마나 중요한지나 자격증·진로·공부 방법처럼 개념이 아니라 시험·진로와의 관계를 묻는 질문, 무엇을 묻는지 알 수 없는 막연한 질문(예: 「이해가 안 돼요」만 있는 것)은 \"other\".\n"
    "JSON 배열로만 답해: [{\"label\": \"이름\", \"kind\": \"content\" 또는 \"other\", \"members\": [묶음 번호들]}]. 모든 번호를 정확히 한 번씩 넣어.\n"
)


SAMPLES_PER_BIN = 3
SAMPLE_CHARS = 80


def timed(r: dict) -> bool:
    """영상 시점이 있는 질문: 영상 위 질문창에서 물은 것만 (강좌 홈에서 물은 것과, 11/27에 뺀 크게 보기에서 물은 예전 기록은 시점 그래프에 넣지 않는다)."""
    return r.get("origin", "video") == "video"


def heatmap(rows: list[dict], bin_sec: int = BIN_SEC) -> list[dict]:
    """구간별 질문 수. 그래프에 마우스를 올리면 어떤 질문이었는지 보이게 구간마다 질문 글 몇 개를 같이 준다(이미 개인정보를 가린 글).
    강좌 홈에서 온 질문(origin=home)은 영상 시점이 없어 넣지 않는다."""
    counts: dict[int, int] = {}
    samples: dict[int, list[str]] = {}
    for r in rows:
        if not timed(r):
            continue
        b = int(r["t"] // bin_sec)
        counts[b] = counts.get(b, 0) + 1
        text = (r.get("text") or "").strip()
        if text and len(samples.setdefault(b, [])) < SAMPLES_PER_BIN and text[:SAMPLE_CHARS] not in samples[b]:
            samples[b].append(text[:SAMPLE_CHARS])
    return [{"start": b * bin_sec, "count": c, "samples": samples.get(b, [])} for b, c in sorted(counts.items())]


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


def _distinct(texts: list[str], n: int) -> list[str]:
    """중심에 가까운 순으로 서로 다른 질문을 n개까지: 같은 글이거나 한쪽이 다른 쪽에 들어 있는 질문은 한 번만 보인다(교수자 화면에서 같은 질문이 되풀이되지 않게)."""
    out: list[str] = []
    for t in texts:
        k = re.sub(r"\s+", "", t)
        if any(k in re.sub(r"\s+", "", o) or re.sub(r"\s+", "", o) in k for o in out):
            continue
        out.append(t)
        if len(out) >= n:
            break
    return out


def _bin_counts(times: list[float], bin_sec: int = BIN_SEC) -> dict:
    """묶음의 질문이 구간(bin_sec)별로 몇 건인지. 구간마다 어떤 주제가 많은지 알려 준다."""
    out: dict[int, int] = {}
    for t in times:
        b = int(t // bin_sec) * bin_sec
        out[b] = out.get(b, 0) + 1
    return out


REPAIR = ("[주제]는 학생 질문 묶음을 합쳐 이미 정한 주제 이름이고, [남은 묶음]은 아직 어느 주제에도 넣지 못한 묶음이야. 남은 묶음마다 가장 가까운 주제 이름을 글자 그대로 골라. "
          "어느 주제와도 개념이 다를 때만 12자 안쪽의 새 이름을 붙여. JSON 배열로만 답해: [{\"n\": 묶음 번호, \"label\": \"주제 이름\"}].\n")
NOT_CONTENT_MARK = " (수업 내용 아님)"


def _place_missing(missing: list[int], groups: list[dict], ordered: list[list[int]], lines: list[str], seen: set, call) -> None:
    """모델이 빠뜨린 1차 묶음만 한 번 더 묻는다: 이미 정한 주제 이름 가운데 하나에 넣거나 새 이름을 붙인다. groups와 seen을 고친다.
    1차 묶음이 41개인 강의에서 luna가 30번 중 3번 번호를 빠뜨렸고(F130), 그런 결과는 저장하지 않아 열 때마다 다시 계산했다. 실패하면 아무것도 고치지 않는다(빠진 묶음은 예전처럼 질문 글이 이름)."""
    try:
        names = "\n".join(f"- {g['label']}{NOT_CONTENT_MARK if g.get('other') else ''}" for g in groups)
        text = call([{"role": "user", "content": REPAIR + f"[주제]\n{names}\n\n[남은 묶음]\n" + "\n".join(lines[n] for n in missing)}], max_tokens=400)
        data = json.loads(re.search(r"\[.*\]", text, re.S).group(0))
        by = {g["label"]: g for g in groups}
        for item in data:
            n = int(item["n"]) - 1
            name = str(item["label"]).replace(NOT_CONTENT_MARK, "").strip()[:24]
            if n not in missing or n in seen or not name:
                continue
            seen.add(n)
            if name in by:
                by[name]["members"] += ordered[n]
            else:
                by[name] = {"label": name, "other": False, "members": list(ordered[n])}
                groups.append(by[name])
    except Exception:
        _log.info("빠진 묶음을 다시 묻지 못했어요")


_FOREIGN = re.compile("[\u3040-\u30ff\u3400-\u9fff]")      # 가나와 한자


def merge_and_label(micro: list[list[int]], texts: list[str], llm=None) -> list[dict]:
    """1차 묶음을 모델이 '같은 주제끼리' 합치고 이름을 붙인다. 모델은 묶음 번호만 다루고 건수는 코드가 센다.
    모델 답이 깨졌거나 번호가 빠지면 빠진 묶음은 그대로 두고 이름은 대표 질문을 줄여서 쓴다. 같은 입력은 캐시한다.
    반환: [{"label", "members": [질문 인덱스...]}]"""
    ordered = sorted(micro, key=lambda g: -len(g))
    key = hashlib.sha1("\n".join(",".join(texts[i] for i in sorted(g)) for g in ordered).encode()).hexdigest()[:20]      # 질문 글로 만든다: 번호만으로 만들면 질문 수가 같은 다른 영상이 남의 주제 이름을 받았다
    if llm is None and key in _merge_cache:
        return _merge_cache[key]
    lines = [f"#{n + 1} ({len(g)}건): " + " / ".join(texts[i] for i in g[:3]) for n, g in enumerate(ordered)]
    groups: list[dict] = []
    call = llm or (lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens, model=config.INSIGHT_MODEL))
    try:
        ask = PROMPT + "\n".join(lines) + f"\n(묶음은 #1부터 #{len(ordered)}까지 {len(ordered)}개야.)"
        text = call([{"role": "user", "content": ask}], max_tokens=900)
        data = json.loads(re.search(r"\[.*\]", text, re.S).group(0))
        if any(_FOREIGN.search(str(item.get("label", ""))) for item in data):          # 이름에 한자·가나가 섞였다(실제 리포트에 「使用权자산·계약」이 나왔다): 한 번 더 묻는다
            text = call([{"role": "user", "content": ask + "\n이름은 한글로만 써(영어 약어는 괜찮아). 한자와 일본어 글자는 쓰지 마."}], max_tokens=900)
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
                g = {"label": str(item["label"]).strip()[:24], "other": item.get("kind") == "other", "members": [i for n in nums for i in ordered[n]]}
                if _FOREIGN.search(g["label"]):                              # 다시 물어도 섞였으면 대표 질문을 줄여 쓰고, 이 결과는 기억하지 않는다
                    g.update(label=texts[g["members"][0]][:14], fallback=True)
                groups.append(g)
        missing = [n for n in range(len(ordered)) if n not in seen]
        if missing and groups:
            _place_missing(missing, groups, ordered, lines, seen, call)
        for n, g in enumerate(ordered):
            if n not in seen:
                groups.append({"label": texts[g[0]][:14], "members": list(g), "fallback": True})
    except Exception:
        return [{"label": texts[g[0]][:14], "members": list(g), "fallback": True} for g in ordered]          # 모델이 실패한 결과는 기억하지 않는다 (다음에 다시)
    if any(g.get("fallback") for g in groups):
        return groups                                    # 번호가 빠진 답(잘린 답)도 기억하지 않는다
    if llm is None:
        if len(_merge_cache) > 200:                  # 끝없이 자라지 않게
            _merge_cache.clear()
        _merge_cache[key] = groups
    return groups


_vec_cache: dict[str, np.ndarray] = {}


def _embed_cached(texts: list[str], embedder, db_path=None) -> np.ndarray:
    """같은 질문은 다시 임베딩하지 않는다. 메모리와 DB(서버를 다시 켜도 남음)에 저장하고, 새 질문은 한 번에 요청한다 (64개씩 나눠 순서대로 부르던 것: 109개에 3.6초 → 한 번)."""
    if len(_vec_cache) > 20000:                  # 끝없이 자라지 않게
        _vec_cache.clear()
    persistent = embedder is None
    cm = config.CLUSTER_EMBED_MODEL
    embed = embedder or (gateway.embed if cm == config.EMBED_MODEL else (lambda t: gateway.embed(t, model=cm)))      # 묶음 기준은 묶음용 모델의 점수에 맞춰져 있다
    salt = cm if persistent else "custom"
    keys = [hashlib.sha1((salt + "|" + t).encode()).hexdigest() for t in texts]
    need = [k for k in dict.fromkeys(keys) if k not in _vec_cache]
    if need and persistent:
        for h, v in corpus.qvec_get(need, db_path).items():
            _vec_cache[h] = v
        need = [k for k in need if k not in _vec_cache]
    if need:
        by_key = dict(zip(keys, texts))
        new = {}
        for j in range(0, len(need), 256):
            batch = need[j:j + 256]
            for k, v in zip(batch, embed([by_key[k] for k in batch])):
                new[k] = np.asarray(v, dtype=np.float32)
        _vec_cache.update(new)
        if persistent:
            corpus.qvec_put(new, db_path)
    return np.vstack([_vec_cache[k] for k in keys])


def light(video_id: str, db_path=None) -> dict:
    """AI 없이 바로 나오는 부분: 질문 수, 답한 비율, 시점 히트맵 (대시보드가 먼저 보여 주고 주제 묶음은 이어서 채운다)."""
    rows = corpus.load_questions(video_id, db_path)
    dur = video_duration(video_id, rows, db_path)
    bin_sec = bin_for(dur)
    return {"video_id": video_id, "total": len(rows), "answered": sum(r["outcome"] == "answered" for r in rows), "home": sum(r.get("origin") == "home" for r in rows), "page": sum(r.get("origin") == "page" for r in rows),
            "insufficient": sum(r["outcome"] == "insufficient" for r in rows), "forwarded": len(corpus.list_forwards(video_id, db_path)),
            "synthetic": any(r["synthetic"] for r in rows), "bin_sec": bin_sec, "duration_sec": dur, "heatmap": heatmap(rows, bin_sec),
            "clusters": [], "outside": [], "hidden": {"clusters": 0, "questions": 0}, "pending": True} | _tidied_heatmap(rows, bin_sec, db_path)


def cache_key(video_id: str, db_path=None) -> str:
    return f"insights:{PROMPT_VERSION}t{tidy.VERSION}:{video_id}:{corpus.question_version(video_id, db_path)}:{corpus.chunk_version(video_id, db_path)}"      # 대본이 올라오면 그래프 길이(duration_sec)가 달라지므로 청크 버전도 키에 넣는다


NEED_KINDS = ("easier", "detail", "example", "steps", "confused")          # 「설명을 더 원함」: 꼬리 질문 단추와 「이해가 안 돼요」 (A-2)


def overlay(data: dict | None, db_path=None) -> dict | None:
    """묶음에 대화 줄기의 신호를 얹는다 (A-2, 11/26): need(설명을 더 원한 질문 수), stuck(같은 단추를 두 번 넘게 누른 질문 수),
    asks(단추별로 누른 질문 수), follow(직접 친 이어 질문 글, 많아야 3개). 질문 하나는 여러 번 눌러도 하나로 센다. 묶음 계산(모델)은 다시 하지 않는다."""
    if not data or not data.get("clusters") or not any(c.get("ids") for c in data["clusters"]):
        return data
    ids = [i for c in data["clusters"] for i in c.get("ids") or []]
    sig, fol = corpus.signals_of(ids, db_path)
    out = []
    for c in data["clusters"]:
        cs = [sig.get(i, {}) for i in c.get("ids") or []]
        asks = {k: sum(1 for s in cs if s.get(k)) for k in NEED_KINDS}
        out.append({**c, "need": sum(1 for s in cs if any(s.get(k) for k in NEED_KINDS)),
                    "stuck": sum(1 for s in cs if any(int(s.get(k, 0)) >= 2 for k in NEED_KINDS if k != "confused")),
                    "asks": {k: v for k, v in asks.items() if v}, "follow": [t for i in c.get("ids") or [] for t in fol.get(i, [])][:3]})
    return {**data, "clusters": out}


def cached(video_id: str, db_path=None, stale_ok: bool = False) -> dict | None:
    return overlay(_cached(video_id, db_path, stale_ok), db_path)


def _cached(video_id: str, db_path=None, stale_ok: bool = False) -> dict | None:
    """저장해 둔 집계만 돌려준다 (없으면 None, 모델을 부르지 않는다). 학생 화면처럼 계산을 일으키면 안 되는 곳에서 쓴다.
    stale_ok: 지금 질문·판과 맞는 것이 없으면 이 영상의 가장 나중 집계를 쓴다 (판이 올라가거나 질문이 조금 늘어도 주제 이름은 거의 그대로다)."""
    key = cache_key(video_id, db_path)
    hit = _result_cache.get(key)
    if hit is not None:
        return hit
    stored = corpus.cache_get(key, db_path)
    if not stored and stale_ok:
        stored = corpus.cache_latest("insights:", f":{video_id}:" + ("q" if corpus.show_demo(db_path) else "rq"), db_path)          # 가상 데이터를 끈 화면은 실제 질문만으로 만든 집계만 쓴다
    if not stored:
        return None
    hit = json.loads(stored)
    for c in hit["clusters"]:
        c["bins"] = {int(k): v for k, v in (c.get("bins") or {}).items()}
    return hit


def insights(video_id: str, *, embedder=None, llm=None, db_path=None, thr: float | None = None) -> dict:
    return overlay(_insights(video_id, embedder=embedder, llm=llm, db_path=db_path, thr=thr), db_path)


def _insights(video_id: str, *, embedder=None, llm=None, db_path=None, thr: float | None = None) -> dict:
    """집계 결과. 질문이 그대로면 저장해 둔 결과를 바로 돌려주고(서버를 다시 켜도), 같은 계산이 동시에 오면 한 번만 계산한다."""
    if embedder or llm or thr is not None:           # 시험이나 평가가 넣은 부품으로 부를 때는 저장하지 않는다
        return _compute(video_id, embedder=embedder, llm=llm, db_path=db_path, thr=thr)
    key = cache_key(video_id, db_path)
    hit = _result_cache.get(key)
    if hit is not None:
        return hit
    with _flight_guard:
        lock = _flight.setdefault(key, threading.Lock())
    with lock:
        hit = _result_cache.get(key)
        if hit is None:
            stored = corpus.cache_get(key, db_path)
            if stored:
                hit = json.loads(stored)
                for c in hit["clusters"]:                       # JSON은 숫자 키를 글자로 바꾸므로 구간 시작(초)을 숫자로 되돌린다
                    c["bins"] = {int(k): v for k, v in (c.get("bins") or {}).items()}
            else:
                soft = _partial.get(key)
                if soft and time.monotonic() - soft[0] < PARTIAL_TTL:
                    return soft[1]
                hit = _compute(video_id, db_path=db_path)
                partial = hit.pop("_tidy_partial", False) | hit.pop("_merge_partial", False)
                if not partial:                 # 질문 정돈이나 묶음 이름이 일부 실패했으면 DB에 남기지 않는다: 잠깐만 기억했다가 다음에 다시 시도한다 (여는 사람마다 다시 부르지 않게)
                    corpus.cache_put(key, json.dumps(hit, ensure_ascii=False), db_path)
                else:
                    if len(_partial) > 200:
                        _partial.clear()
                    _partial[key] = (time.monotonic(), hit)
                    return hit
            if len(_result_cache) > 200:
                _result_cache.clear()
            _result_cache[key] = hit
    return hit


def _compute(video_id: str, *, embedder=None, llm=None, db_path=None, thr: float | None = None) -> dict:
    rows = corpus.load_questions(video_id, db_path)
    forwarded = len(corpus.list_forwards(video_id, db_path))
    dur = video_duration(video_id, rows, db_path)
    bin_sec = bin_for(dur)
    out = {"video_id": video_id, "total": len(rows), "answered": sum(r["outcome"] == "answered" for r in rows), "home": sum(r.get("origin") == "home" for r in rows), "page": sum(r.get("origin") == "page" for r in rows),
           "insufficient": sum(r["outcome"] == "insufficient" for r in rows), "forwarded": forwarded,
           "synthetic": any(r["synthetic"] for r in rows), "bin_sec": bin_sec, "duration_sec": dur, "heatmap": heatmap(rows, bin_sec),
           "clusters": [], "outside": [], "hidden": {"clusters": 0, "questions": 0}}
    if not rows:
        return out
    texts = [r["text"] for r in rows]
    vecs = _embed_cached(texts, embedder, db_path)
    micro = cluster_indices(vecs, MICRO_SIM if thr is None else thr)
    merged = merge_and_label(micro, texts, llm) if thr is None else [{"label": texts[g[0]][:14], "members": g} for g in micro]
    visible = [m for m in merged if not m.get("other")]                   # 수업 내용이 아닌 묶음(화면·플랫폼·출석 문의, 막연한 질문)은 교수자 화면에 주제로 두지 않는다(질문 수에는 센다). 나머지는 적어도 모두 보인다(ADR-0014)
    hidden = [m for m in merged if m.get("other")]
    out["not_content"] = {"clusters": len(hidden), "questions": sum(len(m["members"]) for m in hidden)}
    if any(m.get("fallback") for m in merged):
        out["_merge_partial"] = True                                        # 질문 글을 그대로 이름으로 쓴 묶음이 있다: 저장하지 않는다 (리포트·돌아보기·학기말에 질문 조각이 주제로 남지 않게)
    info, outside = [], []
    for m in visible:
        g = m["members"]
        c = vecs[g].mean(axis=0)
        c = c / np.linalg.norm(c).clip(min=1e-9)
        order = sorted(g, key=lambda i: -float(vecs[i] @ c))              # 중심에 가까운 순
        ts = sorted(rows[i]["t"] for i in g if timed(rows[i]))          # 시점은 영상에서 한 질문으로만 (강좌 홈 질문은 시점이 없다). 강좌 홈 질문뿐인 주제는 시점이 없다(None)
        info.append({"ids": [rows[i]["id"] for i in g if rows[i].get("id") is not None], "label": m["label"], "size": len(g), "unanswered": sum(rows[i]["outcome"] == "insufficient" for i in g), "home": sum(rows[i].get("origin") == "home" for i in g),
                     "representative": texts[order[0]], "examples": _distinct([texts[i] for i in order], EXAMPLES),
                     "t_median": ts[len(ts) // 2] if ts else None, "t_min": ts[0] if ts else None, "t_max": ts[-1] if ts else None, "share": round(len(g) / len(rows), 3), "small": len(g) < SMALL_CLUSTER,
                     "bins": _bin_counts(ts, bin_sec)})
        off = [i for i in order if rows[i]["outcome"] == "insufficient"]        # 강의 밖 질문(강의 자료로 답하지 못함)만 같은 주제 이름으로 따로 모은다: 교수자 화면의 「강의 밖 질문」 (모델 호출 없음)
        if off:
            outside.append({"label": m["label"], "size": len(off), "examples": _distinct([texts[i] for i in off], EXAMPLES)})
    info.sort(key=lambda x: -x["size"])
    outside.sort(key=lambda x: -x["size"])
    out["clusters"], out["outside"] = info, outside
    if llm is None and embedder is None and thr is None:                    # 시험·평가가 넣은 부품으로 부를 때는 모델을 더 부르지 않는다
        _tidy_out(out, db_path)
    return out


def _tidy_out(out: dict, db_path=None) -> None:
    """교수자 화면에 나갈 질문(주제의 대표·예시 질문, 그래프 구간의 질문)만 정돈된 문장으로 바꾼다. 저장된 질문은 그대로다 (server/tidy.py)."""
    texts = [c["representative"] for c in out["clusters"]] + [e for c in out["clusters"] for e in c["examples"]] + [e for c in out.get("outside", []) for e in c["examples"]] + [s for h in out["heatmap"] for s in h["samples"]]
    m = tidy.tidy_many(texts, db_path=db_path)
    if not tidy.all_done(texts, db_path):
        out["_tidy_partial"] = True
    for c in out["clusters"]:
        c["representative"] = m.get(c["representative"], c["representative"])
        c["examples"] = _distinct([m.get(e, e) for e in c["examples"]], EXAMPLES)          # 바꾼 뒤 같은 문장이 되면 한 번만
    for c in out.get("outside", []):
        c["examples"] = _distinct([m.get(e, e) for e in c["examples"]], EXAMPLES)
    for h in out["heatmap"]:
        h["samples"] = list(dict.fromkeys(m.get(x, x) for x in h["samples"]))


def _tidied_heatmap(rows, bin_sec, db_path=None) -> dict:
    """AI 없이 먼저 보이는 그래프에도 이미 정돈해 둔 문장이 있으면 그것을 쓴다(모델은 부르지 않는다)."""
    hm = heatmap(rows, bin_sec)
    m = tidy.cached([x for h in hm for x in h["samples"]], db_path)
    for h in hm:
        h["samples"] = list(dict.fromkeys(m.get(x, x) for x in h["samples"]))
    return {"heatmap": hm}
