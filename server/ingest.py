"""강의 내용을 서버 저장소에 넣는다. 파일 종류로 구분한다:
  .pdf            강의자료 (쪽 단위, 시간 정보 없음)
  .srt/.vtt/.json 교수님 설명의 대본 (시간 구간)
사용: python -m server.ingest <video_id> <파일> [--title 제목]
video_id는 SNOWBOARD 영상 주소 cmaker.sookmyung.ac.kr/em/<video_id>의 마지막 부분이다."""
import argparse
import hashlib
import logging
import tempfile
import time
from pathlib import Path

import shutil

from . import convert, corpus, gateway, office, slides, terms, transcript, vision

_log = logging.getLogger("uvicorn.error")       # 서버 로그에 보이게 (uvicorn이 이 이름만 INFO를 출력한다)


SOURCE_DIR = slides.IMAGE_DIR.parent / "sources"      # 교수님이 올린 강의자료 원본(PDF·PowerPoint): 보충 자료를 그 자료의 글꼴·크기·색·자리 그대로 만들 때 읽는다 (ADR-0044)


def source_path(video_id: str) -> Path | None:
    """보관한 원본 파일 (없으면 None)."""
    for ext in ("pdf", "pptx", "ppt"):
        p = SOURCE_DIR / f"{video_id}.{ext}"
        if p.is_file():
            return p
    return None


def keep_source(video_id: str, data: bytes, kind: str) -> None:
    """원본을 보관한다 (같은 영상의 예전 원본은 지운다). 실패해도 강의자료 준비는 계속한다."""
    try:
        SOURCE_DIR.mkdir(parents=True, exist_ok=True)
        for ext in ("pdf", "pptx", "ppt"):
            (SOURCE_DIR / f"{video_id}.{ext}").unlink(missing_ok=True)
        (SOURCE_DIR / f"{video_id}.{kind if kind in ('pdf', 'pptx', 'ppt') else 'pdf'}").write_bytes(data)
    except OSError:
        _log.exception("강의자료 원본을 보관하지 못했어요: %s", video_id)


def ingest_pdf_bytes(video_id: str, title: str, data: bytes, *, describe=None, force=False, db_path=None, max_describe: int | None = None) -> dict:
    """업로드된 PDF를 강의자료로 넣는다. 같은 파일(해시가 같음)은 다시 처리하지 않는다 (임베딩·이미지 읽기에 크레딧이 든다).
    원본 파일은 보관한다: 같은 파일이 다시 오면 원본만 없을 때 채운다 (모델 호출 없음)."""
    t0 = time.time()
    digest = hashlib.sha256(data).hexdigest()
    kind = office.sniff(data) or "pdf"
    if not force and corpus.get_slide_hash(video_id, db_path) == digest:
        if source_path(video_id) is None:
            keep_source(video_id, data, kind)
        return {"status": "unchanged", **corpus.material_status(video_id, db_path)}
    pdf = data
    converted = False
    if kind != "pdf":                                           # PowerPoint: 먼저 PDF로 바꿔 본다 (쪽 화면과 그림 읽기를 쓰려고). 변환기가 없거나 실패하면 글만 읽는다 (ADR-0018)
        pdf = convert.to_pdf(data, kind)
        converted = pdf is not None
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "upload.pdf"
        if pdf is not None:
            f.write_bytes(pdf)
            r = slides.read_pdf(str(f), describe=describe or vision.describe_page, max_describe=max_describe)
        else:
            r = office.read(data, kind)
        if not r["chunks"]:
            corpus.set_slide_hash(video_id, digest, db_path)          # 읽을 글이 없는 파일(스캔본 등)도 해시를 적어 둔다: 학생마다 올릴 때 다시 읽지 않게 (영상 행이 없으면 아무 일도 없다)
            if max_describe is None:                                  # 믿을 수 있는 업로드만 글 없는 원본도 보관한다 (낯선 업로드의 빈 파일이 쌓이지 않게)
                keep_source(video_id, data, kind)
            return {"status": "empty", "blank": r["blank"], "unread": r["empty"]}
        vecs = gateway.embed_many([c["text"] for c in r["chunks"]])      # 쪽 화면을 바꾸기 전에 임베딩부터: 실패하면 예전 청크와 예전 쪽 화면이 그대로 짝을 이룬다. 쪽이 많아도 한 호출이 시간 제한을 넘지 않게 나눠 보낸다(F94)
        if pdf is not None:
            slides.save_page_images(str(f), video_id)
        else:
            shutil.rmtree(slides.IMAGE_DIR / video_id, ignore_errors=True)       # 같은 영상에 예전 쪽 화면이 남아 있으면 쪽 번호가 어긋나므로 지운다
    corpus.save_chunks(video_id, title or video_id, "slide", r["chunks"], vecs, db_path)
    corpus.set_slide_hash(video_id, digest, db_path)
    keep_source(video_id, data, kind)                                # 원본은 읽기에 성공한 뒤에만 보관한다 (깨진 파일이 낯선 번호마다 쌓이지 않게)
    if corpus.material_status(video_id, db_path)["speech"] > 0:
        terms.correct_later(video_id, db_path)           # 받아쓰기가 먼저였다면 이제 용어를 맞출 강의자료가 생겼다
    _log.info("PDF 준비 %s: %d쪽(글 %d조각, 그림 읽기 필요 %d쪽)%s %.1f초", video_id, len(r["chunks"]) + len(r["blank"]) + len(r["empty"]), len(r["chunks"]), len(r["empty"]), " PowerPoint 변환" if converted else "", time.time() - t0)
    return {"status": "ingested", "blank": r["blank"], "unread": r["empty"], "converted": converted, **corpus.material_status(video_id, db_path)}


def run(video_id: str, path: str, title: str = "") -> str:
    if path.lower().endswith(".pdf"):
        r = slides.read_pdf(path, describe=vision.describe_page)
        kind, chunks = "slide", r["chunks"]
        if chunks:
            slides.save_page_images(path, video_id)
        note = f" (빈 쪽 {len(r['blank'])}개, 읽지 못한 그림 쪽 {len(r['empty'])}개)"
    else:
        kind, chunks = "speech", corpus.chunk_segments(transcript.load(path))
        note = ""
    if not chunks:
        raise SystemExit("읽을 글이 없습니다")
    vecs = gateway.embed_many([c["text"] for c in chunks])
    corpus.save_chunks(video_id, title or video_id, kind, chunks, vecs)
    return f"{kind} {len(chunks)}개를 저장했습니다{note}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("file")
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    print(run(a.video_id, a.file, a.title))
