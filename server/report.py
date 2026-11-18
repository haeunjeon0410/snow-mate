"""교수자용 글: 주간 리포트(T44), 개선 제안(T45), 보충자료 초안(T46), 대면 수업 준비(T47, 리포트의 한 섹션). spec 11.3~11.6.
원칙: 숫자는 집계 코드(server/insights.py)가 만든다. 모델은 집계 결과(JSON)만 받아 문장을 쓰고, 모델이 쓴 문장에
집계에 없는 숫자가 들어 있으면 버리고 코드가 만든 문장으로 대신한다 (V8). 질문 수는 이해 부족의 확정 지표가 아니라 점검 신호다."""
import hashlib
import json
import re
import threading

from . import config, corpus, gateway, insights as ins
from .retrieve import retrieve

SIGNAL_NOTE = "질문 수는 이해 부족을 확정하는 지표가 아니라 참고용 신호입니다."


def fmt(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def window(a: float, b: float) -> str:
    return f"{fmt(a)}~{fmt(b)}"


def aggregate(data: dict) -> dict:
    """모델에 줄 집계 요약. 건수와 구간은 모두 insights가 센 값이다."""
    top = sorted(data["heatmap"], key=lambda b: -b["count"])[:3]
    return {
        "질문 수": data["total"], "강의에서 답을 찾은 질문": data["answered"], "답을 못 찾은 질문": data["insufficient"], "Q&A에 남긴 질문": data["forwarded"],
        "질문이 몰린 구간": [{"구간": window(b["start"], b["start"] + data["bin_sec"]), "건수": b["count"]} for b in top],
        "주제": [{"이름": c["label"], "건수": c["size"], "비율(%)": round(c["share"] * 100), "구간": window(c["t_min"], c["t_max"]),
                "답을 못 찾은 건수": c["unanswered"], "대표 질문": c["representative"]} for c in data["clusters"][:6]],           # 큰 주제 여섯 개까지 (작은 과목은 한 건짜리도 들어간다)
    }


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


def _walk_strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, list):
        for i in x:
            yield from _walk_strings(i)
    elif isinstance(x, dict):
        for v in x.values():
            yield from _walk_strings(v)


def numbers_ok(generated, allowed: set[str]) -> bool:
    """모델이 쓴 모든 문장의 숫자가 집계에 나온 숫자인가."""
    return all(_numbers(s) <= allowed for s in _walk_strings(generated))


REPORT_PROMPT = (
    "너는 교수님의 강의를 돕는 조교다. 아래는 한 강의 영상에서 학생들이 한 질문을 코드가 집계한 결과(JSON)다. 이 결과만 근거로 교수님께 드릴 주간 정리의 문장을 써라.\n"
    "말투 규칙(중요): 교수님은 이 분야의 전문가시다. 가르치거나 지시하지 말고, 관찰한 것과 필요하시면 참고하실 점을 정중하게 알려 드리는 조수의 말투로 쓴다. '~하세요', '~해야 합니다', '~하도록 안내하세요', '~이 필요합니다' 같은 지시·평가 표현은 쓰지 않는다. '~가 많았습니다', '~로 보입니다', '~참고하실 수 있습니다', '~가능해 보입니다'처럼 쓴다. 질문 수가 많은 것은 이해 부족의 확정이 아니라 참고용 신호라는 태도로 쓴다.\n"
    "내용 규칙: 숫자는 주어진 값만 그대로 쓰고 새로 계산하거나 지어내지 마라. 문장은 짧게, 한 줄에 하나씩.\n"
    "JSON 객체로만 답해: {\"summary\": \"1~2문장 요약\", \"repeated\": [\"주제 순서대로 한 줄씩, 주제마다 어떤 점이 반복해서 나왔는지\"], \"review\": [\"복습 안내에 참고하실 수 있는 점 2~3개\"], \"prep\": {\"concepts\": [\"대면 수업에서 다루실 만한 개념 3개(짧은 명사구)\"], \"discussion\": [\"토의 질문 후보 3개\"]}}\n"
    "집계 결과:\n"
)


def template_text(agg: dict) -> dict:
    """모델을 쓸 수 없거나 숫자가 어긋났을 때 코드가 만드는 문장."""
    topics = agg["주제"]
    best = topics[0] if topics else None
    summary = (f"이번 영상에서 질문이 {agg['질문 수']}건 있었고, 가장 많이 나온 주제는 '{best['이름']}'({best['건수']}건)입니다." if best
               else f"이번 영상에서 질문이 {agg['질문 수']}건 있었습니다.")
    return {"summary": summary,
            "repeated": [f"'{t['이름']}' 관련 질문이 {t['건수']}건 나왔습니다 ({t['구간']})." for t in topics],
            "review": [f"'{t['이름']}'은 학생들이 반복해서 질문한 부분입니다. 복습 안내에 참고하실 수 있습니다." for t in topics[:3]],
            "prep": {"concepts": [t["이름"] for t in topics[:3]], "discussion": [f"'{t['이름']}'에서 헷갈린 점을 서로 설명해 보는 활동도 가능해 보입니다." for t in topics[:3]]}}


def _clean(gen: dict, agg: dict) -> dict:
    out = template_text(agg)
    if isinstance(gen.get("summary"), str) and gen["summary"].strip():
        out["summary"] = gen["summary"].strip()
    if isinstance(gen.get("repeated"), list) and gen["repeated"]:
        out["repeated"] = [str(x).strip() for x in gen["repeated"]][: max(len(agg["주제"]), 1)]
    if isinstance(gen.get("review"), list) and gen["review"]:
        out["review"] = [str(x).strip() for x in gen["review"]][:4]
    prep = gen.get("prep") if isinstance(gen.get("prep"), dict) else {}
    for k in ("concepts", "discussion"):
        if isinstance(prep.get(k), list) and prep[k]:
            out["prep"][k] = [str(x).strip() for x in prep[k]][:4]
    return out


_report_cache: dict[str, dict] = {}        # 집계가 같으면 모델을 다시 부르지 않는다: 메모리와 DB(서버를 다시 켜도 남음)에 둔다
_store: dict[str, dict] = {}
_flight: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def _chat(messages, max_tokens, llm=None):
    return (llm or (lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens, model=config.INSIGHT_MODEL)))(messages, max_tokens=max_tokens)


def cached(key: str, make, use=True, db_path=None):
    """key의 결과를 메모리 → DB → 계산 순으로. 같은 계산이 동시에 오면 한 번만 한다. use=False면 저장하지 않는다(시험이 부품을 넣은 경우)."""
    if not use:
        return make()
    if key in _store:
        return _store[key]
    with _guard:
        lock = _flight.setdefault(key, threading.Lock())
    with lock:
        if key not in _store:
            stored = corpus.cache_get(key, db_path)
            out = json.loads(stored) if stored else None
            if out is None:
                out = make()
                if out.get("_store", True):
                    corpus.cache_put(key, json.dumps(out, ensure_ascii=False), db_path)
            if len(_store) > 300:
                _store.clear()
            _store[key] = out
    return _store[key]


def report(video_id: str, *, embedder=None, llm=None, db_path=None) -> dict:
    data = ins.insights(video_id, embedder=embedder, llm=llm, db_path=db_path)
    agg = aggregate(data)
    use = not (llm or embedder or db_path)
    key = "report:" + ins.PROMPT_VERSION + ":" + hashlib.sha1(f"{video_id}:{json.dumps(agg, ensure_ascii=False, sort_keys=True)}".encode()).hexdigest()
    return cached(key, lambda: _make_report(video_id, data, agg, llm), use)


def _make_report(video_id, data, agg, llm):
    allowed = _numbers(json.dumps(agg, ensure_ascii=False))
    text, source = template_text(agg), "template"
    if data["clusters"]:
        for attempt in range(2):
            try:
                raw = _chat([{"role": "user", "content": REPORT_PROMPT + json.dumps(agg, ensure_ascii=False)}], 900, llm)
                gen = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            except Exception:
                continue
            if numbers_ok(gen, allowed):
                text, source = _clean(gen, agg), "model"
                break
    out = {"video_id": video_id, "numbers": agg, "text": text, "text_source": source, "synthetic": data["synthetic"],
           "note": SIGNAL_NOTE, "markdown": to_markdown(agg, text, data["synthetic"])}
    out["_store"] = source == "model"             # 모델이 못 쓴 글(대체 문장)은 저장하지 않는다: 다음에 다시 시도
    return out


def to_markdown(agg: dict, text: dict, synthetic: bool) -> str:
    L = ["# 학생 이해 피드백 주간 리포트", ""]
    if synthetic:
        L += ["> 시연용 가상 질문 데이터가 포함되어 있습니다.", ""]
    L += [text["summary"], "", f"- 받은 질문 {agg['질문 수']}건 (강의에서 답을 찾은 질문 {agg['강의에서 답을 찾은 질문']}건, 못 찾은 질문 {agg['답을 못 찾은 질문']}건)",
          f"- Q&A에 남긴 질문 {agg['Q&A에 남긴 질문']}건", ""]
    if agg["질문이 몰린 구간"]:
        L += ["## 질문이 몰린 구간"] + [f"- {b['구간']} · {b['건수']}건" for b in agg["질문이 몰린 구간"]] + [""]
    if agg["주제"]:
        L += ["## 자주 나온 질문 주제"]
        for t, line in zip(agg["주제"], text["repeated"] + [""] * len(agg["주제"])):
            L.append(f"- **{t['이름']}** ({t['건수']}건, {t['비율(%)']}%, {t['구간']}) {line}".rstrip())
        L.append("")
    L += ["## 복습 안내에 참고하실 점"] + [f"- {x}" for x in text["review"]] + [""]
    L += ["## 대면 수업에 참고하실 점", "", "다루실 만한 개념"] + [f"- {x}" for x in text["prep"]["concepts"]] + ["", "토의 질문 후보"] + [f"- {x}" for x in text["prep"]["discussion"]] + ["", f"_{SIGNAL_NOTE}_"]
    return "\n".join(L)


def suggestions(video_id: str, *, embedder=None, llm=None, db_path=None, top_n: int = 3) -> dict:
    """질문이 몰린 구간마다 '보충 설명을 권장' 제안. 구간과 건수는 집계, 관련 쪽은 그 구간 주제의 대표 질문으로 강의자료를 검색해 붙인다."""
    use = not (llm or embedder or db_path)
    key = f"sugg:{ins.PROMPT_VERSION}:{ins.cache_key(video_id, db_path)}:{corpus.chunk_version(video_id, db_path)}:{top_n}"
    return cached(key, lambda: _make_suggestions(video_id, embedder, llm, db_path, top_n), use)


def _make_suggestions(video_id, embedder, llm, db_path, top_n):
    data = ins.insights(video_id, embedder=embedder, llm=llm, db_path=db_path)
    loaded = corpus.load_video(video_id, db_path)
    embed = embedder or gateway.embed
    plan = []
    for b in sorted(data["heatmap"], key=lambda b: -b["count"])[:top_n]:
        lo, hi = b["start"], b["start"] + data["bin_sec"]
        topics = sorted((c for c in data["clusters"] if c["bins"].get(lo, 0)), key=lambda c: -c["bins"][lo])        # 그 구간에서 실제로 많이 나온 주제 순
        plan.append((b, lo, hi, topics))
    reps = [p[3][0]["representative"] for p in plan if loaded and p[3]]
    vecs = iter(embed(reps)) if reps else iter(())                  # 구간마다 따로 부르지 않고 대표 질문을 한 번에 임베딩한다
    items = []
    for b, lo, hi, topics in plan:
        pages = []
        if loaded and topics:                              # 그 구간에서 가장 많은 주제의 대표 질문으로 강의자료를 찾는다
            chunks, mat = loaded
            r = retrieve(chunks, mat, next(vecs), lo)
            pages = [h["page"] for h in sorted((h for h in r["hits"] if h["kind"] == "slide"), key=lambda h: -h["score"])][:2]
        names = " · ".join(t["label"] for t in topics[:2]) or "여러 주제"
        sentence = f"{window(lo, hi)} 구간에서 질문이 {b['count']}건 나왔습니다({names}). 이 구간 설명을 다시 살펴보실 때 참고하실 수 있습니다."
        if pages:
            sentence += f" 관련 강의자료는 {', '.join(f'{p}쪽' for p in pages)}입니다."
        items.append({"window": window(lo, hi), "count": b["count"], "topics": [t["label"] for t in topics[:3]], "pages": pages, "sentence": sentence})
    return {"video_id": video_id, "items": items, "note": SIGNAL_NOTE, "synthetic": data["synthetic"]}


SUPPLEMENT_PROMPT = (
    "너는 대학 강의 조교다. 학생들이 아래 주제에서 자주 막혔다. 교수자가 검토해서 쓸 **보충자료 초안**을 써라. 아래 [근거]에 있는 내용만 쓰고, "
    "근거에 없는 것은 지어내지 마라. 쉬운 존댓말, 마크다운 기호 없이 평범한 문장으로.\n"
    "JSON 객체로만 답해: {\"concept\": \"개념 요약 3~4문장\", \"easy\": \"쉬운 설명 3~4문장\", \"example\": \"예시 2~3문장\", "
    "\"confusing\": [\"자주 헷갈리는 점 2~3개\"]}\n"
)


def supplement(video_id: str, label: str, *, embedder=None, llm=None, db_path=None) -> dict:
    data = ins.insights(video_id, embedder=embedder, llm=llm, db_path=db_path)
    cluster = next((c for c in data["clusters"] if c["label"] == label), None)
    if cluster is None:
        raise LookupError(label)
    use = not (llm or embedder or db_path)
    key = "supp:" + ins.PROMPT_VERSION + ":" + hashlib.sha1(f"{video_id}|{label}|{cluster['examples']}|{cluster['size']}|{corpus.chunk_version(video_id, db_path)}".encode()).hexdigest()
    return cached(key, lambda: _make_supplement(video_id, cluster, embedder, llm, db_path), use)


def _make_supplement(video_id, cluster, embedder, llm, db_path):
    loaded = corpus.load_video(video_id, db_path)
    evidence = []
    if loaded:
        chunks, mat = loaded
        r = retrieve(chunks, mat, (embedder or gateway.embed)([cluster["representative"]])[0], cluster["t_median"])
        evidence = sorted(r["hits"], key=lambda h: -h["score"])[:4]
    ev_text = "\n".join(f"[{i}] ({('슬라이드 ' + str(h['page']) + '쪽') if h['kind'] == 'slide' else '교수님 설명 ' + fmt(h['start'])}) {h['text']}" for i, h in enumerate(evidence, 1))
    qs = "\n".join(f"- {q}" for q in cluster["examples"])
    prompt = f"{SUPPLEMENT_PROMPT}주제: {cluster['label']}\n학생 질문:\n{qs}\n[근거]\n{ev_text}"
    draft = {"concept": "", "easy": "", "example": "", "confusing": []}
    try:
        raw = _chat([{"role": "user", "content": prompt}], 900, llm)
        gen = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        draft = {"concept": str(gen.get("concept", "")).strip(), "easy": str(gen.get("easy", "")).strip(),
                 "example": str(gen.get("example", "")).strip(), "confusing": [str(x).strip() for x in gen.get("confusing", [])][:4]}
    except Exception:
        pass
    return {"label": cluster["label"], "size": cluster["size"], "questions": cluster["examples"],
            "evidence": [{"label": f"{h['page']}쪽" if h["kind"] == "slide" else fmt(h["start"]), "text": h["text"][:160]} for h in evidence],
            "draft": draft, "ok": bool(draft["concept"]), "notice": "검토용 초안입니다. 필요하신 부분만 골라 활용하실 수 있습니다.", "_store": bool(draft["concept"])}


_timers: dict[str, threading.Timer] = {}


def warm(video_id: str) -> None:
    """교수자가 화면을 열기 전에 미리 계산해 둔다(묶음, 리포트, 제안). 실패해도 조용히 넘어간다."""
    try:
        data = ins.insights(video_id)
        jobs = [threading.Thread(target=lambda: report(video_id)), threading.Thread(target=lambda: suggestions(video_id))]
        for c in data["clusters"][:3]:                           # 많이 나온 주제 셋의 보충자료 초안도 (누르면 바로 나오게). 서로 기다릴 필요가 없어 동시에 만든다
            jobs.append(threading.Thread(target=lambda label=c["label"]: _quiet(supplement, video_id, label)))
        [j.start() for j in jobs]
        [j.join() for j in jobs]
    except Exception:
        pass


def _quiet(fn, *a):
    try:
        fn(*a)
    except Exception:
        pass


def warm_later(video_id: str, delay: float = 30.0) -> None:
    """질문이 들어온 뒤 delay초 동안 새 질문이 없으면 미리 계산한다 (질문이 연달아 올 때 매번 계산하지 않게 미룬다)."""
    with _guard:
        old = _timers.pop(video_id, None)
        if old:
            old.cancel()
        t = threading.Timer(delay, warm, args=(video_id,))
        t.daemon = True
        _timers[video_id] = t
        t.start()
