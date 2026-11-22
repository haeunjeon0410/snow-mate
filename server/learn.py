"""학생의 복습·탐색 기능 (R14 챕터와 검색, R15 영상 후 요약과 확인퀴즈, R16 먼저 알면 좋은 개념).
원칙 (ADR-0030의 교훈): 모델은 영상마다 **한 번만** 부르고 결과를 저장한다(대본이 바뀌면 키가 달라져 새로 만든다). 검색은 모델 호출 없이 임베딩과 대본 글자 일치만 쓴다.
모델이 만든 글은 근거(대본) 밖의 숫자·영문 낱말이 들어 있으면 그 문장을 뺀다(`verify`). 교수님이 강조한 곳은 `emphasis.py`가 후보를 찾고 모델은 고르기만 한다."""
import json
from concurrent.futures import ThreadPoolExecutor
import random
import re

import numpy as np

from . import config, corpus, emphasis, gateway, report, subtitles, verify

LEARN_VERSION = "8"
QUIZ_VERSION = "9"             # 퀴즈 문구 기준이 바뀌어(교수님 말 맞히기 → 개념 묻기) 퀴즈만 새로 만든다
SUMMARY_VERSION = "10"         # 9: 핵심 용어 표시(**)와 한 줄 요약(headline). 10: 빈 10분 구간을 코드가 따로 채운다 (챕터·퀴즈 저장분은 그대로 둔다)
MAX_TRANSCRIPT_CHARS = 30000
CHUNK_CHARS = 380


class NoSpeech(LookupError):
    """이 영상에는 교수님 설명(받아쓴 대본)이 아직 없다."""


def fmt(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _json(raw: str, kind: str = "object"):
    m = re.search(r"\{.*\}" if kind == "object" else r"\[.*\]", str(raw), re.S)
    if not m:
        raise ValueError("JSON이 없어요")
    return json.loads(m.group(0))


def _chat(messages, max_tokens, llm=None):
    return (llm or (lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens)))(messages, max_tokens=max_tokens)


def _speech(video_id: str, db_path=None):
    """(대본 청크 목록, 그 벡터). 대본이 없으면 NoSpeech."""
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise NoSpeech(video_id)
    chunks, mat = loaded
    idx = [i for i, c in enumerate(chunks) if c["kind"] == "speech"]
    if not idx:
        raise NoSpeech(video_id)
    return [chunks[i] for i in idx], mat[idx]


def _transcript(chunks) -> str:
    lines = [f"[{fmt(c['start'])}] {c['text'][:CHUNK_CHARS]}" for c in chunks]
    out, total = [], 0
    for ln in lines:
        total += len(ln) + 1
        if total > MAX_TRANSCRIPT_CHARS:
            break
        out.append(ln)
    return "\n".join(out)


def _locate(why, chunks, fallback):
    """퀴즈의 「그 장면」 시점: 모델이 적은 시점은 틀리는 일이 있어서(평가에서 문제 20개 중 1개가 51분 근거를 4분으로 적음), why에 인용한 대본 문장이 실제로 든 청크로 바로잡는다. 못 찾으면 모델의 시점."""
    m = re.search(r"[“\"「]([^”\"」]{6,})[”\"」]", why)
    qt = _tokens(m.group(1) if m else "")
    if len(qt) < 3:
        return fallback
    best = max(chunks, key=lambda c: len(qt & _tokens(c["text"])))
    return best["start"] if len(qt & _tokens(best["text"])) / len(qt) >= 0.6 else fallback


def _snap(t, starts):
    """모델이 말한 시점을 가장 가까운 대본 청크 시작으로 맞춘다 (없는 시점을 지어내지 못하게)."""
    try:
        t = float(t)
    except (TypeError, ValueError):
        return None
    return min(starts, key=lambda s: abs(s - t))


def _grounded(text: str, pool_text: str, question: str = "") -> str:
    """근거(대본) 밖의 숫자·영문 낱말이 든 문장을 뺀 글. 다 빠지면 빈 글."""
    out, _ = verify.trim(text, [{"text": pool_text}], question)
    return out.strip()


# ---------------------------------------------------------------------------------------------------------------- 요약 (R15)
SUMMARY_PROMPT = (
    "너는 대학 강의 조교다. 아래는 한 강의 영상의 대본이다([분:초] 뒤가 그 구간의 교수님 말씀). 학생이 영상을 다 본 뒤 복습용으로 읽을 요약을 만든다.\n"
    "또 [강조 후보]는 교수님이 「시험」「꼭」「중요한 건」처럼 학생에게 강조할 때 쓰는 말버릇이 든 문장이다. 이 가운데 교수님이 **학생에게 실제로 강조한 것만** 고른다 "
    "(그냥 식을 정리한다는 뜻의 「정리하면」, 질문을 던지는 「기억하세요?」, 교수님 자신의 이야기, 일반 서술은 뺀다. 확신이 없으면 고르지 않는다. 「뒤에서 다시 나와요」 같은 예고와 진행 안내도 뺀다. 하나도 없으면 빈 배열).\n"
    "규칙: 요약은 영상 10분마다 1~2개(6~12개), **영상의 처음부터 끝까지 고르게(어떤 10분 구간도 비우지 않는다)**, 시간순, 각각 한 문장(합쇼체가 아닌 「~해요」체), t는 대본에 있는 [분:초]를 초로 바꾼 값. 대본에 없는 숫자와 영어 낱말은 쓰지 않는다. 그 시각 앞뒤에서 교수님이 직접 한 설명만 쓰고, 말하지 않은 이유·결론·일반화를 덧붙이거나 서로 다른 구간의 내용을 한 문장으로 합치지 않는다. "
    "emphasis의 label은 그 후보 문장의 뜻을 학생이 바로 이해할 한 문장으로 풀어 쓰되 새 내용을 더하지 않는다(80자 안쪽). 「별표 표시하세요」「잘 들으세요」처럼 행동을 시키는 말뿐이면 그 말이 가리키는 앞 문장의 내용을 label로 쓴다(행동 지시 자체는 쓰지 않는다). 장·쪽 번호는 한글로 풀지 않고 아라비아 숫자로 쓴다.\n"
    "요약은 시험 전에 훑어 읽는 단원 정리 노트처럼 쓴다: 각 문장에서 학생이 외워야 할 핵심 용어(개념 이름) 1~3개를 **용어** 처럼 별표 두 개로 감싼다(대본에 있는 말만). headline은 이 영상 전체가 무엇에 관한 것인지 한 문장(「~해요」체, 60자 안쪽).\n"
    "JSON 객체로만 답해: {\"headline\": \"한 문장\", \"points\": [{\"t\": 초, \"text\": \"한 문장\"}], \"emphasis\": [{\"id\": 후보 번호, \"label\": \"한 문장\"}]}\n"
)


GAP_PROMPT = (
    "너는 대학 강의 조교다. 아래는 한 강의 영상의 한 구간(약 10분)의 대본이다([분:초] 뒤가 교수님 말씀). 이 구간만을 위한 단원 정리 노트 문장을 1~2개 만든다.\n"
    "규칙: 각각 한 문장(「~해요」체), t는 대본에 있는 [분:초]를 초로 바꾼 값, 교수님이 이 구간에서 직접 설명한 내용만 쓴다(말하지 않은 이유·결론을 덧붙이지 않는다). 대본에 없는 숫자와 영어 낱말은 쓰지 않는다. "
    "학생이 외워야 할 핵심 용어(개념 이름) 1~3개는 **용어** 처럼 별표 두 개로 감싼다. 진행 안내만 있는 구간이면 빈 배열.\n"
    "JSON 객체로만 답해: {\"points\": [{\"t\": 초, \"text\": \"한 문장\"}]}\n"
)
WINDOW_SEC = 600


def _fill_gaps(chunks, points, pool, llm):
    """요약이 하나도 없는 10분 구간이 있으면 그 구간의 대본만 따로 보내 1~2문장을 받아 채운다. 모델이 한 번에 영상 전체를 고르게 훑지 못해 구간을 비우는 일이 잦아서(F88: 같은 영상을 네 번 돌려 범위 0.62~1.0) 지시문이 아니라 코드가 빈 구간을 확인한다. 구간 요청은 동시에 보낸다."""
    start, end = chunks[0]["start"], chunks[-1]["end"]
    starts = [c["start"] for c in chunks]
    empty, k = [], 0
    while start + k * WINDOW_SEC < end:
        lo, hi = start + k * WINDOW_SEC, start + (k + 1) * WINDOW_SEC
        k += 1
        part = [c for c in chunks if lo <= c["start"] < hi]
        if len(part) >= 2 and not any(lo <= p["t"] < hi for p in points):
            empty.append((lo, hi, part))
    if not empty:
        return

    def ask(win):
        lo, hi, part = win
        try:
            return _json(_chat([{"role": "user", "content": f"{GAP_PROMPT}\n[대본 {fmt(lo)}~{fmt(min(hi, end))}]\n{_transcript(part)}"}], 500, llm))
        except Exception:
            return {}                                                                  # 못 채우면 비운 채로 둔다 (지어내지 않는다)

    with ThreadPoolExecutor(min(4, len(empty))) as ex:
        answers = list(ex.map(ask, empty))
    seen = {p["t"] for p in points}
    for (lo, hi, _), data in zip(empty, answers):
        for p in data.get("points", []) if isinstance(data.get("points"), list) else []:
            if not isinstance(p, dict):
                continue
            t, text = _snap(p.get("t"), starts), _grounded(str(p.get("text", "")).strip(), pool)
            if t is None or not text or t in seen or not (lo <= t < hi):
                continue
            seen.add(t)
            points.append({"t": t, "text": text[:160]})
    points.sort(key=lambda p: p["t"])


STAR_AHEAD = 30


def assign_stars(points, chosen):
    for p in points:
        p["star"] = False
    for e in chosen:
        before = [k for k, p in enumerate(points) if p["t"] <= e["t"]]
        k = before[-1] if before else 0
        if k + 1 < len(points) and points[k + 1]["t"] - e["t"] <= STAR_AHEAD:
            k += 1
        points[k]["star"] = True


def summary(video_id: str, *, llm=None, db_path=None) -> dict:
    """영상 후 요약. {points: [{t, text, star}], emphasis: [{t, label, quote, cues}], candidates}. star는 교수님이 강조한 곳이 그 요약 구간에 들어 있다는 표시."""
    chunks, _ = _speech(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:summary:{SUMMARY_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}"
    return report.cached(key, lambda: _make_summary(video_id, chunks, llm, db_path), use, db_path)


def _make_summary(video_id, chunks, llm, db_path):
    cands = emphasis.candidates(video_id, db_path)
    transcript = _transcript(chunks)
    listing = "\n".join(f"#{c['i']} [{fmt(c['t'])}] {c['text']}" for c in cands) or "(없음)"
    minutes = round((chunks[-1]["end"] - chunks[0]["start"]) / 60)
    raw = _chat([{"role": "user", "content": f"{SUMMARY_PROMPT}\n[영상 길이] 약 {minutes}분 (대본은 {fmt(chunks[0]['start'])}부터 {fmt(chunks[-1]['end'])}까지)\n[대본]\n{transcript}\n\n[강조 후보]\n{listing}"}], 1800, llm)
    data = _json(raw)
    starts = [c["start"] for c in chunks]
    pool = " ".join(c["text"] for c in chunks)
    points, seen = [], set()
    for p in data.get("points", []) if isinstance(data.get("points"), list) else []:
        if not isinstance(p, dict):
            continue
        t, text = _snap(p.get("t"), starts), _grounded(str(p.get("text", "")).strip(), pool)
        if t is None or not text or t in seen:
            continue
        seen.add(t)
        points.append({"t": t, "text": text[:160]})
    points.sort(key=lambda p: p["t"])
    if not points:
        raise ValueError("요약을 만들지 못했어요")
    _fill_gaps(chunks, points, pool, llm)
    by_id = {c["i"]: c for c in cands}
    chosen, used = [], set()
    for e in data.get("emphasis", []) if isinstance(data.get("emphasis"), list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("id"), int) or e["id"] not in by_id or e["id"] in used:
            continue
        c = by_id[e["id"]]
        used.add(e["id"])
        label = _grounded(str(e.get("label", "")).strip(), pool + " " + c["text"]) or c["text"]          # 풀어 쓴 글에 근거 밖 낱말이 있으면 교수님의 원문을 그대로 쓴다
        chosen.append({"t": c["t"], "label": label[:100], "quote": c["text"], "cues": c["cues"]})
    chosen.sort(key=lambda e: e["t"])
    # 강조는 그 시각 이전에 시작한 마지막 요약에 붙인다. 다음 요약이 곧(STAR_AHEAD초 안에) 시작하면 그 말은 다음 요약의 내용이므로 다음 요약에 붙인다
    # (요약 시각은 대본 덩어리 시작에 맞춰져 있어서, 「…하는 게 중요합니다」가 그 내용을 다룬 요약보다 몇 초 앞에 있을 수 있다). 첫 요약보다 앞의 강조는 첫 요약에 붙는다.
    assign_stars(points, chosen)
    headline = _grounded(str(data.get("headline", "")).strip(), pool)[:100] if isinstance(data.get("headline"), str) else ""
    return {"video_id": video_id, "headline": headline, "points": points, "emphasis": chosen, "candidates": len(cands)}


# ---------------------------------------------------------------------------------------------------------------- 확인퀴즈 (R15)
QUIZ_PROMPT = (
    "너는 대학 강의 조교다. 아래 대본(과 교수님이 강조한 문장)으로 학생이 영상을 본 뒤 이해를 확인할 객관식 문제를 5개 만든다.\n"
    "규칙: 단원의 핵심 개념을 이해했는지 묻는다(강조한 내용이 있으면 그 개념을 우선). 문제는 개념 자체를 묻고, 「교수님이」「말씀」「강조」「영상에서」「대본」 같은 말을 문제와 보기에 쓰지 않는다(예: 「재귀 함수에서 종료 조건이 필요한 이유는?」). 문제와 정답은 대본에 있는 내용만 쓰고, 보기는 4개이며 정답은 하나, 오답은 그럴듯하지만 대본과 다르게 만든다. "
    "why는 정답이 왜 맞는지 대본의 내용으로 한 문장 해설, t는 근거가 나온 [분:초]를 초로 바꾼 값. 대본에 없는 숫자와 영어 낱말은 쓰지 않는다. 한국어 「~해요」체. 어려운 문제와 쉬운 문제를 섞는다.\n"
    "JSON 객체로만 답해: {\"quiz\": [{\"q\": \"문제\", \"choices\": [\"보기1\", \"보기2\", \"보기3\", \"보기4\"], \"answer\": 정답 보기의 번호(0~3), \"why\": \"한 문장\", \"t\": 초, \"emphasized\": true 또는 false}]}\n"
)


def quiz(video_id: str, *, llm=None, db_path=None) -> dict:
    chunks, _ = _speech(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:quiz:{QUIZ_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}"
    return report.cached(key, lambda: _make_quiz(video_id, chunks, llm, db_path), use, db_path)


def _make_quiz(video_id, chunks, llm, db_path):
    cands = emphasis.candidates(video_id, db_path)
    listing = "\n".join(f"[{fmt(c['t'])}] {c['text']}" for c in cands) or "(없음)"
    raw = _chat([{"role": "user", "content": f"{QUIZ_PROMPT}\n[대본]\n{_transcript(chunks)}\n\n[교수님이 강조한 말버릇이 든 문장]\n{listing}"}], 2200, llm)
    data = _json(raw)
    starts = [c["start"] for c in chunks]
    pool = " ".join(c["text"] for c in chunks)
    items = []
    for n, it in enumerate(data.get("quiz", []) if isinstance(data.get("quiz"), list) else []):
        if not isinstance(it, dict):
            continue
        q, ch, ans = str(it.get("q", "")).strip(), it.get("choices"), it.get("answer")
        if not q or not isinstance(ch, list) or len(ch) != 4 or not isinstance(ans, int) or not 0 <= ans < 4:
            continue
        ch = [str(x).strip() for x in ch]
        if len(set(ch)) != 4 or not all(ch) or any(len(x) > 120 for x in ch):
            continue
        why_raw = str(it.get("why", "")).strip()
        why = _grounded(why_raw, pool)
        if _grounded(q, pool) != q or _grounded(ch[ans], pool) != ch[ans]:                   # 문제나 정답에 근거 밖 낱말이 있으면 그 문제는 버린다
            continue
        order = list(range(4))
        random.Random(f"{video_id}:{n}").shuffle(order)                                      # 정답 자리가 한쪽에 몰리지 않게 섞는다 (결과는 영상마다 같다)
        items.append({"q": q[:140], "choices": [ch[i] for i in order], "answer": order.index(ans), "why": why[:160],
                      "t": _locate(why_raw, chunks, _snap(it.get("t"), starts)), "emphasized": bool(it.get("emphasized"))})
    if len(items) < 3:
        raise ValueError("문제를 충분히 만들지 못했어요")
    return {"video_id": video_id, "items": items[:6]}


# ---------------------------------------------------------------------------------------------------------------- 챕터와 검색 (R14)
CHAPTER_MIN_SEC = 240            # 챕터 하나의 최소 길이
CHAPTER_TARGET_SEC = 480         # 평균적으로 8분에 챕터 하나
CHAPTER_MAX = 14


def _boundaries(starts, vecs, n_chapters: int, min_gap: int) -> list[int]:
    """인접한 대본 구간의 뜻이 가장 크게 바뀌는 곳(앞 3개 구간의 평균과 뒤 3개의 평균이 가장 안 닮은 곳)을 n_chapters-1개 고른다. 서로 min_gap개 이상 떨어지게."""
    n = len(vecs)
    scores = []
    for i in range(min_gap, n - min_gap + 1):
        left, right = vecs[max(0, i - 3):i].mean(axis=0), vecs[i:i + 3].mean(axis=0)
        sim = float(left @ right / (np.linalg.norm(left) * np.linalg.norm(right) + 1e-9))
        scores.append((1 - sim, i))
    chosen = []
    for _, i in sorted(scores, reverse=True):
        if all(abs(i - j) >= min_gap for j in chosen):
            chosen.append(i)
        if len(chosen) >= n_chapters - 1:
            break
    return sorted(chosen)


CHAPTER_PROMPT = ("강의 영상을 챕터로 나눴다. 각 챕터의 앞부분 대본을 보고, 학생이 목록에서 찾기 쉬운 제목을 챕터마다 붙인다. 제목은 14자 안쪽의 명사구(예: 재귀의 종료 조건, 하노이 탑)이고 서로 달라야 한다. "
                  "대본에 없는 개념은 쓰지 않는다. JSON 배열로만 답해: [\"제목1\", \"제목2\", ...] (챕터 수와 같은 개수).\n")


def chapters(video_id: str, *, embedder=None, llm=None, db_path=None) -> dict:
    """{chapters: [{t, title}]}. 뜻이 바뀌는 곳(임베딩)에서 나누고 제목만 모델이 붙인다 (영상당 한 번)."""
    chunks, vecs = _speech(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:chapters:{LEARN_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}"
    return report.cached(key, lambda: _make_chapters(video_id, chunks, vecs, llm), use, db_path)


def _make_chapters(video_id, chunks, vecs, llm):
    n = len(chunks)
    dur = chunks[-1]["end"] - chunks[0]["start"]
    avg = dur / max(1, n)
    n_ch = max(1, min(CHAPTER_MAX, round(dur / CHAPTER_TARGET_SEC)))
    min_gap = max(2, round(CHAPTER_MIN_SEC / max(avg, 1)))
    cut = _boundaries([c["start"] for c in chunks], vecs, n_ch, min_gap) if n_ch > 1 and n >= 2 * min_gap else []
    edges = [0] + cut + [n]
    groups = [chunks[edges[k]:edges[k + 1]] for k in range(len(edges) - 1)]
    excerpts = "\n".join(f"{k + 1}. " + " ".join(c["text"] for c in g[:2])[:420] for k, g in enumerate(groups))
    titles = None
    try:
        arr = _json(_chat([{"role": "user", "content": f"{CHAPTER_PROMPT}\n{excerpts}"}], 600, llm), "array")
        if isinstance(arr, list) and len(arr) == len(groups):
            titles = [re.sub(r"\s+", " ", str(x)).strip()[:20] for x in arr]
            if not all(titles):
                titles = None
    except Exception:
        titles = None
    out = {"video_id": video_id, "chapters": [{"t": g[0]["start"], "title": (titles[k] if titles else f"{k + 1}번째 구간")} for k, g in enumerate(groups)]}
    out["_store"] = titles is not None or len(groups) == 1          # 제목을 못 붙였으면 저장하지 않는다(다음에 다시)
    return out


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", text.lower())}


def search(video_id: str, query: str, *, embedder=None, db_path=None, k: int = 6) -> dict:
    """말한 내용으로 찾기: ① 대본 문장에 질문 글이 그대로 있는 곳, ② 뜻이 가까운 곳(임베딩). 모델 호출 없음. {items: [{t, text, exact}]}"""
    q = " ".join(query.split())
    chunks, vecs = _speech(video_id, db_path)
    segs = subtitles.segments(video_id, db_path)
    items, taken = [], []

    def add(t, text, exact):
        if any(abs(t - x) < 20 for x in taken):
            return
        taken.append(t)
        items.append({"t": float(t), "text": text[:110], "exact": exact})
    compact = re.sub(r"\s+", "", q.lower())
    if len(compact) >= 2:
        for s in segs:
            if compact in re.sub(r"\s+", "", s["text"].lower()):
                add(s["start"], s["text"], True)
            if len(items) >= k:
                break
    if len(items) < k:
        from . import ask as ask_mod
        qv = ask_mod._embed_question(q, embedder)
        sims = vecs @ qv
        qt = _tokens(q)
        for i in np.argsort(-sims)[:8]:
            if float(sims[i]) < config.MIN_SIMILARITY - 0.05:
                break
            c = chunks[int(i)]
            inside = [s for s in segs if c["start"] - 1 <= s["start"] <= c["end"]]
            best = max(inside, key=lambda s: (len(qt & _tokens(s["text"])), -s["start"]), default=None)
            add(best["start"] if best else c["start"], best["text"] if best else c["text"], False)
            if len(items) >= k:
                break
    return {"video_id": video_id, "query": q, "items": items}


# ---------------------------------------------------------------------------------------------------------------- 먼저 알면 좋은 개념 (R16)
PREREQ_MIN_MATCHES = 2          # 앞 주차의 한 자료와 이만큼 이상 닮은 구간이 있어야 「기대는 개념」으로 본다
PREREQ_MAX = 3
PREREQ_PROMPT = ("학생이 이 영상을 보기 전에 앞 주차에서 배웠으면 좋은 개념을 안내한다. 아래 각 항목은 [이 영상의 구간]과 [앞 주차 자료의 구간]이 닮은 쌍이다. "
                 "항목마다 그 개념의 이름(14자 안쪽 명사구)과, 이 영상에서 왜 필요한지 한 문장(「~해요」체, 40자 안쪽)을 쓴다. 두 글에 없는 내용은 쓰지 않는다. "
                 "JSON 배열로만 답해: [{\"name\": \"개념 이름\", \"why\": \"한 문장\"}] (항목 수와 같은 개수, 같은 순서).\n")


def prereq(video_id: str, *, llm=None, db_path=None) -> dict:
    """{items: [{name, why, where, video_id, kind, page, start}]}. 이 영상의 구간과 닮은 내용이 앞 주차(같은 강좌, 더 작은 주차) 자료에 있으면 그것을 보여 준다."""
    meta = corpus.get_meta(video_id, db_path)
    if not meta["course"] or meta["week"] is None:
        return {"video_id": video_id, "items": []}
    loaded = corpus.load_video(video_id, db_path)
    allc = corpus.load_course_all(meta["course"], db_path)
    if loaded is None or allc is None:
        return {"video_id": video_id, "items": []}
    use = llm is None and db_path is None
    key = f"learn:prereq:{LEARN_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}:{len(allc[0])}"
    return report.cached(key, lambda: _make_prereq(video_id, meta, loaded, allc, llm), use, db_path)


def _make_prereq(video_id, meta, loaded, allc, llm):
    cur, cmat = loaded
    chunks, mat, owners = allc
    keep = [i for i, c in enumerate(chunks) if c["video_id"] != video_id and c["week"] is not None and c["week"] < meta["week"]]
    if not keep:
        return {"video_id": video_id, "items": []}
    sims = cmat @ mat[keep].T
    best = sims.argmax(axis=1)
    groups: dict[str, dict] = {}
    for r, j in enumerate(best):
        s = float(sims[r, j])
        if s < config.ELSEWHERE_MIN_SIMILARITY:
            continue
        src = chunks[keep[int(j)]]
        g = groups.setdefault(src["video_id"], {"n": 0, "score": 0.0, "src": src, "cur": cur[r], "s": s})
        g["n"] += 1
        g["score"] += s
        if s > g["s"]:
            g.update(src=src, cur=cur[r], s=s)
    ranked = sorted((g for g in groups.values() if g["n"] >= PREREQ_MIN_MATCHES), key=lambda g: -g["score"])[:PREREQ_MAX]
    if not ranked:
        return {"video_id": video_id, "items": []}
    listing = "\n".join(f"{k + 1}. [이 영상의 구간] {g['cur']['text'][:220]}\n   [앞 주차 자료의 구간] {g['src']['text'][:220]}" for k, g in enumerate(ranked))
    names = None
    try:
        arr = _json(_chat([{"role": "user", "content": f"{PREREQ_PROMPT}\n{listing}"}], 500, llm), "array")
        if isinstance(arr, list) and len(arr) == len(ranked) and all(isinstance(x, dict) and str(x.get("name", "")).strip() for x in arr):
            names = [(str(x["name"]).strip()[:20], str(x.get("why", "")).strip()[:70]) for x in arr]
    except Exception:
        names = None
    if names is None:
        out = {"video_id": video_id, "items": [], "_store": False}                      # 이름을 못 붙였으면 보여 주지 않고 다음에 다시
        return out
    items = []
    for g, (name, why) in zip(ranked, names):
        s = g["src"]
        items.append({"name": name, "why": why, "where": f"{s['week']}주차 「{s['title']}」", "video_id": s["video_id"], "kind": s["kind"],
                      "page": s["page"], "start": s["start"]})
    return {"video_id": video_id, "items": items}
