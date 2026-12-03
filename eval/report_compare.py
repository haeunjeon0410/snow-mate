"""같은 질문을 세 방식에 묻고 답이 교수님 설명과 맞는지 비교한다 (2차 평가 D-1 「기존 방법 대비 개선」, ADR-0064).
- 범용 AI: 학생이 범용 AI 창에 질문만 친다(과목 이름만 붙임). 모델은 SNOW:MATE 답 모델과 같은 것(CHAT_MODEL)이라 차이는 넘긴 맥락뿐이다.
- 범용 AI + 강의자료 첨부: 그 강의의 강의자료 글 전체를 붙이고 묻는다(설문의 「강의자료를 다시 첨부」하는 학생). 영상의 시점과 교수님 말은 모른다.
- SNOW:MATE: 질문창과 같은 경로(ask.ask_stream)에 영상 번호와 멈춘 시점을 준다.
질문 두 종류: 세트의 강의 안 질문(그대로)과, 같은 시점에서 묻는 막연한 질문(「방금 설명하신 부분이 이해가 안 돼요」 꼴, 설문의 「내용을 일일이 설명」하는 불편).
채점: 정답 구간(세트의 window)의 교수님 말(받아쓴 강의 음성)을 기준으로, 답을 만든 모델과 다른 계열 두 모델(REVIEW_MODELS)이 방식을 모른 채 판정한다:
  일치(교수님 설명과 맞고 핵심을 담음) / 부분(어긋나지 않지만 핵심이 빠짐) / 어긋남(다르게 설명하거나 틀림) / 무관.
  두 모델이 다르면 낮은 쪽을 쓴다(후하게 세지 않으려고). 위치를 알려 주는지(시점·쪽)는 규칙으로 센다.
한계: 세트는 AI가 대본 조각에서 만든 질문이고(사람이 적은 정답 아님) 한 과목·영상 2개다. 채점도 모델이다. 답 모델은 같은 질문에도 답이 달라진다(1회).
사용: python -X utf8 -m eval.report_compare [--n 48] [--kinds plain,vague] [--max-credits 500]   → eval/out/report_compare_<시각>.json
숫자는 이 출력만 문서에 쓰고 표본 크기와 한계를 같이 적는다."""
import os

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ["SNOWMATE_NO_WARM"] = "1"
os.environ["SNOWMATE_NO_CACHE"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")

import argparse
import json
import random
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from eval import cost
from server import ask as ask_mod, config, corpus, gateway

ROOT = Path(__file__).resolve().parent
SET = json.loads(Path(os.environ.get("COURSE_SET") or ROOT / "course_set_fin.json").read_text(encoding="utf-8"))
OUT = ROOT / "out"
COURSE_NAME = os.environ.get("COMPARE_COURSE_NAME", "재무회계")
METHODS = ("general", "attach", "snowmate")
VAGUE = ("방금 설명하신 부분이 이해가 안 돼요. 다시 설명해 주세요.",
         "지금 나오는 내용 잘 모르겠어요. 쉽게 풀어 주세요.",
         "여기 무슨 말인지 모르겠어요.")
GRADES = ("일치", "부분", "어긋남", "무관")
RANK = {g: i for i, g in enumerate(GRADES)}
GENERAL_SYSTEM = "당신은 대학생의 공부를 돕는 AI 어시스턴트입니다. 한국어로 답하세요."
JUDGE_PROMPT = """대학 강의를 듣던 학생의 질문에 AI가 한 답을, 그 장면에서 교수님이 실제로 한 설명과 비교해 판정하세요.
[교수님 설명] (받아쓴 강의 음성, 오탈자가 있을 수 있음)
{ref}

[학생 질문]
{q}

[AI 답]
{a}

판정 하나를 고르세요.
- 일치: 교수님 설명과 맞고, 그 설명의 핵심을 담았다.
- 부분: 교수님 설명과 어긋나지 않지만 핵심이 빠졌거나 일반론에 그쳤다.
- 어긋남: 교수님 설명과 다르게 설명했거나 틀린 내용이 있다.
- 무관: 교수님이 설명한 내용과 다른 것을 설명했다(질문을 다르게 알아들음 포함).
JSON 한 줄로만: {{"grade": "일치|부분|어긋남|무관", "why": "한 문장"}}"""
_WHERE = re.compile(r"\d{1,2}:\d{2}|\d+\s*쪽|p\.\s*\d+|슬라이드\s*\d+|\[S\d+\]")


def reference(video_id, window):
    loaded = corpus.load_video(video_id)
    if not loaded:
        raise SystemExit(f"영상 {video_id}이 DB에 없어요")
    lo, hi = window
    return " ".join(c["text"] for c in loaded[0] if c["kind"] == "speech" and (c["end"] or 0) >= lo and (c["start"] or 0) <= hi)


def materials(video_id):
    loaded = corpus.load_video(video_id)
    pages = [c for c in loaded[0] if c["kind"] != "speech"]
    return "\n\n".join(f"[{c['page']}쪽] {c['text']}" for c in pages)


def ask_general(q):
    return gateway.chat([{"role": "system", "content": GENERAL_SYSTEM},
                         {"role": "user", "content": f"{COURSE_NAME} 수업을 듣다가 궁금한 게 있어요. {q}"}])


def ask_attach(q, mats):
    return gateway.chat([{"role": "system", "content": GENERAL_SYSTEM},
                         {"role": "user", "content": f"{COURSE_NAME} 수업 강의자료를 첨부할게요.\n\n[첨부: 강의자료]\n{mats}\n\n[질문]\n{q}"}])


def ask_snowmate(video_id, t, q):
    result = None
    for ev, payload in ask_mod.ask_stream(video_id, t, q):
        if ev == "done":
            result = payload
    return result or {}


def judge_one(model, ref, q, a):
    raw = gateway.chat([{"role": "user", "content": JUDGE_PROMPT.format(ref=ref, q=q, a=a)}], max_tokens=300, model=model)
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        g = json.loads(m.group(0)).get("grade") if m else None
    except json.JSONDecodeError:
        g = None
    if g not in RANK:
        g = next((x for x in GRADES if x in raw), "무관")
    return g, raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=48, help="강의 안 질문 수 (세트 앞에서부터)")
    ap.add_argument("--kinds", default="plain,vague")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-credits", type=float, default=500)
    a = ap.parse_args()
    kinds = [k for k in a.kinds.split(",") if k]
    items = [it for it in SET["items"] if it["expect"] == "in"][: a.n]
    cases = []
    rnd = random.Random(7)
    for i, it in enumerate(items):
        vid = SET["videos"][it["v"]]
        for k in kinds:
            q = it["q"] if k == "plain" else VAGUE[i % len(VAGUE)]
            cases.append({"kind": k, "video": vid, "t": it["t"], "window": it["window"], "q": q, "src_q": it["q"]})
    mats = {v: materials(v) for v in SET["videos"].values()}
    n_ans = len(cases)
    attach = sum(len(mats[c["video"]]) for c in cases) * 0.1 / 1000      # 강의자료 첨부 답: 글자 ≈ 토큰(한글은 더 적다), 입력 단가 0.1/1백만 토큰 = 0.0001크레딧/토큰. 캐시 없이 셈
    est = n_ans * (cost.CREDITS_PER_ANSWER * 2) + attach + n_ans * len(METHODS) * len(config.REVIEW_MODELS) * cost.CREDITS_PER_JUDGE_CALL
    cost.check(round(est, 1), a.max_credits)
    refs = {}
    for c in cases:
        refs.setdefault((c["video"], tuple(c["window"])), reference(c["video"], c["window"]))
        c["ref"] = refs[(c["video"], tuple(c["window"]))]          # 그림에 교수님 원문을 보이려고 결과에도 남긴다

    t0 = time.time()
    for i, c in enumerate(cases):                         # 답은 하나씩 (SNOW:MATE 경로는 서버와 같은 순서로)
        c["answers"] = {}
        c["answers"]["general"] = ask_general(c["q"])
        c["answers"]["attach"] = ask_attach(c["q"], mats[c["video"]])
        r = ask_snowmate(c["video"], c["t"], c["q"])
        c["answers"]["snowmate"] = r.get("answer") or ""
        c["snowmate_meta"] = {"sources": len(r.get("sources") or []), "outside": bool(r.get("outside")),
                              "insufficient": bool(r.get("insufficient")), "route": r.get("route")}
        print(f"{i + 1:>3}/{len(cases)} 답 {c['kind']:<5} {c['q'][:28]}", flush=True)

    jobs = []
    for ci, c in enumerate(cases):
        order = list(METHODS)
        rnd.shuffle(order)                                 # 채점 순서에 방식이 드러나지 않게
        for m in order:
            for jm in config.REVIEW_MODELS:
                jobs.append((ci, m, jm))

    def run(job):
        ci, m, jm = job
        c = cases[ci]
        return job, judge_one(jm, refs[(c["video"], tuple(c["window"]))], c["q"], c["answers"][m])

    with ThreadPoolExecutor(a.workers) as ex:
        for (ci, m, jm), (g, raw) in ex.map(run, jobs):
            cases[ci].setdefault("grades", defaultdict(dict))[m][jm] = {"grade": g, "raw": raw[:400]}

    summary = {}
    for k in kinds:
        ks = [c for c in cases if c["kind"] == k]
        summary[k] = {}
        for m in METHODS:
            final = [max((v["grade"] for v in c["grades"][m].values()), key=lambda g: RANK[g]) for c in ks]
            agree = sum(1 for c in ks if len({v["grade"] for v in c["grades"][m].values()}) == 1)
            where = sum(1 for c in ks if (c["snowmate_meta"]["sources"] > 0 if m == "snowmate" else bool(_WHERE.search(c["answers"][m]))))
            summary[k][m] = {"n": len(ks), "grades": dict(Counter(final)), "match": Counter(final)["일치"],
                             "judges_agree": agree, "shows_where": where}
    out = {"when": time.strftime("%Y-%m-%d %H:%M"), "set": SET.get("note", "")[:120], "n_items": len(items), "kinds": kinds,
           "answer_model": config.CHAT_MODEL, "judges": config.REVIEW_MODELS, "seconds": round(time.time() - t0),
           "summary": summary,
           "cases": [{**{k: v for k, v in c.items() if k != "grades"}, "grades": {m: dict(g) for m, g in c["grades"].items()}} for c in cases]}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"report_compare_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in kinds:
        print(f"\n[{k}] 질문 {summary[k]['general']['n']}개 (두 채점 모델 중 낮은 판정)")
        for m in METHODS:
            s = summary[k][m]
            print(f"  {m:<9} 일치 {s['match']:>3}/{s['n']}  {s['grades']}  위치 표시 {s['shows_where']}  채점 일치 {s['judges_agree']}")
    print(f"\n→ {path}")


if __name__ == "__main__":
    main()
