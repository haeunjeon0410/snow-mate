"""질문 하나를 처리한다: 시점 근처 맥락 검색 → 근거가 있으면 답변, 없으면 교수자에게 보낼 질문 초안."""
import logging
import os
import re
import time
from collections import OrderedDict

from . import config, corpus, gateway, privacy, review, slides, verify
from . import route as route_mod
from .retrieve import retrieve

SYSTEM = (
    "너는 대학 강의 조교다. 아래 [근거]에 있는 내용만 근거로 학생의 질문에 한국어로 답한다.\n"
    "- 근거로 쓴 발췌의 번호를 문장 끝에 [S1]처럼 표시한다.\n"
    "- 근거가 질문에 전혀 답하지 못하면 다른 말은 덧붙이지 말고 '강의에서 확인되지 않았어요' 한 문장만 쓴다 (비슷한 다른 내용을 대신 설명하지 않는다).\n"
    "- 질문의 일부에만 답할 수 있으면 답할 수 있는 부분만 쓰고, 근거에 없는 내용은 지어내지 않는다.\n"
    "- 근거는 교수님 설명(영상)과 강의자료(교재 쪽) 두 종류다. 강의자료에 질문의 답이 되는 쪽이 있으면 반드시 그 쪽을 하나 이상 인용하고(교수님 설명만 인용하지 않는다), 교수님 설명이 같은 내용을 보충하면 함께 인용한다. 정의·수식·표는 강의자료의 쪽을 먼저 든다.\n"
    "- 쉬운 말로 짧게(5문장 이내) 설명한다.\n"
    "- 마크다운 서식(**, #, 목록 기호)은 쓰지 않고 평범한 문장으로만 쓴다."
)


INSUFFICIENT = "강의에서 이 질문의 근거를 찾지 못했어요. 교수님께 질문을 보내 볼까요?"
NOT_FOUND = "확인되지 않았"
VAGUE_MAX_CHARS = 15        # 이보다 짧은 새 질문("더 자세히 말해줘")은 직전 질문과 이어서 찾는다

# 꼬리 질문 (spec 11.1). 직전 질문·답을 클라이언트가 보내 주고, 서버는 대화를 저장하지 않는다.
MODES = {
    "easier": "직전 답을 더 쉽게 다시 설명한다. 전문 용어는 일상의 말로 풀어 쓴다.",
    "example": "직전 답의 핵심을 이해하기 쉬운 예 하나로 설명한다. 근거에 예가 있으면 그것을 쓰고, 없으면 일상의 간단한 예를 들되 먼저 '강의 밖의 예시예요'라고 밝힌다.",
    "steps": "직전 답을 순서대로 한 단계씩 나누어 설명한다. '첫째, 둘째, ...'처럼 문장으로 쓴다.",
    "detail": "직전 답을 근거 안의 내용으로 더 자세히 설명한다. 같은 말을 되풀이하지 말고 빠진 단계나 이유를 채운다.",
    "prior": "이 내용을 이해하려면 먼저 알아야 할 앞 개념을 근거에서 1~3개 찾아 각각 한 문장으로 설명하고, 어떻게 이어지는지 말한다.",
}
REFIND = "refind"        # 모델 없이 이 내용이 나온 곳(쪽, 시점)만 다시 보여 준다
REFIND_MAX = 3
MAX_TURNS = 2
MAX_TURN_CHARS = 1500


_log = logging.getLogger("snowmate.ask")


class UnknownVideo(LookupError):
    """이 영상의 강의 맥락이 서버에 없다 (그 밖의 KeyError 같은 오류와 구별해 404로만 알린다)."""
_QVEC_MAX = 256
_qvec_cache: "OrderedDict[tuple, object]" = OrderedDict()        # 같은 질문의 벡터. 꼬리 질문(더 쉽게, 예시로, 다시 생성)은 같은 질문을 다시 보내므로 임베딩 호출(약 0.4초)을 아낀다


def _embed_question(question: str, embedder):
    if embedder is not None:                                   # 시험이나 평가가 넣은 임베더는 캐시하지 않는다
        return embedder([question])[0]
    key = (id(gateway.embed), question)                        # 임베딩 함수가 바뀌면(시험) 다른 칸을 쓴다
    hit = _qvec_cache.get(key)
    if hit is not None:
        _qvec_cache.move_to_end(key)
        return hit
    vec = gateway.embed([question])[0]
    _qvec_cache[key] = vec
    if len(_qvec_cache) > _QVEC_MAX:
        _qvec_cache.popitem(last=False)
    return vec


def warm(video_id: str, question: str) -> bool:
    """학생이 입력을 멈춘 사이에 질문 임베딩을 미리 만들어 둔다: 보내는 순간 같은 글이면 임베딩 0.86초(F76)를 건너뛴다. 아무것도 저장하지 않는다."""
    q = question.strip()
    if len(q) < 5 or len(q) > 500:
        return False
    try:
        if corpus.load_video(video_id) is None:
            return False
        _embed_question(q, None)
        return True
    except gateway.GatewayError:
        return False


def fmt(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def label(h: dict) -> str:
    base = f"{h['page']}쪽" if h["kind"] == "slide" else fmt(h["start"])
    return f"{h['week']}주차 {base}" if h.get("week") is not None else base


def draft_question(question: str, t: float) -> str:
    return f"교수님, 강의 {fmt(t)} 부근을 듣다가 질문이 생겼습니다.\n{question}"


def ask(video_id: str, t: float, question: str, *, embedder=None, llm=None, guard=None, db_path=None,
        mode=None, history=(), judge=None) -> dict:
    result, best = _answer(video_id, t, question, embedder, llm, db_path, mode, history, judge or llm)
    if mode is None:                         # 꼬리 질문은 새 질문이 아니라서 질문 기록(집계)에 넣지 않는다
        _record(video_id, t, question, result, best, guard, db_path)
    return result


def ask_stream(video_id: str, t: float, question: str, *, embedder=None, llm_stream=None, guard=None, db_path=None,
               mode=None, history=(), judge=None):
    """답을 만드는 동안 ("delta", 글자 조각)을 내보내고, 마지막에 ("done", 결과)를 한 번 내보낸다.
    근거가 없으면 LLM을 부르지 않고 바로 done이다. 인용 확인과 '확인되지 않았어요' 거절 판단은 끝난 뒤에 하므로
    done의 결과가 화면의 최종 모습이다 (글자 조각은 그 전까지의 미리 보기)."""
    llm_stream = llm_stream or gateway.chat_stream
    ready = _prepare(video_id, t, question, embedder, db_path, mode, history, judge)
    if "refusal" in ready:
        result, best = ready["refusal"], ready["best"]
    else:
        for attempt in range(2):                              # 두 번째는 이 영상에는 없고 다른 주차에 있을 때 그 자료로 다시 답하는 것
            if "direct" in ready:
                text = ready["direct"]
            else:
                parts = []
                for piece in llm_stream(ready["messages"]):
                    parts.append(piece)
                    yield ("delta", piece)
                text = "".join(parts).strip()
            result, best = _finish(text, ready, t, question, mode, history)
            if not isinstance(result, tuple):
                break
            ready = result[1]
            yield ("reset", {})                               # 화면의 미리 보기 글을 지우고 다시 쓴다
    yield ("done", result)                   # 학생이 보는 최종 답이 먼저다. 질문 기록(개인정보 가리기 호출 포함)은 그 뒤에 한다
    if mode is None:
        _record(video_id, t, question, result, best, guard, db_path)


def _record(video_id, t, question, result, best, guard, db_path) -> None:
    """질문 기록은 답변을 막지 않는다. 마스킹을 거친 글만 저장한다 (spec 7). 평가 스크립트는 SNOWMATE_NO_RECORD=1로 끈다."""
    if os.environ.get("SNOWMATE_NO_RECORD"):
        return
    if result.get("route") == "unrelated":          # 강의 밖 질문은 교수자 집계에 넣지 않는다 (교수자 화면에는 답한 질문과 확장 질문만 쌓인다)
        return
    try:
        masked = privacy.mask_question(question, guard)
        corpus.log_question(video_id, t, masked["text"], "insufficient" if result["insufficient"] else "answered",
                            best, time.strftime("%Y-%m-%d"), db_path)
        if db_path is None and not os.environ.get("SNOWMATE_NO_WARM"):
            from . import report as report_mod
            report_mod.warm_later(video_id)             # 교수자가 열기 전에 묶음·리포트를 미리 만들어 둔다
    except Exception:
        _log.exception("질문 기록에 실패했어요")          # 답변은 이미 나갔으므로 조용히 넘기되 원인은 서버 기록에 남긴다


def _refusal(question, t, routed=None):
    """근거 없음. routed가 elsewhere/unrelated면 안내만 하고 Q&A 초안은 주지 않는다 (spec 11.2c)."""
    kind = (routed or {}).get("route", "extension")
    if kind == "extension":
        return {"insufficient": True, "answer": INSUFFICIENT, "draft": draft_question(question, t), "sources": [], "route": "extension"}
    return {"insufficient": True, "answer": routed["answer"], "draft": None, "sources": [], "route": kind, "where": routed.get("where")}


def _history_text(history) -> str:
    turns = [(str(h["q"])[:MAX_TURN_CHARS], str(h["a"])[:MAX_TURN_CHARS]) for h in list(history)[-MAX_TURNS:]]
    return "".join(f"학생: {q}\n조교: {a}\n" for q, a in turns)


def _prepare(video_id, t, question, embedder, db_path, mode=None, history=(), judge=None):
    """검색해서 LLM에 보낼 메시지를 만든다. 근거가 없으면 {"refusal", "best"}, 모델이 필요 없으면 {"direct": 답}."""
    if mode is not None and mode != REFIND and mode not in MODES:
        raise ValueError(f"알 수 없는 꼬리 질문 방식: {mode}")
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise UnknownVideo(video_id)
    chunks, mat = loaded
    if mode is None and review.is_rejected(video_id, question, db_path):         # 교수자가 이 질문의 답을 틀렸다고 했다: 같은 답을 다시 쓰지 않는다
        return {"refusal": _refusal(question, t, {"route": "extension"}), "best": 0.0}
    search = question
    if history and mode is None and len(question) <= VAGUE_MAX_CHARS:       # "더 자세히 말해줘" 같은 짧은 말은 직전 질문과 이어서 찾는다
        search = f"{list(history)[-1]['q']} {question}"
    qvec = _embed_question(search, embedder)
    if mode is None and search == question and review.is_rejected(video_id, question, db_path, qvec):      # 같은 뜻의 다른 표현도 막는다
        return {"refusal": _refusal(question, t, {"route": "extension"}), "best": 0.0}
    r = retrieve(chunks, mat, qvec, t)
    ctx = (video_id, qvec, db_path, judge)
    if r["best"] < config.MIN_SIMILARITY:
        routed = route_mod.route(video_id, search, qvec, db_path=db_path, judge=judge)
        if routed["route"] != "elsewhere" or not routed["hits"]:
            return {"refusal": _refusal(question, t, routed), "best": r["best"]}
        return _build(routed["hits"], routed["where"]["score"], ctx, t, question, mode, history, (routed["note"], routed["where"]))      # 같은 강좌의 다른 주차 자료로 답한다
    return _build(r["hits"], r["best"], ctx, t, question, mode, history, None)


def _where(h):
    at = ""
    if "week" in h:                                         # 다른 주차 자료
        at = f"{h['week']}주차 「{h['title']}」 " if h["week"] is not None else f"「{h['title']}」 "
    return at + (f"슬라이드 {h['page']}쪽" if h["kind"] == "slide" else f"교수님 설명 {fmt(h['start'])}~{fmt(h['end'])}")


def _build(hits, best, ctx, t, question, mode, history, note):
    excerpt = "\n".join(f"[S{i}] ({_where(h)}) {h['text']}" for i, h in enumerate(hits, 1))
    if mode == REFIND:       # 질문과 가장 가까운 곳 3곳만 (5곳을 다 보여 주면 상관없는 쪽이 섞인다)
        top = sorted(hits, key=lambda h: -h["score"])[:REFIND_MAX]
        return {"hits": top, "best": best, "ctx": ctx, "note": note, "direct": "강의에서 이 내용이 나온 곳이에요. " + " ".join(f"[S{i}]" for i in range(1, len(top) + 1))}
    user = f"[근거]\n{excerpt}\n\n"
    if history:
        user += f"[직전 대화]\n{_history_text(history)}\n"
    user += f"[질문] (학생이 강의 {fmt(t)} 부근에서 질문함)\n{question}"
    if mode:
        user += f"\n\n[요청] {MODES[mode]} 같은 규칙(근거 안의 내용만, 번호 표시, 5문장 이내, 마크다운 금지)을 지킨다."
    return {"hits": hits, "best": best, "ctx": ctx, "note": note, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}


def _finish(text, ready, t, question, mode=None, history=()):
    """모델의 글을 최종 결과로. 이 영상의 근거로는 "확인되지 않았어요"라고 답했는데 같은 강좌의 다른 주차에는 있으면 ("retry", 다른 주차 준비물)을 돌려준다."""
    hits = ready["hits"]
    text, dropped = verify.trim(text, hits, question)            # 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다 (AI 없이, T62)
    if dropped and not text.strip():                   # 남는 문장이 없으면 근거가 없는 것과 같다
        return _refusal(question, t, {"route": "extension"}), ready["best"]
    cited = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", text) if 1 <= int(n) <= len(hits)})
    bare = re.sub(r"\s*\[S\d+\]", "", text).strip()
    sentences = [x for x in re.split(r"(?<=[.!?])\s+|\n+", bare) if x.strip()]
    if NOT_FOUND in text and (not cited or len(sentences) <= 1):      # 근거 없다고 답하고 인용도 없거나, 답 전체가 그 한 문장뿐이면 거절과 같다 (일부만 답하고 덧붙인 경우는 답으로 둔다)
        video_id, qvec, db_path, judge = ready["ctx"]
        routed = route_mod.route(video_id, question, qvec, db_path=db_path, judge=judge, skip_elsewhere=ready["note"] is not None)
        if routed["route"] == "elsewhere" and routed["hits"]:
            return ("retry", _build(routed["hits"], routed["where"]["score"], ready["ctx"], t, question, mode, history, (routed["note"], routed["where"]))), ready["best"]
        return _refusal(question, t, routed), ready["best"]
    sources = []
    for n in cited:
        h = hits[n - 1]
        src = {"id": n, "kind": h["kind"], "label": label(h), "start": h["start"], "page": h["page"], "text": h["text"][:160], "score": round(float(h.get("score", 0)), 3)}
        if h["kind"] == "slide":                           # PowerPoint에서 읽은 쪽은 화면(이미지)이 없다: 질문창이 눌러 볼 수 있는 칩으로 만들지 않는다
            src["image"] = slides.page_image_path(h.get("video_id", ready["ctx"][0]), h["page"]) is not None
        if "video_id" in h:                                 # 다른 주차 자료: 그 영상의 쪽을 보여 줄 수 있게 어디서 온 것인지 붙인다
            src.update(video_id=h["video_id"], week=h["week"], title=h["title"])
        sources.append(src)
    out = {"insufficient": False, "answer": text, "sources": sources, "cited": bool(cited)}
    if dropped:
        out["verified"] = {"dropped": dropped}          # 근거 밖이라 뺀 낱말 (평가와 점검용, 화면에는 쓰지 않는다)
    if ready["note"]:
        out.update(route="elsewhere", note=ready["note"][0], where=ready["note"][1])
    if mode is None:
        review.consider(ready["ctx"][0], t, question, out, hits, ready["best"], dropped, ready["ctx"][2])      # 판정이 필요한 답만 백그라운드로 (학생을 기다리게 하지 않는다)
    return out, ready["best"]


def _answer(video_id, t, question, embedder, llm, db_path, mode=None, history=(), judge=None):
    llm = llm or gateway.chat
    ready = _prepare(video_id, t, question, embedder, db_path, mode, history, judge)
    if "refusal" in ready:
        return ready["refusal"], ready["best"]
    text = ready["direct"] if "direct" in ready else llm(ready["messages"])
    result, best = _finish(text, ready, t, question, mode, history)
    if isinstance(result, tuple):                          # 이 영상에는 없고 다른 주차에 있다: 그 자료로 다시 답한다
        ready = result[1]
        text = ready["direct"] if "direct" in ready else llm(ready["messages"])
        result, best = _finish(text, ready, t, question, mode, history)
    return result, best
