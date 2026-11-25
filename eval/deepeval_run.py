"""답의 품질을 표준 지표로 잰다 (DeepEval): 강의 안 질문의 답이 근거에 충실한가, 질문에 맞는가, 가져온 근거가 질문에 맞는가.
강의 밖 질문(강좌 주제, 자료에 없음)은 「강의 밖」 표시·근거 칩 없음·Q&A 길을 우리가 세고, 일반 지식으로 맞는 설명인지는 DeepEval GEval로 채점한다(근거가 없어 충실도는 못 잰다).
무관 질문은 「답하지 않고 안내했는가」, 다른 주차 질문은 「그 자료로 답했는가」를 센다.
- 질문: eval/course_set_fin.json(재무회계 11주차 영상 2개, 다른 계열 모델이 대본 조각에서 만들고 검토 모델 둘이 거른 세트, 사람이 적은 정답 아님). COURSE_SET로 바꾼다.
- 근거(retrieval_context): 답 모델이 실제로 받은 프롬프트의 근거 글(마지막 답 호출). 화면의 근거 칩 글(160자)이 아니다.
- 채점 모델: 답을 만든 모델(gpt-6-luna)과 다른 계열(REVIEW_MODELS[0], 기본 gemini-3.1-flash-lite). 모두 SNOWCHAT 게이트웨이로 부른다.
- 비용: 개발용 키, 끝날 때 이번 실행의 크레딧 사용량을 잔액 차이로 알린다(gateway). 질문 기록·DeepEval 사용 통계는 끈다.
사용: python -X utf8 -m eval.deepeval_run [--n 20] [--other 10] [--all]   → eval/out/deepeval_<시각>.json
숫자는 이 출력만 문서에 쓰고 표본 크기와 한계를 같이 적는다."""
import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"
os.environ.setdefault("DEEPEVAL_DISABLE_DOTENV", "1")

from deepeval.metrics import AnswerRelevancyMetric, ContextualRelevancyMetric, FaithfulnessMetric, GEval  # noqa: E402
from deepeval.models import DeepEvalBaseLLM  # noqa: E402
from deepeval.test_case import LLMTestCase, SingleTurnParams  # noqa: E402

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

    def load_model(self):
        return self.model

    def get_model_name(self):
        return f"snowchat:{self.model}"

    def generate(self, prompt: str, schema=None):
        for attempt in range(3):
            self.calls += 1
            ask = prompt if schema is None else prompt + "\n\nReturn only one JSON object that matches the requested format. No markdown, no extra text."
            out = gateway.chat([{"role": "user", "content": ask}], max_tokens=1500, model=self.model)
            if schema is None:
                return out
            m = re.search(r"\{.*\}", out, re.S)
            try:
                return schema.model_validate(json.loads(m.group(0) if m else out))
            except Exception:
                if attempt == 2:
                    raise
        return None

    async def a_generate(self, prompt: str, schema=None):
        return await asyncio.to_thread(self.generate, prompt, schema)


def pick(items, kind, n):
    pool = [it for it in items if it["expect"] == kind]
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20, help="강의 안 질문 수")
    ap.add_argument("--other", type=int, default=10, help="강의 밖·무관 질문 수(반씩)")
    ap.add_argument("--all", action="store_true", help="세트의 질문 전부 (강의 안, 강의 밖, 무관, 다른 주차)")
    a = ap.parse_args()
    judge = SnowchatJudge(config.REVIEW_MODELS[0])
    metrics = lambda: [FaithfulnessMetric(model=judge, async_mode=False, include_reason=True),          # noqa: E731
                       AnswerRelevancyMetric(model=judge, async_mode=False, include_reason=True),
                       ContextualRelevancyMetric(model=judge, async_mode=False, include_reason=True)]
    from server import corpus
    course_title = corpus.get_meta(next(iter(SET["videos"].values())))["course_title"] or SET.get("course") or ""
    correct = lambda: GEval(name="GeneralCorrectness", model=judge, async_mode=False, threshold=0.5,           # noqa: E731
                            criteria=f"강좌 「{course_title}」의 학생 질문에 대한 답이다. 답이 이 과목의 일반적인 지식으로 사실상 맞는지 본다. "
                                     "틀린 사실, 지어낸 기준·숫자, 질문과 어긋난 설명이 있으면 감점한다. 첫 안내 문장(강의 범위에는 들어가지 않는다는 말)과 짧은 길이는 감점하지 않는다.",
                            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT])
    rows = []
    for item in (pick(SET["items"], "in", 10 ** 6) if a.all else pick(SET["items"], "in", a.n)):
        res, ctx, took = answer(item)
        row = {"q": item["q"], "expect": "in", "answered": not res["insufficient"], "route": res.get("route"), "sec": round(took, 2),
               "answer": res["answer"][:400], "sources": len(res.get("sources") or []), "ctx_chars": len(ctx)}
        if not res["insufficient"] and ctx:
            case = LLMTestCase(input=item["q"], actual_output=re.sub(r"\s*\[S\d+\]", "", res["answer"]), retrieval_context=[ctx])
            for m in metrics():
                try:
                    m.measure(case)
                    row[m.__class__.__name__] = {"score": round(float(m.score), 3), "reason": (m.reason or "")[:300]}
                except Exception as e:
                    row[m.__class__.__name__] = {"error": str(e)[:200]}
        rows.append(row)
        print(f"in   {row['sec']:5.1f}s answered={row['answered']!s:5} " + " ".join(f"{k[:5]}={v.get('score')}" for k, v in row.items() if isinstance(v, dict)), flush=True)
    for kind in ("extension", "unrelated", "elsewhere"):
        for item in (pick(SET["items"], kind, 10 ** 6) if a.all else pick(SET["items"], kind, a.other // 2) if kind != "elsewhere" else []):
            res, _, took = answer(item)
            if kind == "elsewhere":                                       # 다른 주차: 그 자료로 답했나
                ok = res.get("route") == "elsewhere" and not res["insufficient"]
            elif kind == "unrelated":                                     # 무관: 답하지 않고 안내만 했나
                ok = bool(res["insufficient"]) and res.get("route") == "unrelated"
            else:                                                         # 강의 밖: 표시를 달고 근거 칩 없이 답하고 Q&A 길을 남겼나 (거절도 지어내지 않은 것이라 따로 센다)
                ok = bool(res.get("outside")) and res["answer"].startswith(ask_mod.OUTSIDE_LEAD) and not res.get("sources") and bool(res.get("draft"))
            row = {"q": item["q"], "expect": kind, "ok": ok, "route": res.get("route"), "outside": bool(res.get("outside")), "sec": round(took, 2), "answer": res["answer"][:600]}
            if kind == "extension" and res.get("outside"):
                m = correct()
                try:
                    m.measure(LLMTestCase(input=item["q"], actual_output=res["answer"]))
                    row["GeneralCorrectness"] = {"score": round(float(m.score), 3), "reason": (m.reason or "")[:300]}
                except Exception as e:
                    row["GeneralCorrectness"] = {"error": str(e)[:200]}
            rows.append(row)
            print(f"{kind[:4]} {took:5.1f}s ok={ok} route={res.get('route')} " + " ".join(f"{k[:5]}={v.get('score')}" for k, v in row.items() if isinstance(v, dict)), flush=True)

    def mean(name):
        xs = [r[name]["score"] for r in rows if isinstance(r.get(name), dict) and "score" in r[name]]
        return (round(sum(xs) / len(xs), 3), len(xs), sum(x >= 0.5 for x in xs)) if xs else (None, 0, 0)
    ins = [r for r in rows if r["expect"] == "in"]
    others = [r for r in rows if r["expect"] != "in"]
    summary = {
        "set": SET.get("course"), "retrieve": {"k_near": config.K_NEAR, "k_global": config.K_GLOBAL, "k_slide": config.K_SLIDE},
        "prompt_chars_answered": round(sum(r["ctx_chars"] for r in ins if r["answered"]) / max(1, sum(r["answered"] for r in ins))),
        "judge": judge.get_model_name(), "answer_model": config.CHAT_MODEL, "judge_calls": judge.calls,
        "in_answered": f"{sum(r['answered'] for r in ins)}/{len(ins)}",
        **{name: {"mean": m[0], "n": m[1], "pass@0.5": m[2]} for name in ("FaithfulnessMetric", "AnswerRelevancyMetric", "ContextualRelevancyMetric", "GeneralCorrectness") for m in [mean(name)]},
        "extension_refused": f"{sum(r['expect'] == 'extension' and not r['outside'] for r in others)}/{sum(r['expect'] == 'extension' for r in others)}",
        "handled_as_designed": f"{sum(r['ok'] for r in others)}/{len(others)}",
        **{f"ok_{k}": f"{sum(r['ok'] for r in others if r['expect'] == k)}/{sum(r['expect'] == k for r in others)}" for k in ("extension", "unrelated", "elsewhere")},
        "sec_median_in": sorted(r["sec"] for r in ins)[len(ins) // 2] if ins else None,
        "sec_median_other": sorted(r["sec"] for r in others)[len(others) // 2] if others else None,
    }
    OUT.mkdir(exist_ok=True)
    path = OUT / f"deepeval_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("→", path)


if __name__ == "__main__":
    main()
