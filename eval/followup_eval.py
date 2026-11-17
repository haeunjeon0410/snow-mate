"""꼬리 질문 5종 평가 (T13). 범위 안 질문마다 새 질문으로 한 번 답을 받고, 그 답을 직전 대화로 넣어 5가지 방식을 실제 모델로 돌린다.
확인: 거절하지 않았는가, 근거 인용이 있는가(예시 제외), 단계별 답에 순서 표현이 있는가, 다시 찾기가 모델 없이 근거 2개 이상을 주는가.
사용: python -X utf8 -m eval.followup_eval [질문수]   (실제 Gateway: 질문 1개당 약 0.5크레딧)"""
import json
import os
import re
import sys
import time

os.environ["SNOWMATE_NO_RECORD"] = "1"          # 평가 질문이 대시보드 집계에 섞이지 않게 질문 기록을 끈다 (facts F46)
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import ask

from .retrieval_eval import SET

MODES = ["easier", "example", "steps", "prior", "refind"]


def call(fn, *a, **kw):
    for attempt in range(4):
        try:
            return fn(*a, **kw)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(25)


def main(n):
    qs = [it["q"] for it in SET["items"] if it["pages"]][::3][:n]       # 주제가 겹치지 않게 건너뛰며 고른다
    tally = {m: {"ok": 0, "n": 0} for m in MODES}
    samples = []
    for q in qs:
        base = call(ask.ask, SET["video_id"], 600, q)
        if base["insufficient"]:
            continue
        hist = [{"q": q, "a": re.sub(r"\[S\d+\]", "", base["answer"]).strip()}]
        for m in MODES:
            r = call(ask.ask, SET["video_id"], 600, q, mode=m, history=hist)
            ok = not r["insufficient"]
            if m == "steps":
                ok = ok and any(w in r["answer"] for w in ("첫째", "먼저", "1단계", "첫 번째"))
            elif m == "refind":
                ok = ok and len(r["sources"]) >= 2
            elif m != "example":
                ok = ok and bool(r["sources"])
            tally[m]["n"] += 1
            tally[m]["ok"] += ok
            if q == qs[0]:
                samples.append((m, r["answer"][:200]))
    print(json.dumps({m: f"{v['ok']}/{v['n']}" for m, v in tally.items()}, ensure_ascii=False))
    for m, a in samples:
        print(f"  [{m}] {a}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6)
