"""AI 답이 근거에 충실한지 모델이 한 번 더 보고, 엇갈릴 때만 교수자 화면의 「확인 필요」에 올린다 (T62, ADR-0016).
- 근거를 인용한 답은 모두 판정한다(ADR-0064). 첫 모델(답을 쓴 GPT 계열과 다른 계열)이 「근거에 있음」이면 거기서 끝나고, 의심할 때만 또 다른 계열의 둘째 모델이 본다.
- 두 모델이 모두 「근거에 없음·일부만」이라고 할 때만 교수자에게 올린다(needs_check). 교수자 화면에는 서로 다른 회사의 모델 둘이 동의한 답만 간다. 교수자는 「맞아요」「틀렸어요」만 누른다. 안 눌러도 된다.
- 「틀렸어요」가 눌린 질문은 같은 영상에서 같은 질문(글이 같거나 임베딩이 매우 가까운 표현)이 오면 그 답을 다시 쓰지 않는다. 「맞아요」가 눌린 질문은 다시 올리지 않는다.
판정은 학생의 답을 기다리게 하지 않도록 백그라운드에서 한다. 질문 글은 가린 것만 저장한다(spec 7)."""
import json
import logging
import os
import random
import re
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import config, corpus, gateway, privacy, tidy

_log = logging.getLogger("snowmate.review")
LOW_SIM_MARGIN = 0.10                 # 근거 부족 기준(MIN_SIMILARITY)보다 이만큼 이내로 높은 답은 약한 근거로 본다 (판정 이유 기록용)
MAX_QUEUE = 3                         # 교수자 화면에 한 번에 올리는 최대 개수
MAX_JOBS_PER_HOUR = 300               # 판정(대부분 첫 모델 한 번, 답 하나 약 0.21크레딧, F166)은 한 시간에 이만큼까지만: 누가 질문을 쏟아내도 판정 비용이 한없이 늘지 않게 (약 65크레딧/시간)
_stamps = []
_stamps_lock = threading.Lock()
SAME_QUESTION_SIM = config.SAME_QUESTION_SIM              # 이 이상이면 「틀렸어요」가 눌린 질문과 같은 질문으로 본다 (근거는 config)
MAX_SOURCE_CHARS = 1500
_pool = ThreadPoolExecutor(max_workers=2)

SYSTEM = ("너는 AI 답변 검증자다. [답변]의 주장들이 [근거] 안에 실제로 있는지만 판단한다. 근거에 없는 내용을 사실처럼 말하면 unsupported다. "
          "'확인되지 않았어요'처럼 근거 없음을 밝힌 문장은 문제가 아니다. "
          "답은 JSON 한 줄로만: {\"verdict\": \"supported\"|\"partly\"|\"unsupported\", \"unsupported_claims\": [\"근거에 없는 주장\", ...]}.")


def wanted(best: float, dropped: list, rand=random.random) -> str:
    """이 답을 판정하는 이유(기록용). 근거를 인용한 답은 모두 판정한다(ADR-0064): 예전에는 문장이 빠졌거나 근거가 약한 답과 무작위 5%만 봐서,
    숫자·영문 없이 한글 서술만 틀린 답은 대부분 판정에 가지 않았다(F165). rand는 예전 호출과 맞추려고 남긴다."""
    if dropped:
        return "dropped"
    if best < config.MIN_SIMILARITY + LOW_SIM_MARGIN:
        return "weak"
    return "all"


def _ask(model, answer: str, evidence: str) -> str:
    try:
        out = gateway.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"[근거]\n{evidence}\n\n[답변]\n{answer}"}], max_tokens=400, model=model)
        m = re.search(r"\{.*\}", out, re.S)
        v = json.loads(m.group(0)).get("verdict") if m else None
    except Exception:
        return "error"
    return v if v in ("supported", "partly", "unsupported") else "error"


def judge(answer: str, evidence: str, models=None, ask=None) -> list[str]:
    """첫 모델이 「근거에 있음」이거나 응답을 못 받으면 거기서 끝난다(대부분의 답, 크레딧). 의심할 때만 둘째 모델이 교차 검증한다."""
    ask = ask or _ask
    models = models or config.REVIEW_MODELS
    out = [ask(models[0], answer, evidence)]
    if out[0] in ("partly", "unsupported"):
        out += [ask(m, answer, evidence) for m in models[1:]]
    return out


def decide(verdicts: list[str]) -> str:
    """교차 검증(ADR-0064): 응답이 온 판정이 모두 「근거에 없음·일부만」이고 둘 이상일 때만 교수자에게 올린다(needs_check).
    첫 모델이 「근거에 있음」이면 ok. 판정이 하나뿐이면(둘째 모델이 응답을 못 줌, 또는 모델을 하나만 설정) 「근거에 없음」일 때만 올린다. 판정이 하나도 없으면 건너뛴다(skipped).
    예전 규칙(하나라도 「근거에 없음」이거나 모두 「일부만」)은 5% 답에만 쓰던 것이다."""
    got = [v for v in verdicts if v != "error"]
    if not got:
        return "skipped"
    flagged = [v in ("partly", "unsupported") for v in got]
    if not flagged[0]:
        return "ok"
    if len(got) == 1:
        return "needs_check" if got[0] == "unsupported" else "ok"
    return "needs_check" if all(flagged) else "ok"


def source_label(h: dict) -> str:
    """교수자 확인 카드의 근거 이름: 「강의 41:12~42:10」 또는 「슬라이드 7쪽」 (다른 주차 자료는 앞에 주차)."""
    def mmss(x):
        x = int(x)
        return f"{x // 60}:{x % 60:02d}"
    if h.get("kind") == "qa":
        return "교수님 Q&A 답변"
    if h.get("kind") == "supplement":                              # 교수자가 올린 보충 자료 (시점·쪽이 없다)
        return f"{h['week']}주차 보충 자료" if h.get("week") is not None else "보충 자료"
    if h.get("kind") != "slide" and h.get("start") is None:
        return "근거"
    base = f"슬라이드 {h['page']}쪽" if h.get("kind") == "slide" else f"강의 {mmss(h['start'])}" + (f"~{mmss(h['end'])}" if h.get("end") is not None else "")      # 답 결과의 근거(시연 도구)에는 끝 시각이 없다
    return f"{h['week']}주차 {base}" if h.get("week") is not None else base


def _norm(q: str) -> str:
    return re.sub(r"\s+", " ", (q or "").strip().lower())


def renumber(answer: str, ids: list[int]) -> str:
    """답의 [S번호]를 판정에 주는 근거 번호에 맞춘다. 판정에는 인용한 근거만 1부터 다시 세어 주는데(run), 답에 원래 번호([S6], [S7])가 남아 있으면
    판정 모델이 「인용한 [S6]이 근거에 없다」며 맞는 답을 「근거에 없음」으로 봤다(실제로 걸린 답 2개를 3회씩: 어긋난 번호 6회 중 5회 근거에 없음·1회 일부만, 맞춘 번호 6회 모두 근거에 있음, F126).
    ids: 근거로 주는 순서대로의 원래 번호. 거기에 없는 번호는 뺀다."""
    order = {n: i for i, n in enumerate(ids, 1)}
    return re.sub(r"\s*\[S(\d+)\]", lambda m: f"{m.group(0)[:m.start(1) - m.start(0) - 2]}[S{order[int(m.group(1))]}]" if int(m.group(1)) in order else "", answer)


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
    with _stamps_lock:                                            # 여러 질문이 동시에 끝나도 시간당 상한을 넘지 않게
        _stamps[:] = [x for x in _stamps if now - x < 3600]
        if len(_stamps) >= MAX_JOBS_PER_HOUR:
            return
        _stamps.append(now)
    ids = [s["id"] for s in out["sources"] if 1 <= s["id"] <= len(hits)]
    cited = [hits[i - 1] for i in ids]

    def job():                                                    # 가리기(/guard 왕복)와 근거 이름 짓기도 여기서: 학생의 답(done)을 기다리게 하거나 깨뜨리지 않는다
        try:
            masked = privacy.mask_question(question)["text"]
            if not masked:
                return                                            # 가릴 수 없는 질문은 저장하지 않는다
            sources = [{"label": source_label(h), "text": h["text"]} for h in cited]
            run(video_id, t, masked, privacy.mask_local(renumber(out["answer"], ids)), sources, reason)      # 답이 질문의 이름·번호를 되풀이했을 수 있다: 교수자에게 보이는 저장본은 가린다. 인용 번호는 근거 순서에 맞춘다
        except Exception:
            _log.exception("답 판정에 실패했어요")
    _pool.submit(job)


def pending(video_id: str, db_path=None, limit: int = MAX_QUEUE) -> dict:
    """교수자가 볼 「확인 필요」: 같은 질문은 하나로 묶고 최신 limit개. {count, items}."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, t, question, answer, sources FROM reviews WHERE video_id=? AND status='needs_check'" + corpus._real(con) + " ORDER BY id DESC", (video_id,)).fetchall()
    seen, items = set(), []
    for rid, t, q, a, src in rows:
        k = _norm(q)
        if k in seen:
            continue
        seen.add(k)
        items.append({"id": rid, "t": t, "question": q, "answer": a, "sources": json.loads(src)})
    count, items = len(items), items[:limit]
    if db_path is None:                                                        # 교수자 화면에는 정돈한 질문 문장을 보인다(저장된 질문은 그대로, server/tidy.py). 시험은 모델을 부르지 않는다
        m = tidy.tidy_many([it["question"] for it in items if it["question"]])
        for it in items:
            it["question"] = m.get(it["question"], it["question"])
    return {"count": count, "items": items}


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
