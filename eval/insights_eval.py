"""집계 평가 (T41, V8). 정답 주제를 아는 가상 질문(server/synthetic.py)으로 묶음 방식을 비교한다.
지표: 묶음 수, 쌍 정밀도·재현율·F1(같은 주제끼리 같은 묶음에 들어갔는가), 히트맵이 질문이 몰린 구간을 맞게 가리키는가.
사용: python -X utf8 -m eval.insights_eval   (임베딩과 합치기 모델을 실제 Gateway로 부른다)
가상 질문은 사람이 지은 말투라서 실제 학생 질문보다 정돈되어 있다 → 실제 데이터에서는 더 낮을 수 있다."""
import itertools

import numpy as np

import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import config, gateway, insights, synthetic


def pair_scores(true, pred):
    tp = fp = fn = 0
    for i, j in itertools.combinations(range(len(true)), 2):
        same_t, same_p = true[i] == true[j], pred[i] == pred[j]
        tp += same_t and same_p
        fp += (not same_t) and same_p
        fn += same_t and (not same_p)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return round(p, 3), round(r, 3), round(2 * p * r / (p + r), 3) if p + r else 0.0


def labels_of(groups, n):
    pred = [0] * n
    for gi, g in enumerate(groups):
        for i in (g["members"] if isinstance(g, dict) else g):
            pred[i] = gi
    return pred


def main():
    rows = synthetic.generate(7)
    texts = [r["text"] for r in rows]
    true = [r["topic"] for r in rows]
    vecs = np.vstack([gateway.embed(texts[i:i + 64], model=config.CLUSTER_EMBED_MODEL) for i in range(0, len(texts), 64)])      # 서비스와 같은 묶음용 모델 (답변용 모델로 재면 점수 눈금이 달라 모두 한 묶음이 됐다, 11/26)
    print(f"가상 질문 {len(rows)}개, 정답 주제 {len(set(true))}개 (주제별 건수 {sorted((true.count(t) for t in set(true)), reverse=True)})")
    print("임베딩 묶음만 (기준별):")
    for thr in (0.4, 0.5, 0.55, 0.6, 0.7):
        g = insights.cluster_indices(vecs, thr)
        print(f"  기준 {thr}: 묶음 {len(g)}개 (정밀도, 재현율, F1) = {pair_scores(true, labels_of(g, len(rows)))}")
    micro = insights.cluster_indices(vecs, insights.MICRO_SIM)
    print(f"1차 묶음(기준 {insights.MICRO_SIM}) + 모델 합치기 (3회):")
    for run in range(3):
        insights._merge_cache.clear()
        merged = insights.merge_and_label(micro, texts)
        print(f"  {run + 1}회: 묶음 {len(merged)}개 (정밀도, 재현율, F1) = {pair_scores(true, labels_of(merged, len(rows)))}")
    hm = sorted(insights.heatmap(rows), key=lambda b: -b["count"])[:3]
    wins = [(topic, lo, hi) for topic, _, (lo, hi), _, out in synthetic.TOPICS if not out]
    ok = [any(lo <= b["start"] + 59 and b["start"] <= hi for _, lo, hi in wins) for b in hm]
    print("히트맵 상위 3구간(분, 건수):", [(b["start"] // 60, b["count"]) for b in hm], "→ 질문이 몰리도록 만든 구간 안:", ok)


if __name__ == "__main__":
    main()
