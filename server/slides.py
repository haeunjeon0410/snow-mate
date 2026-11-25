"""강의자료 PDF를 쪽 단위 청크로 읽는다."""
import re
import shutil

import pymupdf

from . import config

MAX_PAGES = 500       # 실제 강의자료는 130쪽까지 확인했다 (알고리즘 5-Graph)
MIN_CHARS = 20        # 이보다 짧으면 그림뿐인 쪽으로 본다
MAX_CHARS = 1500
GAP_RATIO = 0.15      # 글자 사이가 글자 크기의 이만큼 이상 벌어져 있으면 띄어쓰기로 본다


def page_text(page) -> str:
    """쪽의 글자를 읽는다. 이 강의자료 PDF는 띄어쓰기 글자가 없고 글자 사이 간격만 있어서,
    기본 추출은 '정신질환중가장일반적인'처럼 붙어 나온다. 글자 위치로 간격을 읽어 띄어쓰기를 복원한다."""
    lines = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            out, prev_x1 = [], None
            for span in line["spans"]:
                for ch in span["chars"]:
                    c = ch["c"]
                    x0, x1 = ch["bbox"][0], ch["bbox"][2]
                    if prev_x1 is not None and c != " " and out and out[-1] != " " and x0 - prev_x1 > GAP_RATIO * span["size"]:
                        out.append(" ")
                    out.append(c)
                    prev_x1 = x1
            lines.append("".join(out))
    return " ".join(" ".join(lines).split())


def plain(text: str) -> str:
    """이미지 모델이 쓴 마크다운 기호(**, 줄머리 -)를 지운다. 근거 미리보기에 기호가 그대로 보이지 않게."""
    text = re.sub(r"\*\*|__|`", "", text)
    return re.sub(r"(?:(?<=\s)|^)[-*]\s+", "· ", text).strip()


BLANK_RATIO = 0.01   # 색이 있는 화소가 이보다 적으면 빈 쪽 (구분용 빈 슬라이드)


def _is_blank(page) -> bool:
    z = _zoom(page, 40 / 72, 800)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z))
    non_white = sum(1 for v in pix.samples[:: pix.n] if v < 250)
    return non_white / (pix.width * pix.height) < BLANK_RATIO


IMAGE_DIR = config.DATA_DIR / "slides"          # 쪽 이미지: data/slides/<영상ID>/<쪽>.jpg (질문창에서 "8쪽"을 누르면 이 화면을 대화에 올린다)
IMAGE_WIDTH = 1600                             # 가로 화소. 크게 보기에서도 글씨가 읽히게 (쪽당 약 150~400KB). 질문창의 작은 그림은 같은 이미지를 줄여 쓴다
MAX_SIDE = 4000                                # 쪽 화면 한 변의 상한(화소): 가로가 아주 좁거나 아주 긴 쪽이 메모리를 수 GB 쓰지 않게 (학생이 올릴 수 있는 경로)
DESCRIBE_SIDE = 2000                           # 그림 읽기에 보내는 화면의 긴 변 상한


def _zoom(page, want: float, side: int) -> float:
    w, h = max(page.rect.width, 1.0), max(page.rect.height, 1.0)
    return min(want, side / w, side / h)


def save_page_images(path: str, video_id: str) -> int:
    """PDF의 모든 쪽을 JPEG로 저장한다 (빈 쪽도 쪽수가 어긋나지 않게 저장한다). 이미 있는 영상 폴더는 비우고 다시 만든다."""
    out = IMAGE_DIR / video_id
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, 1):
            zoom = _zoom(page, IMAGE_WIDTH / max(page.rect.width, 1.0), MAX_SIDE)
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).save(str(out / f"{i}.jpg"), jpg_quality=78)
        return len(doc)


def page_image_path(video_id: str, page: int):
    f = IMAGE_DIR / video_id / f"{page}.jpg"
    return f if f.is_file() else None


def page_count(video_id: str) -> int:
    """저장된 쪽 이미지의 수 (쪽 번호는 1부터 빠짐없이 저장된다)."""
    d = IMAGE_DIR / video_id
    return sum(1 for f in d.glob("*.jpg")) if d.is_dir() else 0


def read_pdf(path: str, describe=None, max_describe: int | None = None) -> dict:
    """반환: {"chunks": [{kind, page, text}], "pages": 전체 쪽수, "blank": 빈 쪽, "empty": 그림은 있는데 글로 못 읽은 쪽}.
    describe(png 바이트) → 글: 주어지면 글자 없는 그림 쪽을 이미지로 읽어 청크로 넣는다. max_describe: 그림 읽기(모델 호출) 상한 (넘는 쪽은 읽지 않은 쪽으로)."""
    chunks, empty, blank = [], [], []
    described = 0
    with pymupdf.open(path) as doc:
        if len(doc) > MAX_PAGES:                                  # 쪽이 수천 개인 파일은 읽는 데 서버를 오래 붙잡는다 (학생이 올릴 수 있는 경로)
            raise ValueError(f"쪽이 너무 많아요 ({len(doc)}쪽, 상한 {MAX_PAGES}쪽)")
        for i, page in enumerate(doc, 1):
            text = page_text(page)
            if len(text) < MIN_CHARS:
                if _is_blank(page):
                    blank.append(i)
                    continue
                z = _zoom(page, 100 / 72, DESCRIBE_SIDE)
                can = describe and (max_describe is None or described < max_describe)
                described += 1 if can else 0
                text = plain(" ".join(describe(page.get_pixmap(matrix=pymupdf.Matrix(z, z)).tobytes("png")).split())) if can else ""
                if len(text) < MIN_CHARS:
                    empty.append(i)
                    continue
            chunks.append({"kind": "slide", "page": i, "text": text[:MAX_CHARS]})
        return {"chunks": chunks, "pages": len(doc), "blank": blank, "empty": empty}
