"""직접 친 다음 글이 앞 질문의 이어 질문인지 가르는 기준 (A-2, 11/26). 규칙: 짧으면(VAGUE_MAX_CHARS 이하) 이어 질문, 아니면 앞 질문과의 임베딩 유사도가 기준 이상이면 이어 질문.
서비스와 같은 답변용 임베딩(EMBED_MODEL)으로 잰다. 애매하면 새 질문으로 두는 쪽이 지금보다 나빠지지 않으므로(지금은 모두 새 질문), 이어 질문 판정의 정밀도를 먼저 본다.
사용: python -X utf8 -m eval.thread_eval [thread_set_gen.json]"""
import json
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from pathlib import Path

import numpy as np

from server import ask, config, gateway

import sys  # noqa: E402
SET = sys.argv[1] if len(sys.argv) > 1 else "thread_set.json"          # thread_set_gen.json: 모델이 쓴 쌍 (eval/thread_gen.py)
pairs = json.loads((Path(__file__).parent / SET).read_text(encoding="utf-8"))["pairs"]
texts = sorted({t for p in pairs for t in p[:2]})
vecs = dict(zip(texts, np.asarray(gateway.embed_many(texts), dtype=np.float32)))
for k, v in vecs.items():
    vecs[k] = v / max(np.linalg.norm(v), 1e-9)
rows = [(prev, nxt, lab == "follow", float(vecs[prev] @ vecs[nxt]), len(nxt) <= ask.VAGUE_MAX_CHARS) for prev, nxt, lab in pairs]
n_f = sum(r[2] for r in rows)
print(f"쌍 {len(rows)}개 (이어 질문 {n_f}, 새 질문 {len(rows) - n_f}), 모델 {config.EMBED_MODEL}, 짧은 글 기준 {ask.VAGUE_MAX_CHARS}자")
print("유사도 분포: 이어 질문 평균 %.3f (최소 %.3f), 새 질문 평균 %.3f (최대 %.3f)" % (
    np.mean([r[3] for r in rows if r[2]]), min(r[3] for r in rows if r[2]), np.mean([r[3] for r in rows if not r[2]]), max(r[3] for r in rows if not r[2])))
print(" 기준  정확도  이어질문 정밀도  재현율  (틀린 새 질문 수)")
best = None
for thr in np.arange(0.50, 0.86, 0.02):
    pred = [short or sim >= thr for _, _, _, sim, short in rows]
    tp = sum(p and r[2] for p, r in zip(pred, rows))
    fp = sum(p and not r[2] for p, r in zip(pred, rows))
    fn = sum((not p) and r[2] for p, r in zip(pred, rows))
    acc = sum(p == r[2] for p, r in zip(pred, rows)) / len(rows)
    prec = tp / (tp + fp) if tp + fp else 1.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    print(f" {thr:.2f}  {acc:.3f}   {prec:.3f}          {rec:.3f}   ({fp})")
    if prec >= 0.95 and (best is None or rec > best[2]):
        best = (round(float(thr), 2), acc, rec, prec)
print("정밀도 0.95 이상에서 재현율이 가장 높은 기준:", best)
for prev, nxt, lab, sim, short in sorted(rows, key=lambda r: -r[3]):
    if lab != (sim >= (best[0] if best else 1) or short):
        print(f"  틀림 {'이어' if lab else '새'} {sim:.3f} {prev[:20]} → {nxt[:30]}")

# 말투 단서: 「그럼·그러면·그러니까·그래서」로 시작하거나, 확인 말투(~맞죠, ~거죠, ~맞나요, ~건가요, ~는 거예요, ~될까요)로 끝나거나, 앞 질문을 가리키는 말(이거·그거·거기)
import re  # noqa: E402
CUE = re.compile(r"^(그럼|그러면|그러니까|그래서|그니까|아\s)|(맞죠|거죠|맞나요|맞아요|건가요|는\s*거예요|될까요|라는\s*거죠|란\s*거죠)\s*\??$|(이거|그거|거기|그건|이건)\b")
print("\n말투 단서 규칙 (짧은 글이거나 단서가 있으면 이어 질문):")
for name, rule in (("단서만", lambda nxt, sim, short: bool(CUE.search(nxt))),
                   ("짧음 또는 단서", lambda nxt, sim, short: short or bool(CUE.search(nxt))),
                   ("짧음 또는 단서 또는 유사도 0.80 이상", lambda nxt, sim, short: short or bool(CUE.search(nxt)) or sim >= 0.80)):
    pred = [rule(nxt, sim, short) for _, nxt, _, sim, short in rows]
    tp = sum(p and r[2] for p, r in zip(pred, rows)); fp = sum(p and not r[2] for p, r in zip(pred, rows)); fn = sum((not p) and r[2] for p, r in zip(pred, rows))
    print(f"  {name}: 정확도 {sum(p == r[2] for p, r in zip(pred, rows)) / len(rows):.3f}, 이어 질문 정밀도 {tp / (tp + fp) if tp + fp else 1:.3f}, 재현율 {tp / (tp + fn):.3f} (새 질문을 이어로 본 것 {fp})")
    for (prev, nxt, lab, sim, short), p in zip(rows, pred):
        if p and not lab:
            print(f"    새 질문인데 이어로: {prev[:18]} → {nxt}")
