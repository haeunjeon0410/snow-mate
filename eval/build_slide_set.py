"""교재(강의자료) 쪽에서 평가 질문 만들기: 기존 평가 질문은 교수님 설명(대본)에서 만들어서 교재에 없는 내용이 섞여 교재 검색의 정확도를 못 잰다 (ADR-0012 뒤 "이게 최선인가"에 대한 보강).
쪽 하나의 글에서 다른 계열 모델이 질문 1개를 만들고(정답 쪽 = 그 쪽), 검토 모델 둘이 둘 다 "이 쪽이 질문에 답한다"고 본 것만 남긴다.
쪽이 짧거나(제목·목차) 글이 거의 없는 쪽은 건너뛴다.
사용: python -X utf8 -m eval.build_slide_set [출력 파일] [영상당 최대 질문 수]   (개발용 키, 값싼 모델)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from server import corpus

from .build_course_set import SRC, VIDEOS, both_say, gen_question, spread


def main(out_path, per_video):
    pages = []
    for key, vid in VIDEOS.items():
        chunks, _ = corpus.load_video(vid)
        sl = [c for c in chunks if c["kind"] == "slide" and len(c["text"]) >= 150]
        for c in spread(sl, per_video):
            pages.append((key, c))
    with ThreadPoolExecutor(4) as ex:
        qs = list(ex.map(lambda p: gen_question(p[1]), pages))
    plan = [(k, c, q) for (k, c), q in zip(pages, qs) if q and 12 <= len(q) < 200 and q.endswith(("?", "요", "까", "나요", "가요"))]

    def check(p):
        key, c, q = p
        ok, votes = both_say(c["text"], q, "yes")
        return p, ok, votes
    items, dropped = [], []
    with ThreadPoolExecutor(4) as ex:
        for (key, c, q), ok, votes in ex.map(check, plan):
            if ok:
                items.append({"v": key, "page": int(c["page"]), "q": q})
            else:
                dropped.append({"q": q, "page": int(c["page"]), "why": f"쪽이 답이 아님 {votes}"})
    out = {"note": "eval/build_slide_set.py가 만든 교재 기준 질문 세트: 강의자료 쪽 하나에서 다른 계열 모델이 질문을 만들고 검토 모델 둘이 거름. 정답 쪽은 질문을 만든 쪽이다. 소표본.",
           "course": SRC["course"], "videos": VIDEOS, "items": items, "dropped": dropped}
    Path(out_path).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"질문 {len(items)}개 (걸러낸 것 {len(dropped)}개) → {out_path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "slide_set.json"), int(sys.argv[2]) if len(sys.argv) > 2 else 30)
