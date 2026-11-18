"""근거가 영상(교수님 설명)에만 치우치는지 잰다 (사용자 지적 11/17): 이 영상 안 질문(in)마다
  ① 질문과 가장 닮은 강의자료 5쪽에 답이 있는가 (다른 계열 검토 모델 둘이 둘 다 yes면 "교재에 근거 있음")
  ② 시스템 답이 강의자료 쪽을 근거로 인용했는가
를 세어, 교재에 근거가 있는 질문 중 교재를 인용한 비율(놓침)과, 교재에 근거가 없는데 인용한 비율(억지 인용)을 본다.
사용: DB_PATH=<DB> EMBED_MODEL=<모델> [MIN_SIMILARITY=.. ELSEWHERE_MIN_SIMILARITY=..] python -X utf8 -m eval.evidence_balance"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
os.environ["SNOWMATE_NO_RECORD"] = "1"
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from server import ask as ask_mod
from server import corpus, gateway

from .cross_review import LABEL_SYSTEM, REVIEWERS, call

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set_v2.json").read_text(encoding="utf-8"))


def main():
    items = [i for i in SET["items"] if i["expect"] == "in"]
    loaded = {key: corpus.load_video(vid) for key, vid in SET["videos"].items()}
    qv = gateway.embed([i["q"] for i in items])

    def one(args):
        it, v = args
        chunks, mat = loaded[it["v"]]
        idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide"]
        top = [idx[j] for j in np.argsort(-(mat[idx] @ v))[:5]]
        text = " ".join(f"[{chunks[i]['page']}쪽] {chunks[i]['text']}" for i in top)[:5000]
        votes = []
        for m in REVIEWERS:
            try:
                votes.append(call(m, LABEL_SYSTEM, f"[질문]\n{it['q']}\n\n[대본]\n{text}").get("answers"))
            except Exception:
                votes.append("error")
        res, _ = ask_mod._answer(SET["videos"][it["v"]], it["t"], it["q"], None, None, None)
        kinds = {s["kind"] for s in res.get("sources", [])}
        pages = {s["page"] for s in res.get("sources", []) if s["kind"] == "slide"}
        cited_ok = None
        if pages:                                           # 인용한 쪽이 정말 이 질문의 근거가 되는가 (억지 인용인지)
            ctext = " ".join(f"[{c['page']}쪽] {c['text']}" for c in chunks if c["kind"] == "slide" and c["page"] in pages)[:5000]
            cv = []
            for m in REVIEWERS:
                try:
                    cv.append(call(m, LABEL_SYSTEM, f"[질문]\n{it['q']}\n\n[대본]\n{ctext}").get("answers"))
                except Exception:
                    cv.append("error")
            cited_ok = all(x in ("yes", "partial") for x in cv)
        return all(x == "yes" for x in votes), "slide" in kinds, res.get("insufficient", False), cited_ok
    with ThreadPoolExecutor(4) as ex:
        out = [o for o in ex.map(one, zip(items, qv)) if not o[2]]
    sup = [o for o in out if o[0]]
    non = [o for o in out if not o[0]]
    cited_sup = sum(o[1] for o in sup)
    cited_non = sum(o[1] for o in non)
    cites = [o[3] for o in out if o[3] is not None]
    print(f"교재를 인용한 답 {len(cites)}개 중 인용한 쪽이 질문과 관련 있다고 검토 둘이 본 것(yes나 partial) {sum(cites)}개")
    print(f"답한 {len(out)}개: 교재에 근거 있음 {len(sup)}개 중 교재를 인용 {cited_sup}개 ({cited_sup / max(1, len(sup)):.0%}) · 교재에 근거 없음 {len(non)}개 중 교재를 인용 {cited_non}개")


if __name__ == "__main__":
    main()
