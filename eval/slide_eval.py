"""교재(강의자료) 쪽 검색 비교: eval/slide_set.json(쪽 하나에서 만든 질문, 정답 쪽 = 만든 쪽)으로 검색 방식을 비교한다.
방식: embed(지금 방식, 임베딩 유사도), bm25(낱말 일치), hybrid(embed와 bm25의 순위를 합침, RRF), rerank(embed 상위 20개를 재정렬 모델 qwen3-rerank로), rerank_hybrid(hybrid 상위 20개를 재정렬).
지표: 정답 쪽이 상위 1·3·5에 드는 비율, MRR, 질문당 추가 시간(재정렬 호출).
한계: 앞뒤 쪽이 비슷한 내용이면 정답이 하나가 아니어서 실제보다 낮게 나온다. 소표본이다.
사용: DB_PATH=<DB> python -X utf8 -m eval.slide_eval [방식 ...]   (기본: 전부. 개발용 키)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import math
import re
import sys
import time
from pathlib import Path

import httpx
import numpy as np

from server import config, corpus, gateway
from server.gateway import _key

SET = json.loads(Path(os.environ.get("SLIDE_SET") or Path(__file__).parent / "slide_set.json").read_text(encoding="utf-8"))
RERANK_MODEL = "qwen3-rerank"
POOL = 20


def tokens(text):
    return re.findall(r"[a-z0-9]+|[가-힣]+", text.lower())


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs = [tokens(d) for d in docs]
        self.k1, self.b = k1, b
        self.avg = sum(map(len, self.docs)) / max(1, len(self.docs))
        df = {}
        for d in self.docs:
            for t in set(d):
                df[t] = df.get(t, 0) + 1
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - c + .5) / (c + .5)) for t, c in df.items()}

    def scores(self, query):
        q = set(tokens(query))
        out = np.zeros(len(self.docs))
        for i, d in enumerate(self.docs):
            tf = {}
            for t in d:
                tf[t] = tf.get(t, 0) + 1
            for t in q:
                if t in tf:
                    out[i] += self.idf.get(t, 0) * tf[t] * (self.k1 + 1) / (tf[t] + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
        return out


def rerank(query, docs):
    r = httpx.post(config.BASE_URL + "/rerank/", json={"model": RERANK_MODEL, "query": query, "documents": [d[:1500] for d in docs]},
                   headers={"Authorization": f"Bearer {_key()}"}, timeout=60)
    r.raise_for_status()
    return {x["index"]: x["relevance_score"] for x in r.json()["results"]}


def rrf(*orders, k=60):
    score = {}
    for order in orders:
        for rank, i in enumerate(order):
            score[i] = score.get(i, 0) + 1 / (k + rank + 1)
    return sorted(score, key=lambda i: -score[i])


def rank(method, q, qv, texts, mat, bm):
    sims = mat @ qv
    emb = [int(i) for i in np.argsort(-sims)]
    if method == "embed":
        return emb, 0.0
    bms = [int(i) for i in np.argsort(-bm.scores(q))]
    if method == "bm25":
        return bms, 0.0
    hyb = rrf(emb, bms)
    if method == "hybrid":
        return hyb, 0.0
    pool = (emb if method == "rerank" else hyb)[:POOL]
    t0 = time.time()
    sc = rerank(q, [texts[i] for i in pool])
    dt = time.time() - t0
    top = sorted(range(len(pool)), key=lambda j: -sc.get(j, -1))
    return [pool[j] for j in top] + [i for i in (emb if method == "rerank" else hyb) if i not in pool], dt


def main(methods):
    items = SET["items"]
    data = {}
    for key, vid in SET["videos"].items():
        chunks, mat = corpus.load_video(vid)
        idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide"]
        data[key] = ([chunks[i]["page"] for i in idx], [chunks[i]["text"] for i in idx], mat[idx], BM25([chunks[i]["text"] for i in idx]))
    qv = gateway.embed([i["q"] for i in items])
    print(f"질문 {len(items)}개, 쪽 검색 비교 (정답 쪽이 상위 k에 드는 비율)")
    for m in methods:
        hits = {1: 0, 3: 0, 5: 0}
        mrr, tt = 0.0, 0.0
        for it, v in zip(items, qv):
            pages, texts, mat, bm = data[it["v"]]
            order, dt = rank(m, it["q"], v, texts, mat, bm)
            tt += dt
            ranked = [pages[i] for i in order]
            pos = ranked.index(it["page"]) + 1 if it["page"] in ranked else None
            for k in hits:
                hits[k] += bool(pos and pos <= k)
            mrr += 1 / pos if pos else 0
        n = len(items)
        print(f"  {m:14s} hit@1 {hits[1] / n:.2f}  hit@3 {hits[3] / n:.2f}  hit@5 {hits[5] / n:.2f}  MRR {mrr / n:.2f}  추가 시간 {tt / n:.2f}초/질문")


if __name__ == "__main__":
    main(sys.argv[1:] or ["embed", "bm25", "hybrid", "rerank", "rerank_hybrid"])
