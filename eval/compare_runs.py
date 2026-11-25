"""같은 질문 세트를 설정마다 여러 번 돌린 deepeval_run 결과를 나란히 본다 (ADR-0038 재측정).
설정은 각 결과의 summary.retrieve로 묶는다. 강의 안 질문만 본다.
- 실행마다: 답한 수, 근거 충실도(최종, 첫 채점 모델), 0.8 미만 수, 답 관련성, 근거 관련성, 답 모델이 받은 근거 글자, 답 시간(답을 하나씩 만든 실행만)
- 질문마다: 설정 사이 첫 채점 점수 평균의 차이가 큰 것 (모든 실행에서 같은 쪽으로 나빠진 것만)
사용: python -X utf8 -m eval.compare_runs <결과 json>..."""
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path


def key(summary):
    r = summary["retrieve"]
    return f"{r['k_near']}+{r['k_global']}+쪽{r['k_slide']}"


def score(row, name, field="score"):
    v = row.get(name)
    return v.get(field, v.get("score")) if isinstance(v, dict) and "score" in v else None


def main(paths):
    runs = defaultdict(list)
    for p in paths:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        runs[key(d["summary"])].append(d)
    per_q = defaultdict(lambda: defaultdict(list))                  # 질문 -> 설정 -> 첫 채점 점수들
    out = {}
    for cfg, ds in runs.items():
        print(f"\n== {cfg} ({len(ds)}회)")
        agg = defaultdict(list)
        for d in ds:
            ins = [r for r in d["rows"] if r["expect"] == "in"]
            ans = [r for r in ins if r["answered"]]
            fin = [s for r in ans if (s := score(r, "FaithfulnessMetric")) is not None]
            first = [s for r in ans if (s := score(r, "FaithfulnessMetric", "first")) is not None]
            ar = [s for r in ans if (s := score(r, "AnswerRelevancyMetric")) is not None]
            cr = [s for r in ans if (s := score(r, "ContextualRelevancyMetric")) is not None]
            chars = st.mean(r["ctx_chars"] for r in ans) if ans else 0
            secs = sorted(r["sec"] for r in ins) if d["summary"].get("answer_workers", 1) == 1 else []
            row = {"answered": len(ans), "n": len(ins), "faith": st.mean(fin), "faith_first": st.mean(first), "low": sum(x < 0.8 for x in fin),
                   "low_first": sum(x < 0.8 for x in first), "ar": st.mean(ar), "cr": st.mean(cr), "chars": chars, "sec_median": secs[len(secs) // 2] if secs else None}
            for k, v in row.items():
                agg[k].append(v)
            print(f"  답함 {row['answered']}/{row['n']}  충실도 {row['faith']:.3f} (0.8 미만 {row['low']})  첫 채점 {row['faith_first']:.3f} (0.8 미만 {row['low_first']})  "
                  f"답 관련성 {row['ar']:.3f}  근거 관련성 {row['cr']:.3f}  근거 {row['chars']:.0f}자" + (f"  답 시간 중앙 {row['sec_median']}s" if row["sec_median"] else ""))
            for r in ans:
                s = score(r, "FaithfulnessMetric", "first")
                if s is not None:
                    per_q[r["q"]][cfg].append(s)
        out[cfg] = {k: (round(min(v), 3), round(st.mean(v), 3), round(max(v), 3)) if all(isinstance(x, (int, float)) for x in v) else v for k, v in agg.items() if None not in v}
        print("  평균(최소~최대): " + "  ".join(f"{k} {out[cfg][k][1]} ({out[cfg][k][0]}~{out[cfg][k][2]})" for k in ("faith", "faith_first", "low", "ar", "cr", "chars")))
    cfgs = list(runs)
    if len(cfgs) == 2:
        a, b = cfgs
        print(f"\n질문별 첫 채점: {b}가 {a}보다 모든 실행에서 낮고 평균 차이가 0.3 이상인 질문")
        for q, by in per_q.items():
            if len(by[a]) and len(by[b]) and max(by[b]) < min(by[a]) and st.mean(by[a]) - st.mean(by[b]) >= 0.3:
                print(f"  {st.mean(by[a]):.2f} → {st.mean(by[b]):.2f}  {q[:70]}")
        print(f"반대로 {a}가 모든 실행에서 낮은 질문")
        for q, by in per_q.items():
            if len(by[a]) and len(by[b]) and max(by[a]) < min(by[b]) and st.mean(by[b]) - st.mean(by[a]) >= 0.3:
                print(f"  {st.mean(by[a]):.2f} → {st.mean(by[b]):.2f}  {q[:70]}")
    return out


if __name__ == "__main__":
    main(sys.argv[1:])
