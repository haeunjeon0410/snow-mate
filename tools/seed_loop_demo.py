"""시연용: 한 강좌가 한 학기 동안 실제로 쓰인 것처럼 교수자 순환(학생 질문 → 교수자 화면 → 보충 자료 → 다음 강의의 학생 → 지표가 교수자에게)을 채운다.
실제 학생 데이터가 아니다(공고 8항). 넣는 질문·열람·북마크·전달·보충 자료·확인 필요는 모두 synthetic=1이라 툴바의 시연 모드를 끄면 빠진다.
보충 자료와 확인 필요는 실제 기능으로 만든다: 보충 자료는 초안 모델·판정·원본 스타일 PDF·근거 임베딩, 확인 필요는 실제 답변 모델의 답을 실제 판정 모델 둘이
판정해 걸린 것만 남긴다. 학생 쪽 반응(연 학생, 북마크, 관련 질문, 강좌 홈 질문, Q&A에 남긴 질문)만 가상이다. tools/seed_semester_demo.py로 학기 질문을 먼저 채운 강좌에 쓴다.

하는 일:
1. 질문이 있는 강의마다 교수자 화면의 주제 묶음을 지금 판으로 만들어 둔다(돌아보기·학기말 리포트가 저장된 묶음을 쓴다).
2. 보충 자료: 학기에 고르게 퍼진 강의 몇 곳(--sups, 그리고 질문이 있는 가장 나중 강의의 바로 앞 강의)에 많이 나온 주제 1~2개로 초안을 만들어 올린다.
3. 그다음 강의에서 학생들이 보충 자료를 열고 북마크하고(강의마다 수가 다르다), 그 주제를 다시 묻는 질문 몇 개가 보충 자료를 근거로 답한 것으로 남는다.
4. 강좌 홈 질문: 최근 강의 몇 곳에 수업 내용 질문을 「강좌 홈에서 온 질문」으로, 운영 문의(시험·과제 일정) 개수를 강좌 자리에 넣는다.
5. 「Q&A에 남긴 질문」: 강의마다 강의 밖 가상 질문 0~3개를 전달한 것으로 넣는다.
6. 「확인 필요」: 최근 강의 몇 곳의 가상 질문에 실제로 답하고(질문 기록에는 넣지 않음) 판정 모델 둘이 판정해, 걸린 답만 교수자 확인으로 남긴다.
7. 「설명을 더 원함」(A-2): 가상 질문마다 같은 확률로 꼬리 질문 단추(더 쉽게·더 자세히·예시로) 신호를 넣는다. 보충 자료 전후에 확률을 바꾸지 않는다(효과를 지어내지 않는다).
8. 자료 보며 물은 질문(C)과 이어 질문(A-2): 강의마다 답변 모델 한 번으로 강의자료 몇 쪽을 보며 물은 질문(그 쪽 글을 근거로)과 많이 나온 주제의 이어 질문을 쓰게 해
   넣고, 보충 자료 관련 질문의 절반은 「보충 자료를 보며 물은 질문」으로 바꾼다. 모두 가상(synthetic)이고 --reset이 지운다.
넣은 것의 번호는 data/demo_loop.json에 적고, --reset이 그것만 지운다(보충 자료와 그 파일도). 같은 강좌에 두 번 넣으면 먼저 넣은 것을 지우고 다시 넣는다.

사용: python -X utf8 -m tools.seed_loop_demo <강좌번호> [--sups 5] [--home 3] [--admin 9] [--reviews 6]
      python -X utf8 -m tools.seed_loop_demo <강좌번호> --signals-only     (이미 넣은 시연 데이터에 「설명을 더 원함」 신호만 더한다)
      python -X utf8 -m tools.seed_loop_demo <강좌번호> --extras-only      (자료 보며 물은 질문·이어 질문만 더한다)
      python -X utf8 -m tools.seed_loop_demo <강좌번호> --reviews-only [--reviews 6]   (「확인 필요」만 다시 찾는다. 판정에는 근거 원문과 맞춘 인용 번호를 준다)
      python -X utf8 -m tools.seed_loop_demo <강좌번호> --topup [--reviews 3]   (지우지 않고 빈 곳만 채운다: 아무도 안 연 보충 자료의 열람·북마크,
                                                                              최근 강의의 「Q&A에 남긴 질문」, 남은 판정이 없는 최근 강의의 「확인 필요」)
      python -X utf8 -m tools.seed_loop_demo <강좌번호> --reset
비용: 강의 수 × 약 0.2~0.5크레딧(묶음) + 보충 자료 하나에 약 2크레딧 + 판정한 답 하나에 약 1크레딧."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")      # 묶음·초안은 서비스 DB에 저장한다 (개발 디스크 캐시는 쓰지 않는다)
import argparse
import json
import random
import time
import uuid

from server import ask as ask_mod, config, corpus, gateway, insights, review, supplement
from tools.review_report import full_text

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


def save_record(course: str, rec: dict) -> None:
    all_ = load_record()
    all_[course] = rec
    RECORD.write_text(json.dumps(all_, ensure_ascii=False, indent=1), encoding="utf-8")


def reset(course: str) -> None:
    rec = load_record().get(course)
    if not rec:
        print("지울 것이 없습니다")
        return
    sups = rec.get("supplements") or ([rec["supplement"]] if rec.get("supplement") else [])
    for sid in sups:
        supplement.remove(sid)
    with corpus.connect() as con:
        qs = rec.get("questions", [])
        con.executemany("DELETE FROM supplement_questions WHERE question_id=?", [(q,) for q in qs])
        con.executemany("DELETE FROM questions WHERE id=? AND synthetic=1", [(q,) for q in qs])
        con.executemany("DELETE FROM forwards WHERE id=?", [(f,) for f in rec.get("forwards", [])])
        con.executemany("UPDATE questions SET forwarded=0 WHERE id=?", [(q,) for q in rec.get("forwarded", [])])
        con.executemany("DELETE FROM reviews WHERE id=? AND synthetic=1", [(r,) for r in rec.get("reviews", [])])
        con.executemany("UPDATE questions SET signals=NULL WHERE id=? AND synthetic=1", [(q,) for q in rec.get("signals", []) + rec.get("follow_parents", [])])
        con.executemany("DELETE FROM followups WHERE rowid=?", [(f,) for f in rec.get("followups", [])])
        for sid, viewers in rec.get("views", []):                          # --topup이 채운 열람·북마크 (보충 자료 자체는 교수자가 올린 것이라 두고 반응만 지운다)
            con.executemany("DELETE FROM supplement_views WHERE sid=? AND viewer=? AND synthetic=1", [(sid, v) for v in viewers])
            con.executemany("DELETE FROM supplement_saves WHERE sid=? AND viewer=? AND synthetic=1", [(sid, v) for v in viewers])
    all_ = load_record()
    all_.pop(course, None)
    RECORD.write_text(json.dumps(all_, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"지웠습니다: 보충 자료 {sups}, 질문 {len(rec.get('questions', []))}개, 전달 {len(rec.get('forwards', []))}개, 확인 필요 {len(rec.get('reviews', []))}개")


def add_question(video_id: str, t: float, text, outcome: str, origin: str, day: str) -> int:
    qid = corpus.log_question(video_id, t, text, outcome, 0.7, day, origin=origin)
    with corpus.connect() as con:
        con.execute("UPDATE questions SET synthetic=1 WHERE id=?", (qid,))
    return qid


def make_supplement(target: str, nxt: str, topics: dict, rng, day: str, rec: dict) -> None:
    """target 강의에 보충 자료를 실제 기능으로 올리고, 다음 강의(nxt)에 가상 학생 반응(열람·북마크·관련 질문)을 넣는다."""
    picks = [c["label"] for c in topics[target] if c["size"] >= SUGGEST_MIN][:2] or [topics[target][0]["label"]]
    d = supplement.draft(target, picks)
    points = [{"text": p["text"], "sources": p.get("sources") or [], "keys": p.get("keys") or [], **({"head": True} if p.get("head") else {})} for p in d["points"]]          # 소제목 줄(head)을 잃으면 글머리로 그려졌다 (11/28)
    table = {k: v for k, v in d["table"].items() if k != "flags"} if d.get("table") else None
    sid = supplement.save(target, d["labels"], d["title"], points, heading=d.get("heading") or "", table=table, chart=d.get("chart"),
                          embedder=lambda texts: gateway.embed_many(texts), topics=d.get("topics"))          # 다룬 주제의 질문도 저장한다: 묶음 이름이 바뀌어도 「고치기」에서 이어진다
    rec["supplements"].append(sid)
    views = rng.randint(17, 31)
    saves = max(2, round(views * rng.uniform(0.28, 0.45)))
    with corpus.connect() as con:
        con.execute("UPDATE supplements SET synthetic=1 WHERE id=?", (sid,))
        for i in range(views):                                          # 가상 열람·북마크: synthetic=1이라 시연 모드를 끄면 빠진다
            viewer = uuid.uuid4().hex[:16]
            con.execute("INSERT INTO supplement_views(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, viewer, day))
            if i < saves:
                con.execute("INSERT INTO supplement_saves(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, viewer, day))
        times = [r[0] for r in con.execute("SELECT t FROM questions WHERE video_id=? AND origin != 'home'", (nxt,)).fetchall()] or [60.0]
    again = [e for c in topics[target] if c["label"] in picks for e in [c["representative"], *c.get("examples", [])]]
    n_rel = 0
    for text in list(dict.fromkeys(again))[:rng.randint(2, 4)]:         # 보충 자료를 보고도 같은 주제를 다시 묻는 질문: 그 자료를 근거로 답한 것으로
        qid = add_question(nxt, rng.choice(times), text, "answered", "video", day)
        with corpus.connect() as con:
            con.execute("INSERT INTO supplement_questions(question_id, sid, score) VALUES (?,?,?)", (qid, sid, round(rng.uniform(0.62, 0.8), 2)))
        rec["questions"].append(qid)
        n_rel += 1
    print(f"   {target} → {nxt}: 「{d['title']}」 항목 {len(points)}개, 연 학생 {views}, 북마크 {saves}, 관련 질문 {n_rel}")


def make_reviews(vid: str, want: int, rng, rec: dict) -> None:
    """이 강의의 가상 질문에 실제로 답하고(질문 기록에는 넣지 않는다) 판정 모델 둘이 판정한다. 걸린 답(needs_check)만 남긴다."""
    with corpus.connect() as con:
        rows = con.execute("SELECT t, text FROM questions WHERE video_id=? AND synthetic=1 AND outcome='answered' AND origin='video' AND text IS NOT NULL", (vid,)).fetchall()
    rng.shuffle(rows)
    kept = tried = 0
    for t, text in rows[:want * 4]:
        if kept >= want:
            break
        out = ask_mod.ask(vid, t, text, regen=True)
        if out.get("insufficient") or out.get("outside") or not out.get("sources"):
            continue
        tried += 1
        with corpus.connect() as con:                                      # 답 결과의 근거 글은 화면용 160자 발췌다: 판정에는 서비스와 같이 원문을 준다 (발췌로 판정시켜 맞는 답이 걸렸다, F127)
            sources = [{"label": review.source_label(src), "text": full_text(con, src.get("video_id") or vid, src.get("text") or "")} for src in out["sources"]]
        status = review.run(vid, t, text, review.renumber(out["answer"], [src["id"] for src in out["sources"]]), sources, "sample")
        with corpus.connect() as con:
            rid = con.execute("SELECT MAX(id) FROM reviews WHERE video_id=?", (vid,)).fetchone()[0]
            if status == "needs_check":
                con.execute("UPDATE reviews SET synthetic=1 WHERE id=?", (rid,))
                rec["reviews"].append(rid)
                kept += 1
            else:
                con.execute("DELETE FROM reviews WHERE id=?", (rid,))            # 판정을 통과한 답은 교수자 화면에 나오지 않는다: 남기지 않는다
    print(f"   {vid}: 답 {tried}개 판정, 확인 필요 {kept}개")


NEED_P, STUCK_P = 0.32, 0.22                         # 가상 질문 중 설명을 더 원한 몫, 그중 같은 단추를 두 번 넘게 누른 몫
KINDS = (("easier", 0.4), ("detail", 0.3), ("example", 0.3))


def add_signals(course: str, rng, rec: dict) -> None:
    """이 강좌 영상의 가상 질문(영상 위에서 물은 것)에 꼬리 질문 단추 신호를 넣는다 (같은 확률, 보충 자료 전후 구분 없음)."""
    import json as _json
    with corpus.connect() as con:
        ids = [r[0] for r in con.execute("SELECT q.id FROM questions q JOIN videos v ON v.id = q.video_id WHERE v.course=? AND q.synthetic=1 AND q.origin='video' "
                                          "AND q.text IS NOT NULL AND q.signals IS NULL", (course,))]
        n = 0
        for qid in ids:
            if rng.random() >= NEED_P:
                continue
            kind = rng.choices([k for k, _ in KINDS], [w for _, w in KINDS])[0]
            con.execute("UPDATE questions SET signals=? WHERE id=?", (_json.dumps({kind: rng.randint(2, 3) if rng.random() < STUCK_P else 1}), qid))
            rec["signals"].append(qid)
            n += 1
    print(f"   가상 질문 {len(ids)}개 중 {n}개")


EXTRA_PROMPT = ("대학 「{course}」 강의를 듣는 학생들이 AI 조교에게 질문한다.\n"
                "follow: [주제]마다, 그 주제의 질문에 답을 받은 학생이 이어서 입력할 법한 말 1개 (이해한 것을 확인하거나 더 묻는다).\n"
                "실제 학생처럼 자연스럽고 다양하게, 각 한 줄. JSON 객체로만 답해: {{\"follow\": [{{\"n\": 주제 번호, \"q\": \"...\"}}]}}\n\n")
FOLLOW_TOPICS = 3


def add_extras(course: str, rng, rec: dict, day: str) -> list[str]:
    """이어 질문(followups)을 가상으로 넣는다. 바뀐 영상 목록을 돌려준다. (크게 보기에서 물은 질문은 11/27에 그 기능을 빼면서 넣지 않는다)"""
    import json as _json
    import re as _re
    with corpus.connect() as con:
        title = (con.execute("SELECT course_title FROM videos WHERE course=? AND course_title IS NOT NULL LIMIT 1", (course,)).fetchone() or [""])[0]
    touched = []
    for lec in lectures(course):
        vid = lec["video_id"]
        topics = sorted((insights.cached(vid, stale_ok=True) or {}).get("clusters") or [], key=lambda c: -c["size"])[:FOLLOW_TOPICS]
        if not topics:
            continue
        body = "".join(f"[주제] #{n + 1} {c['label']} (예: {c['representative']})\n" for n, c in enumerate(topics))
        raw = gateway.chat([{"role": "user", "content": EXTRA_PROMPT.format(course=title) + body}], max_tokens=900)
        m = _re.search(r"\{.*\}", raw or "", _re.S)
        try:
            got = _json.loads(m.group(0)) if m else {}
        except ValueError:
            got = {}
        n_fol = 0
        for item in got.get("follow") or []:
            try:
                c = topics[int(item.get("n")) - 1]
            except (TypeError, ValueError, IndexError):
                continue
            ids = [i for i in c.get("ids") or []]
            with corpus.connect() as con:
                ids = [i for i in ids if con.execute("SELECT 1 FROM questions WHERE id=? AND synthetic=1", (i,)).fetchone()]
                if not ids or not str(item.get("q") or "").strip():
                    continue
                qid = rng.choice(ids)
                row = con.execute("SELECT signals FROM questions WHERE id=?", (qid,)).fetchone()
                sig = _json.loads(row[0] or "{}")
                sig["followup"] = int(sig.get("followup", 0)) + 1
                con.execute("UPDATE questions SET signals=? WHERE id=?", (_json.dumps(sig), qid))
                rec["followups"].append(con.execute("INSERT INTO followups(question_id, text, day) VALUES (?,?,?)", (qid, str(item["q"]).strip()[:300], day)).lastrowid)
                rec["follow_parents"].append(qid); n_fol += 1
        if n_fol:
            touched.append(vid)
        print(f"   {vid}: 이어 질문 {n_fol}")
    return sorted(set(touched))


def topup(course: str, rng, rec: dict, day: str, review_lectures: int) -> None:
    """이미 있는 시연 데이터를 지우지 않고 비어 보이는 곳만 채운다 (11/28 하은 님: 시연 모드인데 데이터가 비어 있었다).
    1. 보충 자료를 올렸는데 다음 강의 학생이 아무도 열지 않았다: 열람·북마크를 make_supplement와 같은 수준으로 (synthetic=1)
    2. 최근 강의에 「Q&A에 남긴 질문」이 2개보다 적다: 그 강의의 강의 밖 가상 질문으로 채운다
    3. 최근 강의에 교수자가 아직 정하지 않은 「확인 필요」가 없다: 실제 답변·판정으로 찾는다 (판정한 답 하나에 약 1크레딧)"""
    lecs = lectures(course)
    ids = [x["video_id"] for x in lecs]
    with corpus.connect() as con:
        sups = con.execute("SELECT s.id, s.video_id FROM supplements s JOIN videos v ON v.id = s.video_id WHERE v.course = ?", (course,)).fetchall()
        for sid, vid in sups:
            if vid not in ids or ids.index(vid) + 1 >= len(ids):
                continue                                                    # 다음 강의가 아직 없다: 열 학생이 없다
            if con.execute("SELECT COUNT(*) FROM supplement_views WHERE sid=?", (sid,)).fetchone()[0]:
                continue
            views = rng.randint(17, 31)
            saves = max(2, round(views * rng.uniform(0.28, 0.45)))
            viewers = []
            for i in range(views):
                viewer = uuid.uuid4().hex[:16]
                viewers.append(viewer)
                con.execute("INSERT INTO supplement_views(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, viewer, day))
                if i < saves:
                    con.execute("INSERT INTO supplement_saves(sid, viewer, day, synthetic) VALUES (?,?,?,1)", (sid, viewer, day))
            rec["views"].append([sid, viewers])
            print(f"   보충 자료 {sid} ({vid}): 연 학생 {views}, 북마크 {saves}")
        for vid in ids[-3:]:
            have = con.execute("SELECT COUNT(*) FROM forwards WHERE video_id=?", (vid,)).fetchone()[0]
            want = max(0, rng.choice([2, 3]) - have)
            off = con.execute("SELECT id, t, text FROM questions WHERE video_id=? AND synthetic=1 AND outcome='insufficient' AND text IS NOT NULL AND forwarded=0 ORDER BY id LIMIT ?",
                              (vid, want)).fetchall()
            for qid, t, text in off:
                cur = con.execute("INSERT INTO forwards(video_id, t, text, day, synthetic) VALUES (?,?,?,?,1)", (vid, t, text, day))
                rec["forwards"].append(cur.lastrowid)
                con.execute("UPDATE questions SET forwarded=1 WHERE id=?", (qid,))
                rec["forwarded"].append(qid)
            if off:
                print(f"   {vid}: Q&A에 남긴 질문 {have} → {have + len(off)}")
        pending = {r[0] for r in con.execute("SELECT DISTINCT video_id FROM reviews WHERE status='pending'").fetchall()}
    for vid in [v for v in (ids[-review_lectures:] if review_lectures > 0 else []) if v not in pending]:
        make_reviews(vid, 2, rng, rec)
        save_record(course, rec)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--sups", type=int, default=5, help="학기에 퍼뜨릴 보충 자료 수 (가장 나중 강의의 바로 앞 강의 하나는 늘 더한다)")
    ap.add_argument("--home", type=int, default=3, help="강좌 홈 수업 내용 질문을 넣을 최근 강의 수 (강의마다 2개)")
    ap.add_argument("--admin", type=int, default=9, help="운영 문의 개수")
    ap.add_argument("--reviews", type=int, default=6, help="확인 필요를 찾아볼 최근 강의 수 (강의마다 답 몇 개를 실제로 판정)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--signals-only", action="store_true")
    ap.add_argument("--extras-only", action="store_true")
    ap.add_argument("--reviews-only", action="store_true")
    ap.add_argument("--topup", action="store_true", help="지우지 않고 빈 곳만 채운다 (열람 없는 보충 자료, 최근 강의의 Q&A 전달, 남은 판정이 없는 강의의 확인 필요)")
    a = ap.parse_args()
    corpus.FORCE_DEMO = True                          # 가상 질문까지 모두 보고 묶는다 (시연 모드가 꺼져 있어도)
    if a.reset:
        reset(a.course)
        return
    if a.extras_only:                                  # 이미 넣은 한 학기 시연 데이터를 지우지 않고 자료 보며 물은 질문·이어 질문만 더한다 (강의마다 모델 한 번 + 바뀐 강의의 묶음)
        rec = load_record().get(a.course) or {}
        for k in ("questions", "followups", "follow_parents"):
            rec.setdefault(k, [])
        touched = add_extras(a.course, random.Random(a.seed), rec, time.strftime("%Y-%m-%d"))
        save_record(a.course, rec)
        for vid in touched:
            insights.insights(vid)
        print(f"묶음을 다시 만든 강의 {len(touched)}개")
        return
    if a.signals_only:                                 # 이미 넣은 한 학기 시연 데이터를 지우지 않고 신호만 더한다 (모델을 부르지 않는다)
        rec = load_record().get(a.course) or {}
        rec.setdefault("signals", [])
        add_signals(a.course, random.Random(a.seed), rec)
        save_record(a.course, rec)
        return
    if a.topup:
        rec = load_record().get(a.course) or {}
        for k in ("supplements", "questions", "forwards", "forwarded", "reviews", "signals", "followups", "follow_parents", "views"):
            rec.setdefault(k, [])
        topup(a.course, random.Random(a.seed + 11), rec, time.strftime("%Y-%m-%d"), a.reviews if a.reviews != 6 else 3)
        save_record(a.course, rec)
        return
    if a.reviews_only:                                 # 이미 넣은 한 학기 시연 데이터를 지우지 않고 「확인 필요」만 다시 찾는다 (판정한 답 하나에 약 1크레딧, 걸린 답만 남는다)
        rec = load_record().get(a.course) or {}
        rec.setdefault("reviews", [])
        rng = random.Random(a.seed)
        for lec in lectures(a.course)[-a.reviews:]:
            make_reviews(lec["video_id"], rng.choice([1, 1, 2]), rng, rec)
            save_record(a.course, rec)
        return
    if load_record().get(a.course):
        reset(a.course)
    rng = random.Random(a.seed)
    day = time.strftime("%Y-%m-%d")
    lecs = lectures(a.course)
    if len(lecs) < 3:
        raise SystemExit("질문이 있는 강의가 셋 이상 필요합니다 (tools.seed_semester_demo 먼저)")
    print(f"1. 주제 묶음: 강의 {len(lecs)}개")
    topics = {lec["video_id"]: list(insights.insights(lec["video_id"]).get("clusters") or []) for lec in lecs}
    ids = [x["video_id"] for x in lecs]
    last = len(ids) - 2
    spread = sorted({round(1 + k * (last - 1) / max(1, a.sups)) for k in range(a.sups)} | {last})          # 학기에 고르게, 마지막은 가장 나중 강의의 바로 앞
    targets = [ids[k] for k in spread if topics[ids[k]]]
    rec = {"supplements": [], "questions": [], "forwards": [], "forwarded": [], "reviews": [], "signals": [], "followups": [], "follow_parents": []}
    save_record(a.course, rec)
    print(f"2~3. 보충 자료 {len(targets)}개와 다음 강의의 학생 반응")
    for target in targets:
        make_supplement(target, ids[ids.index(target) + 1], topics, rng, day, rec)
        save_record(a.course, rec)
    print(f"4. 강좌 홈 질문: 최근 강의 {a.home}곳 × 2, 운영 문의 {a.admin}개")
    for vid in ids[-a.home:]:
        for c in topics[vid][:2]:
            rec["questions"].append(add_question(vid, 0.0, c["representative"], "answered", "home", day))
    for _ in range(a.admin):
        rec["questions"].append(add_question(f"course-{a.course}", 0.0, None, "answered", "home", day))
    print("5. Q&A에 남긴 질문: 강의마다 0~3개")
    with corpus.connect() as con:
        for vid in ids:
            n = rng.choice([0, 1, 1, 2, 2, 3])
            off = con.execute("SELECT id, t, text FROM questions WHERE video_id=? AND synthetic=1 AND outcome='insufficient' AND text IS NOT NULL AND forwarded=0 ORDER BY id LIMIT ?",
                              (vid, n)).fetchall()
            for qid, t, text in off:
                cur = con.execute("INSERT INTO forwards(video_id, t, text, day, synthetic) VALUES (?,?,?,?,1)", (vid, t, text, day))
                rec["forwards"].append(cur.lastrowid)
                con.execute("UPDATE questions SET forwarded=1 WHERE id=?", (qid,))
                rec["forwarded"].append(qid)
    print(f"   {len(rec['forwards'])}개")
    save_record(a.course, rec)
    print(f"6. 확인 필요: 최근 강의 {a.reviews}곳")
    for vid in ids[-a.reviews:]:
        make_reviews(vid, rng.choice([1, 1, 2]), rng, rec)
        save_record(a.course, rec)
    print("7. 설명을 더 원함 신호")
    add_signals(a.course, rng, rec)
    save_record(a.course, rec)
    print("8. 자료 보며 물은 질문과 이어 질문")
    touched = add_extras(a.course, rng, rec, day)
    save_record(a.course, rec)
    print("9. 바뀐 강의의 주제 묶음을 다시 만든다")
    for vid in {ids[ids.index(t) + 1] for t in targets} | set(ids[-a.home:]) | set(touched):
        insights.insights(vid)
    print(f"끝. 되돌리기: python -X utf8 -m tools.seed_loop_demo {a.course} --reset")


if __name__ == "__main__":
    main()
