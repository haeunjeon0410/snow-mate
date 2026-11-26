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
