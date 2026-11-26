"""질문 한 번의 시간이 어디에 쓰이는지 나눠 잰다(T11, V7): 질문 임베딩, 흘려보내지 않는 모델 호출(갈래 판정 등), 답의 첫 글자, 끝까지.
서버 없이 같은 코드(ask.ask_stream, 질문창이 쓰는 흘려보내는 경로)를 직접 부른다. 캐시를 끄고(실제 호출 시간) 질문마다 한 번씩 잰다.
질문 종류(KINDS)마다 따로: in(강의 안), extension(강좌 주제인데 자료에 없음, 강의 밖 보충 답), unrelated(무관, 안내만). 글자가 하나도 안 나오는 질문은 안내가 뜨는 시간(끝까지)만 센다.
사용: [COURSE_SET=eval/course_set_fin.json] [KINDS=in,extension,unrelated] [WARM=1] [SNOWMATE_NO_AHEAD=1] python -X utf8 -m eval.latency_breakdown [종류마다 질문 수]
크레딧 어림: 강의 안 질문 하나 약 0.4, 강의 밖·무관 약 0.3 (eval/cost.py). SNOWMATE_NO_AHEAD=1: 근거가 애매한 질문의 강의 밖 답을 미리 부르지 않는다 (전과 비교용).
「답 호출 수」에는 미리 불렀다가 끊은 호출도 들어간다."""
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

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set_fin.json").read_text(encoding="utf-8"))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
KINDS = os.environ.get("KINDS", "in").split(",")
marks = {}
_embed, _stream, _chat = gateway.embed, gateway.chat_stream, gateway.chat


def timed_embed(texts, model=None):
    t = time.time()
    out = _embed(texts, model)
    marks["embed"] = marks.get("embed", 0) + time.time() - t
    return out


def timed_chat(messages, **kw):                      # 흘려보내지 않는 호출: 갈래 판정(강좌 주제인가) 등. 첫 글자 전에 끝나야 하는 대기
    t = time.time()
    out = _chat(messages, **kw)
    marks["chat"] = marks.get("chat", 0) + time.time() - t
    marks["chat_n"] = marks.get("chat_n", 0) + 1
    return out


def timed_stream(messages, **kw):
    marks.setdefault("llm_start", time.time())
    marks["streams"] = marks.get("streams", 0) + 1
    marks["last_start"] = time.time()
    marks.pop("last_first", None)
    for piece in _stream(messages, **kw):
        marks.setdefault("first_token", time.time())
        marks.setdefault("last_first", time.time())                 # 마지막 답 호출의 첫 글자: 화면에 남는 답이 보이기 시작하는 때 (앞선 「확인되지 않았어요」 미리 보기는 질문창이 숨긴다)
        yield piece


gateway.embed, gateway.chat_stream, gateway.chat = timed_embed, timed_stream, timed_chat
ask_mod.gateway = gateway


def pick(kind, n):
    pool = [it for it in SET["items"] if it["expect"] == kind]
    step = max(1, len(pool) // max(1, n))
    return pool[::step][:n]                          # 고르게 (앞 영상에만 몰리지 않게)


def q(xs, f):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(f * len(xs)))] if xs else None


WARM = os.environ.get("WARM") == "1"                   # 1이면 입력을 멈춘 사이의 미리 임베딩(ask.warm)을 먼저 한 것으로 잰다
out = {}
for kind in KINDS:
    rows = []
    for it in pick(kind, N):
        if WARM:
            ask_mod.warm(SET["videos"][it["v"]], it["q"])
        marks.clear()
        t0 = time.time()
        done, result, vis = None, None, None
        for ev, payload in ask_mod.ask_stream(SET["videos"][it["v"]], it["t"], it["q"]):
            if ev == "done":
                done, result = time.time(), payload
            elif ev == "reset":
                vis = None                                   # 질문창은 「확인되지 않았어요」 미리 보기를 지우고 다시 쓴다
            elif ev == "delta" and vis is None:
                vis = time.time()
        rows.append({"embed": marks.get("embed", 0), "chat": marks.get("chat", 0), "chat_n": marks.get("chat_n", 0), "streams": marks.get("streams", 0),
                     "pre_llm": marks["llm_start"] - t0 if "llm_start" in marks else None,
                     "first_token": marks["first_token"] - t0 if "first_token" in marks else None,
                     "llm_first": marks["first_token"] - marks["llm_start"] if "first_token" in marks else None,
                     "total": done - t0, "outside": bool(result.get("outside")), "route": result.get("route"), "q": it["q"][:40],
                     # 학생이 보는 첫 글자: 답이면 마지막 답 호출의 첫 글자, 안내(거절·무관)면 안내가 뜨는 때(끝)
                     "shown": (vis - t0) if (not result.get("insufficient") and vis is not None) else done - t0,          # 마지막 reset 뒤의 첫 글자 (미리 부른 호출이 섞여도 학생이 보는 때)
                     "last_wait": (marks["last_first"] - marks["last_start"]) if "last_first" in marks else None})
    ft = [r["first_token"] for r in rows if r["first_token"] is not None]
    shown = [r["shown"] for r in rows]

    def med(k):
        xs = [r[k] for r in rows if r[k] is not None]
        return f"{st.median(xs):.2f}" if xs else "-"
    print(f"\n[{kind}] 질문 {len(rows)}개 (글자가 나온 {len(ft)}개), 중앙값(초): 임베딩 {med('embed')} | 흘려보내지 않는 호출 {med('chat')} (질문당 {med('chat_n')}번) | "
          f"첫 답 호출 전까지 {med('pre_llm')} | 답 모델 첫 글자 {med('llm_first')} | 첫 글자까지 {med('first_token')} (p90 {q(ft, .9) or 0:.2f}, 최대 {max(ft) if ft else 0:.2f}) | 끝까지 {med('total')} (p90 {q([r['total'] for r in rows], .9):.2f})")
    print(f"  **학생이 보는 첫 글자(또는 안내)** 중앙 {st.median(shown):.2f} (p90 {q(shown, .9):.2f}, 최대 {max(shown):.2f}) | 마지막 답 호출의 첫 글자 대기 중앙 {med('last_wait')}")
    print(f"  답 호출 수: " + ", ".join(f"{n}번 {sum(r['streams'] == n for r in rows)}" for n in sorted({r['streams'] for r in rows})) +
          f" | 강의 밖 답 {sum(r['outside'] for r in rows)} | 갈래 " + ", ".join(f"{k} {sum(r['route'] == k for r in rows)}" for k in sorted({str(r['route']) for r in rows})))
    out[kind] = rows
path = Path(__file__).parent / "out" / f"latency_{time.strftime('%Y%m%d_%H%M%S')}.json"
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("→", path)
