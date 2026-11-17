"""강좌 단위 평가 (T32/T33 일부, spec 11.2c): 알고리즘 (002)의 실제 영상 2개와 강의자료로, 질문이 맞는 갈래로 가는지를 잰다.
기대 갈래: in(이 영상 근거로 답, 인용한 시점이 정답 구간에 겹침) / elsewhere(다른 주차 자료로 답, 주차가 맞음) / extension(Q&A 초안) / unrelated(안내만).
사용: python -X utf8 -m eval.course_eval   (data/snowmate.db에 두 영상과 강좌 PDF가 들어 있어야 한다. 실제 Gateway를 부른다: 질문 20개)
숫자는 이 출력만 문서에 쓴다. 표본이 작고(20개) 정답 구간은 사람이 적었다."""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"          # 평가 질문이 집계에 섞이지 않게 (facts F46)
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import ask as ask_mod

SET = json.loads(Path(os.environ.get("COURSE_SET") or Path(__file__).parent / "course_set.json").read_text(encoding="utf-8"))      # 다른 질문 세트는 COURSE_SET=경로


def kind_of(res):
    if res.get("route") == "unrelated":
        return "unrelated"
    if res.get("route") == "elsewhere" and not res["insufficient"]:
        return "elsewhere"
    if res["insufficient"]:
        return "extension"
    return "in"


def judge(item, res):
    got = kind_of(res)
    ok = got == item["expect"]
    note = ""
    if ok and got == "in":
        lo, hi = item["window"]
        spans = [s["start"] for s in res["sources"] if s["kind"] == "speech"]
        slides = [s for s in res["sources"] if s["kind"] == "slide"]
        ok = any(lo <= x <= hi for x in spans) or (bool(slides) and not spans)         # 시점 근거가 구간 안이거나, 쪽 근거만 인용(쪽의 정답은 따로 정하지 않았다)
        note = f"시점 {[int(x) for x in spans]} 쪽 {[s['page'] for s in slides]}"
    if ok and got == "elsewhere":
        ok = res["where"]["week"] == item["week"]
        note = f"{res['where']['week']}주차"
    return got, ok, note


def run(item):
    vid = SET["videos"][item["v"]]
    return ask_mod._answer(vid, item["t"], item["q"], None, None, None)[0]


if __name__ == "__main__":
    items = SET["items"]
    with ThreadPoolExecutor(4) as ex:
        outs = list(ex.map(run, items))
    by, answered = {}, []
    for it, res in zip(items, outs):
        got, ok, note = judge(it, res)
        by.setdefault(it["expect"], []).append(ok)
        if it["expect"] == "in":
            answered.append(got == "in")             # 시점 근거가 정답 구간이 아니어도 답은 했는가 (이웃 조각이나 강의자료를 인용한 경우를 따로 보려고)
        if not ok:
            print(f"  bad [{it['expect']}→{got}] {it['q']} | {(res.get('note') or res['answer'])[:70]!r} {note}")
    print(json.dumps({k: f"{sum(v)}/{len(v)}" for k, v in by.items()}, ensure_ascii=False), f"합계 {sum(sum(v) for v in by.values())}/{len(items)}")
    print(f"in 문항에서 답은 한 것(근거 시점은 달라도): {sum(answered)}/{len(answered)}")
