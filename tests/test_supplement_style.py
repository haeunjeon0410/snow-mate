"""보충 자료가 원본 강의자료의 스타일을 따르는지 (ADR-0044): 가짜 강의자료 PDF로 역할(제목·글머리 두 단계·쪽 번호·강조색)을 읽고, 같은 자리·크기·색으로 쓰는지."""
import json


import pymupdf

from conftest import fake_embed
from server import corpus, ingest, supplement, supplement_style

W, H = 720, 405
TITLE_C, BODY_C, EMPH_C = (0.1, 0.25, 0.6), (0.1, 0.1, 0.1), (0.8, 0.1, 0.1)


def _deck(path, pages=4, table_page=3):
    doc = pymupdf.open()
    for n in range(1, pages + 1):
        pg = doc.new_page(width=W, height=H)
        pg.draw_rect(pymupdf.Rect(0, 0, W, 8), color=TITLE_C, fill=TITLE_C)              # 모든 쪽의 틀(위 띠)
        pg.insert_text((40, 25), "1. 개요", fontname="korea", fontsize=10, color=(0.5, 0.5, 0.5))
        pg.insert_text((40, 60), f"재귀 함수의 구조 {n}", fontname="korea", fontsize=24, color=TITLE_C)
        y = 110
        for i in range(2):
            pg.insert_text((40, y), "■", fontname="korea", fontsize=16, color=TITLE_C)
            pg.insert_text((62, y), f"첫째 단계 설명 문장입니다 {i}", fontname="korea", fontsize=16, color=BODY_C)
            pg.insert_text((70, y + 26), "-", fontname="korea", fontsize=14, color=BODY_C)
            pg.insert_text((86, y + 26), "둘째 단계 자세한 설명입니다", fontname="korea", fontsize=14, color=BODY_C)
            y += 60
        pg.insert_text((62, y), "중요한 낱말은 빨간색으로", fontname="korea", fontsize=16, color=EMPH_C)
        if n == table_page:
            for r in range(3):
                for c in range(3):
                    pg.draw_rect(pymupdf.Rect(300 + c * 100, 120 + r * 40, 400 + c * 100, 160 + r * 40), color=BODY_C)
        pg.insert_text((690, 395), str(n), fontname="korea", fontsize=10, color=(0.5, 0.5, 0.5))
    doc.save(str(path))
    doc.close()


def _spans(pdf: bytes):
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    out = [(pn, s) for pn, pg in enumerate(doc) for b in pg.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()]
    return doc, out


def _flat(sp) -> str:
    return "".join(s["text"] for _, s in sp).replace(" ", "").replace(" ", "")


def _hex(c):
    return (round(c[0] * 255) << 16) | (round(c[1] * 255) << 8) | round(c[2] * 255)


def test_profile_reads_roles_from_the_original(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    doc = pymupdf.open(str(src))
    p = supplement_style.profile(doc)
    assert p["title"]["style"][1] == 24 and abs(p["title"]["x"] - 40) <= 2 and p["title"]["style"][2] == _hex(TITLE_C)
    assert [round(lv["gx"]) for lv in p["levels"]] == [40, 70] and [lv["text"][1] for lv in p["levels"]] == [16, 14]      # 글머리 두 단계: 기호 자리·글 크기
    assert p["page_no"] and p["label"] and p["emph"] == _hex(EMPH_C)
    assert supplement_style.clip_of(doc, 3) is not None and supplement_style.clip_of(doc, 1) is None                    # 표가 있는 쪽만


def test_render_writes_in_the_original_places_sizes_and_colors(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    pts = [{"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "keys": ["종료 조건"]}, {"text": "스택이 쌓인다.", "keys": []}]
    pdf = supplement_style.render(src, "종료 조건 정리", "재귀의 끝", pts, figure_page=3)
    doc, sp = _spans(pdf)
    text = _flat(sp)
    assert "종료조건정리" in text and "재귀의끝" in text and "강의안3쪽" in text
    title = [s for _, s in sp if round(s["size"]) == 24]
    assert title and abs(title[0]["bbox"][0] - 40) <= 3 and title[0]["color"] == _hex(TITLE_C)                        # 제목: 원본 제목 자리·크기·색
    assert any(round(s["size"]) == 16 and "재" in s["text"] for _, s in sp)                                             # 소제목: 1단계 글 크기
    assert any(round(s["size"]) == 14 and s["color"] == _hex(EMPH_C) for _, s in sp)                                   # 강조 용어: 원본 강조색
    assert any(round(s["size"]) == 14 and s["color"] == _hex(BODY_C) for _, s in sp)                                    # 나머지: 2단계 글
    assert len(doc[0].get_drawings()) > 9                                                                               # 근거 쪽의 표를 선 그대로 넣는다
    assert not any(abs(s["bbox"][0] - 690) < 5 and s["text"].strip().isdigit() for _, s in sp)                          # 원본 쪽 번호는 지운다(「보충」으로)


def test_long_supplement_continues_on_the_same_frame(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    pts = [{"text": "아주 긴 설명 문장이 이어진다 " * 14} for _ in range(6)]
    doc, _ = _spans(supplement_style.render(src, "긴 자료", "", pts))
    assert len(doc) >= 2 and all(pg.rect.width == W for pg in doc)


def test_service_uses_kept_original_and_falls_back_without_it(tmp_path, monkeypatch):
    from server import supplement_pdf
    src_dir = ingest.SOURCE_DIR
    src_dir.mkdir(parents=True, exist_ok=True)
    _deck(src_dir / "v1.pdf")
    used = []
    monkeypatch.setattr(supplement_pdf, "render", lambda *a, **k: used.append(a) or b"%PDF-fallback")
    pdf = supplement.render("v1", "제목", [{"text": "내용입니다", "sources": []}], heading="소제목")
    assert pdf[:4] == b"%PDF" and not used
    (src_dir / "v2.pdf").write_bytes(b"not a pdf")                                     # 깨진 원본이면 기본 틀로
    assert supplement.render("v2", "제목", [{"text": "내용"}]) == b"%PDF-fallback"
    assert supplement.render("v3", "제목", [{"text": "내용"}]) == b"%PDF-fallback"     # 원본이 없으면 기본 틀로


def test_a_video_without_its_own_original_borrows_the_course_deck_with_the_same_pages(tmp_path, monkeypatch):
    """영상 강의는 강좌의 PDF 강의안을 쪽 글로만 받아 원본이 없는 일이 많다: 쪽 글이 절반 넘게 같은 강좌 자료의 원본으로 그린다 (기본 틀로 그려지던 것, 11/28)."""
    from server import config
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "s.db")
    monkeypatch.setattr(supplement, "_same_deck", {})
    pages = [{"page": n, "text": f"자본 {n}쪽 글"} for n in range(1, 5)]
    for vid in ("vid1", "pdf-c-1", "pdf-c-2"):
        rows = pages if vid != "pdf-c-2" else [{"page": n, "text": f"다른 자료 {n}"} for n in range(1, 5)]
        corpus.save_chunks(vid, vid, "slide", rows, fake_embed([r["text"] for r in rows]))
        corpus.set_meta(vid, course="c1")
    corpus.save_chunks("vid2", "vid2", "slide", pages, fake_embed([r["text"] for r in pages]))
    corpus.set_meta("vid2", course="c2")                                                 # 다른 강좌의 자료는 빌리지 않는다
    ingest.SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    _deck(ingest.SOURCE_DIR / "pdf-c-1.pdf"); _deck(ingest.SOURCE_DIR / "pdf-c-2.pdf")
    assert supplement.source_pdf("vid1") == ingest.SOURCE_DIR / "pdf-c-1.pdf"
    assert supplement.source_pdf("vid2") is None
    assert supplement.source_pdf("course-c1") is None                                    # 강좌 홈 자리는 영상이 아니다


def test_preview_images_are_wide_enough_to_stay_sharp_on_scaled_screens(tmp_path):
    """미리 보기 그림은 교수자 화면 시트에서 약 904px 폭으로 보인다. 화면 배율 150%(약 1356px)에서도 늘려 보이지 않게 그보다 넓어야 한다
    (800px일 때 글자가 번졌다, 11/27 측정)."""
    src_dir = ingest.SOURCE_DIR
    src_dir.mkdir(parents=True, exist_ok=True)
    _deck(src_dir / "v1.pdf")
    got = supplement.preview("v1", "제목", [{"text": "내용입니다", "sources": []}], heading="소제목")
    width = pymupdf.Pixmap(got["images"][0]).width
    assert supplement.PREVIEW_WIDTH >= 1400 and abs(width - supplement.PREVIEW_WIDTH) <= 1


def test_items_read_old_list_bodies(tmp_path):
    p = tmp_path / "t.db"
    corpus.save_chunks("v1", "t", "speech", [{"start": 0.0, "end": 1.0, "text": "가"}], fake_embed(["가"]), p)
    with corpus.connect(p) as con:
        con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES (?,?,?,?,?)",
                    ("v1", "l", "t", json.dumps([{"text": "a", "sources": []}]), "2026-11-25"))
    got = supplement.items("v1", p)[0]
    assert got["points"] == [{"text": "a", "sources": []}] and got["heading"] == "" and got["figure_page"] is None


def _beamer(path, pages=5):
    """LaTeX Beamer 모양: 가운데 제목, 아래 띠의 과목 이름과 「n/m」 쪽 번호, 글머리 없이 「-」 줄, 문장 안의 쉼표."""
    doc = pymupdf.open()
    titles = ["Hanoi Tower", "Recursion", "Merge sort and its analysis", "Base case", "Fibonacci"]
    for n in range(1, pages + 1):
        pg = doc.new_page(width=800, height=600)
        t = titles[n - 1]
        tw = pymupdf.get_text_length(t, fontname="helv", fontsize=34)
        pg.insert_text((400 - tw / 2, 45), t, fontname="helv", fontsize=34, color=(0, 0.19, 0.53))
        pg.insert_text((64, 120), f"Rules of part {n}:", fontname="helv", fontsize=24)
        for i in range(3):
            pg.insert_text((80, 160 + i * 32), "-", fontname="helv", fontsize=24)
            pg.insert_text((93, 160 + i * 32), f"we move plate {n}, then {i} more", fontname="helv", fontsize=24)
        pg.insert_text((64, 300), f"for n > {n}, find a valid sequence", fontname="helv", fontsize=24)
        pg.insert_text((327, 590), "Division of Software", fontname="helv", fontsize=18, color=(0, 0.19, 0.53))
        pg.insert_text((749, 590), f"{n}/{pages}", fontname="helv", fontsize=14)
    doc.save(str(path))
    doc.close()


def test_beamer_style_centered_title_footer_and_dash_lines(tmp_path):
    src = tmp_path / "beamer.pdf"
    _beamer(src)
    p = supplement_style.profile(pymupdf.open(str(src)))
    assert p["title"]["center"] == 400 and p["page_no"] and [lv["glyph"] for lv in p["levels"]] == ["-"]          # 쉼표는 글머리가 아니다
    doc, sp = _spans(supplement_style.render(src, "Stop rule", "When it ends", [{"text": "a short point"}]))
    title = next(s for _, s in sp if round(s["size"]) == 34)
    assert abs((title["bbox"][0] + title["bbox"][2]) / 2 - 400) < 6                                                  # 가운데 맞춤
    text = _flat(sp)
    assert "DivisionofSoftware" in text and "Supp." in text and "/5" not in text and "Rules" not in text                # 아래 띠 글은 남기고 본문은 지우고, 쪽 번호 자리는 영어 자료라 「Supp.」


def test_new_table_and_chart_use_the_deck_look(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    table = {"header": ["구분", "재귀", "반복"], "rows": [["끝내는 조건", "종료 조건", "반복 조건"], ["메모리", "스택", "변수"]]}
    chart = {"type": "bar", "title": "호출 수", "unit": "회", "labels": ["1", "2", "3"], "series": [{"name": "호출", "values": [1, 3, 7]}]}
    doc, sp = _spans(supplement_style.render(src, "비교", "", [{"text": "짧은 항목"}], table=table, chart=chart))
    text = _flat(sp)
    assert "종료조건" in text and "반복조건" in text and "호출수(회)" in text and all(x in text for x in ("1", "3", "7"))
    rects = [d for pg in doc for d in pg.get_drawings() if d.get("fill")]
    assert any(abs(d["rect"].height) > 20 for d in rects)                                      # 막대가 그려진다
    assert any(_hex(d["color"]) == _hex(BODY_C) for pg in doc for d in pg.get_drawings() if d.get("color") and not d.get("fill"))   # 표 선은 원본 표의 선 색


def test_no_widow_line_and_no_split_word_in_table_cells(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    wr = supplement_style._Writer()
    text = "가나다라 마바사아 자차카타 파하가나 다라마바 사아자차 카타파하 가나다라 마바"
    cw = [10.0] * len(text)
    lines, _ = wr._lines(text, cw, 400)
    assert wr._widow(text, lines)                                                     # 그냥 나누면 마지막 줄에 「마바」만 남는다
    table = {"header": ["구분", "리스이용자 현금흐름", "리스제공자 현금흐름"], "rows": [["소유권이전/매수선택권", "고정리스료 + 행사가액", "고정리스료 + 행사가액"]]}
    supplement_style.render(src, "제목", "", [{"text": text}], table=table)
    assert supplement_style.LAST_ISSUES == []                                         # 렌더에서는 외톨이 줄도, 쪼개진 낱말도 없다


def test_render_reports_where_each_item_sits_for_click_to_edit(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    table = {"header": ["구분", "내용"], "rows": [["가", "나"], ["다", "라"]]}
    chart = {"type": "bar", "title": "수", "unit": "", "labels": ["1", "2"], "series": [{"name": "n", "values": [1, 3]}]}
    pdf, where = supplement_style.render(src, "제목", "소제목", [{"text": "첫 항목"}, {"text": "둘째 항목"}], table=table, chart=chart, boxes=True)
    kinds = [(w["kind"], w["i"]) for w in where]
    assert ("title", 0) in kinds and ("heading", 0) in kinds and ("point", 0) in kinds and ("point", 1) in kinds and ("table", 0) in kinds and ("chart", 0) in kinds
    assert all(0 <= v <= 1 for w in where for v in w["rect"]) and all(w["rect"][0] < w["rect"][2] and w["rect"][1] < w["rect"][3] for w in where)
    p0, p1 = (next(w for w in where if w["kind"] == "point" and w["i"] == k) for k in (0, 1))
    assert (p0["page"], p0["rect"][1]) < (p1["page"], p1["rect"][1]) and pdf[:4] == b"%PDF"           # 첫 항목이 둘째 항목보다 위


def test_moved_items_and_text_boxes_are_drawn_where_the_professor_put_them(tmp_path):
    src = tmp_path / "deck.pdf"
    _deck(src)
    layout = {"point:0": {"page": 0, "rect": [0.5, 0.7, 0.9, 0.8]}, "table": {"page": 1, "rect": [0.1, 0.3, 0.9, 0.6]}}
    table = {"header": ["구분", "내용"], "rows": [["가", "나"], ["다", "라"]]}
    pdf, where = supplement_style.render(src, "제목", "", [{"text": "옮긴 항목"}, {"text": "그대로 항목"}], table=table, boxes=True,
                                         layout=layout, textboxes=[{"text": "교수님 글상자", "page": 0, "rect": [0.1, 0.85, 0.5, 0.9]}])
    got = {(w["kind"], w["i"]): w for w in where}
    assert got[("point", 0)]["page"] == 0 and abs(got[("point", 0)]["rect"][0] - 0.5) < 0.02 and abs(got[("point", 0)]["rect"][1] - 0.7) < 0.02
    assert got[("table", 0)]["page"] == 1 and got[("point", 1)]["rect"][1] < 0.5                 # 옮긴 표는 둘째 쪽에, 남은 항목은 자동 배치로 위쪽에
    assert ("box", 0) in got
    doc, sp = _spans(pdf)
    text = _flat(sp)
    assert len(doc) == 2 and "옮긴항목" in text and "교수님글상자" in text


def test_a_header_label_repeated_on_every_page_is_replaced_not_overprinted(tmp_path):
    """여러 쪽에 같은 머리글(「1. 개요」)이 있으면 틀로 남겨 두어 그 자리에 쓰는 「보충 자료」와 겹쳐 찍혔다 (11/26 검토)."""
    src = tmp_path / "deck.pdf"
    _deck(src)
    pdf = supplement_style.render(src, "종료 조건 정리", "재귀의 끝", [{"text": "종료 조건이 없으면 호출이 끝없이 이어진다.", "keys": []}])
    doc, sp = _spans(pdf)
    assert not any("개요" in s["text"] for _, s in sp)


def _overlaps(where):
    return [(a["kind"], a["i"], c["kind"], c["i"]) for k, a in enumerate(where) for c in where[k + 1:]
            if a["page"] == c["page"] and "title" not in (a["kind"], c["kind"])
            and a["rect"][1] < c["rect"][3] - 0.005 and c["rect"][1] < a["rect"][3] - 0.005 and a["rect"][0] < c["rect"][2] and c["rect"][0] < a["rect"][2]]


def test_auto_placed_items_flow_around_moved_items_and_text_boxes(tmp_path):
    """옮긴 항목·글상자 자리를 자동 배치 글이 피한다: 위에서부터 흘러 그 위에 겹쳐 그려지던 것 (11/27 하은 님)."""
    src = tmp_path / "deck.pdf"
    _deck(src)
    pts = [{"text": f"자동으로 놓이는 꽤 긴 항목 문장 {i} " * 3} for i in range(4)]
    for layout, boxes in [({"point:0": {"page": 0, "rect": [0.08, 0.35, 0.9, 0.5]}}, []),
                          ({}, [{"text": "교수님 글상자 " * 4, "page": 0, "rect": [0.1, 0.3, 0.7, 0.4]}])]:
        _, where = supplement_style.render(src, "제목", "", pts, boxes=True, layout=layout, textboxes=boxes)
        assert _overlaps(where) == [], where


def test_a_professor_name_in_the_footer_frame_is_not_copied(tmp_path):
    """틀(모든 쪽 바닥)에 찍힌 교수님 이름은 보충 자료에 옮기지 않는다. 학과 이름처럼 이름 꼴이 아닌 글은 남긴다 (11/27)."""
    src = tmp_path / "deck.pdf"
    _deck(src)
    doc = pymupdf.open(str(src))
    for pg in doc:
        pg.insert_text((40, 395), "Gildong Hong", fontname="helv", fontsize=9)
        pg.insert_text((300, 395), "Division of Software", fontname="helv", fontsize=9)
    doc.save(str(tmp_path / "named.pdf"))
    pdf = supplement_style.render(tmp_path / "named.pdf", "제목", "", [{"text": "항목"}])
    text = "".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
    assert "Gildong" not in text and "Division of Software" in text


def test_lecture_times_stay_on_the_instructor_sheet_and_never_reach_the_student_pdf(tmp_path):
    """근거(강의 시점·쪽)는 교수자가 초안을 확인할 때만 본다. 학생이 받는 PDF에는 찍지 않는다 (원본 스타일 판에도, 기본 틀 판에도 시점은 없다. 11/28 하은 님)."""
    from server import supplement_pdf
    src = tmp_path / "deck.pdf"
    _deck(src)
    points = [{"text": "리스이용자는 사용권자산을 인식한다", "sources": ["43:40", "1:02:15", "13쪽"], "keys": []}]
    styled = supplement_style.render(src, "리스 정리", "사용권자산", points)
    plain = supplement_pdf.render("no-such-video", "리스 정리", points)
    for pdf in (styled, plain):
        text = "".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
        assert "43:40" not in text and "1:02:15" not in text and "사용권자산" in text


def test_a_course_style_file_overrides_the_per_deck_analysis(tmp_path, monkeypatch):
    """과목 고정 모양(supplement_styles/<강좌>.json)이 있으면 그 값으로 그린다: 강의안마다 분석이 흔들려 같은 과목의 모양이 달라지던 것 (11/27)."""
    src = tmp_path / "deck.pdf"
    _deck(src)
    monkeypatch.setattr(supplement_style, "STYLE_DIR", tmp_path / "styles")
    pts = [{"text": "줄 간격을 재는 꽤 긴 항목 문장입니다 " * 4}]
    _, a = supplement_style.render(src, "제목", "", pts, boxes=True, course="c9")
    (tmp_path / "styles").mkdir()
    (tmp_path / "styles" / "c9.json").write_text(json.dumps({"line": 1.2}), encoding="utf-8")
    _, b = supplement_style.render(src, "제목", "", pts, boxes=True, course="c9")
    h = lambda w: next(x["rect"][3] - x["rect"][1] for x in w if x["kind"] == "point")          # noqa: E731
    assert h(b) < h(a) * 0.9                                                       # 줄 간격 1.2로 고정하면 같은 글이 덜 높다


def test_a_nearly_empty_last_page_is_avoided_by_shrinking_text_a_little(tmp_path):
    """마지막 쪽에 한두 줄만 남으면 글자를 90%까지 줄여 한 쪽 덜 쓴다. 교수자가 항목을 옮겨도 그 글자 크기는 그대로다
    (옮긴 것이 하나라도 있으면 원래 크기로 돌아가 글이 다시 커지던 것, 11/27 점검)."""
    src = tmp_path / "deck.pdf"
    _deck(src)
    found = None
    for n in range(3, 30):                                                        # 자동 배치로 둘째 쪽에 조금만 넘치는 항목 수를 찾는다
        pts = [{"text": f"쪽을 채우는 항목 문장 {i} 입니다 조금 길게 씁니다"} for i in range(n)]
        data, where = supplement_style._render(src, "제목", "", pts, None, None, None)
        pages, fill = supplement_style._pages_fill(data, where)
        if pages == 2 and fill < 0.3:                                             # 둘째 쪽은 제목 아래(약 0.23)부터 차므로 0.3이면 한 줄쯤
            found = pts
            break
    assert found, "둘째 쪽에 조금만 넘치는 경우를 만들지 못했다"
    pts = found
    def sizes(pdf):
        return {round(sp["size"], 1) for pg in pymupdf.open(stream=pdf, filetype="pdf") for b in pg.get_text("dict")["blocks"] if b.get("type") == 0
                for ln in b["lines"] for sp in ln["spans"] if "항목문장" in sp["text"].replace(" ", "")}          # 낱말 사이 빈칸은 따로 놓인다
    auto = supplement_style.render(src, "제목", "", pts)
    assert pymupdf.open(stream=auto, filetype="pdf").page_count == 1
    assert max(sizes(auto)) < max(sizes(supplement_style._render(src, "제목", "", pts, None, None, None)[0]))
    moved = supplement_style.render(src, "제목", "", pts, layout={"point:0": {"page": 0, "rect": [0.1, 0.3, 0.9, 0.4]}})
    assert sizes(moved) == sizes(auto)


def test_a_table_pushed_to_a_new_page_avoids_a_text_box_there(tmp_path):
    """다음 쪽으로 넘어간 표가 그 쪽 맨 위에 둔 글상자와 겹쳤다 (11/27). 새 쪽에서도 고정 자리를 피한다."""
    src = tmp_path / "deck.pdf"
    _deck(src)
    pts = [{"text": f"첫 쪽을 거의 채우는 항목 문장 {i} 입니다 조금 길게 씁니다"} for i in range(11)]
    table = {"header": ["구분", "내용"], "rows": [["가", "나"], ["다", "라"], ["마", "바"]]}
    _, where = supplement_style.render(src, "제목", "", pts, table=table, boxes=True, textboxes=[{"text": "교수님 글상자", "page": 1, "rect": [0.1, 0.2, 0.7, 0.27]}])
    t = next(w for w in where if w["kind"] == "table")
    assert t["page"] == 1 and _overlaps(where) == [], where
