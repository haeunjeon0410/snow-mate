"""강의 대본을 서버 저장소에 넣는다.
사용: python -m server.ingest <video_id> <대본 파일.srt|vtt|json> [--title 제목]
YouTube 영상이면 video_id는 주소의 v= 값이다."""
import argparse

from . import corpus, gateway, transcript


def run(video_id: str, path: str, title: str = "") -> int:
    segs = transcript.load(path)
    chunks = corpus.chunk_segments(segs)
    if not chunks:
        raise SystemExit("대본에 글이 없습니다")
    vecs = gateway.embed([c["text"] for c in chunks])
    corpus.save_video(video_id, title or video_id, chunks, vecs)
    return len(chunks)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("file")
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    print(f"{run(a.video_id, a.file, a.title)}개 구간을 저장했습니다")
