"""보충 자료 (순환 둘째 단계, ADR-0043): 교수자가 「많이 나온 주제」 하나를 골라 누르면 그 주제의 보충 자료 초안을 만들고, 고쳐서 올리면 다음 강의를 여는 학생에게 보인다.
- 초안은 누를 때만 만든다(모델 한 번). 미리 만들어 두지 않는다: 아무도 안 보는 초안에 크레딧을 쓰지 않으려고(ADR-0030).
- 재료는 그 주제의 대표 질문으로 찾은 이 강의의 근거(강의자료 쪽, 교수님 설명)뿐이다. AI가 지식을 보태지 않는다. 항목마다 근거 번호를 달고, 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다(verify.trim, spec 5.6①).
- 올린 것만 학생에게 간다(교수자가 고른 것만). 기존 자료를 고치지 않는 부록이다. AI 답의 근거로는 쓰지 않는다."""
import json
import re
import time

from . import config, corpus, gateway, insights, verify
from .retrieve import retrieve

MAX_POINTS = 5
EVIDENCE = 5
SYSTEM = ("너는 대학 강의의 교수자를 돕는다. 학생들이 아래 [주제]에서 많이 헷갈려 했다. 이 강의의 [근거]만 써서 학생에게 나눠 줄 짧은 보충 자료를 만든다. "
          'JSON 한 개만 낸다: {"title": "제목", "points": [{"text": "한두 문장", "src": [근거 번호]}]}. '
          "points는 3~5개: 핵심 정의 → 왜 그런지·조건 → 헷갈리기 쉬운 점 순서. 강의자료의 용어와 표기를 그대로 쓴다. "
          "근거에 없는 내용, 숫자, 영문 낱말, 새 예제는 쓰지 않는다. 각 항목에 그 내용이 나온 근거 번호를 단다. 말투는 평서형(~다). JSON 밖의 글은 쓰지 않는다.")


def _where(h: dict) -> str:
    if h["kind"] == "slide":
        return f"{h['page']}쪽"
    s = int(h["start"])
    return f"{s // 60}:{s % 60:02d}"


def draft(video_id: str, label: str, *, embedder=None, llm=None, db_path=None) -> dict:
    """이 영상의 주제(label) 하나의 보충 자료 초안 {label, title, points: [{text, sources}], dropped}. 주제가 없으면 LookupError."""
    data = insights.cached(video_id, db_path, stale_ok=True) or insights.insights(video_id, db_path=db_path)
    cluster = next((c for c in data.get("clusters") or [] if c.get("label") == label), None)
    if cluster is None:
        raise LookupError(label)
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise LookupError(video_id)
    chunks, mat = loaded
    qv = (embedder or gateway.embed)([cluster["representative"]])[0]
    hits = sorted(retrieve(chunks, mat, qv, float(cluster.get("t_median") or 0))["hits"], key=lambda h: -h["score"])[:EVIDENCE]
    ev = "\n".join(f"[{i}] ({_where(h)}) {h['text'][:700]}" for i, h in enumerate(hits, 1))
    asked = "\n".join(f"- {q}" for q in [cluster["representative"], *(cluster.get("examples") or [])][:5])
    user = f"[주제] {label}\n[학생 질문]\n{asked}\n\n[근거]\n{ev}"
    raw = (llm or (lambda m: gateway.chat(m, max_tokens=900, model=config.INSIGHT_MODEL)))(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
    m = re.search(r"\{.*\}", raw or "", re.S)
    gen = json.loads(m.group(0)) if m else {}
    points, dropped = [], []
    for p in (gen.get("points") or [])[:MAX_POINTS]:
        text = str((p or {}).get("text", "")).strip()
        src = [int(n) for n in (p or {}).get("src", []) if str(n).isdigit() and 1 <= int(n) <= len(hits)]
        text, bad = verify.trim(text, hits, label)                    # 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다
        dropped += bad
        if text:
            points.append({"text": text, "sources": sorted({_where(hits[n - 1]) for n in src})})
    if not points:
        raise ValueError("초안을 만들지 못했어요")
    return {"label": label, "title": str(gen.get("title") or label).strip()[:80], "points": points, "dropped": dropped}


def save(video_id: str, label: str, title: str, points: list[dict], db_path=None) -> int:
    """교수자가 고친 보충 자료를 올린다(같은 주제는 바꿔 쓴다). 번호."""
    body = json.dumps([{"text": p["text"], "sources": list(p.get("sources") or [])} for p in points], ensure_ascii=False)
    with corpus.connect(db_path) as con:
        con.execute("DELETE FROM supplements WHERE video_id=? AND label=?", (video_id, label))
        cur = con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES (?,?,?,?,?)",
                          (video_id, label, title, body, time.strftime("%Y-%m-%d")))
        return cur.lastrowid


def items(video_id: str, db_path=None) -> list[dict]:
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, label, title, body, created FROM supplements WHERE video_id=? ORDER BY id", (video_id,)).fetchall()
    return [{"id": r[0], "label": r[1], "title": r[2], "points": json.loads(r[3]), "created": r[4]} for r in rows]


def remove(sid: int, db_path=None) -> bool:
    with corpus.connect(db_path) as con:
        return con.execute("DELETE FROM supplements WHERE id=?", (sid,)).rowcount > 0
