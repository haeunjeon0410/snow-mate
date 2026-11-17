"""임베딩 모델 비교 (T36): 같은 강좌 자료(받아쓴 강의 + 강의자료 쪽)와 같은 질문으로 모델만 바꿔 검색 품질을 잰다.
무엇을 보나: ① 범위 안 질문(eval/course_set.json의 in)에서 정답 구간의 교수님 설명 조각이 상위 k에 드는 비율 (질문 하나당 정답 구간과 겹치는 조각이 하나라도 들면 성공)
             ② 범위 안 질문의 최고 점수와 범위 밖(확장·무관) 질문의 최고 점수의 간격: 근거 있음/없음 기준선을 긋기 쉬운지
사용: python -X utf8 -m eval.embed_compare [모델 ...]   (기본: text-embedding-3-small text-embedding-3-large gemini-embedding-2. 실제 Gateway를 부른다)
표본이 작다(범위 안 질문 8개). 정답 구간은 사람이 대본을 읽고 적었다."""
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import config, gateway

SET = json.loads((Path(__file__).parent / "course_set.json").read_text(encoding="utf-8"))


def embed(model, texts, batch=64):
    out = []
    for i in range(0, len(texts), batch):
        data = gateway._post("/embeddings/", {"model": model, "input": texts[i:i + batch]})["data"]
        out += [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
    v = np.array(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True).clip(min=1e-9)


def load_chunks():
    con = sqlite3.connect(str(config.DB_PATH))
    rows = con.execute("SELECT c.video_id, c.kind, c.start, c.end, c.page, c.text FROM chunks c JOIN videos v ON v.id=c.video_id WHERE v.course=?",
                       (SET["course"],)).fetchall()
    return [{"video_id": r[0], "kind": r[1], "start": r[2], "end": r[3], "page": r[4], "text": r[5]} for r in rows]


def evaluate(model, chunks, items):
    cv = embed(model, [c["text"] for c in chunks])
    qv = embed(model, [it["q"] for it in items])
    sims = qv @ cv.T
    res = {"hit@1": 0, "hit@3": 0, "hit@5": 0, "n": 0}
    in_best, out_best = [], []
    for it, row in zip(items, sims):
        vid = SET["videos"][it["v"]]
        if it["expect"] == "in":
            lo, hi = it["window"]
            # 이 영상의 교수님 설명 조각 중에서만 본다 (질문을 한 영상 안에서의 검색)
            idx = [i for i, c in enumerate(chunks) if c["video_id"] == vid and c["kind"] == "speech"]
            order = sorted(idx, key=lambda i: -row[i])
            ok = [chunks[i]["end"] >= lo and chunks[i]["start"] <= hi for i in order]
            res["n"] += 1
            for k in (1, 3, 5):
                res[f"hit@{k}"] += any(ok[:k])
            in_best.append(float(row[order[0]]))
        elif it["expect"] in ("extension", "unrelated"):
            idx = [i for i, c in enumerate(chunks) if c["video_id"] == vid]
            out_best.append(float(max(row[idx])))
    for k in (1, 3, 5):
        res[f"hit@{k}"] = round(res[f"hit@{k}"] / res["n"], 3)
    res["in_best_min"] = round(min(in_best), 3)
    res["out_best_max"] = round(max(out_best), 3)
    res["gap"] = round(min(in_best) - max(out_best), 3)
    return res


# 한국어 질문 ↔ 영어 강의자료 쪽(알고리즘 2-recursion 46쪽): 정답은 그 낱말이 쪽 글에 들어 있는 쪽들(낱말 포함 여부로 기계적으로 정했다)
CROSS = [("하노이 타워 문제는 어떻게 푸나요?", "Hanoi"), ("병합 정렬은 어떻게 동작해요?", "Merge sort"), ("재귀 알고리즘이 뭐예요?", "Recursion"),
         ("분할 정복이 뭔가요?", "Divide"), ("정렬된 두 배열을 어떻게 합쳐요?", "merge"), ("알고리즘이 맞다는 걸 어떻게 증명해요?", "correct"),
         ("재귀식을 풀어서 시간 복잡도를 구하는 방법", "recurrence"), ("이진 탐색은 어떻게 해요?", "binary search")]


def cross(model, chunks):
    sl = [c for c in chunks if c["kind"] == "slide" and c["video_id"] == SET["videos"]["A"]]
    cv = embed(model, [c["text"] for c in sl])
    qv = embed(model, [q for q, _ in CROSS])
    out = {"hit@1": 0, "hit@3": 0, "n": 0}
    for (q, kw), row in zip(CROSS, qv @ cv.T):
        good = [kw.lower() in c["text"].lower() for c in sl]
        if not any(good):
            continue
        order = np.argsort(-row)
        out["n"] += 1
        out["hit@1"] += good[order[0]]
        out["hit@3"] += any(good[i] for i in order[:3])
    return {k: (round(v / out["n"], 3) if k != "n" else v) for k, v in out.items()}


if __name__ == "__main__":
    models = sys.argv[1:] or ["text-embedding-3-small", "text-embedding-3-large", "gemini-embedding-2"]
    chunks = load_chunks()
    print(f"조각 {len(chunks)}개, 질문 {len(SET['items'])}개")
    for m in models:
        try:
            print(m, "강의 대본", json.dumps(evaluate(m, chunks, SET["items"]), ensure_ascii=False))
            print(m, "영어 쪽", json.dumps(cross(m, chunks), ensure_ascii=False))
        except Exception as e:
            print(m, "실패:", str(e)[:160])
