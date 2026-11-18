"""교재 기준 질문(eval/slide_set.json)으로 끝에서 끝까지 잰다: 답했는가, 정답 쪽을 인용했는가, 인용한 쪽이 질문과 관련 있는가(다른 계열 검토 모델 둘),
그리고 인용 칩의 유사도 점수별로 관련 있는 비율을 보여 억지 인용을 거르는 기준을 정하는 데 쓴다.
사용: DB_PATH=<DB> python -X utf8 -m eval.slide_answer_eval   (개발용 키)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
os.environ["SNOWMATE_NO_RECORD"] = "1"
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from server import ask as ask_mod
from server import corpus

from .cross_review import LABEL_SYSTEM, REVIEWERS, call

SET = json.loads(Path(os.environ.get("SLIDE_SET") or Path(__file__).parent / "slide_set.json").read_text(encoding="utf-8"))


def main():
    loaded = {k: corpus.load_video(v)[0] for k, v in SET["videos"].items()}
    text_of = {k: {c["page"]: c["text"] for c in ch if c["kind"] == "slide"} for k, ch in loaded.items()}

    def one(it):
        res, _ = ask_mod._answer(SET["videos"][it["v"]], 600, it["q"], None, None, None)
        cites = []
        for s in res.get("sources", []):
            if s["kind"] != "slide":
                continue
            votes = []
            for m in REVIEWERS:
                try:
                    votes.append(call(m, LABEL_SYSTEM, f"[질문]\n{it['q']}\n\n[대본]\n{text_of[it['v']].get(s['page'], '')[:2500]}").get("answers"))
                except Exception:
                    votes.append("error")
            cites.append((s["page"], s.get("score", 0.0), all(x in ("yes", "partial") for x in votes)))
        return it, res, cites
    items = [i for i in SET["items"] if i.get("expect", "in") == "in"]            # course_set_v2.json(대본에서 만든 질문)로도 돌릴 수 있다: 정답 쪽 없이 관련성만 본다
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(one, items))
    answered = [o for o in out if not o[1].get("insufficient")]
    hit = sum(any(c[0] == o[0].get("page") for c in o[2]) for o in answered)
    anyc = sum(bool(o[2]) for o in answered)
    print(f"질문 {len(out)}개: 답함 {len(answered)}개, 정답 쪽을 인용 {hit}개({hit / max(1, len(answered)):.0%}), 교재를 한 번이라도 인용 {anyc}개")
    allc = [c for o in out for c in o[2]]
    print(f"인용한 쪽 {len(allc)}개 중 질문과 관련 있다고 검토 둘이 본 것 {sum(c[2] for c in allc)}개 ({sum(c[2] for c in allc) / max(1, len(allc)):.0%})")
    print("인용 칩의 유사도 기준별(점수가 기준 이상인 인용만 남기면): 남는 인용 수 / 그중 관련 있는 비율 / 버려지는 관련 있는 인용")
    for th in (0.0, 0.5, 0.55, 0.6, 0.65, 0.7):
        keep = [c for c in allc if c[1] >= th]
        rel = sum(c[2] for c in keep)
        print(f"  기준 {th:.2f}: {len(keep):3d}개 / {rel / max(1, len(keep)):.0%} / 버려지는 관련 인용 {sum(c[2] for c in allc) - rel}개")


if __name__ == "__main__":
    main()
