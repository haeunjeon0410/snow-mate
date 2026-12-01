"""학기말 리포트 (R18): 한 강좌의 모든 영상에서 질문이 어땠는지를 한 화면에 모은다. 다음 학기 강의 개선의 근거.
숫자(질문 수, 답한 비율, 구간)는 영상별 집계(`insights`)를 코드가 합산한다. 영상의 주제 묶음은 **이미 만들어 저장된 것만** 쓴다(여기서 영상마다 모델을 부르지 않는다, ADR-0030).
모델은 합산 결과로 한 문단의 요약만 쓰고(강좌당 한 번, 같은 합산이면 저장), 숫자가 합산에 없으면 코드가 만든 문장으로 대신한다."""
import hashlib
import json
import os
import re
import threading
import time

from . import corpus, insights as ins, report, supplement

SEMESTER_VERSION = "12"      # 12: 물은 것은 「~을 물었습니다」 대신 「~하는 이유」처럼 명사로 끝낸다(칸 이름이 「학생들이 물은 것」이라 줄마다 같은 끝맺음이 되풀이됐다, 11/28). 11: 해석(reading) 칸을 뺐다 (11/28 하은 님: 당연한 말이었다).      # 9: 세 칸 모두 합쇼체 한 문장, 뜻은 살리고 군더더기만 덜어 두 줄 안팎 (8의 개조식은 너무 짧아 뜻이 안 보였다, 11/28). 8: 칸마다 짧게. 7: 주제마다 물은 것(사실) · 해석 · 제안을 나눠 받고 핵심 구절을 **굵게** (11/28, 해석이 사실처럼 읽혔고 강조가 없었다). 6: 크게 보기에서 물은 쪽을 뺐다(11/27, 그 기능을 없앴다). 3: 「무엇을 이해하지 못했나」에서 「무엇을 물었고 더 알고 싶어 했나」로 (11/26, 질문 수는 이해도가 아니다). 4: 제안은 정중한 청유형(「~하면 어떨까요?」, 피드백 3차). 5: 주제별 추가 설명 요청·반복 요청과 질문이 몰린 쪽을 넘긴다 (11/27)
ASK_NAMES = {"easier": "더 쉽게", "detail": "더 자세히", "example": "예시로", "steps": "한 단계씩", "confused": "이해가 안 된다고 씀"}
TOP_TOPICS = 8
TOP_WINDOWS = 5

PROMPT = (
    "너는 강의 분석 도우미다. 아래는 한 강좌 전체에서 학생들이 질문창(영상 위, 강좌 홈)에서 한 수업 내용 질문을 코드가 모은 결과(JSON)다. 교수님이 다음 학기 강의를 고치는 데 쓸 분석과 제안을 써라.\n"
    "교수님은 질문 수나 비율을 이미 위에서 보고 있으니 숫자를 되풀이하지 않는다(숫자는 쓰지 않는 것이 원칙이다). 대신 학생들의 질문 내용을 읽고 무엇을 물었고 어떤 설명을 더 원했는지를 쓴다. 질문이 많다고 이해하지 못했다고 단정하지 않는다(호기심이나 더 깊이 알고 싶어서 물은 것일 수도 있다). 질문 예에 없는 내용을 지어내지 않는다.\n"
    "어떤 설명을 더 원했는지는 주제마다의 「추가 설명 요청」(답을 받은 뒤 학생이 직접 누른 단추와 그 종류, 「반복 요청」은 같은 단추를 두 번 넘게 누른 것)을 근거로 쓰고, 그 값이 없는 주제는 질문 내용으로만 쓴다. "
    "말투: 합쇼체(~었습니다, ~입니다, ~할 만합니다).\n"
    "- summary: 한 문장. 이 강좌에서 학생들이 가장 많이 물은 것과 더 알고 싶어 한 것.\n"
    "- topics: 2~4개. 주제마다 아래 칸을 쓴다. 화면에 주제 이름이 따로 보이므로 문장 안에서 주제 이름으로 시작하지 않는다.\n"
    "  - topic: 집계의 주제 이름 그대로.\n"
    "  무엇을, 왜 물었는지 같은 내용은 빼지 않고, 같은 뜻을 군더더기 없이 써서 칸마다 55자 안팎(화면에서 두 줄)으로 맞춘다. 같은 말을 되풀이하지 않는다. **굵게**는 칸마다 한 곳, 두세 단어만.\n"
    "  - asked: 학생들이 실제로 물은 것(사실만: 질문 예에 있는 내용만 쓰고 해석·추측을 섞지 않는다). 칸 이름이 「학생들이 물은 것」이므로 「물었습니다」로 끝내지 않고, 「~하는 이유」「~하는 방법」「~의 차이」「~인지」처럼 명사로 끝낸다(예: 「누적적·비누적적 우선주의 배당금 조정 차이와 상환우선주를 조정하지 않는 이유」). 굵게 표시는 쓰지 않는다.\n"
    "  - suggestion: 교수님이 수업에서 할 수 있는 구체적인 행동(그림이나 예시 추가, 수업 초반에 다시 짚기, 슬라이드 보강, 확인 문제로 점검 등). 행동의 핵심 구절 하나를 **굵게** 표시한다(예: 「두 경우를 나란히 놓은 **간단한 계산 예시**로 수업 초반에 짚어 보면 어떨까요?」). "
    "교수님께 정중히 권하는 청유형 의문문으로 끝낸다. 「~해 주십시오」「~하십시오」「~할 만합니다」처럼 지시하거나 평가하는 말로 끝내지 않는다.\n"
    "JSON 객체로만 답해: {\"summary\": \"...\", \"topics\": [{\"topic\": \"...\", \"asked\": \"...\", \"suggestion\": \"...\"}]}\n집계 결과:\n"
)


def _cached_clusters(video_id: str, db_path=None):
    hit = ins.cached(video_id, db_path, stale_ok=True)               # 질문이 하나만 늘어도 지금 키와 달라진다: 이 영상의 가장 나중 집계를 쓴다 (질문이 많은 강의일수록 주제에서 빠지던 것)
    return hit.get("clusters", []) if hit else []


_agg_memo: dict[tuple, tuple[str, dict]] = {}


def aggregate(course: str, db_path=None) -> dict:
    """강좌 집계. 질문·묶음·보충 자료가 그대로면(corpus.course_version) 지난 계산을 쓴다: 강의 25개를 매번 다시 세느라 0.5초씩 걸렸다."""
    ver = corpus.course_version(course, db_path)
    hit = _agg_memo.get((course, str(db_path)))
    if hit and hit[0] == ver:
        return hit[1]
    agg = _aggregate(course, db_path)
    if len(_agg_memo) > 32:
        _agg_memo.clear()
    _agg_memo[(course, str(db_path))] = (ver, agg)
    return agg


def _same_topic(a: str, b: str) -> bool:
    """띄어쓰기만 다르거나, 한쪽이 다른 쪽에 두 글자까지만 더 붙은 이름(「우선주배당」·「우선주배당조정」).
    더 길게 붙은 이름은 다른 주제로 둔다(제출 전 점검: 「자기주식」과 「자기주식 취득 가정법」, 「재무제표」와 「재무제표 요소와 측정」이 한 주제로 합쳐졌다)."""
    short, long_ = sorted((a, b), key=len)
    return a == b or (len(short) >= 4 and long_.startswith(short) and len(long_) - len(short) <= 2)


def lecture_name(video_id: str, title: str, db_path=None, week_no: int | None = None) -> str:
    """화면에 쓰는 강의 이름: 단원 정리 PDF와 같은 규칙(「7주차(1) 내용 제목」, 11/28). 주차만 있는 이름은 저장된 챕터 이름으로 (모델을 부르지 않는다)."""
    from . import learn, summary_pdf
    names = learn.chapter_titles(video_id, db_path)                       # 저장된 것만 (대본이 없는 강의는 챕터가 없다)
    if not names:                                                         # 강의안 첫 쪽(목차)의 덱 제목: 「주식기준보상 1 주식기준보상의 의의 … 2 …」
        with corpus.connect(db_path) as con:
            row = con.execute("SELECT text FROM chunks WHERE video_id=? AND kind='slide' ORDER BY page LIMIT 1", (video_id,)).fetchone()
        m = re.match(r"\s*([가-힣A-Za-z][가-힣A-Za-z·\s]{1,20}?)\s+1\s+\S", row[0] if row else "")
        names = [m.group(1).strip()] if m else [c["label"] for c in _cached_clusters(video_id, db_path)[:2]]          # 목차가 없으면 학생들이 많이 물은 주제 이름
    week, name = summary_pdf.lecture_title(title, names, week_no)
    return name if (not week or name.startswith(week)) else f"{week} {name}"


def _key(label: str) -> str:
    return re.sub(r"[\s·・,/]+", "", str(label or ""))


def _aggregate(course: str, db_path=None) -> dict:
    vids = [v for v in corpus.list_videos(course, db_path)]
    rows, topics, synthetic = [], {}, False
    total = answered = 0
    for v in vids:
        light = ins.light(v["video_id"], db_path)
        if not light["total"]:
            continue
        synthetic = synthetic or light["synthetic"]
        top = max(light["heatmap"], key=lambda b: b["count"], default=None)
        rows.append({"video_id": v["video_id"], "title": v["title"], "name": lecture_name(v["video_id"], v["title"], db_path, v["week"]), "week": v["week"], "questions": light["total"],
                     "answered": light["answered"], "unanswered": light["total"] - light["answered"], "rate": round(100 * light["answered"] / light["total"]),
                     "top_start": top["start"] if top else None, "top_count": top["count"] if top else 0, "bin_sec": light["bin_sec"]})
        total += light["total"]
        answered += light["answered"]
        for c in _cached_clusters(v["video_id"], db_path):
            k = _key(c["label"])
            k = next((x for x in topics if _same_topic(x, k)), k)          # 강의마다 이름이 조금 다른 같은 주제는 하나로 (「우선주배당 조정」·「우선주 배당」, 11/28)
            t = topics.setdefault(k, {"label": c["label"], "size": 0, "videos": set(), "unanswered": 0, "titles": [], "asked": [], "need": 0, "stuck": 0, "asks": {}})
            t["size"] += c["size"]
            t["need"] += int(c.get("need") or 0)                                  # 추가 설명 요청·반복 요청 (A-2): 저장된 묶음에 읽을 때 얹은 신호
            t["stuck"] += int(c.get("stuck") or 0)
            for k, n in (c.get("asks") or {}).items():
                t["asks"][k] = t["asks"].get(k, 0) + int(n)
            t["videos"].add(v["video_id"])
            t["unanswered"] += int(c.get("unanswered") or 0)
            if v["title"] not in t["titles"]:
                t["titles"].append(v["title"])
            for q in [c.get("representative"), *(c.get("examples") or [])]:
                if q and q not in t["asked"]:
                    t["asked"].append(q)
    rows.sort(key=lambda r: -r["questions"])
    all_topics = sorted(topics.values(), key=lambda t: (-t["size"], t["label"]))
    weeks: dict[int, dict] = {}
    for r in rows:
        if r["week"] is not None:
            w = weeks.setdefault(r["week"], {"week": r["week"], "questions": 0, "unanswered": 0})
            w["questions"] += r["questions"]
            w["unanswered"] += r["unanswered"]
    return {"course": course, "videos": rows, "videos_total": len(vids), "questions": total, "answered": answered,
            "rate": round(100 * answered / total) if total else 0, "synthetic": synthetic,
            "topics": [{"label": t["label"], "size": t["size"], "videos": len(t["videos"])} for t in all_topics[:TOP_TOPICS]],
            "topic_details": [{"label": t["label"], "size": t["size"], "unanswered": t["unanswered"], "titles": t["titles"][:3], "asked": t["asked"][:3],
                               "need": t["need"], "stuck": t["stuck"], "asks": t["asks"]} for t in all_topics[:6]],
            "repeat_topics": [{"label": t["label"], "size": t["size"], "videos": len(t["videos"])} for t in all_topics if len(t["videos"]) >= 2][:5],
            "weeks": [weeks[k] for k in sorted(weeks)],
            "admin_questions": corpus.count_admin_questions(course, db_path),          # 강좌 홈의 운영 질문(시험·평가·과제 일정) 수: 글은 남기지 않는다 (ADR-0046)
            "supplements": supplement.course_summary(course, db_path)}                   # 학기 동안 올린 보충 자료와 연 학생 수 (교수님이 어떻게 응답했는지의 기록)


def _prompt_view(agg: dict) -> dict:
    def need(t):
        if not t.get("need"):
            return None
        return {"질문 수": t["need"], "반복 요청": t.get("stuck", 0), "종류": {ASK_NAMES.get(k, k): n for k, n in sorted((t.get("asks") or {}).items(), key=lambda kv: -kv[1])}}
    view = {"질문이 많았던 영상": [{"영상": r["title"], "질문 수": r["questions"]} for r in agg["videos"][:TOP_WINDOWS]],
            "학생들이 많이 물은 주제": [{"이름": t["label"], "나온 영상": t["titles"], "강의 밖 질문 수(강의 자료에 없는 질문)": t["unanswered"], "학생 질문 예": t["asked"],
                                    **({"추가 설명 요청": need(t)} if need(t) else {})} for t in agg["topic_details"]]}
    return view


def _flat(topics: list[dict]) -> dict:
    """예전 꼴(analysis·suggestions 문장 목록)도 함께 준다: 굵게 표시는 뺀다."""
    plain = lambda x: str(x or "").replace("**", "").strip()
    return {"analysis": [f"주제: {t['topic']} — {plain(t['asked'])} {plain(t.get('reading'))}".strip() for t in topics],
            "suggestions": [f"「{t['topic']}」 {plain(t['suggestion'])}" for t in topics if t.get("suggestion")]}


def template_text(agg: dict) -> dict:
    """모델을 못 쓸 때: 학생들이 실제로 한 질문을 그대로 보여 주는 분석과, 그에 맞는 일반적인 제안."""
    det = agg["topic_details"][:3]
    summary = f"학생들은 「{det[0]['label']}」에 대해 가장 많이 물었습니다." if det else ""
    topics = [{"topic": t["label"], "asked": f"「{t['asked'][0]}」와 같은 질문이 나왔습니다." if t["asked"] else "",
               "suggestion": "수업 초반에 다시 짚고 예시를 더해 보면 어떨까요?"} for t in det]
    return {"summary": summary, "topics": topics, **_flat(topics)}


def semester(course: str, *, llm=None, db_path=None) -> dict:
    agg = aggregate(course, db_path)
    if not agg["videos"]:
        return {**agg, "text": {"summary": "", "topics": [], "analysis": [], "suggestions": []}, "text_source": "none"}
    view = _prompt_view(agg)
    key = "semester:" + SEMESTER_VERSION + ":" + hashlib.sha1(json.dumps(view, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    use = llm is None and db_path is None
    text = report.cached(key, lambda: _make_text(agg, view, llm), use, db_path)
    return {**agg, "text": text["text"], "text_source": text["source"]}


def _make_text(agg, view, llm):
    allowed = report._numbers(json.dumps(view, ensure_ascii=False))
    text, source = template_text(agg), "template"
    for _ in range(2):
        try:
            gen = json.loads(re.search(r"\{.*\}", report._chat([{"role": "user", "content": PROMPT + json.dumps(view, ensure_ascii=False)}], 700, llm), re.S).group(0))
        except Exception:
            continue
        s = lambda x: str(x).strip() if isinstance(x, str) else ""
        topics = [{"topic": s(t.get("topic")), "asked": s(t.get("asked")), "suggestion": s(t.get("suggestion"))}
                  for t in (gen.get("topics") if isinstance(gen.get("topics"), list) else []) if isinstance(t, dict)]
        topics = [t for t in topics if t["topic"] and t["asked"] and t["suggestion"]][:4]
        if report.numbers_ok(gen, allowed) and s(gen.get("summary")) and topics:
            text, source = {"summary": s(gen["summary"]), "topics": topics, **_flat(topics)}, "model"
            break
    return {"text": text, "source": source, "_store": source == "model"}


COURSE_WARM_EVERY = 600          # 같은 강좌는 이 시간(초) 안에 한 번만 훑는다
_course_warmed: dict[str, float] = {}
_course_guard = threading.Lock()


def warm_course(course: str, wait: bool = False) -> bool:
    """교수자가 그 강좌의 리포트 화면을 열었을 때(강의 목록을 받을 때) 부른다: 저장된 결과가 없는 강의의 묶음·리포트·제안과 학기 전체를 뒤에서 차례로 채운다.
    이미 있으면 DB만 읽고 끝난다(모델을 부르지 않는다). 강의를 바꿀 때마다, 「학기 전체」를 고를 때마다 모델을 기다리지 않게 하려는 것이다(F158).
    교수자가 화면을 연 강좌만, COURSE_WARM_EVERY에 한 번만 한다(아무도 안 보는 강좌에 크레딧을 쓰지 않는다, ADR-0030). 훑기를 시작했으면 True."""
    if not course or os.environ.get("SNOWMATE_NO_WARM"):
        return False
    now = time.monotonic()
    with _course_guard:
        if now - _course_warmed.get(course, float("-inf")) < COURSE_WARM_EVERY:
            return False
        _course_warmed[course] = now

    def run():
        for v in corpus.list_videos(course):
            if v.get("questions"):
                report.warm(v["video_id"], semester_too=False)
        try:
            semester(course)
        except Exception:
            pass
    if wait:
        run()
    else:
        threading.Thread(target=run, daemon=True, name="course-warm").start()
    return True


def refresh_later(course: str | None) -> None:
    """강좌의 집계가 바뀌는 일(보충 자료 올리기)이 있은 뒤 부른다: 「학기 전체」를 뒤에서 다시 계산해 둔다(글이 그대로면 집계만 다시 센다, 약 1~2초).
    교수자가 그 화면을 고른 순간에 세지 않게 하려는 것이다. 실패는 조용히 넘어간다."""
    if not course or os.environ.get("SNOWMATE_NO_WARM"):
        return

    def run():
        try:
            semester(course)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True, name="semester-refresh").start()
