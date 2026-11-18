"""PowerPoint(.pptx, .ppt) 읽기 (F78): 형식 가르기, 슬라이드마다의 글, 표·메모, 글이 없는 쪽, 옛 .ppt 기록 읽기."""
import io
import struct

import os

import pytest

from conftest import fake_embed
from server import config, ingest, office


def _pptx() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "재귀 알고리즘"
    s1.placeholders[1].text = "재귀는 자기 자신을 다시 호출한다.\n종료 조건이 필요하다."
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "시간 복잡도 표"
    tbl = s2.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    tbl.cell(0, 0).text, tbl.cell(0, 1).text, tbl.cell(1, 0).text, tbl.cell(1, 1).text = "정렬", "시간", "병합", "n log n"
    s2.notes_slide.notes_text_frame.text = "표를 천천히 설명한다"
    prs.slides.add_slide(prs.slide_layouts[6])                      # 아무 글도 없는 슬라이드
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_sniff_uses_content_not_names():
    assert office.sniff(b"%PDF-1.4 ...") == "pdf"
    assert office.sniff(_pptx()) == "pptx"
    assert office.sniff(b"PK\x03\x04 not a zip") is None
    assert office.sniff(b"<html>") is None and office.sniff(b"") is None
    assert office.sniff(office.OLE_MAGIC + b"x" * 100) is None          # OLE지만 PowerPoint가 아니다


def test_pptx_text_tables_notes_and_empty_slides():
    r = office.read(_pptx(), "pptx")
    assert r["pages"] == 3 and r["blank"] == [] and r["empty"] == [3]
    by = {c["page"]: c["text"] for c in r["chunks"]}
    assert "재귀 알고리즘" in by[1] and "종료 조건이 필요하다" in by[1]
    assert "정렬 | 시간" in by[2] and "병합 | n log n" in by[2] and "표를 천천히 설명한다" in by[2]
    assert all(c["kind"] == "slide" for c in r["chunks"])


def _rec(rtype, body=b"", ver=0, inst=0):
    return struct.pack("<HHI", (inst << 4) | ver, rtype, len(body)) + body


def test_ppt_records_slide_list_and_slide_containers_are_merged_in_order():
    ch = lambda s: _rec(0x0FA0, s.encode("utf-16-le"))                    # TextCharsAtom
    by = lambda s: _rec(0x0FA8, s.encode("cp1252"))                       # TextBytesAtom
    persist = _rec(0x03F3, b"\x00" * 20)
    slide_list = _rec(0x0FF0, persist + ch("하노이 탑") + by("Hanoi tower") + persist + ch("병합 정렬은 분할 정복이다"), ver=0xF, inst=0)
    master_list = _rec(0x0FF0, persist + ch("마스터 글자는 쓰지 않는다"), ver=0xF, inst=1)
    textbox = lambda t: _rec(0x0F00, _rec(0x0F0D, ch(t), ver=0xF), ver=0xF)    # 글상자 묶음 안의 글
    slide1 = _rec(0x03EE, textbox("재귀 호출 도식"), ver=0xF)
    slide2 = _rec(0x03EE, textbox("합치는 단계") + textbox("병합 정렬은 분할 정복이다"), ver=0xF)
    document = _rec(0x03E8, slide_list + master_list, ver=0xF)
    stream = document + slide1 + slide2
    out = office.parse_ppt_stream(stream)
    assert len(out) == 2
    assert "하노이 탑" in out[0] and "Hanoi tower" in out[0] and "재귀 호출 도식" in out[0]
    assert out[1].count("병합 정렬은 분할 정복이다") == 1 and "합치는 단계" in out[1]      # 같은 글이 두 곳에 있어도 한 번만
    assert not any("마스터" in t for t in out)


def test_ingest_accepts_pptx_stores_text_without_page_images(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "o.db")
    monkeypatch.setattr(ingest.slides, "IMAGE_DIR", tmp_path / "img")
    (tmp_path / "img" / "v1").mkdir(parents=True)
    (tmp_path / "img" / "v1" / "1.jpg").write_bytes(b"old")                 # 예전 PDF의 쪽 화면
    monkeypatch.setattr(ingest.gateway, "embed", fake_embed)
    blob = _pptx()                                                         # 같은 바이트로 두 번 올린다 (pptx를 만들 때마다 만든 시각이 들어가 바이트가 달라진다)
    out = ingest.ingest_pdf_bytes("v1", "알고리즘 강의", blob, db_path=tmp_path / "o.db")
    assert out["status"] == "ingested" and out["unread"] == [3] and out["slides"] == 2
    assert not (tmp_path / "img" / "v1").exists()
    again = ingest.ingest_pdf_bytes("v1", "알고리즘 강의", blob, db_path=tmp_path / "o.db")
    assert again["status"] == "unchanged"                                    # 같은 파일은 다시 처리하지 않는다


def test_endpoint_rejects_other_files_and_accepts_pptx(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from server import main
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "e.db")
    monkeypatch.setattr(ingest.slides, "IMAGE_DIR", tmp_path / "img")
    monkeypatch.setattr(ingest.gateway, "embed", fake_embed)
    main._hits.clear()
    c = TestClient(main.app)
    assert c.post("/ingest/pdf?video_id=v2", content=b"<html>").status_code == 400
    r = c.post("/ingest/pdf?video_id=v2&title=t", content=_pptx())
    assert r.status_code == 200 and r.json()["status"] == "ingested"
    main._hits.clear()


def _fake_pdf(pages=2) -> bytes:
    import pymupdf
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 100), f"Slide {i + 1} recursion and base case explained in a sentence", fontsize=14)
    return doc.tobytes()


def test_powerpoint_is_converted_to_pdf_so_page_images_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "c.db")
    monkeypatch.setattr(ingest.slides, "IMAGE_DIR", tmp_path / "img")
    monkeypatch.setattr(ingest.gateway, "embed", fake_embed)
    monkeypatch.setattr(ingest.convert, "to_pdf", lambda data, kind: _fake_pdf(2))
    out = ingest.ingest_pdf_bytes("v1", "t", _pptx(), db_path=tmp_path / "c.db", describe=lambda png: "")
    assert out["status"] == "ingested" and out["converted"] is True and out["slides"] == 2
    assert sorted(p.name for p in (tmp_path / "img" / "v1").iterdir()) == ["1.jpg", "2.jpg"]            # 쪽 화면이 저장되어 근거 칩을 누를 수 있다


def test_conversion_failure_falls_back_to_text_only(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "f.db")
    monkeypatch.setattr(ingest.slides, "IMAGE_DIR", tmp_path / "img")
    monkeypatch.setattr(ingest.gateway, "embed", fake_embed)
    monkeypatch.setattr(ingest.convert, "to_pdf", lambda data, kind: None)
    out = ingest.ingest_pdf_bytes("v1", "t", _pptx(), db_path=tmp_path / "f.db")
    assert out["status"] == "ingested" and out["converted"] is False and out["slides"] == 2          # 글만 읽는 방법으로 물러난다
    assert not (tmp_path / "img" / "v1").exists()


def test_converter_choice_follows_the_setting(monkeypatch):
    from server import convert
    monkeypatch.setenv("SLIDE_CONVERTER", "none")
    assert convert.available() is None and convert.to_pdf(b"x", "ppt") is None
    monkeypatch.setenv("SLIDE_CONVERTER", "libreoffice")
    monkeypatch.setattr(convert, "_soffice", lambda: None)
    assert convert.available() is None


@pytest.mark.skipif(not os.environ.get("SNOWMATE_TEST_POWERPOINT"), reason="실제 PowerPoint가 있는 컴퓨터에서 SNOWMATE_TEST_POWERPOINT=1로만")
def test_real_powerpoint_conversion(monkeypatch):
    import pymupdf

    from server import convert
    monkeypatch.setenv("SLIDE_CONVERTER", "auto")
    pdf = convert.to_pdf(_pptx(), "pptx")
    assert pdf is not None
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert len(doc) == 3 and "재귀 알고리즘" in doc[0].get_text()
