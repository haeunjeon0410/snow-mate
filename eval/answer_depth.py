"""답변이 얕다는 지적(11/19)을 재는 평가: 알고리즘 동적 계획법 영상(6ab47b791f539)에서 실제 모델로 세 가지를 본다.
1) 방법을 묻는 질문(피보나치를 어떻게 만드나): 답이 단계를 갖춘 분량인가
2) 더 자세히: 처음 답보다 실제로 길고 새 내용이 들어가는가 (글자 수와 문장 수만 본다. 내용의 좋고 나쁨은 사람이 읽어 판단)
3) 화면 지시 질문("이 페이지 이해가 안 돼"): 거절하지 않고, 그 시점에 다루는 내용(핵심어)으로 답하는가
표본이 작다(질문 3개 + 화면 질문 3시점 x 2표현). 방향 확인용이다. 사용: python -X utf8 -m eval.answer_depth  (실제 Gateway, 호출 약 12번)"""
import os
import re
import time

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import ask

VIDEO = "6ab47b791f539"
HOW = [("피보나치 알고리즘 어떻게 만드는 거야?", 1750), ("메모이제이션이 뭐고 어떻게 쓰는 거예요?", 1950)]
# (시점, 그 시점에 다루는 내용의 핵심어): 교수님 설명 대본에서 골랐다
SCREEN = [(1750, ["시간 복잡도", "T(n)", "재귀", "호출", "피보나치"]),
          (1950, ["배열", "F", "저장", "메모", "피보나치"]),
          (2330, ["직전", "이전", "두 값", "저장", "반복"])]
SCREEN_Q = ["이 페이지 이해가 안 돼", "지금 화면 설명해줘"]


def call(fn, *a, **kw):
    for attempt in range(4):
        try:
            return fn(*a, **kw)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(20)


def plain(a):
    return re.sub(r"\s*\[S\d+\]", "", a).strip()


def sents(a):
    return len([x for x in re.split(r"(?<=[.!?요다])\s+|\n+", plain(a)) if x.strip()])


def main():
    rows = []
    print("== 방법 질문과 더 자세히 ==")
    for q, t in HOW:
        base = call(ask.ask, VIDEO, t, q)
        hist = [{"q": q, "a": plain(base["answer"])}]
        more = call(ask.ask, VIDEO, t, q, mode="detail", history=hist)
        b, m = len(plain(base["answer"])), len(plain(more["answer"]))
        print(f"- {q} (t={t}s)\n  처음: {b}자 {sents(base['answer'])}문장 인용 {len(base['sources'])}, 더 자세히: {m}자 {sents(more['answer'])}문장 ({m / max(b, 1):.1f}배) 거절 {base['insufficient'] or more['insufficient']}")
        rows.append(("how", b, m, base["insufficient"], more["insufficient"]))
        print("  [처음]", plain(base["answer"])[:400].replace("\n", " / "))
        print("  [더 자세히]", plain(more["answer"])[:600].replace("\n", " / "))
    print("== 화면 지시 질문 ==")
    ok = n = 0
    for t, keys in SCREEN:
        for q in SCREEN_Q:
            r = call(ask.ask, VIDEO, t, q)
            a = plain(r["answer"])
            hit = any(k in a for k in keys)
            good = (not r["insufficient"]) and hit and len(a) >= 150
            n += 1
            ok += good
            print(f"- t={t}s {q!r}: 거절 {r['insufficient']}, {len(a)}자, 핵심어 {hit}, 인용 {len(r['sources'])} -> {'통과' if good else '실패'}")
            print("  ", a[:200].replace("\n", " / "))
    print(f"화면 질문 통과 {ok}/{n}")


if __name__ == "__main__":
    main()
