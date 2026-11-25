"""보충 자료를 답의 근거로 더하는 기준(config.SUPPLEMENT_MIN_SIMILARITY, ADR-0047)을 정하려고 잰다.
보충 자료 초안 둘(재무회계 리스, 알고리즘 하노이 탑. 실제 모델이 만든 것)의 근거 조각(supplement.evidence_texts)과 질문의 최고 유사도:
- 관련: 그 보충 자료가 답하는 내용을 묻는 질문 (「보충 자료」라는 말 없이)
- 어려운 무관: 같은 강의의 다른 내용 (보충 자료가 답하지 않음)
- 쉬운 무관: 같은 강좌 다른 강의에 저장된 질문 (DB, 자동)
질문은 이 파일에 손으로 적은 것이다(표본 작음, 작성자가 관련 여부를 정함).
사용: python -X utf8 -m eval.supplement_match <초안 JSON: {영상 번호: draft() 결과}>"""
import json
import random
import sqlite3
import sys

import numpy as np

SETS = {
    "6af3309a33897": {
        "related": [
            "매수선택권 행사가액은 왜 리스 현금흐름에 들어가요?",
            "자산을 반환하는 리스에서는 잔존가치보증이 왜 중요해요?",
            "부외금융효과가 뭐예요?",
            "요즘도 리스로 부채비율을 낮출 수 있나요?",
            "리스개설직접원가는 어디에 포함돼요?",
            "내재이자율이 높으면 리스료가 왜 낮아지나요?",
            "고정리스료는 어떻게 계산하는 거예요?",
            "리스순투자에는 뭐가 포함돼요?",
            "소유권이 넘어가는 리스랑 반환하는 리스는 현금흐름이 어떻게 달라요?",
            "무보증잔존가치는 리스제공자 현금흐름에 들어가요?",
        ],
        "hard": [
            "리스의 정의에서 식별되는 자산이 뭐예요?",
            "사용통제권은 어떻게 판단해요?",
            "단기리스는 회계처리가 어떻게 달라요?",
            "사용권자산 감가상각은 내용연수로 해요 리스기간으로 해요?",
            "리스기간은 언제부터 시작해요?",
            "소액자산 리스 면제 기준이 뭐예요?",
            "판매후리스는 어떻게 처리해요?",
            "리스와 서비스 계약은 어떻게 구분해요?",
        ],
    },
    "6aa8d82159f4f": {
        "related": [
            "하노이 탑에서 원판 하나 옮기는 게 왜 상수 시간이에요?",
            "n개를 옮기려면 왜 먼저 n-1개를 가운데 기둥으로 옮겨요?",
            "원판이 2개일 때 옮기는 순서를 알려주세요",
            "원판 3개면 어떤 순서로 옮겨요?",
            "하노이 탑 재귀가 어떻게 동작하는지 모르겠어요",
            "하노이 탑에서 보조 기둥은 왜 필요한가요?",
            "가장 큰 원판은 언제 목표 기둥으로 가요?",
            "How do you move 3 disks in Tower of Hanoi?",
            "하노이 탑 재귀 패턴이 n=3에서 어떻게 반복돼요?",
            "원판 하나 이동의 시간 복잡도는요?",
        ],
        "hard": [
            "병합 정렬은 어떻게 나눠서 합쳐요?",
            "수학적 귀납법이랑 재귀는 무슨 관계예요?",
            "피보나치를 재귀로 구하면 왜 느려요?",
            "재귀 함수의 종료 조건은 왜 필요해요?",
            "추상화가 알고리즘 설계에서 왜 중요해요?",
            "퀵 정렬 피벗은 어떻게 골라요?",
            "스택 오버플로는 왜 생겨요?",
            "분할 정복이 뭐예요?",
        ],
    },
}
EASY_PER_SET = 20


def easy_negatives(vid: str, n: int, db: str) -> list[str]:
    """같은 강좌의 다른 강의에 저장된 질문 (무작위, 고정 시드)."""
    con = sqlite3.connect(db)
    course = con.execute("SELECT course FROM videos WHERE id=?", (vid,)).fetchone()[0]
    rows = [r[0] for r in con.execute("SELECT q.text FROM questions q JOIN videos v ON v.id=q.video_id WHERE v.course=? AND q.video_id<>? AND q.text IS NOT NULL", (course, vid))]
    random.Random(7).shuffle(rows)
    return rows[:n]


def main(path: str, db: str = "data/snowmate.db") -> None:
    from server import config, gateway, supplement
    drafts = json.load(open(path, encoding="utf-8"))
    scores = {"related": [], "hard": [], "easy": []}
    for vid, qs in SETS.items():
        d = drafts[vid]
        texts = supplement.evidence_texts(d["title"], d.get("heading") or "", d["points"], d.get("table"))
        mat = gateway.embed(texts)
        groups = {**qs, "easy": easy_negatives(vid, EASY_PER_SET, db)}
        for kind, items in groups.items():
            v = gateway.embed(items)
            best = (v @ mat.T).max(axis=1)
            scores[kind] += [float(x) for x in best]
            print(f"{vid} {kind:7s} n={len(items):2d} 최소 {best.min():.3f} 중앙 {np.median(best):.3f} 최대 {best.max():.3f}")
    print(f"\n모델 {config.EMBED_MODEL}, 지금 기준 {config.SUPPLEMENT_MIN_SIMILARITY}")
    for kind, s in scores.items():
        print(f"{kind:7s} n={len(s):2d} 최소 {min(s):.3f} 중앙 {np.median(s):.3f} 최대 {max(s):.3f}")
    rel, neg = np.array(scores["related"]), np.array(scores["hard"] + scores["easy"])
    hard = np.array(scores["hard"])
    print("\n기준   관련 잡음(재현율)   어려운 무관 섞임   쉬운 무관 섞임")
    for th in np.arange(0.45, 0.76, 0.025):
        easy = np.array(scores["easy"])
        print(f"{th:.3f}  {int((rel >= th).sum()):2d}/{len(rel)}            {int((hard >= th).sum()):2d}/{len(hard)}             {int((easy >= th).sum()):2d}/{len(easy)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
