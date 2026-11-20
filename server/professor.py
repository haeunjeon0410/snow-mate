"""교수님 답변 한 번으로 모두에게 (R19): 교수자가 Q&A에 남긴 질문에 답을 적어 두면, 같은 강좌에서 같은 뜻의 질문이 오면 AI 대신 그 답을 「교수님 답변」으로 바로 보여 준다.
AI의 한계(강의에 없는 질문)를 교수님이 메우고, 다음 학생은 기다리지 않아도 되며 모델 호출도 들지 않는다.
같은 뜻 판별은 질문 임베딩의 유사도가 높을 때만 한다(다른 질문에 교수님 답이 붙으면 해가 크므로 엄격하게). 답은 교수자 화면에서만 쓰고 지울 수 있다.
SNOWBOARD Q&A 게시판에 달린 교수님의 답을 읽어 오는 방법은 확인하지 못했다(교수자 계정이 없고 이 강좌 게시판에는 글이 없었다, plan.md): 그래서 답은 교수자 화면에서 적는다."""
import time

import numpy as np

from . import corpus, privacy

MATCH_SIMILARITY = 0.93          # 같은 뜻으로 보는 질문 임베딩 유사도. 같은 뜻 10쌍이 0.72~0.95, 다른 질문 10쌍이 0.61~0.89였으므로(eval/question_match.py) 다른 질문을 막는 쪽으로 높게 둔다
MAX_ANSWER_CHARS = 1500


def add(video_id: str, question: str, answer: str, qvec, forward_id: int | None = None, path=None) -> int:
    """교수님 답변을 저장한다. 같은 영상·같은 질문(forward_id)의 이전 답은 바꾼다. 개인정보 모양은 가린다."""
    answer = privacy.apply_rules(answer.strip())[:MAX_ANSWER_CHARS].strip()
    if not answer:
        raise ValueError("답이 비었어요")
    meta = corpus.get_meta(video_id, path)
    blob = np.asarray(qvec, dtype=np.float32).tobytes()
    with corpus.connect(path) as con:
        if forward_id is not None:
            con.execute("DELETE FROM prof_answers WHERE video_id=? AND forward_id=?", (video_id, forward_id))
        cur = con.execute("INSERT INTO prof_answers(video_id, course, forward_id, question, answer, qvec, day) VALUES (?,?,?,?,?,?,?)",
                          (video_id, meta["course"], forward_id, question[:500], answer, blob, time.strftime("%Y-%m-%d")))
        return cur.lastrowid


def remove(answer_id: int, path=None) -> bool:
    with corpus.connect(path) as con:
        return con.execute("DELETE FROM prof_answers WHERE id=?", (answer_id,)).rowcount > 0


def list_for(video_id: str, path=None) -> list[dict]:
    with corpus.connect(path) as con:
        rows = con.execute("SELECT id, forward_id, question, answer, day FROM prof_answers WHERE video_id=? ORDER BY id DESC", (video_id,)).fetchall()
    return [{"id": r[0], "forward_id": r[1], "question": r[2], "answer": r[3], "day": r[4]} for r in rows]


def lookup(video_id: str, qvec, path=None) -> dict | None:
    """이 영상의 강좌(강좌 정보가 없으면 이 영상)에 적어 둔 교수님 답변 중 질문과 같은 뜻인 것. 없으면 None."""
    meta = corpus.get_meta(video_id, path)
    with corpus.connect(path) as con:
        if meta["course"]:
            rows = con.execute("SELECT id, answer, qvec, day FROM prof_answers WHERE course=?", (meta["course"],)).fetchall()
        else:
            rows = con.execute("SELECT id, answer, qvec, day FROM prof_answers WHERE video_id=?", (video_id,)).fetchall()
    q = np.asarray(qvec, dtype=np.float32)
    best, best_sim = None, 0.0
    for rid, answer, blob, day in rows:
        if not blob or len(blob) != q.nbytes:
            continue
        sim = float(np.dot(np.frombuffer(blob, dtype=np.float32), q))
        if sim > best_sim:
            best, best_sim = {"id": rid, "answer": answer, "day": day}, sim
    return {**best, "score": round(best_sim, 3)} if best and best_sim >= MATCH_SIMILARITY else None
