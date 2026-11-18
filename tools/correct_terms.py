"""저장된 영상의 대본에서 받아쓰기 용어 오류를 강의자료 용어로 고친다 (T30d, ADR-0015). 새로 올리는 영상은 파이프라인이 알아서 하므로, 이미 저장된 영상에 쓴다.
사용:  python -m tools.correct_terms <video_id> [...] [--dry]      (--dry: 바뀔 곳만 보여 준다)
DB의 임베딩 모델이 설정과 다르면(서버를 한 번 켜서 옮기기 전) 섞이지 않게 멈춘다."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
from server import config, corpus, terms  # noqa: E402


def main(argv) -> int:
    dry = "--dry" in argv
    ids = [a for a in argv if not a.startswith("--")]
    if not ids:
        print(__doc__)
        return 1
    with corpus.connect() as con:
        row = con.execute("SELECT value FROM meta WHERE key='embed_model'").fetchone()
    if not dry and row and row[0] != config.EMBED_MODEL:
        print(f"DB의 임베딩 모델({row[0]})이 설정({config.EMBED_MODEL})과 달라요. 서버를 한 번 켜서 옮긴 뒤에 다시 실행하세요.")
        return 1
    for vid in ids:
        r = terms.correct_video(vid, apply=not dry)
        print(f"{vid}: 용어 {len(r['terms'])}개, 청크 {r['chunks']}개 중 {r['changed']}개 {'바뀔 예정' if dry else '고침'}, 바뀐 곳 {len(r['changes'])}")
        for cid, a, b in r["changes"]:
            print(f"   [{cid}] {a!r} → {b!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
