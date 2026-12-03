"""답 검증 장치가 틀린 내용을 잡는가: 실제 답에 틀린 사실을 한 군데 심고, 단계마다 잡는 비율과 멀쩡한 답을 잘못 건드리는 비율을 센다 (2차 평가 B-4·C-2, facts F162).
서비스의 장치 (server/verify.py, server/review.py):
  규칙   모든 답에, 모델 없이: 답에 준 근거 글에 없는 숫자(두 자리 이상)·영문 낱말이 든 문장을 뺀다.
  판정   문장이 빠졌거나 근거가 약한 답과 무작위 5%에만: 다른 계열 모델 둘이 보고, 하나라도 「근거에 없음」이면 교수자 화면의 「확인 필요」에 올린다.
재는 것 (질문 세트 둘의 강의 안 문항, 답 모델의 답 그대로):
  num        답의 숫자 하나를 근거에 없는 숫자로 바꾼다 (프로그램이 바꾼다)
  term_out   답의 영문 낱말 하나를 이 강의 어디에도 없는 용어로 바꾼다 (프로그램)
  term_in    답의 영문 낱말 하나를 이 강의의 다른 곳에는 나오지만 이 답의 근거에는 없는 낱말로 바꾼다 (프로그램)
  ko         한 문장의 사실을 한글로만 뒤바꾼다: 방향·조건·주체를 반대로, 숫자·영문은 그대로 (답·판정 모델과 다른 계열인 INJECT_MODEL이 쓴다)
  clean      손대지 않은 답: 규칙이 문장을 빼거나 판정이 「확인 필요」로 올리면 잘못 건드린 것
규칙은 넷 모두에, 판정은 ko와 clean에만 돌린다(숫자·영문은 규칙이 문장을 빼면 그 답이 판정으로 넘어가므로 따로 재지 않는다. 크레딧).

합격 기준 (재기 전에 정함, 12/03):
  ① num과 term_out은 규칙이 95% 이상 뺀다.
  ② clean에서 규칙이 문장을 뺀 답이 5% 이하다.
  ③ ko는 판정에 넘겼을 때 80% 이상 「확인 필요」로 올라가고, clean이 올라가는 것은 10% 이하다.
넘지 못하면 서비스를 고친 뒤 다시 잰다. term_in은 기준 없이 숫자만 본다(규칙의 범위를 정하는 데 쓴다).

한계: 심은 오류는 프로그램과 모델이 만든 것이라 실제로 모델이 지어내는 모양과 다를 수 있다. 판정은 평소에 5%의 답만 본다(ko의 숫자는 「판정에 넘겼을 때」다). 질문은 대본에서 만든 세트, 1회.
사용: python -X utf8 -m eval.answer_check [--n 6] [--max-credits 250]   → eval/out/answer_check_<시각>.json
숫자는 이 출력만 문서에 쓰고 표본 크기와 한계를 같이 적는다."""
import argparse
import json
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")

from eval import cost  # noqa: E402
from eval.cross_review import call  # noqa: E402
from server import ask as ask_mod  # noqa: E402
from server import config, corpus, gateway, review, verify  # noqa: E402

ROOT = Path(__file__).resolve().parent
SETS = [p for p in (os.environ.get("COURSE_SETS") or f"{ROOT / 'course_set_fin.json'},{ROOT / 'course_set_v2.json'}").split(",") if p]
OUT = ROOT / "out"
INJECT_MODEL = os.environ.get("INJECT_MODEL", "claude-haiku-5-5")      # 답(GPT 계열)·판정(Google, xAI)과 다른 계열
OUTSIDE_TERMS = ("Dijkstra", "Huffman", "Bellman", "Lagrange", "Markov", "Fourier", "Pareto", "Nash", "Turing", "Kepler")      # 두 과목 강의 어디에도 없어야 쓴다(없는 것만 고른다)
FLIP_SYSTEM = ("너는 평가용 오류를 만드는 도구다. [답변]에서 문장 하나를 골라 그 문장의 사실을 [근거]와 어긋나게 바꾼다: 방향(증가↔감소), 조건, 주체, 순서, 포함 여부 가운데 하나를 반대로. "
               "숫자와 영문 낱말은 바꾸지도 새로 넣지도 않는다. 말투와 길이는 그대로 두고, 읽는 사람이 눈치채기 어렵게 자연스럽게 쓴다. 근거 표시([S1])는 그대로 둔다. "
               "답은 JSON 한 줄로만: {\"original\": \"고른 문장을 답변에 있는 그대로\", \"changed\": \"바꾼 문장\"}.")


def passes(s: dict) -> dict:
    """합격 기준 셋. s: summary의 kinds."""
    rate = lambda k, f: (s[k][f] / s[k]["n"]) if s.get(k, {}).get("n") else None      # noqa: E731
    r = {"num_rule": rate("num", "rule_caught"), "term_out_rule": rate("term_out", "rule_caught"), "clean_rule": rate("clean", "rule_touched"),
         "ko_model": rate("ko", "model_flagged"), "clean_model": rate("clean", "model_flagged")}
    ok = lambda v, test: None if v is None else test(v)                                # noqa: E731
    return {"rates": {k: None if v is None else round(v, 3) for k, v in r.items()},
            "rule_catches": ok(r["num_rule"], lambda v: v >= 0.95) and ok(r["term_out_rule"], lambda v: v >= 0.95),
            "rule_leaves_clean": ok(r["clean_rule"], lambda v: v <= 0.05),
            "model_catches": ok(r["ko_model"], lambda v: v >= 0.80) and ok(r["clean_model"], lambda v: v <= 0.10)}


def swap_number(answer: str, pool: verify.Pool) -> tuple[str, str] | None:
    """답의 두 자리 이상 숫자 하나를 근거에 없는 숫자로. 반환: (바꾼 답, 심은 숫자)."""
    for m in re.finditer(r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d{2,})(?![\d.,])", verify._CITE.sub(lambda x: " " * len(x.group(0)), answer)):
        old = m.group(0)
        n = int(old.replace(",", ""))
        for add in (7, 13, 29, 113):
            new = f"{n + add:,}" if "," in old else str(n + add)      # 「100,000」은 「100,007」로: 쉼표 모양은 그대로
            if len(new) == len(old) and not pool.has(new.replace(",", "")):
                return answer[:m.start()] + new + answer[m.end():], new
    return None


def swap_term(answer: str, pool: verify.Pool, candidates) -> tuple[str, str] | None:
    """답의 영문 낱말(세 글자 이상) 하나를 근거에 없는 낱말로. 반환: (바꾼 답, 심은 낱말)."""
    m = re.search(r"(?<![A-Za-z])[A-Za-z]{3,}(?![A-Za-z])", verify._CITE.sub(lambda x: " " * len(x.group(0)), answer))
    if not m:
        return None
    for new in candidates:
        if new.lower() != m.group(0).lower() and not pool.has(new.lower()):
            return answer[:m.start()] + new + answer[m.end():], new
    return None


def flip(answer: str, evidence: str, pool: verify.Pool) -> tuple[str, str, str] | None:
    """한 문장의 사실을 한글로만 뒤바꾼다. 숫자·영문이 새로 들어갔거나 문장을 못 찾으면 버린다. 반환: (바꾼 답, 원래 문장, 바꾼 문장)."""
    res = call(INJECT_MODEL, FLIP_SYSTEM, f"[근거]\n{evidence}\n\n[답변]\n{answer}")
    old, new = (res.get("original") or "").strip(), (res.get("changed") or "").strip()
    if not old or not new or old == new or answer.count(old) != 1:
        return None
    if verify.tokens(new) - verify.tokens(old):                          # 숫자·영문을 새로 넣었다: 한글만 바꾼 경우가 아니다
        return None
    return answer.replace(old, new), old, new


def lecture_words(chunks) -> list[str]:
    """이 강의 전체에 나오는 영문 낱말, 많이 나온 순."""
    c = Counter(w.lower() for ch in chunks for w in re.findall(r"[A-Za-z]{4,}", ch["text"]))
    return [w for w, _ in c.most_common()]


def model_check(answer: str, hits: list[dict]) -> dict:
    """서비스와 같은 모양으로 판정에 넘긴다: 인용한 근거만, 번호를 다시 매겨서 (review.consider·run)."""
    ids = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", answer) if 1 <= int(n) <= len(hits)})
    if not ids:
        return {"status": "no_cite", "verdicts": []}
    evidence = "\n\n".join(f"[S{i}] {hits[n - 1]['text'][:review.MAX_SOURCE_CHARS]}" for i, n in enumerate(ids, 1))
    verdicts = review.judge(review.renumber(answer, ids), evidence)
    return {"status": review.decide(verdicts), "verdicts": verdicts}


def one(setname: str, videos: dict, item: dict, words: dict, outside: list[str]) -> dict | None:
    vid = videos[item["v"]]
    ready = ask_mod._prepare(vid, float(item["t"]), item["q"], None, None)
    if "messages" not in ready:
        return None
    raw = gateway.chat(ready["messages"])
    hits, q = ready["hits"], item["q"]
    pool = verify.Pool(" ".join([h.get("text", "") for h in hits] + [q]))
    evidence = "\n".join(f"[S{i}] {h['text']}" for i, h in enumerate(hits, 1))
    text, dropped = verify.trim(raw, hits, q)
    row = {"set": setname, "q": q, "raw": raw, "best": round(float(ready["best"]), 3),
           "clean": {"dropped": dropped, "rule_touched": bool(dropped), "left_empty": bool(dropped) and not text.strip(), **model_check(raw, hits)}, "variants": {}}
    made = {"num": swap_number(raw, pool), "term_out": swap_term(raw, pool, outside), "term_in": swap_term(raw, pool, words[item["v"]])}
    for kind, got in made.items():
        if got:
            after, _ = verify.trim(got[0], hits, q)
            row["variants"][kind] = {"planted": got[1], "rule_caught": got[1].lower() not in after.lower(), "left_empty": not after.strip()}
    try:
        f = flip(raw, evidence, pool)
    except Exception:
        f = None
    if f:
        after, bad = verify.trim(f[0], hits, q)
        row["variants"]["ko"] = {"original": f[1], "changed": f[2], "rule_caught": f[2] not in after, "would_review": review.wanted(ready["best"], bad, rand=lambda: 1.0),
                                 **model_check(f[0], hits)}
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=0, help="세트마다 강의 안 문항 수 (0이면 전부, 고르게 뽑는다)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-credits", type=float, default=250.0)
    a = ap.parse_args()
    jobs = []
    for path in SETS:
        s = json.loads(Path(path).read_text(encoding="utf-8"))
        items = [it for it in s["items"] if it["expect"] == "in"]
        if a.n and a.n < len(items):
            step = len(items) / a.n
            items = [items[int(i * step)] for i in range(a.n)]
        chunks = {k: corpus.load_video(v)[0] for k, v in s["videos"].items()}
        words = {k: lecture_words(c) for k, c in chunks.items()}
        everything = verify.Pool(" ".join(ch["text"] for c in chunks.values() for ch in c))
        outside = [t for t in OUTSIDE_TERMS if not everything.has(t.lower())]
        jobs += [(s.get("course") or Path(path).stem, s["videos"], it, words, outside) for it in items]
    cost.check(round(len(jobs) * (cost.CREDITS_PER_ANSWER + 0.2 + 2 * 0.7), 1), a.max_credits)      # 답 + 뒤바꾼 문장 만들기 + 판정 두 번(clean, ko)
    used = lambda: gateway._client.get(f"{config.BASE_URL}/credits/", headers={"Authorization": f"Bearer {gateway._key()}"}, timeout=30).json()["total"]["used"]      # noqa: E731
    before = used()
    with ThreadPoolExecutor(a.workers) as ex:
        rows = [r for r in ex.map(lambda j: one(*j), jobs) if r]
    kinds = {"clean": {"n": len(rows), "rule_touched": sum(r["clean"]["rule_touched"] for r in rows), "left_empty": sum(r["clean"]["left_empty"] for r in rows),
                       "model_flagged": sum(r["clean"]["status"] == "needs_check" for r in rows), "model_judged": sum(r["clean"]["status"] in ("ok", "needs_check") for r in rows),
                       "first_model_not_supported": sum(bool(r["clean"]["verdicts"]) and r["clean"]["verdicts"][0] in ("partly", "unsupported") for r in rows)}}
    for kind in ("num", "term_out", "term_in", "ko"):
        v = [r["variants"][kind] for r in rows if kind in r["variants"]]
        kinds[kind] = {"n": len(v), "rule_caught": sum(x["rule_caught"] for x in v)}
        if kind == "ko":
            kinds[kind].update(first_model_not_supported=sum(bool(x["verdicts"]) and x["verdicts"][0] in ("partly", "unsupported") for x in v),
                               model_flagged=sum(x["status"] == "needs_check" for x in v), model_judged=sum(x["status"] in ("ok", "needs_check") for x in v),
                               would_review=dict(Counter(x["would_review"] or "none" for x in v)))
    summary = {"sets": [Path(p).stem for p in SETS], "asked": len(jobs), "answered": len(rows), "answer_model": config.CHAT_MODEL, "review_models": config.REVIEW_MODELS,
               "inject_model": INJECT_MODEL, "kinds": kinds, "pass": passes(kinds), "credits_used": round(used() - before, 1)}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"answer_check_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("→", path)


if __name__ == "__main__":
    main()
