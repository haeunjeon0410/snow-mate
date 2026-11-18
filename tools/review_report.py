"""교수자 「확인 필요」 결과 집계: 판정 모델이 올린 것을 교수자가 어떻게 판정했는지 본다. 판정 기준(review.decide)을 고칠 근거로 쓴다.
사용: python -X utf8 -m tools.review_report [DB 경로]   (질문 글은 가려진 것만 저장되어 있다. 출력에는 질문 글을 넣지 않는다)"""
import json
import sqlite3
import sys
from collections import Counter

from server import config


def main(path=None):
    con = sqlite3.connect(str(path or config.DB_PATH))
    rows = con.execute("SELECT status, reason, verdicts FROM reviews").fetchall()
    if not rows:
        print("판정 기록이 아직 없어요")
        return
    st = Counter(r[0] for r in rows)
    print(f"판정 {len(rows)}건:", ", ".join(f"{k} {v}" for k, v in sorted(st.items())))
    done = st["confirmed"] + st["rejected"]
    print(f"교수자가 누른 것 {done}건 (대기 {st['needs_check']}건)")
    if done:
        print(f"  올린 것 중 실제로 틀렸다고 한 비율: {st['rejected']}/{done} = {st['rejected'] / done:.0%}  (표본이 작으면 방향만 본다)")
        for reason in sorted({r[1] for r in rows}):
            c = Counter(r[0] for r in rows if r[1] == reason)
            n = c["confirmed"] + c["rejected"]
            if n:
                print(f"  이유 {reason}: 눌린 {n}건 중 틀렸어요 {c['rejected']}건")
        pat = Counter()
        for s, _, v in rows:
            if s in ("confirmed", "rejected"):
                pat[(tuple(sorted(json.loads(v))), s)] += 1
        print("  판정 조합별 (모델 둘의 판정 → 교수자):")
        for (v, s), n in sorted(pat.items(), key=lambda x: -x[1]):
            print(f"    {'+'.join(v):28s} → {s} {n}")
    ok = st["ok"]
    print(f"통과(ok) {ok}건, 건너뜀(skipped) {st['skipped']}건")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
