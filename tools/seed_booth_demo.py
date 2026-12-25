"""시연용: 본선 부스의 현장 시연(대본은 재무회계 11주차(1) → (2), plan.md 12/25)에서 학생이 61분에 한 질문이 교수자 화면에 이어져 보이게
그 구간의 가상 질문을 맞춘다. 실제 학생 데이터가 아니다: 넣는 질문은 모두 synthetic=1이라 툴바의 시연 모드를 끄면 빠진다.
답·주제 묶음·그래프·보충 자료는 건드리지 않는다: 그것들은 시연할 때 실제로 계산된다.

하는 일 (두 번 돌려도 같다):
1. 11주차(1)의 61분 구간(60~63분 막대)에 「고정 리스료」를 묻는 가상 질문 8개를 넣는다. 시연에서 검색하고 보충 자료를 만드는 주제가 그 구간의 가장 큰 주제가 된다.
   시점은 학생이 질문하는 61:15(검색 결과로 간 자리)보다 뒤다: 구간 막대에 올린 마우스에는 그 구간의 앞선 질문 3개가 보이므로, 방금 한 질문이 첫 줄에 온다.
2. 같은 이유로 그 막대의 61:15보다 앞에 있던 가상 질문(60:00~61:15)을 1분 앞 구간으로 옮긴다.
3. 넣은 질문 다섯에 「설명을 더 원함」 신호(더 쉽게·더 자세히·예시로)를 붙인다. 교수자 화면의 「만들기」 제안은 그 신호가 많은 주제를 먼저 권하므로(dashboard.js topPicks),
   신호가 없으면 제안이 다른 주제를 권한다(12/25 실제 화면에서 「총투자·순투자」, 「잔존가치·보증」을 권했다).
그 강의의 저장된 주제 묶음은 질문이 바뀌면 스스로 낡는다(insights.cache_key). 다시 채우기는 tools/demo_reset.py --apply가 한다.

--apply 없이 실행하면 무엇이 바뀌는지만 보여 준다. --apply는 먼저 DB를 백업한다(tools/demo_reset.backup).
사용: python -X utf8 -m tools.seed_booth_demo [--apply]
      이어서: python -X utf8 -m tools.demo_reset 88240 --apply --take-down 6af3309a33897   (회차마다 이것만 돌린다)
확인(12/25, DB 사본, 3회): 질문 뒤 「고정 리스료」 주제가 가장 크고(16~18건), 60~63분 막대가 가장 높고(11건) 그 첫 줄이 방금 한 질문이었다."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import argparse
import json

from server import corpus
from tools import demo_reset

L1 = "6af3309a33897"                                  # 재무회계 11주차(1)
ASK_AT = 3675                                         # 시연에서 질문하는 자리 (61:15)
BIN = (3600, 3780)                                    # 그 자리가 든 구간 막대 (180초)
DAY = "2026-11-28"
QUESTIONS = [                                         # 61:10에 시작하는 예제(고정 리스료와 이자 수익 계산)를 듣는 학생이 물을 만한 것
    "고정 리스료를 미지수로 두고 푸는 이유가 뭔가요?",
    "고정 리스료는 어떤 식으로 계산하나요?",
    "고정 리스료를 구할 때 잔존가치는 어떻게 반영하나요?",
    "리스 제공자는 고정 리스료를 어떻게 정하나요?",
    "고정 리스료 계산에 보증 잔존가치가 왜 들어가나요?",
    "매년 받는 고정 리스료를 구하는 식을 다시 설명해 주세요",
    "고정 리스료를 구하려면 무엇부터 정리해야 하나요?",
    "고정 리스료 구하는 방법이 이해가 안 돼요",
]
SIGNALS = {0: {"detail": 1}, 2: {"easier": 1}, 4: {"example": 1}, 5: {"easier": 2}, 7: {"easier": 1}}          # QUESTIONS의 차례 → 누른 꼬리 질문 단추


def plan(con) -> tuple[list[tuple], list[str], list[str]]:
    """(옮길 질문 [(id, t, text)], 넣을 질문 글, 신호를 붙일 질문 글)"""
    move = con.execute("SELECT id, t, text FROM questions WHERE video_id=? AND synthetic=1 AND origin='video' AND t>=? AND t<? ORDER BY t", (L1, BIN[0], ASK_AT)).fetchall()
    have = {r[0] for r in con.execute("SELECT text FROM questions WHERE video_id=? AND synthetic=1", (L1,))}
    marked = {r[0] for r in con.execute("SELECT text FROM questions WHERE video_id=? AND synthetic=1 AND signals IS NOT NULL", (L1,))}
    return move, [q for q in QUESTIONS if q not in have], [QUESTIONS[k] for k in SIGNALS if QUESTIONS[k] not in marked]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    with corpus.connect() as con:
        move, add, mark = plan(con)
    print(f"옮길 가상 질문 {len(move)}개 (1분 앞으로):")
    for qid, t, text in move:
        print(f"    {int(t) // 60}:{int(t) % 60:02d} {text}")
    print(f"넣을 가상 질문 {len(add)}개 (61:30~62:40):")
    for q in add:
        print(f"    {q}")
    print(f"「설명을 더 원함」 신호를 붙일 가상 질문 {len(mark)}개")
    if not a.apply:
        print("미리 보기입니다. 실제로 하려면 --apply")
        return
    if not move and not add and not mark:
        print("이미 맞춰져 있습니다.")
        return
    print("백업:", demo_reset.backup())
    with corpus.connect() as con:
        for qid, t, _ in move:
            con.execute("UPDATE questions SET t=? WHERE id=?", (t - 60, qid))
    for q in add:
        k = QUESTIONS.index(q)
        qid = corpus.log_question(L1, ASK_AT + 15 + k * 10, q, "answered", 0.7, DAY)
        with corpus.connect() as con:
            con.execute("UPDATE questions SET synthetic=1 WHERE id=?", (qid,))
    with corpus.connect() as con:
        for q in mark:
            con.execute("UPDATE questions SET signals=? WHERE video_id=? AND synthetic=1 AND text=? AND signals IS NULL", (json.dumps(SIGNALS[QUESTIONS.index(q)]), L1, q))
    print("넣었습니다. 이어서 demo_reset --apply --take-down 으로 시작 상태를 맞추세요.")


if __name__ == "__main__":
    main()
