"""「지난 강의 돌아보기」 (순환 첫 단계, ADR-0042): 다음 강의 영상을 열면 바로 앞 강의에서 학생들이 많이 물어본 주제 2~3개를 보여 준다.
- 재료는 교수자 화면이 이미 만들어 저장해 둔 질문 묶음뿐이다(`insights.cached`, 판이 바뀌었으면 그 영상의 가장 나중 것). 학생이 이 화면을 연다고 모델을 부르지 않는다. 저장된 것이 없으면 빈 목록이다.
- 여러 학생이 물어본 주제만(질문 RECAP_MIN_SIZE개 이상): 한 학생의 질문이 다른 학생에게 그대로 보이지 않게. 보이는 질문은 교수자 화면과 같은 정돈된 대표 질문이다(tidy).
- 교수자가 이 강의에 올린 보충 자료가 있으면 그것을 먼저 보인다(supplement.py, ADR-0043)."""
from . import corpus, insights, supplement

RECAP_MAX = 3
RECAP_MIN_SIZE = 3


def recap(video_id: str, db_path=None) -> dict:
    """{from, supplements: [{id, title, slide_id, pages}], items: [{label, q, n}]}. 교수자가 올린 보충 자료가 있으면 학생 화면은 그것을 먼저 보인다."""
    prev = corpus.previous_video(video_id, db_path)
    if prev is None:
        return {"from": None, "supplements": [], "items": []}
    sups = [{"id": s["id"], "title": s["title"], "slide_id": s["slide_id"], "pages": s["pages"]} for s in supplement.items(prev["video_id"], db_path, counts=False)]          # 학생 화면은 첫 쪽 그림만 쓴다: 항목·근거·「추가 설명」 표시는 보내지 않는다
    data = insights.cached(prev["video_id"], db_path, stale_ok=True)
    clusters = (data or {}).get("clusters") or []
    items = [{"label": c["label"], "q": c["representative"], "n": c["size"]}
             for c in sorted(clusters, key=lambda c: -c["size"]) if c["size"] >= RECAP_MIN_SIZE and c.get("label") and c.get("representative")][:RECAP_MAX]
    return {"from": prev, "supplements": sups, "items": items}
