"""답 판정(T62, server/review.py)의 비율: 평가 질문으로 실제 답을 만들고, ① 어떤 이유로 판정 대상이 되는지(근거 밖 낱말, 약한 근거, 무작위) ② 판정 모델 둘이 모두 「근거에 있음」으로 통과시키는 비율 ③ 교수자에게 올라올 「확인 필요」 비율을 잰다.
모든 답을 판정해 비교하므로 크레딧이 든다(답 하나에 모델 둘, 약 0.67). 같은 호출은 디스크 캐시된다.
사용: DB_PATH=<gemini 임베딩 DB> COURSE_SET=eval/course_set_v2.json python -X utf8 -m eval.review_rate"""
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import ask as ask_mod  # noqa: E402
from server import review  # noqa: E402

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set.json").read_text(encoding="utf-8"))
OUT = Path(__file__).parent / "out"
captured = {}


def grab(video_id, t, question, out, hits, best, dropped, db_path=None, rand=None):
    captured[question] = {"out": out, "evidence": [hits[s["id"] - 1]["text"] for s in out.get("sources", []) if 1 <= s["id"] <= len(hits)], "best": best, "dropped": dropped}


ask_mod.review.consider = grab               # 판정 대신 답과 근거만 모은다


def run(item):
    try:
        ask_mod._answer(SET["videos"][item["v"]], item["t"], item["q"], None, None, None)
    except Exception as e:            # 게이트웨이가 잠깐 늦어도 평가 전체가 멈추지 않게 (받은 응답은 캐시되어 있다)
        print("건너뜀:", item["q"][:30], str(e)[:60])


def judge(q):
    c = captured[q]
    ev = "\n\n".join(f"[S{i}] {t[:review.MAX_SOURCE_CHARS]}" for i, t in enumerate(c["evidence"], 1))
    return q, review.judge(c["out"]["answer"], ev)


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(run, SET["items"]))
        res = dict(ex.map(judge, list(captured)))
    n = len(captured)
    reasons = Counter((review.wanted(c["best"], c["dropped"], rand=lambda: 1.0) or "none") for c in captured.values())
    ok = sum(review.decide(v) == "ok" for v in res.values())
    chk = [q for q, v in res.items() if review.decide(v) != "ok"]
    sel = [q for q in chk if review.wanted(captured[q]["best"], captured[q]["dropped"], rand=lambda: 1.0)]
    print(f"답한 질문 {n}개: 판정하면 둘 다 근거에 있음 {ok}개, 확인 필요 {len(chk)}개 ({100 * len(chk) / max(1, n):.1f}%)")
    print(f"판정 대상 이유(무작위 제외): {dict(reasons)}  → 선택적으로 판정하면 확인 필요로 올라오는 것 {len(sel)}개 ({100 * len(sel) / max(1, n):.1f}%)")
    print("판정 분포:", dict(Counter(tuple(v) for v in res.values())))
    for q in chk:
        print(f"  {res[q]} best={captured[q]['best']:.2f} 빠진낱말={captured[q]['dropped']} | {q[:60]}")
    OUT.mkdir(exist_ok=True)
    (OUT / f"review_rate_{Path(os.environ.get('COURSE_SET', 'course_set')).stem}.json").write_text(
        json.dumps({q: {"verdicts": res[q], "best": captured[q]["best"], "dropped": captured[q]["dropped"], "answer": captured[q]["out"]["answer"], "evidence": captured[q]["evidence"]} for q in captured}, ensure_ascii=False, indent=1), encoding="utf-8")
