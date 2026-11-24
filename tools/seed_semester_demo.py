"""시연용: 한 강좌의 학기 전체를 가상 데이터로 채운다 (교수자 화면의 영상별 피드백과 학기말 리포트가 한두 주만 보이지 않게).
실제 학생의 질문이 아니다(공고 8항). 질문은 synthetic=1이고 화면에 「가상 데이터」 배지가 뜬다.

하는 일 (영상마다):
1. 강좌 페이지에서 읽은 실제 영상(번호, 주차, 이름)을 서버에 등록한다(강좌·주차 정보).
2. 그 영상에 강의자료가 아직 없으면, 학생이 영상 페이지를 열 때 확장이 하는 것처럼 같은 강좌의 맞는 PDF를 붙인다:
   이름의 「N장」이 같은 PDF → (과제 풀이 영상이면 과제 풀이 강의안) → 같은 주차의 본 강의자료. 맞는 PDF가 없으면 붙이지 않고 건너뛴다(지어내지 않는다).
   과제 풀이·해설 영상(이름에 「과제」「풀이」「해설」)은 실제 강의가 아니라서 넣지 않는다.
3. 질문이 아직 없는 영상에만 그 자료로 가상 질문을 만든다(server/demo_seed.py와 같은 방식, 모델 호출 영상당 한 번). 주차마다 질문 수를 다르게 한다.
같은 입력이면 같은 결과다(이미 자료나 질문이 있는 영상은 건드리지 않는다).

사용: python -X utf8 -m tools.seed_semester_demo <강좌번호> <영상목록.json>
      영상목록.json = [["영상번호", 주차, "영상 이름"], ...]  (강좌 페이지에서 읽은 것)"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import re
import shutil
import sys

from server import config, corpus, demo_seed

SLIDE_DIR = config.DATA_DIR / "slides"
SIDE_WORDS = ("과제", "풀이", "정리본", "문제", "추가")          # 본 강의자료가 아닌 PDF의 이름 단서


def course_pdfs(course: str) -> list[dict]:
    with corpus.connect() as con:
        rows = con.execute("SELECT v.id, v.title, v.week, (SELECT COUNT(*) FROM chunks c WHERE c.video_id = v.id AND c.kind = 'slide') "
                           "FROM videos v WHERE v.course = ? AND v.id LIKE 'pdf-%'", (course,)).fetchall()
    return [{"id": r[0], "title": r[1] or "", "week": r[2], "pages": r[3]} for r in rows if r[3]]


def pick_pdf(title: str, week, pdfs: list[dict]):
    """영상에 맞는 강의자료 PDF (확장의 짝 맞추기처럼 이름 단서가 먼저, 같은 주차가 다음). 맞는 것이 없으면 None."""
    side = lambda p: any(w in p["title"] for w in SIDE_WORDS)
    homework = "과제" in title
    m = re.search(r"(\d+)장", title)
    if m:
        same = [p for p in pdfs if re.match(rf"\s*{m.group(1)}장", p["title"])]
        pref = [p for p in same if side(p) == homework] or same
        if pref:
            return max(pref, key=lambda p: p["pages"])
    for word in re.findall(r"[a-z_]{6,}", title.lower()):                     # 영어 단원명 (알고리즘: dynamic_programming 등)
        same = [p for p in pdfs if word in p["title"].lower() and not side(p)]
        if same:
            return max(same, key=lambda p: p["pages"])
    named = [p for p in pdfs if not side(p) and any(w in title for w in re.findall(r"[가-힣]{3,}", p["title"]))]      # 자료 이름의 낱말이 영상 이름에 있다 (「18장 주당이익」 ↔ 「3절 희석주당이익」)
    if named:
        return max(named, key=lambda p: p["pages"])
    week_pdfs = [p for p in pdfs if p["week"] == week]
    main = [p for p in week_pdfs if side(p) == homework] or ([] if homework else [p for p in week_pdfs if not side(p)])
    if main:
        return max(main, key=lambda p: p["pages"])
    for p in week_pdfs:                                                       # 같은 주차에 보조 자료(정리본, 추가 예제)만 있으면 그 자료가 가리키는 장의 본 강의자료 (「14장 … 정리본」 → 「14장 자본」, 「예제 15-6」 → 「15장 …」)
        c = re.search(r"(\d+)장", p["title"]) or re.search(r"(\d+)-\d+", p["title"])
        chap = [q for q in pdfs if c and re.match(rf"\s*{c.group(1)}장", q["title"]) and not side(q)]
        if chap:
            return max(chap, key=lambda q: q["pages"])
    return None


def attach(video_id: str, pdf: dict) -> int:
    """PDF의 쪽(글, 벡터)과 쪽 화면을 영상의 강의자료로 붙인다."""
    with corpus.connect() as con:
        rows = con.execute("SELECT page, text, embedding FROM chunks WHERE video_id = ? AND kind = 'slide' ORDER BY page", (pdf["id"],)).fetchall()
        con.executemany("INSERT INTO chunks(video_id, kind, start, end, page, text, embedding) VALUES (?, 'slide', NULL, NULL, ?, ?, ?)",
                        [(video_id, p, t, e) for p, t, e in rows])
    src, dst = SLIDE_DIR / pdf["id"], SLIDE_DIR / video_id
    if src.is_dir() and not dst.exists():
        shutil.copytree(src, dst)
    return len(rows)


def has(video_id: str, sql: str) -> bool:
    with corpus.connect() as con:
        return con.execute(sql, (video_id,)).fetchone() is not None


def questions_for(week, i: int) -> int:
    """주차마다 다른 질문 수: 학기 초는 적고, 어려운 단원과 시험 전 주에 몰린다(그럴듯한 모양). 같은 입력이면 같은 값."""
    base = 12 + ((week or 1) * 7) % 11
    return base + (6 if (week or 0) in (7, 8, 13) else 0) - (4 if i % 3 == 2 else 0)


def main(course: str, listing: str) -> None:
    items = json.loads(open(listing, encoding="utf-8").read())
    pdfs = course_pdfs(course)
    print(f"강좌 {course}: 영상 {len(items)}개, 강의자료 PDF {len(pdfs)}개")
    for i, (vid, week, title) in enumerate(items):
        if not vid or not re.match(r"^[A-Za-z0-9_-]{1,64}$", vid):
            continue
        if re.search(r"과제|풀이|해설", title):                                   # 과제 풀이·해설 영상은 실제 강의가 아니라서 넣지 않는다
            print(f"  {week}주 {title[:28]}: 풀이·해설 영상이라 건너뜀")
            continue
        corpus.set_meta(vid, course=course, week=week, title=title, overwrite=True)
        if not has(vid, "SELECT 1 FROM chunks WHERE video_id = ? LIMIT 1"):
            pdf = pick_pdf(title, week, pdfs)
            if not pdf:
                print(f"  {week}주 {title[:28]}: 맞는 강의자료가 없어 건너뜀")
                continue
            print(f"  {week}주 {title[:28]}: 강의자료 「{pdf['title'][:20]}」 {attach(vid, pdf)}쪽")
        if has(vid, "SELECT 1 FROM questions WHERE video_id = ? LIMIT 1"):
            print(f"  {week}주 {title[:28]}: 질문이 이미 있어 그대로")
            continue
        n = demo_seed.generate(vid, n=questions_for(week, i), seed=1000 + i)
        print(f"  {week}주 {title[:28]}: 가상 질문 {n}개")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
