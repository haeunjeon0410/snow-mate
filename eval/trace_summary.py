"""Phoenix에 남은 단계 기록으로 질문당 시간·토큰·비용을 낸다 (server/trace.py가 남긴 것).
- 질문(question) 단위: 끝까지 걸린 시간, 갈래, 그 질문 아래 게이트웨이 호출들의 토큰. 답 경로 비용 = 그 질문 아래 호출만(채점 호출은 질문 밖이라 따로 센다).
- 단계: 임베딩, 답 호출(첫 글자는 흘려보낼 때만), 확인.
- 비용: 게이트웨이 모델 목록의 단가(크레딧/1천 토큰, F28, prices.json으로 넘김)와 토큰으로 셈한다. 아래 출력의 「$」와 「USD」는 per_tokens를 100만으로 둔 값이라, 크레딧은 그 1,000배다(11/25 정정).
사용(Phoenix 가상환경에서): ../phoenix/Scripts/python eval/trace_summary.py <프로젝트> <prices.json>"""
import json
import statistics as st
import sys
from collections import defaultdict

from phoenix.client import Client

project, price_file = sys.argv[1], sys.argv[2]
prices = json.load(open(price_file, encoding="utf-8"))
df = Client(base_url="http://127.0.0.1:6006").spans.get_spans_dataframe(project_identifier=project, limit=100000)
df["ms"] = (df["end_time"] - df["start_time"]).dt.total_seconds() * 1000


def attrs(row):
    v = row.get("attributes.snowmate")
    return v if isinstance(v, dict) else {}


def num(v):
    return float(v) if v is not None and v == v else 0.0


def cost(model, pin, pout):
    p = prices.get(model) or {}
    return (pin * (p.get("input") or 0) + pout * (p.get("output") or 0)) / (p.get("per_tokens") or 1e6)


def q(xs, f):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(f * len(xs)))], 2) if xs else None


roots = df[df["name"] == "question"]
in_trace = set(roots["context.trace_id"])
calls = df[df["name"].str.startswith("gateway")]
by_model = defaultdict(lambda: [0, 0, 0, 0.0])                       # 호출 수, 입력 토큰, 출력 토큰, USD
per_q = defaultdict(lambda: [0.0, 0, 0])                              # 질문별 USD, 입력, 출력
for _, c in calls.iterrows():
    m = c.get("attributes.llm.model_name") or "?"
    pin, pout = num(c.get("attributes.llm.token_count.prompt")), num(c.get("attributes.llm.token_count.completion"))
    usd = cost(m, pin, pout)
    side = "answer" if c["context.trace_id"] in in_trace else "outside(judge 등)"
    k = (side, m)
    by_model[k][0] += 1; by_model[k][1] += pin; by_model[k][2] += pout; by_model[k][3] += usd
    if side == "answer":
        per_q[c["context.trace_id"]][0] += usd; per_q[c["context.trace_id"]][1] += pin; per_q[c["context.trace_id"]][2] += pout

groups = defaultdict(list)
for _, r in roots.iterrows():
    a = attrs(r)
    route = a.get("route") or ("insufficient" if a.get("insufficient") else "answered")
    groups["answered" if route in ("answered", None) and not a.get("insufficient") else route].append((r["ms"] / 1000, per_q[r["context.trace_id"]]))
print(f"질문 {len(roots)}개 (프로젝트 {project})")
for g, xs in sorted(groups.items()):
    secs = [x[0] for x in xs]; usd = [x[1][0] for x in xs]
    print(f"  {g:<12} n={len(xs):3}  시간 중앙 {q(secs, .5)}s  p90 {q(secs, .9)}s  최대 {round(max(secs), 1)}s  | 답 경로 비용 중앙 ${st.median(usd):.6f}  평균 입력 {st.mean(x[1][1] for x in xs):.0f}토큰 출력 {st.mean(x[1][2] for x in xs):.0f}토큰")
emb = calls[calls["name"] == "gateway/embeddings"]["ms"] / 1000
llm = calls[calls["name"].str.contains("chat") & calls["context.trace_id"].isin(in_trace)]["ms"] / 1000
print(f"단계: 질문 임베딩 중앙 {q(list(emb), .5)}s p90 {q(list(emb), .9)}s | 답 모델 호출 n={len(llm)} 중앙 {q(list(llm), .5)}s p90 {q(list(llm), .9)}s 최대 {round(llm.max(), 1) if len(llm) else None}s")
calls_per_q = calls[calls["context.trace_id"].isin(in_trace) & calls["name"].str.contains("chat")].groupby("context.trace_id").size()
print(f"질문당 답 모델 호출 수: 1번 {int((calls_per_q == 1).sum())}, 2번 {int((calls_per_q == 2).sum())}, 3번 이상 {int((calls_per_q >= 3).sum())}")
print("모델별 (호출, 입력, 출력, USD):")
tot = 0.0
for (side, m), (n, pin, pout, usd) in sorted(by_model.items()):
    tot += usd
    print(f"  {side:<18} {m:<24} {n:5}  {pin:9.0f}  {pout:8.0f}  ${usd:.4f}")
print(f"합계 ${tot:.4f}")
