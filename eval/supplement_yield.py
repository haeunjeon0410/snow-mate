"""보충 자료 초안이 만들어지는가 (12/01): 「교수님이 강의에서 한 설명만 싣는다」(ADR-0053)가 너무 엄격해서 초안이 안 나오는 주제가 있는지 센다.
한 강좌에서 질문 묶음이 저장된 강의마다, 교수자에게 제안될 수 있는 주제(질문 MIN_SIZE개 이상) 하나씩으로 초안을 만들어 본다(올리지 않는다).
세는 것: 초안이 만들어진 주제 / 못 만든 주제(강의에 없어서 「강의 내용을 찾지 못했어요」, 모델의 답을 못 읽는 등 「초안을 만들지 못했어요」, 게이트웨이 오류를 나눠), 만들어진 초안의 항목 수,
근거를 달지 못해 버린 항목, 근거 밖 낱말로 빠진 문장, 「강의에서 다루지 않은 질문」, 판정 모델이 건 항목, 대본이 있는 강의와 강의안만 있는 강의.
가상 질문의 묶음을 쓴다(시연 데이터). 초안 하나에 모델 두 번(초안, 판정)과 그래프를 따로 찾을 때 한 번 더: 약 0.5~1크레딧.
사용: python -X utf8 -m eval.supplement_yield <강좌번호> [--limit 강의수] [--json 결과.json]"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")
import argparse
import json

from server import corpus, insights, supplement

MIN_SIZE = 3          # 교수자 화면이 주제로 보이는 크기 (recap.RECAP_MIN_SIZE와 같다)


def lectures(course: str) -> list[dict]:
    with corpus.connect() as con:
        rows = con.execute("SELECT id, week, title FROM videos WHERE course = ? ORDER BY week, title", (course,)).fetchall()
    out = []
    for vid, week, title in rows:
        clusters = (insights.cached(vid, None, stale_ok=True) or {}).get("clusters") or []
        topics = [c for c in clusters if c.get("size", 0) >= MIN_SIZE and c.get("label") and not c.get("other")]
        loaded = corpus.load_video(vid)
        if topics and loaded:
            out.append({"video_id": vid, "week": week, "title": title, "topics": topics, "transcript": any(c["kind"] == "speech" for c in loaded[0])})
    return out


def one(video_id: str, c: dict) -> dict:
    try:
        d = supplement.draft(video_id, [c["label"]], hints=[supplement.topic_hint(c)])
    except (LookupError, ValueError) as e:
        return {"label": c["label"], "size": c["size"], "ok": False, "why": str(e)[:60], "not_in_lecture": "찾지 못했어요" in str(e)}          # 강의에 없어서(엄격함) / 그 밖(모델의 답을 못 읽음 등)
    except Exception as e:          # 게이트웨이 오류 등: 「엄격해서 못 만든 것」과 따로 센다
        return {"label": c["label"], "size": c["size"], "ok": False, "why": f"오류: {type(e).__name__}: {str(e)[:50]}", "error": True}
    pts = [p for p in d["points"] if not p.get("head")]
    return {"label": c["label"], "size": c["size"], "ok": True, "points": len(pts), "ungrounded": d.get("ungrounded", 0), "dropped": len(d.get("dropped") or []),
            "uncovered": len(d.get("uncovered") or []), "asked": d.get("asked"), "flagged": sum(1 for p in pts if p.get("flag")), "table": bool(d.get("table")), "chart": bool(d.get("chart")),
            "with_question": sum(1 for p in pts if p.get("q"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--weeks", help="이 주차의 강의만 (예: 5,7,11)")
    ap.add_argument("--json")
    a = ap.parse_args()
    weeks = {int(w) for w in a.weeks.split(",")} if a.weeks else None
    rows = []
    for lec in [x for x in lectures(a.course) if weeks is None or x["week"] in weeks][:a.limit]:
        got = [one(lec["video_id"], c) for c in lec["topics"]]
        rows.append({**{k: lec[k] for k in ("video_id", "week", "title", "transcript")}, "drafts": got})
        ok = [g for g in got if g["ok"]]
        print(f"  {lec['week']}주 {lec['video_id']} {'(대본 있음)' if lec['transcript'] else '(강의안만)'}: 주제 {len(got)}개 중 초안 {len(ok)}개 · 항목 {[g['points'] for g in ok]}", flush=True)
        for g in got:
            if not g["ok"]:
                print(f"      못 만듦 [{g['label']} · 질문 {g['size']}건] {g['why']}", flush=True)
    flat = [(r, g) for r in rows for g in r["drafts"]]
    ok = [g for _, g in flat if g["ok"]]
    strict = [g for _, g in flat if not g["ok"] and g.get("not_in_lecture")]
    broken = [g for _, g in flat if not g["ok"] and not g.get("error") and not g.get("not_in_lecture")]
    errors = [g for _, g in flat if g.get("error")]
    few = [g for g in ok if g["points"] <= 1]
    print(f"\n주제 {len(flat)}개: 초안 만들어짐 {len(ok)} · 강의 내용을 못 찾아 못 만듦 {len(strict)} · 만들다 실패 {len(broken)} · 오류 {len(errors)}")
    if ok:
        print(f"만들어진 초안: 항목 평균 {sum(g['points'] for g in ok) / len(ok):.1f}개 (1개 이하 {len(few)}) · 근거 없어 버린 항목 {sum(g['ungrounded'] for g in ok)} · 빠진 문장 {sum(g['dropped'] for g in ok)}"
              f" · 다루지 않은 질문 {sum(g['uncovered'] for g in ok)}/{sum(g['asked'] or 0 for g in ok)} · 판정에 걸린 항목 {sum(g['flagged'] for g in ok)} · 답한 질문이 적힌 항목 {sum(g['with_question'] for g in ok)}/{sum(g['points'] for g in ok)}")
    for name, pick in (("대본 있는 강의", True), ("강의안만 있는 강의", False)):
        sub = [g for r, g in flat if r["transcript"] is pick]
        print(f"  {name}: 주제 {len(sub)}개 중 초안 {sum(1 for g in sub if g['ok'])}개")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"course": a.course, "rows": rows}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
