"""강의자료 검색 평가 (T15). 질문마다 정답 쪽이 상위 k개 안에 들어오는지(hit@k), 첫 정답의 순위(MRR),
범위 밖 질문의 최고 유사도(거절 기준선과의 거리)를 잰다. 숫자는 이 스크립트의 출력만 문서에 쓴다.
사용: python -X utf8 -m eval.retrieval_eval [방식 ...]   (방식: baseline, rewrite, rerank)"""
import json
import sys
from pathlib import Path

import numpy as np

import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import config, corpus, gateway

SET = json.loads((Path(__file__).parent / "retrieval_set.json").read_text(encoding="utf-8"))


def load():
    v = corpus.load_video(SET["video_id"])
    chunks, mat = (v["chunks"], v["mat"]) if isinstance(v, dict) else (v[0], v[1])
    idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide"]
    return chunks, mat, idx


def baseline_rank(items, chunks, mat, idx):
    """질문 임베딩과 쪽 임베딩의 코사인 유사도 순서. 반환: 질문마다 [(쪽, 점수)] 내림차순."""
    qv = gateway.embed([it["q"] for it in items])
    out = []
    for v in qv:
        sims = mat[idx] @ v
        order = np.argsort(-sims)
        out.append([(chunks[idx[i]]["page"], float(sims[i])) for i in order])
    return out


def score(items, ranked):
    inscope = [(it, r) for it, r in zip(items, ranked) if it["pages"]]
    res = {"n_inscope": len(inscope)}
    for k in (1, 3, 5):
        res[f"hit@{k}"] = round(sum(any(p in it["pages"] for p, _ in r[:k]) for it, r in inscope) / len(inscope), 3)
    rr = []
    for it, r in inscope:
        pos = next((i for i, (p, _) in enumerate(r, 1) if p in it["pages"]), None)
        rr.append(1 / pos if pos else 0)
    res["MRR"] = round(sum(rr) / len(rr), 3)
    out_of = [r[0][1] for it, r in zip(items, ranked) if not it["pages"]]
    res["out_of_scope_top_score_max"] = round(max(out_of), 3) if out_of else None
    res["in_scope_top_score_min"] = round(min(r[0][1] for _, r in inscope), 3)
    res["MIN_SIMILARITY"] = config.MIN_SIMILARITY
    return res


def misses(items, ranked, k=3):
    return [(it["q"], it["pages"], [p for p, _ in r[:k]]) for it, r in zip(items, ranked) if it["pages"] and not any(p in it["pages"] for p, _ in r[:k])]


if __name__ == "__main__":
    chunks, mat, idx = load()
    items = SET["items"]
    r = baseline_rank(items, chunks, mat, idx)
    print("baseline", json.dumps(score(items, r), ensure_ascii=False))
    for m in misses(items, r):
        print("  miss@3:", m)
