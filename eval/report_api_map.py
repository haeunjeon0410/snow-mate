"""강의 하나가 준비되고 쓰이는 동안 SNOWCHAT API가 어디서 몇 번 불리고 크레딧이 어디에 드는지 센다 (2차 평가 C-1, ADR-0064 M6).
실제 DB의 사본에서 서비스와 같은 함수를 단계별로 부른다. 게이트웨이 호출마다 단계, API(받아쓰기·채팅·임베딩·guard), 모델, 부른 서버 모듈, 토큰·크레딧을 적는다.
- 올리기(--video를 줄 때): 강의 파일 앞부분(--minutes)을 speech.prepare로 준비(소리 추출 → 받아쓰기 → 용어 보정 → 임베딩 → 저장).
- 학생: 평가 세트의 질문(--questions개, 강의 안·밖·무관을 세트 비율대로)을 질문창과 같은 경로로 묻는다. 기록(개인정보 가리기 → 저장)까지 사본에 한다.
- 교수자: 시연 강의(--lecture)의 질문 묶기·이름, 주간 리포트, 개선 제안, 보충 자료 초안(초안 + 다른 계열 판정).
크레딧: 받아쓰기는 응답의 차감값, 개인정보 가리기는 항목당 5(F56), 나머지는 게이트웨이 단가표(/models/) × 토큰(1크레딧 = 0.001달러, F136). 흘려보낸 답은 마지막 조각의 usage.
한계: 단계 사이 미리 계산(질문 뒤 교수자 화면 미리 만들기)은 끈다(단계를 섞지 않으려고). 그림뿐인 강의자료 쪽 읽기(vision)는 강의자료를 올릴 때라 여기 없다.
사용: python -X utf8 -m eval.report_api_map [--video 강의.mp4 --minutes 5] [--questions 20] [--lecture 6af3309a33897]   → eval/out/report_api_map_<시각>.json
비용: 5분 올리기 약 30크레딧 + 질문 20개 약 12 + 교수자 약 3."""
import os

os.environ["SNOWMATE_NO_WARM"] = "1"
os.environ["SNOWMATE_NO_CACHE"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")

import argparse
import inspect
import json
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

from server import config

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
SET = json.loads(Path(os.environ.get("COURSE_SET") or ROOT / "course_set_fin.json").read_text(encoding="utf-8"))
API = {"/chat/completions/": "채팅", "/embeddings/": "임베딩", "/guard/": "개인정보 가리기", "/audio/transcriptions/": "받아쓰기"}
calls: list[dict] = []
stage = {"name": "?"}
_lock = threading.Lock()
PRICE: dict = {}
GUARD_CREDITS_PER_ITEM = 5.0          # /guard는 단가표에 없다: 항목당 5크레딧(F56, 잔액 차이로 잰 값)


def caller() -> str:
    """게이트웨이를 부른 서버 모듈 (gateway·이 스크립트·라이브러리를 건너뛴 첫 server/ 파일)."""
    for f in inspect.stack()[2:]:
        p = Path(f.filename)
        if p.parent.name == "server" and p.stem not in ("gateway", "trace"):
            return p.stem
    return "?"


def credits_of(model, u):
    p = PRICE.get(model) or {}
    d = u.get("prompt_tokens_details") or {}
    cw, cr = d.get("cache_write_tokens") or 0, d.get("cached_tokens") or 0
    plain = max(0, (u.get("prompt_tokens") or 0) - cw - cr)
    usd_m = plain * p.get("input", 0) + cw * (p.get("cache_write") or p.get("input", 0)) + cr * (p.get("cache_read") or p.get("input", 0)) + (u.get("completion_tokens") or 0) * p.get("output", 0)
    return usd_m / 1000


def note(api, model, credits, tokens, who=None):
    with _lock:
        calls.append({"stage": stage["name"], "api": api, "model": model or "-", "module": who or caller(), "credits": credits, "tokens": tokens})


def install(gateway):
    """게이트웨이의 실제 호출 지점을 감싼다 (캐시는 껐으므로 모든 호출이 여기를 지난다)."""
    post = gateway._post_uncached

    def post_uncached(path, payload, timeout=90.0):
        out = post(path, payload, timeout)
        u = out.get("usage") or {}
        c = GUARD_CREDITS_PER_ITEM * len(payload.get("input") or []) if path == "/guard/" else credits_of(payload.get("model"), u)
        note(API.get(path, path), payload.get("model"), c, (u.get("prompt_tokens") or 0) + (u.get("completion_tokens") or 0))
        return out

    gateway._post_uncached = post_uncached
    stream = gateway._stream
    real_usage = gateway.trace.usage

    class Rec:
        """흘려보내는 호출의 span 자리에 넣는 기록기: usage를 받아 두고, 추적이 켜져 있으면 진짜 span에도 넘긴다."""
        def __init__(self, real):
            self.real, self.u = real, {}

        def set_attribute(self, k, v):
            if self.real is not None:
                self.real.set_attribute(k, v)

    def usage(span, data):
        if isinstance(span, Rec):
            span.u = (data or {}).get("usage") or span.u
            return real_usage(span.real, data)
        return real_usage(span, data)

    gateway.trace.usage = usage                       # 한 번만 바꾼다 (동시에 흘려보내는 호출이 있어도 각자의 Rec에 담긴다)

    def stream_wrap(payload, info, span):
        who = caller()
        rec = Rec(span)
        try:
            yield from stream(payload, info, rec)
        finally:
            note("채팅", payload.get("model"), credits_of(payload.get("model"), rec.u), (rec.u.get("prompt_tokens") or 0) + (rec.u.get("completion_tokens") or 0), who)

    gateway._stream = stream_wrap
    stt = gateway._stt_call

    def stt_call(method, path, **kw):
        out = stt(method, path, **kw)
        if method == "POST":
            note("받아쓰기", gateway.STT_MODEL, float(out.get("credits_charged") or 0), 0)
        return out

    gateway._stt_call = stt_call


def load_prices(gateway):
    r = gateway._client.get(f"{config.BASE_URL}/models/", headers={"Authorization": f"Bearer {gateway._key()}"}, timeout=30).json()
    for m in r.get("data") or r:
        if isinstance(m, dict) and isinstance(m.get("pricing"), dict) and m["pricing"].get("per_tokens"):
            PRICE[m.get("id")] = m["pricing"]


def pick_questions(n):
    by = defaultdict(list)
    for it in SET["items"]:
        by[it["expect"]].append(it)
    total = len(SET["items"])
    out = []
    for kind, items in by.items():
        k = max(1, round(n * len(items) / total))
        out += items[:k]
    return out[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", help="올리기 단계에 쓸 강의 파일 (없으면 건너뛴다)")
    ap.add_argument("--minutes", type=float, default=5.0)
    ap.add_argument("--questions", type=int, default=20)
    ap.add_argument("--lecture", default="6af3309a33897")
    a = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="sm_apimap_"))
    db = tmp / "copy.db"
    with sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True) as s, sqlite3.connect(db) as d:      # 실제 DB는 읽기만
        s.backup(d)
    config.DB_PATH = db
    os.environ["DB_PATH"] = str(db)
    from server import ask as ask_mod, corpus, gateway, insights, report, speech, supplement
    install(gateway)
    load_prices(gateway)
    corpus.FORCE_DEMO = True
    t0 = time.time()

    if a.video:
        stage["name"] = "강의 올리기"
        clip = tmp / "clip.mp4"
        subprocess.run([speech.ffmpeg_exe(), "-v", "error", "-y", "-i", a.video, "-t", str(int(a.minutes * 60)), "-c", "copy", str(clip)], check=True)
        speech.prepare("apimap-eval", "API 지도 측정", clip, db_path=db, delete_source=True)
        print(f"올리기 {a.minutes}분: 호출 {sum(1 for c in calls if c['stage'] == stage['name'])}", flush=True)

    stage["name"] = "학생 질문"
    qs = pick_questions(a.questions)
    for i, it in enumerate(qs):
        for _ev, _p in ask_mod.ask_stream(SET["videos"][it["v"]], it["t"], it["q"], db_path=db):
            pass
        print(f"질문 {i + 1}/{len(qs)} {it['expect']:<9} {it['q'][:28]}", flush=True)
    time.sleep(5)                                                  # 기록(개인정보 가리기·저장)은 답 뒤에 따로 돈다

    stage["name"] = "교수자 화면"
    insights._merge_cache.clear()
    data = insights.insights(a.lecture, db_path=db)
    report._make_report(a.lecture, data, report.aggregate(data), None)
    report.suggestions(a.lecture, db_path=db)
    picks = [c["label"] for c in (data.get("clusters") or []) if c.get("size", 0) >= 3][:2]
    if picks:
        supplement.draft(a.lecture, picks, db_path=db)
    print(f"교수자 화면: 호출 {sum(1 for c in calls if c['stage'] == stage['name'])}", flush=True)

    summary: dict = {}
    for c in calls:
        s = summary.setdefault(c["stage"], {}).setdefault(c["api"], {}).setdefault(c["model"], {"calls": 0, "credits": 0.0, "tokens": 0, "modules": set()})
        s["calls"] += 1
        s["credits"] += c["credits"]
        s["tokens"] += c["tokens"]
        s["modules"].add(c["module"])
    for st in summary.values():
        for api in st.values():
            for m in api.values():
                m["credits"] = round(m["credits"], 3)
                m["modules"] = sorted(m["modules"])
    out = {"when": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0), "video_minutes": a.minutes if a.video else 0,
           "questions": len(qs), "lecture": a.lecture,
           "totals": {"calls": len(calls), "credits": round(sum(c["credits"] for c in calls), 2),
                      "apis": sorted({c["api"] for c in calls}), "models": sorted({c["model"] for c in calls if c["model"] != "-"}),
                      "modules": sorted({c["module"] for c in calls})},
           "summary": summary}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"report_api_map_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for st, apis in summary.items():
        print(f"\n[{st}]")
        for api, models in apis.items():
            for m, v in models.items():
                print(f"  {api:<8} {m:<24} 호출 {v['calls']:>4}  크레딧 {v['credits']:>8.2f}  {', '.join(v['modules'])}")
    t = out["totals"]
    print(f"\n합계 호출 {t['calls']}, 크레딧 {t['credits']}, API {len(t['apis'])}종, 모델 {len(t['models'])}개, 모듈 {len(t['modules'])}곳\n→ {path}")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
