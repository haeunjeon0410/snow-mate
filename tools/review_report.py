"""교수자 「확인 필요」 결과 집계: 판정 모델이 올린 것을 교수자가 어떻게 판정했는지 본다. 판정 기준(review.decide)을 고칠 근거로 쓴다.
사용: python -X utf8 -m tools.review_report [DB 경로]   (질문 글은 가려진 것만 저장되어 있다. 출력에는 질문 글을 넣지 않는다)
      python -X utf8 -m tools.review_report --rejudge [DB 경로]
        대기 중인 「확인 필요」를 고친 입력으로 다시 판정한다: 근거는 원문으로(시연 도구가 화면용 160자 발췌로 판정시켰다), 답의 인용 번호는 근거 번호에 맞춰서(F126, F127).
        통과하면 대기에서 빠진다(가상 항목은 지운다: 시연 도구가 통과한 답을 남기지 않는 것과 같다). 실제 판정 모델을 부른다: 항목 하나에 약 0.5~1크레딧. 먼저 DB를 복사해 둔다."""
import json
import re
import sqlite3
import sys
from collections import Counter

from server import config, corpus, review

SNIPPET = 160            # 답 결과의 근거 글은 화면용으로 앞 160자만 온다 (ask._finish)


def full_text(con, video_id: str, text: str) -> str:
    """화면용 발췌로 저장된 근거의 원문: 같은 영상의 청크 → 같은 강좌의 다른 영상 → 올린 보충 자료에서 그 발췌로 시작하는 글. 못 찾으면 받은 글 그대로."""
    if len(text) < SNIPPET:
        return text
    n = len(text)
    for sql, args in (("SELECT text FROM chunks WHERE video_id=? AND substr(text, 1, ?)=? LIMIT 1", (video_id, n, text)),
                      ("SELECT c.text FROM chunks c JOIN videos v ON v.id = c.video_id WHERE v.course IS NOT NULL AND v.course=(SELECT course FROM videos WHERE id=?) AND substr(c.text, 1, ?)=? LIMIT 1", (video_id, n, text)),
                      ("SELECT text FROM supplement_chunks WHERE substr(text, 1, ?)=? LIMIT 1", (n, text))):
        row = con.execute(sql, args).fetchone()
        if row:
            return row[0]
    return text


def rejudge(path=None, ask=None) -> dict:
    """대기 중인 「확인 필요」를 근거 원문과 맞춘 인용 번호로 다시 판정해 고쳐 쓴다. {"rejudged", "restored"(근거 원문을 되찾은 항목), "still"(여전히 확인 필요), "passed"}."""
    with corpus.connect(path) as con:
        rows = con.execute("SELECT id, video_id, answer, sources, synthetic FROM reviews WHERE status='needs_check' ORDER BY id").fetchall()
        work = []
        for rid, vid, answer, src, syn in rows:
            sources = json.loads(src)
            full = [{**s, "text": full_text(con, vid, s.get("text") or "")} for s in sources]
            cited = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", answer or "")})
            fixed = review.renumber(answer or "", cited) if len(cited) == len(full) else re.sub(r"\s*\[S\d+\]", "", answer or "")      # 저장된 근거는 인용 번호 순이다. 개수가 다르면 번호를 맞출 수 없어 번호 없이 판정시킨다
            work.append((rid, syn, fixed, full, full != sources))
    out = {"rejudged": 0, "restored": 0, "still": 0, "passed": 0}
    for rid, syn, answer, sources, restored in work:
        evidence = "\n\n".join(f"[S{i}] {s['text'][:review.MAX_SOURCE_CHARS]}" for i, s in enumerate(sources, 1))
        verdicts = review.judge(answer, evidence, ask=ask)
        status = review.decide(verdicts)
        if status == "skipped":
            continue                                        # 판정 모델이 답하지 않았다: 그대로 둔다
        out["rejudged"] += 1
        out["restored"] += restored
        out["still" if status == "needs_check" else "passed"] += 1
        with corpus.connect(path) as con:
            if status == "ok" and syn:
                con.execute("DELETE FROM reviews WHERE id=?", (rid,))
            else:
                con.execute("UPDATE reviews SET answer=?, sources=?, verdicts=?, status=? WHERE id=?", (answer, json.dumps(sources, ensure_ascii=False), json.dumps(verdicts), status, rid))
        print(f"  #{rid} {'가상' if syn else '실제'}: {'+'.join(verdicts)} → {status}" + (" (근거 원문 되찾음)" if restored else ""))
    return out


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
    args = [a for a in sys.argv[1:] if a != "--rejudge"]
    if "--rejudge" in sys.argv[1:]:
        print(rejudge(args[0] if args else None))
    else:
        main(args[0] if args else None)
