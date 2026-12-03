"""학생 질문 → 교수자 리포트 → 보충 자료 → 다음 강의 복습, 이 고리 한 바퀴를 실제 DB에서 따라가며 단계마다 무엇이 넘어갔는지 센다 (2차 평가 A-3·C-3·D-1, ADR-0064 M7).
「강의에 챗봇을 붙였다」가 아니라 질문이 교수자에게 돌아가고 다시 학생에게 오는 서비스라는 것을, 지어낸 그림이 아니라 저장된 데이터로 보인다.
단계: ① 강의 A에서 학생이 한 질문(대화 줄기, 추가 설명 요청) ② 교수자 화면의 주제(질문 수) ③ 교수자가 고른 주제로 올린 보충 자료(항목, 강의 근거가 달린 항목, 항목이 답한 질문)
      ④ 보충 자료에 대한 학생 반응(연 학생, 북마크, 그 자료를 인용한 답) ⑤ 다음 강의 B를 열 때의 「지난 강의 복습」(많이 나온 질문, 그 아래 이어진 보충 항목).
읽기만 한다(실제 DB를 읽기 전용으로 연 사본). 모델 호출 없음, 0크레딧.
한계: 시연 강좌의 질문과 반응 대부분은 가상 데이터다(교수자 화면과 같은 「가상 데이터」 표시를 결과에도 적는다). 고리가 돈다는 것을 보이지, 실제 교실에서의 효과를 재지 않는다.
사용: python -X utf8 -m eval.report_loop [--lecture 6af3309a33897]   → eval/out/report_loop_<시각>.json"""
import os

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ["SNOWMATE_NO_WARM"] = "1"

import argparse
import json
import sqlite3
import tempfile
import time
from pathlib import Path

from server import config

OUT = Path(__file__).resolve().parent / "out"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lecture", default="6af3309a33897", help="고리의 시작 강의 A (보충 자료를 올린 강의)")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "copy.db"
        with sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True) as s, sqlite3.connect(db) as t:
            s.backup(t)
        from server import corpus, insights, recap, supplement
        corpus.FORCE_DEMO = True                              # 교수자 화면과 같게 시연 가상 데이터를 포함한다
        A = a.lecture
        rows = corpus.load_questions(A, db)
        synthetic = sum(1 for r in rows if r["synthetic"])
        data = insights.cached(A, db, stale_ok=True) or insights.light(A, db)
        clusters = sorted(data.get("clusters") or [], key=lambda c: -c.get("size", 0))
        sups = supplement.items(A, db)
        course = corpus.course_of(A)
        nxt = next((v["video_id"] for v in corpus.list_videos(course, db) if (corpus.previous_video(v["video_id"], db) or {}).get("video_id") == A), None)
        rc = recap.recap(nxt, db) if nxt else {}
        title = next((v["title"] for v in corpus.list_videos(course, db) if v["video_id"] == A), A)
        title_b = next((v["title"] for v in corpus.list_videos(course, db) if v["video_id"] == nxt), nxt)

    sup = sups[0] if sups else None
    pts = [p for p in (sup or {}).get("points", []) if not p.get("head")]
    out = {
        "when": time.strftime("%Y-%m-%d %H:%M"), "lecture": A, "title": title, "next": nxt, "next_title": title_b,
        "questions": {"n": len(rows), "synthetic": synthetic},
        "topics": [{"label": c.get("label"), "n": c.get("size")} for c in clusters[:6]], "topics_total": len(clusters),
        "supplement": None if not sup else {
            "title": sup["title"], "topics": sup.get("topics") or [sup.get("label")], "points": len(pts),
            "grounded": sum(1 for p in pts if p.get("sources")), "answered_questions": sum(len(p.get("q") or []) for p in pts),
            "views": sup.get("views"), "saves": sup.get("saves"), "related": sup.get("related"),
            "example": next(({"text": p["text"][:160], "sources": p.get("sources"), "q": (p.get("q") or [None])[0]} for p in pts if p.get("q")), None)},
        "recap": {"items": [{"label": i["label"], "n": i["n"], "q": i["q"], "linked": len((i.get("sup") or {}).get("points") or [])} for i in rc.get("items") or []],
                  "supplements": len(rc.get("supplements") or [])},
    }
    OUT.mkdir(exist_ok=True)
    path = OUT / f"report_loop_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    s = out["supplement"] or {}
    print(f"① {title}: 질문 {len(rows)}건 (가상 {synthetic})")
    print(f"② 주제 {len(clusters)}개: " + ", ".join(f"{t['label']}({t['n']})" for t in out["topics"]))
    print(f"③ 보충 자료: {s.get('title')} · 항목 {s.get('points')} · 근거 달림 {s.get('grounded')} · 답한 질문 {s.get('answered_questions')}")
    print(f"④ 반응: 연 학생 {s.get('views')} · 북마크 {s.get('saves')} · 인용한 답 {s.get('related')}")
    print(f"⑤ 다음 강의 {title_b}의 복습: " + ", ".join(f"{i['label']}({i['n']}, 보충 {i['linked']})" for i in out['recap']['items']))
    print(f"→ {path}")


if __name__ == "__main__":
    main()
