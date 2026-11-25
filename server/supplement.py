"""보충 자료 (순환 둘째 단계, ADR-0043): 교수자가 「많이 나온 주제」 하나를 골라 누르면 그 주제의 보충 자료 초안을 만들고, 고쳐서 올리면 다음 강의를 여는 학생에게 보인다.
- 초안은 누를 때만 만든다(모델 한 번). 미리 만들어 두지 않는다: 아무도 안 보는 초안에 크레딧을 쓰지 않으려고(ADR-0030).
- 재료는 그 주제의 대표 질문으로 찾은 이 강의의 근거(강의자료 쪽, 교수님 설명)뿐이다. AI가 지식을 보태지 않는다. 항목마다 근거 번호를 달고, 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다(verify.trim, spec 5.6①).
- 올린 것만 학생에게 간다(교수자가 고른 것만). 그 과목 강의자료와 같은 틀의 PDF로 만든다(supplement_pdf.py): 교수님들이 보충 자료를 주차 칸에 PDF로 올리는 방식(11/25 조사). 기존 자료를 고치지 않는 부록이다. AI 답의 근거로는 쓰지 않는다."""
import json
import re
import time

from . import config, corpus, gateway, insights, slides, supplement_pdf, verify
from .retrieve import retrieve

PDF_DIR = config.DATA_DIR / "supplements"             # 올린 보충 자료 PDF: data/supplements/<번호>.pdf. 쪽 이미지는 강의자료 보기와 같은 곳(data/slides/sup-<번호>/)

MAX_POINTS = 5
EVIDENCE = 5
SYSTEM = ("너는 대학 강의의 교수자를 돕는다. 학생들이 아래 [주제]에서 많이 헷갈려 했다. 이 강의의 [근거]만 써서 학생에게 나눠 줄 짧은 보충 자료를 만든다. "
          'JSON 한 개만 낸다: {"title": "제목", "points": [{"text": "한두 문장", "src": [근거 번호]}]}. '
          "points는 3~5개: 핵심 정의 → 왜 그런지·조건 → 헷갈리기 쉬운 점 순서. 강의자료의 용어와 표기를 그대로 쓴다. "
          "근거에 없는 내용, 숫자, 영문 낱말, 새 예제는 쓰지 않는다. 각 항목에 그 내용이 나온 근거 번호를 단다. 말투는 평서형(~다). JSON 밖의 글은 쓰지 않는다.")


def _where(h: dict) -> str:
    if h["kind"] == "slide":
        return f"{h['page']}쪽"
    s = int(h["start"])
    return f"{s // 60}:{s % 60:02d}"


def draft(video_id: str, label: str, *, embedder=None, llm=None, db_path=None) -> dict:
    """이 영상의 주제(label) 하나의 보충 자료 초안 {label, title, points: [{text, sources}], dropped}. 주제가 없으면 LookupError."""
    data = insights.cached(video_id, db_path, stale_ok=True) or insights.insights(video_id, db_path=db_path)
    cluster = next((c for c in data.get("clusters") or [] if c.get("label") == label), None)
    if cluster is None:
        raise LookupError(label)
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise LookupError(video_id)
    chunks, mat = loaded
    qv = (embedder or gateway.embed)([cluster["representative"]])[0]
    hits = sorted(retrieve(chunks, mat, qv, float(cluster.get("t_median") or 0))["hits"], key=lambda h: -h["score"])[:EVIDENCE]
    ev = "\n".join(f"[{i}] ({_where(h)}) {h['text'][:700]}" for i, h in enumerate(hits, 1))
    asked = "\n".join(f"- {q}" for q in [cluster["representative"], *(cluster.get("examples") or [])][:5])
    user = f"[주제] {label}\n[학생 질문]\n{asked}\n\n[근거]\n{ev}"
    raw = (llm or (lambda m: gateway.chat(m, max_tokens=900, model=config.INSIGHT_MODEL)))(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
    m = re.search(r"\{.*\}", raw or "", re.S)
    gen = json.loads(m.group(0)) if m else {}
    points, dropped = [], []
    for p in (gen.get("points") or [])[:MAX_POINTS]:
        text = str((p or {}).get("text", "")).strip()
        src = [int(n) for n in (p or {}).get("src", []) if str(n).isdigit() and 1 <= int(n) <= len(hits)]
        text, bad = verify.trim(text, hits, label)                    # 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다
        dropped += bad
        if text:
            points.append({"text": text, "sources": sorted({_where(hits[n - 1]) for n in src})})
    if not points:
        raise ValueError("초안을 만들지 못했어요")
    return {"label": label, "title": str(gen.get("title") or label).strip()[:80], "points": points, "dropped": dropped}


def slide_id(video_id: str, sid: int) -> str:
    """쪽 이미지 폴더 이름. 영상 번호를 넣는다: 시험 DB와 실제 DB의 보충 자료 번호가 같아도 파일이 겹치지 않게."""
    return f"sup-{video_id}-{sid}"


def pdf_path(video_id: str, sid: int):
    return PDF_DIR / f"{video_id}-{sid}.pdf"


def preview(video_id: str, title: str, points: list[dict]) -> bytes:
    """교수자 화면의 미리 보기: PDF 첫 쪽 그림(PNG)."""
    return supplement_pdf.preview_png(supplement_pdf.render(video_id, title, points))


def save(video_id: str, label: str, title: str, points: list[dict], db_path=None) -> int:
    """교수자가 고친 보충 자료를 올린다(같은 주제는 바꿔 쓴다). 그 과목 강의자료와 같은 틀의 PDF와 쪽 이미지도 만든다. 번호."""
    body = json.dumps([{"text": p["text"], "sources": list(p.get("sources") or [])} for p in points], ensure_ascii=False)
    with corpus.connect(db_path) as con:
        old = [r[0] for r in con.execute("SELECT id FROM supplements WHERE video_id=? AND label=?", (video_id, label)).fetchall()]          # 바꿔 쓰는 옛 자료의 파일은 지운다
        con.execute("DELETE FROM supplements WHERE video_id=? AND label=?", (video_id, label))
        cur = con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES (?,?,?,?,?)",
                          (video_id, label, title, body, time.strftime("%Y-%m-%d")))
        sid = cur.lastrowid
    for o in old:
        _drop_files(video_id, o)
    pdf = supplement_pdf.render(video_id, title, points)
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path(video_id, sid).write_bytes(pdf)
    slides.save_page_images(str(pdf_path(video_id, sid)), slide_id(video_id, sid))
    return sid


def _drop_files(video_id: str, sid: int) -> None:
    import shutil
    pdf_path(video_id, sid).unlink(missing_ok=True)
    shutil.rmtree(slides.IMAGE_DIR / slide_id(video_id, sid), ignore_errors=True)


def items(video_id: str, db_path=None) -> list[dict]:
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, label, title, body, created FROM supplements WHERE video_id=? ORDER BY id", (video_id,)).fetchall()
    return [{"id": r[0], "label": r[1], "title": r[2], "points": json.loads(r[3]), "created": r[4],
             "slide_id": slide_id(video_id, r[0]), "pages": slides.page_count(slide_id(video_id, r[0]))} for r in rows]


def remove(sid: int, db_path=None) -> bool:
    s = published(sid, db_path)
    if s is None:
        return False
    with corpus.connect(db_path) as con:
        con.execute("DELETE FROM supplements WHERE id=?", (sid,))
    _drop_files(s["video_id"], sid)
    return True


def for_course(course: str, db_path=None) -> list[dict]:
    """강좌에 올린 보충 자료 [{id, video_id, week, title}] (강좌 페이지가 그 주차 칸에 PDF 항목으로 보인다). 제목과 주차만 준다."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT s.id, s.video_id, v.week, s.title FROM supplements s JOIN videos v ON v.id = s.video_id "
                           "WHERE v.course=? AND v.week IS NOT NULL ORDER BY v.week, s.id", (course,)).fetchall()
    return [{"id": r[0], "video_id": r[1], "week": r[2], "title": r[3]} for r in rows]


def published(sid: int, db_path=None) -> dict | None:
    with corpus.connect(db_path) as con:
        r = con.execute("SELECT id, video_id, title FROM supplements WHERE id=?", (sid,)).fetchone()
    return {"id": r[0], "video_id": r[1], "title": r[2]} if r else None
