"""보충 자료를 그 과목 강의자료와 같은 모양의 PDF로 만든다 (ADR-0043 보강).
교수님들은 보충 자료를 그 주차 칸에 PDF로 올리고(「…보충 자료」, 「…정리본(3주차 수업 추가 자료)」, 「추가 강의안」, 11/25 SNOWBOARD 강좌 5곳 조사), 대개 본 강의안과 같은 틀이다.
그래서 이 강의의 쪽 이미지들로 틀을 찾는다:
- 쪽마다 바뀌는 화소 = 제목·본문·쪽 번호, 늘 같은 화소 = 틀(배경, 제목 띠, 장 이름, 로고). 자료마다 모양이 달라도(제목 띠, 왼쪽 위 절 번호 칸) 같은 방법으로 찾는다.
- 본문이 가장 적은 보통 쪽 하나를 바탕으로, 제목·쪽 번호 자리는 「쪽마다 가장 흔한 색」으로, 본문 칸은 판 색으로 지운다.
- 제목의 색·크기·정렬(가운데/왼쪽)과 본문 글자색은 그 자료의 실제 쪽에서 잰다.
- 글꼴은 확장에 든 Pretendard(OFL)를 PDF에 넣는다. 쪽 이미지가 없으면 흰 바탕의 단순한 판."""
import io
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageFilter

from . import config, slides

FONT_DIR = config.ROOT / "extension" / "fonts"
_fonts: dict[str, Path] = {}
PAGE_W = 720.0                     # PDF 쪽 폭(pt). 높이는 강의자료 쪽의 비율을 따른다
AW, AH = 800, 600                  # 틀을 찾을 때 쓰는 크기 (화면비는 원본을 따라 다시 정한다)
VARY = 14.0                        # 쪽 사이 표준편차가 이보다 크면 「바뀌는 화소」


PLAIN_OFF = ("calt", "clig", "dlig", "liga")          # 글자 정보가 빠지는 문맥 대체·합자: 숫자·대문자 사이의 「-」「:」「=」를 다른 글리프로 바꾼다


def _font(weight: str, plain: bool = False) -> Path:
    """Pretendard woff2 → otf (한 번만, data/cache에).
    plain=True: 문맥 대체·합자(PLAIN_OFF)를 끄고 줄바꿈 없는 공백(U+00A0)을 cmap에서 뺀 판. PDF에서 복사·검색할 글자가 보이는 글자와 같게 된다
    (켜 둔 판은 「K-IFRS」의 붙임표가 「㏄」처럼, 띄어쓰기가 U+00A0로 나와 「K-IFRS」「리스 회계」를 찾지 못했다, 11/27 점검). 모양은 같다."""
    key = weight + ("-plain" if plain else "")
    if key not in _fonts:
        out = config.ROOT / "data" / "cache" / f"Pretendard-{key}.otf"
        if not out.exists():
            from fontTools.ttLib import TTFont
            out.parent.mkdir(parents=True, exist_ok=True)
            f = TTFont(str(FONT_DIR / f"Pretendard-{weight}.woff2"))
            f.flavor = None
            if plain:
                for r in f["GSUB"].table.FeatureList.FeatureRecord:
                    if r.FeatureTag in PLAIN_OFF:
                        r.Feature.LookupListIndex, r.Feature.LookupCount = [], 0
                for t in f["cmap"].tables:
                    if t.isUnicode():
                        t.cmap.pop(0xA0, None)
            tmp = out.with_suffix(".tmp")
            f.save(str(tmp))
            tmp.replace(out)                                                   # 다른 요청이 반쯤 쓴 파일을 읽지 않게
        _fonts[key] = out
    return _fonts[key]


def _runs(mask_1d, min_len=2, gap=6):
    """참인 구간들 [(시작, 끝)] (짧은 틈은 잇는다)."""
    idx = np.where(mask_1d)[0]
    if not len(idx):
        return []
    out, s, p = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - p > gap:
            if p - s + 1 >= min_len:
                out.append((int(s), int(p) + 1))
            s = i
        p = i
    if p - s + 1 >= min_len:
        out.append((int(s), int(p) + 1))
    return out


def _bbox(mask):
    ys, xs = np.where(mask)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else None


NAME = re.compile(r"^(?:Prof\.?\s*)?[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,2}$|^[가-힣]{3}$|^[가-힣]{2,4}\s*교수님?$|^\S+@\S+\.\S+$")      # 사람 이름 꼴: 영문 이름, 한글 세 글자, 「○○ 교수」, 이메일


def frame_names(video_id: str, page_index: int, size: tuple[int, int]) -> list[tuple[float, float, float, float]]:
    """강의자료 틀(머리·바닥 띠)에 쪽마다 같은 자리에 찍힌 사람 이름의 자리 (쪽 그림 화소). 보충 자료는 그 틀을 그대로 쓰므로 교수님 이름이 따라 나왔다.
    원본 PDF의 글자 정보로 찾는다(원본이 없거나 그림뿐이면 빈 목록). 쪽 번호·과목 이름처럼 이름 꼴이 아닌 글자는 그대로 둔다."""
    from . import supplement                                                    # supplement가 이 모듈을 쓰므로 여기서 부른다
    try:
        src = supplement.source_pdf(video_id)
        doc = pymupdf.open(src) if src else None
    except Exception:
        return []
    if doc is None or page_index >= doc.page_count:
        return []

    def band(page):                                                             # 머리·바닥 띠의 글자 (본문은 보지 않는다)
        h = page.rect.height
        for b in page.get_text("dict")["blocks"]:
            for line in b.get("lines", []):
                for sp in line["spans"]:
                    t = sp["text"].strip()
                    if t and (sp["bbox"][3] < h * 0.15 or sp["bbox"][1] > h * 0.85):
                        yield t, sp["bbox"]
    seen = Counter(t for page in doc for t in {t for t, _ in band(page)})
    steady = max(2, doc.page_count // 2)                                         # 절반 넘는 쪽에 있으면 틀의 글자
    page = doc[page_index]
    kx, ky = size[0] / page.rect.width, size[1] / page.rect.height
    return [(b[0] * kx, b[1] * ky, b[2] * kx, b[3] * ky) for t, b in band(page) if seen[t] >= steady and NAME.match(t)]


def template(video_id: str) -> dict | None:
    """{image, size, title: 비율 상자, body: 비율 상자, colors, align, title_px}. 쪽 이미지가 2장 미만이면 None."""
    paths = [slides.page_image_path(video_id, i) for i in range(1, slides.page_count(video_id) + 1)]
    paths = [p for p in paths if p]
    if len(paths) < 2:
        return None
    W, H = Image.open(paths[0]).size
    ah = int(AW * H / W)
    st = np.stack([np.asarray(Image.open(p).convert("RGB").resize((AW, ah))) for p in paths]).astype(np.int16)
    vary = st.std(axis=0).mean(axis=-1) > VARY
    # 쪽마다 가장 흔한 색: 밝기를 16칸으로 나눠 가장 많은 칸의 평균색 (중앙값은 여러 쪽에 겹치는 글자가 흐릿하게 남았다)
    lum = (st.mean(axis=-1) // 16).astype(np.int8)
    counts = np.stack([(lum == b).sum(axis=0) for b in range(16)])
    best = counts.argmax(axis=0)
    pick = (lum == best[None])
    mode = (st * pick[..., None]).sum(axis=0) / np.maximum(pick.sum(axis=0), 1)[..., None]
    rows = _runs(vary.mean(axis=1) > 0.015)
    if not rows:
        return None
    title_r = rows[0] if rows[0][0] < ah * 0.25 and rows[0][1] < ah * 0.32 else None
    foot_rs = [r for r in rows if r[0] > ah * 0.85]
    body_y0 = title_r[1] if title_r else int(ah * 0.12)
    body_y1 = foot_rs[0][0] if foot_rs else ah
    body_rows = [r for r in rows if r[0] >= body_y0 - 2 and r[1] <= body_y1 + 2 and r is not title_r]
    if body_rows:
        body_y0, body_y1 = min(body_y0, body_rows[0][0]), max(r[1] for r in body_rows)
    cols = _runs(vary[body_y0:body_y1].mean(axis=0) > 0.01, gap=20)
    bx0, bx1 = (cols[0][0], cols[-1][1]) if cols else (int(AW * 0.05), int(AW * 0.95))
    title_box = _bbox(vary[title_r[0]:title_r[1]]) if title_r else None
    if title_box:
        title_box = (title_box[0], title_box[1] + title_r[0], title_box[2], title_box[3] + title_r[0])
    foot_boxes = [b for b in (_bbox(vary[r[0]:r[1]]) for r in foot_rs) if b]
    foot_boxes = [(b[0], b[1] + r[0], b[2], b[3] + r[0]) for b, r in zip(foot_boxes, foot_rs)]
    # 바탕 쪽: 틀이 보통 쪽과 같고(제목 쪽·표지 제외) 본문이 가장 적은 쪽
    frame = ~vary
    fdiff = np.array([np.abs(p - mode)[frame].mean() for p in st])
    ok = np.where(fdiff <= np.percentile(fdiff, 40))[0]
    ink = [np.abs(st[i, body_y0:body_y1, bx0:bx1] - mode[body_y0:body_y1, bx0:bx1]).mean() for i in ok]
    base = int(ok[int(np.argmin(ink))])
    img = np.asarray(Image.open(paths[base]).convert("RGB")).copy()
    sx, sy = W / AW, H / ah
    big_mode = np.asarray(Image.fromarray(mode.astype(np.uint8)).resize((W, H), Image.BILINEAR)).astype(np.int16)
    # 아래쪽 띠의 작은 바뀌는 부분(쪽 번호 등)은 기준을 낮춰 따로 찾는다
    bottom = int(ah * 0.88)
    for r in _runs(vary[bottom:].mean(axis=1) > 0.002, min_len=1, gap=3):
        for c in _runs(vary[bottom + r[0]:bottom + r[1]].any(axis=0), min_len=1, gap=10):
            foot_boxes.append((c[0], bottom + r[0], c[1], bottom + r[1]))
    # 제목: 쪽마다 제목 상자의 글자 중 가장 높은 줄(큰 제목)과 그 줄의 가장 넓은 글자 덩어리(절 번호 칸의 숫자는 뺀다). 그 위의 작은 줄은 절 이름 자리
    title_color, align, line, label_line = (40, 90, 160), "left", None, None
    if title_box:
        tx0, ty0, tx1, ty1 = title_box
        tb = st[:, ty0:ty1, tx0:tx1]
        tink = np.abs(tb - mode[ty0:ty1, tx0:tx1][None]).max(axis=-1) > 60
        mains, labels, main_px = [], [], []
        for k, t in enumerate(tink):
            rr = _runs(t.any(axis=1), min_len=2, gap=2)
            if not rr:
                continue
            m = max(rr, key=lambda r: r[1] - r[0])
            cc = _runs(t[m[0]:m[1]].any(axis=0), min_len=2, gap=25)
            c = max(cc, key=lambda r: r[1] - r[0]) if cc else (0, tx1 - tx0)
            mains.append((m[0], m[1], c[0], c[1]))
            main_px.append(tb[k, m[0]:m[1], c[0]:c[1]][t[m[0]:m[1], c[0]:c[1]]])
            above = [r for r in rr if r[1] <= m[0] and (r[1] - r[0]) < (m[1] - m[0]) * 0.8]
            if above:
                labels.append(above[-1])
        if mains:
            ys0, ys1, xs0, xs1 = (float(np.median([x[i] for x in mains])) for i in range(4))
            lefts = np.array([x[2] for x in mains]) / (tx1 - tx0)
            cxs = (np.array([x[2] for x in mains]) + np.array([x[3] for x in mains])) / 2 / (tx1 - tx0)
            align = "center" if lefts.std() > 0.06 and abs(np.median(cxs) - 0.5) < 0.08 else "left"
            line = ((tx0 + xs0) * sx, (ty0 + ys0) * sy, tx1 * sx, (ty0 + ys1) * sy) if align == "left" else (tx0 * sx, (ty0 + ys0) * sy, tx1 * sx, (ty0 + ys1) * sy)
            px = np.concatenate(main_px) if main_px else np.zeros((0, 3))
            colored = px[(px.max(axis=1) - px.min(axis=1) > 20) & (px.max(axis=1) < 235)] if len(px) else px      # 색이 있는 획만 (번진 밝은 화소 빼고)
            src = colored if len(colored) > 20 else px
            if len(src):
                title_color = tuple(int(x) for x in np.percentile(src, 35, axis=0))           # 획 가운데의 진한 색 쪽으로
            if len(labels) >= len(mains) * 0.5:
                l0, l1 = (float(np.median([x[i] for x in labels])) for i in range(2))
                label_line = ((tx0 + xs0) * sx, (ty0 + l0) * sy, tx1 * sx, (ty0 + l1) * sy)

    def erase(bx, strokes=(), text_h=None):
        """bx 안에서 쪽마다 바뀌는 글자(가장 흔한 색과 다른 화소)와, strokes 상자 안의 모든 글자 획을 둘레 색으로 메운다. 틀의 모양(띠, 칸, 밑줄)은 건드리지 않는다."""
        x0, y0 = max(0, int((bx[0] - 3) * sx)), max(0, int((bx[1] - 3) * sy))
        x1, y1 = min(W, int((bx[2] + 3) * sx)), min(H, int((bx[3] + 3) * sy))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        reg = img[y0:y1, x0:x1].astype(np.int16)
        small = Image.fromarray(img[y0:y1, x0:x1]).resize((max(1, (x1 - x0) // 2), max(1, (y1 - y0) // 2)))
        k = max(3, int((text_h or (y1 - y0)) * 0.9 / 2) | 1)                  # 글자 높이쯤: 굵은 획도 지우고 둘레(띠·판)는 그대로
        bgest = np.asarray(small.filter(ImageFilter.MedianFilter(min(k, 31))).resize((x1 - x0, y1 - y0), Image.BILINEAR)).astype(np.int16)
        mask = np.abs(reg - big_mode[y0:y1, x0:x1]).max(axis=-1) > 60
        for sbx in strokes:
            if sbx is None:
                continue
            a0, b0 = max(x0, int(sbx[0])) - x0, max(y0, int(sbx[1])) - y0
            a1, b1 = min(x1, int(sbx[2])) - x0, min(y1, int(sbx[3])) - y0
            if a1 > a0 and b1 > b0:
                mask[b0:b1, a0:a1] |= np.abs(reg[b0:b1, a0:a1] - bgest[b0:b1, a0:a1]).max(axis=-1) > 40
        mask = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
        reg[mask] = bgest[mask]
        img[y0:y1, x0:x1] = reg.astype(np.uint8)
    grow = lambda r, px, py: (r[0] - px, r[1] - py, r[2] + px, r[3] + py) if r else None          # noqa: E731
    if title_box:
        lead = (title_box[0] * sx, title_box[1] * sy, line[0], title_box[3] * sy) if line and align == "left" and line[0] > title_box[0] * sx + 8 else None      # 제목 앞(절 번호 칸의 숫자)
        erase(title_box, (grow(line, 12, 4), grow(label_line, 8, 3), lead), text_h=(line[3] - line[1]) if line else None)
    for fb in foot_boxes:                                                       # 쪽 번호: 「11/29」의 「/29」처럼 늘 같은 뒷부분까지 오른쪽으로 넓혀 지운다
        h_ = (fb[3] - fb[1]) * sy
        erase(fb, ((fb[0] * sx - h_, fb[1] * sy, fb[2] * sx + h_ * 4, fb[3] * sy),), text_h=h_)
    for nb in frame_names(video_id, base, (W, H)):                              # 틀에 찍힌 교수님 이름은 지운다 (보충 자료를 화면·영상에 보일 때 실명이 나오지 않게)
        h_ = nb[3] - nb[1]
        erase((nb[0] / sx, nb[1] / sy, nb[2] / sx, nb[3] / sy), (grow(nb, h_ * 0.3, h_ * 0.2),), text_h=h_)
    Y0, Y1, X0, X1 = int(body_y0 * sy), int(body_y1 * sy), int(bx0 * sx), int(bx1 * sx)
    panel = tuple(int(x) for x in np.median(img[Y0:Y1, X0:X1].reshape(-1, 3), axis=0))       # 바탕 쪽의 실제 판 색 (가장 흔한 색은 JPEG 번짐으로 회색이 됐다)
    vbig = np.asarray(Image.fromarray((vary * 255).astype(np.uint8)).resize((W, H), Image.NEAREST).filter(ImageFilter.MaxFilter(9))) > 0
    fill = np.zeros((H, W), bool)
    own = np.abs(img.astype(np.int16) - big_mode).max(axis=-1) > 12           # 바탕 쪽 자신의 글자 (제목 띠처럼 늘 같은 바탕은 건드리지 않는다)
    own = np.asarray(Image.fromarray((own * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
    fill[Y0:Y1, X0:X1] = vbig[Y0:Y1, X0:X1] & own[Y0:Y1, X0:X1]                # 본문 칸에서 바탕 쪽의 글자만 판 색으로 (밑줄 같은 늘 같은 선은 남긴다)
    img[fill] = panel
    bink = np.abs(st[:, body_y0:body_y1, bx0:bx1] - mode[body_y0:body_y1, bx0:bx1][None]).max(axis=-1) > 90
    body_color = tuple(int(x) for x in np.median(st[:, body_y0:body_y1, bx0:bx1][bink], axis=0)) if bink.any() else (30, 34, 44)
    rel = lambda bx: tuple(v / (W if i % 2 == 0 else H) for i, v in enumerate(bx)) if bx else None          # noqa: E731
    return {"image": Image.fromarray(img), "size": (W, H), "line": rel(line), "label": rel(label_line),
            "title": rel((title_box[0] * sx, title_box[1] * sy, title_box[2] * sx, title_box[3] * sy)) if title_box else None,
            "body": (X0 / W, Y0 / H, X1 / W, Y1 / H), "colors": {"title": title_color, "body": body_color, "panel": panel},
            "align": align, "from_page": base + 1}


def _rgb(c):
    return tuple(x / 255 for x in c)


def render(video_id: str, title: str, points: list[dict], *, label: str = "보충 자료", boxes: bool = False):
    """보충 자료 PDF (쪽이 넘치면 같은 틀로 이어 쓴다). boxes=True면 (PDF, 제목·항목의 자리 목록): 교수자 시트가 미리 보기를 눌러 고칠 수 있게."""
    where = []
    t = template(video_id)
    page_h = PAGE_W * t["size"][1] / t["size"][0] if t else PAGE_W * 0.75
    doc = pymupdf.open()
    reg, bold = str(_font("Regular")), str(_font("Bold"))
    tc = _rgb(t["colors"]["title"]) if t else (0.15, 0.35, 0.65)
    bc = _rgb(t["colors"]["body"]) if t else (0.12, 0.14, 0.18)
    sub = tuple(min(1.0, x * 0.55 + 0.45) for x in tc)
    if t:
        buf = io.BytesIO()
        t["image"].save(buf, "JPEG", quality=90)
        bg = buf.getvalue()
        b = t["body"]
        body = pymupdf.Rect(b[0] * PAGE_W, b[1] * page_h, b[2] * PAGE_W, b[3] * page_h)
        to_pt = lambda bx: pymupdf.Rect(*(v * (PAGE_W if i % 2 == 0 else page_h) for i, v in enumerate(bx)))          # noqa: E731
        tb = to_pt(t["line"]) if t["line"] else pymupdf.Rect(body.x0, 20, body.x1, body.y0 - 6)
        tsize = max(13.0, min(34.0, tb.height * 1.05))
        align = 1 if t["align"] == "center" else 0
        lb = to_pt(t["label"]) if t["label"] else None
    else:
        body = pymupdf.Rect(48, 96, PAGE_W - 48, page_h - 36)
        tb, tsize, align, lb = pymupdf.Rect(48, 50, PAGE_W - 48, 72), 22.0, 0, None

    def new_page():
        pg = doc.new_page(width=PAGE_W, height=page_h)
        if t:
            pg.insert_image(pg.rect, stream=bg)
        pg.insert_font(fontname="pr", fontfile=reg)
        pg.insert_font(fontname="pb", fontfile=bold)
        box = pymupdf.Rect(tb.x0, tb.y0 - tsize * 0.32, tb.x1 if align == 0 else tb.x1, tb.y0 + tsize * 1.6)
        pg.insert_textbox(box, title, fontname="pb", fontsize=tsize, color=tc, align=align)
        where.append({"kind": "title", "i": 0, "page": len(doc) - 1, "rect": [round(box.x0 / PAGE_W, 4), round(box.y0 / page_h, 4), round(box.x1 / PAGE_W, 4), round(min(box.y1, box.y0 + tsize * 1.4) / page_h, 4)],
                      "fs": round(tsize / PAGE_W, 5), "tx": round(box.x0 / PAGE_W, 4)})          # 글꼴 크기·글 시작 x: 제자리 편집 칸이 그림의 글과 같은 크기로
        if lb is not None:                                                     # 절 이름 자리에 「보충 자료」
            ls = max(8.0, lb.height * 1.05)
            pg.insert_textbox(pymupdf.Rect(lb.x0, lb.y0 - ls * 0.32, lb.x1, lb.y0 + ls * 1.6), label, fontname="pr", fontsize=ls, color=sub)
        return pg

    inner = pymupdf.Rect(body.x0 + 10, body.y0 + 12, body.x1 - 10, body.y1 - 6)
    items = [(p["text"], "" if p.get("head") or boxes else " · ".join(s for s in (p.get("sources") or []) if "쪽" in s), i) for i, p in enumerate(points) if p.get("text")]          # 교수자 미리 보기(boxes)에는 「강의안 N쪽」 줄을 쓰지 않는다: 항목에 마우스를 올리면 같은 근거가 뜬다 (11/28 하은 님: 중복). 올리는 PDF에는 쓴다
    heads = {i for i, p in enumerate(points) if p.get("head")}                 # 주제별 소제목 줄          # 강의 시점(「강의 12:30」)은 자료에 쓰지 않는다: 강의안 쪽만 (피드백 3차)
    size = 15.0
    while size > 10.5 and not _fits(inner, [(t, s_) for t, s_, _ in items], size, reg):
        size -= 0.5
    pg = new_page()
    y = inner.y0
    if lb is None:                                                             # 절 이름 자리가 없는 자료는 본문 맨 위에
        pg.insert_textbox(pymupdf.Rect(inner.x0, inner.y0, inner.x1, inner.y0 + size * 1.6), label, fontname="pb", fontsize=size * 0.8, color=sub)
        y += size * 1.7
    for text, src, idx in items:
        th = _height(inner.width - 18, text, size, reg)
        need = th + (size * 0.95 if src else 0) + size * 0.7
        if y + need > inner.y1 and y > inner.y0 + size * 2:
            pg, y = new_page(), inner.y0
        if idx in heads:                                                     # 소제목: 글머리 없이 굵게, 제목 색으로
            pg.insert_textbox(pymupdf.Rect(inner.x0, y, inner.x1, y + th + size), text, fontname="pb", fontsize=size, color=tc, lineheight=1.45)
        else:
            pg.draw_rect(pymupdf.Rect(inner.x0, y + size * 0.42, inner.x0 + size * 0.4, y + size * 0.82), color=tc, fill=tc)
            pg.insert_textbox(pymupdf.Rect(inner.x0 + 18, y, inner.x1, y + th + size), text, fontname="pr", fontsize=size, color=bc, lineheight=1.45)
        y += th
        if src:
            pg.insert_textbox(pymupdf.Rect(inner.x0 + 18, y, inner.x1, y + size * 1.4), f"강의안 {src}",
                              fontname="pr", fontsize=size * 0.72, color=(0.5, 0.53, 0.58))
            y += size * 0.95
        where.append({"kind": "point", "i": idx, "page": len(doc) - 1, "rect": [round((inner.x0 - 4) / PAGE_W, 4), round((y - th - (size * 0.95 if src else 0) - 2) / page_h, 4), round(inner.x1 / PAGE_W, 4), round(y / page_h, 4)],
                      "fs": round(size / PAGE_W, 5), "tx": round((inner.x0 if idx in heads else inner.x0 + 18) / PAGE_W, 4)})
        y += size * 0.7
    try:
        doc.subset_fonts()                                                     # 쓴 글자만 넣는다 (글꼴 통째로면 2MB가 넘었다)
    except Exception:
        pass
    out = doc.tobytes(deflate=True, garbage=3)
    doc.close()
    return (out, where) if boxes else out


def _height(width: float, text: str, size: float, fontfile: str) -> float:
    font = pymupdf.Font(fontfile=fontfile)
    lines, cur = 1, 0.0
    for ch in text:
        w = font.text_length(ch, fontsize=size)
        if cur + w > width:
            lines, cur = lines + 1, w
        else:
            cur += w
    return lines * size * 1.45


def _fits(body, items, size, fontfile) -> bool:
    total = size * 1.7 + sum(_height(body.width - 18, t, size, fontfile) + (size * 0.95 if s else 0) + size * 0.7 for t, s in items)
    return total <= body.height


def preview_pngs(pdf: bytes, width: int = 800, start: int = 0, limit: int = 3) -> list[bytes]:
    """PDF 앞쪽 몇 쪽의 그림(PNG)."""
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    out = []
    for p in list(doc)[start:start + limit]:
        z = width / p.rect.width
        out.append(p.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False).tobytes("png"))
    doc.close()
    return out
