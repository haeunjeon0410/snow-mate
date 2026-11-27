"""주제 묶음 합치기(insights.merge_and_label)의 모델·프롬프트·호출 설정을 같은 기준으로 견준다 (ADR-0052 덧붙임, F130).
- 정답 주제가 있는 가상 질문(server/synthetic.py, 109개·주제 8개): 쌍 정밀도·재현율·F1, 묶음 수
- 실제 DB의 강의 질문: 주제 수(other 제외), 가장 큰 주제의 비율, other 질문 수
- 공통: 번호가 빠져 질문 글을 이름으로 쓴 묶음(fallback) 수, 답이 max_tokens에서 끊긴 횟수, 걸린 시간, 출력 토큰(추론 포함)

사용: python -X utf8 -m eval.topic_merge_tune <후보 이름>... [--runs 3] [--videos id,id] [--db 경로]
후보는 아래 VARIANTS. 실제 Gateway를 부른다: 후보 하나에 (강의 수 + 1) × runs번, luna 한 번 약 0.05~0.2크레딧.
한계: 실제 질문에는 정답 주제가 없어 모양만 본다. 가상 질문은 사람이 지은 말투다."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")
import argparse
import json
import sqlite3
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from eval.insights_eval import labels_of, pair_scores
from server import config, gateway, insights, synthetic

VIDEOS = "6af3309a33897,6af5b81c49085,6ace4452158af,6aa8d82159f4f,6ab47b791f539"      # 재무회계 11주차(1)·(2)·7주차(1), 알고리즘 3·4주차 (F114, F130)

# 11/28 전의 합치기 지시(첫 문단). 그 뒤의 지시(한 단원 강의, 이름, kind, JSON)는 지금 것과 같다
OLD_HEAD = ("학생들이 강의 영상에서 한 질문을 비슷한 것끼리 1차로 묶었어. 1차 묶음은 일부러 잘게 쪼갠 것이라서, 같은 개념(같은 호르몬, 같은 뇌 영역, 같은 약, "
            "같은 용어, 같은 알고리즘, 같은 법칙)을 묻는 묶음은 말투나 세부 질문이 달라도 반드시 하나로 합쳐. 보통 전체 주제는 5~10개 안팎이야. 서로 다른 개념만 따로 둬. ")
OLD = OLD_HEAD + "강의 전체가 한 단원" + insights.PROMPT.split("강의 전체가 한 단원", 1)[1]

VARIANTS = {
    "lite-old":     {"model": "gemini-3.1-flash-lite", "prompt": OLD},            # 11/28 전의 서비스
    "luna-old":     {"model": "gpt-6-luna", "prompt": OLD},
    "luna-old-low": {"model": "gpt-6-luna", "prompt": OLD, "reasoning": "low"},
    "lite":         {"model": "gemini-3.1-flash-lite", "prompt": insights.PROMPT},
    "luna":         {"model": "gpt-6-luna", "prompt": insights.PROMPT},           # 지금 서비스
    "luna-low":     {"model": "gpt-6-luna", "prompt": insights.PROMPT, "reasoning": "low"},
}


def caller(v: dict, log: list):
    def llm(messages, max_tokens):
        p = {"model": v["model"], "messages": messages, "max_tokens": v.get("max_tokens", max_tokens), "temperature": 0.1}
        if v["model"].startswith("gpt-6"):
            p["reasoning_effort"] = v.get("reasoning", "none")
            if p["reasoning_effort"] != "none":
                p.pop("temperature")                         # 추론을 켜면 temperature를 받지 않는 모델이 있다
                p["max_tokens"] = v.get("max_tokens", max_tokens) + 3000      # 추론 토큰이 같은 한도에서 나간다
        t = time.perf_counter()
        d = gateway._post_uncached("/chat/completions/", p)
        u = d.get("usage") or {}
        log.append({"sec": time.perf_counter() - t, "out": u.get("completion_tokens") or 0, "cut": d["choices"][0].get("finish_reason") == "length",
                    "reason": ((u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)})
        return d["choices"][0]["message"]["content"] or ""
    return llm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variants", nargs="+")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--videos", default=VIDEOS)
    ap.add_argument("--db", default=str(config.DB_PATH))
    a = ap.parse_args()
    rows = synthetic.generate(7)
    stexts, true = [r["text"] for r in rows], [r["topic"] for r in rows]
    svecs = np.vstack([gateway.embed(stexts[i:i + 64], model=config.CLUSTER_EMBED_MODEL) for i in range(0, len(stexts), 64)])
    sets = {"가상": (stexts, insights.cluster_indices(svecs, insights.MICRO_SIM))}
    for vid in [x for x in a.videos.split(",") if x]:
        with sqlite3.connect(a.db) as con:
            texts = [r[0] for r in con.execute("SELECT text FROM questions WHERE video_id=? AND text IS NOT NULL AND (origin IS NULL OR origin != 'home') ORDER BY id", (vid,))]
        sets[vid] = (texts, insights.cluster_indices(insights._embed_cached(texts, None, a.db), insights.MICRO_SIM))
    result = {}
    for name in a.variants:
        v, log = VARIANTS[name], []
        saved, insights.PROMPT = insights.PROMPT, v["prompt"]
        try:
            jobs = [(key, run) for key in sets for run in range(a.runs)]
            with ThreadPoolExecutor(6) as pool:
                got = list(pool.map(lambda j: (j[0], insights.merge_and_label(sets[j[0]][1], sets[j[0]][0], caller(v, log))), jobs))
        finally:
            insights.PROMPT = saved
        f1 = [pair_scores(true, labels_of(g, len(stexts))) for k, g in got if k == "가상"]
        shape = {}
        for key in sets:
            if key == "가상":
                continue
            n = len(sets[key][0])
            shape[key] = [(sum(not g.get("other") for g in gs), round(max((len(g["members"]) for g in gs if not g.get("other")), default=0) / max(n, 1), 2),
                           sum(len(g["members"]) for g in gs if g.get("other"))) for k, gs in got if k == key]
        fallback = sum(bool(g.get("fallback")) for _, gs in got for g in gs)
        partial = {key: sum(any(g.get("fallback") for g in gs) for k, gs in got if k == key) for key in sets}      # 번호가 빠진 답의 수 (이런 결과는 서비스가 저장하지 않는다)
        out = {"partial_answers": partial, "f1": f1, "synthetic_groups": [len(g) for k, g in got if k == "가상"], "shape": shape, "fallback_groups": fallback, "cut": sum(x["cut"] for x in log),
               "sec_median": round(statistics.median(x["sec"] for x in log), 1), "sec_max": round(max(x["sec"] for x in log), 1),
               "out_tokens_median": int(statistics.median(x["out"] for x in log)), "reasoning_tokens_median": int(statistics.median(x["reason"] for x in log))}
        result[name] = out
        print(f"== {name} ({v['model']}, 추론 {v.get('reasoning', 'none') if v['model'].startswith('gpt-6') else '-'})")
        print(f"   가상 질문 (정밀도, 재현율, F1): {f1}  묶음 수 {out['synthetic_groups']}")
        for key, s in shape.items():
            print(f"   {key}: 주제 수 {[x[0] for x in s]}, 가장 큰 주제 {[x[1] for x in s]}, other {[x[2] for x in s]}")
        print(f"   번호가 빠진 답 {sum(partial.values())}/{len(jobs)} {dict((k, n) for k, n in partial.items() if n)}")
        print(f"   번호 빠진 묶음 {fallback}, 끊긴 답 {out['cut']}, 시간 중앙 {out['sec_median']}초(최대 {out['sec_max']}), 출력 토큰 중앙 {out['out_tokens_median']}(추론 {out['reasoning_tokens_median']})")
    path = config.ROOT / "eval" / "out" / f"topic_merge_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
