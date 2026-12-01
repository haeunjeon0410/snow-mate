"""단원 정리 PDF (피드백 7차): 학생이 「내 학습 기록」이나 단원 정리 창에서 받는다. 보충 자료처럼 A4로, 화면의 「핵심」과 같은 꼴이다 (11/28: 필기 전체는 글이 너무 많았다).
저장해 둔 요약과 챕터를 쓴다(학생이 본 것과 같다). 글꼴은 보충 자료와 같은 Pretendard."""
import hashlib
import html
import io
import json
import re

import pymupdf

from . import config, corpus, supplement_pdf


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


NOTE = re.compile(r"\s*\([^)]*(출석|복습|참고|보강)[^)]*\)", re.I)                 # 「(출석 X, 복습용)」 같은 괄호 안내
NOTICE = re.compile(r"\s*:\s*[^:]*(나와요|안\s*나오|소리만|오류|공지|주의|확인\s*바)[^:]*$")  # 「: 화면 안나오고 소리만 나와요」 같은 공지성 꼬리


def lecture_title(raw: str, chapter_names: list[str], week_no: int | None = None) -> tuple[str, str]:
    """(주차, 내용 제목). PDF 머리에 쓰는 깔끔한 이름 (11/28 하은 님: 「11주차(1)(출석 X, 복습용): 19장 1절,2절 …」은 안 예쁘다).
    「N주차(k)」로 시작하는 이름은 주차를 떼고, 장·절 번호와 안내 괄호를 뺀 나머지를 내용 제목으로 쓴다.
    내용 제목이 없으면(「7주차(2)(출석 X, 복습용)」처럼 주차만 있는 이름) 그 강의의 챕터 이름 둘로 만든다.
    「260924-3-dynamic_programming(1)」 같은 파일 이름 꼴은 낱말만 읽기 좋게 고치고(「Dynamic Programming (1)」) 주차는 저장된 주차(week_no)를 쓴다:
    이름 속 숫자는 주차가 아니라 장 번호다(제출 전 점검: 3주차 강의가 「2주차」로 나왔다). 그 밖의 이름은 안내 괄호만 뺀다."""
    t = NOTICE.sub("", NOTE.sub("", raw or "")).strip()
    week, rest = "", t
    if m := re.match(r"\s*(\d+)\s*주차\s*(\(\d+\))?", t):
        week, rest = f"{m.group(1)}주차{m.group(2) or ''}", t[m.end():]
        rest = re.sub(r"(제\s*)?\d+\s*[장절]|(앞|뒷)\s*부분", " ", rest)
    elif m := re.match(r"\s*(?:\d{6}-)?\d{1,2}-([A-Za-z][\w\-]*?)(\(\d+\))?\s*$", t):
        words = " ".join(w if w.isupper() else w.capitalize() for w in re.split(r"[_\-]+", m.group(1)) if w)
        return (f"{week_no}주차" if week_no is not None else ""), words + (f" {m.group(2)}" if m.group(2) else "")
    rest = re.sub(r"\s*,(\s*,)+", ",", re.sub(r"\s+", " ", rest)).strip(" :,.·-–—")
    if not rest:
        names = [n for n in dict.fromkeys(chapter_names) if n][:2]
        rest = " · ".join(names) or (t if not week else "")
    return week, rest or t or "강의"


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
p, h1 { margin: 0; padding: 0; }
body { font-size: 9.6pt; line-height: 1.45; color: #46506a; }
p.eyebrow { font-size: 8pt; font-weight: bold; color: #0a4fb0; }
h1 { font-size: 15pt; color: #1a2233; margin-top: 1pt; }
p.sub { font-size: 8.5pt; color: #7a8499; margin-top: 1pt; }
p.gist { font-size: 10.5pt; font-weight: bold; color: #0a4fb0; }
p.title { font-size: 11pt; font-weight: bold; color: #1a2233; }
p.time { font-size: 9pt; font-weight: bold; color: #0b63d9; text-align: right; }
p.num { font-size: 7.5pt; font-weight: bold; color: #ffffff; text-align: center; }
p.ck { font-weight: bold; color: #0a4fb0; }
p.ck span.star { color: #e0a100; }
p.cv { margin-top: 0; }
p.cv b { color: #1a2233; background-color: #fff0b8; }
p.tk { font-weight: bold; color: #1a2233; }
p.tk span.en { font-weight: normal; color: #7a8499; font-size: 8.5pt; }
"""

BLUE, LINE, GIST_BG = (0.043, 0.388, 0.851), (0.86, 0.885, 0.925), (0.93, 0.953, 0.992)
PAGE = pymupdf.paper_rect("a4")
M, PAD = 46, 13                                                                # 쪽 여백, 카드 안쪽 여백


def render(summary: dict, chapters: list[dict], title: str, course_title: str | None = None, week_no: int | None = None) -> bytes:
    """화면의 단원 정리 창과 같은 꼴 (11/28 하은 님: 창·PDF·학습 기록의 모양이 달랐다): 한 줄 요약 띠 → 챕터 카드(번호 원 · 이름 · 시각,
    개념 이름(파랑 굵게, 강조면 ★)과 정의 한 줄 + 강조한 줄, 핵심 용어는 형광펜) → 용어 카드. 예시는 뺀다(core).
    카드 테두리·띠는 직접 그리고 글은 HTML 칸(insert_htmlbox)으로 넣는다: 글 흐름 엔진에 테두리·여백을 맡기면 쪽 넘김을 잘못 재어 뒷부분이 빠졌다.
    카드가 쪽을 넘으면 개념 줄 사이에서 끊고 다음 쪽에 이어 그린다."""
    supplement_pdf._font("Regular", plain=True); supplement_pdf._font("Bold", plain=True)          # 글꼴 파일을 만들어 둔다 (data/cache)
    arch = pymupdf.Archive(str(supplement_pdf._font("Regular", plain=True).parent))
    doc, scratch = pymupdf.open(), pymupdf.open()
    sp = scratch.new_page(width=PAGE.width, height=4000)
    W, bottom = PAGE.width - 2 * M, PAGE.height - M

    def height(htm: str, w: float) -> float:
        spare, _ = sp.insert_htmlbox(pymupdf.Rect(0, 0, w, 4000), htm, css=CSS, archive=arch, scale_low=1)
        return 4000 - spare

    state = {"pg": None, "y": M}

    def new_page():
        state["pg"] = doc.new_page(width=PAGE.width, height=PAGE.height)
        state["y"] = M

    def put(htm: str, x: float, w: float, h: float | None = None) -> float:
        h = height(htm, w) if h is None else h
        state["pg"].insert_htmlbox(pymupdf.Rect(x, state["y"], x + w, state["y"] + h + 2), htm, css=CSS, archive=arch, scale_low=1)
        return h

    new_page()
    week, name = lecture_title(title, [n for n, _ in _groups(summary.get("points") or [], chapters)], week_no)
    course = re.sub(r"\s*\(\d+\)\s*$", "", course_title or "").strip()                 # 분반 번호 「(003)」은 뺀다
    h1 = f"{week} {name}" if week else name                                     # 주차를 제목 앞에 (11/28 하은 님: 「기본 개념」만으로는 어느 강의인지 모른다)
    head = "<p class='eyebrow'>SNOW:MATE 단원 정리</p>" + f"<h1>{html.escape(h1)}</h1>" + (f"<p class='sub'>{html.escape(course)}</p>" if course else "")
    state["y"] += put(head, M, W) + 12
    if summary.get("headline"):                                                # 한 줄 요약 띠
        g = f"<p class='gist'>{html.escape(_plain(summary['headline']).replace('**', ''))}</p>"
        gh = height(g, W - 2 * PAD)
        state["pg"].draw_rect(pymupdf.Rect(M, state["y"], M + W, state["y"] + gh + 2 * 9), color=None, fill=GIST_BG, radius=0.25 if gh < 30 else 0.12)
        state["y"] += 9; put(g, M + PAD, W - 2 * PAD, gh); state["y"] += gh + 9 + 12

    def card(header, rows):
        """header(pg, top) → 머리 높이를 그린다. rows: 줄 HTML 목록. 쪽이 모자라면 줄 사이에서 끊는다."""
        hh = 22
        first_h = height(rows[0], W - 2 * PAD) if rows else 0
        if state["y"] + PAD + hh + first_h + PAD > bottom:                       # 머리와 첫 줄이 들어갈 자리가 없으면 새 쪽에서
            new_page()
        top = state["y"]
        header(state["pg"], top)
        state["y"] = top + PAD + hh
        for i, r in enumerate(rows):
            rh = height(r, W - 2 * PAD)
            if state["y"] + 8 + rh + PAD > bottom:                               # 이 쪽의 카드를 닫고 다음 쪽에서 이어 간다
                state["pg"].draw_rect(pymupdf.Rect(M, top, M + W, state["y"] + 4), color=LINE, width=0.8, radius=0.04)
                new_page(); top = state["y"]; state["y"] += PAD - 6
            else:
                state["pg"].draw_line((M + PAD, state["y"] + 4), (M + W - PAD, state["y"] + 4), color=LINE, width=0.6)
            state["y"] += 9
            put(r, M + PAD, W - 2 * PAD, rh); state["y"] += rh + 3
        state["y"] += PAD - 3
        state["pg"].draw_rect(pymupdf.Rect(M, top, M + W, state["y"]), color=LINE, width=0.8, radius=0.04)
        state["y"] += 10

    starts = {c["title"]: c["t"] for c in chapters or []}
    no = 0
    for name, items in _groups(summary.get("points") or [], chapters):
        groups = core(items)
        if not groups:
            continue
        no += 1
        t = int(starts.get(name) or 0)

        def header(pg, top, n=no, name=name, t=t):
            cy = top + PAD + 9
            pg.draw_circle((M + PAD + 8, cy), 8, color=None, fill=BLUE)
            pg.insert_htmlbox(pymupdf.Rect(M + PAD, cy - 6, M + PAD + 16, cy + 8), f"<p class='num'>{n}</p>", css=CSS, archive=arch, scale_low=1)
            pg.insert_htmlbox(pymupdf.Rect(M + PAD + 24, top + PAD + 1, M + W - PAD - 50, top + PAD + 22), f"<p class='title'>{html.escape(name or '정리')}</p>", css=CSS, archive=arch, scale_low=1)
            if name:
                pg.insert_htmlbox(pymupdf.Rect(M + W - PAD - 60, top + PAD + 2, M + W - PAD, top + PAD + 22), f"<p class='time'>{t // 60}:{t % 60:02d}</p>", css=CSS, archive=arch, scale_low=1)
        rows = []
        for head_p, keep in groups:
            star = (head_p and head_p.get("star")) or any(x.get("star") for x in keep)
            k = html.escape(_plain(head_p["text"]).replace("**", "")) if head_p else ""
            r = (f"<p class='ck'>{k}{' <span class=star>★</span>' if star else ''}</p>" if (k or star) else "") + "".join(f"<p class='cv'>{_rich(x['text'])}</p>" for x in keep)
            rows.append(r)
        card(header, rows)
    if summary.get("terms"):                                                   # 용어도 같은 카드 (번호 없이)
        def theader(pg, top):
            pg.insert_htmlbox(pymupdf.Rect(M + PAD, top + PAD + 1, M + W - PAD, top + PAD + 22), "<p class='title'>용어</p>", css=CSS, archive=arch, scale_low=1)
        rows = [f"<p class='tk'>{html.escape(t['ko'])}{' <span class=en>' + html.escape(t['en']) + '</span>' if t.get('en') else ''}</p><p class='cv'>{html.escape(t.get('def', ''))}</p>" for t in summary["terms"]]
        card(theader, rows)
    scratch.close()
    doc.subset_fonts()                                                         # 쓴 글자만 남긴다 (글꼴 통째로 넣으면 5MB가 넘었다)
    return doc.tobytes(garbage=4, deflate=True)          # 4: 글 칸마다 따로 들어간 같은 글꼴을 하나로 합친다 (3이면 920KB, 4면 110KB)


_made: dict[str, bytes] = {}                                                  # 같은 요약의 PDF는 다시 그리지 않는다 (글꼴 줄이기에 CPU가 든다)
RENDER_VERSION = "1"                                                          # 그리는 모양을 바꾸면 올린다: 디스크에 남긴 PDF를 다시 그린다


def _kept(key: str):
    """디스크에 남긴 PDF의 자리. 한 번 그리는 데 8~10초가 들어(12/01 측정, F158) 서버를 다시 켜도 다시 그리지 않게 남겨 둔다. 내용이 같으면 이름(해시)이 같다."""
    return config.DATA_DIR / "cache" / "summary_pdf" / f"{RENDER_VERSION}-{key}.pdf"


def for_video(video_id: str, summary: dict, chapters: list[dict], db_path=None) -> tuple[bytes, str]:
    """(PDF, 파일 이름)."""
    with corpus.connect(db_path) as con:
        row = con.execute("SELECT title, week FROM videos WHERE id=?", (video_id,)).fetchone()
    title, week_no = (row[0] if row and row[0] else "강의").strip(), (row[1] if row else None)
    meta = corpus.get_meta(video_id, db_path)
    key = hashlib.sha1(json.dumps([summary, chapters, title, meta.get("course_title"), week_no], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    if key not in _made:
        if len(_made) > 64:
            _made.clear()
        kept = _kept(key) if db_path is None else None                     # 시험(db_path를 준 곳)은 디스크를 쓰지 않는다
        pdf = None
        if kept is not None and kept.is_file():
            data = kept.read_bytes()
            pdf = data if data[:4] == b"%PDF" else None
        if pdf is None:
            pdf = render(summary, chapters, title, meta.get("course_title"), week_no)
            if kept is not None:
                try:
                    kept.parent.mkdir(parents=True, exist_ok=True)
                    tmp = kept.with_suffix(".tmp")
                    tmp.write_bytes(pdf)
                    tmp.replace(kept)
                except OSError:
                    pass                                                     # 남기지 못해도 이번 것은 내어 준다
        _made[key] = pdf
    week, name = lecture_title(title, [n for n, _ in _groups(summary.get("points") or [], chapters)], week_no)
    return _made[key], f"{(week + ' ') if week else ''}{name} 단원 정리.pdf"


_drawing: set[str] = set()
_draw_one = __import__("threading").Lock()


def ensure_later(video_id: str, summary: dict, chapters: list[dict]) -> bool:
    """학생이 단원 정리를 연 때에 부른다: 이 요약의 PDF가 아직 없으면 뒤에서 한 번 그려 디스크에 남긴다(강의마다 한 번).
    「PDF 받기」를 처음 누른 학생이 8~10초를 기다리던 것. 이미 있거나 그리는 중이면 아무것도 하지 않는다. 그리기를 시작했으면 True."""
    import os
    import threading
    if os.environ.get("SNOWMATE_NO_WARM") or video_id in _drawing:
        return False
    _drawing.add(video_id)

    def run():
        try:
            with _draw_one:                                             # 한 번에 하나만 그린다 (내 학습 기록이 여러 강의의 단원 정리를 한꺼번에 불러도 서버가 그리기에 묶이지 않게)
                for_video(video_id, summary, chapters)
        except Exception:
            pass
        finally:
            _drawing.discard(video_id)
    threading.Thread(target=run, daemon=True, name="summary-pdf").start()
    return True
