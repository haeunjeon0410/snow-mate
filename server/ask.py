"""질문 하나를 처리한다: 시점 근처 맥락 검색 → 근거가 있으면 답변, 없으면 교수자에게 보낼 질문 초안."""
import re
import time

from . import config, corpus, gateway, privacy
from .retrieve import retrieve

SYSTEM = (
    "너는 대학 강의 조교다. 아래 [근거]에 있는 내용만 근거로 학생의 질문에 한국어로 답한다.\n"
    "- 근거로 쓴 발췌의 번호를 문장 끝에 [S1]처럼 표시한다.\n"
    "- 근거에 없는 내용은 지어내지 말고 '강의에서 확인되지 않았어요'라고 말한다.\n"
    "- 쉬운 말로 짧게(5문장 이내) 설명한다.\n"
    "- 마크다운 서식(**, #, 목록 기호)은 쓰지 않고 평범한 문장으로만 쓴다."
)


INSUFFICIENT = "강의에서 이 질문의 근거를 찾지 못했어요. 교수님께 질문을 보내 볼까요?"
NOT_FOUND = "확인되지 않았"


def fmt(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def label(h: dict) -> str:
    return f"{h['page']}쪽" if h["kind"] == "slide" else fmt(h["start"])


def draft_question(question: str, t: float) -> str:
    return f"교수님, 강의 {fmt(t)} 부근을 듣다가 질문이 생겼습니다.\n{question}"


def ask(video_id: str, t: float, question: str, *, embedder=None, llm=None, guard=None, db_path=None) -> dict:
    result, best = _answer(video_id, t, question, embedder, llm, db_path)
    _record(video_id, t, question, result, best, guard, db_path)
    return result


def _record(video_id, t, question, result, best, guard, db_path) -> None:
    """질문 기록은 답변을 막지 않는다. 마스킹을 거친 글만 저장한다 (spec 7)."""
    try:
        masked = privacy.mask_question(question, guard)
        corpus.log_question(video_id, t, masked["text"], "insufficient" if result["insufficient"] else "answered",
                            best, time.strftime("%Y-%m-%d"), db_path)
    except Exception:
        pass


def _answer(video_id, t, question, embedder, llm, db_path):
    embedder = embedder or gateway.embed          # 호출 시점에 찾는다 (테스트에서 바꿔 끼우기 쉽게)
    llm = llm or gateway.chat
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise LookupError(video_id)
    chunks, mat = loaded
    qvec = embedder([question])[0]
    r = retrieve(chunks, mat, qvec, t)

    if r["best"] < config.MIN_SIMILARITY:
        return ({"insufficient": True, "answer": INSUFFICIENT,
                 "draft": draft_question(question, t), "sources": []}, r["best"])

    hits = r["hits"]
    where = lambda h: f"슬라이드 {h['page']}쪽" if h["kind"] == "slide" else f"교수님 설명 {fmt(h['start'])}~{fmt(h['end'])}"
    excerpt = "\n".join(f"[S{i}] ({where(h)}) {h['text']}" for i, h in enumerate(hits, 1))
    user = f"[근거]\n{excerpt}\n\n[질문] (학생이 강의 {fmt(t)} 부근에서 질문함)\n{question}"
    text = llm([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])

    cited = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", text) if 1 <= int(n) <= len(hits)})
    if not cited and NOT_FOUND in text:      # 근거 없다고 답하고 인용도 없으면 거절과 같다: 교수님께 보낼 질문 초안을 준다
        return ({"insufficient": True, "answer": INSUFFICIENT, "draft": draft_question(question, t), "sources": []}, r["best"])
    sources = [{"id": n, "kind": hits[n - 1]["kind"], "label": label(hits[n - 1]), "start": hits[n - 1]["start"],
                "page": hits[n - 1]["page"], "text": hits[n - 1]["text"][:160]} for n in cited]
    return {"insufficient": False, "answer": text, "sources": sources, "cited": bool(cited)}, r["best"]
