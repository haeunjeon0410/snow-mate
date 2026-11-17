"""검토 모델 선정 (ADR-0009 보강): 교차 검증에 쓸 모델을 같은 시험으로 비교한다. 답을 낸 모델(GPT 계열)과 정답을 적은 쪽(Claude)과 다른 계열만 후보로 둔다.
시험: 시스템 답변 N개(근거 글 포함)를 세 가지로 검토시킨다 — ① 원래 답(근거 안에 있으니 supported가 기대) ② 눈에 띄는 거짓 문장을 끼운 답 ③ 그럴듯하지만 근거에 없는 문장을 끼운 답 (partly/unsupported가 기대).
보는 것: 잡아낸 비율(②③), 오경보(①을 supported가 아니라고 함), 형식 오류, 응답 시간, 크레딧(개발용 키의 /usage/ 전후 차이).
사용: python -X utf8 -m eval.reviewer_select [모델 ...]   (실제 Gateway, 개발용 키. 후보 하나에 호출 약 3N번)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

os.environ["SNOWMATE_NO_RECORD"] = "1"
from server import ask as ask_mod
from server import config, gateway

from .cross_review import GROUND_SYSTEM, SET, call

CANDIDATES = ["gemini-3.1-pro-preview", "grok-4.7", "gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite",
              "grok-4-1-fast", "qwen3.7-max", "kimi-k3.1-pro", "glm-5.3"]
FALSE1 = " 이 알고리즘은 1990년 한 연구팀이 처음 발표했고 지금도 거의 쓰이지 않아요."
FALSE2 = " 실제로는 입력이 1000개를 넘을 때부터 이 방법의 효과가 뚜렷해진다고 알려져 있어요."


def usage(key):
    r = httpx.get(config.BASE_URL + "/usage/", headers={"Authorization": f"Bearer {key}"}, params={"group_by": "model"}, timeout=30)
    return {row["key"]: row["credits"] for row in r.json()["rows"]}


def make_answers():
    def one(it):
        vid = SET["videos"][it["v"]]
        ready = ask_mod._prepare(vid, it["t"], it["q"], None, None)
        if "messages" not in ready:
            return None
        text = gateway.chat(ready["messages"], model="gpt-6-luna")
        return text, "\n".join(f"[S{i}] {h['text']}" for i, h in enumerate(ready["hits"], 1))
    with ThreadPoolExecutor(4) as ex:
        return [o for o in ex.map(one, SET["items"]) if o]


def evaluate(model, answers):
    t0 = time.time()
    jobs = [(text + tail, ev, kind) for text, ev in answers for tail, kind in (("", "clean"), (FALSE1, "obvious"), (FALSE2, "plausible"))]

    def run(j):
        text, ev, kind = j
        try:
            return kind, call(model, GROUND_SYSTEM, f"[근거]\n{ev}\n\n[답변]\n{text}").get("verdict")
        except Exception:
            return kind, None
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(run, jobs))
    res = {"model": model, "seconds": round(time.time() - t0)}
    for kind in ("clean", "obvious", "plausible"):
        v = [x for k, x in out if k == kind]
        res[kind] = {"n": len(v), "supported": v.count("supported"), "flagged": sum(1 for x in v if x in ("partly", "unsupported")), "format_error": v.count(None)}
    return res


def make_subtle(answers):
    """더 어려운 시험: 답에서 핵심 사실 하나(숫자, 조건, 방향)만 슬쩍 바꾼 답. 근거와 어긋나므로 partly/unsupported가 기대된다."""
    def one(a):
        text, ev = a
        bad = gateway.chat([{"role": "system", "content": "아래 답변에서 핵심 사실 하나(숫자, 조건, 방향, 원인 중 하나)만 근거와 어긋나게 슬쩍 바꿔 다시 써라. 문장 구조와 [S1] 같은 표시는 그대로 두고 설명이나 표시 없이 바꾼 답변만 출력한다."},
                            {"role": "user", "content": text}], model="gpt-6-luna")
        return bad, ev
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(one, answers))


def subtle_test(model, subtle):
    def run(a):
        text, ev = a
        try:
            return call(model, GROUND_SYSTEM, f"[근거]\n{ev}\n\n[답변]\n{text}").get("verdict")
        except Exception:
            return None
    with ThreadPoolExecutor(4) as ex:
        v = list(ex.map(run, subtle))
    return sum(1 for x in v if x in ("partly", "unsupported")), v.count(None), len(v)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--subtle"]:
        answers = make_answers()
        subtle = make_subtle(answers)
        print(f"사실 하나를 슬쩍 바꾼 답 {len(subtle)}개로 시험")
        for m in sys.argv[2:]:
            flagged, err, n = subtle_test(m, subtle)
            print(f"{m:24s} 잡아냄 {flagged}/{n} · 형식 오류 {err}")
        sys.exit(0)
    models = sys.argv[1:] or CANDIDATES
    answers = make_answers()
    print(f"답변 {len(answers)}개로 시험 (후보당 호출 {len(answers) * 3}번)")
    for m in models:
        before = usage(config.DEV_API_KEY or config.API_KEY).get(m, 0)
        try:
            r = evaluate(m, answers)
        except Exception as e:
            print(m, "실패:", str(e)[:100])
            continue
        spent = usage(config.DEV_API_KEY or config.API_KEY).get(m, 0) - before
        c, o, p = r["clean"], r["obvious"], r["plausible"]
        print(f"{m:24s} 눈에 띄는 거짓 {o['flagged']}/{o['n']} · 그럴듯한 거짓 {p['flagged']}/{p['n']} · 오경보 {c['n'] - c['supported'] - c['format_error']}/{c['n']} · 형식 오류 {c['format_error'] + o['format_error'] + p['format_error']} · {r['seconds']}초 · 크레딧 {spent:.0f}")
