"""질문 유형(개념·적용·심화·확인)을 모델이 글만 보고 가를 수 있는지 잰다 (11/30, plan 「남은 일」의 보류 항목).
화면에 「심화 질문 N건」처럼 단정해 쓰려면 먼저 두 가지가 서야 한다:
  1. 유형이 정해지는가: 같은 정의를 준 다른 계열의 두 모델(LABELERS)이 같은 유형을 붙이는가. 갈리면 유형 자체가 화면에 쓸 만큼 분명하지 않다.
  2. 값싼 모델이 맞히는가: 교수자 화면 모델(config.INSIGHT_MODEL)이 한 번에 여러 질문을 받아(묶음 이름을 붙이는 호출과 같은 모양) 두 모델이 합의한 유형을 맞히는가.
미리 정한 기준(이 파일의 상수): 합의율 AGREE_MIN 이상, 합의된 질문의 정확도 ACC_MIN 이상, 유형마다 정밀도 PRECISION_MIN 이상(그 유형이라고 한 것 중 맞은 비율: 화면에 쓰는 것은 이쪽이다).
세트(eval/question_type_set.json, --build로 만든다):
  A 「지은 질문」: 다른 계열 모델(GENERATOR)이 강의 정보를 보고 유형마다 지은 질문. gold는 지은 의도와 두 모델의 유형이 모두 같은 것만.
  B 「시연 질문」: 이 DB의 시연용 가상 질문(대본에서 만든 것, ADR-0055)에서 고르게 뽑은 것. 유형을 의도하고 만든 글이 아니다. gold는 두 모델이 합의한 것만.
한계: 실제 학생 질문이 아니고 과목 둘·강의 둘이다. gold는 사람이 아니라 값싼 모델 둘의 합의다(둘이 같이 틀릴 수 있다). 1회 측정.
사용: python -X utf8 -m eval.question_type_eval --build     (세트 만들기: 짓기 8번 + 값싼 모델로 유형 붙이기 28번, 실제 약 23크레딧)
      python -X utf8 -m eval.question_type_eval [--model gpt-6-luna] [--json 결과.json]     (작은 모델 8번, 실제 약 2크레딧)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_RECORD"] = "1"
import argparse
import json
import random
import re
import sqlite3
from collections import Counter
from pathlib import Path

from server import config, corpus, gateway, learn

SET_PATH = Path(__file__).parent / "question_type_set.json"
TYPES = ["개념", "적용", "심화", "확인"]
VIDEOS = ["6af3309a33897", "6aa8d82159f4f"]              # 재무회계 11주차(1) 리스, 알고리즘 3주차 재귀 (시연 강의 두 쌍의 앞 강의)
GENERATOR = "claude-haiku-5-5"                          # 질문을 짓는 모델: 재는 모델(GPT 계열)·유형을 붙이는 모델(Google, xAI)과 다른 계열
LABELERS = ["gemini-3.1-flash-lite", "grok-4-1-fast"]   # 유형을 붙이는 두 모델: 서로 다른 계열, 재는 모델과도 다른 계열 (서비스의 교차 판정 모델과 같다, config.REVIEW_MODELS)
STRONG = ["gemini-3.1-pro-preview", "grok-4.7"]         # 처음에 쓰려던 더 센 두 모델. 12개씩 묶어 보내니 90초 안에 답하지 못한 호출이 많았고 그 호출도 값이 나갔다(24번에 약 1,020크레딧, 156개 중 39개만 둘 다 붙음).
                                                        # 다시 부르지 않는다: 받아 둔 것만 세트의 strong 칸에 두고 값싼 두 모델의 합의와 견주는 데 쓴다
PER_TYPE, PER_VIDEO_DB, BATCH, LABEL_BATCH = 12, 30, 24, 12          # BATCH: 재는 모델이 한 번에 받는 질문 수, LABEL_BATCH: 유형을 붙이는 모델
AGREE_MIN, ACC_MIN, PRECISION_MIN = 0.80, 0.90, 0.85     # 미리 정한 기준 (재기 전에 정했다)

TYPE_SYSTEM = """대학 온라인 강의에서 학생이 질문창에 남긴 질문을 유형 넷 중 하나로 나눈다. 강의 정보(강좌, 주차, 이 강의에서 다룬 챕터)를 보고 질문마다 하나만 고른다.
- 개념: 강의에서 다룬 용어·개념·원리가 무엇인지, 왜 그런지, 무엇이 다른지를 묻는다.
- 적용: 강의에서 다룬 내용을 구체적인 계산·예제·문제·사례에 어떻게 쓰는지(풀이 과정, 숫자, 처리 방법)를 묻는다.
- 심화: 이 강의에서 다룬 범위를 넘어서는 것을 묻는다(다루지 않은 예외, 다른 이론·기준과의 관계, 실무, 더 깊은 증명).
- 확인: 자기가 이해한 내용을 말하고 그것이 맞는지 확인한다.
두 유형에 걸치면 질문이 끝에서 실제로 요구하는 것을 따른다. 설명 없이 JSON 배열만 답한다: [{"i": 번호, "type": "개념"}]"""

GEN_SYSTEM = """대학 온라인 강의를 듣는 학생이 영상 옆 질문창에 칠 법한 질문을 짓는다. 강의 정보를 보고 아래 유형 가운데 「{type}」 질문만 {n}개, 모두 서로 다른 내용으로.
- 개념: 강의에서 다룬 용어·개념·원리가 무엇인지, 왜 그런지, 무엇이 다른지를 묻는다.
- 적용: 강의에서 다룬 내용을 구체적인 계산·예제·문제·사례에 어떻게 쓰는지 묻는다.
- 심화: 이 강의에서 다룬 범위를 넘어서는 것을 묻는다(다루지 않은 예외, 다른 이론·기준과의 관계, 실무, 더 깊은 증명).
- 확인: 자기가 이해한 내용을 말하고 그것이 맞는지 확인한다.
실제 학생처럼 쓴다: 한두 문장, 구어체와 반말·존댓말이 섞이고, 길이와 말투가 고르지 않다. 같은 틀의 문장을 되풀이하지 않는다(확인 질문이 모두 「맞나요?」로 끝나지 않게, 심화 질문에 「심화」라는 말을 쓰지 않게).
설명 없이 JSON 배열만 답한다: [{{"type": "개념", "q": "질문"}}]"""


def lecture_info(video: str) -> str:
    meta = corpus.get_meta(video)
    chapters = [c.get("title") for c in (learn.chapters(video, cached_only=True).get("chapters") or []) if c.get("title")]
    if not meta.get("course_title") or not chapters:
        raise SystemExit(f"이 DB에 강의 {video}의 강좌 정보나 챕터가 없어요")
    return f"[강좌] {meta['course_title']}\n[주차] {meta.get('week')}주차\n[이 강의에서 다룬 챕터] " + " / ".join(chapters)


def _json_list(raw: str) -> list:
    """답 안의 {…} 항목을 하나씩 읽는다 (출력이 중간에 잘려도 온전한 항목은 쓴다)."""
    out = []
    for m in re.finditer(r"\{[^{}]*\}", raw, re.S):
        try:
            x = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        if isinstance(x, dict):
            out.append(x)
    return out


def _chat(messages: list[dict], max_tokens: int, model: str) -> str:
    for attempt in (1, 2):                                # 느린 모델의 시간 초과는 한 번 더 해 본다
        try:
            return gateway.chat(messages, max_tokens=max_tokens, model=model)
        except gateway.GatewayError as e:
            print(f"  [{model}] {str(e)[:80]}" + (" → 다시" if attempt == 1 else " → 건너뜀"))
    return ""


def classify(video: str, questions: list[str], model: str) -> list[str | None]:
    """한 강의의 질문들에 유형을 붙인다 (BATCH개씩 한 번에). 답하지 못했거나 넷 밖의 말은 None."""
    out: list[str | None] = [None] * len(questions)
    info = lecture_info(video)
    step = BATCH if model == config.INSIGHT_MODEL else LABEL_BATCH
    for s in range(0, len(questions), step):
        part = questions[s:s + step]
        user = info + "\n\n[질문]\n" + "\n".join(f"{i + 1}. {q}" for i, q in enumerate(part))
        raw = _chat([{"role": "system", "content": TYPE_SYSTEM}, {"role": "user", "content": user}], 60 * len(part) + 3000, model)          # 추론하는 모델은 생각에도 토큰을 쓴다 (1,160으로는 답이 잘렸다)
        for x in _json_list(raw):
            i, t = x.get("i"), str(x.get("type") or "").strip()
            if isinstance(i, int) and 1 <= i <= len(part) and t in TYPES:
                out[s + i - 1] = t
    return out


def build():
    rnd = random.Random(1130)
    items = []
    for video in VIDEOS:
        made = []
        for t in TYPES:                                   # 유형마다 따로 짓는다 (한 번에 48개는 출력이 잘렸다)
            raw = _chat([{"role": "system", "content": GEN_SYSTEM.format(n=PER_TYPE, type=t)}, {"role": "user", "content": lecture_info(video)}], 2500, GENERATOR)
            made += [{"type": t, "q": x["q"]} for x in _json_list(raw) if str(x.get("q") or "").strip()][:PER_TYPE]
        print(f"[A] {video}: 지은 질문 {len(made)}개 {dict(Counter(x['type'] for x in made))}")
        items += [{"set": "A", "video": video, "q": str(x["q"]).strip(), "intended": x["type"]} for x in made]
        con = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
        rows = [r[0] for r in con.execute("select text from questions where video_id=? and synthetic=1 and text<>'' group by text order by min(id)", (video,))]
        con.close()
        step = max(1, len(rows) // PER_VIDEO_DB)
        picked = rows[::step][:PER_VIDEO_DB]
        print(f"[B] {video}: 시연 질문 {len(rows)}개 중 {len(picked)}개")
        items += [{"set": "B", "video": video, "q": q} for q in picked]
    for video in VIDEOS:                                  # 유형 붙이기: 강의마다 A·B를 섞어 지은 의도와 순서가 드러나지 않게
        idx = [i for i, it in enumerate(items) if it["video"] == video]
        rnd.shuffle(idx)
        for model in LABELERS:
            got = classify(video, [items[i]["q"] for i in idx], model)
            for i, t in zip(idx, got):
                items[i].setdefault("labels", {})[model] = t
            print(f"[유형] {video} {model}: {sum(t is not None for t in got)}/{len(idx)}개")
    old = {}
    if SET_PATH.exists():                                 # 예전에 받아 둔 센 두 모델의 유형은 그대로 옮긴다 (새로 부르지 않는다)
        for it in json.loads(SET_PATH.read_text(encoding="utf-8"))["items"]:
            kept = {m: (it.get("strong") or it.get("labels") or {}).get(m) for m in STRONG}
            if any(kept.values()):
                old[(it["video"], it["q"])] = kept
    for it in items:
        if (it["video"], it["q"]) in old:
            it["strong"] = old[(it["video"], it["q"])]
        a, b = (it["labels"].get(m) for m in LABELERS)
        it["gold"] = a if a and a == b and it.get("intended", a) == a else None
    if any(not it["labels"].get(m) for it in items for m in LABELERS):
        print("[주의] 유형이 붙지 않은 질문이 있어요:", {m: sum(not it["labels"].get(m) for it in items) for m in LABELERS})
    SET_PATH.write_text(json.dumps({
        "about": "질문 유형(개념·적용·심화·확인)을 재는 세트 (11/30). 실제 학생 질문이 아니다. A는 모델이 유형을 의도하고 지은 질문, B는 이 DB의 시연용 가상 질문에서 뽑은 것. gold는 다른 계열 두 모델의 합의(A는 지은 의도와도 같을 때)이고 사람이 확인하지 않았다.",
        "generator": GENERATOR, "labelers": LABELERS, "strong": STRONG, "videos": VIDEOS, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"세트 {len(items)}개를 {SET_PATH.name}에 적었어요")


def report(items: list[dict], pred: list[str | None], model: str) -> dict:
    stats = {"model": model, "criteria": {"agree_min": AGREE_MIN, "acc_min": ACC_MIN, "precision_min": PRECISION_MIN}, "sets": {}}
    for name, label in (("A", "지은 질문"), ("B", "시연 질문")):
        idx = [i for i, it in enumerate(items) if it["set"] == name]
        both = [i for i in idx if all(items[i]["labels"].get(m) for m in LABELERS)]
        agree = [i for i in both if len({items[i]["labels"][m] for m in LABELERS}) == 1]
        gold = [i for i in idx if items[i]["gold"]]
        ok = [i for i in gold if pred[i] == items[i]["gold"]]
        s = {"n": len(idx), "labelers_agree": len(agree), "labelers_both": len(both), "gold": len(gold), "correct": len(ok),
             "gold_types": dict(Counter(items[i]["gold"] for i in gold))}
        if name == "A":
            s["labeler_matches_intent"] = {m: sum(items[i]["labels"].get(m) == items[i]["intended"] for i in idx) for m in LABELERS}
            s["agree_but_not_intent"] = sum(items[i]["labels"][LABELERS[0]] != items[i]["intended"] for i in agree)
        stats["sets"][name] = s
        print(f"\n[{name} {label}] n={len(idx)}")
        print(f"  두 모델이 같은 유형을 붙임: {len(agree)}/{len(both)} ({len(agree) / max(1, len(both)):.0%})" + (f" · 그중 지은 의도와 다름 {s['agree_but_not_intent']}" if name == "A" else ""))
        print(f"  gold {len(gold)}개 {s['gold_types']}")
        print(f"  {model}이 맞힘: {len(ok)}/{len(gold)} ({len(ok) / max(1, len(gold)):.0%})")
    gold = [i for i, it in enumerate(items) if it["gold"]]
    print(f"\n유형마다 (gold가 있는 {len(gold)}개, 두 세트 합침)   정밀도 = 그 유형이라고 한 것 중 맞음, 재현율 = 그 유형인 것 중 찾음")
    stats["types"] = {}
    for t in TYPES:
        said = [i for i in gold if pred[i] == t]
        real = [i for i in gold if items[i]["gold"] == t]
        hit = [i for i in said if items[i]["gold"] == t]
        stats["types"][t] = {"said": len(said), "real": len(real), "hit": len(hit)}
        print(f"  {t}: 정밀도 {len(hit)}/{len(said)} ({len(hit) / max(1, len(said)):.0%}) · 재현율 {len(hit)}/{len(real)} ({len(hit) / max(1, len(real)):.0%})")
    miss = [{"set": items[i]["set"], "q": items[i]["q"], "gold": items[i]["gold"], "pred": pred[i]} for i in gold if pred[i] != items[i]["gold"]]
    stats["miss"] = miss
    print(f"\n틀린 것 {len(miss)}개")
    for m in miss:
        print(f"  [{m['set']}] gold={m['gold']} → {m['pred']}: {m['q']}")
    split = [{"set": it["set"], "q": it["q"], "intended": it.get("intended"), "labels": it["labels"]} for it in items if not it["gold"]]
    stats["no_gold"] = split
    print(f"\ngold가 서지 않은 질문 {len(split)}개 (두 모델이 갈렸거나 지은 의도와 다름)")
    for m in split[:40]:
        print(f"  [{m['set']}] 의도={m['intended'] or '-'} {' / '.join(str(m['labels'].get(x)) for x in LABELERS)}: {m['q']}")
    sc = [i for i, it in enumerate(items) if it.get("strong") and all(it["strong"].get(m) for m in STRONG) and len(set(it["strong"].values())) == 1]
    sg = [i for i in sc if items[i]["gold"]]
    stats["strong"] = {"both_agree": len(sc), "with_gold": len(sg), "gold_matches": sum(items[i]["gold"] == items[i]["strong"][STRONG[0]] for i in sg),
                       "pred_matches": sum(pred[i] == items[i]["strong"][STRONG[0]] for i in sc)}
    print()
    print(f"더 센 두 모델({' · '.join(STRONG)})이 합의한 {len(sc)}개와 견줌 (받아 둔 것만)")
    print(f"  값싼 두 모델의 gold가 같은 유형: {stats['strong']['gold_matches']}/{len(sg)} · {model}이 같은 유형: {stats['strong']['pred_matches']}/{len(sc)}")
    b = stats["sets"]["B"]
    acc_all = sum(s["correct"] for s in stats["sets"].values()) / max(1, sum(s["gold"] for s in stats["sets"].values()))
    checks = {
        f"시연 질문에서 두 모델의 합의율 {AGREE_MIN:.0%} 이상": b["labelers_agree"] / max(1, b["labelers_both"]) >= AGREE_MIN,
        f"합의된 질문의 정확도 {ACC_MIN:.0%} 이상": acc_all >= ACC_MIN,
        f"유형마다 정밀도 {PRECISION_MIN:.0%} 이상": all(v["hit"] / max(1, v["said"]) >= PRECISION_MIN for v in stats["types"].values()),
    }
    stats["checks"], stats["accuracy"] = checks, acc_all
    print("\n미리 정한 기준")
    for k, v in checks.items():
        print(f"  {'통과' if v else '미달'}  {k}")
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--model", default=config.INSIGHT_MODEL)
    ap.add_argument("--json")
    a = ap.parse_args()
    if a.build:
        return build()
    items = json.loads(SET_PATH.read_text(encoding="utf-8"))["items"]
    pred: list[str | None] = [None] * len(items)
    rnd = random.Random(7)
    for video in VIDEOS:
        idx = [i for i, it in enumerate(items) if it["video"] == video]
        rnd.shuffle(idx)
        for i, t in zip(idx, classify(video, [items[i]["q"] for i in idx], a.model)):
            pred[i] = t
    stats = report(items, pred, a.model)
    if a.json:
        Path(a.json).write_text(json.dumps({"pred": pred, "stats": stats}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
