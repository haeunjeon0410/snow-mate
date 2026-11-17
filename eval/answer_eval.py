"""답변까지 평가 (T15). 범위 안 질문: 답했는가, 인용한 쪽이 정답 쪽을 포함하는가 (인용하면서 일부를 '확인되지 않았어요'로 덧붙인 답은 따로 센다).
범위 밖 질문: 거절했는가. 사용: python -X utf8 -m eval.answer_eval <K_SLIDE> [<K_SLIDE> ...]   (실제 Gateway를 부른다: 질문 33개당 약 3크레딧)"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

os.environ["SNOWMATE_NO_RECORD"] = "1"          # 평가 질문이 대시보드 집계에 섞이지 않게 질문 기록을 끈다 (facts F46)
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import ask, config

from .retrieval_eval import SET

NOT_FOUND = "확인되지 않았"


def run_one(item, t=600):
    for attempt in range(4):                           # Gateway는 분당 120회 제한이 있어서 429면 기다렸다가 다시 한다
        try:
            return ask._answer(SET["video_id"], t, item["q"], None, None, None)
        except Exception as e:
            if attempt == 3:
                raise
            time.sleep(25)


def evaluate(k):
    config.K_SLIDE = k
    items = SET["items"]
    with ThreadPoolExecutor(4) as ex:
        outs = list(ex.map(run_one, items))
    rows, ok_in, ok_out, hedged = [], 0, 0, 0
    n_in = sum(1 for it in items if it["pages"])
    for it, (res, best) in zip(items, outs):
        pages = sorted({s["page"] for s in res.get("sources", []) if s["kind"] == "slide"})
        if it["pages"]:
            good = (not res["insufficient"]) and bool(set(pages) & set(it["pages"]))      # 답했고 정답 쪽을 인용함
            ok_in += good
            hedged += good and NOT_FOUND in res["answer"]                                  # 정답을 인용하면서도 일부는 "확인되지 않았어요"라고 덧붙임
        else:
            good = res["insufficient"]
            ok_out += good
        rows.append({"q": it["q"], "expected": it["pages"], "cited": pages, "insufficient": res["insufficient"], "good": bool(good), "best": round(best, 3)})
    summary = {"K_SLIDE": k, "in_scope_good": f"{ok_in}/{n_in}", "out_of_scope_refused": f"{ok_out}/{len(items) - n_in}", "good_but_hedged": hedged}
    return summary, rows


if __name__ == "__main__":
    for k in [int(x) for x in sys.argv[1:]] or [config.K_SLIDE]:
        summary, rows = evaluate(k)
        print(json.dumps(summary, ensure_ascii=False))
        for r in rows:
            if not r["good"]:
                print("  bad:", json.dumps(r, ensure_ascii=False))
