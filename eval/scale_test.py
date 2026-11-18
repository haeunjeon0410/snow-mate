"""규모 시험(크레딧 0): 합성 데이터로 서버 안의 계산 비용을 잰다. 모델 호출은 가짜로 바꾼다(게이트웨이 시간은 재지 않는다).
강좌 COURSES개 × 영상·자료 PER_COURSE개 × 청크 CHUNKS개, 3072차원 벡터. 재는 것: ① 처음/두 번째 검색 시간 ② 강좌 전체 검색(다른 주차 안내) 시간
③ 서로 다른 영상 질문을 계속 받을 때 메모리 증가 ④ 스레드 N개가 동시에 질문할 때 지연과 처리량.
사용: python -X utf8 -m eval.scale_test [COURSES PER_COURSE CHUNKS WORKERS]"""
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import psutil

os.environ["SNOWMATE_NO_RECORD"] = "1"
os.environ["SNOWMATE_NO_WARM"] = "1"
from server import ask as ask_mod  # noqa: E402
from server import config, corpus, route  # noqa: E402

COURSES, PER_COURSE, CHUNKS, WORKERS = [int(x) for x in sys.argv[1:5]] if len(sys.argv) >= 5 else (20, 15, 100, 40)
DIM = 3072
rng = np.random.default_rng(1)
tmp = Path(tempfile.mkdtemp(prefix="scale_"))
DB = tmp / "scale.db"
config.DB_PATH = DB


def unit(n):
    v = rng.standard_normal((n, DIM)).astype(np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


t0 = time.time()
vids = []
for c in range(COURSES):
    for k in range(PER_COURSE):
        vid = f"c{c}v{k}"
        speech = k % 3 == 0
        chunks = ([{"kind": "speech", "start": i * 60.0, "end": i * 60.0 + 60, "text": f"강의 {c}-{k} 구간 {i} 설명 " * 8} for i in range(CHUNKS)] if speech else
                  [{"kind": "slide", "page": i + 1, "text": f"자료 {c}-{k} {i}쪽 내용 " * 8} for i in range(CHUNKS // 2)])
        corpus.save_chunks(vid, f"영상 {c}-{k}", "speech" if speech else "slide", chunks, unit(len(chunks)), DB)
        corpus.set_meta(vid, course=f"C{c}", course_title=f"과목 {c}", week=k, title=f"영상 {c}-{k}", overwrite=True, path=DB)
        vids.append(vid)
total = sum(r[0] for r in __import__("sqlite3").connect(str(DB)).execute("SELECT COUNT(*) FROM chunks").fetchall())
print(f"합성 DB: 영상·자료 {len(vids)}개, 청크 {total}개, 파일 {DB.stat().st_size / 1e6:.0f}MB, 만드는 데 {time.time() - t0:.0f}초")

qv = unit(1)[0]
fake_embed = lambda texts: np.stack([qv for _ in texts])
fake_llm = lambda messages: "답이에요 [S1]."
judge = lambda messages, **k: "관련"
proc = psutil.Process()


def ask_once(vid, t=300.0):
    t1 = time.perf_counter()
    ask_mod.ask(vid, t, "질문입니다 이게 뭐예요", embedder=fake_embed, llm=fake_llm, judge=judge, db_path=DB)
    return time.perf_counter() - t1


v0 = [v for v in vids if v.startswith("c0v0")][0]
print(f"① 한 영상 검색: 처음 {ask_once(v0) * 1000:.0f}ms, 두 번째 {ask_once(v0) * 1000:.0f}ms")
t1 = time.perf_counter(); corpus.load_course("C0", v0, DB); a = time.perf_counter() - t1
t1 = time.perf_counter(); corpus.load_course("C0", v0, DB); b = time.perf_counter() - t1
print(f"② 강좌 전체 읽기(load_course): 처음 {a * 1000:.0f}ms, 두 번째 {b * 1000:.0f}ms")
rss0 = proc.memory_info().rss / 1e6
for v in vids:
    ask_once(v)
rss1 = proc.memory_info().rss / 1e6
print(f"③ 영상 {len(vids)}개에 질문한 뒤 메모리: {rss0:.0f}MB → {rss1:.0f}MB (+{rss1 - rss0:.0f}MB, 캐시 {len(corpus._vec_cache)}개)")
lat = []
t1 = time.perf_counter()
with ThreadPoolExecutor(WORKERS) as ex:
    futs = [ex.submit(ask_once, vids[i % len(vids)]) for i in range(WORKERS * 10)]
    lat = sorted(f.result() for f in futs)
wall = time.perf_counter() - t1
print(f"④ 동시 {WORKERS}명, 질문 {len(lat)}개: 처리량 {len(lat) / wall:.0f}개/초, 지연 중앙값 {lat[len(lat) // 2] * 1000:.0f}ms, 95% {lat[int(len(lat) * .95)] * 1000:.0f}ms, 최대 {lat[-1] * 1000:.0f}ms")
