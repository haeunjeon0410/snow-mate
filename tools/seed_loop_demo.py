"""시연용: 한 강좌에서 교수자 순환(학생 질문 → 교수자 화면 → 보충 자료 → 다음 강의의 학생 → 지표가 교수자에게)이 끝까지 보이게 채운다.
실제 학생 데이터가 아니다(공고 8항). 넣는 질문·열람·북마크·전달은 모두 synthetic=1이라 교수자 화면의 「가상 데이터」 스위치를 끄면 빠진다.
보충 자료는 실제 기능(초안 모델, 다른 계열 모델 판정, 원본 스타일 PDF, 근거 임베딩)으로 만들어 올린다. 학생 쪽 반응(연 학생, 북마크, 관련 질문,
강좌 홈 질문, Q&A에 남긴 질문)만 가상이다. tools/seed_semester_demo.py로 학기 질문을 먼저 채운 강좌에 쓴다.

하는 일:
1. 질문이 있는 강의마다 교수자 화면의 주제 묶음을 지금 판으로 만들어 둔다(돌아보기·학기말 리포트가 저장된 묶음을 쓴다). 모델 호출 강의당 1~2번.
2. 고른 강의(--lecture, 기본: 질문이 있는 가장 나중 강의의 바로 앞 강의)에 많이 나온 주제 1~2개로 보충 자료 초안을 만들고, 판정 경고는 교수자가
   확인한 것으로 두고 올린다(모델 2번 + 임베딩).
3. 그다음 강의에서 학생들이 그 보충 자료를 열고(--views) 북마크하고(--saves), 그 주제를 다시 묻는 질문 몇 개가 보충 자료를 근거로 답한 것으로 남는다(관련 질문).
4. 강좌 홈 질문: 최근 강의 몇 곳에 수업 내용 질문을 「강좌 홈에서 온 질문」으로, 운영 문의(시험·과제 일정) 개수를 강좌 자리에 넣는다.
5. 「Q&A에 남긴 질문」: 그 강의의 강의 밖 가상 질문 몇 개를 전달한 것으로 넣는다.
넣은 것의 번호는 data/demo_loop.json에 적고, --reset이 그것만 지운다(보충 자료와 그 파일도). 같은 강좌에 두 번 넣으면 먼저 넣은 것을 지우고 다시 넣는다.

사용: python -X utf8 -m tools.seed_loop_demo <강좌번호> [--lecture 영상id] [--views 23] [--saves 9] [--home 3] [--admin 9] [--forwards 3]
      python -X utf8 -m tools.seed_loop_demo <강좌번호> --reset
비용: 강의 수 × 약 0.2~0.5크레딧(묶음) + 약 2크레딧(보충 자료). 실행 끝에 쓴 크레딧을 알린다(개발 호출 보호선 아래면 시작하지 않는다)."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")      # 묶음·초안은 서비스 DB에 저장한다 (개발 디스크 캐시는 쓰지 않는다)
import argparse
import json
import random
import time
import uuid

from server import config, corpus, gateway, insights, supplement

RECORD = config.DATA_DIR / "demo_loop.json"
SUGGEST_MIN = 3                                       # 교수자 화면의 보충 자료 제안과 같은 기준 (질문 3개 이상인 주제)


def lectures(course: str) -> list[dict]:
    """질문이 있는 강의를 강의 순서(주차 → 이름 → 번호, corpus.previous_video와 같다)로."""
    with corpus.connect() as con:
        rows = con.execute("SELECT v.id, v.title, v.week, (SELECT COUNT(*) FROM questions q WHERE q.video_id = v.id) FROM videos v "
                           "WHERE v.course = ? AND v.id NOT LIKE 'pdf-%' AND v.week IS NOT NULL", (course,)).fetchall()
    rows = [r for r in rows if r[3] > 0]
    rows.sort(key=lambda r: (r[2], r[1] or "", r[0]))
    return [{"video_id": r[0], "title": r[1], "week": r[2], "questions": r[3]} for r in rows]


def load_record() -> dict:
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def reset(course: str) -> None:
    rec = load_record().get(course)
    if not rec:
        print("지울 것이 없습니다")
        return
    if rec.get("supplement"):
        supplement.remove(rec["supplement"])
    with corpus.connect() as con:
        qs = rec.get("questions", [])
        con.executemany("DELETE FROM supplement_questions WHERE question_id=?", [(q,) for q in qs])
        con.executemany("DELETE FROM questions WHERE id=? AND synthetic=1", [(q,) for q in qs])
        con.executemany("DELETE FROM forwards WHERE id=?", [(f,) for f in rec.get("forwards", [])])
        con.executemany("UPDATE questions SET forwarded=0 WHERE id=?", [(q,) for q in rec.get("forwarded", [])])
    all_ = load_record()
    all_.pop(course, None)
    RECORD.write_text(json.dumps(all_, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"지웠습니다: 보충 자료 {rec.get('supplement')}, 질문 {len(rec.get('questions', []))}개, 전달 {len(rec.get('forwards', []))}개")


def add_question(video_id: str, t: float, text, outcome: str, origin: str, day: str) -> int:
    qid = corpus.log_question(video_id, t, text, outcome, 0.7, day, origin=origin)
    with corpus.connect() as con:
        con.execute("UPDATE questions SET synthetic=1 WHERE id=?", (qid,))
    return qid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--lecture")
    ap.add_argument("--views", type=int, default=23)
    ap.add_argument("--saves", type=int, default=9)
    ap.add_argument("--home", type=int, default=3, help="강좌 홈 수업 내용 질문을 넣을 최근 강의 수 (강의마다 2개)")
    ap.add_argument("--admin", type=int, default=9, help="운영 문의 개수")
    ap.add_argument("--forwards", type=int, default=3)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    corpus.FORCE_DEMO = True                          # 가상 질문까지 모두 보고 묶는다 (교수자 화면의 가상 데이터 스위치가 꺼져 있어도)
    if a.reset:
        reset(a.course)
        return
    if load_record().get(a.course):
        reset(a.course)
    rng = random.Random(a.seed)
    day = time.strftime("%Y-%m-%d")
    lecs = lectures(a.course)
    if len(lecs) < 2:
        raise SystemExit("질문이 있는 강의가 둘 이상 필요합니다 (tools.seed_semester_demo 먼저)")
    print(f"1. 주제 묶음: 강의 {len(lecs)}개")
    topics = {}
    for lec in lecs:
        data = insights.insights(lec["video_id"])
        topics[lec["video_id"]] = [c for c in data.get("clusters") or []]
        print(f"   {lec['week']}주 {lec['title'][:24]}: 주제 {len(topics[lec['video_id']])}개")
    ids = [x["video_id"] for x in lecs]
    target = a.lecture or ids[-2]
    nxt = ids[ids.index(target) + 1]
    picks = [c["label"] for c in topics[target] if c["size"] >= SUGGEST_MIN][:2] or [topics[target][0]["label"]]
    print(f"2. 보충 자료: {target} 「{' · '.join(picks)}」")
    d = supplement.draft(target, picks)
    points = [{"text": p["text"], "sources": p.get("sources") or [], "keys": p.get("keys") or [], "extra": bool(p.get("extra"))} for p in d["points"]]
    table = {k: v for k, v in d["table"].items() if k != "flags"} if d.get("table") else None
    sid = supplement.save(target, d["labels"], d["title"], points, heading=d.get("heading") or "", table=table, chart=d.get("chart"),
                          embedder=lambda texts: gateway.embed_many(texts))
    print(f"   올림: {sid} 「{d['title']}」 항목 {len(points)}개")
    rec = {"supplement": sid, "questions": [], "forwards": [], "forwarded": []}
    print(f"3. 다음 강의 {nxt}: 연 학생 {a.views}, 북마크 {a.saves}")
    with corpus.connect() as con:                                       # 가상 열람·북마크: synthetic=1이라 교수자 화면의 가상 데이터 스위치를 끄면 빠진다
        for i in range(a.views):
            viewer = uuid.uuid4().hex[:16]
            con.execute("INSERT INTO supplement_views(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, viewer, day))
            if i < a.saves:
                con.execute("INSERT INTO supplement_saves(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, viewer, day))
    with corpus.connect() as con:
        times = [r[0] for r in con.execute("SELECT t FROM questions WHERE video_id=? AND origin != 'home'", (nxt,)).fetchall()] or [60.0]
    again = [e for c in topics[target] if c["label"] in picks for e in [c["representative"], *c.get("examples", [])]]
    for text in list(dict.fromkeys(again))[:4]:                         # 보충 자료를 보고도 같은 주제를 다시 묻는 질문: 그 자료를 근거로 답한 것으로
        qid = add_question(nxt, rng.choice(times), text, "answered", "video", day)
        with corpus.connect() as con:
            con.execute("INSERT INTO supplement_questions(question_id, sid, score) VALUES (?,?,?)", (qid, sid, 0.72))
        rec["questions"].append(qid)
    print(f"   관련 질문 {len(rec['questions'])}개")
    print(f"4. 강좌 홈 질문: 최근 강의 {a.home}곳 × 2, 운영 문의 {a.admin}개")
    for vid in ids[-a.home:]:
        for c in topics[vid][:2]:
            rec["questions"].append(add_question(vid, 0.0, c["representative"], "answered", "home", day))
    for _ in range(a.admin):
        rec["questions"].append(add_question(f"course-{a.course}", 0.0, None, "answered", "home", day))
    print(f"5. Q&A에 남긴 질문: {target}")
    with corpus.connect() as con:
        off = con.execute("SELECT id, t, text FROM questions WHERE video_id=? AND synthetic=1 AND outcome='insufficient' AND text IS NOT NULL AND forwarded=0 ORDER BY id LIMIT ?",
                          (target, a.forwards)).fetchall()
        for qid, t, text in off:
            cur = con.execute("INSERT INTO forwards(video_id, t, text, day, synthetic) VALUES (?,?,?,?,1)", (target, t, text, day))
            rec["forwards"].append(cur.lastrowid)
            con.execute("UPDATE questions SET forwarded=1 WHERE id=?", (qid,))
            rec["forwarded"].append(qid)
    print(f"   {len(rec['forwards'])}개")
    all_ = load_record()
    all_[a.course] = rec
    RECORD.write_text(json.dumps(all_, ensure_ascii=False, indent=1), encoding="utf-8")
    print("6. 바뀐 강의의 주제 묶음을 다시 만든다")
    for vid in {target, nxt, *ids[-a.home:]}:
        insights.insights(vid)
    print(f"끝. 되돌리기: python -X utf8 -m tools.seed_loop_demo {a.course} --reset")


if __name__ == "__main__":
    main()
