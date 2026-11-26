"""「지난 강의 돌아보기」 (순환 첫 단계, ADR-0042): 다음 강의 영상을 열면 바로 앞 강의에서 학생들이 많이 물어본 주제 2~3개를 보여 준다.
- 재료는 교수자 화면이 이미 만들어 저장해 둔 질문 묶음뿐이다(`insights.cached`, 판이 바뀌었으면 그 영상의 가장 나중 것). 학생이 이 화면을 연다고 모델을 부르지 않는다. 저장된 것이 없으면 빈 목록이다.
- 여러 학생이 물어본 주제만(질문 RECAP_MIN_SIZE개 이상): 한 학생의 질문이 다른 학생에게 그대로 보이지 않게. 보이는 질문은 교수자 화면과 같은 정돈된 대표 질문이다(tidy).
- 교수자가 앞 강의에 올린 보충 자료가 있으면 「지난 강의 복습」 시트의 위에 보인다(supplement.py, ADR-0043). 보충 자료는 만든 강의에 속하므로 시트는 「3주차(1) 보충 자료」처럼 어느 강의 것인지 밝힌다(11/26).
- own: 지금 강의에 올린 보충 자료(질문창 FAQ 옆 아이콘). 질문창 안에는 지금 보는 강의 것만 둔다."""
import re

from . import corpus, insights, supplement

RECAP_MAX = 3
RECAP_MIN_SIZE = 3


def short_label(title: str | None, week) -> str:
    """「11주차(1)(출석 X, 복습용): 19장 …」 → 「11주차(1)」. 주차 꼴이 아니면 「N주차」, 그것도 없으면 빈 글."""
    m = re.match(r"\s*(\d+\s*주차(?:\s*\(\d+\))?)", title or "")
    if m:
        return re.sub(r"\s+", "", m.group(1))
    return f"{week}주차" if week is not None else ""


def _sups(video_id: str, db_path=None) -> list[dict]:
    return [{"id": s["id"], "title": s["title"], "slide_id": s["slide_id"], "pages": s["pages"]} for s in supplement.items(video_id, db_path, counts=False)]          # 학생 화면은 첫 쪽 그림만 쓴다: 항목·근거·「추가 설명」 표시는 보내지 않는다


def recap(video_id: str, db_path=None) -> dict:
    """{from: {video_id, week, title, label}, supplements: [{id, title, slide_id, pages}] (앞 강의 것), items: [{label, q, n}], own: [...] (이 강의 것)}."""
    own = _sups(video_id, db_path)
    prev = corpus.previous_video(video_id, db_path)
    if prev is None:
        return {"from": None, "supplements": [], "items": [], "own": own}
    prev = {**prev, "label": short_label(prev.get("title"), prev.get("week"))}
    sups = _sups(prev["video_id"], db_path)
    data = insights.cached(prev["video_id"], db_path, stale_ok=True)
    clusters = (data or {}).get("clusters") or []
    items = [{"label": c["label"], "q": c["representative"], "n": c["size"]}
             for c in sorted(clusters, key=lambda c: -c["size"]) if c["size"] >= RECAP_MIN_SIZE and c.get("label") and c.get("representative")][:RECAP_MAX]
    return {"from": prev, "supplements": sups, "items": items, "own": own}
