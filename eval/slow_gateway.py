"""게이트웨이가 느린 날, 학생이 답을 받기까지 (ADR-0056, F134). 실제 게이트웨이·실제 DB를 쓰지 않는다: 임시 DB와 가짜 모델로 응답 시간만 흉내 낸다.
흉내 내는 질문: 근거가 애매한 새 영상 질문(강의 근거 답 → 「확인되지 않았어요」 → 갈래 판정 → 강의 밖 보충 설명). 갈래 판정에 걸리는 시간만 바꾼다.
- 1초: 평소(판정 중앙 약 1.1초, F102)
- 13초: 느린 날 실제로 본 값(F102)
- 75초: 응답이 멈춘 경우
재는 것: 질문을 보내고 마지막 답(done)이 올 때까지, 그리고 사이에 아무 조각도 오지 않은 가장 긴 시간. 질문창은 45초 동안 아무 조각도 오지 않으면 끊고 실패로 보인다(panel.js).
사용: python -X utf8 -m eval.slow_gateway   (크레딧 없음, 한 번에 최대 약 3분)"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from conftest import fake_embed  # noqa: E402
from server import ask as ask_mod, config, corpus, gateway, route  # noqa: E402

PANEL_IDLE_SEC = 45.0
FIRST_TOKEN_SEC = 1.0
LECTURE = "코르티졸 은 스트레스 호르몬 이고 부신 피질 에서 분비 된다"
OUTSIDE = ["우울증 약은 ", "신경전달물질 균형을 ", "조절해 기분을 안정시키는 방향으로 작용해요. ", "효과가 나타나기까지 몇 주가 걸리기도 해요."]


def setup(db):
    ch = corpus.chunk_segments([{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{LECTURE} {i}"} for i in range(3)])
    corpus.save_chunks("w3", "3주차 코르티졸", "speech", ch, fake_embed([c["text"] for c in ch]), db)
    corpus.set_meta("w3", course="c1", course_title="현대인의 뇌질환", week=3, path=db)
    config.MIN_SIMILARITY, config.ELSEWHERE_MIN_SIMILARITY = -1.0, 0.99          # 어떤 질문이든 「근거가 애매한 구간」에 든다


def stream(messages, max_tokens=1400, info=None):
    outside = "강의 영상과 강의자료에는 나오지 않는다" in messages[0]["content"]
    time.sleep(FIRST_TOKEN_SEC)
    for piece in (OUTSIDE if outside else ["강의에서 확인되지 않았어요."]):
        time.sleep(0.05)
        yield piece


def run(db, judge_sec, q):
    gateway.chat = lambda messages, **kw: (time.sleep(judge_sec), "내용")[1]
    route._kind_cache.clear()
    stamps, out = [time.perf_counter()], {}

    def go():
        for kind, value in ask_mod.ask_stream("w3", 5.0, q, embedder=fake_embed, db_path=db):
            stamps.append(time.perf_counter())
            if kind == "done":
                out["r"] = value
    th = threading.Thread(target=go, daemon=True)
    th.start()
    while th.is_alive():
        th.join(0.2)
        if time.perf_counter() - stamps[-1] >= PANEL_IDLE_SEC:
            return {"cut": True, "after": round(stamps[-1] - stamps[0] + PANEL_IDLE_SEC, 1)}          # 질문창이 끊었다 (서버는 계속 기다린다)
    r = out["r"]
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    return {"cut": False, "done": round(stamps[-1] - stamps[0], 1), "max_gap": round(max(gaps), 1), "route": "강의 밖 보충 설명" if r.get("outside") else r.get("route")}


def main():
    gateway.chat_stream = stream
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "t.db"
        setup(db)
        for i, sec in enumerate((1, 13, 75)):
            r = run(db, sec, f"우울증 약물 작용기전 {i}")
            if r["cut"]:
                print(f"판정 {sec:>2}초: {PANEL_IDLE_SEC:.0f}초 동안 아무것도 오지 않아 질문창이 끊음 → 학생은 {r['after']}초에 실패를 봄")
            else:
                print(f"판정 {sec:>2}초: {r['done']}초에 답 끝 ({r['route']}), 가장 긴 공백 {r['max_gap']}초")
            sys.stdout.flush()
    os._exit(0)                                              # 멈춘 판정을 기다리는 스레드는 두고 끝낸다


if __name__ == "__main__":
    main()
