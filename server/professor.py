"""교수님 답변 한 번으로 모두에게 (R19): 교수자가 Q&A에 남긴 질문에 답을 적어 두면, 같은 강좌에서 같은 뜻의 질문이 오면 AI 대신 그 답을 「교수님 답변」으로 바로 보여 준다.
AI의 한계(강의에 없는 질문)를 교수님이 메우고, 다음 학생은 기다리지 않아도 되며 모델 호출도 들지 않는다.
같은 뜻 판별은 질문 임베딩의 유사도가 높을 때만 한다(다른 질문에 교수님 답이 붙으면 해가 크므로 엄격하게). 답은 교수자 화면에서만 쓰고 지울 수 있다.
SNOWBOARD Q&A 게시판에 달린 교수님의 답을 읽어 오는 방법은 확인하지 못했다(교수자 계정이 없고 이 강좌 게시판에는 글이 없었다, plan.md): 그래서 답은 교수자 화면에서 적는다."""
import re
import time

import numpy as np

from . import corpus, privacy

MATCH_SIMILARITY = 0.93          # 같은 뜻으로 보는 질문 임베딩 유사도. 같은 뜻 10쌍이 0.72~0.95, 다른 질문 10쌍이 0.61~0.89였으므로(eval/question_match.py) 다른 질문을 막는 쪽으로 높게 둔다
MAX_ANSWER_CHARS = 1500


def add(video_id: str, question: str, answer: str, qvec, forward_id: int | None = None, path=None, *, source: str = "dashboard", course: str | None = None, avec=None, day: str | None = None) -> int:
    """교수님 답변을 저장한다. 같은 영상·같은 질문(forward_id)의 이전 답은 바꾼다. 개인정보 모양은 가린다."""
    answer = privacy.apply_rules(answer.strip())[:MAX_ANSWER_CHARS].strip()
    if not answer:
        raise ValueError("답이 비었어요")
    meta = {"course": course} if course else corpus.get_meta(video_id, path)
    blob = np.asarray(qvec, dtype=np.float32).tobytes()
    with corpus.connect(path) as con:
        if forward_id is not None:
            con.execute("DELETE FROM prof_answers WHERE video_id=? AND forward_id=?", (video_id, forward_id))
        cur = con.execute("INSERT INTO prof_answers(video_id, course, forward_id, question, answer, qvec, day, source, avec) VALUES (?,?,?,?,?,?,?,?,?)",
                          (video_id, meta["course"], forward_id, question[:500], answer, blob, day or time.strftime("%Y-%m-%d"), source,
                           np.asarray(avec, dtype=np.float32).tobytes() if avec is not None else None))
        return cur.lastrowid


def remove(answer_id: int, path=None) -> bool:
    forget_board_answer(answer_id, path)
    with corpus.connect(path) as con:
        return con.execute("DELETE FROM prof_answers WHERE id=?", (answer_id,)).rowcount > 0


def list_for(video_id: str, path=None) -> list[dict]:
    with corpus.connect(path) as con:
        rows = con.execute("SELECT id, forward_id, question, answer, day, source FROM prof_answers WHERE video_id=? OR course=(SELECT course FROM videos WHERE id=?) ORDER BY id DESC", (video_id, video_id)).fetchall()
    return [{"id": r[0], "forward_id": r[1], "question": r[2], "answer": r[3], "day": r[4], "source": r[5]} for r in rows]


def lookup(video_id: str, qvec, path=None) -> dict | None:
    """이 영상의 강좌(강좌 정보가 없으면 이 영상)에 적어 둔 교수님 답변 중 질문과 같은 뜻인 것. 없으면 None."""
    meta = corpus.get_meta(video_id, path)
    with corpus.connect(path) as con:
        if meta["course"]:
            rows = con.execute("SELECT id, answer, qvec, day, source FROM prof_answers WHERE course=?", (meta["course"],)).fetchall()
        else:
            rows = con.execute("SELECT id, answer, qvec, day, source FROM prof_answers WHERE video_id=?", (video_id,)).fetchall()
    q = np.asarray(qvec, dtype=np.float32)
    best, best_sim = None, 0.0
    for rid, answer, blob, day, source in rows:
        if not blob or len(blob) != q.nbytes:
            continue
        sim = float(np.dot(np.frombuffer(blob, dtype=np.float32), q))
        if sim > best_sim:
            best, best_sim = {"id": rid, "answer": answer, "day": day, "source": source}, sim
    return {**best, "score": round(best_sim, 3)} if best and best_sim >= MATCH_SIMILARITY else None


RELATED_MIN_SIMILARITY = 0.60          # 게시판 Q&A를 AI의 근거로 올리는 기준: 「질문+답」 문서와 질문의 유사도. 관련 있는 질문 0.62~0.78, 관련 없는 질문은 최대 0.60이었다(실제 임베딩, 소표본). 맞는지는 모델이 근거를 읽고 정한다
RELATED_MAX = 2


def related(video_id: str, qvec, path=None) -> list[dict]:
    """게시판에서 가져온 교수님 Q&A 중 질문과 관련 있어 보이는 것(최대 2개)을 AI의 근거 형태({kind: "qa", text, score, day})로 돌려준다. 같은 뜻의 질문이 아니어도 답이 도움이 될 수 있어서, 그대로 보여 주지 않고 근거로만 쓴다."""
    meta = corpus.get_meta(video_id, path)
    if not meta["course"]:
        return []
    with corpus.connect(path) as con:
        rows = con.execute("SELECT question, answer, avec, day FROM prof_answers WHERE course=? AND avec IS NOT NULL", (meta["course"],)).fetchall()
    q = np.asarray(qvec, dtype=np.float32)
    scored = []
    for question, answer, blob, day in rows:
        if len(blob) != q.nbytes:
            continue
        sim = float(np.dot(np.frombuffer(blob, dtype=np.float32), q))
        if sim >= RELATED_MIN_SIMILARITY:
            scored.append({"kind": "qa", "start": None, "end": None, "page": None, "text": f"질문: {question}\n교수님 답: {answer}", "score": sim, "day": day})
    return sorted(scored, key=lambda h: -h["score"])[:RELATED_MAX]


# ---------------------------------------------------------------------------------------------------------------- Q&A 게시판에서 가져온 교수님 답
# 학생의 브라우저가 학생의 로그인으로 Q&A 게시판을 읽어(extension/collect.js) 교수님이 단 답과 그 질문을 서버로 보낸다. 서버는 SNOWBOARD에 로그인하지 않아 진짜 교수님 글인지 직접 확인할 수 없으므로:
# ① 내 PC에서 온 것(시연·개발)은 바로 켜지만, 터널로 온 것은 서로 다른 두 설치(reporter)가 같은 내용을 알려야 켠다(한 사람이 거짓 답을 올리지 못하게).
# ② 학생 이름과 개인정보 모양은 가리고, 개인 사정에 관한 문의(출결, 성적, 첨부 파일이 있는 글)는 받지 않는다.
# ③ 켜진 답은 교수자 화면에 「게시판에서 가져옴」으로 보이고 교수자가 지울 수 있다(지운 것은 다시 가져오지 않는다).
import hashlib
import json

PERSONAL = re.compile(r"출결|출석|결석|공결|병결|성적|점수|학점|이의\s*신청|학번|휴학|환불|장학|등록금|제\s*경우")
MIN_CHARS = 8
CONFIRMATIONS = 2


def is_personal(question: str, answer: str = "") -> bool:
    """개인 사정에 관한 문의인가 (그 답을 다른 학생에게 보이면 안 된다)."""
    return bool(PERSONAL.search(question) or PERSONAL.search(answer))


def clean_answer(text: str) -> str:
    return privacy.mask_transcript(privacy.apply_rules(" ".join(text.split()))).strip()[:MAX_ANSWER_CHARS]


def clean_question(text: str) -> str:
    return privacy.apply_rules(" ".join(text.split())).strip()[:500]


def ingest(course: str, video_id: str, reporter: str, items: list[dict], *, local: bool, embedder, path=None) -> dict:
    """게시판에서 읽은 [{question, answer}]를 받는다. 반환: {accepted, live, skipped}. 켜질 때만 임베딩을 만든다(실패하면 아무것도 저장하지 않고 예외를 올려 다음에 다시 받게 한다)."""
    accepted = live = skipped = 0
    for it in items:
        q, a = clean_question(it["question"]), clean_answer(it["answer"])
        if len(q) < MIN_CHARS or len(a) < MIN_CHARS or is_personal(q, a):
            skipped += 1
            continue
        h = hashlib.sha1(f"{course}|{q}|{a}".encode("utf-8")).hexdigest()
        with corpus.connect(path) as con:
            row = con.execute("SELECT reporters, status FROM qa_items WHERE hash=?", (h,)).fetchone()
        if row and row[1] in ("live", "removed"):
            skipped += 1
            continue
        reporters = set(json.loads(row[0])) if row else set()
        reporters.add(reporter)
        go_live = local or len(reporters) >= CONFIRMATIONS
        aid = add(video_id, q, a, embedder([q])[0], path=path, source="board", course=course, day=it.get("day"), avec=embedder([f"{q}\n{a}"[:1800]])[0]) if go_live else None
        with corpus.connect(path) as con:
            if not row:
                con.execute("INSERT INTO qa_items(hash, course, video_id, question, answer, reporters, status, answer_id, day) VALUES (?,?,?,?,?,?,?,?,?)",
                            (h, course, video_id, q, a, json.dumps(sorted(reporters)), "live" if go_live else "pending", aid, time.strftime("%Y-%m-%d")))
            else:
                con.execute("UPDATE qa_items SET reporters=?, status=?, answer_id=? WHERE hash=?", (json.dumps(sorted(reporters)), "live" if go_live else "pending", aid, h))
        accepted += 1
        live += 1 if go_live else 0
    return {"accepted": accepted, "live": live, "skipped": skipped}


def forget_board_answer(answer_id: int, path=None) -> None:
    """교수자가 지운 게시판 답은 다시 가져오지 않게 표시한다."""
    with corpus.connect(path) as con:
        con.execute("UPDATE qa_items SET status='removed' WHERE answer_id=?", (answer_id,))


def backfill_avec(embedder, path=None) -> int:
    """「질문+답」 임베딩이 없는 게시판 답(이 기능 전에 가져온 것)에 만든다. 서버를 켤 때 한 번."""
    with corpus.connect(path) as con:
        rows = con.execute("SELECT id, question, answer FROM prof_answers WHERE source='board' AND avec IS NULL").fetchall()
    for rid, q, a in rows:
        blob = np.asarray(embedder([f"{q}\n{a}"[:1800]])[0], dtype=np.float32).tobytes()
        with corpus.connect(path) as con:
            con.execute("UPDATE prof_answers SET avec=? WHERE id=?", (blob, rid))
    return len(rows)
