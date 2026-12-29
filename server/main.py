"""SNOW:MATE 서버. 실행: python -m uvicorn server.main:app --port 8790"""
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import threading
import time
from collections import deque
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from . import demo_seed
from . import ask as ask_mod
from . import forward as forward_mod
from . import ingest as ingest_mod
from . import office
from . import insights as insights_mod
from . import lecture as lecture_mod
from . import review as review_mod
from . import subtitles as subtitles_mod
from . import report as report_mod
from . import config, corpus, dev, gateway, qna, slides
from . import learn as learn_mod
from . import professor as professor_mod
from . import recap as recap_mod
from . import supplement as supplement_mod
from . import summary_pdf as summary_pdf_mod
from . import semester as semester_mod
from . import coursedocs as coursedocs_mod

@asynccontextmanager
async def lifespan(_app):
    """서버를 켤 때 게이트웨이 연결(TLS)을 한 번 열어 둔다. 첫 질문이 연결을 맺느라 느려지지 않게 (백그라운드, 실패해도 무시)."""
    logging.getLogger("uvicorn.error").info("터널로 교수자 화면을 열 때의 코드: %s", config.INSTRUCTOR_KEY or config.REMOTE_KEY)      # 이 PC에서는 코드 없이 열린다(시연 모드). 터널로 들어오는 접속만 이 코드를 묻고, 한 번 넣으면 학생·교수자 전환은 자유롭다
    lecture_mod.cleanup_orphans()                    # 서버가 꺼질 때 올리다 만 영상 파일이 디스크에 남지 않게
    demo_seed.sweep()                                # DEMO_SEED=1일 때만: 자료는 있는데 질문이 없는 영상에 가상 질문을 만든다
    if config.API_KEY:
        try:                                         # 임베딩 모델이 바뀌었으면 벡터를 새로 만든다 (몇 초). 모델이 섞이면 검색이 어긋난다
            n = corpus.ensure_embeddings(gateway.embed, config.EMBED_MODEL)
            if n:
                logging.getLogger("uvicorn.error").info("청크 %d개를 %s로 다시 임베딩했어요", n, config.EMBED_MODEL)
        except Exception:
            logging.getLogger("uvicorn.error").exception("임베딩 모델 확인에 실패했어요 (이전 벡터를 그대로 씀)")

        try:                                                          # 게시판에서 가져온 교수님 답에 근거용 임베딩이 없으면 만든다 (몇 개, 한 번)
            professor_mod.backfill_avec(gateway.embed)
        except Exception:
            logging.getLogger("uvicorn.error").exception("교수님 답 임베딩 보충에 실패했어요")

        def warm():
            try:
                gateway.embed(["안녕"])
            except Exception:
                pass
        threading.Thread(target=warm, daemon=True).start()
    yield


app = FastAPI(title="SNOW:MATE", lifespan=lifespan)
MAX_JSON_BYTES = 1024 * 1024                      # JSON 본문 상한: 한도(limited)는 본문을 다 읽고 해석한 뒤에 돌므로, 큰 본문은 그 전에 막는다
MAX_INGEST_BYTES = 8 * 1024 * 1024                # 대본 글(/ingest) 상한: 세 시간 강의의 대본도 1MB가 안 된다
_BIG_BODY = re.compile(r"^/(ingest/pdf|lecture/[A-Za-z0-9_-]+/upload|course/syllabus)$")          # 파일을 받는 경로는 각자 상한이 있다 (read_capped)


@app.middleware("http")
async def cap_body(request: Request, call_next):
    origin = request.headers.get("origin", "")
    if request.method == "POST" and origin and not origin.startswith("chrome-extension://") and origin.split("://", 1)[-1] != request.headers.get("host", ""):
        return JSONResponse({"detail": "허용하지 않는 출처예요"}, status_code=403)          # 이 PC에서 열어 둔 다른 사이트가 시연 모드 서버에 몰래 보내는 요청(보충 자료 내리기, 강의계획서 바꾸기 등)을 막는다. 확장과 같은 주소의 대시보드만
    if request.method == "POST" and not _BIG_BODY.match(request.url.path):
        n = request.headers.get("content-length", "")
        if not n.isdigit() or int(n) > (MAX_INGEST_BYTES if request.url.path == "/ingest" else MAX_JSON_BYTES):
            if n.isdigit() or request.headers.get("transfer-encoding"):
                return JSONResponse({"detail": "본문이 너무 커요"}, status_code=413)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def _validation_error(_request: Request, exc: RequestValidationError):
    """422 응답에 받은 값(input)을 되돌려 싣지 않는다: NaN 같은 값은 JSON으로 만들 수 없어 오류 응답 자체가 500이 되었고, 받은 글을 그대로 되돌려 주는 것도 불필요하다."""
    return JSONResponse(status_code=422, content={"detail": [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")} for e in exc.errors()]})
# CORS는 열지 않는다: 확장 프로그램은 background가 서버를 부르고(CORS 대상이 아니다), 대시보드 독립 페이지는 같은 주소에서 열린다.

def _instructor_ok(key: str) -> bool:
    return bool(config.INSTRUCTOR_KEY) and hmac.compare_digest(key.encode(), config.INSTRUCTOR_KEY.encode())


_LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"}      # testserver는 시험용 클라이언트의 이름이다 (터널은 주소 이름으로 길을 찾으므로 밖에서 이 이름으로 들어올 수 없다)


def _remote(request: Request) -> bool:
    """터널·프록시를 거쳐 들어온 요청인가: 주소(Host)가 이 PC의 것이 아니거나 전달 표시(X-Forwarded-For 등)가 붙어 있다.
    터널은 이 PC의 127.0.0.1로 연결해 주므로 연결 주소(client.host)로는 구별할 수 없다."""
    h = request.headers
    host = (h.get("host") or "").rsplit(":", 1)[0].lower() if not (h.get("host") or "").startswith("[") else "[::1]"
    return host not in _LOCAL_HOSTS or any(h.get(k) for k in ("x-forwarded-for", "x-forwarded-host", "forwarded", "cf-connecting-ip"))


def require_instructor(request: Request, x_snowmate_key: str = Header(default="")):
    """교수자 경로의 문지기. 통과하면 교수자가 최근에 서버를 썼다고 적어 둔다(미리 계산의 조건, ADR-0030)."""
    _check_instructor(request, x_snowmate_key)
    report_mod.touch()


def _check_instructor(request: Request, x_snowmate_key: str) -> None:
    """교수자 화면용 주소는 접근 코드가 맞아야 한다. 학생 질문창(/ask, /forward 등)은 열려 있다.
    코드가 설정되지 않았으면 개발 모드·내 PC 시연 모드에서만 통과시키고 그 밖에는 모두 막는다 (fail-closed).
    단, 터널 같은 원격 접속은 시연 모드여도 코드가 있어야 한다: 코드를 정해 두지 않았으면 서버를 켤 때 만든 임시 코드(config.REMOTE_KEY)를 쓴다."""
    if _remote(request):
        want = config.INSTRUCTOR_KEY or config.REMOTE_KEY
        if not hmac.compare_digest(x_snowmate_key.encode(), want.encode()):
            raise HTTPException(401, "접근 코드가 맞지 않아요")
        return
    if not config.INSTRUCTOR_KEY:
        if config.DEV or config.OPEN_INSTRUCTOR:          # 내 PC 시연: 코드를 설정하지 않으면 열린다 (개발 모드이거나 OPEN_INSTRUCTOR=1일 때만)
            return
        raise HTTPException(503, "교수자 접근 코드가 설정되지 않았어요")
    if not _instructor_ok(x_snowmate_key):
        raise HTTPException(401, "접근 코드가 맞지 않아요")


# 학생에게 열린 주소는 한 사람이 Gateway 한도(분당 120회)를 다 써 버리지 못하게 막는다. 주소(IP)는 메모리에만 두고 저장하지 않는다.
_hits: dict[str, deque] = {}
_hits_lock = threading.Lock()                       # 요청은 여러 스레드에서 동시에 들어온다


_LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}      # testclient는 시험용 클라이언트의 이름이다


def _client_key(request: Request) -> str:
    """사용 한도를 세는 접속자 표시. 터널·프록시는 이 PC의 127.0.0.1로 연결해 주므로 연결 주소만 보면 모두가 한 사람으로 센다(팀원이 터널로 쓰면 한도를 같이 쓴다).
    그래서 연결이 이 PC(루프백)에서 왔을 때, 또는 TRUST_PROXY=1일 때만 전달 헤더(CF-Connecting-IP, X-Forwarded-For의 첫 주소)를 믿는다.
    밖에서 직접 들어온 요청의 헤더는 믿지 않는다(주소를 속여 한도를 피하지 못하게)."""
    host = request.client.host if request.client else "?"
    if config.TRUST_PROXY or host in _LOOPBACK:
        h = request.headers
        fwd = h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[-1].strip()          # 덧붙이는 프록시는 앞쪽을 손님이 마음대로 쓸 수 있다: 마지막(프록시가 붙인) 주소
        if fwd:
            return _net(fwd[:64])
    return _net(host)


def _net(ip: str) -> str:
    """IPv6는 /64 단위로 센다: 한 사람이 자기 /64 안의 주소를 바꿔 가며 한도와 「서로 다른 두 곳」 규칙을 피하지 못하게."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return str(ipaddress.ip_network(f"{a}/64", strict=False).network_address) + "/64" if a.version == 6 else ip


def _install_mark(install: str) -> str:
    """이 PC에서 온 제보의 표시: 설치 번호를 그대로 두지 않고 해시만 (보충 자료 열람·북마크와 같게. 같은 설치의 다른 기록과 이어 볼 수 없게)."""
    return "in:" + hashlib.sha256(f"reporter:{install}".encode()).hexdigest()[:16]


def _reporter(request: Request) -> str:
    """터널로 온 제보자의 표시: 접속자 표시의 HMAC (비밀값은 이 PC에만, 그냥 해시는 IPv4 전체를 몇 분 안에 되돌릴 수 있다)."""
    return "ip:" + hmac.new(config.REMOTE_KEY.encode(), _client_key(request).encode(), hashlib.sha256).hexdigest()[:16]


def limited(name: str, per_min: int, everyone: bool = False):
    """사람(IP)마다 분당 per_min번까지. everyone=True면 모든 사람을 합쳐서 센다 (크레딧이 크게 드는 일을 여러 주소로 나눠 해도 한도가 넘지 않게)."""
    def dep(request: Request):
        ip = "*" if everyone else _client_key(request)
        now = time.monotonic()
        with _hits_lock:
            if len(_hits) > 5000:
                for k in [k for k, q in _hits.items() if not q or now - q[-1] > 60]:
                    _hits.pop(k, None)
            q = _hits.setdefault(f"{name}:{ip}", deque())
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= per_min:
                raise HTTPException(429, "요청이 너무 많아요. 잠시 뒤에 다시 시도해 주세요", headers={"Retry-After": "10"})
            q.append(now)
    return Depends(dep)


VIDEO_ID = r"^[A-Za-z0-9_-]{1,64}$"                 # cmaker 영상 주소의 id 모양
VideoQuery = Annotated[str, Query(pattern=VIDEO_ID)]
COURSE_ID = r"^[A-Za-z0-9_-]{1,32}$"                 # SNOWBOARD 강좌 번호
CourseQuery = Annotated[str | None, Query(pattern=COURSE_ID)]


def _not_blank(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("빈 글이에요")
    return v


Seconds = Annotated[float, Field(ge=0, le=86400, allow_inf_nan=False)]                       # 영상 시점(초): NaN·무한대·하루를 넘는 값은 받지 않는다 (500 오류가 났다)
QuestionText = Annotated[str, Field(min_length=1, max_length=500), AfterValidator(_not_blank)]       # 공백뿐인 글은 모델 호출까지 가서 502가 났다


class Segment(BaseModel):
    start: float
    end: float
    text: str


class IngestIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    title: str = ""
    segments: list[Segment]


class Turn(BaseModel):
    q: str = Field(max_length=500)
    a: str = Field(max_length=1500)


class AskIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    t: Seconds = Field(description="질문한 시점(초)")
    question: QuestionText
    mode: Literal["easier", "example", "steps", "detail", "prior", "refind"] | None = Field(None, description="꼬리 질문 방식 (없으면 새 질문)")
    history: list[Turn] = Field(default_factory=list, max_length=2, description="직전 질문과 답. 서버는 저장하지 않는다")
    regen: bool = Field(False, description="「다시 생성」: 같은 질문을 다시 받는다 (질문 기록·판정에 다시 넣지 않는다)")
    thread: str | None = Field(None, pattern=r"^[A-Za-z0-9]{8,40}$", description="대화 줄기 표 (질문창이 질문마다 만드는 무작위 값, 사람을 가리키지 않는다). 꼬리 질문은 그 줄기의 표")
    prev: str | None = Field(None, pattern=r"^[A-Za-z0-9]{8,40}$", description="직접 친 글이면 앞 질문의 줄기 표 (이어 질문이면 그 줄기에 붙인다)")



@app.get("/health")
def health():
    return {"ok": True, "key": bool(gateway.config.API_KEY)}


@app.get("/dev/extension-version")
def dev_extension_version():
    """개발 모드에서만: 확장 프로그램 파일이 바뀌었는지 알려 주는 값 (확장이 스스로 다시 불러오는 데 쓴다)."""
    if not config.DEV:
        return {"dev": False}
    return {"dev": True, "v": dev.extension_version(config.ROOT / "extension")}


class DevLog(BaseModel):
    src: str
    msg: str


@app.post("/dev/log")
def dev_log(body: DevLog):
    """개발 모드에서만: 확장 안에서 일어나는 일을 서버 로그로 받는다 (콘솔을 볼 수 없을 때를 위해)."""
    if config.DEV:
        print(f"[dev:{body.src[:12]}] {body.msg[:300]}", flush=True)
    return {"ok": config.DEV}


async def read_capped(request: Request, limit: int) -> bytes:
    """요청 본문을 limit 바이트까지만 읽는다. 크기를 미리 알려 주면 읽기 전에 거절하고, 알려 주지 않아도 넘치는 즉시 멈춘다 (메모리를 한꺼번에 쓰지 않게)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, "파일이 너무 커요")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, "파일이 너무 커요")
    return bytes(buf)


MAX_PDF_BYTES = 40 * 1024 * 1024
MAX_UPLOAD_PIECE = 32 * 1024 * 1024                   # 영상 조각 하나의 최대 크기 (확장은 6MB씩 보낸다)
_pdf_locks: dict[str, threading.Lock] = {}          # 같은 영상을 여러 학생이 동시에 올려도 처리(그림 읽기·임베딩 비용)는 한 번만


MAX_DESCRIBE_UNTRUSTED = 40          # 이 PC나 접근 코드가 아닌 업로드는 그림 읽기(모델 호출)를 이만큼까지: 그림만 있는 수백 쪽 PDF로 크레딧을 쓰지 못하게


def _ingest_locked(video_id: str, title: str, data: bytes, force: bool, instructor: bool, trusted: bool = False) -> dict:
    lock = _pdf_locks.setdefault(video_id, threading.Lock())
    if not lock.acquire(blocking=False):                 # 같은 강의자료를 여러 학생이 동시에 올린다: 기다리며 서버의 작업 쓰레드를 잡지 않고 「처리 중」으로 돌려준다 (확장은 다음 방문에 다시)
        return {"status": "busy"}
    try:
        return _ingest_now(video_id, title, data, force, instructor, trusted)
    finally:
        lock.release()


def _case_clash(video_id: str) -> bool:
    """대소문자만 다른 번호가 이미 있는가. DB는 대소문자를 가리지만 쪽 그림 폴더(data/slides/<번호>)와 원본 파일은 윈도우에서 같은 자리다:
    「준비된 자료는 학생이 못 바꾼다」는 검사를 다른 철자로 지나가 그 폴더를 지우고 자기 파일의 쪽으로 채울 수 있었다 (12/09 점검)."""
    low = video_id.lower()
    with corpus.connect() as con:
        if con.execute("SELECT 1 FROM videos WHERE id = ? COLLATE NOCASE AND id <> ? LIMIT 1", (video_id, video_id)).fetchone():
            return True
    return slides.IMAGE_DIR.is_dir() and any(p.name.lower() == low and p.name != video_id for p in slides.IMAGE_DIR.iterdir())


def _ingest_now(video_id: str, title: str, data: bytes, force: bool, instructor: bool, trusted: bool) -> dict:
    status = corpus.material_status(video_id)
    if status["slides"] and not instructor:          # 이미 준비된 강의자료는 학생이 바꿀 수 없다 (엉터리 파일로 덮어쓰기 방지)
        if ingest_mod.source_path(video_id) is None and corpus.get_slide_hash(video_id) == hashlib.sha256(data).hexdigest():
            ingest_mod.keep_source(video_id, data, office.sniff(data) or "pdf")          # 같은 파일(해시가 같음)이면 원본만 보관한다: 보충 자료를 그 자료 모양대로 만들 때 쓴다 (ADR-0044)
        return {"status": "exists", **status}
    out = ingest_mod.ingest_pdf_bytes(video_id, title, data, force=force and instructor, max_describe=None if trusted else MAX_DESCRIBE_UNTRUSTED)
    if out.get("status") == "ingested" and trusted:          # 터널로 온 낯선 업로드에는 가상 질문(모델 호출)을 만들지 않는다
        demo_seed.later(video_id)                  # DEMO_SEED=1일 때만: 질문이 없는 영상에 가상 질문을 만든다 (시연용, 백그라운드)
    return out


@app.post("/ingest/pdf", dependencies=[limited("pdf", 12), limited("pdf-all", 30, everyone=True)])      # 그림 읽기·임베딩 크레딧이 드는 일: 주소마다 12번, 전체 30번 (확장이 강좌 전체 자료를 한 번에 올리므로 6번은 부족했다, F78)
async def ingest_pdf(request: Request, video_id: VideoQuery, title: Annotated[str, Query(max_length=120)] = "", force: bool = False,
                     course: CourseQuery = None, course_title: Annotated[str, Query(max_length=80)] = "", week: Annotated[int | None, Query(ge=0, le=60)] = None,
                     x_snowmate_key: str = Header(default="")):
    """강의자료 PDF를 그대로 본문으로 올린다 (Content-Type: application/pdf). 같은 파일은 건너뛴다.
    확장 프로그램이 영상 페이지에서 학생의 SNOWBOARD 로그인으로 받은 PDF를 여기로 보내는 경로다 (spec 4).
    강의자료가 아직 없는 영상에만 학생이 올릴 수 있고, 바꾸려면 교수자 접근 코드가 필요하다."""
    if video_id.lower().startswith("sup-") or _case_clash(video_id):   # 보충 자료의 쪽 그림 폴더(sup-<영상>-<번호>)와 같은 이름: 학생이 교수자가 올린 보충 자료의 그림을 바꿔치기하지 못하게
        raise HTTPException(400, "쓸 수 없는 번호예요")
    data = await read_capped(request, MAX_PDF_BYTES)
    if office.sniff(data) is None:
        raise HTTPException(400, "PDF나 PowerPoint(.pptx, .ppt) 파일이 아니에요")
    if course:                                                         # DB 쓰기는 다른 쓰기를 기다릴 수 있어(최대 15초) 이벤트 루프 밖에서 한다
        await run_in_threadpool(corpus.set_meta, video_id, course=course, course_title=course_title, week=week, title=title, overwrite=_instructor_ok(x_snowmate_key))
    try:
        return await run_in_threadpool(_ingest_locked, video_id, title, data, force, _instructor_ok(x_snowmate_key), _instructor_ok(x_snowmate_key) or not _remote(request))      # 긴 작업이라 서버 전체를 막지 않게 따로 돌린다
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))
    except Exception:                                                  # 깨진 PDF 등 읽을 수 없는 파일: 서버 오류(500)가 아니라 「이 파일은 못 읽는다」(400)로 알린다
        logging.getLogger("snowmate.ingest").exception("자료 읽기에 실패했어요: %s", video_id)
        raise HTTPException(400, "파일을 읽을 수 없어요")


@app.get("/slides/{video_id}/{page}", dependencies=[limited("slide", 120)])
def slide_image(video_id: Annotated[str, Path(pattern=VIDEO_ID)], page: Annotated[int, Path(ge=1, le=1000)]):
    """답의 근거가 된 강의자료 쪽 화면. 질문창에서 "8쪽"을 누르면 대화에 올린다. 이미지는 PDF를 올릴 때 한 번 만들어 둔다."""
    f = slides.page_image_path(video_id, page)
    if f is None:
        raise HTTPException(404, "그 쪽의 화면이 없어요")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/slides/{video_id}", dependencies=[limited("slide", 120)])
def slide_count(video_id: Annotated[str, Path(pattern=VIDEO_ID)]):
    """강의자료의 전체 쪽수와 그 강의 이름: 크게 보기가 쪽을 넘기고 제목에 어느 강의 자료인지 적을 때 쓴다 (보충 자료는 이름 없음)."""
    with corpus.connect() as con:
        row = con.execute("SELECT title FROM videos WHERE id=?", (video_id,)).fetchone()
    name = (row[0] or "").strip() if row else ""
    return {"pages": slides.page_count(video_id), "title": name if name and name != video_id else None}          # 이름 없이 올린 자료는 영상 번호가 이름으로 들어가 있다


class QnaDraftIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    t: Seconds
    question: QuestionText


@app.post("/qna/draft", dependencies=[limited("qna", 20), limited("qna-all", 60, everyone=True)])
def qna_draft(body: QnaDraftIn):
    """Q&A 게시판 글쓰기 화면에 채울 제목과 본문 (인사 + 질문 + 맺음말 틀, 질문은 정중한 문장으로 다듬음).
    서버가 모르는 영상·강좌는 404: 아무 번호로 다듬기 호출(크레딧)을 일으키지 못하게 (확장은 실패하면 자기 틀에 원문을 넣는다)."""
    course = corpus.course_of(body.video_id)
    if not (corpus.course_known(course) if course else corpus.video_known(body.video_id)):
        raise HTTPException(404, "모르는 영상이에요")
    return qna.compose(body.video_id, body.t, body.question)


@app.get("/materials/status")
def materials_status(video_id: VideoQuery):
    """강의 내용이 준비되었는지: 확장 프로그램이 '준비 중' 표시를 정할 때 쓴다. course는 이 영상이 속한 강좌(없으면 null)."""
    return {**corpus.material_status(video_id), "course": corpus.get_meta(video_id)["course"], "source": ingest_mod.source_path(video_id) is not None}          # source: 강의자료 원본을 보관했는가 (없으면 확장이 같은 파일을 한 번 더 보낸다)


class MetaIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    course: str = Field(pattern=COURSE_ID)
    course_title: str = Field("", max_length=80)
    week: int | None = Field(None, ge=0, le=60)
    title: str = Field("", max_length=120)


@app.post("/materials/meta", dependencies=[limited("meta", 60)])
def materials_meta(body: MetaIn, x_snowmate_key: str = Header(default="")):
    """영상이 속한 강좌와 주차를 적는다 (질문이 다른 주차 내용인지 가리는 데 쓴다). 이미 적힌 값은 학생이 바꿀 수 없다."""
    return {"set": corpus.set_meta(body.video_id, course=body.course, course_title=body.course_title, week=body.week, title=body.title,
                                   overwrite=_instructor_ok(x_snowmate_key))}


class PrepareIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    size: int = Field(ge=0, description="파일 크기(바이트)")
    consent: bool = Field(description="교수자가 '이 영상을 학생 질문 답변에 쓴다'를 확인했는가")


@app.get("/lecture/{video_id}/status")
def lecture_status(request: Request, video_id: Annotated[str, Path(pattern=VIDEO_ID)], x_snowmate_key: str = Header(default="")):
    """교수님 설명 준비 상태 {state: idle|running|ready, stage, progress, simulated, speech, slides}. 학생 화면의 「준비됨」 표시와 교수자 화면의 진행 표시가 쓴다.
    올린 파일 이름·처리 통계·오류 글은 교수자 화면만 쓴다: 교수자가 아닌 요청에는 뺀다 (파일 이름에 사람 이름이 들어 있을 수 있다)."""
    st = lecture_mod.status(video_id)
    try:
        _check_instructor(request, x_snowmate_key)
    except HTTPException:
        st = {k: v for k, v in st.items() if k not in ("filename", "stats", "error")}
    return st


class ReviewIn(BaseModel):
    verdict: Literal["ok", "wrong"]


@app.get("/reviews", dependencies=[Depends(require_instructor)])
def reviews(video_id: VideoQuery):
    """교수자 화면의 「확인 필요」: AI 답이 근거에 충실한지 모델 판정이 엇갈린 것만, 한 번에 3개까지 {count, items}."""
    return review_mod.pending(video_id)


@app.post("/reviews/{review_id}", dependencies=[Depends(require_instructor)])
def review_resolve(review_id: int, body: ReviewIn):
    """교수자가 「맞아요」(ok) 또는 「틀렸어요」(wrong)를 눌렀다. 틀렸다고 한 질문은 같은 영상에서 같은 답을 다시 쓰지 않는다."""
    if not review_mod.resolve(review_id, body.verdict):
        raise HTTPException(404, "찾을 수 없어요")
    return {"ok": True}


def _learn(fn, *a, **kw):
    """복습·탐색 기능 호출: 대본이 없으면 404, 모델이 못 만들면 502. 결과는 영상마다 한 번 만들어 저장된다 (server/learn.py)."""
    try:
        return fn(*a, **kw)
    except learn_mod.NoSpeech:
        raise HTTPException(404, "교수님 설명이 아직 반영되지 않았어요") from None
    except learn_mod.NotCached:
        raise HTTPException(404, "아직 만들지 않았어요") from None
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e)) from e
    except ValueError:
        raise HTTPException(502, "만들지 못했어요. 잠시 뒤에 다시 시도해 주세요") from None


_LEARN_LIMITS = [limited("learn", 30), limited("learn-all", 60, everyone=True)]          # 학생에게 열린 경로: 모델 호출이 드는 일을 한 사람이나 전체가 쏟아내지 못하게


@app.get("/lecture/{video_id}/chapters", dependencies=_LEARN_LIMITS)
def lecture_chapters(video_id: Annotated[str, Path(pattern=VIDEO_ID)], cached: bool = False):
    """챕터(뜻이 바뀌는 곳에서 나눔, 제목은 모델이 영상당 한 번). cached=1이면 저장해 둔 것만."""
    return _learn(learn_mod.chapters, video_id, cached_only=cached)


@app.get("/lecture/{video_id}/search", dependencies=[limited("search", 60), limited("search-all", 180, everyone=True)])
def lecture_search(video_id: Annotated[str, Path(pattern=VIDEO_ID)], q: Annotated[str, Query(min_length=1, max_length=100)]):
    """말한 내용으로 찾기 (대본 글자 일치 + 임베딩, 모델 호출 없음)."""
    if not q.strip():
        raise HTTPException(422, "빈 글이에요")
    return _learn(learn_mod.search, video_id, q)


@app.get("/lecture/{video_id}/summary", dependencies=_LEARN_LIMITS)
def lecture_summary(video_id: Annotated[str, Path(pattern=VIDEO_ID)], cached: bool = False):
    """영상 후 요약 + 교수님이 강조한 부분. cached=1이면 저장해 둔 것만(없으면 404, 모델을 부르지 않는다): 예전 북마크 펼치기·시연 예시 채우기."""
    out = _learn(learn_mod.summary, video_id, cached_only=cached)
    try:                                                                # 단원 정리를 열었다: 「PDF 받기」가 바로 되게 PDF를 뒤에서 그려 둔다 (이미 있으면 읽기만 한다)
        chapters = (learn_mod.chapters(video_id, cached_only=True) or {}).get("chapters") or []
    except Exception:
        chapters = []
    summary_pdf_mod.ensure_later(video_id, out, chapters)
    return out


@app.get("/lecture/{video_id}/summary.pdf", dependencies=[limited("summary-pdf", 20)])
def lecture_summary_pdf(video_id: Annotated[str, Path(pattern=VIDEO_ID)]):
    """단원 정리 PDF (피드백 7차): 화면과 같은 필기노트를 A4로 받는다. 저장해 둔 요약·챕터만 쓴다 (없으면 404, 모델을 부르지 않는다:
    단원 정리를 본 화면에서만 받으므로 늘 저장돼 있다. 이 주소로 요약 만들기를 시작하면 단원 정리의 전체 한도를 비켜 갈 수 있었다)."""
    from urllib.parse import quote
    s = _learn(learn_mod.summary, video_id, cached_only=True)
    try:
        chapters = (_learn(learn_mod.chapters, video_id, cached_only=True) or {}).get("chapters") or []
    except HTTPException:
        chapters = []                                                   # 교재로만 만든 요약은 대본이 없어 챕터가 없다: 한 묶음으로 (늘 404가 나던 것)
    pdf, name = summary_pdf_mod.for_video(video_id, s, chapters)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"})


@app.get("/lecture/{video_id}/recap", dependencies=[limited("recap", 30), limited("recap-all", 120, everyone=True)])
def lecture_recap(video_id: Annotated[str, Path(pattern=VIDEO_ID)]):
    """지난 강의 복습 {from: {video_id, week, title, label} | None, supplements, items: [{label, q, n}], own}. 바로 앞 강의의 보충 자료와 많이 물어본 주제, 이 강의의 보충 자료(own). 저장된 집계만 쓰고 모델을 부르지 않는다(ADR-0042)."""
    if not corpus.video_known(video_id):
        return {"from": None, "supplements": [], "items": [], "own": [], "demo": corpus.show_demo()}
    if not os.environ.get("SNOWMATE_NO_WARM"):                             # 시연 모드: 학생이 강의를 여는 순간 추천 주제의 보충 자료 초안을 만들기 시작한다 (ADR-0068)
        threading.Thread(target=supplement_mod.warm_draft, args=(video_id,), daemon=True, name="draft-warm").start()
    return {**recap_mod.recap(video_id), "demo": corpus.show_demo()}          # demo: 시연 모드에서는 보충 자료가 있을 때만 시작 말풍선을 띄운다 (content.js)


Topic = Annotated[str, Field(min_length=1, max_length=80), AfterValidator(_not_blank)]


class TopicHint(BaseModel):
    """고른 주제를 이름 없이 가리키는 것 (supplement.topic_hint): 묶음을 다시 계산해 이름이 바뀌어도 질문으로 찾는다."""
    ids: list[Annotated[int, Field(ge=0)]] = Field(default_factory=list, max_length=200)
    qs: list[Annotated[str, Field(max_length=300)]] = Field(default_factory=list, max_length=6)


class SupplementDraftIn(BaseModel):
    video_id: Annotated[str, Field(pattern=VIDEO_ID)]
    hints: list[TopicHint | None] = Field(default_factory=list, max_length=6)          # labels[i]를 고를 때의 질문 (없으면 이름으로만 찾는다)
    labels: list[Topic] = Field(min_length=1, max_length=6)              # 다룰 주제 (강의 하나에 보충 자료 하나). 두 개로 막지 않는다 (피드백 7차), 시트가 보이는 주제는 많아야 6개


class SupplementPoint(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=400), AfterValidator(_not_blank)]
    head: bool = False                                                   # 주제별 소제목 줄 (주제를 둘 이상 고른 초안, supplement.group_by_topic)
    sources: list[Annotated[str, Field(max_length=20)]] = Field(default_factory=list, max_length=8)
    keys: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=4)       # 강조할 용어 (그 자료의 강조색)
    q: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=6)       # 이 항목이 답한 질문 (초안이 적은 것을 그대로 돌려보낸다, supplement.answers)


Cell = Annotated[str, Field(max_length=60)]


class SupplementTable(BaseModel):
    """보충 자료에 새로 만든 표 (그 자료의 표 모양으로 그린다)."""
    header: list[Cell] = Field(min_length=2, max_length=4)
    rows: list[list[Cell]] = Field(min_length=1, max_length=8)


class SupplementSeries(BaseModel):
    name: Annotated[str, Field(max_length=24)] = ""
    values: list[float] = Field(min_length=2, max_length=8)


class SupplementChart(BaseModel):
    """막대·꺾은선 그래프 (수는 근거에 있는 것만, 초안에서 확인한다)."""
    type: Literal["bar", "line"] = "bar"
    title: Annotated[str, Field(max_length=60)] = ""
    labels: list[Annotated[str, Field(max_length=24)]] = Field(min_length=2, max_length=8)
    series: list[SupplementSeries] = Field(min_length=1, max_length=3)
    unit: Annotated[str, Field(max_length=12)] = ""


class Spot(BaseModel):
    """편집 모드에서 옮긴 자리: 쪽(0부터)과 쪽 크기 대비 사각형 [x0, y0, x1, y1] (0~1)."""
    page: int = Field(0, ge=0, le=7)
    rect: list[Annotated[float, Field(ge=0, le=1)]] = Field(min_length=4, max_length=4)


class TextBox(Spot):
    text: Annotated[str, Field(max_length=400)] = ""


LayoutKey = Annotated[str, Field(pattern=r"^(heading|table|chart|point:\d{1,2}|box:\d{1,2})$")]


class SupplementIn(SupplementDraftIn):
    title: Annotated[str, Field(min_length=1, max_length=80), AfterValidator(_not_blank)]
    heading: Annotated[str, Field(max_length=80)] = ""
    figure_page: Annotated[int, Field(ge=1, le=2000)] | None = None       # 예전 판: 강의자료 쪽의 표·그림을 넣던 쪽
    points: list[SupplementPoint] = Field(min_length=1, max_length=16)          # 주제 다섯 개의 소제목 줄까지
    table: SupplementTable | None = None
    chart: SupplementChart | None = None
    layout: dict[LayoutKey, Spot] = Field(default_factory=dict, max_length=40)         # 편집 모드에서 옮긴 것 (나머지는 자동 배치)
    textboxes: list[TextBox] = Field(default_factory=list, max_length=10)               # 교수자가 더한 글상자


def _dump(m):
    """표·그래프 모델을 dict로 (없으면 None). 그래프는 계열마다 수가 항목 수와 같을 때만."""
    if m is None:
        return None
    d = m.model_dump()
    if "series" in d:
        d["series"] = [sr for sr in d["series"] if len(sr["values"]) == len(d["labels"])]
        return d if d["series"] else None
    return d


@app.post("/supplement/draft", dependencies=[Depends(require_instructor), limited("supplement-draft", 10)])
def supplement_draft(body: SupplementDraftIn):
    """주제 하나의 보충 자료 초안(누를 때만 모델 한 번). 이 강의의 근거만 쓰고 근거 밖 숫자·영문이 든 문장은 뺀다(ADR-0043)."""
    supplement_mod.warm(body.video_id)                                      # 모델이 쓰는 동안 원본 스타일을 읽어 둔다 (이어지는 미리 보기가 바로)
    try:
        return supplement_mod.draft(body.video_id, body.labels, hints=[h.model_dump() if h else None for h in body.hints])
    except LookupError:
        raise HTTPException(404, "주제를 찾지 못했어요")
    except (ValueError, gateway.GatewayError) as e:
        raise HTTPException(502, str(e))


@app.post("/supplement", dependencies=[Depends(require_instructor)])
def supplement_save(body: SupplementIn):
    """교수자가 고친 보충 자료를 올린다. 다음 강의를 여는 학생에게 보인다(같은 주제는 바꿔 쓴다)."""
    sid = supplement_mod.save(body.video_id, body.labels, body.title, [p.model_dump() for p in body.points],
                              heading=body.heading, figure_page=body.figure_page, table=_dump(body.table), chart=_dump(body.chart),
                              layout={k: v.model_dump() for k, v in body.layout.items()}, textboxes=[t.model_dump() for t in body.textboxes],
                              topics=[h.model_dump() for h in body.hints if h])
    semester_mod.refresh_later(corpus.get_meta(body.video_id).get("course"))          # 올린 보충 자료가 학기 집계에 들어간다: 「학기 전체」를 고르기 전에 뒤에서 다시 세어 둔다
    return {"id": sid, "views": supplement_mod.views(sid)}          # 같은 주제로 다시 올렸으면 본 학생 수가 남아 있다


class SupplementPreviewIn(BaseModel):
    video_id: Annotated[str, Field(pattern=VIDEO_ID)]
    title: Annotated[str, Field(min_length=1, max_length=80), AfterValidator(_not_blank)]
    heading: Annotated[str, Field(max_length=80)] = ""
    figure_page: Annotated[int, Field(ge=1, le=2000)] | None = None
    points: list[SupplementPoint] = Field(min_length=1, max_length=16)          # 주제 다섯 개의 소제목 줄까지
    table: SupplementTable | None = None
    chart: SupplementChart | None = None
    layout: dict[LayoutKey, Spot] = Field(default_factory=dict, max_length=40)         # 편집 모드에서 옮긴 것 (나머지는 자동 배치)
    textboxes: list[TextBox] = Field(default_factory=list, max_length=10)               # 교수자가 더한 글상자


@app.post("/supplement/preview", dependencies=[Depends(require_instructor), limited("supplement-preview", 30)])
def supplement_preview(body: SupplementPreviewIn):
    """고친 초안을 PDF로 만들어 쪽 그림을 돌려준다 {image: 첫 쪽 data URL, images: 앞 세 쪽} (모델 호출 없음). 원본이 있으면 그 자료의 스타일(ADR-0044)."""
    import base64
    got = supplement_mod.preview(body.video_id, body.title, [p.model_dump() for p in body.points], heading=body.heading, figure_page=body.figure_page,
                                 table=_dump(body.table), chart=_dump(body.chart),
                                 layout={k: v.model_dump() for k, v in body.layout.items()}, textboxes=[t.model_dump() for t in body.textboxes])
    urls = ["data:image/png;base64," + base64.b64encode(png).decode() for png in got["images"]]          # 확장의 서버 호출은 JSON만 넘긴다
    return {"image": urls[0], "images": urls, "boxes": got["boxes"], "movable": got.get("movable", False)}


@app.get("/supplement/{sid}.pdf", dependencies=[limited("supplement-pdf", 60)])
def supplement_pdf(sid: Annotated[int, Path(ge=1)]):
    """올린 보충 자료 PDF (교수자가 SNOWBOARD 주차 칸에 올리거나 학생이 받는다). 올리지 않은 것은 없다."""
    s = supplement_mod.published(sid)
    f = supplement_mod.pdf_path(s["video_id"], sid) if s else None
    if s is None or not f.is_file():
        raise HTTPException(404, "보충 자료가 없어요")
    return FileResponse(f, media_type="application/pdf", filename=f"{s['title']} 보충 자료.pdf")


@app.get("/supplements/course", dependencies=[limited("supplement-course", 30)])
def supplement_course(course: CourseQuery):
    """강좌에 올린 보충 자료 {items: [{id, video_id, week, title}]}: 학생의 「내 학습 기록」이 주차별로 보인다 (ADR-0047)."""
    return {"items": supplement_mod.for_course(course) if course else []}


@app.get("/supplements/result", dependencies=[Depends(require_instructor)])
def supplement_result(video_id: VideoQuery):
    """이 강의 리포트의 「분석 보기」: 이 강의에 올린 보충 자료의 성과 {id, title, views, saves, related, questions} (올린 것이 없으면 빈 객체)."""
    return supplement_mod.result_for(video_id)


@app.get("/supplement/evidence", dependencies=[Depends(require_instructor), limited("supplement-evidence", 120)])
def supplement_evidence(video_id: VideoQuery, src: Annotated[str, Query(pattern=r"^(\d{1,4}쪽|\d{1,3}:\d{2})$")]):
    """보충 자료 항목의 근거 하나를 연다: 「16쪽」이면 그 강의안 쪽 그림, 「38:21」이면 그 시점의 교수님 설명 (교수자가 근거 알약을 눌러 바로 확인한다, 11/28)."""
    import base64
    if src.endswith("쪽"):
        f = slides.page_image_path(video_id, int(src[:-1]))
        if f is None:
            raise HTTPException(404, "그 쪽의 화면이 없어요")
        return {"kind": "slide", "page": int(src[:-1]), "image": "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()}
    m, s = src.split(":")
    t = int(m) * 60 + int(s)
    loaded = corpus.load_video(video_id)
    speech = [c for c in (loaded[0] if loaded else []) if c["kind"] == "speech"]
    if not speech:
        raise HTTPException(404, "그 시점의 설명이 없어요")
    c = min(speech, key=lambda c: 0 if c["start"] <= t < c["end"] else min(abs(c["start"] - t), abs(c["end"] - t)))
    return {"kind": "speech", "start": c["start"], "end": c["end"], "text": c["text"][:1500]}


@app.get("/supplements", dependencies=[Depends(require_instructor)])
def supplement_list(video_id: VideoQuery):
    """이 강의에 올린 보충 자료. labels_now: 다룬 주제의 지금 이름 (질문이 늘어 묶음 이름이 바뀌어도 「고치기」에서 고른 주제가 이어진다)."""
    supplement_mod.warm(video_id)                                           # 리포트를 열 때 부른다: 「고치기」·「만들기」의 첫 미리 보기가 원본 스타일을 다시 읽지 않게
    return {"items": [{**it, "labels_now": supplement_mod.labels_now(video_id, it["label"], it["topics"])} for it in supplement_mod.items(video_id)]}


class SupplementViewIn(BaseModel):
    install: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$", description="이 확장 설치를 가리는 무작위 값(사람을 가리키지 않는다)")


@app.post("/supplement/{sid}/view", dependencies=[limited("supplement-view", 30)])
def supplement_view(sid: Annotated[int, Path(ge=1)], body: SupplementViewIn):
    """학생이 보충 자료를 열었다. 교수자 화면에는 연 학생 수만 보인다(같은 설치는 한 번, 해시만 저장)."""
    n = supplement_mod.view(sid, body.install)
    if n is None:
        raise HTTPException(404, "올린 보충 자료가 아니에요")
    return {"views": n}


class SupplementSaveIn(BaseModel):
    install: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$", description="이 확장 설치를 가리는 무작위 값(사람을 가리키지 않는다)")
    on: bool = Field(description="북마크했으면 true, 뺐으면 false")


@app.post("/supplement/{sid}/save", dependencies=[limited("supplement-save", 30)])
def supplement_save_mark(sid: Annotated[int, Path(ge=1)], body: SupplementSaveIn):
    """학생이 보충 자료를 북마크했다(또는 뺐다). 교수자 화면에는 북마크한 학생 수만 보인다(같은 설치는 한 번, 해시만 저장)."""
    n = supplement_mod.mark(sid, body.install, body.on)
    if n is None:
        raise HTTPException(404, "올린 보충 자료가 아니에요")
    return {"saves": n}


@app.post("/supplement/{sid}/delete", dependencies=[Depends(require_instructor)])
def supplement_delete(sid: Annotated[int, Path(ge=1)]):
    return {"removed": supplement_mod.remove(sid)}


@app.get("/lecture/{video_id}/files", dependencies=[Depends(require_instructor)])
def lecture_files(video_id: Annotated[str, Path(pattern=VIDEO_ID)]):
    """받아쓴 교수님 설명으로 만든 자막(.srt)과 스크립트(.txt) {srt, txt, cues}. 교수자만 받는다. 문장 시각은 어림값이다 (server/subtitles.py)."""
    return subtitles_mod.files(video_id)


@app.post("/lecture/{video_id}/prepare", status_code=202, dependencies=[Depends(require_instructor), limited("prepare", 6)])
def lecture_prepare(video_id: Annotated[str, Path(pattern=VIDEO_ID)], body: PrepareIn):
    """교수자가 영상을 고르고 확인하면 올리기를 시작한다 (spec 4). 이어서 PUT /lecture/{id}/upload로 파일 조각을 보내면, 다 받는 즉시 처리가 시작된다."""
    if not body.consent:
        raise HTTPException(400, "교수자가 확인해야 시작할 수 있어요")
    try:
        lecture_mod.begin(video_id, body.filename, body.size)
    except lecture_mod.Busy:
        raise HTTPException(409, "이미 준비 중이에요")
    except lecture_mod.BadUpload as e:
        raise HTTPException(400, str(e))
    return lecture_mod.status(video_id)


@app.put("/lecture/{video_id}/upload", dependencies=[Depends(require_instructor), limited("upload", 900)])
async def lecture_upload(request: Request, video_id: Annotated[str, Path(pattern=VIDEO_ID)], offset: Annotated[int, Query(ge=0)]):
    """파일 조각(본문 그대로, 한 번에 수 MB)을 순서대로 보낸다. offset은 지금까지 받은 바이트 수와 같아야 한다."""
    data = await read_capped(request, MAX_UPLOAD_PIECE)
    try:
        return await run_in_threadpool(lecture_mod.receive, video_id, offset, data)
    except lecture_mod.BadUpload as e:
        raise HTTPException(409, str(e))


@app.post("/lecture/{video_id}/reset", dependencies=[Depends(require_instructor)])
def lecture_reset(video_id: Annotated[str, Path(pattern=VIDEO_ID)]):
    """진행 상태를 지운다 (실패를 치우거나 시연을 다시 할 때). 진행 중이면 409."""
    try:
        lecture_mod.reset(video_id)
    except lecture_mod.Busy:
        raise HTTPException(409, "진행 중이에요")
    return lecture_mod.status(video_id)


@app.post("/ingest", dependencies=[Depends(require_instructor)])
def ingest(body: IngestIn):
    chunks = corpus.chunk_segments([s.model_dump() for s in body.segments])
    if not chunks:
        raise HTTPException(400, "대본에 글이 없습니다")
    try:
        vecs = gateway.embed([c["text"] for c in chunks])
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))
    corpus.save_chunks(body.video_id, body.title, "speech", chunks, vecs)
    return {"video_id": body.video_id, "chunks": len(chunks)}


@app.post("/ask", dependencies=[limited("ask", 30), limited("ask-all", 120, everyone=True)])      # 전체 상한: 한 사람이 주소를 바꿔 가며 보내도 게이트웨이 키의 분당 한도(받아쓰기와 나눠 씀)를 다 쓰지 못하게
def ask(body: AskIn):
    try:
        return ask_mod.ask(body.video_id, body.t, body.question.strip(), mode=body.mode, history=[h.model_dump() for h in body.history], regen=body.regen, thread=body.thread, prev=body.prev)
    except ask_mod.UnknownVideo:
        raise HTTPException(404, "이 영상의 강의 맥락이 아직 없습니다")          # 강좌 홈 자리(course-<강좌>)면 그 강좌의 자료가 아직 없다는 뜻이다
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class ForwardIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    t: Seconds
    text: Annotated[str, Field(min_length=1, max_length=800), AfterValidator(_not_blank)]


class WatchItem(BaseModel):
    t: Seconds
    kind: Literal["rewind", "pause"]
    n: int = Field(ge=1, le=50)


class WatchIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    items: list[WatchItem] = Field(max_length=40)


@app.post("/watch", dependencies=[limited("watch", 20)])
def watch(body: WatchIn):
    """학생이 많이 되감거나 멈춘 구간을 익명으로 센다 (영상 id와 30초 구간별 횟수뿐, R17)."""
    if not corpus.video_known(body.video_id):
        raise HTTPException(404, "이 영상을 모르겠어요")
    return {"ok": True, "added": corpus.add_watch(body.video_id, [i.model_dump() for i in body.items])}


class QaItem(BaseModel):
    question: Annotated[str, Field(min_length=1, max_length=1000), AfterValidator(_not_blank)]
    answer: Annotated[str, Field(min_length=1, max_length=3000), AfterValidator(_not_blank)]
    day: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="게시판의 답 글 작성일")
    url: str | None = Field(None, pattern=r"^https://snowboard\.sookmyung\.ac\.kr/mod/ubboard/(?:view|article)\.php\?[A-Za-z0-9=&_%.-]{1,160}$", description="게시판의 답 글 주소 (글은 article.php, F106)")


class QaIngestIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    course: str = Field(pattern=COURSE_ID)
    reporter: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$", description="이 확장 설치를 가리는 무작위 값(사람을 가리키지 않는다)")
    items: list[QaItem] = Field(max_length=10)


@app.post("/qa/ingest", dependencies=[limited("qa", 10)])
def qa_ingest(body: QaIngestIn, request: Request):
    """학생의 브라우저가 Q&A 게시판에서 읽은 「교수님이 단 답」을 받는다(R19). 내 PC에서 온 것은 바로, 터널로 온 것은 두 설치가 같은 내용을 알려야 켜진다. 개인정보와 개인 문의는 거른다."""
    if corpus.get_meta(body.video_id)["course"] != body.course:                 # 이 서버가 아는 영상의 강좌에만 받는다(아무 강좌 번호에나 답을 심지 못하게)
        raise HTTPException(422, "영상과 강좌가 맞지 않아요")
    local = not _remote(request)
    who = _install_mark(body.reporter) if local else _reporter(request)       # 터널로 온 것은 설치 번호(마음대로 만들 수 있다)가 아니라 접속자 표시로 서로 다른 두 곳을 센다
    try:
        return professor_mod.ingest(body.course, body.video_id, who, [i.model_dump() for i in body.items], local=local, embedder=gateway.embed)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e)) from e


NOTICE_URL = r"^https://snowboard\.sookmyung\.ac\.kr/mod/ubboard/article\.php\?[A-Za-z0-9=&_%.-]{1,160}$"


class NoticeItem(BaseModel):
    key: str = Field(pattern=r"^\d{1,12}$", description="게시판의 글 번호(bwid)")
    title: Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)]
    day: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="게시판의 작성일")
    url: str | None = Field(None, pattern=NOTICE_URL, description="공지 글 주소")
    text: Annotated[str, Field(min_length=1, max_length=8000), AfterValidator(_not_blank)]


class NoticesIn(BaseModel):
    course: str = Field(pattern=COURSE_ID)
    reporter: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$", description="이 확장 설치를 가리는 무작위 값(사람을 가리키지 않는다)")
    items: list[NoticeItem] = Field(max_length=20)
    present: list[Annotated[str, Field(pattern=r"^\d{1,12}$")]] | None = Field(None, max_length=200, description="지금 게시판에 보이는 글 번호 전부(지워진 공지를 내리는 데 쓴다)")


def _trusted(request: Request, key: str) -> bool:
    """공지사항·강의계획서를 바로 믿어도 되는 곳인가: 이 PC에서 왔거나 교수자 접근 코드가 맞다. 터널로 온 코드 없는 요청은 아니다."""
    if not _remote(request):
        return True
    want = config.INSTRUCTOR_KEY or config.REMOTE_KEY
    return bool(key) and hmac.compare_digest(key.encode(), want.encode())


@app.post("/course/notices", dependencies=[limited("notices", 10)])
def course_notices(body: NoticesIn, request: Request, x_snowmate_key: str = Header(default="")):
    """학생의 브라우저가 과목 공지 게시판에서 읽은 공지 글을 받는다(R20). 이 PC나 접근 코드가 붙은 요청은 처음 보는 강좌도 바로, 그 밖은 서버가 아는 강좌에만 받고 서로 다른 두 접속자가 같은 내용을 알려야 켜진다."""
    trusted = _trusted(request, x_snowmate_key)
    if not trusted and not corpus.course_known(body.course):                   # 터널로 온 요청이 아무 강좌 번호에나 공지를 심지 못하게 (이 PC·접근 코드는 처음 보는 강좌도 받는다: 강의를 준비하지 않은 과목도 운영 질문에 답한다)
        raise HTTPException(422, "서버가 모르는 강좌예요")
    who = _install_mark(body.reporter) if trusted else _reporter(request)
    try:
        return coursedocs_mod.ingest_notices(body.course, who, [i.model_dump() for i in body.items], trusted=trusted, embedder=gateway.embed, present=body.present)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e)) from e


MAX_SYLLABUS_BYTES = 12 * 1024 * 1024               # 쪽 그림 여덟 장까지 (base64)
_syllabus_locks: dict[str, threading.Lock] = {}     # 같은 강좌를 여러 학생이 동시에 보내도 그림 읽기(이미지 모델)는 한 번만


@app.post("/course/syllabus", dependencies=[limited("syllabus", 4), limited("syllabus-all", 12, everyone=True)])
async def course_syllabus(request: Request, x_snowmate_key: str = Header(default="")):
    """강의계획서의 쪽 그림(학생의 브라우저가 캔버스에서 찍은 것)을 받아 글로 읽어 둔다(R20). 그림이라 두 곳의 내용을 견줄 수 없어, 이 PC나 접근 코드가 붙은 요청만 받는다."""
    if not _trusted(request, x_snowmate_key):
        raise HTTPException(403, "이 PC나 접근 코드가 있는 곳에서만 받아요")
    try:
        body = json.loads(await read_capped(request, MAX_SYLLABUS_BYTES))
        course, pages = str(body["course"]), list(body["pages"])
        if not re.fullmatch(COURSE_ID[1:-1], course) or not 1 <= len(pages) <= coursedocs_mod.MAX_PAGES:
            raise ValueError
        images = [base64.b64decode(str(p), validate=True) for p in pages]
        if any(not (im[:8] == b"\x89PNG\r\n\x1a\n" or im[:2] == b"\xff\xd8") for im in images):
            raise ValueError
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "강의계획서 그림을 읽을 수 없어요")

    def work():
        with _syllabus_locks.setdefault(course, threading.Lock()):
            return coursedocs_mod.ingest_syllabus(course, images, embedder=gateway.embed)
    try:
        return await run_in_threadpool(work)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e)) from e


@app.get("/course/status", dependencies=[limited("course-status", 60)])
def course_status(course: Annotated[str, Query(pattern=COURSE_ID)]):
    """강좌 홈 질문창을 띄울지, 공지사항·강의계획서를 보낼지 확장이 정할 때 본다."""
    return coursedocs_mod.status(course)


class DemoIn(BaseModel):
    on: bool


@app.get("/demo", dependencies=[limited("demo", 30)])
def demo_get():
    """시연 모드 {on}: 켜져 있으면 가상 데이터까지 보인다. 툴바 팝업과 학생의 「내 학습 기록」(예시 항목)이 본다."""
    return {"on": corpus.show_demo()}


@app.post("/demo", dependencies=[Depends(require_instructor)])
def demo_set(body: DemoIn):
    """시연 모드를 켜고 끈다(툴바 팝업). 서버에 남아 교수자 화면·학생 돌아보기·학기말 리포트가 같이 바뀐다. 끈 화면의 집계는 실제 질문만으로 따로 저장된다."""
    corpus.set_show_demo(body.on)
    return {"on": corpus.show_demo()}


_reset_lock = threading.Lock()


@app.post("/demo/reset", dependencies=[Depends(require_instructor)])
def demo_reset(request: Request):
    """시연을 시작 상태로 되돌린다(툴바 팝업의 「처음 상태로」, 현장에서 명령 없이): tools/demo_reset.py의 되돌리기를 시작 상태를 적어 둔 강좌마다 돌리고,
    서버가 기억해 둔 집계를 비운다(다시 켤 필요가 없다). 시연하며 친 질문을 지우는 일이라 이 PC에서 온 요청이고 시연 모드가 켜져 있을 때만 한다.
    적어 둔 시작 상태가 없으면(배포 서버) 아무것도 지우지 않는다."""
    if _remote(request) or not corpus.show_demo():
        raise HTTPException(403, "이 PC의 시연 모드에서만 되돌릴 수 있어요")
    from tools import demo_reset as tool          # 서버를 레포 폴더에서 켰을 때만 있다 (시연 PC)
    with _reset_lock:
        _forget_computed()
        try:
            out = tool.reset_all()
        except SystemExit as e:
            raise HTTPException(500, str(e))
        _forget_computed()
    return out


def _forget_computed() -> None:
    """DB를 밖에서 고친 뒤: 메모리에 둔 집계·리포트·벡터를 버린다. 다음 요청이 DB에서 다시 읽는다."""
    report_mod._store.clear(); report_mod._soft.clear()
    insights_mod._result_cache.clear(); insights_mod._partial.clear()
    semester_mod._agg_memo.clear(); semester_mod._course_warmed.clear()
    supplement_mod.forget_drafts()                                      # 미리 만든 보충 자료 초안 (ADR-0068)
    corpus._vec_cache.clear()


@app.get("/semester", dependencies=[Depends(require_instructor)])
def semester(course: Annotated[str, Query(pattern=COURSE_ID)]):
    """학기말 리포트(R18): 한 강좌의 모든 영상의 질문을 합산하고 요약한다. 주제 묶음은 이미 저장된 것만 쓴다."""
    try:
        return semester_mod.semester(course)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e)) from e


@app.get("/watchmap", dependencies=[Depends(require_instructor)])
def watchmap(video_id: VideoQuery):
    """교수자 화면의 「다시 본 구간」: 30초 구간별 되감기·일시정지 횟수."""
    return corpus.watch_map(video_id)


@app.post("/forward", dependencies=[limited("forward", 10), limited("forward-all", 30, everyone=True)])
def forward(body: ForwardIn):
    """학생이 확인하고 누른 질문을 교수자 화면의 '교수자에게 온 질문'에 쌓는다. 익명이며 개인정보는 가린 글만 저장한다."""
    course = corpus.course_of(body.video_id)
    if not (corpus.course_known(course) if course else corpus.video_known(body.video_id)):
        raise HTTPException(404, "모르는 영상이에요")                       # 아무 영상 번호에 글을 쌓아 「Q&A에 남긴 질문」 수를 부풀리지 못하게
    try:
        forward_mod.forward(body.video_id, body.t, body.text.strip())
    except forward_mod.MaskingUnavailable as e:
        raise HTTPException(503, str(e))
    return {"ok": True}


@app.get("/forwards", dependencies=[Depends(require_instructor)])
def forwards(video_id: VideoQuery):
    return {"items": corpus.list_forwards(video_id)}


@app.get("/videos", dependencies=[Depends(require_instructor)])
def videos(course: CourseQuery = None):
    """교수자 화면의 영상 목록. course(강좌 번호)를 주면 그 강좌의 영상만: 과목이 다르면 교수자도 다르므로 화면이 강좌마다 따로 나온다."""
    items = corpus.list_videos(course)
    if course:
        semester_mod.warm_course(course)                                  # 이 강좌의 리포트 화면을 열었다: 저장된 결과가 없는 강의의 리포트와 학기 전체를 뒤에서 채워 둔다 (강의를 바꿀 때마다 모델을 기다리지 않게)
    for v in items:                                                      # 리포트의 강의 고르기·PDF 제목도 학기말·단원 정리와 같은 이름 (「7주차(1) 주식기준보상」, 11/28)
        v["name"] = semester_mod.lecture_name(v["video_id"], v.get("title") or "", week_no=v.get("week"))
    return {"items": items}


@app.get("/dashboard")
def dashboard():
    """독립 대시보드 페이지. SNOWBOARD 강의 페이지에 주입하는 화면과 같은 모듈을 쓴다 (주입이 막힐 때의 대비책)."""
    return FileResponse(config.ROOT / "extension" / "dashboard.html", headers={"Cache-Control": "no-store"})



@app.get("/insights", dependencies=[Depends(require_instructor)])
def insights(video_id: VideoQuery, light: bool = False):
    """교수자 화면용 집계: 질문 수, 시점 히트맵, 질문 묶음(3건 미만은 숨김). 건수는 코드가 센다.
    light=true는 AI 없이 바로 나오는 부분(수, 비율, 히트맵)만: 화면이 먼저 보여 주고 묶음은 이어서 채운다."""
    try:
        return insights_mod.light(video_id) if light else insights_mod.insights(video_id)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


class VideoIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)


@app.post("/report", dependencies=[Depends(require_instructor)])
def report(body: VideoIn):
    """주간 리포트(요약, 반복 질문, 복습 안내, 대면 수업 준비). 숫자는 집계 코드가 만들고 모델은 문장만 쓴다."""
    try:
        return report_mod.report(body.video_id)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


@app.get("/suggestions", dependencies=[Depends(require_instructor)])
def suggestions(video_id: VideoQuery):
    try:
        return report_mod.suggestions(video_id)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


class WarmIn(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID)
    question: QuestionText


@app.post("/ask/warm", dependencies=[limited("warm", 40), limited("warm-all", 60, everyone=True)])      # 게이트웨이 키의 분당 한도를 미리 계산이 다 쓰지 않게 전체로도 센다
async def ask_warm(body: WarmIn):
    """입력을 멈춘 질문의 임베딩을 미리 만들어 둔다 (보내면 첫 글자가 더 빨리 나온다). 저장은 하지 않는다."""
    return {"ok": await run_in_threadpool(ask_mod.warm, body.video_id, body.question)}


@app.post("/ask/stream", dependencies=[limited("ask", 30), limited("ask-all", 120, everyone=True)])
def ask_stream(body: AskIn):
    """/ask와 같은 답을 SSE로 준다: delta(글자 조각)가 이어지다가 done(최종 결과) 하나로 끝난다. 실패는 error 이벤트."""
    def events():
        try:
            for kind, payload in ask_mod.ask_stream(body.video_id, body.t, body.question.strip(), mode=body.mode, history=[h.model_dump() for h in body.history], regen=body.regen, thread=body.thread, prev=body.prev):
                yield _sse(kind, {"t": payload} if kind == "delta" else payload)
        except ask_mod.UnknownVideo:
            yield _sse("error", {"status": 404, "error": "이 영상의 강의 맥락이 아직 없습니다"})
        except gateway.GatewayError as e:
            yield _sse("error", {"status": 502, "error": str(e)})
        except Exception:
            logging.getLogger("snowmate.ask").exception("답변 중 오류")
            yield _sse("error", {"status": 500, "error": "서버에 문제가 생겼어요"})
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class NoCacheFiles(StaticFiles):
    """브라우저가 예전 질문창 파일을 캐시해 두지 못하게 한다 (고치고 바로 확인하려는 개발용)."""
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-store"
        return resp


app.mount("/ext", NoCacheFiles(directory=config.ROOT / "extension"), name="ext")        # 대시보드가 쓰는 정적 파일(화면 코드, 글꼴, 이미지)


if config.DEV:      # 개발 모드에서만: 확장 파일을 일반 웹 주소로 내보낸다 (브라우저 자동화 도구로 질문창 화면을 확인하기 위해)
    @app.get("/dev/panel/panel.html")
    def dev_panel_html():
        """파일 버전을 CSS·JS 주소에 붙여서, 고칠 때마다 브라우저가 새 파일을 받게 한다."""
        v = dev.extension_version(config.ROOT / "extension")
        html = (config.ROOT / "extension" / "panel.html").read_text(encoding="utf-8")
        for name in ("panel.css", "panel-extra.css", "icons.js", "panel.js"):
            html = html.replace(f'"{name}"', f'"{name}?v={v}"')
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    app.mount("/dev/panel", NoCacheFiles(directory=config.ROOT / "extension"), name="dev-panel")
