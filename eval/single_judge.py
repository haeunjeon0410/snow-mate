"""모든 답을 값싼 판정 모델 하나가 보게 바꾼다면 어느 모델이 되나 (F165의 한계: 지금은 판정 모델 둘이 답의 약 5%만 본다).
eval/answer_check.py와 같은 답·같은 심은 오류(한글로만 뒤바꾼 문장)를 쓴다. 답·뒤바꾸기 호출은 그때의 캐시를 다시 읽어 크레딧이 들지 않고,
후보 모델의 판정만 캐시 없이 새로 불러 모델마다 잔액 차이로 크레딧을 잰다. 판정에 주는 글은 서비스와 같다(review.SYSTEM, 인용한 근거만, 번호 다시 매김).
한 모델 판정이므로 partly·unsupported면 「확인 필요」로 본다.

합격 기준 (재기 전에 정함, 12/03):
  ① 한글로 뒤바꾼 답을 80% 이상 「확인 필요」로 본다.
  ② 손대지 않은 답을 「확인 필요」로 보는 것이 5% 이하다(모든 답에 돌리면 오경보가 그대로 교수자 화면에 쌓인다).
  ③ 답 하나에 더하는 크레딧이 0.25 이하다(질문 1건 약 0.53, F136: 1.5배 안).
통과한 모델 가운데 가장 싼 것을 고른다. 없으면 판정 지시를 고쳐 다시 잰다.
한계: answer_check와 같다. 뒤바꾼 문장은 claude-haiku-5-5가 썼다: 같은 계열인 claude 후보는 유리할 수 있어 따로 표시한다.
사용: python -X utf8 -m eval.single_judge [모델 ...]   → eval/out/single_judge_<시각>.json"""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")

from eval import answer_check as ac  # noqa: E402
from server import ask as ask_mod  # noqa: E402
from server import config, corpus, gateway, review  # noqa: E402

CANDIDATES = ["gemini-3.1-flash-lite", "grok-4-1-fast", "qwen3.8-flash", "glm-5.3-flash", "claude-haiku-5-5"]
SAME_FAMILY_AS_INJECTOR = {"claude-haiku-5-5"}


def passes(n_ko: int, flagged_ko: int, n_clean: int, flagged_clean: int, credits_per_answer: float) -> dict:
    return {"catches": flagged_ko / n_ko >= 0.80 if n_ko else None, "few_false_alarms": flagged_clean / n_clean <= 0.05 if n_clean else None,
            "cheap": credits_per_answer <= 0.25}


def verdict(model: str, answer: str, hits: list[dict]) -> str:
    """서비스의 판정 한 번(review._ask)과 같은 글을 캐시 없이 보낸다. 근거 표시가 없으면 판정하지 않는다."""
    ids = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", answer) if 1 <= int(n) <= len(hits)})
    if not ids:
        return "no_cite"
    evidence = "\n\n".join(f"[S{i}] {hits[n - 1]['text'][:review.MAX_SOURCE_CHARS]}" for i, n in enumerate(ids, 1))
    payload = {"model": model, "max_tokens": 400, "temperature": 0.1,
               "messages": [{"role": "system", "content": review.SYSTEM}, {"role": "user", "content": f"[근거]\n{evidence}\n\n[답변]\n{review.renumber(answer, ids)}"}]}
    try:
        out = (gateway._post_uncached("/chat/completions/", payload)["choices"][0]["message"]["content"] or "")
        m = re.search(r"\{.*\}", out, re.S)
        v = json.loads(m.group(0)).get("verdict") if m else None
    except Exception:
        return "error"
    return v if v in ("supported", "partly", "unsupported") else "error"


def main(models):
    jobs = []
    for path in ac.SETS:
        s = json.loads(Path(path).read_text(encoding="utf-8"))
        items = [it for it in s["items"] if it["expect"] == "in"]
        chunks = {k: corpus.load_video(v)[0] for k, v in s["videos"].items()}
        words = {k: ac.lecture_words(c) for k, c in chunks.items()}
        everything = ac.verify.Pool(" ".join(ch["text"] for c in chunks.values() for ch in c))
        outside = [t for t in ac.OUTSIDE_TERMS if not everything.has(t.lower())]
        jobs += [(s.get("course") or Path(path).stem, s["videos"], it, words, outside) for it in items]
    used = lambda: gateway._client.get(f"{config.BASE_URL}/credits/", headers={"Authorization": f"Bearer {gateway._key()}"}, timeout=30).json()["total"]["used"]      # noqa: E731
    t0 = used()
    with ThreadPoolExecutor(6) as ex:                                   # answer_check와 같은 답·뒤바꾼 문장 (캐시)
        rows = list(ex.map(lambda j: ac.one(*j), jobs))
        hits = list(ex.map(lambda j: ask_mod._prepare(j[1][j[2]["v"]], float(j[2]["t"]), j[2]["q"], None, None).get("hits") or [], jobs))
    cases = [(r, h) for r, h in zip(rows, hits) if r]
    print(f"답 {len(cases)}개 (캐시에서, 크레딧 {used() - t0:.1f})", flush=True)
    result = {}
    for model in models:
        before = used()
        with ThreadPoolExecutor(6) as ex:
            clean = list(ex.map(lambda c: verdict(model, c[0]["raw"], c[1]), cases))
            ko_cases = [(c[0]["variants"]["ko"], c[1], c[0]) for c in cases if "ko" in c[0]["variants"]]
            ko = list(ex.map(lambda c: verdict(model, c[2]["raw"].replace(c[0]["original"], c[0]["changed"]), c[1]), ko_cases))
        time.sleep(3)
        spent = used() - before
        flag = lambda v: v in ("partly", "unsupported")                # noqa: E731
        judged_clean = [v for v in clean if v not in ("no_cite", "error")]
        judged_ko = [v for v in ko if v not in ("no_cite", "error")]
        per = spent / max(1, len(judged_clean) + len(judged_ko))
        result[model] = {"clean": {"n": len(judged_clean), "flagged": sum(map(flag, judged_clean)), "error": clean.count("error")},
                         "ko": {"n": len(judged_ko), "flagged": sum(map(flag, judged_ko)), "error": ko.count("error")},
                         "credits": round(spent, 2), "credits_per_answer": round(per, 4), "same_family_as_injector": model in SAME_FAMILY_AS_INJECTOR,
                         "verdicts": {"clean": clean, "ko": ko}}
        r = result[model]
        r["pass"] = passes(r["ko"]["n"], r["ko"]["flagged"], r["clean"]["n"], r["clean"]["flagged"], per)
        print(model, {k: r[k] for k in ("clean", "ko", "credits", "credits_per_answer", "pass")}, flush=True)
    ok = [m for m in models if all(result[m]["pass"].values())]
    summary = {"answers": len(cases), "candidates": {m: {k: v for k, v in result[m].items() if k != "verdicts"} for m in models},
               "passing": ok, "cheapest_passing": min(ok, key=lambda m: result[m]["credits_per_answer"]) if ok else None}
    ac.OUT.mkdir(exist_ok=True)
    path = ac.OUT / f"single_judge_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"summary": summary, "detail": result}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("→", path)


if __name__ == "__main__":
    main(sys.argv[1:] or CANDIDATES)
