"""질문 한 번의 시간이 어디에 쓰이는지 나눠 잰다(T11, V7): 질문 임베딩, 검색, 답 만들기의 첫 글자, 끝까지.
서버 없이 같은 코드(ask.ask_stream)를 직접 부른다. 캐시를 끄고(실제 호출 시간) 질문마다 한 번씩 잰다.
사용: DB_PATH=<gemini 임베딩 DB> COURSE_SET=eval/course_set_v2.json python -X utf8 -m eval.latency_breakdown [질문수]"""
import json
import os
import statistics as st
import sys
import time
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ["SNOWMATE_NO_CACHE"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import ask as ask_mod  # noqa: E402
from server import gateway  # noqa: E402

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set_v2.json").read_text(encoding="utf-8"))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
marks = {}
_embed, _stream = gateway.embed, gateway.chat_stream


def timed_embed(texts, model=None):
    t = time.time()
    out = _embed(texts, model)
    marks["embed"] = marks.get("embed", 0) + time.time() - t
    return out


def timed_stream(messages, **kw):
    marks["llm_start"] = time.time()
    first = True
    for piece in _stream(messages, **kw):
        if first:
            marks["first_token"] = time.time()
            first = False
        yield piece


gateway.embed, gateway.chat_stream = timed_embed, timed_stream
ask_mod.gateway = gateway
rows = []
items = [it for it in SET["items"] if it["expect"] == "in"][:N]
WARM = os.environ.get("WARM") == "1"                   # 1이면 입력을 멈춘 사이의 미리 임베딩(ask.warm)을 먼저 한 것으로 잰다
for it in items:
    if WARM:
        ask_mod.warm(SET["videos"][it["v"]], it["q"])
    marks.clear()
    t0 = time.time()
    done = None
    for kind, payload in ask_mod.ask_stream(SET["videos"][it["v"]], it["t"], it["q"]):
        if kind == "done":
            done = time.time()
    if "first_token" not in marks:
        continue
    rows.append({"embed": marks.get("embed", 0), "pre_llm": marks["llm_start"] - t0, "first_token": marks["first_token"] - t0,
                 "llm_first": marks["first_token"] - marks["llm_start"], "total": done - t0})
med = lambda k: st.median(r[k] for r in rows)
print(f"질문 {len(rows)}개 중앙값(초): 임베딩 {med('embed'):.2f} | 검색까지(LLM 호출 전) {med('pre_llm'):.2f} | LLM 첫 글자까지 {med('llm_first'):.2f} | 첫 글자까지 합계 {med('first_token'):.2f} | 끝까지 {med('total'):.2f}")
print("첫 글자까지 최소~최대:", f"{min(r['first_token'] for r in rows):.2f}~{max(r['first_token'] for r in rows):.2f}")
