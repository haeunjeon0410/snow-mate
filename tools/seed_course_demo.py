"""개발·시연용: 강좌 평가 질문 세트(eval/course_set_v2.json)로 그 강좌 영상의 가상 질문(synthetic=1)을 넣는다. 교수자 화면(히트맵, 묶음, 리포트)을 과목마다 확인하려는 용도다.
실제 학생의 질문이 아니다(공고 8항). 한 과목(제6장 뇌질환)에 맞춘 `server/synthetic.py`만으로는 다른 과목 교수자 화면이 비어 있어서 만들었다.
방식: 영상마다 "이 영상 안" 질문을 그 조각의 시점 근처에 놓고, 몇 군데는 여러 학생이 같은 걸 묻는 것처럼 말투만 바꿔 몇 번 더 넣어 몰린 구간을 만든다.
      확장 질문은 "강의에 없는 질문"으로 넣되 전체의 약 10%만 넣는다. 질문은 개인정보가 없는 가상 문장이다. 같은 seed면 같은 결과.
사용: python -X utf8 -m tools.seed_course_demo [질문 세트 경로] [seed]"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import random
import sys
from pathlib import Path

from server import corpus

ROOT = Path(__file__).resolve().parent.parent
PREFIX = ["", "", "근데 ", "혹시 ", "아 "]


def build(items, key, seed):
    rng = random.Random(seed)
    own = [i for i in items if i["v"] == key]
    ins = [i for i in own if i["expect"] == "in"]
    hot = set(rng.sample(range(len(ins)), k=min(3, len(ins))))          # 여러 명이 같은 걸 묻는 구간 3곳
    rows = []
    for n, it in enumerate(ins):
        copies = rng.randint(4, 7) if n in hot else 1
        for c in range(copies):
            q = it["q"] if c == 0 else rng.choice(PREFIX) + it["q"]
            rows.append({"text": q, "t": float(max(0, it["t"] + rng.randint(-40, 40))), "outcome": "answered", "day": f"2026-11-{8 + rng.randrange(7):02d}"})
    ext = [it for it in own if it["expect"] == "extension"]
    keep = max(1, round(len(rows) / 9))                                  # 강의에 없는 질문은 전체의 약 10%만: 평가 세트의 확장 질문 비율(28/103)은 판별 시험용이라 그대로 넣으면 교수자 화면이 실제보다 나빠 보인다 (server/demo_seed.py와 같은 비율)
    for it in rng.sample(ext, min(keep, len(ext))):
        rows.append({"text": it["q"], "t": float(rng.randint(60, 3000)), "outcome": "insufficient", "day": f"2026-11-{8 + rng.randrange(7):02d}"})
    rng.shuffle(rows)
    return rows


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "eval" / "course_set_v2.json")
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 7
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for key, vid in data["videos"].items():
        rows = build(data["items"], key, seed)
        n = corpus.seed_questions(vid, rows)
        print(f"{vid} ({key}): 가상 질문 {n}개를 넣었습니다 (synthetic=1)")
