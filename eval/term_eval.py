"""용어 보정(T30d) 시험: 복사한 DB에서 영상의 대본 청크를 보정만 해 보고(저장하지 않음) 바뀐 곳을 모두 보여 준다.
사용: python -m eval.term_eval <video_id> [...]   결과는 eval/out/term_<video>.json 에도 남는다.
정답 대본이 없어서 정확도를 자동으로 재지 못한다: 바뀐 곳 전체를 사람이 보고 맞음/틀림을 센다(옆에 강의자료 용어 목록을 함께 적는다)."""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import terms  # noqa: E402

OUT = Path(__file__).parent / "out"


def main(ids):
    OUT.mkdir(exist_ok=True)
    for vid in ids:
        r = terms.correct_video(vid, apply=False)
        (OUT / f"term_{vid}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n== {vid}: 용어 {len(r['terms'])}개, 청크 {r['chunks']}개 중 {r['changed']}개 바뀜, 바뀐 곳 {len(r['changes'])}")
        print("용어:", ", ".join(r["terms"][:40]))
        for cid, a, b in r["changes"]:
            print(f"  [{cid}] {a!r} → {b!r}")


if __name__ == "__main__":
    main(sys.argv[1:])
