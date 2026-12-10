"""학생의 복습·탐색 기능 (R14 챕터와 검색, R15 영상 후 단원 정리). 확인 퀴즈와 먼저 알면 좋은 개념(R16)은 11/25에 뺐다(핵심에 집중, plan 결정 로그).
원칙 (ADR-0030의 교훈): 모델은 영상마다 **한 번만** 부르고 결과를 저장한다(대본이 바뀌면 키가 달라져 새로 만든다). 검색은 모델 호출 없이 임베딩과 대본 글자 일치만 쓴다.
모델이 만든 글은 근거(대본) 밖의 숫자·영문 낱말이 들어 있으면 그 문장을 뺀다(`verify`). 교수님이 강조한 곳은 `emphasis.py`가 후보를 찾고 모델은 고르기만 한다."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
import re

import numpy as np

from . import config, corpus, emphasis, gateway, mathtext, report, subtitles, verify

LEARN_VERSION = "10"
SUMMARY_VERSION = "18"         # 9: 핵심 용어 표시(**)와 한 줄 요약(headline). 10: 빈 10분 구간을 코드가 따로 채운다 (챕터 저장분은 그대로 둔다)  # 18: 필기노트 꼴 (개념 소제목 lv 0 + 들여 쓴 설명 lv 1, 예시 ex, 피드백 7차)
MAX_TRANSCRIPT_CHARS = 30000
CHUNK_CHARS = 380


class NoSpeech(LookupError):
    """이 영상에는 교수님 설명(받아쓴 대본)이 아직 없다."""


fmt = report.fmt          # 시각 표시(1시간을 넘으면 h:mm:ss)는 교수자 리포트와 같다


def _json(raw: str, kind: str = "object"):
    m = re.search(r"\{.*\}" if kind == "object" else r"\[.*\]", str(raw), re.S)
    if not m:
        raise ValueError("JSON이 없어요")
    return json.loads(m.group(0))


def _chat(messages, max_tokens, llm=None):
    return (llm or (lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens)))(messages, max_tokens=max_tokens)

def _chat_json(messages, max_tokens, llm=None, kind="object", tries=2):
    """모델 답을 JSON으로 읽는다. 따옴표가 어긋나거나 중간에 끊긴 답이 가끔 와서(요약 평가 중 1회 확인) 한 번 더 받는다. 다시 받을 때는 지시 끝에 한 줄을 붙여 같은 요청의 저장된 답이 돌아오지 않게 한다."""
    last = None
    for k in range(tries):
        msgs = messages if k == 0 else [{**m, "content": m["content"] + "\n(JSON 형식을 정확히 지켜 끝까지 답해라. 문자열 안에 큰따옴표를 쓰지 않는다.)"} if m is messages[-1] else m for m in messages]
        try:
            return _json(_chat(msgs, max_tokens, llm), kind)
        except ValueError as e:                                                        # JSON이 없거나 깨졌다 (JSONDecodeError도 ValueError)
            last = e
    raise last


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


def _snap(t, starts):
    """모델이 말한 시점을 가장 가까운 대본 청크 시작으로 맞춘다 (없는 시점을 지어내지 못하게)."""
    try:
        t = float(t)
    except (TypeError, ValueError):
        return None
    return min(starts, key=lambda s: abs(s - t))


def _grounded(text: str, pool_text: str, question: str = "") -> str:
    """근거(대본) 밖의 숫자·영문 낱말이 든 문장을 뺀 글. 다 빠지면 빈 글."""
    out, _ = verify.trim(mathtext.plain(text), [{"text": pool_text}], question)          # 수식 표기(LaTeX)는 글자로 옮긴 뒤에 본다: 표기의 명령(leq, dots)이 영문 낱말로 읽혀 그 줄이 빠진다 (ADR-0067)
    return out.strip()


# ---------------------------------------------------------------------------------------------------------------- 요약 (R15)
OVERVIEW_PROMPT = (
    "너는 대학 강의 조교다. 학생이 영상을 다 본 뒤 읽을 단원 정리의 머리말(한 줄 요약, 용어, 교수님의 강조)을 만든다. [대본]([분:초] 뒤가 교수님 말씀)에는 강의 흐름이, [슬라이드]에는 교재 내용이 있다(슬라이드는 없을 수 있다).\n"
    "또 [강조 후보]는 교수님이 「시험」「꼭」「중요한 건」처럼 학생에게 강조할 때 쓰는 말버릇이 든 문장이다. 이 가운데 교수님이 **학생에게 실제로 강조한 것만** 고른다 "
    "(그냥 식을 정리한다는 뜻의 「정리하면」, 질문을 던지는 「기억하세요?」, 교수님 자신의 이야기, 일반 서술은 뺀다. 확신이 없으면 고르지 않는다. 「뒤에서 다시 나와요」 같은 예고와 진행 안내도 뺀다. 하나도 없으면 빈 배열).\n"
    "규칙:\n"
    "- 표기 통일: 대본은 음성 인식이라 같은 개념이 다르게 적혀 있을 수 있다(예: 합병 정렬/병합 정렬). 같은 개념은 한 가지 이름으로만 쓴다. 슬라이드에 그 용어가 있으면 그 표기를 쓴다.\n"
    "- terms: 핵심 용어 최대 5개. ko는 한국어 용어, en은 교재에 영어가 있을 때만(없으면 빈 문자열), def는 한 줄 정의(40자 안팎, 「~하는 것」「~의 방법」처럼 명사로 끝내고 「~함」「~임」「~다」로 끝내지 않는다).\n"
    "- one_line: 영상 전체를 한 문장(40자 안팎, 명사형).\n"
    "- emphasis의 label은 그 후보 문장의 뜻을 학생이 바로 이해할 짧은 구(명사형, 60자 안쪽)로 풀어 쓰되 새 내용을 더하지 않는다. 「별표 표시하세요」「잘 들으세요」처럼 행동을 시키는 말뿐이면 그 말이 가리키는 앞 문장의 내용을 label로 쓴다.\n"
    "- 대본과 슬라이드에 없는 숫자와 영어 낱말은 쓰지 않는다.\n"
    "JSON 객체로만 답해: {\"one_line\": \"...\", \"terms\": [{\"ko\": \"...\", \"en\": \"...\", \"def\": \"...\"}], \"emphasis\": [{\"id\": 후보 번호, \"label\": \"...\"}]}\n"
)

NOTES_PROMPT = (
    "너는 대학 강의 조교다. 학생이 시험 전에 공부할 필기노트의 한 챕터를 쓴다. 아래 [대본]([분:초] 뒤가 교수님 말씀)은 이 챕터 구간이고, [슬라이드]는 관련 교재 쪽이다(없을 수 있다).\n"
    "필기노트는 줄을 늘어놓는 것이 아니라 개념마다 묶는다:\n"
    "- 소제목 줄(lv 0): 이 챕터에서 배우는 개념 하나의 이름(2~14자, 예: 「리스의 정의」「금융리스와 운용리스」). 챕터마다 2~3개. 설명이 한 줄뿐인 소제목은 만들지 않고 가까운 소제목에 합친다. 앞 챕터의 소제목과 같은 개념이면 새 소제목을 만들지 않는다.\n"
    "- 설명 줄(lv 1): 바로 위 소제목 아래 들여 쓰는 내용 2~3줄. 정의 → 조건·이유 → 식·절차 순서로 필요한 것만. 한 줄에 한 가지, 20~40자 개조식(명사나 「~함」「~됨」으로 끝, 문장으로 풀지 않음).\n"
    "- 예시는 설명 줄에 ex: true로 표시하고 내용만 쓴다(「예:」는 붙이지 않는다, 한 소제목에 많아야 하나).\n"
    "- 챕터 전체는 5~9줄. 시험에 나올 핵심만 남기고 곁가지 사례·반복 설명은 뺀다. 앞 챕터나 같은 챕터에서 이미 쓴 내용은 되풀이하지 않는다(강의가 반복해도 한 번만).\n"
    "- 핵심 용어(개념 이름)는 설명 줄에서 **용어** 처럼 별표 두 개로 감싼다(한 줄에 많아야 1개). 소제목에는 별표를 쓰지 않는다.\n"
    "- 식, 기호, 수치는 대본이나 슬라이드에 있는 것을 그대로 쓴다. 대본에서 다루지 않은 슬라이드 내용은 쓰지 않는다.\n"
    "- 대본은 음성 인식이라 같은 개념이 다르게 적혀 있을 수 있다. 같은 개념은 한 가지 이름으로만 쓴다(슬라이드의 표기 우선).\n"
    "- 도입·예고·잡담·진행 안내, 「교수님이 ~라고 했다」식, 「~해요」체는 쓰지 않는다. 쓸 내용이 없으면 빈 배열.\n"
    "- t는 그 내용을 교수님이 설명한 [분:초]를 초로 바꾼 값(소제목은 그 개념을 처음 설명한 때). 대본과 슬라이드에 없는 숫자와 영어 낱말은 쓰지 않는다.\n"
    "JSON 객체로만 답해: {\"notes\": [{\"t\": 초, \"lv\": 0, \"text\": \"소제목\"}, {\"t\": 초, \"lv\": 1, \"text\": \"설명\"}, {\"t\": 초, \"lv\": 1, \"ex\": true, \"text\": \"예시\"}]}\n"
)
NOTE_SLIDES = 4                  # 챕터마다 붙이는 관련 슬라이드 쪽 수


def _slides_near(video_id, vecs, db_path, k=NOTE_SLIDES):
    """챕터 구간의 뜻과 가장 닮은 교재 쪽 k개를 「[p쪽] 글」로. 이 영상에 교재가 없으면 같은 주제 교재의 앞부분."""
    loaded = corpus.load_video(video_id, db_path)
    if loaded is not None:
        chunks, mat = loaded
        idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide" and c.get("text")]
        if idx:
            sims = mat[idx] @ np.asarray(vecs).mean(axis=0)
            best = sorted(np.argsort(-sims)[:k].tolist())
            return "\n".join(f"[p{chunks[idx[j]]['page']}] {chunks[idx[j]]['text'][:600]}" for j in best)
    return _slides(video_id, db_path, limit=2400)


def _chapter_notes(video_id, groups, gvecs, pool, llm, db_path):
    """챕터마다 따로 모델을 불러(동시에) 필기노트를 받는다: 한 번에 영상 전체를 쓰게 하면 구간을 비우거나 목차처럼 짧아져서, 구간별로 나눠 모든 구간에 내용이 있게 한다."""
    def ask(k):
        g = groups[k]
        try:
            data = _chat_json([{"role": "user", "content": f"{NOTES_PROMPT}\n[대본 {fmt(g[0]['start'])}~{fmt(g[-1]['end'])}]\n{_transcript(g)}\n\n[슬라이드]\n{_slides_near(video_id, gvecs[k], db_path) or '(없음)'}"}], 1100, llm)
        except Exception:
            return []                                                                  # 못 쓴 챕터는 비운다 (지어내지 않는다)
        starts, out = [c["start"] for c in g], []
        for p in data.get("notes", []) if isinstance(data.get("notes"), list) else []:
            if not isinstance(p, dict):
                continue
            t, text = _snap(p.get("t"), starts), _grounded(str(p.get("text", "")).strip(), pool)
            if t is not None and text:
                lv = 0 if p.get("lv") == 0 else 1
                out.append({"t": t, "text": (text.replace("**", "") if lv == 0 else text)[:200], "lv": lv, **({"ex": True} if lv == 1 and p.get("ex") is True else {})})
        for k in range(1, len(out)):                                               # 설명 줄은 소제목보다 앞서지 않게 (순서대로 묶여 보이도록 시각을 맞춘다)
            if out[k]["t"] < out[k - 1]["t"]:
                out[k]["t"] = out[k - 1]["t"]
        return out
    with ThreadPoolExecutor(min(8, len(groups))) as ex:                              # 74분 강의의 챕터 9~14개를 두 번에 (분당 호출 한도 안)
        per = list(ex.map(ask, range(len(groups))))
    points, kept = [], []
    for lines in per:
        block = []
        for p in lines:
            if p["lv"] == 0:
                block.append(p); continue
            toks = _tokens(p["text"])
            if any(len(toks & k) / max(1, min(len(toks), len(k))) >= 0.7 for k in kept):          # 강의가 같은 말을 반복해 챕터마다 같은 노트가 나오면 앞의 것만 둔다
                continue
            kept.append(toks)
            block.append(p)
        points += [p for k, p in enumerate(block) if p["lv"] == 1 or (k + 1 < len(block) and block[k + 1]["lv"] == 1)]          # 설명이 다 빠진 소제목은 두지 않는다
    return points                                                                  # 챕터 순서 그대로 (소제목과 그 설명이 흩어지지 않게 시각으로 다시 늘어놓지 않는다)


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


def _slides(video_id: str, db_path=None, limit: int = 14000) -> str:
    """교재(슬라이드)의 글을 「[p쪽] 글」 줄로 이어 붙인다. 슬라이드가 없으면 빈 글."""
    loaded = corpus.load_video(video_id, db_path)
    mine = [c for c in (loaded[0] if loaded else []) if c["kind"] == "slide" and c.get("text")]
    out, total = [], 0
    for c in mine or corpus.sibling_slides(video_id, db_path):             # 이 영상에 교재가 없으면 같은 주제(이어지는 강의)의 교재를 쓴다
        if c["kind"] != "slide" or not c.get("text"):
            continue
        line = f"[p{c['page']}] {c['text'][:600]}"
        total += len(line) + 1
        if total > limit:
            break
        out.append(line)
    return "\n".join(out)


def _speech_or_slides(video_id: str, db_path=None):
    """대본이 있으면 (청크, False). 대본이 없어도 교재(슬라이드)가 있으면 ([], True): 교수자가 아무것도 하지 않아도 학생이 교재를 열면 단원 정리를 만들 수 있다. 둘 다 없으면 NoSpeech."""
    try:
        return _speech(video_id, db_path)[0], False
    except NoSpeech:
        if not _slides(video_id, db_path):
            raise
        return [], True


class NotCached(LookupError):
    """저장해 둔 결과만 달라고 했는데(cached_only) 아직 없다: 모델을 부르지 않는다."""


def _not_cached():
    raise NotCached()


_CONTROL = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")          # 모델이 「예)」 줄에 터미널 색 코드(ESC[31m)를 섞어 쓴 적이 있다: 화면·PDF에 글자로 찍혔다


def _tidy(data: dict) -> dict:
    """요약의 글에서 제어 문자를 빼고 수식 표기를 글자로 옮긴다 (이미 저장해 둔 요약도 내보낼 때 거른다: 다시 만들지 않는다). 용어의 영어 이름(en)은 그대로 둔다."""
    clean = lambda t: mathtext.plain(_CONTROL.sub("", t)) if isinstance(t, str) else t          # noqa: E731
    out = {**data, "headline": clean(data.get("headline"))}
    out["points"] = [{**p, "text": clean(p.get("text"))} for p in data.get("points") or []]
    if data.get("terms"):
        out["terms"] = [{k: (_CONTROL.sub("", v) if k == "en" and isinstance(v, str) else clean(v)) for k, v in t.items()} for t in data["terms"]]
    return out


def summary(video_id: str, *, llm=None, db_path=None, cached_only: bool = False) -> dict:
    """영상 후 요약. {points: [{t, text, star}], emphasis: [{t, label, quote, cues}], candidates}. star는 교수님이 강조한 곳이 그 요약 구간에 들어 있다는 표시.
    대본이 없고 교재만 있으면 source가 "slides"이고 points의 t가 null이다 (시각 없이 교재 기준으로 만든다)."""
    _, slides_only = _speech_or_slides(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:summary:{SUMMARY_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}"
    if slides_only:                                       # 교재로만 만드는 요약은 쓴 교재의 글로 기억한다: 같은 교재를 쓰는 영상은 한 번만 만들고(낯선 번호로 매번 만들지 않게), 교재가 바뀌면 새로 만든다
        key = f"learn:summary:{SUMMARY_VERSION}:slides:{hashlib.sha1(_slides(video_id, db_path).encode()).hexdigest()[:16]}"
        return _tidy(report.cached(key, _not_cached if cached_only else (lambda: _make_summary_slides(video_id, llm, db_path)), use, db_path))
    chunks, vecs = _speech(video_id, db_path)
    return _tidy(report.cached(key, _not_cached if cached_only else (lambda: _make_summary(video_id, chunks, vecs, llm, db_path)), use, db_path))          # cached_only: 예전 북마크 펼치기·시연 예시 채우기는 새로 만들지 않는다 (크레딧)


SLIDES_SUMMARY_PROMPT = (
    "너는 대학 강의 조교다. 학생이 시험 전에 훑어 읽을 단원 정리 노트를 교재(슬라이드)로 만든다. 영상의 대본은 아직 없다.\n"
    "규칙:\n"
    "- 노트이지 슬라이드 옮기기가 아니다: 슬라이드의 개념 구조를 뼈대로 삼아 개념 자체를 쓴다. 표지·목차·과제 안내·잡담은 쓰지 않는다.\n"
    "- points: 필기노트처럼 슬라이드 순서대로, 개념마다 소제목 줄(lv 0, 개념 이름 2~14자)과 그 아래 들여 쓰는 설명 줄(lv 1) 1~3줄로 묶는다. 처음부터 끝까지 고르게 소제목 6~10개. 설명 줄은 정의 → 조건·이유 → 식·절차 순서로 필요한 것만, 20~40자 개조식(명사나 「~함」「~됨」으로 끝). 예시 줄은 ex: true. 「~해요」체는 쓰지 않는다. 식·기호는 슬라이드에 있는 그대로 쓴다.\n"
    "- 핵심 용어(개념 이름)는 **용어** 처럼 별표 두 개로 감싼다(항목마다 1~2개, 슬라이드에 있는 말만).\n"
    "- terms: points에서 풀어 쓰지 않은 핵심 용어만 최대 5개. ko는 한국어 용어, en은 슬라이드에 영어가 있을 때만(없으면 빈 문자열), def는 한 줄 정의(40자 안팎, 명사로 끝낸다).\n"
    "- one_line: 자료 전체를 한 문장(40자 안팎, 명사형).\n"
    "- 슬라이드에 없는 숫자와 영어 낱말은 쓰지 않는다. 같은 내용을 points와 terms에 되풀이하지 않는다.\n"
    "JSON 객체로만 답해: {\"one_line\": \"...\", \"points\": [{\"lv\": 0, \"text\": \"소제목\"}, {\"lv\": 1, \"text\": \"설명\"}], \"terms\": [{\"ko\": \"...\", \"en\": \"...\", \"def\": \"...\"}]}\n"
)


def _make_summary_slides(video_id, llm, db_path):
    slides = _slides(video_id, db_path)
    data = _chat_json([{"role": "user", "content": f"{SLIDES_SUMMARY_PROMPT}\n[슬라이드]\n{slides}"}], 3200, llm)
    points, seen = [], set()
    for p in data.get("points", []) if isinstance(data.get("points"), list) else []:
        text = _grounded(str(p.get("text", "") if isinstance(p, dict) else "").strip(), slides)
        if text and text not in seen:
            seen.add(text)
            lv = 0 if p.get("lv") == 0 else 1
            points.append({"t": None, "text": (text.replace("**", "") if lv == 0 else text)[:200], "lv": lv, **({"ex": True} if lv == 1 and p.get("ex") is True else {})})
    if len(points) < 3:
        raise ValueError("요약을 만들지 못했어요")
    terms = []
    for tm in data.get("terms", []) if isinstance(data.get("terms"), list) else []:
        if not isinstance(tm, dict):
            continue
        ko, en = str(tm.get("ko", "")).strip(), str(tm.get("en", "")).strip()
        df = _grounded(str(tm.get("def", "")).strip(), slides)
        if ko and df and len(ko) <= 24 and not any(x["ko"] == ko for x in terms):
            terms.append({"ko": ko, "en": en[:40], "def": df[:80]})
    one_line = data.get("one_line") if isinstance(data.get("one_line"), str) else data.get("headline")
    return {"video_id": video_id, "source": "slides", "headline": _grounded(str(one_line or "").strip(), slides)[:100], "points": points,
            "terms": terms[:5], "emphasis": [], "candidates": 0}


def _make_summary(video_id, chunks, vecs, llm, db_path):
    cands = emphasis.candidates(video_id, db_path)
    slides = _slides(video_id, db_path)
    listing = "\n".join(f"#{c['i']} [{fmt(c['t'])}] {c['text']}" for c in cands) or "(없음)"
    minutes = round((chunks[-1]["end"] - chunks[0]["start"]) / 60)
    overview = ([{"role": "user", "content": f"{OVERVIEW_PROMPT}\n[영상 길이] 약 {minutes}분 (대본은 {fmt(chunks[0]['start'])}부터 {fmt(chunks[-1]['end'])}까지)\n[대본]\n{_transcript(chunks)}\n\n[슬라이드]\n{slides or '(없음)'}\n\n[강조 후보]\n{listing}"}])
    side = ThreadPoolExecutor(1)                                           # 한 줄 요약·용어·강조(긴 대본)는 챕터 노트와 따로 놀아서 함께 부른다: 첫 단원 정리의 기다림이 그만큼 준다
    first = side.submit(_chat_json, overview, 1500, llm)
    pool = " ".join(c["text"] for c in chunks) + " " + slides
    edges = _chapter_edges(chunks, vecs)
    groups = [chunks[edges[k]:edges[k + 1]] for k in range(len(edges) - 1)]
    gvecs = [vecs[edges[k]:edges[k + 1]] for k in range(len(edges) - 1)]
    try:
        points = _chapter_notes(video_id, groups, gvecs, pool, llm, db_path)
        data = first.result()
    finally:
        side.shutdown(wait=False)
    if len(points) < 3:
        raise ValueError("요약을 만들지 못했어요")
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
    # 강조는 그 시각 이전에 시작한 마지막 노트 줄에 붙인다. 다음 줄이 곧(STAR_AHEAD초 안에) 시작하면 그 말은 다음 줄의 내용이므로 다음 줄에 붙인다 (첫 줄보다 앞의 강조는 첫 줄에 붙는다).
    assign_stars(points, chosen)
    terms = []
    for tm in data.get("terms", []) if isinstance(data.get("terms"), list) else []:
        if not isinstance(tm, dict):
            continue
        ko, en = str(tm.get("ko", "")).strip(), str(tm.get("en", "")).strip()
        df = _grounded(str(tm.get("def", "")).strip(), pool)
        if ko and df and len(ko) <= 24 and not any(x["ko"] == ko for x in terms):
            terms.append({"ko": ko, "en": en[:40], "def": df[:80]})
    one_line = data.get("one_line") if isinstance(data.get("one_line"), str) else data.get("headline")
    headline = _grounded(str(one_line or "").strip(), pool)[:100]
    return {"video_id": video_id, "headline": headline, "points": points, "terms": terms[:5], "emphasis": chosen, "candidates": len(cands)}


# ---------------------------------------------------------------------------------------------------------------- 챕터와 검색 (R14)
CHAPTER_MIN_SEC = 240            # 챕터 하나의 최소 길이
CHAPTER_TARGET_SEC = 480         # 평균적으로 8분에 챕터 하나
CHAPTER_MAX = 14


def _boundaries(vecs, n_chapters: int, min_gap: int) -> list[int]:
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
                  "대본은 음성 인식이라 같은 개념이 다르게 적혀 있을 수 있다(예: 합병 정렬/병합 정렬). 같은 개념은 모든 제목에서 한 가지 이름으로만 쓴다. 대본에 없는 개념은 쓰지 않는다. JSON 배열로만 답해:[\"제목1\", \"제목2\", ...] (챕터 수와 같은 개수).\n")


def chapters(video_id: str, *, llm=None, db_path=None, cached_only: bool = False) -> dict:
    """{chapters: [{t, title}]}. 뜻이 바뀌는 곳(임베딩)에서 나누고 제목만 모델이 붙인다 (영상당 한 번)."""
    chunks, vecs = _speech(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:chapters:{LEARN_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path, kind='speech')}"          # 대본만 본다: 강의자료가 올라와도 챕터 제목을 다시 만들지 않는다
    return report.cached(key, _not_cached if cached_only else (lambda: _make_chapters(video_id, chunks, vecs, llm)), use, db_path)


def chapter_titles(video_id: str, db_path=None) -> list[str]:
    """저장된 챕터 이름 (없으면 빈 목록, 모델을 부르지 않는다). 강의를 불러오지 않고 저장된 것만 읽는다:
    강의 목록의 이름을 지으려고 강의마다 대본과 벡터를 읽던 것 (목록이 리포트 화면의 첫 응답이다, 12/01)."""
    key = f"learn:chapters:{LEARN_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path, kind='speech')}"
    hit = report._store.get(key) if db_path is None else None
    if hit is None:
        stored = corpus.cache_get(key, db_path)
        try:
            hit = json.loads(stored) if stored else None
        except ValueError:
            hit = None
    return [c["title"] for c in (hit or {}).get("chapters") or [] if c.get("title")]


def _chapter_edges(chunks, vecs):
    """챕터 경계(청크 번호): 0, 뜻이 바뀌는 곳들, 끝. 챕터 목록과 필기노트의 구간 나눔이 같아야 해서 한 곳에 둔다."""
    n = len(chunks)
    dur = chunks[-1]["end"] - chunks[0]["start"]
    avg = dur / max(1, n)
    n_ch = max(1, min(CHAPTER_MAX, round(dur / CHAPTER_TARGET_SEC)))
    min_gap = max(2, round(CHAPTER_MIN_SEC / max(avg, 1)))
    cut = _boundaries(vecs, n_ch, min_gap) if n_ch > 1 and n >= 2 * min_gap else []
    return [0] + cut + [n]


def _make_chapters(video_id, chunks, vecs, llm):
    edges = _chapter_edges(chunks, vecs)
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
        exact, last_t = [], None
        for s in segs:
            if compact in re.sub(r"\s+", "", s["text"].lower()) and (last_t is None or s["start"] - last_t >= 20):
                exact.append(s); last_t = s["start"]
        if len(exact) > k:                                                              # 자주 나오는 낱말이면 앞부분의 k곳만 고르지 않고 영상 전체에서 고르게 고른다 (11/24: 리스 강의에서 「리스료」가 첫 16분에서만 나왔다)
            exact = [exact[round(i * (len(exact) - 1) / (k - 1))] for i in range(k)] if k > 1 else exact[:1]
        for s in exact:
            add(s["start"], s["text"], True)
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
