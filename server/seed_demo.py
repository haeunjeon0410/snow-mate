"""시연용 가상 질문을 넣는다 (T40). 실제 질문은 건드리지 않고, 이 영상의 이전 가상 질문만 바꿔 넣는다.
사용: python -m server.seed_demo <video_id> [seed]"""
import sys

from . import corpus, synthetic


def main(video_id: str, seed: int = 7) -> int:
    return corpus.seed_questions(video_id, synthetic.generate(seed))


if __name__ == "__main__":
    n = main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    print(f"가상 질문 {n}개를 넣었습니다 (synthetic=1)")
