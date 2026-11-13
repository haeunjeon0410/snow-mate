"""강의자료 PDF를 쪽 단위 청크로 읽는다."""
import pymupdf

MIN_CHARS = 20        # 이보다 짧으면 그림뿐인 쪽으로 본다
MAX_CHARS = 1500


def read_pdf(path: str) -> dict:
    """반환: {"chunks": [{kind, page, text}], "pages": 전체 쪽수, "empty": 글자가 거의 없는 쪽 번호 목록}."""
    chunks, empty = [], []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, 1):
            text = " ".join(page.get_text().split())
            if len(text) < MIN_CHARS:
                empty.append(i)
                continue
            chunks.append({"kind": "slide", "page": i, "text": text[:MAX_CHARS]})
        return {"chunks": chunks, "pages": len(doc), "empty": empty}
