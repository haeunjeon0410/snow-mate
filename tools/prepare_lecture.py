"""개발·운영용: 로컬의 영상/음성 파일 하나를 강의 준비 파이프라인으로 처리해 이 영상의 교수님 설명(speech)을 저장한다.
교수님께 받은 원본 파일을 확장 없이 바로 넣을 때, 그리고 평가용 대본을 만들 때 쓴다. 확장의 업로드와 같은 처리(speech.prepare)를 쓴다.

사용:  python -m tools.prepare_lecture <video_id> <파일> [--title 제목] [--keep]
  video_id: SNOWBOARD 영상 주소 cmaker.sookmyung.ac.kr/em/<video_id>의 마지막 부분
  --keep:   처리 뒤에도 원본 파일을 지우지 않는다 (기본은 지운다. 교수님 영상은 오래 두지 않는다)
크레딧은 오디오 1분에 6이다 (facts F50). 시작하기 전에 길이와 예상 크레딧을 보여 주고 확인을 받는다.
받아쓴 대본(학생 발언 제외, 이름 가림)은 data/raw/<video_id>.txt에도 저장한다. 이 파일은 git에 들어가지 않는다(교수자·개발자만 본다)."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import corpus, speech  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("file")
    ap.add_argument("--title", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--yes", action="store_true", help="크레딧 확인을 건너뛴다")
    a = ap.parse_args()
    src = Path(a.file)
    if not src.exists():
        print("파일이 없어요:", src)
        return 1
    probe = speech.RAW_DIR / f"{a.video_id}.probe.mp3"
    secs = speech.extract_audio(src, probe)
    probe.unlink(missing_ok=True)
    print(f"길이 {secs / 60:.1f}분, 예상 크레딧 약 {secs / 60 * 6:.0f} (분당 6)")
    if not a.yes and input("처리할까요? [y/N] ").strip().lower() != "y":
        return 0
    t0 = time.time()
    last = [None]

    def note(stage, done, total):
        if (stage, done // max(1, total // 10) if stage == "transcribe" else done) != last[0]:
            print(f"  [{time.time() - t0:5.0f}s] {stage} {done}/{total}", flush=True)
            last[0] = (stage, done // max(1, total // 10) if stage == "transcribe" else done)

    title = a.title or corpus.material_status(a.video_id).get("title") or src.stem
    out = speech.prepare(a.video_id, title, src, progress=note, delete_source=not a.keep)
    print("완료:", out)
    chunks, _ = corpus.load_video(a.video_id)
    text = "\n\n".join(f"[{int(c['start'] // 60)}:{int(c['start'] % 60):02d}] {c['text']}" for c in chunks if c["kind"] == "speech")
    (speech.RAW_DIR / f"{a.video_id}.txt").write_text(text, encoding="utf-8")
    print(f"대본을 {speech.RAW_DIR / (a.video_id + '.txt')}에 저장했어요")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
