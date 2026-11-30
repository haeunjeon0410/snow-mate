"""보충 자료 항목이 근거로 단 강의안 쪽의 글을 얼마나 그대로 옮겼는지 센다 (plan 결정 로그 11/30, ADR-0053 「한계」).
보충 자료는 교수님 말·강의자료에서 추출한 초안이어야 한다. 다만 학생은 강의안을 이미 봤으므로, 강의안 문장을 그대로 옮긴 항목은 학생에게 중복이다.
모델을 부르지 않는다(크레딧 없음): 올라가 있는 보충 자료(DB) 또는 supplement_grounding의 --json 결과(새 초안)를 읽어 글자만 비교한다.

재는 것 (항목마다, 소제목 줄은 빼고)
- 옮김률: 항목 글의 글자 5개 조각 가운데 근거로 단 강의안 쪽 글에도 있는 조각의 비율. 띄어쓰기·문장부호는 빼고 본다. 1이면 강의안 글을 그대로 옮긴 것이다.
- 가장 긴 같은 구간: 항목 글과 근거 쪽 글이 이어서 똑같은 글자 수(띄어쓰기 뺌).
- 교수님 설명 옮김률: 근거로 단 대본 구간과의 같은 값. 말을 글로 바꾸므로 낮게 나오는 것이 보통이다(비교용).
- 바탕값: 근거로 달지 않은 같은 강의의 다른 쪽 가운데 가장 많이 겹치는 한 쪽과의 옮김률. 과목 용어만으로도 겹치는 정도다. 옮김률이 바탕값과 비슷하면 옮긴 것이 아니다.
보충 자료의 기준은 「질문에 맞춘 재구성」이다(plan 결정 로그 11/30): 강의안과 겹치는 것 자체가 아니라 아래 둘이 문제다.
- 한 쪽 옮김: 근거가 강의안 한 쪽뿐인데(교수님 설명 근거 없음) 옮김률이 0.6 이상인 항목. 여러 근거를 엮지 않고 그 쪽을 옮긴 것이다.
- 질문에 답하지 않은 항목: 「이 항목이 답한 질문」(q)이 비어 있는 항목. q는 초안을 만들 때 모델이 적고 올릴 때 저장한다. 이 칸이 생기기 전에 올린 자료는 「질문 정보 없음」으로 따로 센다.
판정 눈금(미리 정함): 옮김률 0.6 이상을 「거의 옮김」, 0.4~0.6을 「많이 겹침」으로 센다. 대본이 있는 강의와 강의안만 있는 강의를 나눠 본다.
한계: 글자 조각의 겹침이라 뜻을 그대로 두고 어순만 바꾼 것은 낮게 나온다. 용어가 긴 과목은 바탕값이 높다. 표·그래프는 보지 않는다.
사용: python -X utf8 -m eval.supplement_overlap <강좌번호> [--drafts supplement_grounding결과.json] [--show N] [--json 결과.json]"""
import argparse
import json
import re
from difflib import SequenceMatcher

from server import corpus, supplement

N = 5
COPIED, HIGH = 0.6, 0.4


def norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", text or "").lower()


def grams(s: str, n: int = N) -> set[str]:
    return {s[i:i + n] for i in range(len(s) - n + 1)} if len(s) >= n else ({s} if s else set())


def containment(text: str, sources: list[str]) -> float:
    """항목 글의 조각 가운데 근거 글에도 있는 조각의 비율 (근거가 없으면 0)."""
    g = grams(norm(text))
    if not g or not sources:
        return 0.0
    src = set().union(*(grams(norm(s)) for s in sources))
    return len(g & src) / len(g)


def longest_run(text: str, sources: list[str]) -> int:
    a = norm(text)
    best = 0
    for s in sources:
        b = norm(s)
        m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
        best = max(best, m.size)
    return best


def lecture_texts(video_id: str, db_path=None) -> tuple[dict[str, str], dict[str, str]]:
    """근거 표기(「12쪽」, 「3:45」) → 그 쪽·대본 구간의 글. 강의안과 대본을 따로."""
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        return {}, {}
    slides, speech = {}, {}
    for c in loaded[0]:
        key = supplement._where(c)
        bucket = slides if c["kind"] == "slide" else speech
        bucket[key] = (bucket.get(key, "") + "\n" + c["text"]).strip()
    return slides, speech


def score_point(text: str, cited: list[str], slides: dict[str, str], speech: dict[str, str]) -> dict:
    s_src = [slides[k] for k in cited if k in slides]
    v_src = [speech[k] for k in cited if k in speech]
    others = [t for k, t in slides.items() if k not in cited]
    return {"text": text, "sources": cited, "chars": len(norm(text)), "one_page": len(s_src) == 1 and not v_src and len(cited) == 1,
            "slide": round(containment(text, s_src), 3) if s_src else None,
            "slide_run": longest_run(text, s_src) if s_src else None,
            "speech": round(containment(text, v_src), 3) if v_src else None,
            "base": round(max((containment(text, [t]) for t in others), default=0.0), 3)}


def stored(course: str, db_path=None) -> list[dict]:
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT s.video_id, v.week, v.title, s.body FROM supplements s JOIN videos v ON v.id = s.video_id WHERE v.course = ? ORDER BY v.week, v.title",
                           (course,)).fetchall()
    out = []
    for vid, week, title, body in rows:
        b = json.loads(body or "{}")
        b = b if isinstance(b, dict) else {"points": b}
        pts = [{"text": p.get("text", ""), "sources": p.get("sources") or [], "q": p.get("q")} for p in b.get("points") or [] if not p.get("head")]          # q: 없으면 None(이 칸이 생기기 전에 올린 자료)
        out.append({"video_id": vid, "week": week, "title": title, "points": pts})
    return out


def drafts(path: str, db_path=None) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    with corpus.connect(db_path) as con:
        meta = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, week, title FROM videos")}
    return [{"video_id": r["video_id"], "week": meta.get(r["video_id"], (r.get("week"), ""))[0], "title": meta.get(r["video_id"], (None, ""))[1],
             "points": [{"text": p["text"], "sources": p.get("sources") or [], "q": p.get("q")} for p in r.get("texts") or []]} for r in data.get("rows") or []]


def measure(items: list[dict], db_path=None) -> dict:
    rows = []
    for it in items:
        slides, speech = lecture_texts(it["video_id"], db_path)
        pts = [{**score_point(p["text"], p["sources"], slides, speech), "q": p.get("q")} for p in it["points"] if norm(p["text"])]
        rows.append({"video_id": it["video_id"], "week": it["week"], "title": it["title"], "transcript": bool(speech), "points": pts})
    return {"rows": rows, "total": summarize([p for r in rows for p in r["points"]]),
            "with_transcript": summarize([p for r in rows if r["transcript"] for p in r["points"]]),
            "slides_only": summarize([p for r in rows if not r["transcript"] for p in r["points"]])}


def _mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def summarize(pts: list[dict]) -> dict:
    sl = [p for p in pts if p["slide"] is not None]
    return {"points": len(pts), "slide_cited": len(sl), "speech_cited": sum(1 for p in pts if p["speech"] is not None),
            "copied": sum(1 for p in sl if p["slide"] >= COPIED), "high": sum(1 for p in sl if HIGH <= p["slide"] < COPIED),
            "one_page_copied": sum(1 for p in sl if p.get("one_page") and p["slide"] >= COPIED),
            "no_question": sum(1 for p in pts if p.get("q") is not None and not p["q"]), "q_unknown": sum(1 for p in pts if p.get("q") is None),
            "slide_mean": _mean([p["slide"] for p in sl]), "base_mean": _mean([p["base"] for p in sl]),
            "speech_mean": _mean([p["speech"] for p in pts if p["speech"] is not None]),
            "run_mean": _mean([p["slide_run"] for p in sl]), "chars_mean": _mean([p["chars"] for p in sl])}


def _line(name: str, s: dict) -> str:
    return (f"{name}: 항목 {s['points']} (강의안 근거 {s['slide_cited']}, 교수님 설명 근거 {s['speech_cited']}) · "
            f"강의안 거의 옮김(≥{COPIED}) {s['copied']} · 많이 겹침({HIGH}~{COPIED}) {s['high']} · "
            f"옮김률 평균 {s['slide_mean']} (바탕값 {s['base_mean']}) · 같은 구간 평균 {s['run_mean']}자/항목 {s['chars_mean']}자 · 교수님 설명 옮김률 평균 {s['speech_mean']}\n"
            f"    한 쪽만 근거인데 거의 옮김 {s['one_page_copied']} · 질문에 답하지 않은 항목 {s['no_question']}/{s['points'] - s['q_unknown']}" + (f" (질문 정보 없음 {s['q_unknown']})" if s["q_unknown"] else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--drafts", help="supplement_grounding --json 결과 (새 초안). 없으면 올라가 있는 보충 자료")
    ap.add_argument("--show", type=int, default=5, help="옮김률이 높은 항목 몇 개를 글과 함께 보인다")
    ap.add_argument("--json")
    a = ap.parse_args()
    items = drafts(a.drafts) if a.drafts else stored(a.course)
    res = measure(items)
    for r in res["rows"]:
        s = summarize(r["points"])
        print(f"  {r['week']}주 {r['video_id']} {'(대본 있음)' if r['transcript'] else '(강의안만)'}: 항목 {s['points']} · 거의 옮김 {s['copied']} · 많이 겹침 {s['high']} · 옮김률 평균 {s['slide_mean']} (바탕값 {s['base_mean']})")
    print(_line("전체", res["total"]))
    print(_line("대본 있는 강의", res["with_transcript"]))
    print(_line("강의안만 있는 강의", res["slides_only"]))
    worst = sorted([(p, r) for r in res["rows"] for p in r["points"] if p["slide"] is not None], key=lambda x: -x[0]["slide"])[:a.show]
    for p, r in worst:
        print(f"  [{p['slide']:.2f} · 같은 구간 {p['slide_run']}자 · {r['week']}주 {','.join(p['sources'])}] {p['text'][:120]}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"course": a.course, "source": a.drafts or "stored", **res}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
