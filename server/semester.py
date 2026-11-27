"""학기말 리포트 (R18): 한 강좌의 모든 영상에서 질문이 어땠는지를 한 화면에 모은다. 다음 학기 강의 개선의 근거.
숫자(질문 수, 답한 비율, 구간)는 영상별 집계(`insights`)를 코드가 합산한다. 영상의 주제 묶음은 **이미 만들어 저장된 것만** 쓴다(여기서 영상마다 모델을 부르지 않는다, ADR-0030).
모델은 합산 결과로 한 문단의 요약만 쓰고(강좌당 한 번, 같은 합산이면 저장), 숫자가 합산에 없으면 코드가 만든 문장으로 대신한다."""
import hashlib
import json
import re

from . import corpus, insights as ins, report, supplement

SEMESTER_VERSION = "5"      # 3: 「무엇을 이해하지 못했나」에서 「무엇을 물었고 더 알고 싶어 했나」로 (11/26, 질문 수는 이해도가 아니다). 4: 제안은 정중한 청유형(「~하면 어떨까요?」, 피드백 3차). 5: 주제별 추가 설명 요청·반복 요청과 질문이 몰린 쪽을 넘긴다 (11/27)
ASK_NAMES = {"easier": "더 쉽게", "detail": "더 자세히", "example": "예시로", "steps": "한 단계씩", "confused": "이해가 안 된다고 씀"}
TOP_PAGES = 5
TOP_TOPICS = 8
TOP_WINDOWS = 5

PROMPT = (
    "너는 강의 분석 도우미다. 아래는 한 강좌 전체에서 학생들이 질문창(영상 위, 강의자료 크게 보기, 강좌 홈)에서 한 수업 내용 질문을 코드가 모은 결과(JSON)다. 교수님이 다음 학기 강의를 고치는 데 쓸 분석과 제안을 써라.\n"
    "교수님은 질문 수나 비율을 이미 위에서 보고 있으니 숫자를 되풀이하지 않는다(숫자는 쓰지 않는 것이 원칙이다). 대신 학생들의 질문 내용을 읽고 무엇을 물었고 어떤 설명을 더 원했는지를 쓴다. 질문이 많다고 이해하지 못했다고 단정하지 않는다(호기심이나 더 깊이 알고 싶어서 물은 것일 수도 있다). 질문 예에 없는 내용을 지어내지 않는다.\n"
    "어떤 설명을 더 원했는지는 주제마다의 「추가 설명 요청」(답을 받은 뒤 학생이 직접 누른 단추와 그 종류, 「반복 요청」은 같은 단추를 두 번 넘게 누른 것)을 근거로 쓰고, 그 값이 없는 주제는 질문 내용으로만 쓴다. "
    "「강의자료에서 질문이 몰린 쪽」이 있으면 보강할 슬라이드를 고를 때 쓴다.\n"
    "말투: 합쇼체(~었습니다, ~입니다, ~할 만합니다).\n"
    "- summary: 한 문장. 이 강좌에서 학생들이 가장 많이 물은 것과 더 알고 싶어 한 것.\n"
    "- analysis: 2~4개. 각 항목은 「주제」로 시작하고, 학생들이 구체적으로 무엇을 물었는지(질문 예를 근거로)와 어떤 설명을 더 원했을 법한지를 한두 문장으로 쓴다.\n"
    "- suggestions: 2~4개. 각 항목은 교수님이 수업에서 할 수 있는 구체적인 행동(예: 「주제」를 수업 초반에 다시 짚기, 그림이나 예시 추가, 슬라이드 보강, 확인 문제로 점검)을 한 문장으로 쓴다. 분석에 나온 주제와 짝이 맞아야 한다. "
    "교수님께 정중히 권하는 청유형 의문문으로 끝낸다(예: 「「주제」를 수업 초반에 다시 짚어 보면 어떨까요?」). 「~해 주십시오」「~하십시오」「~할 만합니다」처럼 지시하거나 평가하는 말로 끝내지 않는다.\n"
    "JSON 객체로만 답해: {\"summary\": \"...\", \"analysis\": [\"...\"], \"suggestions\": [\"...\"]}\n집계 결과:\n"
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


def _aggregate(course: str, db_path=None) -> dict:
    vids = [v for v in corpus.list_videos(course, db_path)]
    rows, topics, synthetic, pages = [], {}, False, []
    total = answered = 0
    for v in vids:
        light = ins.light(v["video_id"], db_path)
        if not light["total"]:
            continue
        synthetic = synthetic or light["synthetic"]
        top = max(light["heatmap"], key=lambda b: b["count"], default=None)
        rows.append({"video_id": v["video_id"], "title": v["title"], "week": v["week"], "questions": light["total"],
                     "answered": light["answered"], "unanswered": light["total"] - light["answered"], "rate": round(100 * light["answered"] / light["total"]),
                     "top_start": top["start"] if top else None, "top_count": top["count"] if top else 0, "bin_sec": light["bin_sec"]})
        total += light["total"]
        pages += [{"video": v["title"], "page": p["page"], "n": p["n"], "q": p["q"]} for p in light.get("pages") or []]          # 강의자료 크게 보기에서 질문이 몰린 쪽 (C)
        answered += light["answered"]
        for c in _cached_clusters(v["video_id"], db_path):
            t = topics.setdefault(c["label"], {"label": c["label"], "size": 0, "videos": set(), "unanswered": 0, "titles": [], "asked": [], "need": 0, "stuck": 0, "asks": {}})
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
            "pages": sorted(pages, key=lambda x: -x["n"])[:TOP_PAGES],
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
    if agg.get("pages"):
        view["강의자료에서 질문이 몰린 쪽"] = [{"영상": x["video"], "쪽": x["page"], "질문 수": x["n"], "질문 예": x["q"]} for x in agg["pages"]]
    return view


def template_text(agg: dict) -> dict:
    """모델을 못 쓸 때: 학생들이 실제로 한 질문을 그대로 보여 주는 분석과, 그에 맞는 일반적인 제안."""
    det = agg["topic_details"][:3]
    summary = f"학생들은 「{det[0]['label']}」에 대해 가장 많이 물었습니다." if det else ""
    analysis = [f"「{t['label']}」: 「{t['asked'][0]}」와 같은 질문이 나왔습니다." for t in det if t["asked"]]
    suggestions = [f"「{t['label']}」를 수업 초반에 다시 짚고 예시를 더해 보면 어떨까요?" for t in det]
    return {"summary": summary, "analysis": analysis, "suggestions": suggestions}


def semester(course: str, *, llm=None, db_path=None) -> dict:
    agg = aggregate(course, db_path)
    if not agg["videos"]:
        return {**agg, "text": {"summary": "", "analysis": [], "suggestions": []}, "text_source": "none"}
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
        lst = lambda k: [str(x).strip() for x in gen.get(k, []) if str(x).strip()][:4] if isinstance(gen.get(k), list) else []
        if report.numbers_ok(gen, allowed) and isinstance(gen.get("summary"), str) and gen["summary"].strip() and lst("analysis") and lst("suggestions"):
            text, source = {"summary": gen["summary"].strip(), "analysis": lst("analysis"), "suggestions": lst("suggestions")}, "model"
            break
    return {"text": text, "source": source, "_store": source == "model"}
