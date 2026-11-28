"""강의를 올린 뒤 질문할 수 있기까지 걸리는 시간 (지금 코드: 받아쓰기 동시 수 speech.WORKERS, 긴 쉼 줄이기 STT_PAUSE_KEEP_SEC).
실제 강의 파일의 앞부분을 잘라 서비스와 같은 준비 과정(speech.prepare: 소리 추출 → 쉼에서 자르기 → 받아쓰기 → 용어 보정·임베딩 → 저장)을 DB 사본에서 돌린다.
단계별 시간과 받아쓴 구간 수, 크레딧을 적고, 같은 구간 길이로 강의 전체 길이를 환산한다(구간은 약 50초라 받아쓰기 시간은 구간 수 ÷ 동시 수에 비례한다).
사용: python -X utf8 -m eval.prep_time_eval <영상 파일> [분, 기본 15]
크레딧: 받아쓰기 분당 6 (쉼을 줄인 길이 기준). 15분이면 약 80."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_RECORD"] = "1"
HERE = Path(__file__).parent


def main():
    src = Path(sys.argv[1])
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 15.0
    tmp = Path(tempfile.mkdtemp(prefix="sm_prep_"))
    db = tmp / "prep.db"
    from server import config
    with sqlite3.connect(config.DB_PATH) as s, sqlite3.connect(db) as d:          # 실제 DB는 건드리지 않는다
        s.backup(d)
    config.DB_PATH = db
    os.environ["DB_PATH"] = str(db)
    from server import speech
    clip = tmp / "clip.mp4"
    subprocess.run([speech.ffmpeg_exe(), "-v", "error", "-y", "-i", str(src), "-t", str(int(minutes * 60)), "-c", "copy", str(clip)], check=True)
    marks, t0 = {}, time.time()

    def progress(stage, done=None, total=None):
        marks.setdefault(stage, time.time() - t0)
        marks[stage + "_end"] = time.time() - t0
        if total:
            marks[stage + "_total"] = total

    vid = "prep-eval-1128"
    res = speech.prepare(vid, "준비 시간 측정", clip, progress=progress, db_path=db, delete_source=True)
    total = time.time() - t0
    segs = marks.get("transcribe_total")
    out = {"file": src.name, "minutes": minutes, "workers": speech.WORKERS, "pause_keep": config.STT_PAUSE_KEEP_SEC, "total_sec": round(total, 1),
           "stages": {k: round(v, 1) for k, v in marks.items()}, "segments": segs,
           "result": {k: v for k, v in (res or {}).items() if isinstance(v, (int, float, str, bool))}}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    path = HERE / "out" / f"prep_time_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", path)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
