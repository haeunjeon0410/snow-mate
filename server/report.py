"""교수자용 글: 주간 리포트(T44), 개선 제안(T45), 대면 수업 준비(T47, 리포트의 한 섹션). spec 11.3~11.6.
원칙: 숫자는 집계 코드(server/insights.py)가 만든다. 모델은 집계 결과(JSON)만 받아 문장을 쓰고, 모델이 쓴 문장에
집계에 없는 숫자가 들어 있으면 버리고 코드가 만든 문장으로 대신한다 (V8). 질문 수는 이해도가 아니라 학습 요구의 신호다(ADR-0050)."""
import hashlib
import json
import re
import threading
import time

from . import config, corpus, gateway, insights as ins
from .retrieve import retrieve



def fmt(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def window(a: float, b: float) -> str:
    return f"{fmt(a)}~{fmt(b)}"


def aggregate(data: dict) -> dict:
    """모델에 줄 집계 요약. 건수와 구간은 모두 insights가 센 값이다."""
    top = sorted(data["heatmap"], key=lambda b: -b["count"])[:3]
    return {
        "질문 수": data["total"], "강의에서 답을 찾은 질문": data["answered"], "강의 밖 질문(강의 자료에 없는 질문)": data["insufficient"], "Q&A에 남긴 질문": data["forwarded"],
        "질문이 몰린 구간": [{"구간": window(b["start"], b["start"] + data["bin_sec"]), "건수": b["count"]} for b in top],
        "주제": [{"이름": c["label"], "건수": c["size"], "비율(%)": round(c["share"] * 100), "구간": window(c["t_min"], c["t_max"]) if c.get("t_min") is not None else "",          # 강좌 홈 질문뿐인 주제는 영상 시점이 없다 (어디서 왔는지는 따로 밝히지 않는다, 하은 님 11/26)
                "강의 밖 질문 수": c["unanswered"], "대표 질문": c["representative"]} for c in data["clusters"][:6]],           # 큰 주제 여섯 개까지 (작은 과목은 한 건짜리도 들어간다)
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


REPORT_VERSION = "7"      # 리포트·개선 제안·보충자료의 문장 지시를 바꾸면 올린다: 저장된 글을 다시 만든다 (묶음 이름 등 다른 결과는 그대로)
REPORT_PROMPT = (
    "너는 강의 분석 도우미다. 아래는 한 강의 영상에서 학생들이 한 질문을 코드가 집계한 결과(JSON)다. 이 결과만 근거로 교수자가 한눈에 읽을 짧은 리포트 문장을 써라.\n"
    "말투 규칙(중요): 보고서의 합쇼체(~되었습니다, ~입니다, ~나타났습니다)로 쓴다. 군더더기 높임('~하실 수 있습니다', '참고하실 점')과 인사말, 조언·지시('~하세요')는 쓰지 않고 관찰한 사실만 쓴다. "
    "주어와 서술어를 갖춘 짧은 문장(한 문장에 한 가지 사실)으로, '~됨', '~함' 같은 명사형 종결은 쓰지 않는다. 문장마다 끝맺음이 같은 말로 반복되지 않게 한다.\n"
    "summary(한 줄 요약)는 **반드시 한 문장**으로 쓰고, 두 가지 사실을 '~했으며', '~고', '~는데' 같은 연결어미로 자연스럽게 이어서 쓴다. 한 문장 안에서 같은 서술어를 두 번 쓰지 않는다. 예: '질문 58건 중 42건이 강의 안에서 해결되었으며, 질문은 11:00~12:00 구간에 가장 많이 몰렸습니다.'\n"
    "내용 규칙: 숫자는 주어진 값만 그대로 쓰고 새로 계산하거나 지어내지 마라. 개수에는 '건' 같은 단위를 붙인다.\n"
    "JSON 객체로만 답해: {\"summary\": \"한 문장 요약\", \"repeated\": [\"주제 순서대로 한 줄씩, 주제마다 어떤 점이 반복해서 나왔는지\"], \"prep\": {\"concepts\": [\"수업에서 다룰 개념 3개(짧은 명사구)\"], \"discussion\": [\"토의 질문 후보 3개(합쇼체 의문문, 예: 재귀의 종료 조건은 무엇입니까?)\"]}}\n"
    "집계 결과:\n"
)

def template_text(agg: dict) -> dict:
    """모델을 쓸 수 없거나 숫자가 어긋났을 때 코드가 만드는 문장."""
    topics = agg["주제"]
    best = topics[0] if topics else None
    summary = f"질문 {agg['질문 수']}건 중 {agg['강의에서 답을 찾은 질문']}건은 강의 안에서 답을 찾았"
    summary += f"으며, 가장 많이 나온 주제는 '{best['이름']}'({best['건수']}건)입니다." if best else "습니다."
    return {"summary": summary,
            "repeated": [f"'{t['이름']}' {t['건수']}건 ({t['구간']})" for t in topics],
            "prep": {"concepts": [t["이름"] for t in topics[:3]], "discussion": [f"'{t['이름']}'에서 더 알고 싶은 점은 무엇입니까?" for t in topics[:3]]}}


def _clean(gen: dict, agg: dict) -> dict:
    out = template_text(agg)
    if isinstance(gen.get("summary"), str) and gen["summary"].strip():
        out["summary"] = gen["summary"].strip()
    if isinstance(gen.get("repeated"), list) and gen["repeated"]:
        out["repeated"] = [str(x).strip() for x in gen["repeated"]][: max(len(agg["주제"]), 1)]
    prep = gen.get("prep") if isinstance(gen.get("prep"), dict) else {}
    for k in ("concepts", "discussion"):
        if isinstance(prep.get(k), list) and prep[k]:
            out["prep"][k] = [str(x).strip() for x in prep[k]][:4]
    return out


_store: dict[str, dict] = {}
_soft: dict[str, tuple[float, object]] = {}      # 저장하지 않는 결과(모델이 일부 실패한 것)와 실패(예외)를 잠깐만 기억한다: 화면을 열 때마다 모델을 다시 부르지 않되, 조금 뒤에는 다시 시도한다
SOFT_TTL = 300.0
_flight: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def _chat(messages, max_tokens, llm=None):
    return (llm or (lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens, model=config.INSIGHT_MODEL)))(messages, max_tokens=max_tokens)


def _soft_hit(key: str):
    hit = _soft.get(key)
    if hit is None or time.monotonic() - hit[0] > SOFT_TTL:
        return None
    if isinstance(hit[1], Exception):
        raise hit[1]
    return hit[1]


def cached(key: str, make, use=True, db_path=None):
    """key의 결과를 메모리 → DB → 계산 순으로. 같은 계산이 동시에 오면 한 번만 한다. use=False면 저장하지 않는다(시험이 부품을 넣은 경우).
    결과에 "_store": False가 있거나 계산이 실패하면 DB에 남기지 않고 SOFT_TTL 동안만 기억한다(그동안 같은 요청은 모델을 부르지 않는다)."""
    if not use:
        return make()
    if key in _store:
        return _store[key]
    soft = _soft_hit(key)
    if soft is not None:
        return soft
    with _guard:
        lock = _flight.setdefault(key, threading.Lock())
    with lock:
        if key in _store:
            return _store[key]
        soft = _soft_hit(key)
        if soft is not None:
            return soft
        stored = corpus.cache_get(key, db_path)
        out = json.loads(stored) if stored else None
        if out is None:
            try:
                out = make()
            except (ValueError, gateway.GatewayError) as e:          # 요약이 모자라거나 게이트웨이가 실패: 여는 학생마다 모델을 여러 번 다시 부르지 않게
                _remember_soft(key, e)
                raise
            if not out.get("_store", True):
                _remember_soft(key, out)
                return out
            corpus.cache_put(key, json.dumps(out, ensure_ascii=False), db_path)
        if len(_store) > 300:
            _store.clear()
        _store[key] = out
    with _guard:
        _flight.pop(key, None)
    return _store[key]


def _remember_soft(key: str, value) -> None:
    if len(_soft) > 300:
        _soft.clear()
    _soft[key] = (time.monotonic(), value)


def report(video_id: str, *, embedder=None, llm=None, db_path=None) -> dict:
    data = ins.insights(video_id, embedder=embedder, llm=llm, db_path=db_path)
    agg = aggregate(data)
    use = not (llm or embedder or db_path)
    key = "report:" + REPORT_VERSION + ":" + hashlib.sha1(f"{video_id}:{json.dumps(agg, ensure_ascii=False, sort_keys=True)}".encode()).hexdigest()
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
    out = {"video_id": video_id, "numbers": agg, "text": text, "text_source": source, "synthetic": data["synthetic"]}
    out["_store"] = source == "model"             # 모델이 못 쓴 글(대체 문장)은 저장하지 않는다: 다음에 다시 시도
    return out


def suggestions(video_id: str, *, embedder=None, llm=None, db_path=None, top_n: int = 3) -> dict:
    """질문이 몰린 구간마다 '보충 설명을 권장' 제안. 구간과 건수는 집계, 관련 쪽은 그 구간 주제의 대표 질문으로 강의자료를 검색해 붙인다."""
    use = not (llm or embedder or db_path)
    key = f"sugg:{REPORT_VERSION}:{ins.cache_key(video_id, db_path)}:{corpus.chunk_version(video_id, db_path)}:{top_n}"
    return cached(key, lambda: _make_suggestions(video_id, embedder, llm, db_path, top_n), use)


def _make_suggestions(video_id, embedder, llm, db_path, top_n):
    data = ins.insights(video_id, embedder=embedder, llm=llm, db_path=db_path)
    settled = corpus.cache_get(ins.cache_key(video_id, db_path), db_path) is not None      # 주제 묶음이 덜 끝나 집계가 저장되지 않았으면(임시 이름) 이 제안도 저장하지 않는다: 다음에 다시 만든다 (12/09 점검)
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
        sentence = f"{window(lo, hi)} 질문 {b['count']}건 ({names})"
        if pages:
            sentence += f" · 슬라이드 {', '.join(str(p) for p in pages)}쪽"
        items.append({"window": window(lo, hi), "count": b["count"], "topics": [t["label"] for t in topics[:3]], "pages": pages, "sentence": sentence})
    return {"video_id": video_id, "items": items, "synthetic": data["synthetic"], "_store": settled}


_timers: dict[str, threading.Timer] = {}


def warm(video_id: str, semester_too: bool = True) -> None:
    """교수자가 화면을 열기 전에 묶음과 「이번 주 리포트」·제안을 미리 만들어 둔다. 이미 저장돼 있으면 읽기만 한다. 실패해도 조용히 넘어간다.
    리포트·제안은 예전에 「PDF 저장」 때만 쓰여서 미리 만들지 않았는데(약 0.87크레딧), 11/28부터 리포트 화면이 바로 보이게 됐다(ADR-0058):
    저장된 글이 없는 강의는 열 때마다 모델을 3초쯤 기다렸다(F158). 질문이 없는 강의는 쓸 것이 없어 건너뛴다.
    semester_too: 이 강의의 묶음이 바뀌면 그 강좌의 「학기 전체」 글도 다시 써야 한다(약 8초, F158): 같이 만들어 둔다. 강좌를 훑을 때는 끝에 한 번만 한다(semester.warm_course)."""
    try:
        data = ins.insights(video_id)
        if not data.get("total"):
            return
    except Exception:
        return
    from . import review, supplement                                  # 여기서 불러온다 (두 모듈이 이 모듈을 쓴다)
    for make in (report, suggestions, review.pending, supplement.result_for):          # 뒤의 둘: 「확인 필요」 질문과 보충 자료 「분석 보기」의 관련 질문을 정돈한 문장 (처음 열 때 모델을 기다리던 것)
        try:
            make(video_id)
        except Exception:
            pass
    if semester_too:
        try:
            from . import semester
            course = corpus.get_meta(video_id).get("course")
            if course:
                semester.semester(course)
        except Exception:
            pass


WARM_ACTIVE_SEC = 1800          # 교수자 화면이 이 시간 안에 쓰인 적이 있을 때만 미리 계산한다
_last_instructor = 0.0


def touch() -> None:
    """교수자 화면이 서버를 불렀다는 표시 (main.require_instructor가 부른다)."""
    global _last_instructor
    _last_instructor = time.monotonic()


def _instructor_active() -> bool:
    return _last_instructor > 0 and time.monotonic() - _last_instructor < WARM_ACTIVE_SEC


DEMO_WARM_DELAY = 0.3            # 시연 모드: 질문 바로 뒤에 교수자 화면으로 넘어가므로 기다리지 않고 만든다 (12/29: 2초 → 0.3초, 답 1초 뒤에 연 리포트가 묶음을 3초 기다렸다)


def _demo_on() -> bool:
    try:
        return corpus.show_demo()
    except Exception:
        return False


def warm_draft(video_id: str) -> None:
    """시연 모드에서만: 묶음이 나오면 추천 주제의 보충 자료 초안도 미리 만든다 (ADR-0068). 질문 뒤의 미리 계산에서만 부른다(강좌를 훑는 채우기는 하지 않는다)."""
    try:
        if not _demo_on() or not ins.insights(video_id).get("total"):
            return
        from . import supplement
        supplement.warm_draft(video_id)
    except Exception:
        pass


def _after_question(video_id: str) -> None:
    side = threading.Thread(target=warm_draft, args=(video_id,), daemon=True)          # 리포트·제안과 동시에: 묶음은 한 번만 계산된다
    side.start()
    warm(video_id)


def warm_later(video_id: str, delay: float = 30.0) -> None:
    """질문이 들어온 뒤 delay초 동안 새 질문이 없으면 미리 계산한다 (질문이 연달아 올 때 매번 계산하지 않게 미룬다).
    교수자가 보고 있지 않으면 하지 않는다: 질문이 바뀔 때마다 묶음을 아무도 안 보는데 새로 만들던 것. 보면 그때 만든다.
    시연 모드에서는 교수자 화면을 쓴 적이 없어도, 질문 뒤 DEMO_WARM_DELAY초에 만든다: 질문하고 곧장 교수자 화면을 여는 시연에서 묶음·리포트·제안을 그 자리에서 기다렸다(12/27 측정, facts)."""
    if _demo_on():
        delay = min(delay, DEMO_WARM_DELAY)
    elif not _instructor_active():
        return
    with _guard:
        old = _timers.pop(video_id, None)
        if old:
            old.cancel()
        t = threading.Timer(delay, _after_question, args=(video_id,))
        t.daemon = True
        _timers[video_id] = t
        t.start()
