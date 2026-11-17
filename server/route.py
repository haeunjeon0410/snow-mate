"""근거를 못 찾은 질문이 어디로 가야 하는지 가른다 (spec 11.2c). 교수님께 가는 질문을 의미 있는 것만 남기려는 장치다.
  elsewhere  같은 강좌의 다른 주차 자료에 나온다 → 그 주차를 안내한다 (Q&A 없음)
  extension  강좌 주제이지만 어느 자료에도 없다 → 확장 질문이므로 Q&A 글 초안을 준다
  unrelated  강좌와 관계없다(예: 장학금) → 안내만 한다 (Q&A 없음)
강좌 정보가 없거나 판정이 실패하면 extension으로 둔다: 진짜 질문을 막는 것이 교수님께 질문이 하나 더 가는 것보다 나쁘다."""
import logging

import numpy as np

from . import config, corpus, gateway

_log = logging.getLogger("snowmate.route")
UNRELATED_ANSWER = "이 강의와 관련 없는 질문이에요. 학사·행정 문의는 학과 사무실이나 공지사항을 확인해 주세요."
JUDGE_SYSTEM = "\n".join([
    "너는 대학 강좌의 조교다. 학생의 질문이 이 강좌에서 다루는 학문 주제와 관련 있는지만 판단한다.",
    "- 강좌 주제의 심화·응용·인접 내용이면 '관련'이다 (강의 자료에 없어도 관련이다).",
    "- 장학금, 수강신청, 시설, 잡담처럼 강좌 내용과 무관하면 '무관'이다.",
    "- 애매하면 '관련'이다.",
    "답은 '관련' 또는 '무관' 한 단어만 쓴다.",
])


def _when(cur_week, hit_week):
    if cur_week is None or hit_week is None or cur_week == hit_week:
        return "same"
    return "later" if hit_week > cur_week else "earlier"


def _elsewhere(meta, video_id, qvec, db_path):
    loaded = corpus.load_course(meta["course"], video_id, db_path)
    if loaded is None:
        return None
    chunks, mat = loaded
    sims = mat @ qvec
    i = int(np.argmax(sims))
    if float(sims[i]) < config.ELSEWHERE_MIN_SIMILARITY:
        return None
    h = chunks[i]
    when = _when(meta["week"], h["week"])
    where = {"video_id": h["video_id"], "title": h["title"], "week": h["week"], "when": when, "kind": h["kind"], "page": h["page"], "score": float(sims[i])}
    name = f"{h['week']}주차 「{h['title']}」" if h["week"] is not None else f"「{h['title']}」"
    if when == "later":
        answer = f"이 내용은 아직 배우지 않았어요. {name}에서 다뤄요. 그때 다시 질문해 주세요."
    elif when == "earlier":
        answer = f"이 내용은 앞에서 다뤘어요. {name}을(를) 다시 확인해 보세요."
    else:
        answer = f"이 강좌의 다른 자료 {name}에 나와요."
    return {"answer": answer, "where": where}


def _related(meta, question, judge) -> bool:
    titles = corpus.course_titles(meta["course"])
    outline = "\n".join(f"- {t['week']}주차 {t['title']}" if t["week"] is not None else f"- {t['title']}" for t in titles[:40])
    user = f"[강좌] {meta['course_title'] or '(이름 모름)'}\n[강좌의 영상·자료]\n{outline}\n\n[학생 질문]\n{question}"
    try:
        out = (judge or gateway.chat)([{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}], **({} if judge else {"max_tokens": 8}))
    except Exception:
        _log.exception("질문 관련성 판정에 실패했어요")
        return True
    return "무관" not in str(out)


def route(video_id, question, qvec, *, db_path=None, judge=None) -> dict:
    """{"route": ..., "answer": 안내 글, "where": 위치 또는 None}. 안내 글은 extension에서는 쓰지 않는다."""
    meta = corpus.get_meta(video_id, db_path)
    if not meta["course"]:
        return {"route": "extension", "where": None}
    found = _elsewhere(meta, video_id, qvec, db_path)
    if found:
        return {"route": "elsewhere", **found}
    if _related(meta, question, judge):
        return {"route": "extension", "where": None}
    return {"route": "unrelated", "answer": UNRELATED_ANSWER, "where": None}
