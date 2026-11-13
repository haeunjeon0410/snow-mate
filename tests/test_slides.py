import pymupdf

from server import slides


def make_pdf(path, pages):
    doc = pymupdf.open()
    for text in pages:
        p = doc.new_page()
        if text:
            p.insert_text((72, 100), text, fontsize=12)
    doc.save(str(path))
    doc.close()


def test_reads_one_chunk_per_text_page_and_reports_image_only_pages(tmp_path):
    f = tmp_path / "s.pdf"
    make_pdf(f, ["Marginal cost is the extra cost of one more unit", "", "Monopoly sets the price itself"])
    r = slides.read_pdf(str(f))
    assert r["pages"] == 3
    assert [c["page"] for c in r["chunks"]] == [1, 3]       # 글자 없는 2쪽은 건너뛴다
    assert r["empty"] == [2]
    assert r["chunks"][0]["kind"] == "slide"
    assert "Marginal cost" in r["chunks"][0]["text"]
