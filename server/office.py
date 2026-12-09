"""PowerPoint(.pptx, .ppt)에서 쪽(슬라이드)별 글을 읽는다. 한국 대학의 강의자료는 PDF뿐 아니라 PPT도 많다(11/18 데이터베이스 과목은 전부 .ppt였다, F78).
LibreOffice 같은 큰 프로그램 없이 파이썬만으로 한다: .pptx는 python-pptx, 옛 .ppt(바이너리)는 olefile로 「PowerPoint Document」 글 기록을 직접 읽는다.
글만 읽는다: 쪽 화면(이미지)과 그림 속 글자는 없다(그림 쪽 읽기는 PDF만). 반환 모양은 slides.read_pdf와 같다."""
import io
import re
import struct

MIN_CHARS = 8                       # 슬라이드의 글이 이보다 짧으면 그림뿐인 쪽으로 본다 (제목 한 줄짜리 구분 슬라이드는 청크로 쓰지 않는다)
MAX_CHARS = 1500
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


MAX_ZIP_MEMBERS = 5000                       # PowerPoint 묶음 안의 항목 수 상한
MAX_UNZIPPED_BYTES = 400 * 1024 * 1024       # 풀었을 때 크기 상한 (올릴 수 있는 파일은 40MB까지다)


def sniff(data: bytes) -> str | None:
    """"pdf" | "pptx" | "ppt" | None. 파일 이름은 믿지 않고 내용으로 가른다."""
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            import zipfile
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                if len(infos) > MAX_ZIP_MEMBERS or sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
                    return None                               # 풀면 메모리를 다 쓰는 파일(압축 폭탄): 글만 읽는 길(python-pptx)은 모든 항목을 통째로 푼다 (12/09 점검)
                return "pptx" if any(i.filename.startswith("ppt/slides/") for i in infos) else None
        except Exception:
            return None
    if data[:8] == OLE_MAGIC:
        try:
            import olefile
            with olefile.OleFileIO(io.BytesIO(data)) as ole:
                return "ppt" if ole.exists("PowerPoint Document") else None
        except Exception:
            return None
    return None


def _clean(text: str) -> str:
    text = text.replace("\x0b", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0c\x0e-\x1f]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _result(slides: list[str]) -> dict:
    chunks, empty = [], []
    for i, t in enumerate(slides, 1):
        t = _clean(t)
        if len(t) < MIN_CHARS:
            empty.append(i)
            continue
        chunks.append({"kind": "slide", "page": i, "text": t[:MAX_CHARS]})
    return {"chunks": chunks, "pages": len(slides), "blank": [], "empty": empty}


# ---------- .pptx ----------
def _shape_texts(shape, out: list[str]) -> None:
    if getattr(shape, "has_text_frame", False) and shape.text_frame is not None:
        for p in shape.text_frame.paragraphs:
            t = "".join(r.text for r in p.runs).strip()
            if t:
                out.append(t)
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                out.append(" | ".join(cells))
    if getattr(shape, "shapes", None) is not None:                  # 묶음 도형
        for s in shape.shapes:
            _shape_texts(s, out)


def read_pptx(data: bytes) -> dict:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    slides = []
    for slide in prs.slides:
        parts: list[str] = []
        for shape in slide.shapes:
            _shape_texts(shape, parts)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                parts.append(note)
        slides.append("\n".join(parts))
    return _result(slides)


# ---------- .ppt (옛 바이너리) ----------
# 기록 머리: 2바이트(버전 4비트 + 인스턴스 12비트), 종류 2바이트, 길이 4바이트. 버전 0xF는 안에 기록이 더 든 묶음이다.
SLIDE_CONTAINER, SLIDE_LIST, SLIDE_PERSIST = 0x03EE, 0x0FF0, 0x03F3
TEXT_CHARS, TEXT_BYTES = 0x0FA0, 0x0FA8


def _walk(buf: bytes, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        ver_inst, rtype, rlen = struct.unpack_from("<HHI", buf, pos)
        body = pos + 8
        stop = min(body + rlen, end)
        yield ver_inst & 0xF, ver_inst >> 4, rtype, body, stop
        pos = body + rlen


def _text_of(buf: bytes, rtype: int, body: int, stop: int) -> str:
    raw = buf[body:stop]
    return raw.decode("utf-16-le", errors="ignore") if rtype == TEXT_CHARS else raw.decode("cp1252", errors="ignore")


def parse_ppt_stream(buf: bytes) -> list[str]:
    """「PowerPoint Document」 스트림에서 슬라이드마다의 글. 두 곳의 글을 슬라이드 순서대로 합친다:
    ① 문서의 슬라이드 목록(SlideListWithText): SlidePersistAtom이 슬라이드를 가르고 그 뒤의 글 기록이 그 슬라이드의 글(제목·본문 자리)
    ② 슬라이드 묶음(SlideContainer) 안의 글(자리가 아닌 글상자). 슬라이드 묶음은 파일에 나온 순서를 슬라이드 순서로 본다 (여러 번 고쳐 저장한 파일에서는 어긋날 수 있다)."""
    from_list: list[list[str]] = []
    from_slides: list[list[str]] = []

    def collect_texts(start, end, into):
        for ver, inst, rtype, body, stop in _walk(buf, start, end):
            if ver == 0xF:
                collect_texts(body, stop, into)
            elif rtype in (TEXT_CHARS, TEXT_BYTES):
                t = _text_of(buf, rtype, body, stop).strip()
                if t:
                    into.append(t)

    def visit(start, end):
        for ver, inst, rtype, body, stop in _walk(buf, start, end):
            if rtype == SLIDE_LIST and inst == 0:                      # inst 0: 슬라이드 (1은 마스터, 2는 메모)
                for v2, i2, t2, b2, s2 in _walk(buf, body, stop):
                    if t2 == SLIDE_PERSIST:
                        from_list.append([])
                    elif t2 in (TEXT_CHARS, TEXT_BYTES) and from_list:
                        t = _text_of(buf, t2, b2, s2).strip()
                        if t:
                            from_list[-1].append(t)
            elif rtype == SLIDE_CONTAINER:
                texts: list[str] = []
                collect_texts(body, stop, texts)
                from_slides.append(texts)
            elif ver == 0xF:
                visit(body, stop)
    visit(0, len(buf))
    out = []
    for i in range(max(len(from_list), len(from_slides))):
        seen, parts = set(), []
        for t in (from_list[i] if i < len(from_list) else []) + (from_slides[i] if i < len(from_slides) else []):
            if t not in seen:                                         # 같은 글이 두 곳에 있으면 한 번만
                seen.add(t)
                parts.append(t)
        out.append("\n".join(parts))
    return out


def read_ppt(data: bytes) -> dict:
    import olefile
    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        buf = ole.openstream("PowerPoint Document").read()
    return _result(parse_ppt_stream(buf))


def read(data: bytes, kind: str) -> dict:
    return read_pptx(data) if kind == "pptx" else read_ppt(data)
