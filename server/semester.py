"""학기말 리포트 (R18): 한 강좌의 모든 영상에서 질문이 어땠는지를 한 화면에 모은다. 다음 학기 강의 개선의 근거.
숫자(질문 수, 답한 비율, 구간)는 영상별 집계(`insights`)를 코드가 합산한다. 영상의 주제 묶음은 **이미 만들어 저장된 것만** 쓴다(여기서 영상마다 모델을 부르지 않는다, ADR-0030).
모델은 합산 결과로 한 문단의 요약만 쓰고(강좌당 한 번, 같은 합산이면 저장), 숫자가 합산에 없으면 코드가 만든 문장으로 대신한다."""
import hashlib
import json
import re

from . import corpus, insights as ins, report

SEMESTER_VERSION = "1"
MIN_HELPFUL_VOTES = 5          # 도움이 된 답변 비율은 투표가 이만큼 모였을 때부터 보인다 (한두 표로 비율을 말하지 않는다)
TOP_TOPICS = 8
TOP_WINDOWS = 5

PROMPT = (
    "너는 강의 분석 도우미다. 아래는 한 강좌 전체에서 학생들이 영상 위에서 한 질문을 코드가 합산한 결과(JSON)다. 다음 학기 강의 개선의 근거로 읽을 짧은 요약을 써라.\n"
    "말투: 보고서의 합쇼체(~되었습니다, ~입니다). 군더더기 높임, 조언·지시, 명사형 종결은 쓰지 않고 관찰한 사실만 쓴다. 숫자는 주어진 값만 그대로 쓴다.\n"
    "summary는 두세 문장(질문이 가장 많았던 영상과 가장 많이 나온 주제를 포함), notes는 다음 학기에 살펴볼 점을 사실로만 2~3개(예: '「재귀」 영상에서 질문이 가장 많았습니다').\n"
    "JSON 객체로만 답해: {\"summary\": \"...\", \"notes\": [\"...\", ...]}\n집계 결과:\n"
)


def _cached_clusters(video_id: str, db_path=None):
    stored = corpus.cache_get(ins.cache_key(video_id, db_path), db_path)
    return json.loads(stored).get("clusters", []) if stored else []


def aggregate(course: str, db_path=None) -> dict:
    vids = [v for v in corpus.list_videos(course, db_path)]
    rows, topics, synthetic = [], {}, False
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
        answered += light["answered"]
        for c in _cached_clusters(v["video_id"], db_path):
            t = topics.setdefault(c["label"], {"label": c["label"], "size": 0, "videos": set()})
            t["size"] += c["size"]
            t["videos"].add(v["video_id"])
    rows.sort(key=lambda r: -r["questions"])
    all_topics = sorted(topics.values(), key=lambda t: (-t["size"], t["label"]))
    weeks: dict[int, dict] = {}
    for r in rows:
        if r["week"] is not None:
            w = weeks.setdefault(r["week"], {"week": r["week"], "questions": 0, "unanswered": 0})
            w["questions"] += r["questions"]
            w["unanswered"] += r["unanswered"]
    up = down = 0
    rewatch = []
    for v in vids:
        fb = corpus.feedback_counts(v["video_id"], db_path)
        up, down = up + fb["up"], down + fb["down"]
        wm = corpus.watch_map(v["video_id"], db_path)
        rewatch += [{"video_id": v["video_id"], "title": v["title"], "week": v["week"], "start": i["start"], "bin_sec": wm["bin_sec"], "count": i["rewind"] + i["pause"]}
                    for i in wm["items"] if i["rewind"] + i["pause"] > 0]
    rewatch.sort(key=lambda x: -x["count"])
    return {"course": course, "videos": rows, "videos_total": len(vids), "questions": total, "answered": answered,
            "rate": round(100 * answered / total) if total else 0, "synthetic": synthetic,
            "topics": [{"label": t["label"], "size": t["size"], "videos": len(t["videos"])} for t in all_topics[:TOP_TOPICS]],
            "repeat_topics": [{"label": t["label"], "size": t["size"], "videos": len(t["videos"])} for t in all_topics if len(t["videos"]) >= 2][:5],
            "weeks": [weeks[k] for k in sorted(weeks)],
            "helpful": {"up": up, "down": down, "total": up + down, "rate": round(100 * up / (up + down)) if up + down >= MIN_HELPFUL_VOTES else None},
            "rewatch": rewatch[:TOP_WINDOWS]}


def _clock(sec: int) -> str:
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def findings(agg: dict) -> list[str]:
    """다음 학기에 살펴볼 점: 합산된 숫자에서 코드가 바로 만든 사실 문장(모델 없음). 건수와 이름은 모두 합산 결과에 있는 값이다."""
    out = []
    for v in sorted(agg["videos"], key=lambda r: -r["unanswered"])[:2]:
        if v["unanswered"] >= 2:
            out.append(f"「{v['title']}」 영상에서 강의 안에서 답을 찾지 못한 질문이 {v['unanswered']}건이었습니다 (답한 비율 {v['rate']}%).")
    for t in agg["repeat_topics"][:2]:
        out.append(f"「{t['label']}」 주제가 {t['videos']}개 영상에 걸쳐 {t['size']}건 반복해서 나왔습니다.")
    if agg["rewatch"]:
        r = agg["rewatch"][0]
        out.append(f"「{r['title']}」 영상의 {_clock(r['start'])}~{_clock(r['start'] + r['bin_sec'])} 구간을 가장 많이 다시 봤습니다 ({r['count']}회).")
    h = agg["helpful"]
    if h["rate"] is not None and h["down"]:
        out.append(f"답변에 대한 평가 {h['total']}건 중 도움이 안 됐다는 평가가 {h['down']}건이었습니다.")
    return out


def _prompt_view(agg: dict) -> dict:
    return {"질문 수": agg["questions"], "강의에서 답을 찾은 비율(%)": agg["rate"], "질문이 있었던 영상 수": len(agg["videos"]),
            "질문이 많았던 영상": [{"영상": r["title"], "질문 수": r["questions"]} for r in agg["videos"][:TOP_WINDOWS]],
            "많이 나온 주제": [{"이름": t["label"], "건수": t["size"], "영상 수": t["videos"]} for t in agg["topics"][:6]]}


def template_text(agg: dict) -> dict:
    top = agg["videos"][0] if agg["videos"] else None
    s = f"질문 {agg['questions']}건 중 {agg['answered']}건은 강의 안에서 답을 찾았습니다"
    s += f"으며, 질문이 가장 많았던 영상은 「{top['title']}」({top['questions']}건)입니다." if top else "."
    return {"summary": s, "notes": [f"「{t['label']}」 {t['size']}건 ({t['videos']}개 영상)" for t in agg["topics"][:3]]}


def semester(course: str, *, llm=None, db_path=None) -> dict:
    agg = aggregate(course, db_path)
    if not agg["videos"]:
        return {**agg, "text": {"summary": "", "notes": []}, "findings": [], "text_source": "none"}
    view = _prompt_view(agg)
    key = "semester:" + SEMESTER_VERSION + ":" + hashlib.sha1(json.dumps(view, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    use = llm is None and db_path is None
    text = report.cached(key, lambda: _make_text(agg, view, llm), use, db_path)
    return {**agg, "text": text["text"], "findings": findings(agg), "text_source": text["source"]}


def _make_text(agg, view, llm):
    allowed = report._numbers(json.dumps(view, ensure_ascii=False))
    text, source = template_text(agg), "template"
    for _ in range(2):
        try:
            gen = json.loads(re.search(r"\{.*\}", report._chat([{"role": "user", "content": PROMPT + json.dumps(view, ensure_ascii=False)}], 700, llm), re.S).group(0))
        except Exception:
            continue
        if report.numbers_ok(gen, allowed) and isinstance(gen.get("summary"), str) and gen["summary"].strip():
            notes = [str(x).strip() for x in gen.get("notes", []) if str(x).strip()][:4] if isinstance(gen.get("notes"), list) else []
            text, source = {"summary": gen["summary"].strip(), "notes": notes or text["notes"]}, "model"
            break
    return {"text": text, "source": source, "_store": source == "model"}
