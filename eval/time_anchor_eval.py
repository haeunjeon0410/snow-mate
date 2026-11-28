"""멈춘 시점부터 찾기가 영상 전체에서 찾기보다 나은가 (기술 차별성 「멈춘 장면부터 찾습니다」의 근거).

질문 세트 `course_set_fin`(재무회계 11주차 영상 2개)의 강의 안 질문 48개. 각 질문에는 그 질문을 만든 대본 조각의 시간(정답 구간)이 있다.
교수님 설명(대본) 근거만 비교한다(강의자료 쪽은 시간이 없어 두 방식이 같다).
  - 시점 기준(서비스): `retrieve(…, t)`가 고른 대본 조각 = 멈춘 구간 1 + 앞뒤 5분 안에서 닮은 3 + 영상 전체에서 닮은 2 (겹치면 그만큼 적다)
  - 시점 없이: 같은 개수만큼 영상 전체에서 가장 닮은 조각
지표: 고른 조각 중 정답 구간과 겹치는 것이 하나라도 있으면 적중.
학생이 멈춘 때를 넷으로 바꿔 본다: 세트의 시점(정답 구간 안), 정답 구간이 끝나고 1분 뒤, 3분 뒤, 그리고 대조군으로 15분 넘게 떨어진 엉뚱한 시점.
세트의 시점은 질문을 만든 조각 안에 있어 시점 기준이 유리하게 짜여 있다: 그래서 늦게 멈춘 경우와 엉뚱한 시점을 함께 본다.
크레딧: 질문 임베딩 48개뿐(1크레딧 미만). 숫자는 이 스크립트의 출력만 문서에 쓴다.
사용: python -X utf8 -m eval.time_anchor_eval"""
import json
import os
import random
import time
from pathlib import Path

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import numpy as np

from server import config, corpus, gateway
from server.retrieve import retrieve

HERE = Path(__file__).parent
SET = json.loads((HERE / "course_set_fin.json").read_text(encoding="utf-8"))
OFFSETS = [("세트의 시점(정답 구간 안)", None), ("정답 구간 끝 + 1분", 60), ("정답 구간 끝 + 3분", 180), ("엉뚱한 시점(15분 넘게 떨어짐)", "far")]


def overlaps(c, lo, hi):
    return c["kind"] == "speech" and c["end"] >= lo and c["start"] <= hi


def main():
    items = [it for it in SET["items"] if it["expect"] == "in"]
    vids = {k: corpus.load_video(v) for k, v in SET["videos"].items()}
    qv = gateway.embed([it["q"] for it in items])
    rng = random.Random(1128)
    rows, table = [], {name: {"시점 기준": 0, "시점 없이": 0, "개수": []} for name, _ in OFFSETS}
    for it, v in zip(items, qv):
        chunks, mat = vids[it["v"]]
        lo, hi = it["window"]
        end = max(c["end"] for c in chunks if c["kind"] == "speech")
        sims = mat @ v
        sp = [i for i, c in enumerate(chunks) if c["kind"] == "speech"]
        row = {"q": it["q"], "v": it["v"], "t": it["t"], "window": [lo, hi]}
        for name, off in OFFSETS:
            if off is None:
                t = it["t"]
            elif off == "far":
                far = [s for s in range(0, int(end), 30) if abs(s - (lo + hi) / 2) > 900]
                t = rng.choice(far)
            else:
                t = min(hi + off, end)
            got = [h for h in retrieve(chunks, mat, v, t)["hits"] if h["kind"] == "speech"]
            n = len(got)
            glob = [chunks[i] for i in sorted(sp, key=lambda i: -sims[i])[:n]]
            a = any(overlaps(h, lo, hi) for h in got)
            b = any(overlaps(c, lo, hi) for c in glob)
            table[name]["시점 기준"] += a
            table[name]["시점 없이"] += b
            table[name]["개수"].append(n)
            row[name] = {"t": t, "n": n, "시점 기준": a, "시점 없이": b,
                         "어디서 맞혔나": sorted({h["where"] for h in got if overlaps(h, lo, hi)})}
        rows.append(row)
    total = len(items)
    print(f"강의 안 질문 {total}개, 근거로 고른 대본 조각 수는 두 방식이 같다")
    print(f"{'멈춘 때':<26}{'시점 기준':>10}{'시점 없이':>10}{'조각 수(중앙)':>14}")
    summary = {}
    for name, _ in OFFSETS:
        r = table[name]
        med = float(np.median(r["개수"]))
        print(f"{name:<26}{r['시점 기준']:>6}/{total:<3}{r['시점 없이']:>6}/{total:<3}{med:>10.0f}")
        summary[name] = {"시점 기준": r["시점 기준"], "시점 없이": r["시점 없이"], "n": total, "조각 수 중앙": med}
    only_t = sum(1 for r in rows if r[OFFSETS[0][0]]["시점 기준"] and not r[OFFSETS[0][0]]["시점 없이"])
    only_g = sum(1 for r in rows if r[OFFSETS[0][0]]["시점 없이"] and not r[OFFSETS[0][0]]["시점 기준"])
    print(f"세트의 시점에서: 시점 기준만 맞힌 질문 {only_t}개, 시점 없이만 맞힌 질문 {only_g}개")
    out = HERE / "out" / f"time_anchor_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"config": {"K_NEAR": config.K_NEAR, "K_GLOBAL": config.K_GLOBAL, "NEAR_WINDOW_SEC": config.NEAR_WINDOW_SEC,
                                          "EMBED_MODEL": config.EMBED_MODEL, "set": "course_set_fin"},
                               "summary": summary, "only_time": only_t, "only_global": only_g, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", out)


if __name__ == "__main__":
    main()
