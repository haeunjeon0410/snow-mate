"""단원 정리 PDF (피드백 7차): 학생이 「내 학습 기록」이나 단원 정리 창에서 받는다. 보충 자료처럼 A4 한 벌로, 화면과 같은 필기노트 꼴이다.
저장해 둔 요약과 챕터를 쓴다(학생이 본 것과 같다). 글꼴은 보충 자료와 같은 Pretendard."""
import hashlib
import html
import io
import json
import re

import pymupdf

from . import corpus, supplement_pdf


def _groups(points: list[dict], chapters: list[dict]) -> list[tuple[str, list[dict]]]:
    """화면의 groupPoints와 같다: 줄을 그 시각 이전에 시작한 마지막 챕터에 묶는다 (교재로만 만든 요약은 챕터 없이 한 묶음)."""
    starts = sorted(chapters or [], key=lambda c: c["t"])
    out: list[tuple[int, str, list[dict]]] = []
    for p in points:
        k = -1
        for i, c in enumerate(starts):
            if p.get("t") is not None and c["t"] <= p["t"] + 1:
                k = i
        if not out or out[-1][0] != k:
            out.append((k, starts[k]["title"] if k >= 0 else "", []))
        out[-1][2].append(p)
    return [(title, items) for _, title, items in out]


_ZWSP = "\u200b"
_MATH = re.compile(r"(?<=[0-9A-Za-z.,)])([=+\-×÷<>:])(?=[0-9A-Za-z(₩\\])")          # 글자·숫자 사이의 수식 기호


def _plain(text) -> str:
    """화면(tools.js)과 같게: 원화 기호가 역슬래시로 온 금액(「\\10,000」)은 ₩.
    글자·숫자에 붙은 수식 기호(=, +, -, ×, ÷, <, >, :) 양옆에는 보이지 않는 띄움(ZWSP)을 넣는다: Pretendard가 숫자 사이에서 기호를 다른 글리프로 바꾸면
    PDF의 글자 정보가 빠져 복사하면 「㘯」처럼 엉뚱한 한자가 나왔다 (11/27, 보이는 모양은 같다)."""
    text = re.sub(r"\\(?=\d)", "₩", str(text))
    return _MATH.sub(lambda m: _ZWSP + m.group(1) + _ZWSP, text)


def _rich(text: str) -> str:
    """**용어**는 굵게, 나머지는 글자 그대로."""
    parts = html.escape(_plain(text)).split("**")
    return "".join(f"<b>{s}</b>" if i % 2 else s for i, s in enumerate(parts))


CSS = """
@font-face { font-family: pre; src: url(Pretendard-Regular.otf); }
@font-face { font-family: pre; font-weight: bold; src: url(Pretendard-Bold.otf); }
* { font-family: pre; }
body { font-size: 10.5pt; line-height: 1.55; color: #1a2233; }
h1 { font-size: 15pt; margin: 0 0 2pt 0; }
p.sub { font-size: 9pt; color: #7a8499; margin: 0 0 8pt 0; }
p.gist { font-size: 11pt; font-weight: bold; color: #0a4fb0; margin: 0 0 10pt 0; }
h2 { font-size: 12pt; margin: 12pt 0 3pt 0; padding-top: 6pt; border-top: 0.5pt solid #d5dbe6; color: #1a2233; }
p.nh { font-weight: bold; margin: 7pt 0 1pt 0; }
p.ns { margin: 0 0 0 14pt; color: #46506a; }
p.ex { margin: 0 0 0 14pt; color: #7a8499; }
.star { color: #c88a00; }
h3 { font-size: 11pt; margin: 12pt 0 3pt 0; padding-top: 6pt; border-top: 0.5pt solid #d5dbe6; }
p.term { margin: 0 0 2pt 0; }
"""


def render(summary: dict, chapters: list[dict], title: str, course_title: str | None = None) -> bytes:
    rows = [f"<h1>{html.escape(title)}</h1>", f"<p class='sub'>{html.escape(course_title or '')} · 단원 정리</p>"]
    if summary.get("headline"):
        rows.append(f"<p class='gist'>{html.escape(_plain(summary['headline']).replace('**', ''))}</p>")
    for name, items in _groups(summary.get("points") or [], chapters):
        if name:
            rows.append(f"<h2>{html.escape(name)}</h2>")
        for p in items:
            star = "<span class='star'>★ </span>" if p.get("star") else ""
            if p.get("lv") == 0:
                rows.append(f"<p class='nh'>{star}{html.escape(_plain(p['text']).replace('**', ''))}</p>")
            elif p.get("ex"):
                rows.append(f"<p class='ex'>{star}예) {_rich(p['text'])}</p>")
            else:
                rows.append(f"<p class='ns'>{star}– {_rich(p['text'])}</p>")
    if summary.get("terms"):
        rows.append("<h3>용어</h3>")
        for t in summary["terms"]:
            en = f" ({html.escape(t['en'])})" if t.get("en") else ""
            rows.append(f"<p class='term'><b>{html.escape(t['ko'])}</b>{en} — {html.escape(t.get('def', ''))}</p>")
    supplement_pdf._font("Regular"); supplement_pdf._font("Bold")          # 글꼴 파일을 만들어 둔다 (data/cache)
    story = pymupdf.Story("".join(rows), user_css=CSS, archive=pymupdf.Archive(str(supplement_pdf._font("Regular").parent)))
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    page = pymupdf.paper_rect("a4")
    area = page + (54, 54, -54, -54)
    more = 1
    while more:
        dev = writer.begin_page(page)
        more, _ = story.place(area)
        story.draw(dev)
        writer.end_page()
    writer.close()
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    doc.subset_fonts()                                                         # 쓴 글자만 남긴다 (글꼴 통째로 넣으면 5MB가 넘었다)
    return doc.tobytes(garbage=3, deflate=True)


_made: dict[str, bytes] = {}                                                  # 같은 요약의 PDF는 다시 그리지 않는다 (글꼴 줄이기에 CPU가 든다)


def for_video(video_id: str, summary: dict, chapters: list[dict], db_path=None) -> tuple[bytes, str]:
    """(PDF, 파일 이름)."""
    with corpus.connect(db_path) as con:
        row = con.execute("SELECT title FROM videos WHERE id=?", (video_id,)).fetchone()
    title = (row[0] if row and row[0] else "강의").strip()
    meta = corpus.get_meta(video_id, db_path)
    key = hashlib.sha1(json.dumps([summary, chapters, title, meta.get("course_title")], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    if key not in _made:
        if len(_made) > 64:
            _made.clear()
        _made[key] = render(summary, chapters, title, meta.get("course_title"))
    return _made[key], f"{title} 단원 정리.pdf"
