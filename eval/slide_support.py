"""강의자료(교재) 검색이 질문에 쓸 만한 쪽을 가져오는지 잰다 (사용자 지적: 답의 근거가 영상에만 치우친다, 11/17).
질문(eval/course_set_v2.json의 in 문항)마다 이 영상의 강의자료 쪽 중 질문과 가장 닮은 K쪽을 가져와, 다른 계열 검토 모델 둘(ADR-0009)이 "이 쪽들에 질문의 답이 있는가"를 판단한다. 둘 다 yes면 쓸 만한 것.
질문은 교수님 설명에서 만들었으므로 강의자료에 같은 내용이 없을 수도 있어서 100%가 될 수는 없다. 같은 질문 세트로 검색 방식(임베딩 모델, 요약 붙이기)을 비교하는 용도다.
사용: DB_PATH=<DB> EMBED_MODEL=<모델> python -X utf8 -m eval.slide_support [K]"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from server import corpus, gateway

from .cross_review import LABEL_SYSTEM, REVIEWERS, call

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set_v2.json").read_text(encoding="utf-8"))


def main(k):
    items = [i for i in SET["items"] if i["expect"] == "in"]
    loaded = {key: corpus.load_video(vid) for key, vid in SET["videos"].items()}
    qv = gateway.embed([i["q"] for i in items])

    def judge(args):
        it, v = args
        chunks, mat = loaded[it["v"]]
        idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide"]
        top = [idx[j] for j in np.argsort(-(mat[idx] @ v))[:k]]
        text = " ".join(f"[{chunks[i]['page']}쪽] {chunks[i]['text']}" for i in top)[:5000]
        votes = []
        for m in REVIEWERS:
            try:
                votes.append(call(m, LABEL_SYSTEM, f"[질문]\n{it['q']}\n\n[대본]\n{text}").get("answers"))
            except Exception:
                votes.append("error")
        return votes
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(judge, zip(items, qv)))
    both = sum(all(v == "yes" for v in r) for r in res)
    either = sum(any(v == "yes" for v in r) for r in res)
    print(f"{os.environ.get('EMBED_MODEL', 'default')} K={k}: 질문 {len(items)}개 중 쓸 만한 쪽이 있음 — 검토 둘 다 {both}, 하나라도 {either}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
