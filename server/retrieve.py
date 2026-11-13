"""질문 시점 근처를 먼저 찾고, 부족하면 영상 전체에서 보충한다."""
import numpy as np

from . import config


def retrieve(chunks, mat, qvec, t: float, k_near: int = 3, k_global: int = 2,
             window: float | None = None) -> dict:
    """반환: {"hits": [{index, start, end, text, score, where}], "best": 가장 높은 유사도}.
    where: at_time(질문 시점이 속한 구간), near(앞뒤 window초 안), far(영상 전체에서 보충)."""
    window = config.NEAR_WINDOW_SEC if window is None else window
    sims = mat @ qvec
    starts = np.array([c["start"] for c in chunks])
    ends = np.array([c["end"] for c in chunks])

    chosen: dict[int, str] = {}
    at = np.where((starts <= t) & (t <= ends))[0]
    if len(at):
        chosen[int(at[0])] = "at_time"
    near_idx = np.where((ends >= t - window) & (starts <= t + window))[0]
    for i in near_idx[np.argsort(-sims[near_idx])][:k_near]:
        chosen.setdefault(int(i), "near")
    for i in np.argsort(-sims)[:k_global]:
        chosen.setdefault(int(i), "far")

    hits = [{"index": i, **chunks[i], "score": float(sims[i]), "where": w} for i, w in chosen.items()]
    hits.sort(key=lambda h: h["start"])
    return {"hits": hits, "best": float(max((h["score"] for h in hits), default=0.0))}
