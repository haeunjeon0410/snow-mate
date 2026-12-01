"""교수자 화면에서 강의를 열 때 「이번 주 리포트」·제안·학기 전체를 얼마나 기다리는가 (12/01, F158).
DB 사본에서 저장된 리포트·제안·학기 글을 지워 「저장된 것이 없는 상태」를 만들고, 한 프로세스에서 잰다:
  - 미리 만들지 않을 때: 강의를 처음 열 때 화면이 기다리는 시간 (모델이 리포트를 쓴다)
  - 미리 만든 뒤: 같은 것을 다시 열 때 (메모리를 비워 서버를 새로 켠 것처럼, 저장된 글만 읽는다)
  - 강좌 훑기(semester.warm_course)가 고른 강의들과 학기 전체를 채우는 데 걸린 시간과 모델 호출 수
실제 DB는 건드리지 않는다. 묶음(주제)은 지우지 않는다: 그것까지 없으면 주제를 다시 묶는 시간이 더해진다.
사용: python -X utf8 -m eval.report_warm_check <강좌번호> [--lectures 3]   (강의 하나에 모델 한 번 + 학기 전체 한 번, 어림 1크레딧씩)"""
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COPY = Path(tempfile.mkdtemp(prefix="sm_warm_")) / "copy.db"
_src = sqlite3.connect(f"file:{(ROOT / 'data' / 'snowmate.db').as_posix()}?mode=ro", uri=True)
_dst = sqlite3.connect(COPY)
_src.backup(_dst)
_dst.execute("DELETE FROM ai_cache WHERE key LIKE 'report:%' OR key LIKE 'sugg:%' OR key LIKE 'semester:%'")
_dst.commit()
_dst.close()
_src.close()
os.environ["DB_PATH"] = str(COPY)
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
os.environ["SNOWMATE_NO_CACHE"] = "1"
os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ.pop("SNOWMATE_NO_WARM", None)

import argparse  # noqa: E402

from server import corpus, gateway, report, semester  # noqa: E402

calls = []
_chat = gateway.chat
gateway.chat = lambda *a, **k: (calls.append(1), _chat(*a, **k))[1]


def timed(fn) -> tuple[float, int]:
    n, t = len(calls), time.time()
    fn()
    return time.time() - t, len(calls) - n


def forget():
    """서버를 새로 켠 것처럼 메모리에 든 결과를 비운다 (DB에 저장된 것은 남는다)."""
    report._store.clear()
    report._soft.clear()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--lectures", type=int, default=3)
    a = ap.parse_args()
    vids = [v for v in corpus.list_videos(a.course) if v["questions"]][:a.lectures]
    print(f"강의 {len(vids)}개 (저장된 리포트·제안·학기 글을 지운 사본)")
    cold = []
    for v in vids[:1]:                                    # 미리 만들지 않을 때: 첫 강의 하나로 화면이 기다리는 시간을 본다
        tr, nr = timed(lambda: report.report(v["video_id"]))
        ts, _ = timed(lambda: report.suggestions(v["video_id"]))
        cold.append((tr, ts))
        print(f"  미리 만들지 않을 때, 처음 열면: 리포트 {tr:.2f}s (모델 {nr}번) · 제안 {ts:.2f}s   [{v['title'][:20]}]")
    real = corpus.list_videos
    corpus.list_videos = lambda course=None, path=None: [x for x in real(course, path) if x["video_id"] in {v["video_id"] for v in vids}] if course == a.course else real(course, path)
    semester._course_warmed.clear()
    tw, nw = timed(lambda: semester.warm_course(a.course, wait=True))
    corpus.list_videos = real
    print(f"  강좌 훑기: 강의 {len(vids)}개와 학기 전체를 채우는 데 {tw:.1f}s · 모델 {nw}번 (화면 뒤에서 돈다)")
    forget()
    warm = []
    for v in vids:
        tr, nr = timed(lambda: report.report(v["video_id"]))
        ts, ns = timed(lambda: report.suggestions(v["video_id"]))
        warm.append(tr + ts)
        assert nr == 0 and ns == 0, "채운 뒤에는 모델을 부르지 않아야 한다"
    print(f"  채운 뒤, 강의를 열면: 리포트+제안 {max(warm):.2f}s 이하 (강의 {len(vids)}개, 모델 0번)")


if __name__ == "__main__":
    sys.exit(main())
