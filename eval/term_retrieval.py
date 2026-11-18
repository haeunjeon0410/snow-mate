"""용어 보정(T30d)이 검색에 주는 효과: 복사한 DB에서 보정 전후로, 받아쓰기 오류가 있던 청크를 올바른 용어로 묻는 질문이 찾아 내는 순위를 잰다.
질문 9개는 보정 목록(eval/out/term_fin.txt)에서 오류가 있던 곳을 보고 사람이 쓴 것이다 (표본이 작다). 사용: python -m eval.term_retrieval"""
import os
import shutil
import sqlite3
import sys

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import numpy as np  # noqa: E402

from server import config, corpus, gateway, terms  # noqa: E402

CASES = [  # (질문, 오류가 있던 청크 번호들)
    ("운용리스와 금융리스는 어떻게 구분해요?", {747, 748}),
    ("내재이자율이 뭐예요?", {762, 769, 770}),
    ("증분차입이자율은 언제 쓰나요?", {762, 789}),
    ("유효이자율법으로 이자를 어떻게 계산해요?", {763, 804, 814}),
    ("리스료는 어떻게 구성되나요?", {738, 739, 740, 741}),
    ("부외금융 효과가 뭐예요?", {681}),
    ("감가상각은 내용연수와 리스기간 중 어느 쪽으로 해요?", {819, 820}),
    ("고정리스료는 무엇이에요?", {770, 783, 784, 817, 818}),
    ("리스제공자는 금융리스를 어떻게 처리해요?", {746, 747}),
]


SRC = "data/review_gemini.db"          # gemini 임베딩으로 저장된 사본 (본 DB는 아직 옛 임베딩이라 쓰지 않는다)
KEYS = {}                              # 청크 번호(본 DB 기준, 보정 목록의 번호) → (영상, 시작 시각)


def ranks(db):
    with sqlite3.connect(db) as con:
        rows = con.execute("SELECT id, embedding, video_id, start FROM chunks WHERE video_id IN ('fin2-w11-1','fin2-w11-2')").fetchall()
    by_key = {(r[2], round(r[3], 2)): r[0] for r in rows if r[3] is not None}
    ids = [r[0] for r in rows]
    mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
    q = gateway.embed([c[0] for c in CASES])
    out = []
    for (text, targets), v in zip(CASES, q):
        order = [ids[i] for i in np.argsort(-(mat @ v))]
        tg = {by_key[KEYS[t]] for t in targets if t in KEYS and KEYS[t] in by_key}
        out.append(min(order.index(t) + 1 for t in tg))
    return out


def main():
    with sqlite3.connect(str(config.DB_PATH)) as con:
        for cid, vid, st in con.execute("SELECT id, video_id, start FROM chunks WHERE kind='speech'"):
            KEYS[cid] = (vid, round(st, 2))
    tmp = SRC + ".termtest"
    shutil.copy(SRC, tmp)
    before = ranks(tmp)
    for vid in ("fin2-w11-1", "fin2-w11-2"):
        terms.correct_video(vid, tmp)
    after = ranks(tmp)
    try:
        os.remove(tmp)
    except OSError:
        pass                                    # 윈도우에서 연결이 아직 열려 있으면 지우지 못한다 (data/*.db* 는 git 무시 대상)
    for (q, _), b, a in zip(CASES, before, after):
        print(f"{b:3d} → {a:3d}  {q}")
    hit = lambda r, k: sum(x <= k for x in r)
    print(f"\n상위 1: {hit(before,1)} → {hit(after,1)} / {len(CASES)},  상위 3: {hit(before,3)} → {hit(after,3)},  상위 5: {hit(before,5)} → {hit(after,5)}")


if __name__ == "__main__":
    main()
