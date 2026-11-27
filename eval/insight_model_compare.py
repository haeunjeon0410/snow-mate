"""교수자 화면 모델 비교(저장하지 않음): 시연 강의 두 곳에서 주제 묶음 이름 붙이기와 보충 자료 초안을 두 모델로 한 번씩."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")
os.environ.setdefault("SNOWMATE_NO_RECORD", "1")
import json
import sys
import time

from server import config, corpus, gateway, insights, supplement

corpus.FORCE_DEMO = True
VIDEOS = {"재무 11주차(1)": "6af3309a33897", "알고 3주차": "6aa8d82159f4f"}
out = []
for name, vid in VIDEOS.items():
    saved = insights.cached(vid, stale_ok=True) or {}
    picks = [c["label"] for c in (saved.get("clusters") or []) if c["size"] >= 3][:2]
    for model in ("gemini-3.1-flash-lite", "gpt-6-luna"):
        config.INSIGHT_MODEL = model
        row = {"lecture": name, "model": model}
        t = time.perf_counter()
        try:
            data = insights._compute(vid, llm=lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens, model=model))
            row.update(topics_sec=round(time.perf_counter() - t, 1), topics=len(data["clusters"]), partial=bool(data.get("_merge_partial")),
                       not_content=data.get("not_content"), labels=[f"{c['label']}({c['size']})" for c in data["clusters"][:7]])
        except Exception as e:
            row.update(topics_err=str(e)[:200])
        t = time.perf_counter()
        try:
            d = supplement.draft(vid, picks)
            row.update(draft_sec=round(time.perf_counter() - t, 1), checker=supplement.check_model(), points=len(d["points"]), extra=sum(bool(p.get("extra")) for p in d["points"]),
                       flags=[p.get("flag") for p in d["points"]], table=bool(d.get("table")), chart=bool(d.get("chart")), heading=d.get("heading"), title=d.get("title"),
                       dropped=len(d.get("dropped") or []), sample=[p["text"][:150] for p in d["points"][:3]])
        except Exception as e:
            row.update(draft_err=f"{type(e).__name__}: {str(e)[:200]}")
        out.append(row)
        print(json.dumps(row, ensure_ascii=False, indent=1))
        sys.stdout.flush()
