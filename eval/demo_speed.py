"""시연 흐름에서 화면이 서버를 기다리는 시간 (12/01, F158). 시연 대본(extension/guide-script.js)의 순서대로 화면이 부르는 주소를 그대로 부른다.
새로 켠 서버를 흉내 낸다: DB와 데이터 폴더의 사본으로, 한 프로세스에서 처음 부를 때(메모리에 든 것 없음)의 시간과 그때 부른 모델 호출을 센다.
보는 것: ① 어느 단계가 오래 걸리는가 ② 그 시간이 모델을 기다리는 것인가(질문에 답하는 것은 본래 모델을 부른다. 그 밖의 단계가 모델을 부르면 미리 만들어 둘 수 있다)
③ 질문은 첫 글자까지의 시간과 끝까지의 시간.
실제 DB·파일은 건드리지 않는다(사본에 질문 기록과 보충 자료 올리기가 남는다). 답변 모델을 실제로 부른다: 질문 5개 안팎, 어림 3크레딧.
--warm: 서버가 뒤에서 미리 만들어 두는 일을 켠다(12/01): 강좌의 리포트 화면을 열 때 채우기, Q&A 글 미리 다듬기. 그리고 학생의 마지막 질문 30초 뒤에
서버가 스스로 하는 미리 계산(report.warm)을 그 자리에서 한 번 돌리고 걸린 시간을 따로 적는다. 없으면 미리 만들지 않을 때(화면이 그대로 기다리는 시간)다.
두 경우 모두 교수자가 리포트를 읽는 시간(5초)과 학생이 답을 읽는 시간(3초)을 둔다: 그 사이에 끝나는 뒤쪽 일은 기다림이 아니다.
사용: python -X utf8 -m eval.demo_speed [--warm] [--json 결과.json] [--slow 1.0]"""
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "data"
COURSE, L1, L2 = "88240", "6af3309a33897", "6af5b81c49085"          # 재무회계, 11주차(1), 11주차(2) (시연 대본과 같다)
TMP = Path(tempfile.mkdtemp(prefix="sm_demo_speed_"))
(TMP / "slides").mkdir()
for name in ("sources", "supplements"):
    if (REAL / name).is_dir():
        shutil.copytree(REAL / name, TMP / name)
for d in (REAL / "slides").glob("*"):
    if d.is_dir() and (d.name in (L1, L2) or d.name.startswith((f"sup-{L1}-", f"sup-{L2}-"))):
        shutil.copytree(d, TMP / "slides" / d.name)
_src = sqlite3.connect(f"file:{(REAL / 'snowmate.db').as_posix()}?mode=ro", uri=True)
_dst = sqlite3.connect(TMP / "snowmate.db")
_src.backup(_dst)
_dst.close()
_src.close()
os.environ["DB_PATH"] = str(TMP / "snowmate.db")
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_CACHE"] = "1"
WARM = "--warm" in sys.argv
if WARM:
    os.environ.pop("SNOWMATE_NO_WARM", None)
else:
    os.environ["SNOWMATE_NO_WARM"] = "1"          # 미리 만들지 않을 때

import argparse  # noqa: E402
import json  # noqa: E402

from server import config  # noqa: E402

config.DATA_DIR = TMP          # 다른 모듈이 불러오기 전에
config.OPEN_INSTRUCTOR = True
from fastapi.testclient import TestClient  # noqa: E402

from server import gateway, main  # noqa: E402

import threading  # noqa: E402

calls: list[str] = []
behind: list[tuple] = []          # 화면이 부른 것이 아닌(뒤에서 도는 스레드의) 모델 호출: (시작 시각, 걸린 시간, 종류, 스레드)
T0 = time.time()
for _name in ("chat", "chat_stream", "embed", "embed_many"):
    def _wrap(fn, name=_name):
        def inner(*a, **k):
            calls.append(name)
            t = time.time()
            try:
                return fn(*a, **k)
            finally:
                who = threading.current_thread().name
                if not who.startswith(("MainThread", "AnyIO", "asyncio")):
                    behind.append((round(t - T0, 1), round(time.time() - t, 1), name, who))
        return inner
    setattr(gateway, _name, _wrap(getattr(gateway, _name)))
client = TestClient(main.app)
rows: list[dict] = []
INSTALL = "demospeed0001"


def step(who: str, name: str, fn, answers: bool = False):
    n, t = len(calls), time.time()
    extra = fn() or {}
    row = {"who": who, "name": name, "at": round(t - T0, 1), "secs": round(time.time() - t, 2), "model": calls[n:], "answers": answers, **extra}
    rows.append(row)
    first = f" · 첫 글자 {row['first']:.2f}s" if row.get("first") is not None else ""
    print(f"  {who:3s} {name:42s} {row['secs']:6.2f}s{first}  모델 {dict((c, row['model'].count(c)) for c in dict.fromkeys(row['model'])) or '-'}{'  ' + str(row['note']) if row.get('note') else ''}", flush=True)
    return row


def get(path: str):
    r = client.get(path)
    return {"note": f"HTTP {r.status_code}"} if r.status_code != 200 else {}


def post(path: str, body: dict):
    r = client.post(path, json=body)
    return ({"note": f"HTTP {r.status_code} {r.text[:60]}"} if r.status_code not in (200, 202) else {}), (r.json() if r.status_code == 200 else None)


last = {}


def ask(video_id: str, t: float, question: str, mode: str | None = None):
    body = {"video_id": video_id, "t": t, "question": question, "mode": mode, "history": [last["turn"]] if mode and last.get("turn") else []}
    t0, first, done, text = time.time(), None, None, ""
    with client.stream("POST", "/ask/stream", json=body) as r:
        event = ""
        for line in r.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:])
                if event == "delta":
                    first = first if first is not None else time.time() - t0
                    text += data.get("t", "")
                elif event == "done":
                    done = data
                elif event == "error":
                    return {"note": f"오류 {data}"}
    answer = (done or {}).get("answer") or text
    last["turn"] = {"q": question[:500], "a": answer[:1500]}
    return {"first": round(first, 2) if first is not None else None, "note": f"{(done or {}).get('route') or '강의 안'} · {len(answer)}자"}


def main_():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--warm", action="store_true")
    ap.add_argument("--slow", type=float, default=1.0, help="이 시간(초)을 넘으면 느린 단계로 센다")
    a = ap.parse_args()
    print("시연 흐름 (새로 켠 서버, 처음 부를 때)" + (" · 미리 만들기 켬" if WARM else " · 미리 만들지 않음"))
    step("학생", "강좌 홈: 질문창을 띄울지", lambda: get(f"/course/status?course={COURSE}"))
    step("학생", "강좌 홈: 준비 표시 (11주차(1))", lambda: get(f"/lecture/{L1}/status"))
    step("학생", "강좌 홈: 보충 자료 표시", lambda: get(f"/supplements/course?course={COURSE}"))
    step("학생", "강좌 홈 질문: 기말고사 언제·범위", lambda: ask(f"course-{COURSE}", 0, "기말고사 언제고 범위가 어디까지예요?"), answers=True)
    step("학생", "11주차(1): 지난 강의 복습", lambda: get(f"/lecture/{L1}/recap"))
    step("학생", "11주차(1): 챕터", lambda: get(f"/lecture/{L1}/chapters"))
    step("학생", "11주차(1): 검색 「고정 리스료」", lambda: get(f"/lecture/{L1}/search?q=고정 리스료"))
    step("학생", "질문: 여기 이해가 안 돼요 (61:20)", lambda: ask(L1, 3680, "여기 이해가 안 돼요"), answers=True)
    step("학생", "질문: 내재이자율이 뭐예요?", lambda: ask(L1, 3700, "내재이자율이 뭐예요?"), answers=True)
    step("학생", "근거 칩: 강의자료 쪽 그림", lambda: get(f"/slides/{L1}/16"))
    step("학생", "꼬리 질문: 예시로", lambda: ask(L1, 3700, "내재이자율이 뭐예요?", mode="example"), answers=True)
    step("학생", "질문: 강의 밖 (시장금리 변동)", lambda: ask(L1, 3720, "시장금리 변동이 큰 계약은 내재이자율을 어떻게 산정하나요?"), answers=True)
    time.sleep(3)                                         # 학생이 답을 읽는 동안
    step("학생", "Q&A 글 초안", lambda: post("/qna/draft", {"video_id": L1, "t": 3720, "question": "시장금리 변동이 큰 계약은 내재이자율을 어떻게 산정하나요?"})[0])
    step("학생", "11주차(1): 단원 정리", lambda: get(f"/lecture/{L1}/summary"))
    if WARM:                                              # 서버가 마지막 질문 30초 뒤에 스스로 하는 일 (교수자가 최근에 화면을 썼을 때, report.warm_later)
        from server import report
        n, t = len(calls), time.time()
        report.warm(L1)
        print(f"  (뒤에서) 질문 뒤의 미리 계산: 주제·리포트·제안·학기 전체 {time.time() - t:.1f}s · 모델 {len([c for c in calls[n:] if c.startswith('chat')])}번", flush=True)
    step("교수", "리포트: 강의 목록", lambda: get(f"/videos?course={COURSE}"))
    step("교수", "리포트 11주차(1): 숫자·그래프", lambda: get(f"/insights?video_id={L1}&light=true"))
    step("교수", "리포트 11주차(1): 주제", lambda: get(f"/insights?video_id={L1}"))
    step("교수", "리포트 11주차(1): 이번 주 리포트", lambda: post("/report", {"video_id": L1})[0])
    step("교수", "리포트 11주차(1): 제안", lambda: get(f"/suggestions?video_id={L1}"))
    step("교수", "리포트 11주차(1): 확인 필요", lambda: get(f"/reviews?video_id={L1}"))
    step("교수", "리포트 11주차(1): 교수자에게 온 질문", lambda: get(f"/forwards?video_id={L1}"))
    sup = {}

    def load_sup():
        r = client.get(f"/supplements?video_id={L1}")
        sup.update((r.json().get("items") or [{}])[0] if r.status_code == 200 else {})
        return {} if sup else {"note": f"HTTP {r.status_code}"}
    step("교수", "보충 자료 「고치기」: 불러오기", load_sup)
    body = {"video_id": L1, "labels": (sup.get("label") or "주제").split(" · "), "hints": sup.get("topics") or [], "title": sup.get("title") or "보충 자료", "heading": sup.get("heading") or "",
            "points": [{k: p[k] for k in ("text", "sources", "keys", "head", "q") if k in p} for p in sup.get("points") or [{"text": "항목"}]], "table": sup.get("table"), "chart": sup.get("chart")}
    preview = {k: body[k] for k in ("video_id", "title", "heading", "points", "table", "chart")}
    time.sleep(5)                                         # 교수자가 리포트를 읽는 동안 (원본 스타일을 뒤에서 읽는다)
    step("교수", "보충 자료: 미리 보기 그리기", lambda: post("/supplement/preview", preview)[0])
    step("교수", "보충 자료: 「다시 업로드」", lambda: post("/supplement", body)[0])
    step("학생", "11주차(2): 지난 강의 복습", lambda: get(f"/lecture/{L2}/recap"))
    step("학생", "복습: 보충 자료 첫 쪽 그림", lambda: get(f"/slides/sup-{L1}-{sup.get('id')}/1"))
    step("학생", "복습: 보충 자료 열람 기록", lambda: post(f"/supplement/{sup.get('id')}/view", {"install": INSTALL})[0])
    step("학생", "내 학습 기록: 단원 정리 (저장된 것)", lambda: get(f"/lecture/{L1}/summary?cached=1"))
    step("교수", "보충 자료 「분석 보기」", lambda: get(f"/supplements/result?video_id={L1}"))
    step("교수", "학기 전체", lambda: get(f"/semester?course={COURSE}"))
    slow = [r for r in rows if not r["answers"] and r["secs"] > a.slow]
    waits_model = [r for r in rows if not r["answers"] and any(c in ("chat", "chat_stream") for c in r["model"])]
    asks = [r for r in rows if r["answers"]]
    print(f"\n질문이 아닌 단계 {len(rows) - len(asks)}개: {a.slow}초 넘음 {len(slow)}개 · 글 쓰는 모델을 기다린 단계 {len(waits_model)}개")
    for r in sorted({id(x): x for x in slow + waits_model}.values(), key=lambda r: -r["secs"]):
        print(f"   {r['secs']:.2f}s  {r['who']} {r['name']}  모델 {r['model']}")
    firsts = [r["first"] for r in asks if r.get("first") is not None]
    if firsts:
        print(f"질문 {len(asks)}개: 첫 글자 {min(firsts):.2f}~{max(firsts):.2f}s · 끝까지 {min(r['secs'] for r in asks):.2f}~{max(r['secs'] for r in asks):.2f}s")
    if behind:
        print("뒤에서 돈 모델 호출 (시작 시각 s, 걸린 시간 s, 종류, 스레드): " + ", ".join(f"{b[0]}+{b[1]} {b[2]}@{b[3][:14]}" for b in behind))
        print("단계 시작 시각: " + ", ".join(f"{r['at']} {r['name'][:10]}" for r in rows if r["secs"] > a.slow or r["who"] == "교수"))
    if a.json:
        Path(a.json).write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main_())
