"""판정 입력의 인용 번호가 판정을 바꾸는가 (F126, ADR-0052).
서비스의 답 판정(server/review.py)은 인용한 근거만 [S1]부터 다시 세어 주면서 답에는 원래 번호([S6], [S7])를 남겼다. 저장된 판정 기록에서 번호가 어긋난 답을 골라
첫 판정 모델에게 같은 답·같은 근거를 두 가지로 보여 준다: 어긋난 번호(고치기 전 입력) / 맞춘 번호(고친 뒤 입력).
근거가 160자 발췌로 저장된 가상 항목(F127)은 번호 말고도 근거가 달라지므로 빼고, 근거 원문이 저장된 실제 항목만 쓴다.

사용: python -X utf8 -m eval.review_cites <DB 경로> [--n 3] [--ids 4,6]
비용: 항목 수 × 2 × n회, 한 번에 약 0.3크레딧 (실제 판정 모델을 부른다, 결과는 저장하지 않는다)."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")          # 같은 입력을 여러 번 물어 흔들림을 본다
import argparse
import json
import re
import sqlite3
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from server import config, review


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--ids", default="")
    a = ap.parse_args()
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    want = {int(x) for x in a.ids.split(",") if x}
    items = []
    for rid, answer, src, status, syn in con.execute("SELECT id, answer, sources, status, synthetic FROM reviews ORDER BY id"):
        sources = json.loads(src)
        cited = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", answer or "")})
        if (want and rid not in want) or syn or len(cited) != len(sources) or cited == list(range(1, len(sources) + 1)):
            continue                                          # 번호가 이미 맞거나(어긋남이 없다) 번호를 맞출 수 없는 항목
        evidence = "\n\n".join(f"[S{i}] {s['text'][:review.MAX_SOURCE_CHARS]}" for i, s in enumerate(sources, 1))
        items.append({"id": rid, "stored": status, "evidence": evidence, "어긋난 번호": answer, "맞춘 번호": review.renumber(answer, cited)})
    model = config.REVIEW_MODELS[0]
    jobs = [(it, kind) for it in items for kind in ("어긋난 번호", "맞춘 번호") for _ in range(a.n)]
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda j: (j[0]["id"], j[1], review._ask(model, j[0][j[1]], j[0]["evidence"])), jobs))
    rows = []
    for it in items:
        row = {"id": it["id"], "stored": it["stored"]}
        for kind in ("어긋난 번호", "맞춘 번호"):
            row[kind] = dict(Counter(v for rid, k, v in got if rid == it["id"] and k == kind))
        rows.append(row)
        print(f"#{it['id']} (저장된 상태 {it['stored']}): 어긋난 번호 {row['어긋난 번호']} / 맞춘 번호 {row['맞춘 번호']}")
    total = {kind: dict(Counter(v for _, k, v in got if k == kind)) for kind in ("어긋난 번호", "맞춘 번호")}
    print(f"합계 (답 {len(items)}개 × {a.n}회, 판정 모델 {model}): {total}")
    out = config.ROOT / "eval" / "out" / f"review_cites_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"model": model, "n": a.n, "rows": rows, "total": total}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
