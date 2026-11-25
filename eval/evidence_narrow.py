"""근거를 좁히는 방법들을 모델 호출 없이 비교한다 (ADR-0038): 강의 안 질문마다 근거 후보를 골라
  ① 정답 구간(질문을 만든 대본 조각의 시간)과 겹치는 교수님 설명이 근거에 남는가 (놓치면 답을 못 한다)
  ② 근거 개수와 글자 수 (답 모델 입력 토큰의 대부분)
를 센다. ①은 질문 시점 구간을 늘 넣으므로 이 세트(질문 시점이 정답 구간 안)에서는 늘 만점이다. 강의자료 쪽은 정답 표시가 없어 개수만 센다(답이 맞는지는 deepeval_run으로 따로 잰다).
사용: python -X utf8 -m eval.evidence_narrow   (질문 임베딩만 부른다)"""
import json
import os
from pathlib import Path

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_RECORD"] = "1"

from server import config, corpus, gateway  # noqa: E402
from server.retrieve import retrieve  # noqa: E402

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set_fin.json").read_text(encoding="utf-8"))

# 이름: retrieve 인자. 11/25에는 「가장 닮은 근거와의 유사도 차이로 자르기」도 비교했다(차이 0.08에서 글자 -15%, ADR-0038)
CONFIGS = {
    "지금(3+2+쪽5)": {},
    "쪽3": {"k_slide": 3},
    "보충1+쪽3": {"k_global": 1, "k_slide": 3},
    "쪽4": {"k_slide": 4},
    "근처2+보충1+쪽3": {"k_near": 2, "k_global": 1, "k_slide": 3},
    "근처2+보충0+쪽3": {"k_near": 2, "k_global": 0, "k_slide": 3},
    "근처1+보충0+쪽2": {"k_near": 1, "k_global": 0, "k_slide": 2},
}


def main():
    items = [i for i in SET["items"] if i["expect"] == "in"]
    loaded = {key: corpus.load_video(vid) for key, vid in SET["videos"].items()}
    qv = gateway.embed([i["q"] for i in items])
    print(f"강의 안 질문 {len(items)}개, MIN_SIMILARITY {config.MIN_SIMILARITY}")
    out = {}
    for name, kw in CONFIGS.items():
        found = n_hits = n_slide = chars = 0
        for it, v in zip(items, qv):
            chunks, mat = loaded[it["v"]]
            hits = retrieve(chunks, mat, v, float(it["t"]), **kw)["hits"]
            lo, hi = it["window"]
            found += any(h["kind"] == "speech" and h["end"] >= lo and h["start"] <= hi for h in hits)
            n_hits += len(hits)
            n_slide += sum(h["kind"] == "slide" for h in hits)
            chars += sum(len(h["text"]) for h in hits)
        n = len(items)
        out[name] = {"gold_speech_kept": f"{found}/{n}", "hits": round(n_hits / n, 1), "slides": round(n_slide / n, 1), "chars": round(chars / n)}
        print(f"{name:<14} 정답 구간 {found:2}/{n}  근거 {n_hits / n:4.1f}개 (쪽 {n_slide / n:3.1f})  글자 {chars / n:6.0f}")
    return out


if __name__ == "__main__":
    main()
