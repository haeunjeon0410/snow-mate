"""영상 후 요약·강조·확인퀴즈의 품질을 다른 계열 모델 두 개로 잰다 (R15). 만든 모델과 다른 모델이 대본을 읽고 판정한다.
  요약: 각 요약 문장이 그 시각 앞뒤 대본에 근거가 있는가(supported/partly/unsupported), 요약이 영상 길이의 몇 %를 덮는가(10분 구간 중 요약이 하나라도 있는 구간).
  강조: 골라 낸 문장이 교수님이 학생에게 실제로 강조한 말인가(yes/no). 놓친 강조(재현율)는 잴 수 없다: 말버릇이 없는 강조는 대본에 표시가 없다.
  퀴즈: 정답을 가린 채 대본 앞뒤를 보고 푼 모델이 정답과 같은 보기를 고르는가, 정답 위치가 고르게 섞였는가.
사용: python -X utf8 -m eval.learn_eval [영상id ...]   (기본: 대본이 있는 영상 전부. 실제 Gateway를 부른다. 요약·퀴즈가 아직 없으면 만든다)
한계: 영상 4개, 문제 20개 안팎이라 숫자는 대략의 경향이다. 판정 모델도 틀릴 수 있어 두 모델의 일치도 같이 본다."""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import corpus, gateway, learn

REVIEWERS = ["gemini-3.1-flash-lite", "grok-4-1-fast"]
WINDOW = 240            # 요약·문제의 시각 앞뒤로 읽는 대본 길이(초)
OUT = Path(__file__).parent / "out" / "learn_eval.json"


def window(chunks, t):
    return "\n".join(f"[{learn.fmt(c['start'])}] {c['text']}" for c in chunks if t - WINDOW <= c["start"] <= t + WINDOW)


def ask_json(model, system, user):
    out = gateway.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=600, model=model)
    m = re.search(r"\{.*\}", out, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except Exception:
        return {}


SUPPORT = ("너는 강의 요약 검증자다. [요약 문장]의 내용이 [대본]에 실제로 있는지만 판단한다. "
           "JSON 한 줄로만: {\"v\": \"supported\"|\"partly\"|\"unsupported\"}. supported=대본이 그 내용을 말한다, partly=일부만 말하거나 과장·일반화했다, unsupported=대본에 없다.")
EMPH = ("너는 강의 분석가다. [문장]이 교수님이 학생에게 '중요하다, 시험에 나온다, 꼭 알아야 한다, 주의하라'처럼 강조하는 말인지 [앞뒤 대본]을 보고 판단한다. 단순 안내(숙제 제출, 출결)나 일반 설명은 no. "
        "JSON 한 줄로만: {\"v\": \"yes\"|\"no\"}.")
SOLVE = ("너는 학생이다. [대본]만 보고 [문제]의 정답 보기 번호(1부터)를 고른다. 대본에 근거가 없으면 0. JSON 한 줄로만: {\"a\": 번호}.")


def evaluate(video_id):
    chunks, _ = learn._speech(video_id)
    dur = chunks[-1]["end"]
    s = learn.summary(video_id)
    q = learn.quiz(video_id) if hasattr(learn, "quiz") else {"items": []}          # 확인 퀴즈는 제품에서 뺐다(F87~F90은 그 전에 잰 값): 지금은 요약·강조만 잰다
    jobs = []
    for p in s["points"]:
        jobs.append(("point", p, SUPPORT, f"[요약 문장]\n{p['text']}\n\n[대본]\n{window(chunks, p['t'])}"))
    for e in s["emphasis"]:
        jobs.append(("emph", e, EMPH, f"[문장]\n{e['quote']}\n\n[앞뒤 대본]\n{window(chunks, e['t'])}"))
    for it in q["items"]:
        opts = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(it["choices"]))
        jobs.append(("quiz", it, SOLVE, f"[문제]\n{it['q']}\n{opts}\n\n[대본]\n{window(chunks, it['t'])}"))
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda j: [ask_json(m, j[2], j[3]) for m in REVIEWERS], jobs))
    out = {"video": video_id, "minutes": round(dur / 60), "points": [], "emph": [], "quiz": []}
    for (kind, item, _, _), votes in zip(jobs, res):
        if kind == "point":
            out["points"].append({"t": item["t"], "text": item["text"], "v": [v.get("v") for v in votes]})
        elif kind == "emph":
            out["emph"].append({"t": item["t"], "label": item["label"], "quote": item["quote"], "v": [v.get("v") for v in votes]})
        else:
            out["quiz"].append({"t": item["t"], "q": item["q"], "key": item["answer"] + 1, "v": [v.get("a") for v in votes], "emphasized": item.get("emphasized")})
    bins = {int(p["t"] // 600) for p in s["points"]}
    out["coverage"] = round(len(bins) / max(1, int(dur // 600) + 1), 2)
    out["candidates"] = s.get("candidates")
    out["answer_positions"] = [it["answer"] + 1 for it in q["items"]]
    return out


def rate(rows, ok):
    return [round(sum(ok(r, i) for r in rows) / max(1, len(rows)), 2) for i in range(len(REVIEWERS))]


def main():
    ids = sys.argv[1:]
    if not ids:
        with corpus.connect() as con:
            ids = [r[0] for r in con.execute("SELECT video_id FROM chunks WHERE kind='speech' GROUP BY video_id").fetchall()]
    results = [evaluate(v) for v in ids]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    pts = [p for r in results for p in r["points"]]
    em = [e for r in results for e in r["emph"]]
    qz = [x for r in results for x in r["quiz"]]
    print(f"영상 {len(results)}개 | 요약 문장 {len(pts)} | 강조 {len(em)} | 문제 {len(qz)} | 판정 모델 {REVIEWERS}")
    print("요약이 영상을 덮는 비율(10분 구간 중):", [f"{r['video'][:8]} {r['coverage']}" for r in results])
    print("요약 supported 비율:", rate(pts, lambda r, i: r["v"][i] == "supported"), "| unsupported:", rate(pts, lambda r, i: r["v"][i] == "unsupported"))
    print("강조 yes 비율(정밀도):", rate(em, lambda r, i: r["v"][i] == "yes"))
    print("퀴즈 풀이 일치율:", rate(qz, lambda r, i: r["v"][i] == r["key"]), "| 근거 없다(0) 비율:", rate(qz, lambda r, i: r["v"][i] == 0))
    pos = [p for r in results for p in r["answer_positions"]]
    print("정답 위치 분포(1~4):", [pos.count(k) for k in (1, 2, 3, 4)])
    print("\n[확인할 것: 한 모델이라도 supported가 아닌 요약]")
    for r in results:
        for p in r["points"]:
            if any(v != "supported" for v in p["v"]):
                print(f"  {r['video'][:8]} {learn.fmt(p['t'])} {p['v']} {p['text'][:70]}")
    print("[강조 no]")
    for r in results:
        for e in r["emph"]:
            if "no" in e["v"]:
                print(f"  {r['video'][:8]} {learn.fmt(e['t'])} {e['v']} {e['quote'][:70]}")
    print("[퀴즈 불일치]")
    for r in results:
        for x in r["quiz"]:
            if any(v != x["key"] for v in x["v"]):
                print(f"  {r['video'][:8]} {learn.fmt(x['t'])} 정답 {x['key']} 풀이 {x['v']} {x['q'][:60]}")


if __name__ == "__main__":
    main()
