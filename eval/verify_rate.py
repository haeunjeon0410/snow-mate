"""답의 근거 확인(T62, server/verify.py)의 비율: 평가 질문으로 실제 답을 만들어 보고 근거 밖 낱말 때문에 문장이 빠진 답이 얼마나 되는지, 무엇이 빠졌는지 보여 준다.
사용: DB_PATH=<gemini 임베딩 DB> COURSE_SET=eval/course_set_v2.json python -X utf8 -m eval.verify_rate
빠진 낱말이 진짜 지어낸 것인지(적발)인지 근거를 바꿔 쓴 것(오탐)인지는 이 출력만으로 정하지 않는다: 목록을 교차 검증 모델에 보여 판정한다(eval/verify_review.py)."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import ask as ask_mod  # noqa: E402

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set.json").read_text(encoding="utf-8"))
OUT = Path(__file__).parent / "out"


def run(item):
    res = ask_mod._answer(SET["videos"][item["v"]], item["t"], item["q"], None, None, None)[0]
    return {"q": item["q"], "expect": item["expect"], "route": res.get("route"), "insufficient": res["insufficient"], "answer": res["answer"],
            "dropped": (res.get("verified") or {}).get("dropped", []), "sources": [s.get("text", "") for s in res.get("sources", [])]}


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as ex:
        rows = list(ex.map(run, SET["items"]))
    answered = [r for r in rows if not r["insufficient"]]
    hit = [r for r in answered if r["dropped"]]
    print(f"질문 {len(rows)}개 중 답한 것 {len(answered)}개, 근거 밖 낱말로 문장이 빠진 답 {len(hit)}개 ({100 * len(hit) / max(1, len(answered)):.1f}%)")
    for r in hit:
        print(f"  {r['dropped']} | {r['q'][:50]}")
    OUT.mkdir(exist_ok=True)
    (OUT / f"verify_rate_{Path(os.environ.get('COURSE_SET', 'course_set')).stem}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
