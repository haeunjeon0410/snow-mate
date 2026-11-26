"""이어 질문 판별 평가 쌍을 모델이 쓰게 한다 (F117의 한계: 쌍을 내가 직접 써서 말투 단서가 많았을 수 있다).
재무회계 강의의 실제 주제 묶음 대표 질문(시연용 가상 질문)을 앞 질문으로 두고, 답변 모델에게 말투 규칙은 말하지 않고
「그 답을 읽은 학생이 다음에 칠 법한 말」(이어 질문)과 「같은 강의의 다른 주제를 새로 묻는 말」(새 질문)을 다양한 말투로 쓰게 한다. 라벨은 만드는 방식으로 정한다.
사용: python -X utf8 -m eval.thread_gen  →  eval/thread_set_gen.json   (모델 호출 강의 수만큼, 약 0.2크레딧씩)"""
import json
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ.setdefault("SNOWMATE_NO_CACHE", "1")
import re
from pathlib import Path

from server import corpus, gateway, insights

PROMPT = ("대학 재무회계 강의를 듣는 학생들이 AI 조교에게 질문한다. 아래 [앞 질문]마다 두 가지를 써라.\n"
          "1) follow: 그 질문에 대한 답을 읽은 학생이 이어서 입력할 법한 말 2개. 같은 개념을 더 묻거나, 이해한 것을 확인하거나, 헷갈리는 점을 묻는다.\n"
          "2) new: 같은 강의를 듣는 학생이 그 질문과 상관없이 [다른 주제]에 대해 새로 입력할 법한 질문 1개.\n"
          "실제 학생처럼 자연스럽고 다양하게 쓴다(존댓말·반말, 짧게·길게, 질문형·확인형이 섞이게). 각 문장은 한 줄.\n"
          "JSON 배열로만 답해: [{\"n\": 번호, \"follow\": [\"...\", \"...\"], \"new\": \"...\"}]\n\n")


def main():
    corpus.FORCE_DEMO = True
    with corpus.connect() as con:
        vids = [r[0] for r in con.execute("SELECT DISTINCT v.id FROM videos v JOIN questions q ON q.video_id = v.id WHERE v.course='88240' AND v.id NOT LIKE 'pdf-%'")]
    pairs = []
    for vid in vids:
        cl = sorted((insights.cached(vid, stale_ok=True) or {}).get("clusters") or [], key=lambda c: -c["size"])
        if len(cl) < 3:
            continue
        items = [(c["representative"], cl[(k + 2) % len(cl)]["label"]) for k, c in enumerate(cl[:3])]
        body = "\n".join(f"#{n + 1} [앞 질문] {q} / [다른 주제] {other}" for n, (q, other) in enumerate(items))
        raw = gateway.chat([{"role": "user", "content": PROMPT + body}], max_tokens=900)
        m = re.search(r"\[.*\]", raw or "", re.S)
        try:
            got = json.loads(m.group(0)) if m else []
        except ValueError:
            got = []
        for g in got:
            try:
                prev = items[int(g["n"]) - 1][0]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            pairs += [[prev, str(f).strip(), "follow"] for f in (g.get("follow") or [])[:2] if str(f).strip()]
            if str(g.get("new") or "").strip():
                pairs.append([prev, str(g["new"]).strip(), "new"])
    out = Path(__file__).parent / "thread_set_gen.json"
    out.write_text(json.dumps({"about": "모델(CHAT_MODEL)이 쓴 이어 질문/새 질문 (말투 규칙은 주지 않음, 라벨은 만드는 방식으로). eval/thread_gen.py", "pairs": pairs}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"쌍 {len(pairs)}개 → {out.name} (이어 {sum(p[2] == 'follow' for p in pairs)}, 새 {sum(p[2] == 'new' for p in pairs)})")


if __name__ == "__main__":
    main()
