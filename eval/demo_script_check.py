"""시연 대본(extension/guide-script.js)의 질문 템플릿이 대본에서 원하는 답을 내는지 실제 모델로 확인한다.
확인: 질문마다 답의 갈래(근거 있는 답 / 강의 밖 보충)와 근거 칩 종류가 대본과 맞는가. 질문 기록은 남기지 않는다(대시보드 집계에 안 섞임).
사용: python -X utf8 -m eval.demo_script_check [반복수]   (실제 Gateway: 한 번에 약 3~5크레딧)
템플릿이나 재무회계 데이터를 바꾸면 다시 돌린다. 질문은 guide-script.js와 같은 글이어야 한다."""
import os
import re
import sys

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import ask

L1 = "6af3309a33897"      # 재무회계 11주차(1)

# (영상 자리, 질문한 시점 초, 질문, 꼬리 방식, 원하는 결과)
CASES = [
    ("course-88240", 0, "기말고사 언제고 범위가 어디까지예요?", None, {"kinds": {"notice"}, "has": "12월 15일"}),
    (L1, 3680, "이 계산이 이해가 안 돼요", None, {"kinds": {"speech", "slide"}, "has": "리스료", "no": "supplement"}),      # 61:10 챕터 뒤: 이 시점 설명으로 답한다. 보충 자료 칩은 교수자 장면 전이라 없어야 한다
    (L1, 3700, "내재이자율이 뭐예요?", None, {"kinds": {"slide"}, "has": "할인율"}),
    (L1, 3700, "내재이자율이 뭐예요?", "example", {"kinds": {"slide"}, "has": "10%"}),                  # 「예시로」
    (L1, 3730, "시장금리 변동이 큰 계약은 내재이자율을 어떻게 산정하나요?", None, {"outside": True}),     # 강의 밖 → Q&A 글 초안
]


def check(r, want):
    bad = []
    if want.get("outside"):
        if not r.get("outside") or not r.get("draft"):
            bad.append("강의 밖 보충(+Q&A 초안)이 아님")
        return bad
    if r["insufficient"] or r.get("outside"):
        bad.append("근거 있는 답이 아님")
    kinds = {s.get("kind") for s in r.get("sources", [])}
    if not want["kinds"] <= kinds:
        bad.append(f"근거 칩 {sorted(want['kinds'] - kinds)} 없음")
    if want.get("no") in kinds:
        bad.append(f"{want['no']} 칩이 붙음")
    if want["has"] not in r["answer"]:
        bad.append(f"「{want['has']}」 없음")
    return bad


def main(n):
    fails = 0
    for rnd in range(n):
        hist = {}
        for vid, t, q, mode, want in CASES:
            r = ask.ask(vid, t, q, mode=mode, history=hist.get(vid, []))
            if not mode:
                hist[vid] = (hist.get(vid, []) + [{"q": q, "a": re.sub(r"\s*\[S\d+\]", "", r["answer"]).strip()[:1500]}])[-2:]
            bad = check(r, want)
            fails += bool(bad)
            labels = [s.get("label") for s in r.get("sources", [])]
            print(f"[{rnd + 1}] {'OK ' if not bad else 'NG '} {q}{' (' + mode + ')' if mode else ''} | {len(r['answer'])}자 | {labels} {'; '.join(bad)}")
    print(f"통과 {n * len(CASES) - fails}/{n * len(CASES)}")
    return fails


if __name__ == "__main__":
    sys.exit(1 if main(int(sys.argv[1]) if len(sys.argv) > 1 else 1) else 0)
