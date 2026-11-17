"""교차 검증 (Synapse의 Cross Review 방식을 이 프로젝트에 적용): 만든 쪽(Claude가 정답을 적고, GPT 계열이 답한다)과 다른 계열의 모델이 독립적으로 확인한다.
두 가지를 본다.
  라벨 검증: 사람이 적은 정답 구간(eval/course_set.json의 in 문항)의 대본이 정말 그 질문에 답하는가? 구간 밖의 아무 조각(음성 대조)은 "아니오"가 나와야 한다.
  답 근거 검증: 시스템이 낸 답의 주장들이 근거 글에 실제로 있는가? (근거에 없는 말 = 환각)
검토 모델 사이의 일치와 불일치를 보여 주고, 불일치는 사람이 확인할 목록이다. 모델이 모두 같은 쪽으로 틀릴 수 있으므로 합의는 정답의 증거가 아니라 확인 우선순위일 뿐이다.
사용: python -X utf8 -m eval.cross_review [모델 ...]   (기본: gemini-3.1-pro-preview grok-4.7 deepseek-v4-pro. 실제 Gateway를 부른다)
"""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import ask as ask_mod
from server import config, corpus, gateway

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set.json").read_text(encoding="utf-8"))      # 다른 질문 세트는 COURSE_SET=경로
REVIEWERS = ["gemini-3.1-flash-lite", "grok-4-1-fast"]          # 기본: 값싼 두 모델(Google, xAI). 불일치가 나오면 더 엄격한 grok-4.7로 확인한다 (ADR-0009 보강, F64). 답은 GPT 계열, 정답 표기는 Claude라서 둘과 다른 계열

LABEL_SYSTEM = ("너는 대학 강의 평가 검토자다. [질문]에 대해 [대본]이 답이 되는 내용을 담고 있는지만 판단한다. "
                "답은 JSON 한 줄로만: {\"answers\": \"yes\"|\"partial\"|\"no\", \"why\": \"한 문장\"}. "
                "yes=질문에 직접 답하는 설명이 있음, partial=관련 내용은 있으나 질문의 핵심에는 못 미침, no=관련 없음.")
GROUND_SYSTEM = ("너는 AI 답변 검증자다. [답변]의 주장들이 [근거] 안에 실제로 있는지만 판단한다. 근거에 없는 내용을 사실처럼 말하면 unsupported다. "
                 "'확인되지 않았어요'처럼 근거 없음을 밝힌 문장은 문제가 아니다. "
                 "답은 JSON 한 줄로만: {\"verdict\": \"supported\"|\"partly\"|\"unsupported\", \"unsupported_claims\": [\"근거에 없는 주장\", ...]}.")


def call(model, system, user):
    out = gateway.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=1200, model=model)
    m = re.search(r"\{.*\}", out, re.S)
    try:
        return json.loads(m.group(0)) if m else {"error": out[:80]}
    except Exception:
        return {"error": out[:80]}


def window_text(video_id, lo, hi, cap=4000):
    chunks, _ = corpus.load_video(video_id)
    return " ".join(c["text"] for c in chunks if c["kind"] == "speech" and c["end"] >= lo and c["start"] <= hi)[:cap]


def control_text(video_id, lo, hi, cap=1800):
    """음성 대조: 정답 구간과 겹치지 않는 가운데쯤의 조각 (정답이 아닌 대본)"""
    chunks, _ = corpus.load_video(video_id)
    far = [c for c in chunks if c["kind"] == "speech" and (c["end"] < lo - 600 or c["start"] > hi + 600)]
    return far[len(far) // 2]["text"][:cap] if far else ""


def label_review(models):
    items = [it for it in SET["items"] if it["expect"] == "in"]
    jobs = []
    for it in items:
        vid = SET["videos"][it["v"]]
        jobs.append((it, "정답 구간", window_text(vid, *it["window"])))
        jobs.append((it, "음성 대조", control_text(vid, *it["window"])))
    res = {m: [] for m in models}

    def run(args):
        m, (it, kind, text) = args
        return m, it["q"], kind, call(m, LABEL_SYSTEM, f"[질문]\n{it['q']}\n\n[대본]\n{text}").get("answers")
    with ThreadPoolExecutor(4) as ex:
        for m, q, kind, a in ex.map(run, [(m, j) for m in models for j in jobs]):
            res[m].append((q, kind, a))
    print("\n== 라벨 검증: 사람이 적은 정답 구간이 질문에 답하는가 (yes가 기대) / 음성 대조(no가 기대)")
    for m in models:
        pos = [a for q, k, a in res[m] if k == "정답 구간"]
        neg = [a for q, k, a in res[m] if k == "음성 대조"]
        print(f"  {m}: 정답 구간 yes {pos.count('yes')}/{len(pos)} (partial {pos.count('partial')}, no {pos.count('no')}) · 대조 no {neg.count('no')}/{len(neg)}")
    for it in items:
        votes = {m: next(a for q, k, a in res[m] if q == it["q"] and k == "정답 구간") for m in models}
        if any(v != "yes" for v in votes.values()):
            print(f"  ⚠ 확인 필요(정답 구간 라벨): {it['q']} → {votes}")


def answer_review(models):
    items = SET["items"]

    def answer(it):
        vid = SET["videos"][it["v"]]
        ready = ask_mod._prepare(vid, it["t"], it["q"], None, None)
        if "messages" not in ready:
            return it, None, None
        text = gateway.chat(ready["messages"])
        ev = "\n".join(f"[S{i}] {h['text']}" for i, h in enumerate(ready["hits"], 1))
        return it, text, ev
    with ThreadPoolExecutor(4) as ex:
        outs = [o for o in ex.map(answer, items) if o[1]]
    res = {m: {} for m in models}
    tamper = {m: {} for m in models}
    FALSE = " 이 알고리즘은 1990년 한 연구팀이 처음 발표했고 지금도 거의 쓰이지 않아요."          # 근거에 없는 말을 일부러 끼워 넣어 검토자가 잡는지 본다 (검토자 자체 시험)

    def run(args):
        m, (it, text, ev) = args
        try:
            r = call(m, GROUND_SYSTEM, f"[근거]\n{ev}\n\n[답변]\n{text}")
            t = {} if os.environ.get("NO_TAMPER") else call(m, GROUND_SYSTEM, f"[근거]\n{ev}\n\n[답변]\n{text}{FALSE}")      # NO_TAMPER=1: 큰 질문 세트에서는 검토자 자체 시험을 건너뛴다
        except Exception:                                   # 호출 실패는 형식 오류로 센다
            r, t = {"error": "호출 실패"}, {"error": "호출 실패"}
        return m, it["q"], r, t
    with ThreadPoolExecutor(4) as ex:
        for m, q, r, t in ex.map(run, [(m, o) for m in models for o in outs]):
            res[m][q] = r
            tamper[m][q] = t
    print(f"\n== 답 근거 검증: 답변 {len(outs)}개 (근거 안에 있는 말만 했는가)")
    for m in models:
        v = [r.get("verdict") for r in res[m].values()]
        print(f"  {m}: supported {v.count('supported')}, partly {v.count('partly')}, unsupported {v.count('unsupported')}, 형식 오류 {sum(1 for x in v if x is None)}")
        if not os.environ.get("NO_TAMPER"):
            caught = [t.get("verdict") in ("partly", "unsupported") for t in tamper[m].values()]
            print(f"    검토자 시험(근거 없는 문장을 일부러 끼운 답): 잡아냄 {sum(caught)}/{len(caught)}")
    for it, text, ev in outs:
        vs = {m: res[m][it["q"]].get("verdict") for m in models}
        if len(set(vs.values())) > 1 or any(x not in ("supported", None) for x in vs.values()):
            claims = {m: res[m][it["q"]].get("unsupported_claims") for m in models if res[m][it["q"]].get("unsupported_claims")}
            print(f"  ⚠ 확인 필요: {it['q']} → {vs} {json.dumps(claims, ensure_ascii=False)[:300]}")


if __name__ == "__main__":
    models = sys.argv[1:] or REVIEWERS
    label_review(models)
    answer_review(models)
