"""보충 자료 PDF의 가독성 측정: 쪼개진 낱말(표 칸·줄보다 긴 낱말을 글자 단위로 자름)과 외톨이 줄(여러 줄 항목의 마지막 줄이 4자 이하이거나 영어 낱말 하나).
같은 초안들을 예전 줄 나누기(READABLE=False)와 지금(READABLE=True)으로 그려 센다. 모델을 부르지 않는다.
사용: python -m eval.supplement_layout [초안 JSON]   (기본 output/supplement/drafts.json: {영상: [초안, ...]}, 저장소에 넣지 않는 강의 내용)"""
import json
import sys
from pathlib import Path

from server import supplement, supplement_style


def measure(drafts: dict) -> dict:
    out = {}
    for readable in (False, True):
        supplement_style.READABLE = readable
        split = widow = pages = n = 0
        for vid, items in drafts.items():
            for d in items:
                pdf = supplement.render(vid, d["title"], d["points"], heading=d.get("heading", ""), table=d.get("table"), chart=d.get("chart"))
                iss = supplement_style.LAST_ISSUES
                split += sum(1 for k, _ in iss if k == "split")
                widow += sum(1 for k, _ in iss if k == "widow")
                pages += pdf.count(b"/Type /Page\n") or pdf.count(b"/Type/Page")
                n += 1
        out["지금" if readable else "예전"] = {"초안": n, "쪼개진 낱말": split, "외톨이 줄": widow}
    supplement_style.READABLE = True
    return out


if __name__ == "__main__":
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "output/supplement/drafts.json")
    print(json.dumps(measure(json.loads(path.read_text(encoding="utf-8"))), ensure_ascii=False, indent=1))
