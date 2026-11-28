"""단원 정리 PDF (피드백 7차): 학생이 「내 학습 기록」이나 단원 정리 창에서 받는다. 보충 자료처럼 A4로, 화면의 「핵심」과 같은 꼴이다 (11/28: 필기 전체는 글이 너무 많았다).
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


def _plain(text) -> str:
    """화면(tools.js)과 같게: 원화 기호가 역슬래시로 온 금액(「\\10,000」)은 ₩. 줄바꿈 없는 공백은 보통 띄어쓰기로 (글꼴의 plain 판에는 없다).
    숫자 사이의 수식 기호가 엉뚱한 글자로 복사되던 것은 문맥 대체를 끈 글꼴로 고쳤다 (supplement_pdf._font(plain=True))."""
    return re.sub(r"\\(?=\d)", "₩", str(text)).replace("\xa0", " ")


def core(items: list[dict]) -> list[tuple[dict | None, list[dict]]]:
    """한 챕터의 줄을 개념(lv 0)마다 묶고 핵심만 남긴다: 정의 한 줄(**용어**가 든 줄, 없으면 첫 설명)과 교수님이 강조한 줄 하나. 예시는 뺀다.
    화면의 「핵심」(tools.js coreOf)과 같은 규칙이다."""
    groups: list[tuple[dict | None, list[dict]]] = []
    for p in items:
        if p.get("lv") == 0:
            groups.append((p, []))
        else:
            if not groups:
                groups.append((None, []))
            groups[-1][1].append(p)
    out = []
    for head, lines in groups:
        body = [p for p in lines if not p.get("ex")]
        first = next((p for p in body if "**" in str(p.get("text", ""))), body[0] if body else (lines[0] if lines else None))          # 설명 없이 예시뿐이면 그 예시라도
        extra = next((p for p in body if p.get("star") and p is not first), None)
        keep = [p for p in (first, extra) if p]
        if head or keep:
            out.append((head, keep))
    return out


def _rich(text: str) -> str:
    """**용어**는 굵게, 나머지는 글자 그대로."""
    parts = html.escape(_plain(text)).split("**")
    return "".join(f"<b>{s}</b>" if i % 2 else s for i, s in enumerate(parts))


CSS = """
@font-face { font-family: pre; src: url(Pretendard-Regular-plain.otf); }
@font-face { font-family: pre; font-weight: bold; src: url(Pretendard-Bold-plain.otf); }
* { font-family: pre; }
body { font-size: 10pt; line-height: 1.5; color: #1a2233; }
p.eyebrow { font-size: 8.5pt; font-weight: bold; color: #0a4fb0; margin: 0; }
h1 { font-size: 16pt; margin: 1pt 0 1pt 0; }
p.sub { font-size: 8.5pt; color: #7a8499; margin: 0 0 10pt 0; }
p.gist { font-size: 11pt; font-weight: bold; color: #0a4fb0; margin: 0 0 4pt 0; padding: 7pt 10pt; background-color: #eef4fd; }
h2 { font-size: 11pt; margin: 14pt 0 4pt 0; color: #0a4fb0; }
h2 span.t { font-size: 8.5pt; font-weight: normal; color: #7a8499; }
p.c { margin: 6pt 0 0 0; }          /* 줄 사이는 여백으로만: 안쪽 여백·선을 주면 MuPDF가 쪽 넘김을 잘못 재어 뒷부분이 잘렸다 (강의 4개로 확인) */
p.c b.k { color: #1a2233; }
p.c span.v { color: #46506a; }
p.c2 { margin: 1pt 0 0 0; color: #46506a; }
.star { color: #c88a00; }
h3 { font-size: 11pt; margin: 16pt 0 4pt 0; color: #0a4fb0; }
p.term { margin: 5pt 0 0 0; color: #46506a; }
p.term b { color: #1a2233; }
span.en { color: #7a8499; font-size: 8.5pt; }
"""


def render(summary: dict, chapters: list[dict], title: str, course_title: str | None = None) -> bytes:
    """핵심만 담은 한두 장: 한 줄 요약, 챕터마다 「개념 | 한 줄」 표(강조는 ★), 맨 뒤에 용어 표. 예시와 나머지 필기는 화면의 「필기 전체」에서 본다."""
    rows = ["<p class='eyebrow'>SNOW:MATE 단원 정리</p>", f"<h1>{html.escape(title)}</h1>"]
    if course_title:
        rows.append(f"<p class='sub'>{html.escape(course_title)}</p>")
    if summary.get("headline"):
        rows.append(f"<p class='gist'>{html.escape(_plain(summary['headline']).replace('**', ''))}</p>")
    starts = {c["title"]: c["t"] for c in chapters or []}
    for name, items in _groups(summary.get("points") or [], chapters):
        groups = core(items)
        if not groups:
            continue
        if name:
            t = int(starts.get(name) or 0)
            rows.append(f"<h2>{html.escape(name)} <span class='t'>{t // 60}:{t % 60:02d}</span></h2>")
        for head, keep in groups:                                          # 개념 이름(굵게) · 정의 한 줄, 강조 줄이 있으면 그 아래 한 줄
            star = "<span class='star'>★ </span>" if (head and head.get("star")) or any(p.get("star") for p in keep) else ""
            k = html.escape(_plain(head["text"]).replace("**", "")) if head else ""
            first = f"<span class='v'>{_rich(keep[0]['text'])}</span>" if keep else ""
            rows.append(f"<p class='c'>{star}<b class='k'>{k}</b>{'&#160;&#160;·&#160;&#160;' if k and first else ''}{first}</p>")
            for p in keep[1:]:
                rows.append(f"<p class='c2'>{_rich(p['text'])}</p>")
    if summary.get("terms"):
        rows.append("<h3>용어</h3>")
        for t in summary["terms"]:
            en = f" <span class='en'>{html.escape(t['en'])}</span>" if t.get("en") else ""
            rows.append(f"<p class='term'><b>{html.escape(t['ko'])}</b>{en}&#160;&#160;·&#160;&#160;{html.escape(t.get('def', ''))}</p>")
    supplement_pdf._font("Regular", plain=True); supplement_pdf._font("Bold", plain=True)          # 글꼴 파일을 만들어 둔다 (data/cache)
    story = pymupdf.Story("".join(rows), user_css=CSS, archive=pymupdf.Archive(str(supplement_pdf._font("Regular", plain=True).parent)))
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
