"""강의 준비(교수님 설명을 받아쓰는 작업)의 실행과 진행 상태 (spec 4).

흐름: 교수자가 확인하면 begin()으로 올리기를 시작하고, 확장이 파일을 조각으로 보내면 receive()가 이어 붙인다. 다 받으면 백그라운드 스레드가
speech.prepare()로 끝까지 처리한다 (음성 추출 → 구간별 받아쓰기 → 청크 → 임베딩 → 저장). status()는 그 진행을 단계와 진행률로 알려 준다.
진행 상태는 메모리에만 있다(서버를 다시 켜면 작업 중이던 것은 사라지고, 저장된 speech 청크가 있으면 ready로 보인다)."""
import logging
import threading
from pathlib import Path

from . import corpus, gateway, speech

MAX_UPLOAD = 8 * 1024 ** 3                          # 한 파일 최대 8GB
LABELS = {"upload": "올리는 중", "extract": "음성을 뽑는 중", "transcribe": "받아쓰는 중", "index": "정리하는 중"}
WEIGHTS = {"upload": (0.0, 0.15), "extract": (0.15, 0.22), "transcribe": (0.22, 0.8), "index": (0.8, 1.0)}     # 전체 진행률에서 단계가 차지하는 몫 (「정리하는 중」이 실제로 꽤 걸려서 20%를 준다, F94)
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


class Busy(RuntimeError):
    pass


class BadUpload(ValueError):
    pass


def begin(video_id: str, filename: str, size: int) -> None:
    """올리기를 시작한다. 처리 중(음성 추출 이후)이면 Busy. 올리다 끊긴 것은 새로 시작할 수 있고, 이전에 받던 파일은 지운다."""
    if size <= 0 or size > MAX_UPLOAD:
        raise BadUpload("파일 크기가 맞지 않아요")
    with _lock:
        job = _jobs.get(video_id)
        if job and job["state"] == "running" and job["stage"] != "upload":
            raise Busy(video_id)
        path = speech.RAW_DIR / f"{video_id}.upload"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        _jobs[video_id] = {"state": "running", "stage": "upload", "done": 0, "total": size, "filename": filename[:200], "path": path, "error": None, "stats": None}


def receive(video_id: str, offset: int, data: bytes) -> dict:
    """파일 조각을 이어 붙인다. 순서가 어긋나면 BadUpload. 마지막 조각이 오면 처리를 시작한다."""
    with _lock:
        job = _jobs.get(video_id)
        if not job or job["state"] != "running" or job["stage"] != "upload":
            raise BadUpload("올리는 중인 파일이 없어요")
        if offset != job["done"]:
            raise BadUpload(f"조각의 순서가 맞지 않아요 (받은 곳: {job['done']})")
        if not data or offset + len(data) > job["total"]:
            raise BadUpload("조각의 크기가 맞지 않아요")
        with open(job["path"], "ab") as f:
            f.write(data)
        job["done"] += len(data)
        finished = job["done"] == job["total"]
        if finished:
            job.update(stage="extract", done=0, total=1)
    if finished:
        threading.Thread(target=_run, args=(video_id,), daemon=True).start()
    return status(video_id)


def _run(video_id: str) -> None:
    job = _jobs[video_id]

    def note(stage, done, total):
        with _lock:
            job.update(stage=stage, done=done, total=max(1, total))

    try:
        title = corpus.material_status(video_id).get("title") or Path(job["filename"]).stem        # 강의자료로 정해진 제목을 덮어쓰지 않는다
        stats = speech.prepare(video_id, title, job["path"], progress=note)
        with _lock:
            job.update(state="ready", stage=None, stats=stats)
    except (speech.PipelineError, gateway.GatewayError) as e:
        with _lock:
            job.update(state="error", stage=None, error=str(e))
    except Exception:                                      # 예상하지 못한 오류는 내용을 화면에 내보내지 않는다 (서버 기록에는 남긴다)
        logging.getLogger("snowmate.lecture").exception("강의 준비 중 예상하지 못한 오류: %s", video_id)
        with _lock:
            job.update(state="error", stage=None, error="예상하지 못한 오류가 생겼어요")
    finally:
        try:
            Path(job["path"]).unlink(missing_ok=True)       # 받은 원본 파일은 처리가 끝나면(성공이든 실패든) 지운다
        except OSError:
            pass


def cleanup_orphans() -> int:
    """서버를 켤 때: 올리던 중에 서버가 꺼져서 진행 기록 없이 남은 반쯤 받은 영상 파일을 지운다 (교수님 영상 원본이 디스크에 남지 않게). 지운 개수."""
    n = 0
    for f in speech.RAW_DIR.glob("*.upload"):
        try:
            f.unlink()
            n += 1
        except OSError:
            pass
    return n


def reset(video_id: str) -> None:
    """진행 상태만 지운다 (저장된 근거는 그대로). 시연을 다시 하거나 실패와 끊긴 올리기를 치울 때 쓴다. 처리 중이면 Busy."""
    with _lock:
        job = _jobs.get(video_id)
        if job and job["state"] == "running" and job["stage"] != "upload":
            raise Busy(video_id)
        if job and job["state"] == "running":                     # 올리다 만 파일
            try:
                Path(job["path"]).unlink(missing_ok=True)
            except OSError:
                pass
        _jobs.pop(video_id, None)


def status(video_id: str, path=None) -> dict:
    """idle(아직 없음) / running(단계와 진행률) / ready(교수님 설명이 들어 있음) / error(실패와 이유)."""
    m = corpus.material_status(video_id, path)
    base = {"video_id": video_id, "speech": m["speech"], "slides": m["slides"], "simulated": False,
            "shared_slides": 0 if m["slides"] or m["speech"] else len(corpus.sibling_slides(video_id, path))}          # 이 영상의 교재가 없을 때 같은 주제 교재의 쪽 수
    with _lock:
        job = dict(_jobs[video_id]) if video_id in _jobs else None
    if job:
        name = job["filename"]
        if job["state"] == "running":
            lo, hi = WEIGHTS[job["stage"]]
            frac = min(1.0, job["done"] / job["total"]) if job["total"] else 0.0
            label = LABELS[job["stage"]] + (f" {job['done']}/{job['total']}" if job["stage"] == "transcribe" else "")
            return {**base, "state": "running", "stage": job["stage"], "stage_label": label, "progress": round(lo + (hi - lo) * frac, 3), "filename": name}
        if job["state"] == "error":
            return {**base, "state": "error", "stage": None, "stage_label": "", "progress": 0.0, "filename": name, "error": job["error"]}
        return {**base, "state": "ready", "stage": None, "stage_label": "준비됐어요", "progress": 1.0, "filename": name, "stats": job["stats"]}
    if m["speech"]:
        return {**base, "state": "ready", "stage": None, "stage_label": "준비됐어요", "progress": 1.0}
    return {**base, "state": "idle", "stage": None, "stage_label": "", "progress": 0.0}
