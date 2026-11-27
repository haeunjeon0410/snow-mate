"""단원 정리 PDF (피드백 7차): 화면과 같은 필기노트를 A4로, 글꼴은 쓴 글자만 넣어 가볍게."""
import pymupdf

from server import summary_pdf


def test_summary_pdf_keeps_the_note_layers_and_stays_small():
    s = {"headline": "**리스** 계약의 회계처리", "points": [
        {"t": 0, "lv": 0, "text": "리스의 정의", "star": True},
        {"t": 5, "lv": 1, "text": "**리스**: 사용 통제권을 이전하는 계약"},
        {"t": 9, "lv": 1, "ex": True, "text": "차량을 3년 빌려 쓰는 계약"},
        {"t": 400, "lv": 0, "text": "금융리스와 운용리스"},
        {"t": 410, "lv": 1, "text": "위험과 보상의 대부분이 이전되면 금융리스"}],
        "terms": [{"ko": "사용권자산", "en": "", "def": "기초자산을 사용할 권리"}]}
    pdf = summary_pdf.render(s, [{"t": 0, "title": "리스 계약"}, {"t": 300, "title": "리스의 분류"}], "11주차(1)", "재무회계")
    text = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text().replace(chr(0xA0), " ")          # 글자 사이는 붙지 않는 빈칸으로 나온다
    assert pdf[:4] == b"%PDF" and len(pdf) < 300_000                                  # 글꼴을 통째로 넣으면 5MB가 넘었다
    for want in ("리스 계약", "리스의 분류", "★", "예)", "사용권자산", "리스 계약의 회계처리"):
        assert want in text, want
    assert text.index("리스의 정의") < text.index("차량을 3년") < text.index("리스의 분류")


def test_groups_follow_chapter_start_times():
    groups = summary_pdf._groups([{"t": 10, "text": "a"}, {"t": 320, "text": "b"}, {"t": None, "text": "c"}], [{"t": 0, "title": "1"}, {"t": 300, "title": "2"}])
    assert [(name, [p["text"] for p in items]) for name, items in groups] == [("1", ["a"]), ("2", ["b"]), ("", ["c"])]


def test_won_amounts_and_stray_terminal_codes_print_cleanly():
    """모델이 「예)」 줄에 터미널 색 코드를 섞고 원화 기호를 역슬래시로 쓴 요약이 PDF에 그대로 찍혔다 (11/27). 화면처럼 ₩, 색 코드는 뺀다."""
    from server import learn
    esc, bs = chr(27), chr(92)
    s = learn._tidy({"headline": "리스", "points": [{"t": 0, "text": f"{esc}[31m{bs}1,000,000=PX2.48685{esc}[0m", "lv": 1, "ex": True}], "terms": []})
    assert s["points"][0]["text"] == bs + "1,000,000=PX2.48685"
    text = "".join(p.get_text() for p in pymupdf.open(stream=summary_pdf.render(s, [], "리스 기본 개념"), filetype="pdf"))
    assert "₩1,000,000" in text and "[31m" not in text


def test_math_symbols_and_words_copy_and_search_as_written():
    """숫자 사이의 =, +, × 등이 Pretendard의 다른 글리프로 바뀌어 복사하면 엉뚱한 한자가 나왔다 (11/27). 그 뒤 넣은 보이지 않는 띄움 때문에
    「K-IFRS」「10:30」 같은 낱말은 검색되지 않았고 띄어쓰기는 U+00A0로 나왔다 (11/27 점검). 글자 정보가 쓴 글자 그대로다."""
    s = {"headline": "식", "points": [{"t": 0, "text": "1,000=PX2.4+60, 3×4, 3<4, K-IFRS 10:30, 2026-11-27, 리스 부채", "lv": 1, "ex": True}], "terms": []}
    doc = pymupdf.open(stream=summary_pdf.render(s, [], "식"), filetype="pdf")
    text = "".join(p.get_text() for p in doc)
    assert "1,000=PX2.4+60, 3×4, 3<4, K-IFRS 10:30, 2026-11-27, 리스 부채" in text.replace("\n", "")
    assert "\xa0" not in text and "\u200b" not in text
    for q in ("K-IFRS", "10:30", "2026-11-27", "3<4", "리스 부채"):
        assert doc[0].search_for(q), q


def test_summary_pdf_route_serves_only_a_stored_summary(tmp_path, monkeypatch):
    """저장된 요약이 없으면 404이고 모델을 부르지 않는다 (이 주소로 요약 만들기를 시작할 수 있었다, 11/27 점검)."""
    from fastapi.testclient import TestClient

    from conftest import fake_embed
    from server import config, corpus, gateway, main
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "s.db")
    corpus.save_chunks("v1", "강의", "speech", [{"kind": "speech", "start": 0.0, "end": 60.0, "text": "리스 설명"}], fake_embed(["리스 설명"]), tmp_path / "s.db")
    called = []
    monkeypatch.setattr(gateway, "chat", lambda *a, **k: called.append(1) or "x")
    main._hits.clear()
    r = TestClient(main.app).get("/lecture/v1/summary.pdf")
    assert r.status_code == 404 and not called
