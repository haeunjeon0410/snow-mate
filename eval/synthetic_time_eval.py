"""가상 질문 시점을 대본에 맞출 수 있는지 잰 기록 (11/25, F103). 결과가 기준(정답 구간 80%)에 못 미쳐 서비스에는 넣지 않았다.
방법: 질문과 가장 닮은 교수님 설명 조각 안의 시점.
① 정답 구간이 있는 질문(course_set_fin 강의 안 48개, 대본 조각에서 만든 질문)에 써서 고른 시점이 정답 구간 안에 드는 비율, 교수자 화면 그래프의 같은 막대에 드는 비율. 비교: 영상 안 아무 때(균등).
② 지금 DB의 가상 질문(대본이 있는 영상만, 시점은 쪽 번호 비례): 질문과 「그 시점에 교수님이 하는 말」의 유사도, 지금 시점 vs 다시 놓은 시점 (DB는 바꾸지 않는다).
사용: python -X utf8 -m eval.synthetic_time_eval   (질문 글 임베딩만, 어림 2크레딧)"""
import json
import os
import statistics as st
from pathlib import Path

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_RECORD"] = "1"

import numpy as np  # noqa: E402

from server import corpus, gateway, insights  # noqa: E402

SET = json.loads((Path(__file__).parent / "course_set_fin.json").read_text(encoding="utf-8"))
PREFIX = ["근데 ", "혹시 ", "아 "]                       # server/demo_seed.PREFIX의 빈 칸 아닌 것 (같은 질문을 여러 학생이 묻는 것처럼 붙인 말)


def place(chunks, mat, q):
    sp = [i for i, c in enumerate(chunks) if c["kind"] == "speech"]
    c = chunks[sp[int(np.argmax(np.asarray(mat)[sp] @ np.asarray(q)))]]
    return (c["start"] + c["end"]) / 2


def speech_at(chunks, t):
    sp = [i for i, c in enumerate(chunks) if c["kind"] == "speech"]
    inside = [i for i in sp if chunks[i]["start"] <= t <= chunks[i]["end"]]
    return inside[0] if inside else min(sp, key=lambda i: min(abs(chunks[i]["start"] - t), abs(chunks[i]["end"] - t)))


def method_check():
    items = [i for i in SET["items"] if i["expect"] == "in"]
    vecs = gateway.embed([i["q"] for i in items])
    hit = same_bar = 0
    uniform, miss = [], []
    for it, v in zip(items, vecs):
        chunks, mat = corpus.load_video(SET["videos"][it["v"]])
        t = place(chunks, mat, v)
        lo, hi = it["window"]
        hit += lo <= t <= hi
        if not lo <= t <= hi:
            miss.append(min(abs(t - lo), abs(t - hi)))
        dur = max(c["end"] for c in chunks if c["kind"] == "speech")
        b = insights.bin_for(dur)
        same_bar += int(t // b) in {int(lo // b), int(hi // b)}
        uniform.append(max(0, min(hi, dur) - max(lo, 0)) / dur)
    print(f"① 정답 구간 안 {hit}/{len(items)} ({hit / len(items):.0%}), 그래프의 같은 막대({b}초) {same_bar}/{len(items)} | 아무 때(균등) 기대 {st.mean(uniform):.0%} | 빗나간 거리 중앙 {st.median(miss):.0f}초")


def db_check():
    with corpus.connect(None) as con:
        rows = con.execute("SELECT q.video_id, q.t, q.text FROM questions q WHERE q.synthetic=1 AND q.text IS NOT NULL AND EXISTS "
                           "(SELECT 1 FROM chunks c WHERE c.video_id=q.video_id AND c.kind='speech')").fetchall()
    strip = lambda s: next((s[len(p):] for p in PREFIX if s.startswith(p)), s)          # noqa: E731
    uniq = sorted({strip(r[2]) for r in rows})
    vec = dict(zip(uniq, gateway.embed(uniq)))
    before, after = [], []
    for vid, t, text in rows:
        chunks, mat = corpus.load_video(vid)
        q = np.asarray(vec[strip(text)])
        before.append(float(np.asarray(mat[speech_at(chunks, t)]) @ q))
        after.append(float(np.asarray(mat[speech_at(chunks, place(chunks, mat, q))]) @ q))
    print(f"② 대본이 있는 영상 {len({r[0] for r in rows})}개의 가상 질문 {len(rows)}개: 질문과 그 시점 교수님 말의 유사도 중앙 지금 {st.median(before):.3f} → 다시 놓으면 {st.median(after):.3f}")


if __name__ == "__main__":
    method_check()
    db_check()
