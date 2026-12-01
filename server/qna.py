"""Q&A 게시판에 남기는 질문 글의 틀. 학생이 질문창에 쓴 말투(구어체)를 그대로 올리면 게시판 글로는 어색해서,
질문 한 문장만 정중한 문어체로 다듬고(모델), 인사와 맺음말은 정해진 틀로 붙인다(코드). 모델을 쓸 수 없으면 원문을 그대로 쓴다."""
import os
import re
import threading
import zlib

import numpy as np

from . import config, corpus, gateway

POLISH_SYSTEM = "\n".join([
    "너는 대학 강의 Q&A 게시판에 올릴 질문 글을 다듬는다. 학생이 질문창에 편하게 쓴 말을 받아 두 줄을 출력한다.",
    "1줄: 교수님께 쓰는 질문 문장. 뜻을 바꾸거나 새 내용을 더하지 않고, 한두 문장의 정중한 문어체(~인가요?, ~궁금합니다)로 쓴다. 이미 정중하면 거의 그대로 둔다.",
    "2줄: 게시글 제목. 질문의 핵심을 명사구로 쓰고 명사로 끝낸다(예: HPA 축의 순서, 편도체의 역할, 코르티솔 과다 분비의 영향). 20자 안쪽, '질문', '문의', '~요', '~까' 같은 말로 끝내지 않는다.",
    "인사말, 맺음말, 따옴표, 번호, 마크다운을 쓰지 않는다. 전문 용어와 영어 약어는 그대로 둔다. 두 줄만 출력한다.",
])
MAX_QUESTION = 300
MAX_HEADLINE = 30


_polish_cache: dict[str, tuple[str, str]] = {}          # 같은 질문의 글 다듬기는 모델을 다시 부르지 않는다 (같은 질문을 여러 번 누르거나 여러 학생이 같은 질문을 남긴다)
_polish_flight: dict[str, threading.Lock] = {}          # 질문마다 한 번에 하나만 다듬는다
_polish_lock = threading.Lock()


def polish(question: str, chat=None) -> tuple[str, str]:
    """구어체 질문을 (게시판용 질문 문장, 제목 명사구)로. 실패하거나 결과가 이상하면 (원문, ""). 기본 모델로 부른 결과만 기억한다(실패한 것은 기억하지 않는다)."""
    original = " ".join(question.split())
    if chat is None:
        with _polish_lock:
            if original in _polish_cache:
                return _polish_cache[original]
            flight = _polish_flight.setdefault(original, threading.Lock())
        with flight:                                                    # 같은 질문을 미리 다듬는 중이면(prefetch) 그 결과를 기다린다: 단추를 누른 쪽이 모델을 한 번 더 부르지 않게
            with _polish_lock:
                if original in _polish_cache:
                    return _polish_cache[original]
            out = _polish(original, gateway.chat)
            if out[0] != original or out[1]:                            # 모델이 다듬은 결과만 기억한다 (실패하면 원문이 그대로 돌아온다)
                with _polish_lock:
                    if len(_polish_cache) >= 512:
                        _polish_cache.clear()
                        _polish_flight.clear()
                    _polish_cache[original] = out
        return out
    return _polish(original, chat)


def _polish(original: str, chat) -> tuple[str, str]:
    try:
        raw = chat([{"role": "system", "content": POLISH_SYSTEM}, {"role": "user", "content": original}], max_tokens=200)
    except gateway.GatewayError:
        return original, ""
    lines = [" ".join(l.split()).strip("\"'“”‘’ ") for l in str(raw).splitlines() if l.strip()]
    sentence = lines[0] if lines else ""
    if not sentence or len(sentence) > MAX_QUESTION or len(sentence) > 3 * max(len(original), 20):
        return original, ""
    head = lines[1] if len(lines) > 1 else ""
    head = re.sub(r"^(제목|1줄|2줄)\s*[:：]\s*", "", head).strip()
    head = re.sub(r"\s*(관련\s*)?(질문|문의)(드립니다)?[.!]?$", "", head).strip()          # 뒤에 "관련 질문"을 우리가 붙인다
    if not head or len(head) > MAX_HEADLINE or re.search(r"(요|까|다|지)[.?!]?$", head):
        head = ""
    return sentence, head


def chapter_of(title: str) -> str:
    """영상 제목에서 "3장"·"4강"·"2주차" 같은 위치를 뽑는다 (없으면 빈 글). 게시판 제목에 학생들이 늘 쓰는 정보다."""
    m = re.search(r"(\d+)\s*(장|강|주차)", title or "")
    return f"{m.group(1)}{m.group(2)}" if m else ""


INTRO = [                                    # 인사 다음 한 문장: 몇 주차 어느 강의의 어느 부분을 보다가 질문하는지. 같은 문장이 매번 반복되어 교수님이 지겹지 않게 말투를 돌려 쓴다
    "{where}을 보다가 궁금한 점이 생겨 질문드립니다.",
    "{where}을 학습하던 중 확인하고 싶은 점이 있어 질문드립니다.",
    "{where}을 공부하다가 여쭙고 싶은 점이 생겨 글을 남깁니다.",
]
INTRO_OTHER = [                              # 강의자료에서 그 주제를 못 찾았을 때(강의에서 다루지 않은 확장 질문): 그 강의의 부분이라고 하지 않고, 보던 강의와 시점만 말한다
    "{base}를 보다가 {topic}에 대해 궁금한 점이 생겨 질문드립니다.",
    "{base}를 학습하던 중 {topic}에 대해 확인하고 싶은 점이 있어 질문드립니다.",
    "{base}를 공부하다가 {topic}에 대해 여쭙고 싶은 점이 생겨 글을 남깁니다.",
]


INTRO_HOME = [                               # 강좌 홈에서 남기는 질문(강의 영상을 보던 중이 아니다): 주제만 말한다
    "수업과 관련해 {topic}에 대해 궁금한 점이 있어 질문드립니다.",
    "수업을 듣다가 {topic}에 대해 확인하고 싶은 점이 있어 질문드립니다.",
    "{topic}에 대해 여쭙고 싶은 점이 있어 글을 남깁니다.",
]


def lecture_name(title: str) -> str:
    """영상 제목에서 날짜 접두어와 도구 이름을 걷어 낸 강의 이름 (예: 260915-2-recursion(1) → 2-recursion(1))"""
    t = re.sub(r"\s*콘텐츠메이커\s*$", "", title or "").strip()
    return re.sub(r"^\d{6}[-_ ]+", "", t)


def slide_page(video_id: str, question: str, db_path=None):
    """질문과 가장 가까운 강의자료 쪽 (충분히 닮았을 때만). 못 찾으면 None"""
    try:
        loaded = corpus.load_video(video_id, db_path)
        if loaded is None:
            return None
        chunks, mat = loaded
        idx = [i for i, c in enumerate(chunks) if c["kind"] == "slide"]
        if not idx:
            return None
        from . import ask as ask_mod
        sims = mat[idx] @ ask_mod._embed_question(question, None)
        j = int(np.argmax(sims))
        return int(chunks[idx[j]]["page"]) if float(sims[j]) >= config.SLIDE_MIN_SIMILARITY else None
    except Exception:
        return None


def lecture_base(title: str, week) -> str:
    name = lecture_name(title)
    return f"{week}주차 「{name}」 강의" if week and name else (f"「{name}」 강의" if name else (f"{week}주차 강의" if week else "강의"))


def at_text(t: float) -> str:
    return f"영상 약 {max(1, round(t / 60))}분" if t and t >= 30 else ""


def where_text(title: str, week, head: str, t: float, page) -> str:
    """강의자료에서 그 주제를 찾았을 때: "3주차 「2-recursion(1)」 강의의 하노이 탑 시간 복잡도 부분(영상 약 32분, 강의자료 12쪽)". 아는 것만 쓴다."""
    topic = f"{head} 부분" if head else "내용"
    where = [x for x in (at_text(t), f"강의자료 {page}쪽" if page else "") if x]
    return f"{lecture_base(title, week)}의 {topic}" + (f"({', '.join(where)})" if where else "")


def prefetch(question: str) -> None:
    """Q&A로 이어지는 답을 준 직후에 부른다: 학생이 「Q&A 게시판에 남겨 보세요」를 누르기 전에 질문을 다듬어 둔다(polish가 기억한다).
    누른 뒤에 다듬으면 글쓰기 화면이 약 1.7초 비어 있었다(F158). 누르지 않으면 작은 모델 한 번이 버려진다."""
    if os.environ.get("SNOWMATE_NO_WARM"):
        return
    threading.Thread(target=polish, args=(question,), daemon=True, name="qna-prefetch").start()


def compose(video_id: str, t: float, question: str, chat=None, db_path=None) -> dict:
    """반환: {"subject": 제목, "paragraphs": [본문 문단]}. 제목은 이 게시판에서 학생들이 쓰는 모양인 "<장> <주제> 관련 질문"이다(실제 게시판 목록 확인 11/17).
    본문 첫 문장은 몇 주차 어느 강의의 어느 부분(주제, 영상 시점, 강의자료 쪽)을 보다가 질문하는지 구체적으로 쓴다 (11/17 사용자: 같은 틀이 매번 반복되면 교수님이 지겹다).
    영상 시점만 쓰면 교수님이 어딘지 모르므로 주제와 강의자료 쪽을 함께 쓴다. 말투 세 가지는 질문 글자로 정해서 같은 질문은 항상 같은 글이다.
    실명 게시판이라 이름은 쓰지 않는다 (작성자는 게시판이 표시한다)."""
    if corpus.course_of(video_id):                                              # 강좌 홈에서 남기는 질문: 보던 강의와 시점이 없다. 궁금한 주제만 말한다
        sentence, head = polish(question, chat)
        intro = INTRO_HOME[zlib.crc32(question.encode("utf-8")) % len(INTRO_HOME)].format(topic=head or "수업 내용")
        return {"subject": f"{head or '수업'} 관련 질문"[:60], "paragraphs": ["안녕하세요, 교수님.", intro, sentence, "감사합니다."]}
    status = corpus.material_status(video_id, db_path)
    title = (status.get("title") or "").strip()
    week = corpus.get_meta(video_id, db_path).get("week")
    sentence, head = polish(question, chat)
    prefix = chapter_of(title) or (f"{week}주차" if week else "")
    subject = " ".join(x for x in (prefix, head or "강의 내용", "관련 질문") if x)[:60]
    page = slide_page(video_id, question, db_path)
    k = zlib.crc32(question.encode("utf-8"))
    if page:                                                                    # 강의자료에서 찾은 주제: 그 강의의 그 부분을 보다가
        intro = INTRO[k % len(INTRO)].format(where=where_text(title, week, head, t, page))
    else:                                                                       # 못 찾았다(강의에서 다루지 않은 질문): 보던 강의와 시점, 궁금한 주제를 따로 말한다
        base = lecture_base(title, week) + (f"({at_text(t)} 부근)" if at_text(t) else "")
        intro = INTRO_OTHER[k % len(INTRO_OTHER)].format(base=base, topic=head or "강의 내용")
    return {"subject": subject, "paragraphs": ["안녕하세요, 교수님.", intro, sentence, "감사합니다."]}
