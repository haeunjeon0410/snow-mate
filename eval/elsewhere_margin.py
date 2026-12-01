"""「다른 주차 자료」로 넘어가는 기준을 잰다 (12/01, F159): 답 모델이 「확인되지 않았어요」라고 하면 강좌 전체에서 가장 닮은 다른 강의의 자료로 다시 답하는데,
지금 보는 강의에도 그만큼 닮은 근거가 있을 때까지 넘어가서 지난 주차 내용으로 엉뚱한 답을 했다(「현대인의뇌질환」 제8장 질문이 1주차 자료로: 이 강의 0.691, 1주차 0.715).
세트(eval/course_set*.json)의 질문마다 모델 없이 두 값을 구한다: 이 강의에서 가장 닮은 근거(own), 같은 강좌의 다른 강의에서 가장 닮은 근거(other).
- 기대 갈래가 elsewhere(다른 주차 내용을 물음)인 질문: other − own 이 얼마나 큰가 (크면 넘어가는 것이 맞다)
- 기대 갈래가 in(이 강의 내용을 물음)인 질문: own 이 강한데도(ELSEWHERE_MIN_SIMILARITY 이상) other 가 조금 더 높은 질문이 얼마나 되나 (이런 질문이 잘못 넘어갈 수 있다)
여백(--margin)을 주면 「own이 강하고 other − own < 여백이면 이 강의의 근거를 먼저 다시 읽는다」는 규칙에서 갈래마다 몇 개가 이 강의에 남는지 센다.
임베딩만 부른다(질문마다 한 번, 크레딧 거의 없음). 사용: python -X utf8 -m eval.elsewhere_margin [--margin 0.05]

--ask elsewhere|in 을 주면 규칙이 닿는 질문(이 강의의 근거가 강한 질문)을 실제 답 모델로 물어 최종 갈래를 센다. --before 는 고치기 전 동작(여백 없음, 예전 다시 읽기 문구)으로 묻는다.
질문 하나에 모델 1~3번. 답 모델은 같은 질문에도 답이 달라질 수 있어(온도 0.1) 한 번씩 물은 결과는 어림이다.
--one 영상번호 시점 "질문" [--times 5] 는 질문 하나를 저장된 답 없이 여러 번 물어 어디 근거로 답했는지 센다 (실제로 겪은 질문을 되짚을 때)."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_RECORD"] = "1"
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from server import config, corpus, gateway
from server.retrieve import retrieve

SETS = ["course_set.json", "course_set_v2.json", "course_set_fin.json"]
OLD_NOTE = ("\n\n[다시 확인] 위 [근거]를 처음부터 다시 꼼꼼히 읽어라. 질문의 답이 되는 내용이 근거에 있으면 그 내용으로 답하고 [S번호]를 단다. "
            "근거에 정말 없을 때만 '강의에서 확인되지 않았어요'라고 쓴다.")      # 12/01에 고치기 전의 다시 읽기 문구 (--before)


def scores(video_id: str, t: float, qvec) -> tuple[float, float] | None:
    loaded = corpus.load_video(video_id)
    meta = corpus.get_meta(video_id)
    if loaded is None or not meta.get("course"):
        return None
    own = float(retrieve(loaded[0], loaded[1], qvec, t)["best"])
    allc = corpus.load_course_all(meta["course"])
    if allc is None:
        return own, 0.0
    chunks, mat, owners = allc
    sims = mat @ qvec
    sims[owners == video_id] = -1.0
    return own, float(sims.max()) if len(sims) else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--margin", type=float, default=config.ELSEWHERE_MARGIN)
    ap.add_argument("--ask", choices=["elsewhere", "in"])
    ap.add_argument("--before", action="store_true")
    ap.add_argument("--one", nargs=3, metavar=("VIDEO", "T", "QUESTION"))
    ap.add_argument("--times", type=int, default=5)
    a = ap.parse_args()
    if a.one:
        return one(a)
    rows = []
    for name in SETS:
        s = json.loads((Path(__file__).parent / name).read_text(encoding="utf-8"))
        items = [it for it in s["items"] if it.get("expect") in ("in", "elsewhere")]
        vid_of = lambda it: s["videos"][it["v"]] if isinstance(s["videos"], dict) else it["v"]
        vecs = gateway.embed([it["q"] for it in items]) if items else []
        for it, v in zip(items, vecs):
            got = scores(vid_of(it), it["t"], np.asarray(v))
            if got:
                rows.append({"set": name, "expect": it["expect"], "q": it["q"], "own": got[0], "other": got[1], "vid": vid_of(it), "t": it["t"], "week": it.get("week")})
    hi = config.ELSEWHERE_MIN_SIMILARITY
    if a.ask:
        return asked([r for r in rows if r["expect"] == a.ask and r["own"] >= hi], a)
    print(f"질문 {len(rows)}개 (in {sum(r['expect'] == 'in' for r in rows)}, elsewhere {sum(r['expect'] == 'elsewhere' for r in rows)}) · 다른 주차로 넘어가는 기준 {hi}")
    for kind in ("in", "elsewhere"):
        g = [r for r in rows if r["expect"] == kind]
        cand = [r for r in g if r["other"] >= hi]                                  # 모델이 「확인되지 않았어요」라고 하면 다른 주차로 넘어갈 수 있는 질문
        strong = [r for r in cand if r["own"] >= hi]                                # 그중 이 강의의 근거도 강한 질문
        kept = [r for r in strong if r["other"] - r["own"] < a.margin]              # 여백 규칙에서 이 강의에 남는 질문
        d = sorted(r["other"] - r["own"] for r in cand)
        print(f"  기대 {kind}: {len(g)}개 · 다른 강의에 강한 근거가 있음 {len(cand)} · 그중 이 강의 근거도 강함 {len(strong)} · 여백 {a.margin}에서 이 강의에 남음 {len(kept)}"
              + (f" · other−own 중앙 {d[len(d) // 2]:+.3f} (최소 {d[0]:+.3f}, 최대 {d[-1]:+.3f})" if d else ""))
        for r in (kept if kind == "elsewhere" else [])[:6]:
            print(f"      남는 elsewhere 질문 (own {r['own']:.3f}, other {r['other']:.3f}): {r['q'][:60]}")
    wrong = [r for r in rows if r["expect"] == "in" and r["other"] >= hi and r["own"] >= hi and r["other"] - r["own"] >= a.margin]
    print(f"  이 강의 질문(in)인데 여백을 넘겨 여전히 넘어갈 수 있는 것: {len(wrong)}개")
    for r in wrong[:6]:
        print(f"      own {r['own']:.3f}, other {r['other']:.3f}: {r['q'][:60]}")


def before():
    """고치기 전 동작으로: 여백 규칙이 걸리지 않고, 다시 읽기 문구가 예전 것이다."""
    from server import ask as ask_mod
    config.ELSEWHERE_MARGIN = -1.0
    ask_mod.STRICT_NOTE = OLD_NOTE


def one(a):
    from server import ask as ask_mod
    os.environ["SNOWMATE_NO_CACHE"] = "1"                  # 같은 질문을 되풀이하므로 저장된 답을 쓰지 않는다
    if a.before:
        before()
    video_id, t, q = a.one[0], float(a.one[1]), a.one[2]
    own, other = scores(video_id, t, np.asarray(gateway.embed([q])[0]))
    got = Counter()
    for _ in range(a.times):
        res = ask_mod._answer(video_id, t, q, None, None, None)[0]
        where = (res.get("note") or "다른 주차")[:24] if res.get("route") == "elsewhere" and not res["insufficient"] else "근거 없음 안내" if res["insufficient"] else "강의 밖 설명" if res.get("outside") else "이 강의 " + ",".join(s["label"] for s in res["sources"])
        got[where] += 1
    print(f"{'고치기 전' if a.before else '지금'} · 이 강의 {own:.3f}, 다른 강의 {other:.3f} · {a.times}번: " + ", ".join(f"{k} {n}" for k, n in got.most_common()))


def asked(rows, a):
    """규칙이 닿는 질문을 실제로 물어 최종 갈래를 센다 (갈래 판정은 eval.course_eval과 같다)."""
    from eval.course_eval import kind_of
    from server import ask as ask_mod
    if a.before:
        before()
    calls = []
    chat = gateway.chat

    def counted(messages, *x, **k):
        calls.append(1)
        return chat(messages, *x, **k)
    gateway.chat = counted
    with ThreadPoolExecutor(4) as ex:
        outs = list(ex.map(lambda r: ask_mod._answer(r["vid"], r["t"], r["q"], None, None, None)[0], rows))
    got = Counter()
    for r, res in zip(rows, outs):
        k = kind_of(res)
        if k == "elsewhere" and r["expect"] == "elsewhere" and res["where"]["week"] != r["week"]:
            k = "elsewhere(다른 주차가 틀림)"
        got[k] += 1
        if k != r["expect"]:
            print(f"  [{r['expect']}→{k}] own {r['own']:.3f} other {r['other']:.3f} {r['q'][:44]} | {(res.get('note') or '')[:24]} {res['answer'][:70]!r}")
    print(f"{'고치기 전' if a.before else '지금'} · 기대 {a.ask}, 이 강의 근거가 강한 질문 {len(rows)}개 → " + ", ".join(f"{k} {n}" for k, n in got.most_common()) + f" · 모델 호출 {len(calls)}번")


if __name__ == "__main__":
    main()
