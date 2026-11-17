"""응답 시간 평가 (T11, V7). 실행 중인 서버에 같은 질문을 /ask(한 번에)와 /ask/stream(조각)으로 보내
'첫 글자까지'와 '끝까지' 걸린 시간을 잰다. 사용: 서버를 켠 뒤 python -X utf8 -m eval.latency_eval [질문수]"""
import json
import statistics as st
import sys
import time

import httpx

import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from .retrieval_eval import SET

BASE = "http://127.0.0.1:8790"


def one_shot(q):
    t0 = time.time()
    httpx.post(f"{BASE}/ask", json={"video_id": SET["video_id"], "t": 600, "question": q}, timeout=90).raise_for_status()
    return time.time() - t0


def streamed(q):
    t0, first = time.time(), None
    with httpx.stream("POST", f"{BASE}/ask/stream", json={"video_id": SET["video_id"], "t": 600, "question": q}, timeout=90) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("event: delta") and first is None:
                first = time.time() - t0
    return first, time.time() - t0


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))]


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    qs = [it["q"] for it in SET["items"] if it["pages"]][:n]
    one = [one_shot(q) for q in qs]
    s = [streamed(q) for q in qs]
    first = [f for f, _ in s if f is not None]
    tot = [t for _, t in s]
    f = lambda x: round(x, 2)
    print(json.dumps({"n": len(qs),
                      "one_shot_total": {"median": f(st.median(one)), "p90": f(pct(one, .9))},
                      "stream_first_text": {"median": f(st.median(first)), "p90": f(pct(first, .9))},
                      "stream_total": {"median": f(st.median(tot)), "p90": f(pct(tot, .9))}}, ensure_ascii=False))
