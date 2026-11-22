"""AI 답이 근거에 충실한지 모델이 한 번 더 보고, 엇갈릴 때만 교수자 화면의 「확인 필요」에 올린다 (T62, ADR-0016).
- 모든 답을 판정하지 않는다(크레딧): ① 근거 밖 낱말로 문장이 빠진 답 ② 근거 유사도가 낮은 답 ③ 무작위 소수에만 다른 계열 모델 둘을 쓴다.
- 둘 다 「근거에 있음」이면 통과(ok), 그 밖에는 교수자에게 올린다(needs_check). 교수자는 「맞아요」「틀렸어요」만 누른다. 안 눌러도 된다.
- 「틀렸어요」가 눌린 질문은 같은 영상에서 같은 질문(글이 같거나 임베딩이 매우 가까운 표현)이 오면 그 답을 다시 쓰지 않는다. 「맞아요」가 눌린 질문은 다시 올리지 않는다.
판정은 학생의 답을 기다리게 하지 않도록 백그라운드에서 한다. 질문 글은 가린 것만 저장한다(spec 7)."""
import json
import logging
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import config, corpus, gateway, privacy

_log = logging.getLogger("snowmate.review")
LOW_SIM_MARGIN = 0.10                 # 근거 부족 기준(MIN_SIMILARITY)보다 이만큼 이내로 높은 답은 약한 근거로 본다
SAMPLE_RATE = 0.05                    # 위에 해당하지 않는 답 중 무작위로 판정하는 비율
MAX_QUEUE = 3                         # 교수자 화면에 한 번에 올리는 최대 개수
MAX_JOBS_PER_HOUR = 40                # 판정(모델 둘, 한 번에 약 0.7크레딧)은 한 시간에 이만큼까지만: 누가 질문을 쏟아내도 판정 비용이 한없이 늘지 않게
_stamps = []
SAME_QUESTION_SIM = 0.92              # 이 이상이면 「틀렸어요」가 눌린 질문과 같은 질문으로 본다. 같은 뜻 10쌍은 0.72~0.95, 다른 것을 묻는 10쌍은 0.61~0.89라서 다른 질문을 막지 않는 쪽으로 높게 뒀다 (eval/question_match.py, 표본 작음)
MAX_SOURCE_CHARS = 1500
_pool = ThreadPoolExecutor(max_workers=2)

SYSTEM = ("너는 AI 답변 검증자다. [답변]의 주장들이 [근거] 안에 실제로 있는지만 판단한다. 근거에 없는 내용을 사실처럼 말하면 unsupported다. "
          "'확인되지 않았어요'처럼 근거 없음을 밝힌 문장은 문제가 아니다. "
          "답은 JSON 한 줄로만: {\"verdict\": \"supported\"|\"partly\"|\"unsupported\", \"unsupported_claims\": [\"근거에 없는 주장\", ...]}.")


def wanted(best: float, dropped: list, rand=random.random) -> str | None:
    """이 답을 모델에게 판정시킬 이유. 이유가 없으면 None (대부분의 답)."""
    if dropped:
        return "dropped"
    if best < config.MIN_SIMILARITY + LOW_SIM_MARGIN:
        return "weak"
    if rand() < SAMPLE_RATE:
        return "sample"
    return None


def _ask(model, answer: str, evidence: str) -> str:
    try:
        out = gateway.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"[근거]\n{evidence}\n\n[답변]\n{answer}"}], max_tokens=400, model=model)
        m = re.search(r"\{.*\}", out, re.S)
        v = json.loads(m.group(0)).get("verdict") if m else None
    except Exception:
        return "error"
    return v if v in ("supported", "partly", "unsupported") else "error"


def judge(answer: str, evidence: str, models=None, ask=None) -> list[str]:
    ask = ask or _ask
    return [ask(m, answer, evidence) for m in (models or config.REVIEW_MODELS)]


def decide(verdicts: list[str]) -> str:
    """응답이 온 판정만 본다(게이트웨이 오류는 근거가 아니다). 하나라도 「근거에 없음」이거나 모두 「일부만 근거 있음」이면 교수자에게 올리고(needs_check), 판정이 하나도 없으면 건너뛴다(skipped).
    한 모델만 「일부만」이라고 한 것은 올리지 않는다: 같은 답에 판정 모델 둘이 자주 다르게 말해서(F75) 올리면 교수자가 너무 자주 불려 온다."""
    got = [v for v in verdicts if v != "error"]
    if not got:
        return "skipped"
    if any(v == "unsupported" for v in got) or all(v == "partly" for v in got):
        return "needs_check"
    return "ok"


def source_label(h: dict) -> str:
    """교수자 확인 카드의 근거 이름: 「강의 41:12~42:10」 또는 「슬라이드 7쪽」 (다른 주차 자료는 앞에 주차)."""
    def mmss(x):
        x = int(x)
        return f"{x // 60}:{x % 60:02d}"
    if h.get("kind") == "qa":
        return "교수님 Q&A 답변"
    base = f"슬라이드 {h['page']}쪽" if h.get("kind") == "slide" else f"강의 {mmss(h['start'])}~{mmss(h['end'])}"
    return f"{h['week']}주차 {base}" if h.get("week") is not None else base


def _norm(q: str) -> str:
    return re.sub(r"\s+", " ", (q or "").strip().lower())


def run(video_id, t, question, answer, sources, reason, db_path=None, ask=None) -> str:
    """판정하고 저장한다. 반환: 저장된 상태. sources: [{label, text}] (인용한 근거)."""
    evidence = "\n\n".join(f"[S{i}] {s['text'][:MAX_SOURCE_CHARS]}" for i, s in enumerate(sources, 1))
    verdicts = judge(answer, evidence, ask=ask)
    status = decide(verdicts)
    if status == "needs_check" and is_confirmed(video_id, question, db_path):
        status = "ok"                                              # 교수자가 이미 「맞아요」라고 한 질문은 다시 부르지 않는다
    with corpus.connect(db_path) as con:
        con.execute("INSERT INTO reviews(video_id, t, question, answer, sources, verdicts, status, reason, day) VALUES (?,?,?,?,?,?,?,?,?)",
                    (video_id, t, question, answer, json.dumps(sources, ensure_ascii=False), json.dumps(verdicts), status, reason, time.strftime("%Y-%m-%d")))
    return status


def consider(video_id, t, question, out, hits, best, dropped, db_path=None, rand=random.random) -> None:
    """답이 나간 뒤 부른다. 판정할 이유가 있으면 백그라운드에서 판정한다. 평가·시험 중에는 하지 않는다 (크레딧)."""
    if db_path is not None or os.environ.get("SNOWMATE_NO_RECORD") or os.environ.get("SNOWMATE_NO_WARM"):
        return
    if out.get("insufficient") or not out.get("sources"):
        return
    reason = wanted(best, dropped, rand)
    if not reason:
        return
    now = time.monotonic()
    _stamps[:] = [x for x in _stamps if now - x < 3600]
    if len(_stamps) >= MAX_JOBS_PER_HOUR:
        return
    _stamps.append(now)
    masked = privacy.mask_question(question)["text"]
    if not masked:
        return                                                    # 가릴 수 없는 질문은 저장하지 않는다
    sources = [{"label": source_label(hits[s["id"] - 1]), "text": hits[s["id"] - 1]["text"]} for s in out["sources"] if 1 <= s["id"] <= len(hits)]

    def job():
        try:
            run(video_id, t, masked, out["answer"], sources, reason)
        except Exception:
            _log.exception("답 판정에 실패했어요")
    _pool.submit(job)


def student_down(video_id, t, question, answer, sources, db_path=None) -> bool:
    """학생이 「도움 안 됐어요」를 누른 답. 한 번은 기록만 하고(`down_once`), 같은 질문에 두 번째 「도움 안 됐어요」가 오면 교수자 「확인 필요」에 올린다: 한 사람의 취향이나 실수로 목록이 길어지지 않게(11/22).
    질문은 가린 글만 저장하고(못 가리면 올리지 않는다), 이미 대기 중인 같은 질문이나 교수자가 「맞아요」라고 한 질문은 다시 올리지 않는다. 올라가면 True."""
    masked = privacy.mask_question(question)["text"]
    if not masked:
        return False
    if is_confirmed(video_id, masked, db_path):
        return False
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, question, status FROM reviews WHERE video_id=? AND status IN ('needs_check','down_once')", (video_id,)).fetchall()
        same = [r for r in rows if _norm(r[1]) == _norm(masked)]
        if any(r[2] == "needs_check" for r in same):
            return False
        if same:                                                                   # 두 번째 「도움 안 됐어요」: 이제 올린다
            con.execute("UPDATE reviews SET status='needs_check', t=?, answer=?, sources=? WHERE id=?", (t, answer[:1500], json.dumps(sources[:6], ensure_ascii=False), same[0][0]))
            return True
        con.execute("INSERT INTO reviews(video_id, t, question, answer, sources, verdicts, status, reason, day) VALUES (?,?,?,?,?,?,?,?,?)",
                    (video_id, t, masked, answer[:1500], json.dumps(sources[:6], ensure_ascii=False), json.dumps(["student_down"]), "down_once", "student", time.strftime("%Y-%m-%d")))
    return False


def pending(video_id: str, db_path=None, limit: int = MAX_QUEUE) -> dict:
    """교수자가 볼 「확인 필요」: 같은 질문은 하나로 묶고 최신 limit개. {count, items}."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, t, question, answer, sources FROM reviews WHERE video_id=? AND status='needs_check' ORDER BY id DESC", (video_id,)).fetchall()
    seen, items = set(), []
    for rid, t, q, a, src in rows:
        k = _norm(q)
        if k in seen:
            continue
        seen.add(k)
        items.append({"id": rid, "t": t, "question": q, "answer": a, "sources": json.loads(src)})
    return {"count": len(items), "items": items[:limit]}


def resolve(review_id: int, verdict: str, db_path=None, embedder=None) -> bool:
    """교수자의 판정: ok(맞아요) 또는 wrong(틀렸어요). 같은 질문의 대기 항목도 함께 닫는다. 틀렸어요면 질문 임베딩도 저장한다(같은 뜻의 다른 표현을 막으려고. 임베딩이 실패해도 글이 같은 질문은 막힌다)."""
    status = {"ok": "confirmed", "wrong": "rejected"}.get(verdict)
    if not status:
        raise ValueError("verdict는 ok 또는 wrong")
    with corpus.connect(db_path) as con:
        row = con.execute("SELECT video_id, question FROM reviews WHERE id=?", (review_id,)).fetchone()
    if not row:
        return False
    blob = None
    if status == "rejected":
        try:
            blob = np.asarray((embedder or gateway.embed)([row[1]])[0], dtype=np.float32).tobytes()
        except Exception:
            _log.exception("틀린 질문의 임베딩을 만들지 못했어요 (글이 같은 질문만 막힙니다)")
    with corpus.connect(db_path) as con:
        for rid, q in con.execute("SELECT id, question FROM reviews WHERE video_id=? AND status='needs_check'", (row[0],)).fetchall():
            if _norm(q) == _norm(row[1]):
                con.execute("UPDATE reviews SET status=?, qvec=? WHERE id=?", (status, blob, rid))
        con.execute("UPDATE reviews SET status=?, qvec=? WHERE id=?", (status, blob, review_id))
    return True


def is_confirmed(video_id: str, question: str, db_path=None) -> bool:
    """교수자가 「맞아요」라고 한 질문인가 (글이 같은 질문만 본다)."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT question FROM reviews WHERE video_id=? AND status='confirmed'", (video_id,)).fetchall()
    key = _norm(question)
    return any(_norm(r[0]) == key for r in rows)


def is_rejected(video_id: str, question: str, db_path=None, qvec=None) -> bool:
    """교수자가 「틀렸어요」라고 한 질문인가 (그 영상에서 같은 질문이 오면 같은 답을 다시 쓰지 않는다). 글이 같거나, qvec가 있으면 임베딩이 SAME_QUESTION_SIM 이상으로 가까운 것도 같은 질문이다."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT question, qvec FROM reviews WHERE video_id=? AND status='rejected'", (video_id,)).fetchall()
    key = _norm(question)
    if any(_norm(r[0]) == key for r in rows):
        return True
    if qvec is None:
        return False
    q = np.asarray(qvec, dtype=np.float32)
    for _, blob in rows:
        if blob and len(blob) == q.nbytes and float(np.dot(np.frombuffer(blob, dtype=np.float32), q)) >= SAME_QUESTION_SIM:
            return True
    return False
