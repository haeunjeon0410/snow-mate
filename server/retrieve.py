"""근거 찾기. 교수님 설명(speech)은 질문 시점 근처를 먼저, 강의자료(slide)는 시간 정보가 없으니 의미 유사도로만 찾는다."""
import numpy as np

from . import config


def retrieve(chunks, mat, qvec, t: float, k_near: int | None = None, k_global: int | None = None, k_slide: int | None = None,
             window: float | None = None, margin: float | None = None) -> dict:
    """반환: {"hits": [{index, kind, start, end, page, text, score, where}], "best": 가장 높은 유사도}.
    where: at_time(질문 시점이 속한 구간), near(앞뒤 window초 안), far(영상 전체에서 보충), slide(강의자료).
    개수는 None이면 config(K_NEAR, K_GLOBAL, K_SLIDE)를 쓴다.
    margin: 앞뒤 구간의 조각이 영상 전체에서 가장 닮은 조각보다 이만큼 넘게 덜 닮았으면 그 자리를 영상 전체의 다음 조각에 준다
    (멈춘 곳과 먼 내용을 물으면 근처 조각이 자리를 차지해 정답을 놓쳤다, F142). None이면 config.NEAR_MARGIN, 음수면 끈다."""
    window = config.NEAR_WINDOW_SEC if window is None else window
    k_near = config.K_NEAR if k_near is None else k_near
    k_global = config.K_GLOBAL if k_global is None else k_global
    k_slide = config.K_SLIDE if k_slide is None else k_slide
    margin = config.NEAR_MARGIN if margin is None else margin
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
        ranked = sp[np.argsort(-sims[sp])]
        best = float(sims[ranked[0]])
        picked = near[np.argsort(-sims[near])][:k_near]
        kept = [i for i in picked if margin < 0 or sims[i] >= best - margin]
        freed = sum(1 for i in picked if i not in kept and int(i) not in chosen)          # 멈춘 구간 조각은 따로 들어가 있으니 빼도 자리가 비지 않는다
        for i in kept:
            chosen.setdefault(int(i), "near")
        for i in ranked[:k_global]:
            chosen.setdefault(int(i), "far")
        spare = freed                                                     # 덜 닮은 근처 조각에서 비운 자리는 영상 전체의 다음 조각에
        for i in ranked[k_global:]:
            if spare <= 0:
                break
            if int(i) not in chosen:
                chosen[int(i)] = "far"
                spare -= 1
    for i in sl[np.argsort(-sims[sl])][:k_slide]:
        chosen[int(i)] = "slide"

    hits = [{"index": i, **chunks[i], "score": float(sims[i]), "where": w} for i, w in chosen.items()]
    hits.sort(key=lambda h: (h["kind"] == "slide", h["start"] if h["kind"] == "speech" else h["page"]))
    return {"hits": hits, "best": float(max((h["score"] for h in hits), default=0.0))}
