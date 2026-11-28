"""멈춘 시점부터 찾기가 영상 전체에서 찾기보다 나은가 (기술 차별성 「멈춘 장면부터 찾습니다」의 근거).

질문 세트 `course_set_fin`(재무회계 11주차 영상 2개)의 강의 안 질문 48개. 각 질문에는 그 질문을 만든 대본 조각의 시간(정답 구간)이 있다.
교수님 설명(대본) 근거만 비교한다(강의자료 쪽은 시간이 없어 두 방식이 같다).
  - 시점 기준(서비스): `retrieve(…, t)`가 고른 대본 조각 = 멈춘 구간 1 + 앞뒤 5분 안에서 닮은 3 + 영상 전체에서 닮은 2 (겹치면 그만큼 적다)
  - 시점 없이: 같은 개수만큼 영상 전체에서 가장 닮은 조각
지표: 고른 조각 중 정답 구간과 겹치는 것이 하나라도 있으면 적중.
학생이 멈춘 때를 넷으로 바꿔 본다: 세트의 시점(정답 구간 안), 정답 구간이 끝나고 1분 뒤, 3분 뒤, 그리고 대조군으로 15분 넘게 떨어진 엉뚱한 시점.
세트의 시점은 질문을 만든 조각 안에 있어 시점 기준이 유리하게 짜여 있다: 그래서 늦게 멈춘 경우와 엉뚱한 시점을 함께 본다.
크레딧: 질문 임베딩 48개뿐(1크레딧 미만). 숫자는 이 스크립트의 출력만 문서에 쓴다.
근처 조각을 덜어 내는 기준(`retrieve`의 margin, config.NEAR_MARGIN)을 여러 값으로 바꿔 함께 잰다(-1 = 덜어 내지 않음, 11/28 전의 서비스).
사용: python -X utf8 -m eval.time_anchor_eval [margin ...]   (기본: -1 0.05 0.1 0.15 0.2)"""
import json
import os
import random
import sys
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
    margins = [float(x) for x in sys.argv[1:]] or [-1, 0.05, 0.1, 0.15, 0.2]
    items = [it for it in SET["items"] if it["expect"] == "in"]
    vids = {k: corpus.load_video(v) for k, v in SET["videos"].items()}
    qv = gateway.embed([it["q"] for it in items])
    rng = random.Random(1128)
    times = []                                                            # 질문마다 네 가지 멈춘 때 (모든 기준에 같은 시점)
    for it in items:
        chunks, _ = vids[it["v"]]
        lo, hi = it["window"]
        end = max(c["end"] for c in chunks if c["kind"] == "speech")
        far = [s_ for s_ in range(0, int(end), 30) if abs(s_ - (lo + hi) / 2) > 900]
        times.append([it["t"], min(hi + 60, end), min(hi + 180, end), rng.choice(far)])
    total, summary, rows = len(items), {}, []
    print(f"강의 안 질문 {total}개. 칸: 시점 기준 적중 / 시점 없이(같은 조각 수) 적중")
    print(f"{'margin':>7} | " + " | ".join(f"{name:<20}" for name, _ in OFFSETS))
    for m in margins:
        res = {name: [0, 0, []] for name, _ in OFFSETS}
        for qi, (it, v) in enumerate(zip(items, qv)):
            chunks, mat = vids[it["v"]]
            lo, hi = it["window"]
            sims = mat @ v
            sp = [i for i, c in enumerate(chunks) if c["kind"] == "speech"]
            row = {"q": it["q"], "margin": m}
            for (name, _), t in zip(OFFSETS, times[qi]):
                got = [h for h in retrieve(chunks, mat, v, t, margin=m)["hits"] if h["kind"] == "speech"]
                glob = [chunks[i] for i in sorted(sp, key=lambda i: -sims[i])[:len(got)]]
                a, b = any(overlaps(h, lo, hi) for h in got), any(overlaps(c, lo, hi) for c in glob)
                res[name][0] += a
                res[name][1] += b
                res[name][2].append(len(got))
                row[name] = {"t": t, "n": len(got), "시점 기준": a, "시점 없이": b, "어디서": sorted({h["where"] for h in got if overlaps(h, lo, hi)})}
            rows.append(row)
        print(f"{m:>7} | " + " | ".join(f"{res[n][0]:>2}/{total} 대 {res[n][1]:>2}/{total} ({float(np.median(res[n][2])):.0f}개)" for n, _ in OFFSETS))
        summary[str(m)] = {n: {"시점 기준": res[n][0], "시점 없이": res[n][1], "n": total, "조각 수 중앙": float(np.median(res[n][2]))} for n, _ in OFFSETS}
    out = HERE / "out" / f"time_anchor_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"config": {"K_NEAR": config.K_NEAR, "K_GLOBAL": config.K_GLOBAL, "NEAR_WINDOW_SEC": config.NEAR_WINDOW_SEC,
                                          "EMBED_MODEL": config.EMBED_MODEL, "set": "course_set_fin", "margins": margins},
                               "summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", out)


if __name__ == "__main__":
    main()
