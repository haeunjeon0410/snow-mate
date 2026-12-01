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
    for want in ("리스 계약", "리스의 분류", "★", "사용권자산", "리스 계약의 회계처리", "사용 통제권을 이전하는 계약", "위험과 보상의 대부분"):
        assert want in text, want
    assert "차량을 3년" not in text                                                   # 핵심만 (11/28): 예시는 싣지 않는다
    assert text.index("리스의 정의") < text.index("사용 통제권") < text.rindex("리스의 분류")          # 주차만 있는 제목은 머리에 챕터 이름이 나온다: 본문의 것은 마지막
    assert "11주차(1) 리스 계약 · 리스의 분류" in text and "재무회계" in text          # 제목 앞에 주차, 부제는 과목


def test_core_keeps_a_definition_and_a_stressed_line_per_concept():
    items = [{"lv": 0, "text": "리스기간"}, {"lv": 1, "text": "해지불능기간에서 시작한다"}, {"lv": 1, "text": "**리스기간**은 사용권을 갖는 기간"},
             {"lv": 1, "text": "연장이 확실하면 포함", "star": True}, {"lv": 1, "ex": True, "text": "3년 + 2년"}, {"lv": 1, "text": "그 밖의 설명"}]
    (head, keep), = summary_pdf.core(items)
    assert head["text"] == "리스기간" and [k["text"] for k in keep] == ["**리스기간**은 사용권을 갖는 기간", "연장이 확실하면 포함"]


def test_long_summaries_flow_onto_more_pages_without_losing_the_end():
    """줄 사이를 안쪽 여백과 선으로 나눴을 때 MuPDF가 쪽 넘김을 잘못 재어 첫 쪽 뒤가 통째로 빠졌다 (11/28). 마지막 챕터와 용어까지 나온다."""
    chapters = [{"t": k * 600, "title": f"{k + 1}장 제목"} for k in range(9)]
    points = []
    for k in range(9):
        for j in range(4):
            points += [{"t": k * 600 + j, "lv": 0, "text": f"개념 {k}-{j}", "star": j == 0},
                       {"t": k * 600 + j, "lv": 1, "text": f"**용어 {k}{j}**는 강의에서 길게 설명한 정의 문장이 이어지는 한 줄짜리 설명이다 " * 2},
                       {"t": k * 600 + j, "lv": 1, "text": "교수님이 강조한 줄", "star": True}]
    pdf = summary_pdf.render({"headline": "요약", "points": points, "terms": [{"ko": "마지막 용어", "en": "last", "def": "끝"}]}, chapters, "강의", "강좌")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    text = "".join(pg.get_text() for pg in doc)
    assert len(doc) >= 2 and "9장 제목" in text and "개념 8-3" in text and "마지막 용어" in text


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


def test_pdf_titles_drop_notes_and_section_numbers():
    ch = ["리스 계약 회계 처리", "리스 계약의 요건"]                                # 11/28: 「(출석 X, 복습용)」·「19장 1절」 없이 내용 제목, 주차만 있으면 챕터 이름으로
    assert summary_pdf.lecture_title("11주차(1)(출석 X, 복습용): 19장 1절,2절 리스 기본 개념", ch) == ("11주차(1)", "리스 기본 개념")
    assert summary_pdf.lecture_title("11주차(2)(출석 X, 복습용): 19장 2절 고정리스료 계산 및 3절 리스이용자 회계처리", ch) == ("11주차(2)", "고정리스료 계산 및 리스이용자 회계처리")
    assert summary_pdf.lecture_title("7주차(2)(출석 X, 복습용)", ch) == ("7주차(2)", "리스 계약 회계 처리 · 리스 계약의 요건")
    assert summary_pdf.lecture_title("6주차(2)(출석 X, 복습용): 화면 안나오고 소리만 나와요..", ch)[0] == "6주차(2)"
    assert summary_pdf.lecture_title("260924-3-dynamic_programming(1)", ch, 4) == ("4주차", "Dynamic Programming (1)")          # 이름 속 3은 장 번호다: 주차는 저장된 값
    assert summary_pdf.lecture_title("5-graph-MST", ch) == ("", "Graph MST")
    assert summary_pdf.lecture_title("재귀 제2장", ch) == ("", "재귀 제2장")


def test_a_drawn_pdf_is_kept_on_disk_so_a_restart_does_not_draw_it_again(tmp_path, monkeypatch):
    """한 번 그리는 데 8~10초가 든다(12/01): 그린 PDF를 디스크에 남기고, 서버를 다시 켠 것처럼 메모리를 비워도 다시 그리지 않는다. 내용이 바뀌면 새로 그린다."""
    import numpy as np

    from server import config, corpus
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    corpus.save_chunks("v1", "11주차(1)", "speech", [{"start": 0, "end": 10, "text": "x"}], np.array([[1.0, 0.0]], dtype=np.float32))
    s = {"headline": "리스", "points": [{"t": 0, "lv": 0, "text": "리스의 정의"}, {"t": 5, "lv": 1, "text": "사용 통제권을 이전하는 계약"}], "terms": []}
    summary_pdf._made.clear()
    first, name = summary_pdf.for_video("v1", s, [])
    kept = list((tmp_path / "cache" / "summary_pdf").glob("*.pdf"))
    assert first[:4] == b"%PDF" and len(kept) == 1 and name.endswith("단원 정리.pdf")
    summary_pdf._made.clear()                                                          # 서버를 다시 켰다
    monkeypatch.setattr(summary_pdf, "render", lambda *a, **k: (_ for _ in ()).throw(AssertionError("다시 그리면 안 된다")))
    assert summary_pdf.for_video("v1", s, [])[0] == first
    monkeypatch.undo()
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    summary_pdf._made.clear()
    changed = {**s, "headline": "리스 계약"}
    assert summary_pdf.for_video("v1", changed, [])[0][:4] == b"%PDF" and len(list((tmp_path / "cache" / "summary_pdf").glob("*.pdf"))) == 2


def test_opening_a_summary_draws_its_pdf_once_in_the_background(monkeypatch):
    """단원 정리를 열면 PDF를 뒤에서 그려 둔다: 같은 강의를 그리는 중이면 또 시작하지 않고, 미리 계산을 끈 곳에서는 하지 않는다."""
    import threading
    drawn, gate = [], threading.Event()
    monkeypatch.setattr(summary_pdf, "for_video", lambda v, s, c: (gate.wait(5), drawn.append(v)))
    assert summary_pdf.ensure_later("v1", {}, []) is False          # 시험은 SNOWMATE_NO_WARM=1
    monkeypatch.delenv("SNOWMATE_NO_WARM")
    assert summary_pdf.ensure_later("v1", {}, []) is True and summary_pdf.ensure_later("v1", {}, []) is False
    gate.set()
    for _ in range(50):
        if drawn:
            break
        threading.Event().wait(0.05)
    assert drawn == ["v1"]
