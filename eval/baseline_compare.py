"""같은 질문을 세 방식으로 답하게 하고, 교수님이 강의에서 한 설명과 맞는 답이 몇 개인지 센다 (2차 평가 D-1 「기존 방법 대비 개선」, C-3 「AI의 실질적 기여」, facts F162).
  plain   자료 없는 AI: 같은 답 모델에게 과목 이름과 질문만 준다 (학생이 범용 AI에 묻는 경우)
  slides  강의안만 읽은 AI: 같은 답 모델에게 이 강의의 강의자료 글 전체를 준다 (강의안 기반 AI 조교. 교수님 말·재생 시점은 없다)
  mate    SNOW:MATE: 질문창과 같은 경로(server.ask)로, 세트가 정한 재생 시점에서 묻는다
- 질문: eval/course_set_fin.json의 강의 안 문항(COURSE_SET로 바꾼다). 질문마다 정답 구간(window)의 받아쓴 교수님 설명이 기준 글이다.
- 채점: 답 모델(GPT 계열)과 다른 계열 둘(cross_review.REVIEWERS)이 한 번에 세 답을 받는다. 어느 방식의 답인지 모르고(이름 X·Y·Z, 순서는 질문마다 섞음),
  먼저 교수님 설명에서 이 질문의 답을 한두 문장으로 적은 뒤 답마다 그 답과 결론이 같은지 본다. 두 모델 모두 match면 일치.
  (4문항으로 먼저 돌려 보니 답을 하나씩 따로 채점하면 같은 답에도 두 모델이 partial·match로 갈려, 기준 답을 먼저 적고 세 답을 나란히 보게 바꿨다. 합격 기준은 그대로.)
- 질문을 「강의자료에도 답이 있는 것」과 「교수님 말에만 있는 것」으로 나눠 따로 센다(강의자료에서 질문과 가장 닮은 8쪽을 검토 모델 둘이 본다).
- 두 비교 방식에는 답 길이를 3~6문장으로 맞춰 달라고 한다(SNOW:MATE의 답이 짧아서, 길게 쓰면 요점을 담을 확률이 올라간다).

합격 기준 (재기 전에 정함, 12/03):
  ① 일치 수가 mate > slides > plain 순서다.
  ② mate가 강의 안 문항의 5/6 이상(48개면 40개)에서 일치한다.
  ③ mate가 slides보다 10개 이상 많이 일치한다.
넘지 못하면 서비스를 고친 뒤 다시 잰다. 이 세트에 맞춰 고친 것인지 가리려고, 고친 뒤에는 다른 과목 세트(eval/course_set_v2.json, 알고리즘)로도 잰다.

한계: 질문은 다른 계열 모델이 받아쓴 대본 조각에서 만들었다(사람이 적은 정답 아님). 그래서 교수님 말을 쓰는 쪽에 유리하다. 채점도 모델이다. 한 과목, 1회.
사용: python -X utf8 -m eval.baseline_compare [--n 6] [--max-credits 250]   → eval/out/baseline_<시각>.json
숫자는 이 출력만 문서에 쓰고 표본 크기와 한계를 같이 적는다."""
import argparse
import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")

import numpy as np  # noqa: E402

from eval import cost  # noqa: E402
from eval.cross_review import LABEL_SYSTEM, REVIEWERS, call, window_text  # noqa: E402
from server import ask as ask_mod  # noqa: E402
from server import config, corpus, gateway  # noqa: E402

ROOT = Path(__file__).resolve().parent
SET = json.loads(Path(os.environ.get("COURSE_SET") or ROOT / "course_set_fin.json").read_text(encoding="utf-8"))
OUT = ROOT / "out"
ARMS = ("plain", "slides", "mate")
LENGTH = "한국어로 3~6문장으로 답한다."
PLAIN_SYSTEM = "너는 대학생의 공부를 돕는 AI다. " + LENGTH
SLIDES_SYSTEM = ("너는 이 강의의 강의자료를 읽은 AI 조교다. 아래 [강의자료]를 근거로 학생 질문에 답한다. 자료에 없는 내용은 아는 범위에서 설명한다. " + LENGTH)
JUDGE_SYSTEM = ("너는 대학 강의 평가 검토자다. [교수님 설명]은 교수님이 강의에서 실제로 한 말을 받아쓴 글이다(받아쓰기 오타가 있을 수 있다). "
                "먼저 교수님 설명에서 [질문]의 답에 해당하는 내용을 찾아 reference에 한두 문장으로 적는다. 그다음 [답 X], [답 Y], [답 Z]를 각각 reference와 견준다. "
                "표현, 길이, 덧붙인 설명의 차이는 보지 않고 결론이 같은지만 본다. "
                "match=reference와 같은 결론을 말함, partial=질문에 답은 했지만 일반론이거나 reference의 답(이 강의의 예제 숫자·조건, 교수님이 정한 것)을 일부만 말함, "
                "conflict=reference와 어긋나는 결론을 말함, none=답하지 않음(모른다, 자료에 없다, 확인이 필요하다). "
                "답은 JSON 한 줄로만: {\"reference\": \"...\", \"X\": \"match\"|\"partial\"|\"conflict\"|\"none\", \"Y\": \"...\", \"Z\": \"...\"}.")
NAMES = ("X", "Y", "Z")
K_SUPPORT = 8


def passes(n: int, mate: int, slides: int, plain: int) -> dict:
    """합격 기준 셋 (위 설명). n은 문항 수."""
    need = -(-n * 5 // 6)
    return {"order": mate > slides > plain, "mate_enough": mate >= need, "mate_need": need, "gap_enough": mate - slides >= 10, "gap": mate - slides}


def slides_text(chunks) -> str:
    pages = sorted((c for c in chunks if c["kind"] == "slide"), key=lambda c: c["page"])
    return "\n".join(f"[{c['page']}쪽] {c['text']}" for c in pages)


def strip_answer(text: str) -> str:
    """채점 모델이 어느 방식인지 알 수 없게: 근거 표시와 서버가 붙인 「강의 범위 밖」 머리 문장을 뺀다."""
    text = re.sub(r"\s*\[S\d+\]", "", text or "")
    return text[len(ask_mod.OUTSIDE_LEAD):].strip() if text.startswith(ask_mod.OUTSIDE_LEAD) else text.strip()


def answer(arm: str, item: dict, loaded: dict, course_title: str) -> dict:
    vid = SET["videos"][item["v"]]
    t0 = time.perf_counter()
    if arm == "plain":
        text = gateway.chat([{"role": "system", "content": PLAIN_SYSTEM},
                             {"role": "user", "content": f"「{course_title}」 수업을 듣다가 생긴 질문이야.\n{item['q']}"}])
        extra = {}
    elif arm == "slides":
        text = gateway.chat([{"role": "system", "content": SLIDES_SYSTEM + f"\n\n[강의자료] 「{course_title}」\n" + slides_text(loaded[item["v"]][0])},
                             {"role": "user", "content": item["q"]}])
        extra = {}
    else:
        res = ask_mod.ask(vid, float(item["t"]), item["q"])
        text = res["answer"]
        extra = {"route": res.get("route"), "insufficient": bool(res.get("insufficient")), "outside": bool(res.get("outside")), "sources": len(res.get("sources") or [])}
    return {"arm": arm, "answer": text, "sec": round(time.perf_counter() - t0, 2), **extra}


def order_for(question: str) -> list[str]:
    """채점 모델에게 보이는 순서: 질문마다 다르게, 다시 돌려도 같게."""
    return random.Random(question).sample(ARMS, len(ARMS))


def judge(item: dict, got: dict) -> dict:
    """세 답을 한 번에: {방식: [모델1 판정, 모델2 판정]}, 모델이 적은 기준 답도 함께."""
    gold = window_text(SET["videos"][item["v"]], *item["window"])
    order = order_for(item["q"])
    user = f"[질문]\n{item['q']}\n\n[교수님 설명]\n{gold}\n\n" + "\n\n".join(f"[답 {n}]\n{strip_answer(got[arm]['answer'])}" for n, arm in zip(NAMES, order))
    out = {arm: [] for arm in ARMS}
    refs = []
    for m in REVIEWERS:
        res = call(m, JUDGE_SYSTEM, user)
        refs.append(res.get("reference") or "")
        for n, arm in zip(NAMES, order):
            v = res.get(n)
            out[arm].append(v if v in ("match", "partial", "conflict", "none") else "error")
    return {"verdicts": out, "references": refs}


def slide_support(item: dict, qv, loaded: dict) -> list[str]:
    chunks, mat = loaded[item["v"]]
    idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide"]
    top = [idx[j] for j in np.argsort(-(mat[idx] @ qv))[:K_SUPPORT]]
    text = " ".join(f"[{chunks[i]['page']}쪽] {chunks[i]['text']}" for i in top)[:6000]
    return [call(m, LABEL_SYSTEM, f"[질문]\n{item['q']}\n\n[대본]\n{text}").get("answers") or "error" for m in REVIEWERS]


def count(rows: list[dict], arm: str) -> dict:
    v = [r["verdicts"][arm] for r in rows]
    return {"n": len(v), "match_both": sum(all(x == "match" for x in r) for r in v), "match_any": sum(any(x == "match" for x in r) for r in v),
            "conflict_any": sum(any(x == "conflict" for x in r) for r in v), "none_both": sum(all(x == "none" for x in r) for r in v),
            "error": sum(any(x == "error" for x in r) for r in v)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=0, help="강의 안 문항 수 (0이면 전부, 고르게 뽑는다)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-credits", type=float, default=250.0)
    a = ap.parse_args()
    items = [it for it in SET["items"] if it["expect"] == "in"]
    if a.n and a.n < len(items):
        step = len(items) / a.n
        items = [items[int(i * step)] for i in range(a.n)]
    loaded = {key: corpus.load_video(vid) for key, vid in SET["videos"].items()}
    course_title = corpus.get_meta(next(iter(SET["videos"].values())))["course_title"] or SET.get("course") or ""
    slide_chars = max(len(slides_text(loaded[k][0])) for k in loaded)
    # 어림: 답(자료 없음 0.1, 강의안 전체는 글자 수에 비례, SNOW:MATE는 cost의 값) + 채점(방식 셋 × 모델 둘) + 강의자료 판정(모델 둘)
    est = len(items) * (0.1 + 0.4 + cost.CREDITS_PER_ANSWER + 4 * cost.CREDITS_PER_JUDGE_CALL) + slide_chars / 1500 * 0.125 * len(loaded)
    cost.check(round(est, 1), a.max_credits)
    used = lambda: gateway._client.get(f"{config.BASE_URL}/credits/", headers={"Authorization": f"Bearer {gateway._key()}"}, timeout=30).json()["total"]["used"]      # noqa: E731
    before = used()

    first = {}
    for it in items:                                                 # 강의안 전체를 주는 호출은 영상마다 하나를 먼저 보내 둔다: 뒤의 호출이 같은 앞부분을 캐시로 읽어 싸진다
        first.setdefault(it["v"], it)
    warm = {id(it): answer("slides", it, loaded, course_title) for it in first.values()}
    jobs = [(arm, it) for it in items for arm in ARMS]
    with ThreadPoolExecutor(a.workers) as ex:
        answers = list(ex.map(lambda j: warm[id(j[1])] if j[0] == "slides" and id(j[1]) in warm else answer(j[0], j[1], loaded, course_title), jobs))
        print(f"답 {len(answers)}개", flush=True)
        got = [{arm: answers[n * len(ARMS) + k] for k, arm in enumerate(ARMS)} for n in range(len(items))]
        judged = list(ex.map(lambda p: judge(p[0], p[1]), zip(items, got)))
        print(f"채점 {len(judged)}문항", flush=True)
        qv = gateway.embed([it["q"] for it in items])
        support = list(ex.map(lambda p: slide_support(p[0], p[1], loaded), zip(items, qv)))
    rows = []
    for n, it in enumerate(items):
        rows.append({"q": it["q"], "v": it["v"], "t": it["t"], "in_slides": all(s == "yes" for s in support[n]), "support": support[n],
                     "answers": got[n], "verdicts": judged[n]["verdicts"], "references": judged[n]["references"]})
    groups = {"all": rows, "in_slides": [r for r in rows if r["in_slides"]], "speech_only": [r for r in rows if not r["in_slides"]]}
    table = {g: {arm: count(rs, arm) for arm in ARMS} for g, rs in groups.items()}
    m = {arm: table["all"][arm]["match_both"] for arm in ARMS}
    summary = {"set": SET.get("course"), "n": len(rows), "answer_model": config.CHAT_MODEL, "judges": REVIEWERS, "slide_chars": slide_chars,
               "table": table, "pass": passes(len(rows), m["mate"], m["slides"], m["plain"]),
               "mate_routes": {k: sum(r["answers"]["mate"].get("route") == k for r in rows) for k in {r["answers"]["mate"].get("route") for r in rows}},
               "credits_used": round(used() - before, 1)}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"baseline_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("→", path)


if __name__ == "__main__":
    main()
