"""SNOW:MATE 서버. 실행: python -m uvicorn server.main:app --port 8790"""
import hmac
import json

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from typing import Literal

from pydantic import BaseModel, Field

from . import ask as ask_mod
from . import forward as forward_mod
from . import ingest as ingest_mod
from . import insights as insights_mod
from . import report as report_mod
from . import config, corpus, dev, gateway

app = FastAPI(title="SNOW:MATE")
# 크롬은 https 페이지가 127.0.0.1로 보내는 요청에 사전 확인(Private Network Access)을 먼저 보낸다. 허용하지 않으면 개발용 질문창이 열리지 않는다.
# 로컬 개발용. 확장 프로그램은 background에서 호출하므로 실제로는 CORS가 필요 없지만, 테스트 페이지를 위해 연다.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"], allow_private_network=True)


def require_instructor(x_snowmate_key: str = Header(default="")):
    """교수자 화면용 주소는 접근 코드가 맞아야 한다. 학생 질문창(/ask, /forward 등)은 열려 있다.
    코드가 설정되지 않았으면 개발 모드에서만 통과시키고, 그 밖에는 모두 막는다 (fail-closed)."""
    if not config.INSTRUCTOR_KEY:
        if config.DEV:
            return
        raise HTTPException(503, "교수자 접근 코드가 설정되지 않았어요")
    if not hmac.compare_digest(x_snowmate_key.encode(), config.INSTRUCTOR_KEY.encode()):
        raise HTTPException(401, "접근 코드가 맞지 않아요")


class Segment(BaseModel):
    start: float
    end: float
    text: str


class IngestIn(BaseModel):
    video_id: str
    title: str = ""
    segments: list[Segment]


class Turn(BaseModel):
    q: str = Field(max_length=500)
    a: str = Field(max_length=1500)


class AskIn(BaseModel):
    video_id: str
    t: float = Field(ge=0, description="질문한 시점(초)")
    question: str = Field(min_length=1, max_length=500)
    mode: Literal["easier", "example", "steps", "prior", "refind"] | None = Field(None, description="꼬리 질문 방식 (없으면 새 질문)")
    history: list[Turn] = Field(default_factory=list, max_length=2, description="직전 질문과 답. 서버는 저장하지 않는다")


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


MAX_PDF_BYTES = 40 * 1024 * 1024


@app.post("/ingest/pdf")
async def ingest_pdf(request: Request, video_id: str, title: str = "", force: bool = False):
    """강의자료 PDF를 그대로 본문으로 올린다 (Content-Type: application/pdf). 같은 파일은 건너뛴다.
    확장 프로그램이 영상 페이지에서 학생의 SNOWBOARD 로그인으로 받은 PDF를 여기로 보내는 경로다 (spec 4)."""
    data = await request.body()
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "PDF 파일이 아니에요")
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(413, "파일이 너무 커요")
    try:
        return ingest_mod.ingest_pdf_bytes(video_id, title, data, force=force)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


@app.get("/materials/status")
def materials_status(video_id: str):
    """강의 내용이 준비되었는지: 확장 프로그램이 '준비 중' 표시를 정할 때 쓴다."""
    return corpus.material_status(video_id)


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


@app.post("/ask")
def ask(body: AskIn):
    try:
        return ask_mod.ask(body.video_id, body.t, body.question.strip(), mode=body.mode, history=[h.model_dump() for h in body.history])
    except LookupError:
        raise HTTPException(404, "이 영상의 강의 맥락이 아직 없습니다")
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class ForwardIn(BaseModel):
    video_id: str
    t: float = Field(ge=0)
    text: str = Field(min_length=1, max_length=800)


@app.post("/forward")
def forward(body: ForwardIn):
    """학생이 확인하고 누른 질문을 교수자 화면의 '교수자에게 온 질문'에 쌓는다. 익명이며 개인정보는 가린 글만 저장한다."""
    try:
        forward_mod.forward(body.video_id, body.t, body.text.strip())
    except forward_mod.MaskingUnavailable as e:
        raise HTTPException(503, str(e))
    return {"ok": True}


@app.get("/forwards", dependencies=[Depends(require_instructor)])
def forwards(video_id: str):
    return {"items": corpus.list_forwards(video_id)}


@app.get("/videos", dependencies=[Depends(require_instructor)])
def videos():
    return {"items": corpus.list_videos()}


@app.get("/dashboard")
def dashboard():
    """독립 대시보드 페이지. SNOWBOARD 강의 페이지에 주입하는 화면과 같은 모듈을 쓴다 (주입이 막힐 때의 대비책)."""
    return FileResponse(config.ROOT / "extension" / "dashboard.html", headers={"Cache-Control": "no-store"})



@app.get("/insights", dependencies=[Depends(require_instructor)])
def insights(video_id: str):
    """교수자 화면용 집계: 질문 수, 시점 히트맵, 질문 묶음(3건 미만은 숨김). 건수는 코드가 센다."""
    try:
        return insights_mod.insights(video_id)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


class VideoIn(BaseModel):
    video_id: str


class SupplementIn(VideoIn):
    label: str = Field(min_length=1, max_length=40)


@app.post("/report", dependencies=[Depends(require_instructor)])
def report(body: VideoIn):
    """주간 리포트(요약, 반복 질문, 복습 안내, 대면 수업 준비). 숫자는 집계 코드가 만들고 모델은 문장만 쓴다."""
    try:
        return report_mod.report(body.video_id)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


@app.get("/suggestions", dependencies=[Depends(require_instructor)])
def suggestions(video_id: str):
    try:
        return report_mod.suggestions(video_id)
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


@app.post("/supplement", dependencies=[Depends(require_instructor)])
def supplement(body: SupplementIn):
    try:
        return report_mod.supplement(body.video_id, body.label)
    except LookupError:
        raise HTTPException(404, "그 주제를 찾지 못했어요")
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


@app.post("/ask/stream")
def ask_stream(body: AskIn):
    """/ask와 같은 답을 SSE로 준다: delta(글자 조각)가 이어지다가 done(최종 결과) 하나로 끝난다. 실패는 error 이벤트."""
    def events():
        try:
            for kind, payload in ask_mod.ask_stream(body.video_id, body.t, body.question.strip(), mode=body.mode, history=[h.model_dump() for h in body.history]):
                yield _sse(kind, {"t": payload} if kind == "delta" else payload)
        except LookupError:
            yield _sse("error", {"status": 404, "error": "이 영상의 강의 맥락이 아직 없습니다"})
        except gateway.GatewayError as e:
            yield _sse("error", {"status": 502, "error": str(e)})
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
        html = html.replace('href="panel.css"', f'href="panel.css?v={v}"').replace('src="panel.js"', f'src="panel.js?v={v}"')
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    app.mount("/dev/panel", NoCacheFiles(directory=config.ROOT / "extension"), name="dev-panel")
