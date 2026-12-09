"""보충 자료를 교수님 강의자료 원본의 스타일 그대로 만든다 (ADR-0044).
원본 PDF 안의 글 조각마다 글꼴·크기·색·자리가 들어 있다. 이것을 세어 역할을 정한다:
절 이름(제목 위 작은 글), 제목(여러 쪽 위쪽에 되풀이되는 가장 큰 글), 1·2단계 글머리(기호와 그 뒤 글의 모양·들여쓰기), 쪽 번호, 절 번호 칸, 본문, 강조색.
- 바탕: 글이 적고 표가 없는 보통 쪽 하나를 골라 글과 그 쪽에만 있는 그림을 파일 안에서 지운다(로고·띠·밑줄 같은 틀은 남는다).
- 글: 같은 역할의 자리·글꼴·크기·색으로 쓴다. 원본 글꼴이 이 컴퓨터에 있으면 그것을, 없으면 비슷한 글꼴을 쓴다(PDF 안 글꼴은 쓴 글자만 들어 있어 새 문장을 쓸 수 없다).
- 표·그림: 근거가 된 강의자료 쪽의 표·그림을 그 쪽에서 잘라(벡터 그대로) 넣는다. 새로 그리지 않는다.
- 넘치면 같은 틀로 다음 쪽."""
import collections
import hashlib
import json
import re
import statistics
import unicodedata
import logging
import threading
from pathlib import Path

import pymupdf

from . import supplement_pdf
from .supplement_pdf import NAME

_log = logging.getLogger("snowmate.supplement_style")

WIN_FONTS = Path("C:/Windows/Fonts")
FONT_MAP = [("nanumsquareround", "NanumSquareRoundR.ttf", "NanumSquareRoundB.ttf"), ("nanumsquare", "NanumSquareR.ttf", "NanumSquareB.ttf"),
            ("malgungothicbold", "malgunbd.ttf", "malgunbd.ttf"), ("malgun", "malgun.ttf", "malgunbd.ttf"),
            ("nanumbarungothicbold", "NanumBarunGothicBold.ttf", "NanumBarunGothicBold.ttf"), ("nanumbarungothic", "NanumBarunGothic.ttf", "NanumBarunGothicBold.ttf"),
            ("nanumgothicbold", "NanumGothicBold.ttf", "NanumGothicBold.ttf"), ("nanumgothic", "NanumGothic.ttf", "NanumGothicBold.ttf"),
            ("nanummyeongjo", "NanumMyeongjo.ttf", "NanumMyeongjoBold.ttf"), ("batang", "batang.ttc", "batang.ttc"), ("gulim", "gulim.ttc", "gulim.ttc"),
            ("dotum", "gulim.ttc", "gulim.ttc"), ("arialbold", "arialbd.ttf", "arialbd.ttf"), ("arial", "arial.ttf", "arialbd.ttf"),
            ("calibri", "calibri.ttf", "calibrib.ttf"), ("timesnewroman", "times.ttf", "timesbd.ttf"),
            ("segoeuisymbol", "seguisym.ttf", "seguisym.ttf"),
            ("crlt", "calibri.ttf", "calibrib.ttf"), ("carlito", "calibri.ttf", "calibrib.ttf"), ("lato", "calibri.ttf", "calibrib.ttf")]   # Carlito(LaTeX)는 Calibri와 글자 폭이 같은 글꼴                  # Wingdings 글머리를 바꾼 보통 기호(▪ ✓ ▶)를 그린다
GLYPH_FIX = {"\uf0a7": "■", "\uf06e": "■", "\uf0fc": "✓", "\uf0d8": "▶", "\uf09f": "•", "\uf0b7": "•", "\uf071": "❑", "\uf076": "❖", "\uf06c": "●", "\uf075": "◆", "\uf0a8": "◆"}     # Wingdings·Symbol 사설 영역 → 같은 모양의 보통 글자
GLYPH_SCALE = {"■": 0.6}                  # Wingdings 작은 네모는 ■보다 작다
BULLETS = set("-–•·▪■□◦○●◆◇▶►▷➢➤✓")
NOTE_MARKS = set("*※")
PAGE_NO = re.compile(r"^\d{1,3}(\s*/\s*\d{1,3})?$")      # 쪽 번호: 「3」 또는 「4/29」


def _is_mark(c: str) -> bool:
    """글머리 기호가 될 수 있는 글자 (쉼표·따옴표·괄호 같은 문장 부호는 아니다)."""
    return c in BULLETS or "\ue000" <= c <= "\uf8ff" or unicodedata.category(c) in ("So", "Pd")                    # 주석 표시: 글머리로 세지 않는다
_profiles: dict[tuple, dict] = {}
STYLE_DIR = Path(__file__).resolve().parent / "supplement_styles"          # 과목별로 다듬어 고정한 모양 (<강좌 번호>.json). 없으면 강의안마다 분석한다
FROZEN_KEYS = ("emph_mode", "table", "lang", "line", "levels", "title", "label", "page_no", "tab", "body", "body_x", "emph", "first_y")


def course_style(course) -> dict | None:
    """그 과목의 고정 모양 (tools/freeze_supplement_style.py가 만들고 손으로 다듬는다). 같은 과목은 주차가 달라도 강의안 디자인이 같다:
    매번 분석하면 고르는 값이 조금씩 흔들려 같은 과목의 보충 자료 모양이 달라졌다 (11/27 하은 님 「퀄리티 고정」)."""
    f = STYLE_DIR / f"{course}.json" if course and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", str(course)) else None
    if f is None or not f.is_file():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        _log.exception("과목 모양 파일을 읽지 못했어요: %s", f)
        return None


def _tuplify(prof: dict) -> dict:
    """JSON에서 온 글 모양(목록)을 튜플로: 그리는 쪽이 (글꼴, 크기, 색, 굵게)에 튜플을 이어 붙인다."""
    t = lambda st: tuple(st) if isinstance(st, list) else st          # noqa: E731
    for k in ("title", "label", "page_no", "tab"):
        if isinstance(prof.get(k), dict) and "style" in prof[k]:
            prof[k] = {**prof[k], "style": t(prof[k]["style"])}
    prof["body"] = t(prof.get("body"))
    prof["levels"] = [{**lv, "text": t(lv["text"])} for lv in prof.get("levels") or []]
    return prof


def _apply_style(prof: dict, style: dict) -> dict:
    """분석한 모양 위에 과목 고정 모양을 덮는다. 제목이 있는 쪽 목록은 이 강의안 것을 쓴다(바탕 쪽을 고를 때 쓴다)."""
    for k in FROZEN_KEYS:
        if k not in style:
            continue
        if k == "title" and style[k] and prof.get("title"):
            prof["title"] = {**style[k], "pages": prof["title"]["pages"]}
        else:
            prof[k] = style[k]
    return _tuplify(prof)
READABLE = True                           # 외톨이 줄 피하기·낱말 안 쪼개는 열 폭 (끄면 예전 동작: 측정 비교용)
LAST_ISSUES: list = []                    # 가장 최근 렌더의 가독성 문제 (쪼갠 낱말, 외톨이 줄): 시험·측정용
_lock = threading.Lock()
_render_lock = threading.Lock()           # 같은 원본 문서를 여러 요청이 함께 읽지 않게 (pymupdf 문서는 스레드끼리 나눠 쓰면 안전하지 않다)


def font_file(name: str, bold: bool = False) -> tuple[str, bool]:
    """원본 글꼴 이름에 맞는 이 컴퓨터의 글꼴 파일과, 굵게를 따로 흉내 내야 하는지(굵은 파일이 없을 때). 없으면 확장에 든 Pretendard."""
    raw = name.split("+")[-1]
    named = bool(re.search(r"(?:[-_ ]?(?:Bold|Bd|Heavy|Black)|(?<=[a-z])(?:B|EB|XB))$", raw))          # 이름에 굵기가 붙은 글꼴(NanumSquareB, Calibri-Bold)은 굵은 파일로
    n = re.sub(r"[^a-z]", "", raw.lower())
    for key, regular, heavy in FONT_MAP:
        if key in n:
            f = heavy if bold or named else regular
            if (WIN_FONTS / f).exists():
                return str(WIN_FONTS / f), bold and f == regular
            if (WIN_FONTS / regular).exists():
                return str(WIN_FONTS / regular), bold
    return str(supplement_pdf._font("Bold" if bold or "bold" in n else "Regular")), False


def _mode(xs, default=None):
    c = collections.Counter(xs).most_common(1)
    return c[0][0] if c else default


def _spans(doc):
    """글 조각들. 글머리 기호가 뒤 글과 같은 글꼴이라 한 조각으로 붙어 있으면(「- 설명」) 기호와 글로 나눈다."""
    out = []
    for pn, pg in enumerate(doc):
        stroked = [pymupdf.Rect(t["bbox"]) for t in pg.get_texttrace() if t.get("type") == 1]        # 테두리를 두른 글 = 굵게 (PowerPoint는 굵게를 글꼴 대신 이렇게 내보낸다)
        bold = lambda bb: any(r.contains(pymupdf.Point((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)) for r in stroked)      # noqa: E731
        for b in pg.get_text("rawdict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    chars = s.pop("chars", [])
                    t = "".join(c["c"] for c in chars)
                    if not t.strip():
                        continue
                    base = {**s, "page": pn}
                    ink = [i for i, c in enumerate(chars) if c["c"].strip()]
                    c0 = chars[ink[0]]["c"] if ink else ""
                    lead = len(ink) > 2 and (c0 in BULLETS or "\ue000" <= c0 <= "\uf8ff" or (ink[1] > ink[0] + 1 and not c0.isalnum() and c0 not in "([\"'<*※"))      # 글머리 기호이거나 기호 뒤가 띄어져 있다
                    if lead:
                        m, r = chars[ink[0]], chars[ink[1]]
                        out.append({**base, "t": m["c"], "bbox": m["bbox"], "x": m["bbox"][0], "y": s["bbox"][1], "bold": False})
                        bb = (r["bbox"][0], s["bbox"][1], s["bbox"][2], s["bbox"][3])
                        out.append({**base, "t": t[ink[1]:].strip(), "bbox": bb, "x": bb[0], "y": bb[1], "bold": bold(bb)})
                    else:
                        out.append({**base, "t": t.strip(), "x": s["bbox"][0], "y": s["bbox"][1], "bold": bold(s["bbox"])})
    return out


def profile(doc) -> dict:
    """역할별 모양과 자리. 원본에 그 역할이 없으면 None."""
    S = _spans(doc)
    W, H = doc[0].rect.width, doc[0].rect.height
    style = lambda s: (s["font"], round(s["size"]), s["color"], s["bold"])          # noqa: E731  (글꼴, 크기, 색, 굵게)
    body_size = _mode((round(s["size"]) for s in S if len(s["t"]) > 4), 16)
    by_page = collections.defaultdict(list)
    for s in S:
        by_page[s["page"]].append(s)
    marks = []
    for ss in by_page.values():                                           # 글머리 기호: 한 글자이고 오른쪽 같은 높이에 글이 있는 것
        for m in ss:
            if len(m["t"]) == 1 and _is_mark(m["t"]) and m["t"] not in NOTE_MARKS:
                cy = (m["bbox"][1] + m["bbox"][3]) / 2
                same_line = [y for y in ss if y is not m and y["bbox"][1] - 4 < cy < y["bbox"][3] + 4]
                right = [y for y in same_line if y["x"] > m["bbox"][2] - 1]
                if right and not any(y["bbox"][2] <= m["x"] + 1 for y in same_line) and min(y["x"] for y in right) - m["x"] < m["size"] * 2.5:
                    nxt = min(right, key=lambda y: y["x"])
                    marks.append((m["t"], m["font"], m["color"], round(m["x"]), round(nxt["x"]), style(nxt), round(m["size"])))
    levels = []
    for glyph, cnt in collections.Counter((m[0], m[1], m[2]) for m in marks).most_common(6):
        ms = [m for m in marks if (m[0], m[1], m[2]) == glyph]
        fixed = glyph[0] in GLYPH_FIX
        levels.append({"glyph": GLYPH_FIX.get(glyph[0], glyph[0]), "gfont": "SegoeUISymbol" if fixed else glyph[1], "gcolor": glyph[2],
                       "gsize": _mode(m[6] for m in ms), "gx": _mode(m[3] for m in ms), "tx": _mode(m[4] for m in ms), "text": _mode(m[5] for m in ms), "n": cnt})
    merged = []                                                           # 같은 기호가 비슷한 자리에 색만 다르게 = 같은 단계 (빨간 글머리는 강조)
    for lv in sorted(levels, key=lambda lv: -lv["n"]):
        same = next((m for m in merged if m["glyph"] == lv["glyph"] and abs(m["gx"] - lv["gx"]) < 12), None)
        if same:
            same["n"] += lv["n"]
        else:
            merged.append(dict(lv))
    if merged:
        mx = max(lv["n"] for lv in merged)
        merged = [lv for lv in merged if lv["n"] >= max(3, mx * 0.3)][:2]          # 자주 쓰는 두 단계만
    levels = sorted(merged, key=lambda lv: lv["gx"])
    top = [s for s in S if s["y"] < H * 0.16 and len(s["t"]) > 1 and not s["t"].isdigit()]
    pages_of = collections.defaultdict(set)
    for s in top:
        pages_of[style(s)].add(s["page"])
    common = [st for st, ps in pages_of.items() if len(ps) >= max(2, len(doc) * 0.3)]
    title_style = max(common, key=lambda st: st[1]) if common else None
    title = label = None
    if title_style:
        ts = [s for s in top if style(s) == title_style]
        title = {"style": title_style, "x": _mode(round(s["x"]) for s in ts), "y": _mode(round(s["y"]) for s in ts), "pages": sorted(pages_of[title_style])}
        firsts_ = {}
        for s_ in ts:                                                     # 쪽마다 제목 줄의 처음과 끝
            a, b = firsts_.get((s_["page"], round(s_["y"])), (s_["bbox"][0], s_["bbox"][2]))
            firsts_[(s_["page"], round(s_["y"]))] = (min(a, s_["bbox"][0]), max(b, s_["bbox"][2]))
        xs = [a for a, _ in firsts_.values()]
        cs = [(a + b) / 2 for a, b in firsts_.values()]
        if len(cs) >= 3 and statistics.pstdev(xs) > 15 and statistics.pstdev(cs) < 8:      # 시작점은 쪽마다 다른데 가운데가 같다 = 가운데 맞춤
            title["center"] = round(statistics.median(cs))
        ls = [s for s in top if s["y"] < title["y"] - 2 and round(s["size"]) < title_style[1]]
        if ls:
            st = _mode(style(s) for s in ls)
            label = {"style": st, "x": _mode(round(s["x"]) for s in ls if style(s) == st), "y": _mode(round(s["y"]) for s in ls if style(s) == st)}
    nums = [s for s in S if s["t"].isdigit()]
    pno = [s for s in S if PAGE_NO.match(s["t"]) and s["y"] > H * 0.9]
    page_no = {"style": _mode(style(s) for s in pno), "x": _mode(round(s["x"]) for s in pno), "x1": _mode(round(s["bbox"][2]) for s in pno),
               "y": _mode(round(s["y"]) for s in pno)} if len(pno) > len(doc) * 0.5 else None
    tabs = [s for s in nums if s["y"] < H * 0.16 and s["size"] >= body_size * 1.2]
    tab = {"style": _mode(style(s) for s in tabs), "x": _mode(round(s["x"]) for s in tabs), "y": _mode(round(s["y"]) for s in tabs)} if len(tabs) > len(doc) * 0.4 else None
    body = _mode((style(s) for s in S if round(s["size"]) == body_size and len(s["t"]) > 4), ("Pretendard", body_size, 0, False))
    sat = lambda c: max((c >> 16) & 255, (c >> 8) & 255, c & 255) - min((c >> 16) & 255, (c >> 8) & 255, c & 255)          # noqa: E731
    others = [s["color"] for s in S if round(s["size"]) == body_size and s["color"] != body[2] and len(s["t"]) > 1]
    emph = _mode([c for c in others if sat(c) > 40]) or _mode(others)      # 회색은 덜 중요한 곁말이라 강조색으로 치지 않는다
    lum = lambda c: (0.3 * ((c >> 16) & 255) + 0.59 * ((c >> 8) & 255) + 0.11 * (c & 255)) / 255          # noqa: E731
    if emph is not None and lum(emph) > 0.62:                             # 흰 바탕에서 너무 옅은 강조색이면 제목 색(또는 진한 파랑)으로
        emph = title_style[2] if title_style and lum(title_style[2]) <= 0.62 else 0x1F4E9A
    lefts = []
    for ss in by_page.values():                                           # 본문 줄의 왼쪽 시작점
        for s in ss:
            if round(s["size"]) == body_size and len(s["t"]) > 3 and not any(y is not s and y["bbox"][2] <= s["x"] + 1 and abs(y["y"] - s["y"]) < 4 for y in ss):
                lefts.append(round(s["x"] / 4) * 4)
    body_x = _mode(lefts, round(W * 0.06))
    below = (title["y"] + title["style"][1] * 1.2) if title else H * 0.08
    firsts = collections.defaultdict(list)                                # 쪽마다 본문 첫 줄의 높이 (제목 아래, 쪽 번호 위)
    for s in S:
        if s["size"] >= body_size * 0.8 and len(s["t"]) > 1 and below < s["y"] < H * 0.85 and not PAGE_NO.match(s["t"]):
            firsts[s["page"]].append(s["y"])
    first_y = _mode((round(min(v) / 5) * 5 for v in firsts.values()), round(H * 0.16))
    if title:
        first_y = max(first_y, title["y"] + title["style"][1] * 1.5)
    gaps = []                                                             # 줄 간격: 같은 자리에서 시작하는 본문 줄 사이 / 글자 크기
    for ss in by_page.values():
        rows = sorted({(round(s["x"]), round(s["y"])) for s in ss if round(s["size"]) == body_size and len(s["t"]) > 1})
        for (x1, y1), (x2, y2) in zip(rows, rows[1:]):
            if x1 == x2 and 0 < y2 - y1 < body_size * 2.2:
                gaps.append(round((y2 - y1) / body_size * 20) / 20)
    line = min(1.9, max(1.2, _mode(gaps, 1.5)))
    table = _table_look(doc, W, H, S)
    lines_ = collections.defaultdict(list)                                # 본문 줄 안의 강조: 다른 색 조각 수 vs 같은 색 굵은 조각 수
    for s in S:
        lines_[(s["page"], round(s["y"] / 4))].append(s)
    in_color = in_bold = 0
    for ln_ in lines_.values():
        if not any(s["color"] == body[2] and not s["bold"] and len(s["t"]) > 1 for s in ln_):
            continue
        for s in ln_:
            if len(s["t"]) < 2 or s["page"] is None:
                continue
            if s["color"] not in (body[2], 0x7F7F7F, 0x808080) and lum(s["color"]) < 0.8:
                in_color += 1
            elif s["bold"] and s["color"] == body[2]:
                in_bold += 1
    emph_mode = "bold" if in_bold > in_color * 1.3 else "color"
    alltext = "".join(s["t"] for s in S)
    lang = "en" if len(re.findall(r"[A-Za-z]", alltext)) > 3 * max(len(re.findall(r"[가-힣]", alltext)), 1) else "ko"
    return {"emph_mode": emph_mode, "table": table, "lang": lang, "line": line, "W": W, "H": H, "levels": levels, "title": title, "label": label, "page_no": page_no, "tab": tab, "body": body, "body_x": body_x, "emph": emph, "first_y": first_y}


def _hexc(rgb) -> int:
    return (round(rgb[0] * 255) << 16) | (round(rgb[1] * 255) << 8) | round(rgb[2] * 255)


def _table_look(doc, W, H, S=()) -> dict:
    """이 자료의 표 모양: 칸 바탕색(옅은 색), 머리 칸 바탕색(그보다 진한 색), 선 색, 칸 사이를 흰 줄로 가르는지.
    표 칸은 본문 자리에 있는 낮고 넓은 채운 사각형이다. 채도가 높거나 어두운 채움(화살표·도형)은 표가 아니다."""
    fills, strokes = collections.Counter(), collections.Counter()
    for pg in doc:
        for d in pg.get_drawings():
            r = d["rect"]
            if r.y0 < H * 0.15 or r.y1 > H * 0.93:
                continue
            if d.get("fill") and r.width < W * 0.9 and 8 < r.height < 80:
                fills[_hexc(d["fill"])] += 1
            if d.get("color") and (d.get("width") or 0) <= 2:
                strokes[_hexc(d["color"])] += 1
    lum = lambda c: (0.3 * ((c >> 16) & 255) + 0.59 * ((c >> 8) & 255) + 0.11 * (c & 255)) / 255          # noqa: E731
    sat = lambda c: (max((c >> 16) & 255, (c >> 8) & 255, c & 255) - min((c >> 16) & 255, (c >> 8) & 255, c & 255)) / 255          # noqa: E731
    tints = [c for c, n in fills.most_common(6) if c != 0xFFFFFF and lum(c) > 0.6 and sat(c) < 0.25 and n >= 5]
    cell = tints[0] if tints else None
    head = next((c for c in tints[1:4] if lum(c) < lum(cell) - 0.04), None) if cell else None
    line = next((c for c, _ in strokes.most_common() if c != 0xFFFFFF), 0x808080)
    boxes = collections.defaultdict(list)                                 # 표 칸 안의 글: 크기·색 (표 글이 본문보다 작은 자료가 많다)
    if cell is not None:
        for pg in doc:
            for d in pg.get_drawings():
                if d.get("fill") and _hexc(d["fill"]) in (cell, head):
                    boxes[pg.number].append(pymupdf.Rect(d["rect"]))
    inside = [s for s in S if any(r.contains(pymupdf.Point((s["bbox"][0] + s["bbox"][2]) / 2, (s["bbox"][1] + s["bbox"][3]) / 2)) for r in boxes.get(s["page"], ()))
              and len(s["t"]) > 1]
    tsize = collections.Counter(round(s["size"]) for s in inside).most_common(1)
    tcolor = collections.Counter(s["color"] for s in inside).most_common(1)
    return {"cell": cell, "head": head, "line": line, "white_gaps": bool(cell) and strokes.get(0xFFFFFF, 0) > strokes.get(line, 0),
            "size": tsize[0][0] if tsize else None, "color": tcolor[0][0] if tcolor else None}


def _frame_xrefs(doc) -> set:
    c = collections.Counter(x[7] for pg in doc for x in pg.get_images(full=True))
    return {k for k, v in c.items() if v >= len(doc) * 0.5}


def _template(doc, prof) -> pymupdf.Document:
    """바탕 쪽: 제목이 있는 보통 쪽(표지·장 표지가 아닌) 가운데 글·선·그림이 가장 적은 쪽에서 글과 그 쪽만의 그림을 지운 판."""
    fx = _frame_xrefs(doc)
    dcount = [len(pg.get_drawings()) for pg in doc]
    pool = (prof.get("title") or {}).get("pages") or list(range(len(doc)))
    base_d = min(dcount[i] for i in pool)
    best = min(pool, key=lambda i: len(doc[i].get_text("text")) + 30 * (dcount[i] - base_d) + 800 * sum(1 for x in doc[i].get_images(full=True) if x[7] not in fx))
    seen = collections.Counter()
    for q in doc:
        seen.update({(sp["text"].strip(), round(sp["bbox"][0] / 6), round(sp["bbox"][1] / 6)) for b in q.get_text("dict")["blocks"] for l in b.get("lines", []) for sp in l["spans"] if sp["text"].strip()})
    frame = {k for k, v in seen.items() if v >= len(doc) * 0.5 and not PAGE_NO.match(k[0]) and len(doc) >= 3}
    out = pymupdf.open()
    out.insert_pdf(doc, from_page=best, to_page=best)
    pg = out[0]
    rows = [(r["y"], r["style"][1]) for r in (prof.get("title"), prof.get("label")) if r and r.get("y") is not None]          # 제목·작은 머리글 줄: 여러 쪽에 같은 글이 있어도 지운다 (보충 자료의 제목·「보충 자료」를 그 자리에 쓴다)
    for b in pg.get_text("dict")["blocks"]:
        if b.get("type") == 0:
            for l in b["lines"]:
                for sp in l["spans"]:
                    t = sp["text"].strip()
                    on_row = any(abs(sp["bbox"][1] - y) < size for y, size in rows)
                    lone_mark = len(t) == 1 and _is_mark(t)                         # 글 없이 남는 글머리 기호
                    name = NAME.match(t)                                           # 틀에 찍힌 교수님 이름 (바닥글의 「Gildong Hong」 꼴): 보충 자료를 화면·영상에 보일 때 실명이 나오지 않게
                    if (t, round(sp["bbox"][0] / 6), round(sp["bbox"][1] / 6)) not in frame or on_row or lone_mark or name:
                        pg.add_redact_annot(pymupdf.Rect(sp["bbox"]))
    for x in pg.get_images(full=True):
        if x[7] not in fx:
            for r in pg.get_image_rects(x[0]):
                pg.add_redact_annot(r)
    pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    # 그 쪽에만 있는 도형(본문의 회색 상자·표 칸 등)도 지운다: 쪽 절반 넘게에 같은 자리로 있는 도형만 틀이다 (16장 강의안의 회색 상자가 보충 자료 본문 뒤에 남았다, 11/28)
    if len(doc) >= 3:
        dkey = lambda d: tuple(round(v / 6) for v in d["rect"])          # noqa: E731
        dseen = collections.Counter()
        for q in doc:
            dseen.update({dkey(d) for d in q.get_drawings()})
        own = [d["rect"] for d in pg.get_drawings() if dseen[dkey(d)] < len(doc) * 0.5]
        for r in own:
            pg.add_redact_annot(pymupdf.Rect(r) + (-1, -1, 1, 1), fill=False)
        if own:
            pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED, text=pymupdf.PDF_REDACT_TEXT_NONE)
    return out


def _line_text(line) -> tuple[str, bool, float]:
    """한 줄의 글(띄어쓰기 글자가 없는 자료는 글자 사이 틈으로 띄어 쓴다), 글머리로 시작하는지, 가장 큰 글자 크기."""
    out, prev, size = [], None, 0.0
    chars = [c for sp in line["spans"] for c in sp["chars"]]
    for sp in line["spans"]:
        size = max(size, sp["size"])
    gaps = sorted(c["bbox"][0] - q["bbox"][2] for q, c in zip(chars, chars[1:]) if q["c"] != " " and c["c"] != " ")
    base = gaps[len(gaps) // 2] if gaps else 0.0                  # 보통 글자 사이 틈 (글꼴마다 겹치기도 한다)
    for c in chars:
        if prev is not None and c["c"] != " " and prev["c"] != " " and c["bbox"][0] - prev["bbox"][2] > base + size * 0.1:
            out.append(" ")
        out.append(c["c"])
        prev = c
    raw = "".join(out).strip()
    lead = bool(raw) and (_is_mark(raw[0]) and raw[0] not in NOTE_MARKS)
    return re.sub(r"^[\s\-•·▪■◦\uf0a7\uf06e\uf0d8\uf0fc]+", "", raw).strip(), lead, size


def body_lines(source: Path, n: int = 6) -> list[str]:
    """원본의 글머리 줄 몇 개 (여러 쪽에 고루): 초안이 이 자료의 언어·문장 끝맺음을 따르게 보여 준다."""
    doc, p = _load(source)
    by_page = []
    for pg in doc:
        got = []
        for b in pg.get_text("rawdict")["blocks"]:
            for l in b.get("lines", []):
                t, lead, size = _line_text(l)
                if lead and 8 <= len(t) <= 90 and len(re.findall(r"[A-Za-z가-힣]", t)) > len(t) * 0.5 and size < p["body"][1] * 1.4:
                    got.append(t)
        if got:
            by_page.append(got)
    out = []
    for i in range(0, len(by_page), max(1, len(by_page) // n)):
        t = by_page[i][len(by_page[i]) // 2]
        if t not in out:
            out.append(t)
    return out[:n]


def clip_of(doc, page_no: int):
    """근거 쪽의 표·그림 자리(틀이 아닌 선·칸·그림을 묶은 사각형). 작거나 없으면 None."""
    if not 1 <= page_no <= len(doc):
        return None
    pg = doc[page_no - 1]
    W, H = pg.rect.width, pg.rect.height
    rects = [d["rect"] for d in pg.get_drawings() if d["rect"].y0 > H * 0.18 and d["rect"].y1 < H * 0.95 and d["rect"].width < W * 0.98]
    fx = _frame_xrefs(doc)
    rects += [r for x in pg.get_images(full=True) if x[7] not in fx for r in pg.get_image_rects(x[0])]
    if not rects:
        return None
    r = pymupdf.Rect(rects[0])
    for q in rects[1:]:
        r |= q
    return r if r.get_area() > W * H * 0.05 else None


def section_of(doc, prof, page_no: int) -> str | None:
    """근거 쪽의 절 번호 칸 숫자 (보충 자료도 같은 절로 보이게)."""
    tab = prof.get("tab")
    if not tab or not 1 <= page_no <= len(doc):
        return None
    for b in doc[page_no - 1].get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                if s["text"].strip().isdigit() and abs(s["bbox"][0] - tab["x"]) < 20 and abs(s["bbox"][1] - tab["y"]) < 20:
                    return s["text"].strip()
    return None


def _rgb(c):
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


class _Writer:
    def __init__(self):
        self.fonts = {}
        self.issues = []                                                   # 가독성 문제: ("split", 낱말) 한 줄보다 길어 쪼갠 낱말, ("widow", 마지막 줄) 외톨이 줄

    def width(self, text, style_):
        ff, _ = font_file(style_[0], len(style_) > 3 and style_[3])
        return self._font(ff).text_length(text, fontsize=style_[1])

    def _font(self, ff):
        if ff not in self.fonts:
            self.fonts[ff] = pymupdf.Font(fontfile=ff)
        return self.fonts[ff]

    @staticmethod
    def _lines(text, cw, w):
        """줄마다 [글자 번호들]. 낱말 단위로 나누고, 한 줄보다 긴 낱말만 글자 단위로 쪼갠다. (줄들, 쪼갠 낱말들)."""
        lines, cur, cx, split = [], [], 0.0, []
        for m in re.finditer(r"\S+|\s+", text):
            a, b = m.start(), m.end()
            if text[a].isspace():
                if cur:
                    cur.extend(range(a, b))
                    cx += sum(cw[a:b])
                continue
            ww = sum(cw[a:b])
            if cur and cx + ww > w:
                lines.append(cur)
                cur, cx = [], 0.0
            if ww > w:
                split.append(text[a:b])
            for i in range(a, b):
                if cur and cx + cw[i] > w:
                    lines.append(cur)
                    cur, cx = [], 0.0
                cur.append(i)
                cx += cw[i]
        if cur:
            lines.append(cur)
        return [[i for i in ln] for ln in lines], split

    @staticmethod
    def _widow(text, lines) -> bool:
        """마지막 줄이 외톨이인가: 여러 줄인데 마지막 줄의 글자가 4자 이하(한국어) 또는 낱말 하나(영어)."""
        if len(lines) < 2:
            return False
        last = "".join(text[i] for i in lines[-1]).strip()
        return len(last) <= 4 or (re.fullmatch(r"[A-Za-z][\w'’-]*[.,;:!?)]*", last) is not None)

    def put(self, pg, x, y, w, text, style_, keys=(), emph=None, line=1.5, measure=False):
        """style_ = (글꼴 이름, 크기, 색[, 굵게]), y는 글자 윗변. keys 낱말은 강조: emph가 색(정수)이면 그 색, "bold"면 같은 색의 굵은 글.
        줄은 낱말 단위로 바꾸고, 마지막 줄이 외톨이가 되면 폭을 조금 줄여 다시 나눈다. 다음 줄 윗변을 돌려준다(measure면 쓰지 않고 잰다)."""
        bold = len(style_) > 3 and style_[3]
        size, color = style_[1], _rgb(style_[2])
        plain = font_file(style_[0], bold)
        heavy = font_file(style_[0], True) if emph == "bold" else plain
        hot = [False] * len(text)
        for k in keys:
            for m in re.finditer(re.escape(k), text):
                for i in range(m.start(), m.end()):
                    hot[i] = True
        face = lambda i: heavy if hot[i] else plain                       # noqa: E731
        cw = [self._font(face(i)[0]).text_length(ch, fontsize=size) for i, ch in enumerate(text)]
        lines, split = self._lines(text, cw, w)
        if READABLE and self._widow(text, lines):                        # 외톨이 줄: 폭을 조금씩 줄여 앞줄의 낱말을 끌어내린다 (줄 수는 늘리지 않는다)
            for k in (0.94, 0.88, 0.82):
                alt, alt_split = self._lines(text, cw, w * k)
                if len(alt) == len(lines) and not self._widow(text, alt):
                    lines, split = alt, alt_split
                    break
        if not measure:
            self.issues += [("split", t) for t in split] + ([("widow", "".join(text[i] for i in lines[-1]).strip())] if self._widow(text, lines) else [])
        if not measure:
            writers = {}                                                   # (글꼴, 색)마다 한 번에 쓴다 (글자마다 쓰면 느리다)
            for li, ln in enumerate(lines):
                cx = x
                while ln and text[ln[0]].isspace():
                    ln = ln[1:]
                for i in ln:
                    if not text[i].isspace():
                        ff, fake = face(i)
                        col = _rgb(emph) if hot[i] and isinstance(emph, int) else color
                        by = y + li * size * line + size * 0.88
                        if fake:                                           # 굵은 파일이 없으면 원본처럼 테두리로 굵게
                            name = "f" + str(abs(hash(ff)) % 10 ** 8)
                            pg.insert_font(fontname=name, fontfile=ff)
                            pg.insert_text((cx, by), text[i], fontname=name, fontsize=size, color=col, fill=col, render_mode=2, border_width=0.03)
                        else:
                            key = (ff, col)
                            if key not in writers:
                                writers[key] = pymupdf.TextWriter(pg.rect)
                            writers[key].append((cx, by), text[i], font=self._font(ff), fontsize=size)
                    cx += cw[i]
            for (_, col), tw in writers.items():
                tw.write_text(pg, color=col)
        return y + max(1, len(lines)) * size * line


def _col_widths(table, w, measure=None, pad=0.0):
    """열 폭. 모든 칸이 한 줄에 들어가면 그 폭에 비례해 넓히고, 아니면 열마다 가장 긴 낱말은 먼저 주고(낱말이 쪼개지지 않게)
    남는 폭은 한 줄로 쓸 때 모자란 만큼에 비례해 나눈다(줄바꿈이 한 열에 몰리지 않게). measure가 없으면 글자 수에 비례(예전)."""
    n = len(table["header"])
    rows = [table["header"]] + table["rows"]
    if measure is None:
        share = [min(max(max(len(r[j]) for r in rows), 4), 30) for j in range(n)]
        return [w * x / sum(share) for x in share]
    natural = [max(measure(r[j] or " ") for r in rows) + pad * 2 + 2 for j in range(n)]
    if sum(natural) <= w:
        return [w * x / sum(natural) for x in natural]
    need = [max(measure(word) for r in rows for word in (r[j].split() or [" "])) + pad * 2 + 2 for j in range(n)]
    if sum(need) >= w:
        return [w * x / sum(need) for x in need]
    rest, want = w - sum(need), [nat - nd for nat, nd in zip(natural, need)]
    return [nd + rest * x / (sum(want) or 1) for nd, x in zip(need, want)]


def _table(pg, wr, x, y, w, table, p, measure=False, scale=1.0) -> float:
    """그 자료의 표 모양으로 표를 그린다(measure면 높이만 잰다). 끝 y를 돌려준다."""
    look = p.get("table") or {}
    lv = p.get("levels") or []
    size = (look.get("size") or max(9, round((lv[-1]["text"][1] if lv else p["body"][1]) * 0.85))) * scale     # 원본 표의 글 크기, 없으면 본문보다 조금 작게
    tcol = look.get("color") if look.get("color") is not None else p["body"][2]
    pad = size * 0.45
    cols = _col_widths(table, w, pad=pad, measure=None if not READABLE else lambda t: max(wr.width(t, (p["body"][0], size, 0, True)), 1.0))
    head_style = (p["body"][0], size, tcol, True)
    cell_style = (p["body"][0], size, tcol, False)
    cy = y
    for ri, row in enumerate([table["header"]] + table["rows"]):
        st = head_style if ri == 0 else cell_style
        h = max(wr.put(None, 0, 0, cw - pad * 2, t or " ", st, line=1.25, measure=True) for t, cw in zip(row, cols)) + pad * 0.9
        if not measure:
            fill = (look.get("head") or look.get("cell")) if ri == 0 else look.get("cell")
            cx = x
            for t, cw in zip(row, cols):
                if fill is not None:
                    pg.draw_rect(pymupdf.Rect(cx, cy, cx + cw, cy + h), color=None, fill=_rgb(fill), width=0)
                wr.put(pg, cx + pad, cy + pad * 0.55, cw - pad * 2, t, st, line=1.25)
                cx += cw
            if look.get("white_gaps"):                                     # 칸 사이를 흰 줄로 가르는 자료 (재무회계 강의안처럼)
                pg.draw_line((x, cy + h), (x + w, cy + h), color=(1, 1, 1), width=1.2)
                cx = x
                for cw in cols[:-1]:
                    cx += cw
                    pg.draw_line((cx, cy), (cx, cy + h), color=(1, 1, 1), width=1.2)
            else:
                pg.draw_rect(pymupdf.Rect(x, cy, x + w, cy + h), color=_rgb(look.get("line", 0x808080)), width=0.6)
                cx = x
                for cw in cols[:-1]:
                    cx += cw
                    pg.draw_line((cx, cy), (cx, cy + h), color=_rgb(look.get("line", 0x808080)), width=0.6)
        cy += h
    if not measure and look.get("white_gaps"):                             # 위아래 가는 선
        pg.draw_line((x, y), (x + w, y), color=_rgb(look.get("line", 0x808080)), width=0.8)
        pg.draw_line((x, cy), (x + w, cy), color=_rgb(look.get("line", 0x808080)), width=0.8)
    return cy


def _fmt(v: float) -> str:
    return f"{int(v):,}" if float(v).is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")


def _chart(pg, wr, rect, chart, p):
    """막대·꺾은선 그래프: 그 자료의 제목색·강조색·회색, 가는 기준선, 값은 막대 위에 (눈금 없이)."""
    look = p.get("table") or {}
    palette = []
    for c in [(p.get("title") or {}).get("style", (None, 0, None))[2], p.get("emph"), 0x8A8F98, 0x3B3F46]:
        if c is not None and c not in palette and c != 0xFFFFFF:
            palette.append(c)
    lv = p.get("levels") or []
    size = max(10, round(((look.get("size") or (lv[-1]["text"][1] if lv else p["body"][1])) * 0.72)))
    small = (p["body"][0], size, 0x5B6270, False)
    top = rect.y0
    if chart.get("title"):
        top = wr.put(pg, rect.x0, rect.y0, rect.width, chart["title"] + (f" ({chart['unit']})" if chart.get("unit") else ""), (p["body"][0], size + 1, p["body"][2], True), line=1.3) + 2
    series = chart["series"]
    if len(series) > 1:                                                   # 범례
        lx = rect.x0
        for k, sr in enumerate(series):
            pg.draw_rect(pymupdf.Rect(lx, top + size * 0.25, lx + size * 0.7, top + size * 0.95), color=None, fill=_rgb(palette[k % len(palette)]))
            lx += size
            wr.put(pg, lx, top, 200, sr["name"], small, line=1.2)
            lx += wr.width(sr["name"], small) + size * 1.2
        top += size * 1.6
    base = rect.y1 - size * 1.8
    plot_top = top + size * 1.6
    vmax = max(max(sr["values"]) for sr in series) or 1
    vmin = min(0.0, min(min(sr["values"]) for sr in series))
    span = (vmax - vmin) or 1
    yv = lambda v: base - (v - vmin) / span * (base - plot_top)          # noqa: E731
    n = len(chart["labels"])
    slot = rect.width / n
    pg.draw_line((rect.x0, yv(0)), (rect.x1, yv(0)), color=_rgb(look.get("line", 0x808080)), width=0.8)
    for i, lab in enumerate(chart["labels"]):
        lw = min(wr.width(lab, small), slot - 4)
        wr.put(pg, rect.x0 + slot * i + (slot - lw) / 2, base + size * 0.4, slot - 4, lab, small, line=1.2)
    if chart["type"] == "line":
        for k, sr in enumerate(series):
            col = _rgb(palette[k % len(palette)])
            pts = [pymupdf.Point(rect.x0 + slot * (i + 0.5), yv(v)) for i, v in enumerate(sr["values"])]
            for a, b in zip(pts, pts[1:]):
                pg.draw_line(a, b, color=col, width=2)
            for pt, v in zip(pts, sr["values"]):
                pg.draw_circle(pt, 3, color=col, fill=col)
                t = _fmt(v)
                wr.put(pg, pt.x - wr.width(t, small) / 2, pt.y - size * 1.6, 120, t, small, line=1.2)
        return
    bw = min(slot * 0.7 / len(series), size * 4)
    for i in range(n):
        x0 = rect.x0 + slot * i + (slot - bw * len(series)) / 2
        for k, sr in enumerate(series):
            v = sr["values"][i]
            r = pymupdf.Rect(x0 + bw * k, min(yv(v), yv(0)), x0 + bw * (k + 1) - 2, max(yv(v), yv(0)))
            pg.draw_rect(r, color=None, fill=_rgb(palette[k % len(palette)]))
            t = _fmt(v)
            wr.put(pg, r.x0 + (r.width - wr.width(t, small)) / 2, r.y0 - size * 1.4, 120, t, small, line=1.2)


def _load(source: Path, course=None):
    sf = STYLE_DIR / f"{course}.json" if course else None
    key = (str(source), source.stat().st_mtime, str(course or ""), sf.stat().st_mtime if sf and sf.is_file() else 0)
    with _lock:
        hit = _profiles.get(key)
    if hit:
        return hit
    doc = pymupdf.open(stream=source.read_bytes(), filetype=source.suffix.lstrip(".") or "pdf")          # 파일을 열어 둔 채로 두지 않는다: Windows에서 열린 파일은 새 강의자료로 바꿀 수 없었다
    prof = profile(doc)
    style = course_style(course)
    if style:
        prof = _apply_style(prof, style)
    prof["_tpl"] = _template(doc, prof).tobytes()                         # 바탕 쪽은 한 번만 만든다 (미리 보기를 빨리)
    with _lock:
        for old in [k for k in _profiles if k[0] == key[0] and k[2] == key[2]]:          # 같은 파일·같은 과목 모양의 예전 판은 버린다 (과목 모양 없이 읽는 쪽과 서로 밀어내 초안마다 강의안을 다시 분석했다)
            _profiles.pop(old)
        if len(_profiles) > 40:                                             # 강의자료를 많이 다루는 서버에서 열린 문서가 끝없이 쌓이지 않게 (다시 읽으면 된다)
            _profiles.clear()                                             # 바이트로 연 문서라 파일은 잡혀 있지 않다 (다른 쓰레드가 아직 쓰고 있을 수 있어 닫지 않는다)
        _profiles[key] = (doc, prof)
    return doc, prof


WORDS = {"ko": {"label": "보충 자료", "page": "보충", "fig": "강의안 {}쪽"}, "en": {"label": "Supplement", "page": "Supp.", "fig": "Slide {}"}}      # 붙임 글도 자료의 언어로


def render(source: Path, title: str, heading: str, points: list[dict], *, figure_page: int | None = None, section_page: int | None = None,
           label: str | None = None, table: dict | None = None, chart: dict | None = None, boxes: bool = False,
           layout: dict | None = None, textboxes: list[dict] | None = None, course=None):
    """원본 스타일의 보충 자료 PDF. course: 과목 고정 모양이 있으면 그것으로 (supplement_styles/). points = [{text, sources, keys}]. section_page: 절 번호를 읽을 근거 쪽(없으면 figure_page).
    boxes=True면 (PDF, 자리 목록)을 돌려준다: 교수자 시트가 미리 보기 위의 글을 눌러 바로 고칠 수 있게
    [{kind: title|heading|point|table|chart|box, i: 항목 번호, page: 쪽(0부터), rect: [x0, y0, x1, y1] (쪽 크기 대비 0~1)}].
    layout: 교수자가 편집 모드에서 옮긴 것 {"heading"|"point:3"|"table"|"chart": {page, rect}} — 그 자리에 그대로 그린다(나머지는 자동 배치).
    textboxes: 교수자가 더한 글상자 [{text, page, rect}] (본문 모양으로)."""
    with _render_lock:
        args = (source, title, heading, points, figure_page, section_page or figure_page, label, table, chart)
        # 쪽 채우기: 마지막 쪽이 절반도 안 차면 글자를 조금 줄여 한 쪽 덜 쓴다. 비율은 자동 배치로 정하고, 교수자가 옮기거나 글상자를 더해도 그 비율을 그대로 쓴다
        # (옮긴 것이 하나라도 있으면 원래 크기로 되돌아가 글이 다시 커지고 쪽이 늘던 것, 11/27 점검). 내용이 같으면 정한 비율을 기억한다 (끌어 옮길 때마다 다시 재지 않게)
        memo = hashlib.md5(json.dumps([str(source), source.stat().st_mtime, args[1:], str(course or "")], ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        scale, auto = _scales.get(memo), None
        if scale is None:
            scale, auto = 1.0, _render(*args, {}, [], course=course)
            n, fill = _pages_fill(*auto)
            for sc in (FILL_SCALES if n > 1 and fill < FILL_MIN else ()):
                cand = _render(*args, {}, [], course=course, scale=sc)
                if _pages_fill(*cand)[0] < n:
                    scale, auto = sc, cand
                    break
            if len(_scales) > 64:
                _scales.clear()
            _scales[memo] = scale
        if layout or textboxes or auto is None:
            auto = _render(*args, dict(layout or {}), list(textboxes or []), course=course, scale=scale)
        data, where = auto
    return (data, where) if boxes else data


FILL_MIN, FILL_SCALES = 0.45, (0.95, 0.9)          # 마지막 쪽이 이만큼도 안 차면, 글자를 이 비율로 줄여 본다 (90%까지: 86%는 재무회계 18pt가 읽기 어려울 만큼 작았다)
_scales: dict[str, float] = {}                     # 내용 → 쪽 채우기로 정한 글자 비율


def _pages_fill(data: bytes, where: list[dict]) -> tuple[int, float]:
    """(쪽 수, 마지막 쪽에서 내용이 내려온 깊이 0~1)."""
    n = pymupdf.open(stream=data, filetype="pdf").page_count
    last = [w["rect"][3] for w in where if w["page"] == n - 1 and w["kind"] != "title"]
    return n, max(last, default=1.0)


def _scaled(p: dict, s: float) -> dict:
    """글자 크기만 s배 (자리·틀은 그대로)."""
    if s == 1:
        return p
    sz = lambda st: (st[0], st[1] * s, *st[2:])          # noqa: E731
    q = dict(p)
    q["levels"] = [{**lv, "text": sz(lv["text"]), "gsize": (lv.get("gsize") or lv["text"][1]) * s} for lv in p["levels"]]
    q["body"] = sz(p["body"])
    if p.get("table") and p["table"].get("size"):
        q["table"] = {**p["table"], "size": p["table"]["size"] * s}
    return q


def _render(source, title, heading, points, figure_page, section_page, label, table=None, chart=None, layout=None, textboxes=None, course=None, scale=1.0):
    doc, p = _load(source, course)
    p = _scaled(p, scale)
    where = []
    layout = layout or {}
    words = WORDS.get(p.get("lang"), WORDS["ko"])
    label = label or words["label"]
    tpl = pymupdf.open("pdf", p["_tpl"])
    out = pymupdf.open()
    W, H = p["W"], p["H"]
    wr = _Writer()
    lv = p["levels"]
    section = section_of(doc, p, section_page) if section_page else None
    gray = ("Pretendard", max(9, round(p["body"][1] * 0.6)), 0x8A8F98, False)

    def box(kind, i, x0, y0, x1, y1, page=None, style=None, tx=None):
        """누를 자리. style·tx: 그 글의 글꼴 크기와 글이 시작하는 x (제자리 편집 칸이 그림의 글과 같은 크기·자리에 뜨게, 쪽 폭에 대한 비율)."""
        d = {"kind": kind, "i": i, "page": len(out) - 1 if page is None else page, "rect": [round(x0 / W, 4), round(y0 / H, 4), round(x1 / W, 4), round(y1 / H, 4)]}
        if style is not None:
            d["fs"] = round(style[1] / W, 5)
            d["tx"] = round((x0 + 4 if tx is None else tx) / W, 4)
        where.append(d)

    def placed(key):
        """교수자가 옮긴 자리 (쪽, pt 사각형) 또는 None."""
        return spot(layout.get(key))

    def spot(v):
        if not isinstance(v, dict) or not isinstance(v.get("rect"), (list, tuple)) or len(v["rect"]) != 4:
            return None
        x0, y0, x1, y1 = [min(1.0, max(0.0, float(t))) for t in v["rect"]]
        if x1 - x0 < 0.02 or y1 - y0 < 0.01:
            return None
        return max(0, min(7, int(v.get("page") or 0))), pymupdf.Rect(x0 * W, y0 * H, x1 * W, y1 * H)

    def page_at(n):
        while len(out) <= n:
            new_page()
        return out[n]

    def new_page():
        out.insert_pdf(tpl)
        pg = out[-1]
        if p["label"]:
            wr.put(pg, p["label"]["x"], p["label"]["y"], W * 0.6, label, p["label"]["style"])
        if p["title"] and p["title"].get("center"):
            tw = wr.width(title, p["title"]["style"])
            tx = max(20, p["title"]["center"] - tw / 2)
            ty = wr.put(pg, tx, p["title"]["y"], min(tw + 2, W - 40), title, p["title"]["style"])
            box("title", 0, tx - 4, p["title"]["y"] - 2, tx + tw + 4, ty, style=p["title"]["style"], tx=tx)
        elif p["title"]:
            ty = wr.put(pg, p["title"]["x"], p["title"]["y"], W - p["title"]["x"] - 40, title, p["title"]["style"])
            box("title", 0, p["title"]["x"] - 4, p["title"]["y"] - 2, min(W - 30, p["title"]["x"] + wr.width(title, p["title"]["style"]) + 6), ty, style=p["title"]["style"], tx=p["title"]["x"])
        if p["tab"] and section:
            wr.put(pg, p["tab"]["x"], p["tab"]["y"], 60, section, p["tab"]["style"])
        if p["page_no"]:
            pn = p["page_no"]
            wr.put(pg, pn["x1"] - wr.width(words["page"], pn["style"]), pn["y"], 80, words["page"], pn["style"])          # 원본 쪽 번호의 오른쪽 끝에 맞춘다
        return pg

    def _mark(pg, lv, y):
        """글머리 기호: 원본 기호 크기로, 글줄 가운데 높이에 맞춰."""
        tsize = lv["text"][1]
        g = (lv.get("gsize") or tsize) * GLYPH_SCALE.get(lv["glyph"], 1.0)
        wr.put(pg, lv["gx"], y + (tsize - g) * 0.5, 40, lv["glyph"], (lv["gfont"], g, lv["gcolor"]))

    taken: dict[int, list] = {}                                          # 옮긴 것·글상자가 차지한 자리 (쪽마다): 자동 배치 글이 그 위에 겹쳐 그려지던 것

    Lm = lv[1] if len(lv) >= 2 else (lv[-1] if lv else None)            # 항목 글 모양 (옮긴 글이 칸보다 길면 아래로 넘쳐 그려진다: 그만큼도 차지한 자리)
    ln = p.get("line", 1.5)

    def take(v, text=None):
        if not v:
            return
        r = pymupdf.Rect(v[1])
        if text and Lm:
            off = Lm["tx"] - Lm["gx"]
            r.y1 = max(r.y1, wr.put(None, r.x0 + off, r.y0, max(40, r.width - off), text, Lm["text"], line=ln, measure=True))
        taken.setdefault(v[0], []).append(r)
    if heading:
        take(placed("heading"), heading)
    for i, pt in enumerate(points):
        take(placed(f"point:{i}"), pt.get("text", ""))
    if table and table.get("header") and table.get("rows"):
        take(placed("table"))
    if chart and chart.get("labels") and chart.get("series"):
        take(placed("chart"))
    for j, tb in enumerate(textboxes or []):
        if str(tb.get("text") or "").strip():
            take(placed(f"box:{j}") if f"box:{j}" in layout else spot({"page": tb.get("page", 0), "rect": tb.get("rect") or [0.1, 0.4, 0.6, 0.5]}), str(tb["text"]))

    def clear(y, h):
        """지금 쪽에서 [y, y+h]가 옮긴 것과 겹치면 그 아래로 내린 y."""
        moved = True
        while moved:
            moved = False
            for r in taken.get(len(out) - 1, []):
                if y < r.y1 + 4 and y + h > r.y0 - 4:
                    y, moved = r.y1 + 6, True
        return y

    ln = p.get("line", 1.5)
    pg = new_page()
    bottom = min(H * 0.92, (p["page_no"]["y"] - 6) if p["page_no"] else H)
    y = p["first_y"]
    if not p["title"]:                                                   # 제목 자리가 없는 자료: 강조색 굵은 줄로 제목을 (그 교수님의 소제목 모양)
        x0 = lv[0]["gx"] if lv else W * 0.05
        y0 = y
        y = wr.put(pg, x0, y, W - x0 - 30, title, (p["body"][0], p["body"][1] + 2, p["emph"] if p["emph"] is not None else p["body"][2], True)) + 4
        box("title", 0, x0 - 4, y0 - 2, W - 30, y - 2, style=(None, p["body"][1] + 2), tx=x0)
    bx = p.get("body_x") or round(W * 0.06)
    moved_heading = placed("heading") if heading else None
    if len(lv) >= 2 and heading and not moved_heading:
        y = clear(y, lv[0]["text"][1] * ln)
        _mark(pg, lv[0], y)
        y0 = y
        y = wr.put(pg, lv[0]["tx"], y, W - lv[0]["tx"] - 30, heading, lv[0]["text"], line=ln) + 2
        box("heading", 0, lv[0]["gx"] - 4, y0 - 2, W - 30, y - 2, style=lv[0]["text"], tx=lv[0]["tx"])
        L = lv[1]
    elif len(lv) >= 2:
        L = lv[1]
    else:
        L = lv[-1] if lv else {"glyph": "•", "gfont": p["body"][0], "gcolor": p["body"][2], "gsize": p["body"][1],
                               "gx": bx + round(p["body"][1] * 0.6), "tx": bx + round(p["body"][1] * 1.4), "text": p["body"][:3] + (False,)}
        if heading and not moved_heading:                                 # 글머리 단계가 하나뿐이면 소제목은 본문 왼쪽에 굵게 (「Rules:」 같은 줄)
            y0 = y
            y = wr.put(pg, min(bx, L["gx"]), y, W - bx - 30, heading, p["body"][:3] + (True,), line=ln) + 2
            box("heading", 0, min(bx, L["gx"]) - 4, y0 - 2, W - 30, y - 2, style=p["body"], tx=min(bx, L["gx"]))
    seen_head = False
    for i, pt in enumerate(points):
        if placed(f"point:{i}"):
            continue
        if pt.get("head"):                                               # 주제별 소제목 줄 (주제를 둘 이상 고른 자료): 원본의 큰 글머리 모양, 단계가 하나뿐이면 굵게
            HL = lv[0] if len(lv) >= 2 else None
            hs = HL["text"] if HL else p["body"][:3] + (True,)
            hx = HL["tx"] if HL else min(bx, L["gx"])
            text = pt.get("text", "")
            y += 6 if seen_head else 0                                   # 앞 묶음과 조금 띄운다
            h = wr.put(None, hx, y, W - hx - 30, text, hs, line=ln, measure=True) - y
            y = clear(y, h + L["text"][1] * ln)                           # 소제목만 쪽 끝에 홀로 남지 않게 첫 항목 한 줄까지 잰다
            if y + h + L["text"][1] * ln > bottom and y > p["first_y"] + 10:
                pg = new_page()
                y = clear(p["first_y"], h)
            if HL:
                _mark(pg, HL, y)
            y0 = y
            y = wr.put(pg, hx, y, W - hx - 30, text, hs, line=ln) + 2
            box("point", i, (HL["gx"] if HL else hx) - 4, y0 - 2, W - 30, y - 2, style=hs, tx=hx)
            seen_head = True
            continue
        text, keys = pt.get("text", ""), [k for k in (pt.get("keys") or []) if k and k in pt.get("text", "")]
        h = wr.put(None, L["tx"], y, W - L["tx"] - 34, text, L["text"], line=ln, measure=True) - y
        y = clear(y, h)
        for _ in range(3):                                               # 새 쪽에서도 옮긴 것에 밀려 아래를 넘으면 한 쪽 더 (쪽 번호 줄 아래나 쪽 밖에 그려지던 것)
            if y + h <= bottom or y <= p["first_y"] + 10:
                break
            pg = new_page()
            y = clear(p["first_y"], h)
        _mark(pg, L, y)
        y0 = y
        y = wr.put(pg, L["tx"], y, W - L["tx"] - 34, text, L["text"], keys=keys, emph="bold" if p.get("emph_mode") == "bold" else p["emph"], line=ln) + 2
        box("point", i, L["gx"] - 4, y0 - 2, W - 30, y - 2, style=L["text"], tx=L["tx"])
    left = max(20, min(L["gx"], (lv[0]["gx"] if lv else L["gx"])))
    if table and table.get("header") and table.get("rows") and not placed("table"):              # 새로 만든 표: 그 자료의 표 모양으로
        tw = W - left - 34
        y = clear(y, 10 + _table(None, wr, left, 0, tw, table, p, measure=True))
        sc = next((k for k in (1.0, 0.92, 0.85) if y + 10 + _table(None, wr, left, 0, tw, table, p, measure=True, scale=k) <= bottom), None)          # 85%까지만: 70%까지 줄이면 표 글자가 읽기 어려웠다 (11/27)
        if sc is None:                                                    # 조금 줄여도 남은 칸에 안 들어가면 다음 쪽에 원래 크기로
            pg, sc = new_page(), 1.0
            y = clear(p["first_y"], 10 + _table(None, wr, left, 0, tw, table, p, measure=True))          # 새 쪽에서도 글상자·옮긴 것을 피한다 (11/27: 넘어간 표가 새 쪽 맨 위 글상자와 겹쳤다)
            if y > p["first_y"] + 10 and y + 10 + _table(None, wr, left, 0, tw, table, p, measure=True) > bottom:          # 피해 내린 자리가 아래를 넘으면 한 쪽 더
                pg = new_page()
                y = clear(p["first_y"], 10 + _table(None, wr, left, 0, tw, table, p, measure=True))
        t0 = y + 10
        y = _table(pg, wr, left, t0, tw, table, p, scale=sc) + 6
        box("table", 0, left - 2, t0 - 2, left + tw + 2, y - 4)
    if chart and chart.get("labels") and chart.get("series") and not placed("chart"):           # 그래프: 남은 칸이 좁으면 다음 쪽에
        need = max(120, H * 0.24)
        y = clear(y, 10 + need)
        for _ in range(2):                                               # 새 쪽에서도 옮긴 것에 밀리면 한 쪽 더
            if bottom - (y + 10) >= need:
                break
            pg = new_page()
            y = clear(p["first_y"], 10 + need)
        hgt = max(60, min(bottom - (y + 10), H * 0.42))                    # 높이가 0 아래로 내려가 뒤집힌 칸에 그리지 않게
        cw = min(W - left - 34, hgt * 1.9)
        _chart(pg, wr, pymupdf.Rect(left, y + 10, left + cw, y + 10 + hgt), chart, p)
        box("chart", 0, left - 2, y + 8, left + cw + 2, y + 10 + hgt)
        y += 10 + hgt
    emph = "bold" if p.get("emph_mode") == "bold" else p["emph"]
    head_style = lv[0]["text"] if len(lv) >= 2 else p["body"][:3] + (True,)
    mh = moved_heading
    if mh:                                                               # 옮긴 소제목: 1단계 글머리 모양 그대로 그 자리에
        n, r = mh
        pg_ = page_at(n)
        off = (lv[0]["tx"] - lv[0]["gx"]) if len(lv) >= 2 else 0
        if len(lv) >= 2:
            _mark(pg_, lv[0], r.y0)
        y1 = wr.put(pg_, r.x0 + off, r.y0, max(40, r.width - off), heading, head_style, line=ln)
        box("heading", 0, r.x0 - 4, r.y0 - 2, max(r.x1, r.x0 + 40), max(r.y1, y1), page=n, style=head_style, tx=r.x0 + off)
    for i, pt in enumerate(points):                                      # 옮긴 항목: 2단계 글머리 모양 그대로 그 자리에
        mv = placed(f"point:{i}")
        if not mv:
            continue
        n, r = mv
        pg_ = page_at(n)
        off = L["tx"] - L["gx"]
        _mark(pg_, L, r.y0)
        keys = [k for k in (pt.get("keys") or []) if k and k in pt.get("text", "")]
        y1 = wr.put(pg_, r.x0 + off, r.y0, max(40, r.width - off), pt.get("text", ""), L["text"], keys=keys, emph=emph, line=ln)
        box("point", i, r.x0 - 4, r.y0 - 2, max(r.x1, r.x0 + 40), max(r.y1, y1), page=n, style=L["text"], tx=r.x0 + off)
    mt = placed("table") if table and table.get("header") and table.get("rows") else None
    if mt:                                                               # 옮긴 표: 그 폭에 맞춰, 높이가 넘치면 글자를 줄여(70%까지)
        n, r = mt
        pg_ = page_at(n)
        sc = next((k for k in (1.0, 0.9, 0.8, 0.7) if _table(None, wr, r.x0, r.y0, r.width, table, p, measure=True, scale=k) <= r.y1 + 2), 0.7)
        y1 = _table(pg_, wr, r.x0, r.y0, r.width, table, p, scale=sc)
        box("table", 0, r.x0 - 2, r.y0 - 2, r.x1 + 2, max(r.y1, y1), page=n)
    mc = placed("chart") if chart and chart.get("labels") and chart.get("series") else None
    if mc:                                                               # 옮긴 그래프: 그 사각형 안에
        n, r = mc
        _chart(page_at(n), wr, r, chart, p)
        box("chart", 0, r.x0 - 2, r.y0 - 2, r.x1 + 2, r.y1 + 2, page=n)
    for j, tb in enumerate(textboxes or []):                             # 교수자가 더한 글상자: 본문 모양으로
        v = placed(f"box:{j}") if f"box:{j}" in layout else None
        if v is None:
            layout[f"box:{j}"] = {"page": tb.get("page", 0), "rect": tb.get("rect") or [0.1, 0.4, 0.6, 0.5]}
            v = placed(f"box:{j}")
        if not v or not str(tb.get("text") or "").strip():
            continue
        n, r = v
        y1 = wr.put(page_at(n), r.x0, r.y0, max(40, r.width), str(tb["text"]), L["text"][:3] + (False,), line=ln)
        box("box", j, r.x0 - 4, r.y0 - 2, max(r.x1, r.x0 + 40), max(r.y1, y1), page=n, style=L["text"], tx=r.x0)
    if figure_page:
        clip = clip_of(doc, figure_page)
        if clip is not None:
            room = pymupdf.Rect(max(20, L["gx"] - 40), y + 10, W - 30, bottom)
            if room.height < clip.height * 0.45:                          # 남은 칸이 좁으면 다음 쪽에 크게
                pg = new_page()
                room = pymupdf.Rect(max(20, L["gx"] - 40), clear(p["first_y"], clip.height * 0.45), W - 30, bottom)
            s = min(room.width / clip.width, room.height / clip.height, 1.5)          # 작은 그림은 조금 키운다(벡터라 흐려지지 않는다)
            w, h = clip.width * s, clip.height * s
            dst = pymupdf.Rect(room.x0 + (room.width - w) / 2, room.y0, room.x0 + (room.width + w) / 2, room.y0 + h)
            pg.show_pdf_page(dst, doc, figure_page - 1, clip=clip)
            cap = words["fig"].format(figure_page)
            wr.put(pg, dst.x1 - wr.width(cap, gray), dst.y1 + 3, 120, cap, gray)
    try:
        out.subset_fonts()                                               # 쓴 글자만 넣는다 (글꼴을 통째로 넣는 것보다 작고 빠르다)
    except Exception:
        pass
    global LAST_ISSUES
    LAST_ISSUES = list(wr.issues)
    data = out.tobytes(deflate=True, garbage=3)
    out.close()
    tpl.close()
    return data, where
