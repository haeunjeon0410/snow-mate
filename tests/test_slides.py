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
    assert r["blank"] == [2]                                  # 아무것도 그려지지 않은 쪽은 빈 쪽
    assert r["empty"] == []
    assert r["chunks"][0]["kind"] == "slide"
    assert "Marginal cost" in r["chunks"][0]["text"]


def test_restores_spaces_from_gaps_when_the_pdf_has_no_space_characters(tmp_path):
    # 강의자료 PDF처럼 띄어쓰기 글자 없이 단어 사이를 비워 두기만 한 쪽
    doc = pymupdf.open()
    p = doc.new_page()
    x = 72
    for word in ["Marginal", "cost", "equals", "price"]:
        p.insert_text((x, 100), word, fontsize=20)
        x += pymupdf.get_text_length(word, fontsize=20) + 9      # 단어 사이 간격(글자 크기의 0.45)
    f = tmp_path / "gap.pdf"
    doc.save(str(f))
    doc.close()
    r = slides.read_pdf(str(f))
    assert r["chunks"][0]["text"] == "Marginal cost equals price"


def test_image_only_pages_are_read_with_the_describer_and_blank_pages_are_skipped(tmp_path):
    doc = pymupdf.open()
    doc.new_page()                                            # 1쪽: 빈 쪽
    p = doc.new_page()
    p.draw_rect(pymupdf.Rect(50, 50, 500, 700), fill=(0.2, 0.3, 0.8))       # 2쪽: 글자 없이 그림만
    f = tmp_path / "img.pdf"
    doc.save(str(f))
    doc.close()
    seen = []
    r = slides.read_pdf(str(f), describe=lambda png: seen.append(png[:4]) or "벤조디아제핀계 불안 치료 약물: Xanax, Valium, Ativan 목록")
    assert r["blank"] == [1] and r["empty"] == []
    assert [c["page"] for c in r["chunks"]] == [2]
    assert seen == [b"\x89PNG"]   # only the image page was sent as an image
    r2 = slides.read_pdf(str(f))                              # describe가 없으면 읽지 못한 쪽으로 남긴다
    assert r2["chunks"] == [] and r2["empty"] == [2]


def test_plain_removes_markdown_marks_from_image_readings():
    assert slides.plain("- **교감 신경계**: 왼쪽 - 부교감: 오른쪽, 시상하부-뇌하수체") == "· 교감 신경계: 왼쪽 · 부교감: 오른쪽, 시상하부-뇌하수체"


def test_pdf_with_too_many_pages_is_refused_before_reading(tmp_path, monkeypatch):
    import pymupdf
    from server import slides
    monkeypatch.setattr(slides, "MAX_PAGES", 3)
    d = pymupdf.open()
    for _ in range(4):
        d.new_page()
    f = tmp_path / "big.pdf"
    d.save(str(f))
    import pytest
    with pytest.raises(ValueError):
        slides.read_pdf(str(f))
