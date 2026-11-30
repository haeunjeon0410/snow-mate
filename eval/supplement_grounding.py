"""보충 자료 초안이 강의에서 온 내용만 담는지 센다 (ADR-0053).
한 강좌에서 보충 자료가 올라가 있는 강의마다, 올릴 때 고른 주제 그대로 초안을 다시 만들어 본다(올리지 않는다, DB의 보충 자료는 그대로).
세는 것: 항목 수, 근거(강의 시점·쪽)가 달린 항목, 근거 없이 쓴 항목(강의 밖 일반 설명), 「강의에서 다루지 않은 질문」으로 돌려준 질문, 판정 모델이 건 항목, 근거 밖 숫자·낱말로 빠진 것.
가상 질문의 묶음을 쓰므로(시연 데이터) 실제 학생 질문에서의 비율은 아니다. 초안 하나에 모델 두 번(초안, 판정): 약 2크레딧.
사용: python -X utf8 -m eval.supplement_grounding <강좌번호> [--limit N] [--json 결과.json]"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")
import argparse
import json

from server import corpus, insights, supplement


def targets(course: str) -> list[dict]:
    with corpus.connect() as con:
        rows = con.execute("SELECT s.video_id, s.label, s.body, v.week, v.title FROM supplements s JOIN videos v ON v.id = s.video_id WHERE v.course = ? ORDER BY v.week, v.title", (course,)).fetchall()
    out = []
    for vid, label, body, week, title in rows:
        b = json.loads(body or "{}")
        out.append({"video_id": vid, "labels": label.split(" · "), "hints": b.get("topics") or None, "week": week, "title": title,
                    "stored": {"points": len(b.get("points") or []), "outside": sum(1 for p in b.get("points") or [] if p.get("extra") or not p.get("sources"))}})
    return out


def measure(t: dict) -> dict:
    now = False
    try:
        d = supplement.draft(t["video_id"], t["labels"], hints=t["hints"])
    except LookupError:                                         # 올릴 때의 주제가 지금 묶음에 없다(질문이 늘어 다시 묶임): 지금 많이 나온 주제 둘로 잰다
        data = insights.cached(t["video_id"], None, stale_ok=True) or {}
        top = [c["label"] for c in sorted(data.get("clusters") or [], key=lambda c: -c.get("size", 0))[:2]]
        if not top:
            raise
        d, now = supplement.draft(t["video_id"], top), True
    pts = d["points"]
    kinds = {k: sum(1 for p in pts if any((":" in s) == (k == "speech") for s in p.get("sources") or [])) for k in ("speech", "slide")}
    return {"video_id": t["video_id"], "week": t["week"], "topics": len(d["labels"]), "points": len(pts), "topics_now": now, "from_speech": kinds["speech"], "from_slide": kinds["slide"],
            "grounded": sum(1 for p in pts if p.get("sources")), "outside": sum(1 for p in pts if p.get("extra") or not p.get("sources")),
            "uncovered": len(d.get("uncovered") or []), "asked": d.get("asked"),
            "flag_unsupported": sum(1 for p in pts if p.get("flag") == "unsupported"), "flag_partly": sum(1 for p in pts if p.get("flag") == "partly"),
            "checked": d["checked"], "table_rows": len((d.get("table") or {}).get("rows") or []), "dropped": len(d.get("dropped") or []),
            "texts": [{"text": p["text"], "sources": p.get("sources") or [], "flag": p.get("flag"), "q": p.get("q") or []} for p in pts if not p.get("head")], "uncovered_q": d.get("uncovered") or []}          # q: 이 항목이 답한 질문 (supplement_overlap이 「질문에 답하지 않은 항목」을 센다)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--json")
    a = ap.parse_args()
    corpus.FORCE_DEMO = True                                   # 시연 데이터의 묶음으로 잰다 (시연 모드가 꺼져 있어도)
    ts = targets(a.course)
    ts = ts[:a.limit] if a.limit else ts
    rows = []
    for t in ts:
        try:
            r = measure(t)
        except Exception as e:                                  # 주제를 못 찾았거나 모델이 초안을 못 냄: 세지 않고 적는다
            print(f"  {t['week']}주 {t['video_id']}: 초안 실패 ({type(e).__name__}: {str(e)[:80]})")
            continue
        rows.append(r)
        print(f"  {r['week']}주 {r['video_id']}{' (지금 주제로)' if r['topics_now'] else ''}: 주제 {r['topics']} · 항목 {r['points']} (근거 있음 {r['grounded']}: 교수님 설명 {r['from_speech']}·강의안 {r['from_slide']}, 근거 없음 {r['outside']}) · 다루지 않은 질문 {r['uncovered']}/{r['asked']}"
              f" · 판정 근거에 없음 {r['flag_unsupported']}·일부만 {r['flag_partly']}{'' if r['checked'] else ' (판정 없음)'} · 표 행 {r['table_rows']} · 빠진 낱말 {r['dropped']}")
    tot = {k: sum(r[k] for r in rows) for k in ("points", "grounded", "outside", "uncovered", "flag_unsupported", "flag_partly", "table_rows", "dropped")}
    stored = {k: sum(t["stored"][k] for t in ts) for k in ("points", "outside")}
    print(f"초안 {len(rows)}개(강의 {len(ts)}개): {json.dumps(tot, ensure_ascii=False)}")
    print(f"올라가 있는 보충 자료 {len(ts)}개: 항목 {stored['points']}, 근거 없는 항목 {stored['outside']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"course": a.course, "total": tot, "stored": stored, "rows": rows}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
