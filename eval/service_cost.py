"""서비스 한 번에 드는 크레딧과 시간을 지금 코드 그대로 잰다 (경제성·기술 차별성 자료, F136).
학생 쪽: 질문창이 쓰는 흘려보내는 경로(ask.ask_stream)로 평가 세트의 질문을 하나씩 묻는다(기록은 끈다). 호출마다 게이트웨이가 돌려준 토큰(캐시 쓰기·읽기 포함)에
게이트웨이 단가표(/models/, 1백만 토큰당 USD)를 곱해 크레딧으로 바꾼다: 1크레딧 = 단가표의 0.001달러(11/28 잔액 차이로 확인, F136). 미리 불렀다가 끊은 호출은 토큰을 돌려받지 못해
입력 글자 수로 어림한다(따로 센다). 시간: 학생이 보는 첫 글자(마지막 reset 뒤 첫 조각, 안내면 끝), 끝까지.
교수자 쪽: 실제 DB의 사본에서 시연 강의 하나의 주제 묶음 이름, 주간 리포트, 질문 정돈, 보충 자료 초안(초안 + 판정)을 한 번씩 만든다(저장 안 함).
끝에 잔액 차이도 함께 적는다(다른 세션의 호출이 섞일 수 있어 참고만).
사용: python -X utf8 -m eval.service_cost [--lecture 6af3309a33897]   (실제 게이트웨이를 부른다. 학생 질문 88개 약 40크레딧 + 교수자 쪽 약 3크레딧)"""
import os
os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ["SNOWMATE_NO_CACHE"] = "1"
os.environ["SNOWMATE_NO_WARM"] = "1"
import argparse
import json
import shutil
import statistics as st
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

from server import ask as ask_mod, config, corpus, gateway, insights, report, supplement, tidy, trace

ROOT = Path(__file__).resolve().parent
SET = json.loads(Path(os.environ.get("COURSE_SET") or ROOT / "course_set_fin.json").read_text(encoding="utf-8"))
PRICE = {}                     # 모델 → 1백만 토큰당 USD {input, output, cache_read, cache_write}
calls = []                     # {who, model, in, cache_w, cache_r, out, credits, est}
who = threading.local()
_lock = threading.Lock()


def load_prices():
    r = gateway._client.get(f"{config.BASE_URL}/models/", headers={"Authorization": f"Bearer {config.API_KEY}"}, timeout=30).json()
    for m in r.get("data") or r:
        if isinstance(m, dict) and isinstance(m.get("pricing"), dict) and m["pricing"].get("per_tokens"):
            PRICE[m.get("id")] = m["pricing"]


def credits_of(model, u):
    p = PRICE.get(model) or {}
    d = u.get("prompt_tokens_details") or {}
    cw, cr = d.get("cache_write_tokens") or 0, d.get("cached_tokens") or 0
    plain = max(0, (u.get("prompt_tokens") or 0) - cw - cr)
    usd_per_m = plain * p.get("input", 0) + cw * (p.get("cache_write") or p.get("input", 0)) + cr * (p.get("cache_read") or p.get("input", 0)) + (u.get("completion_tokens") or 0) * p.get("output", 0)
    return usd_per_m / 1000, plain, cw, cr          # 1백만 토큰당 USD × 토큰 / 1백만 × 1000크레딧


def note(model, u, est=False):
    c, plain, cw, cr = credits_of(model, u)
    with _lock:
        calls.append({"who": getattr(who, "tag", "?"), "model": model, "in": plain, "cache_w": cw, "cache_r": cr, "out": u.get("completion_tokens") or 0, "credits": c, "est": est})


# 흘려보내지 않는 호출(임베딩, 판정, 교수자 화면): 응답의 usage
_post_cached = gateway._post_cached


def post_cached(path, payload, timeout=90.0):
    out, hit = _post_cached(path, payload, timeout)
    if not hit and path in ("/chat/completions/", "/embeddings/"):
        note(payload.get("model"), out.get("usage") or {})
    return out, hit


gateway._post_cached = post_cached

# 흘려보내는 답 호출: 마지막 조각의 usage(stream_options.include_usage)를 trace.usage로 받는다. 끊긴 호출은 입력 글자로 어림
_start, _set, _end, _usage = trace.start, trace.set, trace.end, trace.usage
TOKENS_PER_CHAR = [0.0, 0]


def t_start(name, kind="CHAIN", parent_ctx=None, **attrs):
    if name.startswith("gateway/chat/completions (stream)"):
        return {"stream": True, "model": attrs.get("model"), "tag": getattr(who, "tag", "?"), "got": False, "chars": 0}
    return _start(name, kind, parent_ctx, **attrs)


def t_usage(span, data):
    if isinstance(span, dict):
        span["got"] = True
        u = data.get("usage") or {}
        if span["chars"] and u.get("prompt_tokens"):
            TOKENS_PER_CHAR[0] += u["prompt_tokens"]; TOKENS_PER_CHAR[1] += span["chars"]
        prev = getattr(who, "tag", None)
        who.tag = span["tag"]
        note(span["model"], u)
        who.tag = prev
        return
    _usage(span, data)


def t_set(span, **attrs):
    if not isinstance(span, dict):
        _set(span, **attrs)


def t_end(span, **attrs):
    if isinstance(span, dict):
        if not span["got"]:                                  # 끊긴 호출: 입력은 다 냈다고 보고 출력은 0으로 어림
            tokens = int(span["chars"] * (TOKENS_PER_CHAR[0] / TOKENS_PER_CHAR[1] if TOKENS_PER_CHAR[1] else 0.9))
            prev = getattr(who, "tag", None)
            who.tag = span["tag"]
            note(span["model"], {"prompt_tokens": tokens, "completion_tokens": 0}, est=True)
            who.tag = prev
        return
    _end(span, **attrs)


trace.start, trace.set, trace.end, trace.usage = t_start, t_set, t_end, t_usage
# 글자 수를 span에 넘기려고 gateway._stream을 감싼다 (span은 chat_stream 안에서 만들어진다)
_stream = gateway._stream


def stream(payload, info, span):
    if isinstance(span, dict):
        span["chars"] = sum(len(m.get("content") or "") for m in payload.get("messages") or [] if isinstance(m.get("content"), str))
    yield from _stream(payload, info, span)


gateway._stream = stream


def ask_one(it):
    who.tag = it["q"]
    t0 = time.perf_counter()
    vis, result = None, None
    for ev, payload in ask_mod.ask_stream(SET["videos"][it["v"]], it["t"], it["q"]):
        if ev == "done":
            result, done = payload, time.perf_counter()
        elif ev == "reset":
            vis = None
        elif ev == "delta" and vis is None:
            vis = time.perf_counter()
    shown = (vis - t0) if (not result.get("insufficient") and vis is not None) else done - t0
    return result, shown, done - t0


def handled(expect, r):
    """세트가 정한 갈래대로 처리했나: 강의 안은 근거를 인용한 답, 강의 밖은 강의 밖 보충 설명(또는 Q&A 길), 무관은 안내만, 다른 주차는 그 자료로 답."""
    if expect == "in":
        return not r.get("insufficient") and not r.get("outside") and bool(r.get("sources"))
    if expect == "extension":
        return bool(r.get("outside")) or (r.get("insufficient") and r.get("route") == "extension")
    if expect == "unrelated":
        return r.get("route") == "unrelated"
    if expect == "elsewhere":
        return r.get("route") == "elsewhere" and not r.get("insufficient")
    return False


def professor_side(lecture):
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "copy.db"
        import sqlite3                                         # 실제 DB는 읽기만: 사본에서 만든다
        s = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
        t = sqlite3.connect(str(db))
        s.backup(t)
        s.close(); t.close()
        corpus.FORCE_DEMO = True
        out = {}
        rows = corpus.load_questions(lecture, db)
        texts = [r["text"] for r in rows]
        vecs = insights._embed_cached(texts, None, db)
        micro = insights.cluster_indices(vecs, insights.MICRO_SIM)
        who.tag = "prof:topics"
        insights._merge_cache.clear()
        groups = insights.merge_and_label(micro, texts, llm=lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens, model=config.INSIGHT_MODEL))
        out["topics"] = len([g for g in groups if not g.get("other")])
        data = insights.cached(lecture, db, stale_ok=True)
        who.tag = "prof:report"
        rep = report._make_report(lecture, data, report.aggregate(data), None)
        out["report"] = rep["text_source"]
        who.tag = "prof:tidy"
        got = tidy.tidy_many(list(dict.fromkeys(texts))[:30], db_path=db)
        out["tidy"] = sum(1 for k, v in got.items() if k != v)
        who.tag = "prof:supplement"
        picks = [c["label"] for c in (data.get("clusters") or []) if c["size"] >= 3][:2]
        dr = supplement.draft(lecture, picks, db_path=db)
        out["supplement_points"] = len(dr["points"])
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lecture", default="6af3309a33897")
    ap.add_argument("--skip-prof", action="store_true")
    a = ap.parse_args()
    load_prices()
    used = lambda: gateway._client.get(f"{config.BASE_URL}/credits/", headers={"Authorization": f"Bearer {config.API_KEY}"}, timeout=30).json()["total"]["used"]
    before = used()
    rows = []
    for i, it in enumerate(SET["items"]):
        r, shown, total = ask_one(it)
        rows.append({"expect": it["expect"], "q": it["q"][:50], "route": r.get("route"), "outside": bool(r.get("outside")), "insufficient": bool(r.get("insufficient")),
                     "ok": handled(it["expect"], r), "shown": round(shown, 2), "total": round(total, 2)})
        print(f"{i + 1:>2}/{len(SET['items'])} {it['expect']:<9} 처리 {'O' if rows[-1]['ok'] else 'X'} 첫 글자 {shown:5.2f}초  {it['q'][:30]}", flush=True)
    time.sleep(3)                                              # 끊긴 미리 부르기 호출의 정리
    prof = {} if a.skip_prof else professor_side(a.lecture)
    time.sleep(90)
    after = used()

    def cost(tag_pred):
        return sum(c["credits"] for c in calls if tag_pred(c["who"]))
    per_q = {it["q"]: sum(c["credits"] for c in calls if c["who"] == it["q"]) for it in SET["items"]}
    summary = {}
    for kind in ("in", "extension", "unrelated", "elsewhere"):
        ks = [r for r in rows if r["expect"] == kind]
        qs = [it["q"] for it in SET["items"] if it["expect"] == kind]
        cs = [per_q[q] for q in qs]
        sh = sorted(r["shown"] for r in ks)
        summary[kind] = {"n": len(ks), "ok": sum(r["ok"] for r in ks), "credits_mean": round(st.mean(cs), 3) if cs else None,
                         "shown_median": round(st.median(sh), 2) if sh else None, "shown_p90": round(sh[min(len(sh) - 1, int(.9 * len(sh)))], 2) if sh else None}
    by_model = defaultdict(float)
    for c in calls:
        if not c["who"].startswith("prof:"):
            by_model[c["model"]] += c["credits"]
    student_total = sum(per_q.values())
    out = {"prices": {m: PRICE.get(m) for m in {c["model"] for c in calls}}, "summary": summary,
           "student": {"questions": len(rows), "credits_total": round(student_total, 3), "credits_per_question": round(student_total / len(rows), 3),
                       "estimated_cut_calls": sum(1 for c in calls if c["est"]), "estimated_cut_credits": round(sum(c["credits"] for c in calls if c["est"]), 3),
                       "by_model": {k: round(v, 3) for k, v in by_model.items()}},
           "professor": {"result": prof, "credits": {t: round(cost(lambda w, t=t: w == t), 3) for t in ("prof:topics", "prof:report", "prof:tidy", "prof:supplement")}},
           "balance_delta": round(after - before, 3), "rows": rows, "calls": calls}
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows", "calls")}, ensure_ascii=False, indent=1))
    path = ROOT / "out" / f"service_cost_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
