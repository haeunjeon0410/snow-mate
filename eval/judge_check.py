"""채점 모델을 잰다 (ADR-0040): 같은 답을 여러 번 채점해 채점의 흔들림을 보고, 숫자 하나를 틀리게 바꾼 답을 잡는지 본다.
- 입력: `deepeval_run --no-judge`가 저장한 답과 근거(답 모델이 받은 프롬프트).
- 근거 모양(lump, split, cited, eval/judge_ctx.py)마다, 채점 모델마다, 근거 충실도(DeepEval Faithfulness)를 R번.
- 틀린 답: 답의 첫 숫자를 근거에 있는 다른 숫자로 바꾼 것(다른 예제의 숫자를 쓴 오류를 흉내 냄). 0.8 미만이면 「잡았다」.
- 맞다고 확인한 답: 강의 원문(질문 시점 구간)과 사람이 대조해 맞았던 숫자 질문(KNOWN_RIGHT). 0.8 이상이면 「맞게 봤다」.
사용: python -X utf8 -m eval.judge_check <저장한 json> [--modes cited] [--judges gemini-3.1-flash-lite] [--r 2] [--max-credits 300]
숫자는 이 출력만 문서에 쓰고 표본 크기와 한계를 같이 적는다."""
import argparse
import json
import re
import statistics as st
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from deepeval.metrics import FaithfulnessMetric
from deepeval.test_case import LLMTestCase

from eval import cost
from eval.deepeval_run import OUT, SnowchatJudge
from eval.judge_ctx import context_for, excerpts, wrong_number

# 11/25 강의 원문과 대조해 답의 숫자가 맞았던 질문 (질문 글의 일부). 채점 모델은 이 답들을 0~0.67로 깎은 적이 있다.
KNOWN_RIGHT = ["연장 선택권을 행사하면 리스 기간을 추가로 몇 년", "매수선택권의 행사가액은 얼마", "보증한 잔존가치가 500만 원",
               "10%의 이자 수익률을 얻기 위해", "최종적으로 들어오는 돈은 얼마"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("saved")
    ap.add_argument("--modes", default="cited")                 # 11/25에 세 모양을 비교해 cited로 정했다(ADR-0040). 다시 비교할 때만 lump,split을 더한다
    ap.add_argument("--judges", default="gemini-3.1-flash-lite")
    ap.add_argument("--r", type=int, default=2)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--max-credits", type=float, default=cost.DEFAULT_MAX_CREDITS, help="어림 크레딧이 이보다 크면 시작하지 않는다 (11/25 기본 설정 3모양×3회는 약 1,000크레딧이었다)")
    a = ap.parse_args()
    rows = json.loads(Path(a.saved).read_text(encoding="utf-8"))["rows"]
    cases = []
    for r in rows:
        if r.get("expect") != "in" or not r.get("answered") or not r.get("prompt"):
            continue
        known = any(k in r["q"] for k in KNOWN_RIGHT)
        cases.append({"q": r["q"], "answer": r["answer"], "prompt": r["prompt"], "kind": "known_right" if known else "original"})
        bad = wrong_number(r["answer"], excerpts(r["prompt"]))
        if bad:
            cases.append({"q": r["q"], "answer": bad, "prompt": r["prompt"], "kind": "wrong_number", "cite_from": r["answer"]})
    judges = {m: SnowchatJudge(m) for m in a.judges.split(",")}
    jobs = [(j, mode, i, rep) for j in judges for mode in a.modes.split(",") for i in range(len(cases)) for rep in range(a.r)]
    cost.check(cost.judge_check_estimate(len(cases), len(a.modes.split(",")), len(judges), a.r), a.max_credits)
    print(f"답 {sum(c['kind'] != 'wrong_number' for c in cases)}개(맞다고 확인 {sum(c['kind'] == 'known_right' for c in cases)}), 틀린 숫자 답 {sum(c['kind'] == 'wrong_number' for c in cases)}개, 채점 {len(jobs)}번", flush=True)

    def one(job):
        j, mode, i, rep = job
        c = cases[i]
        ctx = context_for(c["prompt"], c.get("cite_from", c["answer"]), mode)       # 틀린 답도 원래 답이 인용한 조각으로 본다
        m = FaithfulnessMetric(model=judges[j], async_mode=False, include_reason=False)
        try:
            m.measure(LLMTestCase(input=c["q"], actual_output=re.sub(r"\s*\[S\d+\]", "", c["answer"]), retrieval_context=ctx))
            return job, float(m.score)
        except Exception as e:
            return job, f"error: {str(e)[:120]}"

    t0 = time.time()
    scores = defaultdict(dict)                          # (judge, mode) -> {(i, rep): score}
    with ThreadPoolExecutor(a.workers) as ex:
        for n, (job, s) in enumerate(ex.map(one, jobs), 1):
            scores[(job[0], job[1])][(job[2], job[3])] = s
            if n % 50 == 0:
                print(f"  {n}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)

    report = {}
    for (j, mode), got in scores.items():
        ok = {k: v for k, v in got.items() if isinstance(v, float)}
        by_kind = lambda kind: [i for i, c in enumerate(cases) if c["kind"] == kind]      # noqa: E731
        right = by_kind("original") + by_kind("known_right")
        rep_means = [st.mean(ok[(i, rep)] for i in right if (i, rep) in ok) for rep in range(a.r)]
        spread = [max(v) - min(v) for i in right for v in [[ok[(i, rep)] for rep in range(a.r) if (i, rep) in ok]] if len(v) > 1]
        flip = sum(1 for i in right if len({ok[(i, rep)] >= 0.8 for rep in range(a.r) if (i, rep) in ok}) > 1)
        known = [ok[(i, rep)] for i in by_kind("known_right") for rep in range(a.r) if (i, rep) in ok]
        wrong = [ok[(i, rep)] for i in by_kind("wrong_number") for rep in range(a.r) if (i, rep) in ok]
        report[f"{j}/{mode}"] = {
            "answers_mean_per_run": [round(x, 3) for x in rep_means],
            "answers_low_per_run(<0.8)": [sum(1 for i in right if ok.get((i, rep), 1) < 0.8) for rep in range(a.r)],
            "same_answer_spread_mean": round(st.mean(spread), 3) if spread else None,
            "answers_flipping_0.8": f"{flip}/{len(right)}",
            "known_right_ok(>=0.8)": f"{sum(x >= 0.8 for x in known)}/{len(known)}",
            "wrong_number_caught(<0.8)": f"{sum(x < 0.8 for x in wrong)}/{len(wrong)}",
            "errors": len(got) - len(ok),
            "judge_calls": judges[j].calls,
        }
    out = {"saved": a.saved, "r": a.r, "cases": [{k: v for k, v in c.items() if k != "prompt"} for c in cases],
           "scores": {k: {f"{i}:{rep}": v for (i, rep), v in got.items()} for k, got in ((f"{j}/{m}", g) for (j, m), g in scores.items())},
           "report": report}
    path = OUT / f"judge_check_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    print("→", path)


if __name__ == "__main__":
    sys.exit(main())
