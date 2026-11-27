"""근거를 못 찾은 질문이 어디로 가야 하는지 가른다 (spec 11.2c). 교수님께 가는 질문을 의미 있는 것만 남기려는 장치다.
  elsewhere  같은 강좌의 다른 주차 자료에 나온다 → 그 자료로 답하고 어느 주차에서 배우는지 덧붙인다 (Q&A 없음)
  extension  강좌 주제이지만 어느 자료에도 없다 → 강의 밖 보충 설명으로 답하고 Q&A 글 초안도 준다 (강좌 정보가 없으면 초안만)
             admin이 붙으면 수업 운영 질문이다 → 공지사항·강의계획서에서 찾고, 없으면 일반 지식으로 답하지 않고 교수님께 묻는 길만 둔다
  vague      무엇을 묻는지 글만으로는 알 수 없다(「이해가 안 돼요」) → 영상에서는 지금 화면의 설명으로 답하고, 화면이 없으면 무엇이 궁금한지 되묻는다
  unrelated  강좌와 관계없다(예: 장학금) → 안내만 한다 (Q&A 없음)
갈래는 영상 질문과 강좌 홈 질문이 같은 기준 하나(KIND_SYSTEM)로 정한다 (ADR-0054).
강좌 정보가 없거나 판정이 실패하면 extension으로 둔다: 진짜 질문을 막는 것이 교수님께 질문이 하나 더 가는 것보다 나쁘다."""
import hashlib
import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np

from . import config, corpus, gateway

_log = logging.getLogger("snowmate.route")
ELSEWHERE_K = 4        # 다른 주차 답의 근거로 쓰는 최대 곳 수 (최소 유사도는 근거 부족 기준 MIN_SIMILARITY: 고정 0.30은 지금 임베딩 모델에서 아무것도 거르지 못했다)
UNRELATED_ANSWER = "이 강의와 관련 없는 질문이에요. 학사·행정 문의는 학과 사무실이나 공지사항을 확인해 주세요."
# 질문의 갈래 (ADR-0054). 기준은 하나다: 「이 질문에 누가 무엇으로 답할 수 있는가」.
# 예전에는 영상 질문을 관련/무관 둘로만, 강좌 홈 질문을 내용/운영/무관 셋으로 따로 갈랐다. 영상에서 물은 운영 질문과 막연한 질문은 갈 곳이 없어 「관련 없는 질문」 안내를 받았다(F131).
# 시험 날짜나 과제 마감을 일반 지식으로 답하면 지어낸 날짜가 되므로, 운영 질문은 근거가 없으면 답하지 않고 교수님께 묻는 길만 둔다 (ADR-0046).
ADMIN_NOT_FOUND = "공지사항과 강의계획서에서 찾지 못했어요. 교수님께 질문을 보내 볼까요?"
VAGUE_ANSWER = "어떤 부분이 궁금한지 조금 더 자세히 적어 주세요."
KIND_SYSTEM = "\n".join([
    "너는 대학 강좌의 조교다. 학생의 질문을 넷 중 하나로만 가른다. 기준은 '이 질문에 누가 무엇으로 답할 수 있는가'다.",
    "- '내용': 이 강좌가 다루는 학문 주제(개념·풀이·사례)에 관한 질문이다. 판단 기준은 강좌 이름이 가리키는 과목 전체다(예: '재무회계2'면 재무회계의 모든 주제). 아래 영상·자료 목록은 그중 올라와 있는 일부 주차일 뿐이므로, 목록에 없는 주제나 강의 자료에 없는 심화·응용·인접 내용도 '내용'이다.",
    "- '운영': 이 강좌의 수업 운영에 관한 질문이다(시험 일정·범위·장소·방식, 과제와 마감, 성적 반영 비율, 출석 기준, 휴강·보강, 수업 방식, 교재, 공지 내용). 공지사항·강의계획서나 교수님만 답할 수 있다.",
    "- '막연': 무엇을 묻는지 글만으로는 알 수 없는 질문이다('이해가 안 돼요', '다시 설명해 주세요', '이게 무슨 말이에요'처럼 가리키는 내용이 글에 없다). 학생이 보고 있는 화면을 봐야 답할 수 있다.",
    "- '무관': 이 강좌와 관계없는 질문이다(장학금, 수강신청, 졸업 요건, 시설처럼 학교 전체의 학사·행정, 영상 재생이나 사이트 사용 문제, 잡담).",
    "애매하면 '내용'이다. 답은 '내용', '운영', '막연', '무관' 중 한 단어만 쓴다.",
])
_KIND_WORDS = (("무관", "unrelated"), ("운영", "admin"), ("막연", "vague"))          # 어느 낱말도 없으면 내용 (애매한 답은 진짜 질문을 막지 않는 쪽으로)


def _judge_kind(meta, question, judge) -> str | None:
    """'content' | 'admin' | 'vague' | 'unrelated', 판정에 실패했으면 None(저장하지 않는다)."""
    titles = corpus.course_titles(meta["course"])                # 강좌 이름이 적혀 있지 않은 강좌도 있다(실제 DB 11/25): 올라온 자료 이름으로 무슨 과목인지 알린다
    outline = "\n".join(f"- {t['week']}주차 {t['title']}" if t["week"] is not None else f"- {t['title']}" for t in titles[:40])
    user = f"[강좌] {meta['course_title'] or '(이름 모름)'}\n[지금까지 올라온 영상·자료(과목의 일부 주차)]\n{outline}\n\n[학생 질문]\n{question}"
    try:
        out = str((judge or gateway.chat)([{"role": "system", "content": KIND_SYSTEM}, {"role": "user", "content": user}], **({} if judge else {"max_tokens": 8})))
    except Exception:
        _log.exception("질문 갈래 판정에 실패했어요")
        return None
    return next((kind for word, kind in _KIND_WORDS if word in out), "content")


def _route_course(meta, question, judge) -> dict:
    kind = _kind(meta, question, judge, config.KIND_WAIT_SEC)
    if kind == "unrelated":
        return {"route": "unrelated", "answer": UNRELATED_ANSWER, "where": None}
    if kind == "vague":                                           # 강좌 홈에는 가리킬 화면이 없다: 무엇이 궁금한지 되묻는다
        return {"route": "vague", "answer": VAGUE_ANSWER, "where": None}
    if kind == "admin":
        return {"route": "extension", "where": None, "admin": True, "answer": ADMIN_NOT_FOUND}
    if kind == "content":
        return {"route": "extension", "where": None, "course_title": meta["course_title"] or ""}      # 강좌 주제인데 자료에 없다: 강의 밖 보충 설명으로 답한다 (영상 질문과 같다)
    return {"route": "extension", "where": None}                                                      # 판정 실패: 지어내지 않고 교수님께 묻는 길만 둔다


def _when(cur_week, hit_week):
    if cur_week is None or hit_week is None or cur_week == hit_week:
        return "same"
    return "later" if hit_week > cur_week else "earlier"


def _elsewhere(meta, video_id, qvec, db_path):
    loaded = corpus.load_course_all(meta["course"], db_path)
    if loaded is None:
        return None
    chunks, mat, owners = loaded
    mine = owners == video_id                                  # 이 영상 자신의 청크는 뺀다 (이미 이 영상 근거로 찾아 봤다)
    if mine.all():
        return None
    sims = mat @ qvec
    sims[mine] = -1.0
    order = [int(i) for i in np.argsort(-sims)]
    i = order[0]
    if float(sims[i]) < config.ELSEWHERE_MIN_SIMILARITY:
        return None
    h = chunks[i]
    when = _when(meta["week"], h["week"])
    where = {"video_id": h["video_id"], "title": h["title"], "week": h["week"], "when": when, "kind": h["kind"], "page": h["page"], "score": float(sims[i])}
    name = f"{h['week']}주차 「{h['title']}」" if h["week"] is not None else f"「{h['title']}」"
    if when == "later":
        note = f"아직 배우지 않은 내용이에요. {name}에서 자세히 다뤄요."
    elif when == "earlier":
        note = f"{name}에서 배웠어요."
    else:
        note = f"이 강좌의 {name}에 나와요."
    hits = [{**chunks[j], "score": float(sims[j])} for j in order[:ELSEWHERE_K] if float(sims[j]) >= config.MIN_SIMILARITY]      # 답의 근거: 가장 닮은 곳들 (너무 낮은 것은 뺀다)
    return {"hits": hits, "note": note, "where": where}


_kind_cache: dict[str, str] = {}              # 같은 강좌·같은 질문의 갈래: 모델 호출 한 번이 아깝고 같은 질문이 되풀이되기 쉽다 (장학금 같은 무관 질문을 여러 학생이 묻는다)
_kind_lock = threading.Lock()
KIND_CACHE_MAX = 512


_inflight: dict[str, Future] = {}             # 미리 시작한 판정 (prefetch_kind): 끝나기 전에 _kind가 부르면 새로 부르지 않고 기다린다
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="kind")


def _key(meta, question) -> str:
    return hashlib.sha1(f"{meta['course']}|{' '.join(question.split())}".encode("utf-8")).hexdigest()


def _remember(key, kind) -> None:
    with _kind_lock:
        if len(_kind_cache) >= KIND_CACHE_MAX:
            _kind_cache.clear()
        _kind_cache[key] = kind


def prefetch_kind(video_id, question, *, db_path=None) -> None:
    """갈래 판정을 미리 백그라운드에서 시작한다. 답 모델이 강의 근거를 읽는 동안 판정을 끝내 두려고: 근거가 약한 질문은 답 모델이 「확인되지 않았어요」라고 하면
    곧 이 판정이 필요한데, 차례로 부르면 그만큼(약 1.1초, F102) 학생이 더 기다린다. 강좌를 모르거나 이미 판정했거나 판정 중이면 아무것도 하지 않는다. 영상 질문만 미리 시작한다."""
    meta = corpus.get_meta(video_id, db_path)
    if not meta["course"] or corpus.course_of(video_id):
        return
    key = _key(meta, question)
    with _kind_lock:
        if key in _kind_cache or key in _inflight:
            return
        _inflight[key] = _pool.submit(_judge_and_store, meta, question, key)


def _judge_and_store(meta, question, key):
    try:
        out = _judge_kind(meta, question, None)
        if out is not None:
            _remember(key, out)
        return out
    finally:
        with _kind_lock:
            _inflight.pop(key, None)


def _kind(meta, question, judge, wait: float | None = None) -> str | None:
    """이 질문의 갈래 ('content' | 'admin' | 'vague' | 'unrelated'). 판정에 실패했으면 None이고 저장하지 않는다. 같은 강좌·같은 질문은 기억한다(영상에서 묻든 강좌 홈에서 묻든 같다).
    wait: 학생이 답을 기다리는 동안, 또는 강좌 홈 질문을 기록할 때 부르는 상한(초). 넘으면 판정을 기다리지 않고 None(영상 질문은 내용으로, 강좌 홈 질문은 교수님께 묻는 길로, 기록은 인용한 근거로)이고, 판정은 뒤에서 끝까지 돌아 다음 같은 질문에 쓴다.
    판정이 멈추면 질문창이 45초 동안 아무 조각도 받지 못해 학생에게 실패로 끝났다(예전에는 60초를 기다린 뒤 한 번 더 불렀다, F134)."""
    key = _key(meta, question)
    if judge is None:                                             # 시험·평가가 넣은 판정기는 저장하지 않는다
        with _kind_lock:
            if key in _kind_cache:
                return _kind_cache[key]
            pending = _inflight.get(key)
            if pending is None and wait is not None:              # 미리 시작하지 않은 판정도 뒤에서 돌려 상한까지만 기다린다
                pending = _inflight[key] = _pool.submit(_judge_and_store, meta, question, key)
        if pending is not None and wait is not None:
            try:
                return pending.result(timeout=wait)
            except Exception:                                     # 시간 초과(판정은 뒤에서 계속 돈다) 또는 실패
                _log.warning("갈래 판정을 %.0f초 안에 받지 못해 기다리지 않아요", wait)
                return None
        if pending is not None:                                   # 미리 시작한 판정이 아직 도는 중: 같은 호출을 또 하지 않고 기다린다
            try:
                out = pending.result(timeout=60)
            except Exception:
                out = None
            if out is not None:
                return out
    out = _judge_kind(meta, question, judge)
    if judge is None and out is not None:
        _remember(key, out)
    return out


_UNSET = object()


def peek_elsewhere(video_id, qvec, *, db_path=None):
    """다른 주차 자료에서 답할 곳을 찾는다 (모델 호출 없음, 임베딩 계산만). 없으면 None."""
    meta = corpus.get_meta(video_id, db_path)
    return _elsewhere(meta, video_id, qvec, db_path) if meta["course"] else None


def route(video_id, question, qvec, *, db_path=None, judge=None, found=_UNSET) -> dict:
    """{"route": ...}. elsewhere는 {hits, note, where}(다른 주차 자료로 답한다), unrelated·vague는 {answer}, extension은 강좌를 알 때만 {course_title}, 운영 질문이면 {admin, answer}. found=None: 다른 주차 자료는 찾지 않는다(이미 찾아봤다)."""
    meta = corpus.get_meta(video_id, db_path)
    if not meta["course"]:
        return {"route": "extension", "where": None}
    if corpus.course_of(video_id):                                # 강좌 홈 질문: 이미 강좌 전체에서 찾았으므로 「다른 주차」는 없고, 운영 질문을 따로 가른다
        return _route_course(meta, question, judge)
    if found is _UNSET:                                         # 호출한 쪽이 이미 peek_elsewhere로 찾았으면 다시 계산하지 않는다
        found = _elsewhere(meta, video_id, qvec, db_path)
    if found:
        return {"route": "elsewhere", **found}
    kind = _kind(meta, question, judge, config.KIND_WAIT_SEC)
    if kind == "unrelated":
        return {"route": "unrelated", "answer": UNRELATED_ANSWER, "where": None}
    if kind == "vague":                                           # 「이해가 안 돼요」: 지금 화면의 설명으로 답한다(ask._prepare의 screen)
        return {"route": "vague", "answer": VAGUE_ANSWER, "where": None}
    if kind == "admin":                                           # 영상에서 물은 운영 질문: 강좌 홈 질문처럼 공지사항·강의계획서에서 찾는다(ask._prepare_admin)
        return {"route": "extension", "where": None, "admin": True, "answer": ADMIN_NOT_FOUND}
    return {"route": "extension", "where": None, "course_title": meta["course_title"] or ""}      # 내용(판정 실패도 여기): 강의 밖 보충 설명으로 답한다(ask._outside_new)
