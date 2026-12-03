"""교수자 리포트가 질문이 몰린 주제를 빠뜨리지 않는지, 교수자가 읽을 분량을 얼마나 줄이는지 잰다 (2차 평가 C-3·D-2, ADR-0064 M3).
A. 빠뜨림: 정답 주제를 아는 가상 질문(server/synthetic.py, 주제 8개·109건)을 서비스와 같은 방식(질문 임베딩 1차 묶음 → 모델이 합치고 이름 붙임)으로 묶는다.
   질문 3건 이상인 주제마다, 그 주제 질문의 60% 이상이 한 묶음에 모이고 그 묶음에서 그 주제가 가장 많으면 「드러남」이다. 묶음 순서를 바꾼 seed 3개로 3회.
B. 분량(--lecture를 주면): 실제 DB의 사본에서 그 강의의 질문 전체 글자 수와, 교수자가 보는 「이번 주 리포트」 글 + 주제 목록의 글자 수.
한계: 가상 질문은 사람이 지은 말투라 실제 학생 질문보다 정돈돼 있다(묶기가 쉬울 수 있다). B의 질문도 시연용 가상 질문이다. 모델 답은 매번 달라진다.
사용: python -X utf8 -m eval.report_digest [--lecture 6af3309a33897] [--runs 3]   → eval/out/report_digest_<시각>.json
비용: A는 임베딩과 묶기 모델 1회씩 × runs(약 1~2크레딧), B는 리포트 1회(약 0.3크레딧)."""
import os

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ["SNOWMATE_NO_WARM"] = "1"
os.environ["SNOWMATE_NO_CACHE"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")

import argparse
import json
import sqlite3
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np

from server import config, corpus, gateway, insights, report, synthetic

OUT = Path(__file__).resolve().parent / "out"
MIN_TOPIC = 3
GATHER = 0.6


def surfaced(true: list[str], groups: list[dict]) -> dict:
    """주제마다 드러났나. {주제: {"n", "best_share", "label", "ok"}}"""
    sizes = Counter(true)
    out = {}
    for topic, n in sizes.items():
        if n < MIN_TOPIC:
            continue
        best = None
        for g in groups:
            mine = sum(1 for i in g["members"] if true[i] == topic)
            if not mine:
                continue
            top = Counter(true[i] for i in g["members"]).most_common(1)[0][0]
            share = mine / n
            if best is None or share > best[0]:
                best = (share, g["label"], top == topic)
        share, label, majority = best or (0.0, None, False)
        out[topic] = {"n": n, "best_share": round(share, 2), "label": label, "ok": share >= GATHER and majority}
    return out


def part_a(runs: int) -> dict:
    results = []
    for seed in range(7, 7 + runs):
        rows = synthetic.generate(seed)
        texts = [r["text"] for r in rows]
        true = [r["topic"] for r in rows]
        vecs = np.vstack([gateway.embed(texts[i:i + 64], model=config.CLUSTER_EMBED_MODEL) for i in range(0, len(texts), 64)])
        micro = insights.cluster_indices(vecs, insights.MICRO_SIM)
        insights._merge_cache.clear()
        groups = insights.merge_and_label(micro, texts)
        s = surfaced(true, groups)
        missed = [t for t, v in s.items() if not v["ok"]]
        results.append({"seed": seed, "questions": len(rows), "topics": len(s), "groups": len(groups), "missed": missed, "detail": s,
                        "labels": [(g["label"], len(g["members"])) for g in groups]})
        print(f"seed {seed}: 질문 {len(rows)}건, 주제 {len(s)}개 → 묶음 {len(groups)}개, 빠뜨린 주제 {len(missed)} {missed}", flush=True)
    return {"runs": results, "missed_total": sum(len(r["missed"]) for r in results), "topic_checks": sum(r["topics"] for r in results)}


def part_b(lecture: str) -> dict:
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "copy.db"
        src = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
        dst = sqlite3.connect(str(db))
        src.backup(dst)
        src.close(); dst.close()
        corpus.FORCE_DEMO = True                       # 시연 가상 질문을 포함해 교수자 화면과 같게
        rows = corpus.load_questions(lecture, db)
        data = insights.insights(lecture, db_path=db)
        rep = report._make_report(lecture, data, report.aggregate(data), None)
    q_chars = sum(len(r["text"]) for r in rows)
    text = rep.get("text")
    rep_chars = len(json.dumps(text, ensure_ascii=False)) if not isinstance(text, str) else len(text)
    topics = [c for c in (data.get("clusters") or [])]
    topic_chars = sum(len(c.get("label") or "") + 6 for c in topics)          # 「이름 (n건)」 한 줄
    out = {"lecture": lecture, "questions": len(rows), "question_chars": q_chars, "report_chars": rep_chars, "topic_lines": len(topics),
           "topic_chars": topic_chars, "report_source": rep.get("text_source"),
           "ratio": round((rep_chars + topic_chars) / q_chars, 3) if q_chars else None}
    print(f"강의 {lecture}: 질문 {len(rows)}건 {q_chars}자 → 리포트 {rep_chars}자 + 주제 {len(topics)}줄 {topic_chars}자 (비율 {out['ratio']}, 글 출처 {out['report_source']})")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lecture", help="분량을 잴 강의(영상 번호). 없으면 A만")
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    out = {"when": time.strftime("%Y-%m-%d %H:%M"), "insight_model": config.INSIGHT_MODEL, "cluster_embed": config.CLUSTER_EMBED_MODEL,
           "rule": f"주제 질문 {MIN_TOPIC}건 이상, {int(GATHER * 100)}% 이상이 한 묶음에 모이고 그 묶음의 최다 주제",
           "a": part_a(a.runs)}
    if a.lecture:
        out["b"] = part_b(a.lecture)
    OUT.mkdir(exist_ok=True)
    path = OUT / f"report_digest_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"빠뜨린 주제 합계 {out['a']['missed_total']} / 주제 확인 {out['a']['topic_checks']}회\n→ {path}")


if __name__ == "__main__":
    main()
