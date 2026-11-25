"""주제 묶음의 모양 점검 (교수자 화면 「많이 나온 주제」). 강의 하나가 한 주제(예: 리스)일 때 질문이 한 묶음에 몰리는지,
수업 내용이 아닌 질문(시험에 중요한지, 자격증·진로)이 「other」로 빠지는지 실제 DB의 질문으로 본다.
사용: python -X utf8 -m eval.topic_shape <영상 id>... [--runs 3] [--db 경로]   (합치기 모델을 실제 Gateway로 부른다. 영상마다 runs번, flash-lite 한 번 약 0.1크레딧)
지표: 묶음 수(other 제외), 가장 큰 묶음의 비율, other로 빠진 질문, 표시한 질문(--watch)이 어디로 갔는지.
한계: 정답 주제가 없는 실제 질문이라 정확도(F1)는 아니다. 정답이 있는 가상 질문의 F1은 eval/insights_eval.py."""
import argparse
import os
import sqlite3

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import config, insights  # noqa: E402

WATCH = ("CPA", "회계사", "자격증", "시험")


def questions(video_id, db):
    with sqlite3.connect(db) as con:
        return [r[0] for r in con.execute("SELECT text FROM questions WHERE video_id=? AND text IS NOT NULL AND (origin IS NULL OR origin != 'home') ORDER BY id", (video_id,))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--db", default=str(config.DB_PATH))
    a = ap.parse_args()
    for vid in a.videos:
        texts = questions(vid, a.db)
        vecs = insights._embed_cached(texts, None, a.db)
        micro = insights.cluster_indices(vecs, insights.MICRO_SIM)
        print(f"[{vid}] 질문 {len(texts)}개, 1차 묶음 {len(micro)}개")
        for run in range(a.runs):
            insights._merge_cache.clear()
            groups = insights.merge_and_label(micro, texts)
            content = [g for g in groups if not g.get("other")]
            other = [texts[i] for g in groups if g.get("other") for i in g["members"]]
            biggest = max((len(g["members"]) for g in content), default=0)
            watched = {texts[i][:30]: ("other" if g.get("other") else g["label"]) for g in groups for i in g["members"] if any(w in texts[i] for w in WATCH)}
            print(f"  {run + 1}회: 주제 {len(content)}개, 가장 큰 주제 {biggest}/{len(texts)} ({biggest / max(len(texts), 1):.0%}), other {len(other)}개")
            print("     주제:", ", ".join(f"{g['label']} {len(g['members'])}" for g in sorted(content, key=lambda g: -len(g["members"]))))
            print("     시험·자격증 질문 →", watched)


if __name__ == "__main__":
    main()
