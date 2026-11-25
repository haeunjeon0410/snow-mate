"""답의 품질을 표준 지표로 잰다 (DeepEval): 강의 안 질문의 답이 근거에 충실한가, 질문에 맞는가, 가져온 근거가 질문에 맞는가.
강의 밖 질문(강좌 주제, 자료에 없음)은 「강의 밖」 표시·근거 칩 없음·Q&A 길을 우리가 세고, 일반 지식으로 맞는 설명인지는 DeepEval GEval로 채점한다(근거가 없어 충실도는 못 잰다).
무관 질문은 「답하지 않고 안내했는가」, 다른 주차 질문은 「그 자료로 답했는가」를 센다.
- 질문: eval/course_set_fin.json(재무회계 11주차 영상 2개, 다른 계열 모델이 대본 조각에서 만들고 검토 모델 둘이 거른 세트, 사람이 적은 정답 아님). COURSE_SET로 바꾼다.
- 근거(retrieval_context): 답 모델이 실제로 받은 프롬프트의 근거 조각(마지막 답 호출). 근거 충실도는 답이 인용한 조각만(--ctx cited), 근거 관련성은 조각마다 본다(ADR-0040).
- 채점 모델: 답을 만든 모델(gpt-6-luna)과 다른 계열 둘(REVIEW_MODELS, 기본 gemini-3.1-flash-lite, grok-4-1-fast). 근거 충실도는 첫 모델이 0.8 미만으로 깎을 때만 둘째 모델에게 묻고 높은 쪽을 쓴다. 모두 SNOWCHAT 게이트웨이로 부른다.
- 답은 하나씩 만든다(답 시간을 재려고). 채점은 끝난 뒤 동시에(--workers).
- 비용: 시작 전에 크레딧을 어림하고 상한(--max-credits, 기본 300)을 넘으면 시작하지 않는다(eval/cost.py). 끝날 때 실제 사용량을 잔액 차이로 알린다(gateway). 질문 기록·DeepEval 사용 통계는 끈다.
- 지표는 결정에 쓰는 것만 켠다(--metrics, 기본 faith,gc). 기준선은 eval/out의 이전 결과를 다시 쓰고(eval/compare_runs.py) 바꾼 설정만 새로 돌린다.
사용: python -X utf8 -m eval.deepeval_run [--n 20] [--other 10] [--all] [--metrics faith,gc] [--max-credits 300]   → eval/out/deepeval_<시각>.json
숫자는 이 출력만 문서에 쓰고 표본 크기와 한계를 같이 적는다."""
import argparse
import asyncio
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"
os.environ.setdefault("DEEPEVAL_DISABLE_DOTENV", "1")

from deepeval.metrics import AnswerRelevancyMetric, ContextualRelevancyMetric, FaithfulnessMetric, GEval  # noqa: E402
from deepeval.models import DeepEvalBaseLLM  # noqa: E402
from deepeval.test_case import LLMTestCase, SingleTurnParams  # noqa: E402

from eval import cost  # noqa: E402
from eval.judge_ctx import context_for, fix_backslashes  # noqa: E402
from server import ask as ask_mod  # noqa: E402
from server import config, gateway  # noqa: E402

ROOT = Path(__file__).resolve().parent
SET = json.loads(Path(os.environ.get("COURSE_SET") or ROOT / "course_set_fin.json").read_text(encoding="utf-8"))
OUT = ROOT / "out"


class SnowchatJudge(DeepEvalBaseLLM):
    """DeepEval 채점 모델을 SNOWCHAT 게이트웨이로: 구조화 출력(schema)을 달라고 하면 JSON만 받아 그 모양으로 읽는다."""

    def __init__(self, model: str):
        self.model = model
        self.calls = 0
        self._lock = threading.Lock()

    def load_model(self):
        return self.model

    def get_model_name(self):
        return f"snowchat:{self.model}"

    def generate(self, prompt: str, schema=None):
        for attempt in range(3):
            with self._lock:                                             # 채점은 여러 스레드에서 돈다
                self.calls += 1
            ask = prompt if schema is None else prompt + "\n\nReturn only one JSON object that matches the requested format. No markdown, no extra text."
            out = gateway.chat([{"role": "user", "content": ask}], max_tokens=1500, model=self.model)
            if schema is None:
                return out
            m = re.search(r"\{.*\}", out, re.S)
            raw = m.group(0) if m else out
            try:
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:                             # 강의자료의 원 표시(역슬래시 + 금액)를 그대로 옮겨 쓴 경우
                    data = json.loads(fix_backslashes(raw))
                return schema.model_validate(data)
            except Exception:
                if attempt == 2:
                    raise
        return None

    async def a_generate(self, prompt: str, schema=None):
        return await asyncio.to_thread(self.generate, prompt, schema)


def _measure(metric, case) -> dict:
    metric.measure(case)
    return {"score": round(float(metric.score), 3), "reason": (metric.reason or "")[:300]}


def pick(items, kind, n):
    pool = [it for it in items if it["expect"] == kind]
    if n <= 0:
        return []
    if n >= len(pool):
        return pool
    step = len(pool) / n
    return [pool[int(i * step)] for i in range(n)]                       # 고르게 (앞 영상에만 몰리지 않게)


def answer(item):
    """질문 하나: 답과, 답 모델이 실제로 받은 근거 글."""
    seen = []

    def llm(messages):
        seen.append(messages)
        return gateway.chat(messages)
    vid = SET["videos"][item["v"]]
    t0 = time.perf_counter()
    res = ask_mod.ask(vid, float(item["t"]), item["q"], llm=llm)
    took = time.perf_counter() - t0
    ctx = seen[-1][-1]["content"] if seen else ""
    return res, ctx, took


SECOND_OPINION_BELOW = 0.8      # 첫 채점 모델의 근거 충실도가 이보다 낮으면 다른 계열 모델에게 한 번 더 묻고 높은 쪽을 쓴다 (ADR-0040)


def faithfulness(case, judges):
    """근거 충실도: 첫 채점 모델이 크게 깎으면 둘째 모델의 의견을 듣는다. 두 점수를 함께 남긴다."""
    m = FaithfulnessMetric(model=judges[0], async_mode=False, include_reason=True)
    m.measure(case)
    out = {"score": round(float(m.score), 3), "first": round(float(m.score), 3), "reason": (m.reason or "")[:300]}
    if m.score < SECOND_OPINION_BELOW and len(judges) > 1:
        m2 = FaithfulnessMetric(model=judges[1], async_mode=False, include_reason=True)
        m2.measure(case)
        out.update(second=round(float(m2.score), 3), second_reason=(m2.reason or "")[:300], score=round(max(float(m.score), float(m2.score)), 3))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20, help="강의 안 질문 수")
    ap.add_argument("--other", type=int, default=10, help="강의 밖·무관 질문 수(반씩)")
    ap.add_argument("--all", action="store_true", help="세트의 질문 전부 (강의 안, 강의 밖, 무관, 다른 주차)")
    ap.add_argument("--ctx", choices=("lump", "split", "cited"), default=os.environ.get("JUDGE_CTX", "cited"), help="근거 충실도 채점에 넘기는 근거 모양 (eval/judge_ctx.py)")
    ap.add_argument("--no-judge", action="store_true", help="답과 근거만 저장한다 (eval/judge_check.py로 같은 답을 여러 번 채점할 때)")
    ap.add_argument("--workers", type=int, default=int(os.environ.get("JUDGE_WORKERS", "12")), help="채점을 동시에 몇 개 돌리나")
    ap.add_argument("--answer-workers", type=int, default=1, help="답을 동시에 몇 개 만드나 (1보다 크면 답 시간 숫자는 쓰지 않는다)")
    ap.add_argument("--metrics", default="faith,gc", help="켤 채점: faith(근거 충실도), gc(강의 밖 일반 지식), ar(답 관련성), cr(근거 관련성, 비쌈). 결정에 쓰는 것만 켠다")
    ap.add_argument("--max-credits", type=float, default=cost.DEFAULT_MAX_CREDITS, help="어림 크레딧이 이보다 크면 시작하지 않는다")
    a = ap.parse_args()
    metrics = {m.strip() for m in a.metrics.split(",") if m.strip()}
    unknown = metrics - set(cost.JUDGE_CALLS)
    if unknown:
        raise SystemExit(f"알 수 없는 지표: {', '.join(sorted(unknown))}")
    judges = [SnowchatJudge(m) for m in config.REVIEW_MODELS[:2]]
    judge = judges[0]
    from server import corpus
    course_title = corpus.get_meta(next(iter(SET["videos"].values())))["course_title"] or SET.get("course") or ""
    correct = lambda: GEval(name="GeneralCorrectness", model=judge, async_mode=False, threshold=0.5,           # noqa: E731
                            criteria=f"강좌 「{course_title}」의 학생 질문에 대한 답이다. 답이 이 과목의 일반적인 지식으로 사실상 맞는지 본다. "
                                     "틀린 사실, 지어낸 기준·숫자, 질문과 어긋난 설명이 있으면 감점한다. 짧은 길이는 감점하지 않는다. 이 질문이 강의 범위 안인지 밖인지는 판단하지 않는다.",
                            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT])

    # 1) 답: 기본은 하나씩 (답 시간을 동시 호출과 섞지 않으려고). --answer-workers를 올리면 빨라지지만 시간 숫자는 쓰지 않는다
    todo = [("in", it) for it in (pick(SET["items"], "in", 10 ** 6) if a.all else pick(SET["items"], "in", a.n))]
    todo += [(kind, it) for kind in ("extension", "unrelated", "elsewhere")
             for it in (pick(SET["items"], kind, 10 ** 6) if a.all else pick(SET["items"], kind, a.other // 2) if kind != "elsewhere" else [])]
    n_in = sum(k == "in" for k, _ in todo)
    cost.check(cost.estimate(n_in, len(todo) - n_in, sum(k == "extension" for k, _ in todo), metrics, judge=not a.no_judge), a.max_credits)
    with ThreadPoolExecutor(a.answer_workers) as ex:
        answered = list(ex.map(lambda x: answer(x[1]), todo))
    rows, jobs = [], []
    for (kind, item), (res, ctx, took) in zip(todo, answered):
        if kind != "in":
            continue
        row = {"q": item["q"], "expect": "in", "answered": not res["insufficient"], "route": res.get("route"), "sec": round(took, 2),
               "answer": res["answer"], "prompt": ctx, "sources": len(res.get("sources") or []), "ctx_chars": len(ctx), "v": item["v"], "t": item["t"]}
        if not res["insufficient"] and ctx and not a.no_judge:
            bare = re.sub(r"\s*\[S\d+\]", "", res["answer"])
            if "faith" in metrics:
                jobs.append((row, "FaithfulnessMetric", lambda b=bare, c=ctx, ans=res["answer"], q=item["q"]: faithfulness(LLMTestCase(input=q, actual_output=b, retrieval_context=context_for(c, ans, a.ctx)), judges)))
            if "ar" in metrics:
                jobs.append((row, "AnswerRelevancyMetric", lambda b=bare, q=item["q"]: _measure(AnswerRelevancyMetric(model=judge, async_mode=False, include_reason=True), LLMTestCase(input=q, actual_output=b))))
            if "cr" in metrics:                                      # 조각마다 질문에 맞는지 본다(덩어리 하나로 넘기면 일부만 맞아도 낮게 나왔다, ADR-0038). 조각마다 호출이라 비싸다
                jobs.append((row, "ContextualRelevancyMetric", lambda b=bare, c=ctx, ans=res["answer"], q=item["q"]: _measure(ContextualRelevancyMetric(model=judge, async_mode=False, include_reason=True),
                                                                                                                             LLMTestCase(input=q, actual_output=b, retrieval_context=context_for(c, ans, "split")))))
        rows.append(row)
        print(f"in   {row['sec']:5.1f}s answered={row['answered']!s:5}", flush=True)
    for (kind, item), (res, _, took) in zip(todo, answered):
        if kind == "in":
            continue
        if kind == "elsewhere":                                       # 다른 주차: 그 자료로 답했나
            ok = res.get("route") == "elsewhere" and not res["insufficient"]
        elif kind == "unrelated":                                     # 무관: 답하지 않고 안내만 했나
            ok = bool(res["insufficient"]) and res.get("route") == "unrelated"
        else:                                                         # 강의 밖: 표시를 달고 근거 칩 없이 답하고 Q&A 길을 남겼나 (거절도 지어내지 않은 것이라 따로 센다)
            ok = bool(res.get("outside")) and res["answer"].startswith(ask_mod.OUTSIDE_LEAD) and not res.get("sources") and bool(res.get("draft"))
        row = {"q": item["q"], "expect": kind, "ok": ok, "route": res.get("route"), "outside": bool(res.get("outside")), "sec": round(took, 2), "answer": res["answer"]}
        if kind == "extension" and res.get("outside") and not a.no_judge and "gc" in metrics:          # 서버가 붙인 첫 안내 문장은 빼고 설명만 채점한다 (안내를 「핵심 주제를 범위 밖이라 잘못 말함」으로 깎았다)
            body = res["answer"][len(ask_mod.OUTSIDE_LEAD):].strip() if res["answer"].startswith(ask_mod.OUTSIDE_LEAD) else res["answer"]
            jobs.append((row, "GeneralCorrectness", lambda q=item["q"], ans=body: _measure(correct(), LLMTestCase(input=q, actual_output=ans))))
        rows.append(row)
        print(f"{kind[:4]} {took:5.1f}s ok={ok} route={res.get('route')}", flush=True)

    # 2) 채점: 동시에
    def run(job):
        row, name, fn = job
        try:
            return row, name, fn()
        except Exception as e:
            return row, name, {"error": str(e)[:200]}
    t0 = time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        for n, (row, name, got) in enumerate(ex.map(run, jobs), 1):
            row[name] = got
            if n % 20 == 0 or n == len(jobs):
                print(f"채점 {n}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)

    def mean(name):
        xs = [r[name]["score"] for r in rows if isinstance(r.get(name), dict) and "score" in r[name]]
        return (round(sum(xs) / len(xs), 3), len(xs), sum(x >= 0.5 for x in xs)) if xs else (None, 0, 0)
    ins = [r for r in rows if r["expect"] == "in"]
    others = [r for r in rows if r["expect"] != "in"]
    summary = {
        "set": SET.get("course"), "retrieve": {"k_near": config.K_NEAR, "k_global": config.K_GLOBAL, "k_slide": config.K_SLIDE},
        "prompt_chars_answered": round(sum(r["ctx_chars"] for r in ins if r["answered"]) / max(1, sum(r["answered"] for r in ins))),
        "judge": judge.get_model_name(), "second_judge": judges[1].get_model_name() if len(judges) > 1 else None, "judge_ctx": a.ctx, "metrics": sorted(metrics),
        "answer_model": config.CHAT_MODEL, "judge_calls": [j.calls for j in judges], "judge_sec": round(time.time() - t0),
        "faithfulness_second_opinions": sum(1 for r in rows if isinstance(r.get("FaithfulnessMetric"), dict) and "second" in r["FaithfulnessMetric"]),
        "in_answered": f"{sum(r['answered'] for r in ins)}/{len(ins)}",
        **{name: {"mean": m[0], "n": m[1], "pass@0.5": m[2]} for name in ("FaithfulnessMetric", "AnswerRelevancyMetric", "ContextualRelevancyMetric", "GeneralCorrectness") for m in [mean(name)]},
        "extension_refused": f"{sum(r['expect'] == 'extension' and not r['outside'] for r in others)}/{sum(r['expect'] == 'extension' for r in others)}",
        "handled_as_designed": f"{sum(r['ok'] for r in others)}/{len(others)}",
        **{f"ok_{k}": f"{sum(r['ok'] for r in others if r['expect'] == k)}/{sum(r['expect'] == k for r in others)}" for k in ("extension", "unrelated", "elsewhere")},
        "answer_workers": a.answer_workers,                           # 1보다 크면 아래 답 시간은 동시 호출이 섞인 값이라 쓰지 않는다
        "sec_median_in": sorted(r["sec"] for r in ins)[len(ins) // 2] if ins and a.answer_workers == 1 else None,
        "sec_median_other": sorted(r["sec"] for r in others)[len(others) // 2] if others and a.answer_workers == 1 else None,
    }
    OUT.mkdir(exist_ok=True)
    path = OUT / f"deepeval_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("→", path)


if __name__ == "__main__":
    main()
