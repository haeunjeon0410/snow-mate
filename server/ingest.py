"""강의 내용을 서버 저장소에 넣는다. 파일 종류로 구분한다:
  .pdf            강의자료 (쪽 단위, 시간 정보 없음)
  .srt/.vtt/.json 교수님 설명의 대본 (시간 구간)
사용: python -m server.ingest <video_id> <파일> [--title 제목]
video_id는 SNOWBOARD 영상 주소 cmaker.sookmyung.ac.kr/em/<video_id>의 마지막 부분이다."""
import argparse

from . import corpus, gateway, slides, transcript


def run(video_id: str, path: str, title: str = "") -> str:
    if path.lower().endswith(".pdf"):
        r = slides.read_pdf(path)
        kind, chunks = "slide", r["chunks"]
        note = f" (글자 없는 쪽 {len(r['empty'])}개: {r['empty'][:10]})" if r["empty"] else ""
    else:
        kind, chunks = "speech", corpus.chunk_segments(transcript.load(path))
        note = ""
    if not chunks:
        raise SystemExit("읽을 글이 없습니다")
    vecs = gateway.embed([c["text"] for c in chunks])
    corpus.save_chunks(video_id, title or video_id, kind, chunks, vecs)
    return f"{kind} {len(chunks)}개를 저장했습니다{note}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("file")
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    print(run(a.video_id, a.file, a.title))
