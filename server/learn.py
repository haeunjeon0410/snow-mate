"""학생의 복습·탐색 기능 (R14 챕터와 검색, R15 영상 후 요약과 확인퀴즈, R16 먼저 알면 좋은 개념).
원칙 (ADR-0030의 교훈): 모델은 영상마다 **한 번만** 부르고 결과를 저장한다(대본이 바뀌면 키가 달라져 새로 만든다). 검색은 모델 호출 없이 임베딩과 대본 글자 일치만 쓴다.
모델이 만든 글은 근거(대본) 밖의 숫자·영문 낱말이 들어 있으면 그 문장을 뺀다(`verify`). 교수님이 강조한 곳은 `emphasis.py`가 후보를 찾고 모델은 고르기만 한다."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
import os
import random
import re

import numpy as np

from . import config, corpus, emphasis, gateway, report, subtitles, verify

LEARN_VERSION = "10"
QUIZ_VERSION = "10"             # 퀴즈 문구 기준이 바뀌어(교수님 말 맞히기 → 개념 묻기) 퀴즈만 새로 만든다
SUMMARY_VERSION = "16"         # 9: 핵심 용어 표시(**)와 한 줄 요약(headline). 10: 빈 10분 구간을 코드가 따로 채운다 (챕터·퀴즈 저장분은 그대로 둔다)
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
    "규칙:\n"
    "- 목차가 아니라 공부할 내용이다: 이 챕터에서 배우는 개념을 필요한 만큼 순서대로 쓴다. 개념의 정의(무엇인가) → 이유·조건(왜, 언제) → 식·단계·절차 → 예시·결론. 해당하는 것만 쓰고 억지로 채우지 않는다. 3~5줄. 앞에서 이미 다룬 내용을 같은 말로 되풀이하지 않는다(강의가 반복해도 한 번만 쓴다).\n"
    "- 한 줄은 한 문장(50~90자, 길어지면 줄을 나눈다)이고 평서형(한다체)으로 끝낸다(예: 「재귀는 입력이 충분히 작으면 직접 풀고, 아니면 더 작은 입력으로 환원해 자기 자신을 이용한다.」). 문장 앞은 서술하고 끝만 「~하는 방법」「~라는 결론」「~의 관계」 같은 명사로 닫지 않는다. 「~해요」체, 「~함」「~임」, 「교수님이 ~라고 했다」식은 쓰지 않고 개념 자체를 쓴다.\n"
    "- 식, 기호, 수치는 대본이나 슬라이드에 있는 것을 그대로 쓴다. 대본에서 다루지 않은 슬라이드 내용은 쓰지 않는다.\n"
    "- 핵심 용어(개념 이름)는 **용어** 처럼 별표 두 개로 감싼다(한 줄에 1~2개).\n"
    "- 대본은 음성 인식이라 같은 개념이 다르게 적혀 있을 수 있다. 같은 개념은 한 가지 이름으로만 쓴다(슬라이드의 표기 우선).\n"
    "- 도입·예고·잡담·진행 안내는 쓰지 않는다. 쓸 내용이 없으면 빈 배열.\n"
    "- t는 그 내용을 교수님이 설명한 [분:초]를 초로 바꾼 값. 대본과 슬라이드에 없는 숫자와 영어 낱말은 쓰지 않는다.\n"
    "JSON 객체로만 답해: {\"notes\": [{\"t\": 초, \"text\": \"...\"}]}\n"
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
                out.append({"t": t, "text": text[:200]})
        return out
    with ThreadPoolExecutor(min(4, len(groups))) as ex:
        per = list(ex.map(ask, range(len(groups))))
    points, kept = [], []
    for lines in per:
        for p in lines:
            toks = _tokens(p["text"])
            if any(len(toks & k) / max(1, min(len(toks), len(k))) >= 0.7 for k in kept):          # 강의가 같은 말을 반복해 챕터마다 같은 노트가 나오면 앞의 것만 둔다
                continue
            kept.append(toks)
            points.append(p)
    points.sort(key=lambda p: p["t"])
    return points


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
    """대본이 있으면 (청크, False). 대본이 없어도 교재(슬라이드)가 있으면 ([], True): 교수자가 아무것도 하지 않아도 학생이 교재를 열면 정리·퀴즈를 만들 수 있다. 둘 다 없으면 NoSpeech."""
    try:
        return _speech(video_id, db_path)[0], False
    except NoSpeech:
        if not _slides(video_id, db_path):
            raise
        return [], True


def summary(video_id: str, *, llm=None, db_path=None) -> dict:
    """영상 후 요약. {points: [{t, text, star}], emphasis: [{t, label, quote, cues}], candidates}. star는 교수님이 강조한 곳이 그 요약 구간에 들어 있다는 표시.
    대본이 없고 교재만 있으면 source가 "slides"이고 points의 t가 null이다 (시각 없이 교재 기준으로 만든다)."""
    _, slides_only = _speech_or_slides(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:summary:{SUMMARY_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}"
    if slides_only:
        return report.cached(key, lambda: _make_summary_slides(video_id, llm, db_path), use, db_path)
    chunks, vecs = _speech(video_id, db_path)
    return report.cached(key, lambda: _make_summary(video_id, chunks, vecs, llm, db_path), use, db_path)


SLIDES_SUMMARY_PROMPT = (
    "너는 대학 강의 조교다. 학생이 시험 전에 훑어 읽을 단원 정리 노트를 교재(슬라이드)로 만든다. 영상의 대본은 아직 없다.\n"
    "규칙:\n"
    "- 노트이지 슬라이드 옮기기가 아니다: 슬라이드의 개념 구조를 뼈대로 삼아 개념 자체를 쓴다. 표지·목차·과제 안내·잡담은 쓰지 않는다.\n"
    "- points: 필기노트처럼 슬라이드 순서대로 개념의 정의 → 이유·조건 → 식·절차 → 예시·결론을 쓴다. 처음부터 끝까지 고르게 15~25개. 각 항목은 한 문장(60~100자)이고 평서형(한다체)으로 끝낸다. 문장 앞은 서술하고 끝만 「~하는 방법」「~라는 결론」 같은 명사로 닫지 않는다. 「~해요」체, 「~함」「~임」은 쓰지 않는다. 식·기호는 슬라이드에 있는 그대로 쓴다.\n"
    "- 핵심 용어(개념 이름)는 **용어** 처럼 별표 두 개로 감싼다(항목마다 1~2개, 슬라이드에 있는 말만).\n"
    "- terms: points에서 풀어 쓰지 않은 핵심 용어만 최대 5개. ko는 한국어 용어, en은 슬라이드에 영어가 있을 때만(없으면 빈 문자열), def는 한 줄 정의(40자 안팎, 명사로 끝낸다).\n"
    "- one_line: 자료 전체를 한 문장(40자 안팎, 명사형).\n"
    "- 슬라이드에 없는 숫자와 영어 낱말은 쓰지 않는다. 같은 내용을 points와 terms에 되풀이하지 않는다.\n"
    "JSON 객체로만 답해: {\"one_line\": \"...\", \"points\": [{\"text\": \"...\"}], \"terms\": [{\"ko\": \"...\", \"en\": \"...\", \"def\": \"...\"}]}\n"
)


def _make_summary_slides(video_id, llm, db_path):
    slides = _slides(video_id, db_path)
    data = _chat_json([{"role": "user", "content": f"{SLIDES_SUMMARY_PROMPT}\n[슬라이드]\n{slides}"}], 3200, llm)
    points, seen = [], set()
    for p in data.get("points", []) if isinstance(data.get("points"), list) else []:
        text = _grounded(str(p.get("text", "") if isinstance(p, dict) else "").strip(), slides)
        if text and text not in seen:
            seen.add(text)
            points.append({"t": None, "text": text[:200]})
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
    data = _chat_json([{"role": "user", "content": f"{OVERVIEW_PROMPT}\n[영상 길이] 약 {minutes}분 (대본은 {fmt(chunks[0]['start'])}부터 {fmt(chunks[-1]['end'])}까지)\n[대본]\n{_transcript(chunks)}\n\n[슬라이드]\n{slides or '(없음)'}\n\n[강조 후보]\n{listing}"}], 1500, llm)
    pool = " ".join(c["text"] for c in chunks) + " " + slides
    edges = _chapter_edges(chunks, vecs)
    groups = [chunks[edges[k]:edges[k + 1]] for k in range(len(edges) - 1)]
    gvecs = [vecs[edges[k]:edges[k + 1]] for k in range(len(edges) - 1)]
    points = _chapter_notes(video_id, groups, gvecs, pool, llm, db_path)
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


# ---------------------------------------------------------------------------------------------------------------- 확인퀴즈 (R15)
QUIZ_PROMPT = (
    "너는 대학 강의 조교다. 아래 대본과 슬라이드로, 학생이 단원 내용을 이해했는지 확인하는 객관식 문제를 5개 만든다. 교수님이 강조한 문장이 있으면 그 개념을 우선한다.\n"
    "출제 원칙: (1) 문제와 정답은 대본이나 슬라이드에 있는 내용으로만 만든다. (2) 문제만 보고 풀 수 있어야 한다: 필요한 조건은 문제 안에 쓰고, 「교수님이」「말씀」「강조」「영상에서」「대본」「슬라이드」「위 그림」 같은 말을 문제와 보기에 쓰지 않는다. "
    "(3) 외운 문장이 아니라 이해를 묻는다: 문제의 절반 이상은 「왜」「어떤 경우에」「무엇이 다른가」「원인과 결과」「적용」 유형으로 낸다. "
    "(4) 보기 4개는 서로 다른 내용이고 길이와 형태를 비슷하게 맞춘다. 정답이 가장 길거나 구체적이어서 티가 나지 않게 하고, 반대말 쌍(커진다/작아진다)으로 양자택일이 되게 하지 않는다. "
    "(5) 오답은 그럴듯해야 한다: 같은 범주의 다른 개념, 조건이나 수치를 바꾼 것, 원인과 결과를 뒤집은 것, 일부만 맞는 설명. (6) 한 개념에서 두 문제를 내지 않는다.\n"
    "필드: q 문제, choices 보기 4개, answer 정답 보기 번호(0~3, 위치를 고르게), concept 이 문제가 확인하는 개념 이름(12자 안쪽 명사구), "
    "choice_notes 보기 순서대로 4개: 맞는 보기는 「O. 」, 틀린 보기는 「X. 」로 시작하고 이유를 짧은 구 한 줄(40자 안팎)로 쓴다. 틀린 보기는 어느 부분이 어떻게 틀렸는지와 바른 내용을 쓴다. 보기를 번호나 알파벳으로 부르지 않는다. "
    "evidence 정답의 근거가 된 대본 문장을 「」 안에 글자 그대로 옮긴 것(대본에 없으면 빈 문자열), t 근거가 나온 [분:초]를 초로 바꾼 값, emphasized 강조한 개념이면 true.\n"
    "문체: 「~해요」체와 부드러운 말투를 쓰지 않는다. 대본과 슬라이드에 없는 숫자와 영어 낱말은 쓰지 않는다. 어려운 문제와 쉬운 문제를 섞는다.\n"
    "JSON 객체로만 답해: {\"quiz\": [{\"q\": \"...\", \"choices\": [\"...\", \"...\", \"...\", \"...\"], \"answer\": 정답 번호, \"concept\": \"...\", \"choice_notes\": [\"O. ...\", \"X. ...\", \"X. ...\", \"X. ...\"], \"evidence\": \"「...」\", \"t\": 초, \"emphasized\": true 또는 false}]}\n"
)


def quiz(video_id: str, *, llm=None, db_path=None) -> dict:
    """확인퀴즈. 대본이 없고 교재만 있으면 교재로 내고 문제의 t(장면)가 null이다."""
    chunks, slides_only = _speech_or_slides(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:quiz:{QUIZ_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}"
    return report.cached(key, lambda: _make_quiz(video_id, chunks, llm, db_path), use, db_path)


SLIDES_ONLY_NOTE = "영상의 대본은 아직 없다. [슬라이드]만으로 출제한다. evidence는 슬라이드 문장을 글자 그대로 옮기고, t는 0으로 쓴다. 「교수님」「영상」은 문제에 쓰지 않는다.\n"


def _make_quiz(video_id, chunks, llm, db_path):
    slides_only = not chunks
    cands = [] if slides_only else emphasis.candidates(video_id, db_path)
    listing = "\n".join(f"[{fmt(c['t'])}] {c['text']}" for c in cands) or "(없음)"
    slides = _slides(video_id, db_path)
    head = SLIDES_ONLY_NOTE if slides_only else ""
    data = _chat_json([{"role": "user", "content": f"{QUIZ_PROMPT}{head}\n[대본]\n{_transcript(chunks) if chunks else '(없음)'}\n\n[슬라이드]\n{slides or '(없음)'}\n\n[교수님이 강조한 말버릇이 든 문장]\n{listing}"}], 3200, llm)
    starts = [c["start"] for c in chunks]
    pool = " ".join(c["text"] for c in chunks) + " " + slides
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
        evidence = str(it.get("evidence") or it.get("why") or "").strip()
        if _grounded(q, pool) != q or _grounded(ch[ans], pool) != ch[ans]:                   # 문제나 정답에 근거 밖 낱말이 있으면 그 문제는 버린다
            continue
        notes = it.get("choice_notes")
        if isinstance(notes, list) and len(notes) == 4 and all(isinstance(x, str) and x.strip()[:2] in ("O.", "X.") for x in notes) \
                and notes[ans].strip().startswith("O.") and sum(x.strip().startswith("O.") for x in notes) == 1:
            notes = [_grounded(x.strip(), pool)[:90] for x in notes]
            if not all(notes):
                notes = None
        else:
            notes = None                                                                     # 해설 형식이 어긋나면 보기별 해설 없이 문제만 낸다
        order = list(range(4))
        random.Random(f"{video_id}:{n}").shuffle(order)                                      # 정답 자리가 한쪽에 몰리지 않게 섞는다 (결과는 영상마다 같다)
        pos = order.index(ans)
        why = re.sub(r"^[OX]\.\s*", "", notes[ans]) if notes else _grounded(evidence, pool)
        items.append({"q": q[:140], "choices": [ch[i] for i in order], "answer": pos, "notes": [notes[i] for i in order] if notes else None,
                      "concept": _grounded(str(it.get("concept", "")).strip(), pool)[:24], "why": why[:160],
                      "t": None if slides_only else _locate(evidence, chunks, _snap(it.get("t"), starts)), "emphasized": bool(it.get("emphasized")) and not slides_only})
    if len(items) < 3:
        raise ValueError("문제를 충분히 만들지 못했어요")
    return {"video_id": video_id, "items": items[:6]}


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


def chapters(video_id: str, *, llm=None, db_path=None) -> dict:
    """{chapters: [{t, title}]}. 뜻이 바뀌는 곳(임베딩)에서 나누고 제목만 모델이 붙인다 (영상당 한 번)."""
    chunks, vecs = _speech(video_id, db_path)
    use = llm is None and db_path is None
    key = f"learn:chapters:{LEARN_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path, kind='speech')}"          # 대본만 본다: 강의자료가 올라와도 챕터 제목을 다시 만들지 않는다
    return report.cached(key, lambda: _make_chapters(video_id, chunks, vecs, llm), use, db_path)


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


# ---------------------------------------------------------------------------------------------------------------- 먼저 알면 좋은 개념 (R16)
PREREQ_MIN_MATCHES = 2          # 앞 주차의 한 자료와 이만큼 이상 닮은 구간이 있어야 「기대는 개념」으로 본다
PREREQ_MAX = 3
PREREQ_VERSION = "2"          # 2: 모델이 「이 구간을 이해하는 데 정말 필요한가」도 판단해 아니면 뺀다 (11/24 리스 강의에 17장 과제 풀이의 「가득조건 충족수량」이 떴다)
PREREQ_PROMPT = ("학생이 이 영상을 보기 전에, 앞 주차에서 배운 내용이 기억나지 않을 때 다시 떠올릴 수 있게 선행 개념을 정리한다. 아래 각 항목은 [이 영상의 구간]과 [앞 주차 자료]가 닮은 쌍이다. "
                 "항목마다 name(14자 안쪽 명사구)과 recap(그 개념의 핵심 1~3줄: 정의, 구성, 핵심 규칙)을 쓴다. recap은 [앞 주차 자료]에 있는 내용만 쓰고, 한 줄은 40자 안팎의 짧은 구로 명사(~하는 것, ~의 방법)로 끝내고 「~함」「~임」「~다」로 끝내지 않는다. "
                 "이 영상의 구간은 어떤 개념인지 고르는 데만 쓰고 recap에는 쓰지 않는다. 단원이나 목차를 소개하지 않고 개념 자체를 설명한다.\n"
                 "needed는 [이 영상의 구간]을 이해하려면 [앞 주차 자료]의 그 개념을 실제로 알아야 할 때만 true다. 계산 모양이나 낱말만 비슷하고 주제가 다르면(예: 리스 강의와 주식보상의 가득조건) false.\n"
                 "JSON 배열로만 답해: [{\"name\": \"개념 이름\", \"recap\": [\"핵심 한 줄\", \"핵심 한 줄\"], \"needed\": true}] (항목 수와 같은 개수, 같은 순서).\n")


def prereq(video_id: str, *, llm=None, db_path=None) -> dict:
    """{items: [{name, recap(앞 주차 자료로 그 개념을 다시 떠올리는 1~3줄), where, video_id, kind, page, start}]}. 이 영상의 구간과 닮은 내용이 앞 주차(같은 강좌, 더 작은 주차) 자료에 있으면 그것을 보여 준다."""
    meta = corpus.get_meta(video_id, db_path)
    if not meta["course"] or meta["week"] is None:
        return {"video_id": video_id, "items": []}
    loaded = corpus.load_video(video_id, db_path)
    allc = corpus.load_course_all(meta["course"], db_path)
    if loaded is None or allc is None:
        return {"video_id": video_id, "items": []}
    use = llm is None and db_path is None
    earlier = hashlib.sha1("|".join(f"{c['video_id']}:{c['kind']}:{c['page']}:{c['start']}" for c in allc[0]
                                    if c["video_id"] != video_id and c["week"] is not None and c["week"] < meta["week"]).encode()).hexdigest()[:12]
    key = f"learn:prereq:{LEARN_VERSION}.{PREREQ_VERSION}:{video_id}:{corpus.chunk_version(video_id, db_path)}:{earlier}"          # 앞 주차 자료만 본다: 같은 강좌의 뒤 주차 PDF가 올라올 때마다 모델을 다시 부르지 않게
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
    listing = "\n".join(f"{k + 1}. [이 영상의 구간] {g['cur']['text'][:220]}\n   [앞 주차 자료] {g['src']['text'][:700]}" for k, g in enumerate(ranked))
    names = None
    try:
        arr = _json(_chat([{"role": "user", "content": f"{PREREQ_PROMPT}\n{listing}"}], 900, llm), "array")
        if isinstance(arr, list) and len(arr) == len(ranked) and all(isinstance(x, dict) and str(x.get("name", "")).strip() for x in arr):
            names = []
            for g, x in zip(ranked, arr):
                lines = [_grounded(str(r).strip(), g["src"]["text"]) for r in (x.get("recap") if isinstance(x.get("recap"), list) else [])[:3]]
                names.append((str(x["name"]).strip()[:20], [] if x.get("needed") is False else [ln[:70] for ln in lines if ln]))          # 필요 없다고 본 개념은 recap을 비워 아래에서 뺀다
    except Exception:
        names = None
    if names is None:
        out = {"video_id": video_id, "items": [], "_store": False}                      # 이름을 못 붙였으면 보여 주지 않고 다음에 다시
        return out
    items, seen = [], []
    for g, (name, recap) in zip(ranked, names):
        s = g["src"]
        if not recap:                                                                   # 앞 주차 자료로 설명할 수 없거나 이 영상에 필요 없는 개념은 뺀다
            continue
        key = re.sub(r"\s+", "", name)
        if any(len(os.path.commonprefix([key, k])) >= min(4, len(key), len(k)) for k in seen):          # 같은 개념이 두 자료(영상과 그 슬라이드, 1주차와 4주차)에서 이름만 조금 달리 와도 한 번만: 띄어쓰기를 뺀 이름의 앞 4글자가 같으면 같은 개념으로 본다 (앞 순위만 남긴다)
            continue
        seen.append(key)
        items.append({"name": name, "recap": recap, "where": f"{s['week']}주차 「{s['title']}」", "video_id": s["video_id"], "kind": s["kind"],
                      "page": s["page"], "start": s["start"]})
    return {"video_id": video_id, "items": items}
