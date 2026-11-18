"""개발·시연용: 강의자료 쪽 글에서 AI로 가상 학생 질문을 만들어 한 영상에 넣는다 (server/demo_seed.py의 수동 실행). 서버에 DEMO_SEED=1을 켜 두면 자료가 올라올 때 자동으로 한다.
실제 학생의 질문이 아니다: synthetic=1, 화면에 「가상 데이터」 배지. 이 영상의 이전 가상 질문만 바꾸고 실제 질문은 건드리지 않는다. 시점은 쪽 순서에 비례한 지어낸 값이다.
사용: python -X utf8 -m tools.seed_from_materials <영상ID> [--n 24] [--minutes 50] [--seed 7]"""
import os

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import argparse  # noqa: E402

from server import demo_seed  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--minutes", type=float, default=50)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    try:
        n = demo_seed.generate(a.video_id, a.n, a.minutes, a.seed)
    except ValueError as e:
        raise SystemExit(str(e))
    print(f"{a.video_id}: 가상 질문 {n}개를 넣었습니다 (synthetic=1)")


if __name__ == "__main__":
    main()
