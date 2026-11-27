"""교수자 화면의 나머지 모델 호출을 모델별로 확인한다 (F130, ADR-0052 덧붙임). 주제 묶음은 eval/topic_merge_tune.py.
1. 주간 리포트(report._make_report): 모델 글이 숫자 검사를 통과해 쓰였는가(아니면 코드가 만든 대체 문장), 시도 횟수, 시간
2. 질문 정돈(tidy.tidy_many): 30개 가운데 정돈된 문장으로 바뀐 수(개수가 어긋나거나 길이 검사에 걸리면 원문), 시간
3. 학기말 리포트(semester.semester): 모델 글이 쓰였는가, 시도 횟수, 시간
4. 보충 자료 판정(supplement.check): 손으로 만든 항목 12개(강의 근거와 맞는 것 5, 조건·방향·순서를 뒤바꾼 것 7)를 판정 모델이 가르는가, 시간

사용: python -X utf8 -m eval.insight_calls_check [--models gpt-6-luna,gemini-3.1-flash-lite] [--checkers gemini-3.1-flash-lite,grok-4-1-fast] [--runs 3]
실제 Gateway를 부른다(모델 하나에 약 2~5크레딧). 실제 DB는 읽기만 하고, 질문 정돈은 빈 임시 DB에 저장한다.
한계: 글의 품질(말투, 자연스러움)은 사람이 보지 않았다. 판정 항목은 내가 만든 것 12개뿐이다."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")
os.environ.setdefault("SNOWMATE_NO_RECORD", "1")
import argparse
import json
import sqlite3
import tempfile
import time
from pathlib import Path

from server import config, corpus, gateway, insights, report, semester, supplement, tidy

VIDEOS = ["6af3309a33897", "6af5b81c49085", "6ace4452158af", "6aa8d82159f4f", "6ab47b791f539"]
COURSE = "88240"

# 판정 시험: (영상, 근거로 줄 강의자료 쪽, [(항목, 맞는가)])
CHECKS = [
    ("6af5b81c49085", (28, 36), [
        ("리스기간이 변경되거나 매수선택권 행사 가능성이 변경되면 수정할인율로 리스부채를 재측정함", True),
        ("잔존가치보증금액이 변동한 경우에는 원래의 할인율을 이용함", True),
        ("리스부채의 재측정으로 발생한 변동금액만큼 사용권자산의 장부금액도 함께 조정함", True),
        ("잔존가치보증금액이 변동한 경우에는 수정할인율을 이용함", False),
        ("리스기간이 변경되는 경우에는 원래의 할인율을 이용함", False),
        ("지급한 리스료를 반영하여 리스부채의 장부금액을 증액함", False),
        ("리스제공자의 내재이자율을 산정할 수 없으면 리스제공자의 증분차입이자율을 적용함", False),
    ]),
    ("6aa8d82159f4f", (5, 6), [
        ("If there is only one plate, move it directly to the destination.", True),
        ("For n > 1, first move the (n − 1) plates to the middle column, then move the n-th plate to the destination.", True),
        ("For n > 1, first move the n-th plate to the destination, then move the (n − 1) plates to the middle column.", False),
        ("During the first recursion, the n-th plate is staying at the dest column.", False),
        ("After the first recursion, the (n − 1) plates are placed at the dest column.", False),
    ]),
]


def counted(model, max_default=None):
    calls = []

    def llm(messages, max_tokens=max_default):
        calls.append(1)
        return gateway.chat(messages, max_tokens=max_tokens, model=model)
    return llm, calls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="gpt-6-luna,gemini-3.1-flash-lite")
    ap.add_argument("--checkers", default="gemini-3.1-flash-lite,grok-4-1-fast")
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    corpus.FORCE_DEMO = True
    con = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
    qs = list(dict.fromkeys(r[0] for v in VIDEOS for r in con.execute("SELECT text FROM questions WHERE video_id=? AND text IS NOT NULL ORDER BY id LIMIT 6", (v,))))[:30]
    result = {}
    for model in [m for m in a.models.split(",") if m]:
        row = {"report": [], "tidy": {}, "semester": {}}
        for vid in VIDEOS:
            data = insights.cached(vid, stale_ok=True)
            if not data:
                continue
            llm, calls = counted(model)
            t = time.perf_counter()
            out = report._make_report(vid, data, report.aggregate(data), llm)
            row["report"].append({"video": vid, "source": out["text_source"], "calls": len(calls), "sec": round(time.perf_counter() - t, 1), "summary": out["text"].get("summary", "")[:120]})
        with tempfile.TemporaryDirectory() as d:
            t = time.perf_counter()
            got = tidy.tidy_many(qs, chat=lambda m: gateway.chat(m, max_tokens=4000, model=model), db_path=Path(d) / "t.db")
            changed = [(q, got[q]) for q in qs if got.get(q, q) != q]
            row["tidy"] = {"n": len(qs), "changed": len(changed), "sec": round(time.perf_counter() - t, 1), "samples": changed[:3]}
        llm, calls = counted(model)
        t = time.perf_counter()
        sem = semester.semester(COURSE, llm=llm)
        row["semester"] = {"source": sem["text_source"], "calls": len(calls), "sec": round(time.perf_counter() - t, 1), "summary": sem["text"]["summary"][:120],
                           "analysis": len(sem["text"]["analysis"]), "suggestions": len(sem["text"]["suggestions"])}
        result[model] = row
        used = sum(r["source"] == "model" for r in row["report"])
        print(f"== {model}")
        print(f"   리포트: 모델 글 {used}/{len(row['report'])}, 호출 {[r['calls'] for r in row['report']]}, 시간 {[r['sec'] for r in row['report']]}")
        print(f"     예: {row['report'][0]['summary'] if row['report'] else ''}")
        print(f"   질문 정돈: {row['tidy']['changed']}/{row['tidy']['n']}개 바뀜, {row['tidy']['sec']}초")
        for q, s in row["tidy"]["samples"]:
            print(f"     {q[:50]} → {s[:60]}")
        print(f"   학기말: {row['semester']}")
    checks = {}
    for model in [m for m in a.checkers.split(",") if m]:
        caught = wrong = false_alarm = right = blocked = 0
        secs = []
        for _ in range(a.runs):
            for vid, pages, items in CHECKS:
                ev = "\n".join(f"[{i}] (강의안 {p}쪽) " + con.execute("SELECT text FROM chunks WHERE video_id=? AND kind='slide' AND page=?", (vid, p)).fetchone()[0] for i, p in enumerate(pages, 1))
                t = time.perf_counter()
                v = supplement.check([{"text": text, "extra": False} for text, _ in items], None, ev, llm=lambda m: gateway.chat(m, max_tokens=700, model=model))
                secs.append(round(time.perf_counter() - t, 1))
                for (text, ok), flag in zip(items, v["points"]):
                    if ok:
                        right += 1
                        false_alarm += flag is not None
                    else:
                        wrong += 1
                        caught += flag is not None
                        blocked += flag == "unsupported"
        checks[model] = {"wrong_flagged": f"{caught}/{wrong}", "wrong_unsupported": f"{blocked}/{wrong}", "right_flagged": f"{false_alarm}/{right}", "sec": secs}
        print(f"== 판정 {model}: 틀린 항목에 경고 {caught}/{wrong} (그중 「근거에 없음」 {blocked}), 맞는 항목에 경고 {false_alarm}/{right}, 시간 {secs}")
    path = config.ROOT / "eval" / "out" / f"insight_calls_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"models": result, "checkers": checks}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
