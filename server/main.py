"""SNOW:MATE 서버. 실행: python -m uvicorn server.main:app --port 8790"""
import json

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import ask as ask_mod
from . import config, corpus, dev, gateway

app = FastAPI(title="SNOW:MATE")
# 로컬 개발용. 확장 프로그램은 background에서 호출하므로 실제로는 CORS가 필요 없지만, 테스트 페이지를 위해 연다.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class Segment(BaseModel):
    start: float
    end: float
    text: str


class IngestIn(BaseModel):
    video_id: str
    title: str = ""
    segments: list[Segment]


class AskIn(BaseModel):
    video_id: str
    t: float = Field(ge=0, description="질문한 시점(초)")
    question: str = Field(min_length=1, max_length=500)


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


@app.post("/ingest")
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
        return ask_mod.ask(body.video_id, body.t, body.question.strip())
    except LookupError:
        raise HTTPException(404, "이 영상의 강의 맥락이 아직 없습니다")
    except gateway.GatewayError as e:
        raise HTTPException(502, str(e))


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/ask/stream")
def ask_stream(body: AskIn):
    """/ask와 같은 답을 SSE로 준다: delta(글자 조각)가 이어지다가 done(최종 결과) 하나로 끝난다. 실패는 error 이벤트."""
    def events():
        try:
            for kind, payload in ask_mod.ask_stream(body.video_id, body.t, body.question.strip()):
                yield _sse(kind, {"t": payload} if kind == "delta" else payload)
        except LookupError:
            yield _sse("error", {"status": 404, "error": "이 영상의 강의 맥락이 아직 없습니다"})
        except gateway.GatewayError as e:
            yield _sse("error", {"status": 502, "error": str(e)})
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
