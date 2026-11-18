"""용어 보정(T30d)의 교차 검증: 보정으로 바뀐 곳마다, 만든 쪽(GPT 계열)과 다른 계열의 모델 둘(Google, xAI)이 「받아쓰기 오류를 맞게 고쳤나」를 독립적으로 판정한다.
사용: python -X utf8 -m eval.term_review   (먼저 python -m eval.term_eval <영상>...로 eval/out/term_<영상>.json을 만들어 둔다. 실제 Gateway를 부른다)
일치(둘 다 맞음 / 둘 다 틀림)와 불일치를 세어 준다. 불일치는 더 엄격한 모델 하나가 한 번 더 본다. 합의는 정답의 증거가 아니라 확인 우선순위다 (ADR-0009)."""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import corpus, gateway  # noqa: E402

OUT = Path(__file__).parent / "out"
REVIEWERS = ["gemini-3.1-flash-lite", "grok-4-1-fast"]
TIEBREAK = "grok-4.7"
SYSTEM = ("너는 대학 강의 대본 검토자다. 음성 인식이 소리가 비슷한 다른 말로 틀리게 받아쓴 전문 용어를 고친 변경 하나를 검토한다. "
          "[용어 목록]은 이 강의 자료에 나오는 용어다. [원문]은 받아쓴 그대로, [고침]은 변경을 적용한 글이다. "
          "고침이 원래 교수님이 말했을 용어를 맞게 되살렸으면 correct, 원문이 맞았는데 틀리게 바꿨거나 뜻이 달라졌거나 어색해졌으면 wrong, 글만으로 판단할 수 없으면 unsure. "
          "조사가 어색해진 것(예: 「리스료을」)은 용어가 맞으면 correct로 하고 why에 적는다. "
          '답은 JSON 한 줄로만: {"verdict": "correct"|"wrong"|"unsure", "why": "한 문장"}')


def context(text: str, old: str, new: str, width: int = 70):
    i = text.find(old)
    if i < 0:
        return None
    lo, hi = max(0, i - width), min(len(text), i + len(old) + width)
    return text[lo:hi], text[lo:i] + new + text[i + len(old):hi]


def ask(model, terms, before, after):
    msg = f"[용어 목록]\n{', '.join(terms[:60])}\n\n[원문]\n{before}\n\n[고침]\n{after}"
    for _ in range(2):
        try:
            out = gateway.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": msg}], max_tokens=300, model=model)
            m = re.search(r"\{.*?\}", out, re.S)
            d = json.loads(m.group(0))
            if d.get("verdict") in ("correct", "wrong", "unsure"):
                return d["verdict"], str(d.get("why", ""))
        except Exception:
            continue
    return "unsure", "응답 오류"


def main(videos):
    items = []
    for vid in videos:
        r = json.loads((OUT / f"term_{vid}.json").read_text(encoding="utf-8"))
        with corpus.connect() as con:
            texts = {cid: t for cid, t in con.execute("SELECT id, text FROM chunks WHERE video_id=? AND kind='speech'", (vid,))}
        for cid, old, new in r["changes"]:
            c = context(texts.get(cid, ""), old, new)
            if c:
                items.append({"video": vid, "chunk": cid, "old": old, "new": new, "before": c[0], "after": c[1], "terms": r["terms"]})
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda it: [ask(m, it["terms"], it["before"], it["after"]) for m in REVIEWERS], items))
    agree_ok = agree_bad = split = 0
    rows = []
    for it, r in zip(items, res):
        v = [x[0] for x in r]
        if v[0] == v[1] == "correct":
            agree_ok += 1
        elif v[0] == v[1] == "wrong":
            agree_bad += 1
        else:
            split += 1
            tb = ask(TIEBREAK, it["terms"], it["before"], it["after"])
            it["tiebreak"] = tb
        it["verdicts"] = r
        rows.append(it)
    print(f"변경 {len(items)}곳: 둘 다 맞음 {agree_ok}, 둘 다 틀림 {agree_bad}, 엇갈림 {split}")
    for it in rows:
        v = [x[0] for x in it["verdicts"]]
        if not (v[0] == v[1] == "correct"):
            print(f"  {it['old']!r} → {it['new']!r}  {v} {it.get('tiebreak', '')[:1]}  | {it['verdicts'][0][1][:60]} / {it['verdicts'][1][1][:60]}")
    (OUT / "term_review.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:] or ["fin2-w11-1", "fin2-w11-2", "6aa8d82159f4f", "6ab47b791f539"])
