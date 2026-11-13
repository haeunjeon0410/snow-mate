"""근거 찾기. 교수님 설명(speech)은 질문 시점 근처를 먼저, 강의자료(slide)는 시간 정보가 없으니 의미 유사도로만 찾는다."""
import numpy as np

from . import config


def retrieve(chunks, mat, qvec, t: float, k_near: int = 3, k_global: int = 2, k_slide: int | None = None,
             window: float | None = None) -> dict:
    """반환: {"hits": [{index, kind, start, end, page, text, score, where}], "best": 가장 높은 유사도}.
    where: at_time(질문 시점이 속한 구간), near(앞뒤 window초 안), far(영상 전체에서 보충), slide(강의자료)."""
    window = config.NEAR_WINDOW_SEC if window is None else window
    k_slide = config.K_SLIDE if k_slide is None else k_slide
    sims = mat @ qvec
    kinds = np.array([c["kind"] for c in chunks])
    sp = np.where(kinds == "speech")[0]
    sl = np.where(kinds == "slide")[0]

    chosen: dict[int, str] = {}
    if len(sp):
        starts = np.array([chunks[i]["start"] for i in sp])
        ends = np.array([chunks[i]["end"] for i in sp])
        at = sp[(starts <= t) & (t <= ends)]
        if len(at):
            chosen[int(at[0])] = "at_time"
        near = sp[(ends >= t - window) & (starts <= t + window)]
        for i in near[np.argsort(-sims[near])][:k_near]:
            chosen.setdefault(int(i), "near")
        for i in sp[np.argsort(-sims[sp])][:k_global]:
            chosen.setdefault(int(i), "far")
    for i in sl[np.argsort(-sims[sl])][:k_slide]:
        chosen[int(i)] = "slide"

    hits = [{"index": i, **chunks[i], "score": float(sims[i]), "where": w} for i, w in chosen.items()]
    hits.sort(key=lambda h: (h["kind"] == "slide", h["start"] if h["kind"] == "speech" else h["page"]))
    return {"hits": hits, "best": float(max((h["score"] for h in hits), default=0.0))}
