"""질문을 나누는 기준이 실제로 어떻게 가르는지 잰다 (11/28, ADR-0054). 「이 질문이 수업 내용인가」를 서비스가 두 군데서 판단한다:
  J. 답할 때의 갈래: 내용/운영/막연/무관 (route._judge_kind, 답변 모델). 영상 질문과 강좌 홈 질문이 같은 판정을 쓴다.
     (ADR-0054 전에는 영상 질문은 관련/무관, 강좌 홈 질문은 내용/운영/무관으로 따로 갈랐다: 그때의 수치는 F131)
  C. 교수자 화면의 묶음: 수업 내용/그 밖 (insights.merge_and_label, 교수자 화면 모델) — 실제 흐름대로 임베딩으로 1차 묶음을 만든 뒤 모델이 합치고 kind를 정한다
세트(eval/question_kind_set.json)는 사람이 지은 질문 48개에 「교수자가 이 질문으로 무엇을 할 수 있나」로 gold를 붙인 것이다. 실제 학생 질문이 아니고 한 과목이다.
보는 것: 갈래마다 J·C가 무엇이라고 했는지, J가 기대한 갈래를 맞힌 수(시험·진로와의 관계를 묻는 질문은 기대 갈래를 정하지 않았다), 「주제로 삼을 질문인가」에 대한 J와 C의 정확도, 둘이 다르게 본 질문.
J는 서비스에서는 근거를 못 찾았을 때만 불린다(여기서는 모든 질문에 부른다).
사용: python -X utf8 -m eval.question_kind_eval [--models gpt-6-luna,gemini-3.1-flash-lite] [--json 결과.json]   (작은 모델 호출 약 50번 + 임베딩, 어림 10크레딧)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_RECORD"] = "1"
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from server import config, corpus, gateway, insights, route

SET = json.loads((Path(__file__).parent / "question_kind_set.json").read_text(encoding="utf-8"))
KINDS = list(SET["gold"])
EXPECT = {"content": "content", "admin": "admin", "vague": "vague", "unrelated": "unrelated", "platform": "unrelated"}      # gold → 답할 때의 갈래. relevance(시험·진로와의 관계)는 정하지 않았다


def cluster_kinds(texts: list[str], model: str) -> tuple[list[str], int, int]:
    """교수자 화면과 같은 길: 1차 묶음(임베딩) → 모델이 합치고 kind. (질문마다 'content' | 'other' | 'fallback'(모델이 답하지 못함), 1차 묶음 수, 합친 묶음 수)."""
    vecs = gateway.embed(texts, model=config.CLUSTER_EMBED_MODEL)          # 묶음 기준(MICRO_SIM)은 묶음용 임베딩 모델의 점수에 맞춰져 있다
    micro = insights.cluster_indices(vecs, config.MICRO_SIM)
    groups = insights.merge_and_label(micro, texts, llm=lambda m, max_tokens: gateway.chat(m, max_tokens=2500, model=model))
    out = [""] * len(texts)
    for g in groups:
        for i in g["members"]:
            out[i] = "fallback" if g.get("fallback") else "other" if g.get("other") else "content"
    return out, len(micro), len(groups)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=config.INSIGHT_MODEL)
    ap.add_argument("--json")
    a = ap.parse_args()
    items = SET["items"]
    texts = [it["q"] for it in items]
    gold = [it["gold"] for it in items]
    meta = corpus.get_meta(SET["video"])
    if not meta["course"]:
        raise SystemExit(f"이 DB에 강의 {SET['video']}의 강좌 정보가 없어요")
    ask = lambda m: gateway.chat(m, max_tokens=8)          # noqa: E731  서비스와 같은 호출(판정기를 넘기면 기억하지 않는다)
    J = [route._judge_kind(meta, q, ask) or "failed" for q in texts]
    C = {}
    for model in dict.fromkeys(m for m in a.models.split(",") if m):
        C[model], micro, merged = cluster_kinds(texts, model)
        print(f"[C {model}] 1차 묶음 {micro}개 → 합친 묶음 {merged}개")
    print(f"\n갈래마다 무엇이라고 했나 (n={len(items)})")
    for k in KINDS:
        idx = [i for i, g in enumerate(gold) if g == k]
        line = f"  {k:9s} n={len(idx):2d} | J {dict(Counter(J[i] for i in idx))}"
        for model, c in C.items():
            line += f" | C[{model}] {dict(Counter(c[i] for i in idx))}"
        print(line)
    stats = {}
    exp = [i for i in range(len(items)) if gold[i] in EXPECT]
    miss = [{"q": texts[i], "gold": gold[i], "J": J[i]} for i in exp if J[i] != EXPECT[gold[i]]]
    stats["J 기대한 갈래"] = {"n": len(exp), "correct": len(exp) - len(miss), "miss": miss}
    print(f"\nJ가 기대한 갈래를 맞힌 수 (시험·진로와의 관계 6개 제외): {len(exp) - len(miss)}/{len(exp)}")
    for m in miss:
        print(f"      [{m['gold']}] J={m['J']}: {m['q']}")
    topic = [g == "content" for g in gold]                  # 주제로 삼을 질문인가

    def acc(name, pred, skip=()):
        idx = [i for i in range(len(items)) if gold[i] not in skip and pred[i] is not None]
        ok = sum(pred[i] == topic[i] for i in idx)
        fp = [texts[i] for i in idx if pred[i] and not topic[i]]
        fn = [texts[i] for i in idx if not pred[i] and topic[i]]
        stats[name] = {"n": len(idx), "correct": ok, "topic_but_not": fn, "not_but_topic": fp}
        print(f"  {name}: {ok}/{len(idx)} 맞음 · 주제가 아닌데 주제로 봄 {len(fp)} · 주제인데 뺌 {len(fn)}")
        for q in fp:
            print(f"      주제로 봄: {q}")
        for q in fn:
            print(f"      뺌: {q}")
    print("\n「주제로 삼을 질문인가」 (gold가 content인가)")
    acc("J 내용/운영/막연/무관", [None if x == "failed" else x == "content" for x in J])
    for model, c in C.items():
        acc(f"C[{model}] 수업 내용/그 밖 (무관 갈래 제외: 무관 질문은 기록되지 않아 묶음에 오지 않는다)", [None if x == "fallback" else x == "content" for x in c], skip=("unrelated",))
    print("\nJ와 C가 다르게 본 질문 (무관 갈래 제외)")
    diff = defaultdict(list)
    for model, c in C.items():
        for i in range(len(items)):
            if gold[i] != "unrelated" and J[i] != "failed" and c[i] != "fallback" and (J[i] == "content") != (c[i] == "content"):
                diff[model].append({"q": texts[i], "gold": gold[i], "J": J[i], "C": c[i]})
        print(f"  C[{model}]: {len(diff[model])}개")
        for d in diff[model]:
            print(f"      [{d['gold']}] J={d['J']} C={d['C']}: {d['q']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"n": len(items), "J": J, "C": C, "gold": gold, "stats": stats, "diff": diff}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
