"""강좌의 강의마다 교수자 화면의 주제 묶음을 지금 판(insights.PROMPT_VERSION, INSIGHT_MODEL)으로 만들어 저장해 둔다.
묶음 지시나 모델을 바꾸면 저장된 묶음이 모두 옛 판이 되어, 교수자가 처음 열 때마다 다시 계산하고(약 3초) 돌아보기·학기말 리포트는 옛 묶음을 쓴다. 바꾼 뒤 한 번 돌린다.
가상 질문까지 보고 묶는다(시연 모드가 켜진 화면의 판). 옛 판은 지우지 않는다.
그 전에, 올린 보충 자료에 다룬 주제의 질문이 적혀 있지 않으면 저장된 묶음에서 찾아 적어 둔다(이름이 바뀌어도 「고치기」에서 같은 주제로 이어지게).

사용: python -X utf8 -m tools.warm_topics <강좌번호>...
비용: 강의 하나에 모델 한두 번(묶음 이름, 새 질문 문장 정돈), gpt-6-luna로 약 0.1크레딧."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")      # 묶음은 서비스 DB에 저장한다 (개발 디스크 캐시는 쓰지 않는다)
import json
import sys
import time

from server import corpus, insights, supplement


def keep_supplement_topics(course: str) -> None:
    """올린 보충 자료에 다룬 주제의 질문이 적혀 있지 않으면(예전에 올렸거나 시연 도구가 올린 것) 지금까지 저장된 묶음에서 그 이름의 주제를 찾아 질문을 적어 둔다.
    묶음 이름이 바뀌어도 「고치기」로 다시 열 때 같은 질문이 든 주제로 이어진다(supplement.labels_now). 이름만으로 맞추면 새 이름과 어긋났다(F130)."""
    with corpus.connect() as con:
        rows = con.execute("SELECT s.id, s.video_id, s.label, s.body FROM supplements s JOIN videos v ON v.id = s.video_id WHERE v.course=?", (course,)).fetchall()
        for sid, vid, label, body in rows:
            data = json.loads(body or "{}")
            if data.get("topics"):
                continue
            stored = [json.loads(r[0]) for r in con.execute(r"SELECT value FROM ai_cache WHERE key LIKE ? ESCAPE '\' ORDER BY rowid DESC", (f"insights:%:{vid}:q%",))]
            hints = []
            for name in label.split(" · "):
                c = next((c for d in stored for c in d.get("clusters") or [] if c.get("label") == name), None)
                hints.append(supplement.topic_hint(c) if c else {})
            if any(hints):
                data["topics"] = hints
                con.execute("UPDATE supplements SET body=? WHERE id=?", (json.dumps(data, ensure_ascii=False), sid))
            print(f"  보충 자료 {sid} ({label}): 주제 {sum(bool(h) for h in hints)}/{len(hints)}개의 질문을 적어 둠")


def main(courses):
    corpus.FORCE_DEMO = True
    for course in courses:
        keep_supplement_topics(course)
        with corpus.connect() as con:
            vids = [r for r in con.execute("SELECT v.id, v.week, v.title FROM videos v WHERE v.course=? AND EXISTS (SELECT 1 FROM questions q WHERE q.video_id=v.id AND q.text IS NOT NULL) "
                                           "ORDER BY v.week, v.title, v.id", (course,))]
        print(f"[{course}] 강의 {len(vids)}개")
        for vid, week, title in vids:
            t = time.perf_counter()
            data = insights.insights(vid)
            top = ", ".join(f"{c['label']} {c['size']}" for c in (data.get("clusters") or [])[:4])
            saved = "저장 안 됨(일부 실패)" if data.get("_merge_partial") or insights.cached(vid) is None else "저장"
            print(f"  {week}주차 {title[:18]:18s} 주제 {len(data.get('clusters') or [])}개 ({saved}, {time.perf_counter() - t:.1f}초): {top}")


if __name__ == "__main__":
    main(sys.argv[1:])
