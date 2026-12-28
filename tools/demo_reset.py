"""시연용: 강좌를 「시나리오 시작 상태」로 되돌린다. 시연을 한 번 돌리면(리허설 포함) 실제로 친 질문, 강좌 홈 운영 문의, 고쳐 올린 보충 자료와
시연자의 열람·북마크가 남아 리포트와 「학기 전체」의 숫자에 섞이고, 돌릴 때마다 늘어난다. 이 도구는 그 흔적만 지우고 보충 자료를 적어 둔 상태로 되돌린다.
가상 데이터(synthetic=1인 질문·전달·확인 필요)는 건드리지 않는다. 가상 데이터를 만드는 것은 tools/seed_semester_demo.py와 tools/seed_loop_demo.py다.

적어 두기(--save): 지금 이 강좌에 올라 있는 보충 자료(내용, 본 학생·북마크·관련 질문, 근거 조각, PDF와 쪽 이미지)를 data/demo_baseline/<강좌>/에 둔다.
                  --drop 번호…를 주면 그 보충 자료(리허설 때 만든 것)는 먼저 내리고 나머지를 적는다.
되돌리기: ① 가상이 아닌 질문(강의에서 친 것, 강좌 홈에서 친 것과 운영 문의 개수)과 그 이어 질문, 가상이 아닌 「Q&A에 남긴 질문」·「확인 필요」를 지운다.
          ② 보충 자료를 적어 둔 것으로 되돌린다: 적어 둔 뒤에 생긴 보충 자료는 내리고, 고쳐 올린 것은 적어 둔 내용·반응·파일로 바꾼다.
          ③ 리포트·제안·학기 전체의 저장된 글이 없는 강의를 다시 채운다(모델 호출: 강의 하나에 약 1크레딧, 이미 있으면 0. --no-warm이면 건너뛴다).
          시청 구간 기록(watch_bins)과 교수님 Q&A 답변은 건드리지 않는다.
--apply 없이 실행하면 무엇이 바뀌는지만 보여 준다. --apply는 먼저 DB를 data/snowmate.before-demo-reset-<월일-시분초>.db로 백업한다.
서버가 켜져 있어도 되지만, 되돌린 뒤에는 서버를 다시 켠다(서버가 기억해 둔 집계가 남아 있을 수 있다).
시연 녹화(tools/demo_record.py)는 보충 자료를 만드는 장면 앞에서 take_down으로 그 강의의 자료를 내리고, 올린 뒤 lend_reactions로 가상 반응을 붙인다. 둘 다 되돌리기가 되돌린다.

사용: python -X utf8 -m tools.demo_reset <강좌번호> --save [--drop 16 17] [--apply]
      python -X utf8 -m tools.demo_reset <강좌번호>              (미리 보기)
      python -X utf8 -m tools.demo_reset <강좌번호> --apply [--no-warm]
      python -X utf8 -m tools.demo_reset <강좌번호> --apply --take-down <영상번호>   (현장 시연: 되돌린 뒤 그 강의의 보충 자료를 내려 「만들기」로 시작)
      python -X utf8 -m tools.demo_reset <강좌번호> --apply --take-down all          (이 강좌의 보충 자료를 모두 내려, 학생 화면에 「보충」 표시가 하나도 없이 시작)
--take-down은 한 번 주면 적어 둔 시작 상태 옆(take_down.txt)에 남아, 그 뒤의 되돌리기가 모두 따른다. 없애려면 --take-down none.
현장에서는 명령 없이 툴바 팝업의 「처음 상태로」가 같은 일을 한다(서버의 POST /demo/reset → reset_all, 서버를 다시 켤 필요가 없다)."""
import argparse
import contextlib
import io
import os
import shutil
import sqlite3
import time
from pathlib import Path

from server import config, corpus, slides, supplement

BASE = config.DATA_DIR / "demo_baseline"
SUP_TABLES = ("supplement_views", "supplement_saves", "supplement_questions", "supplement_chunks")


def base_dir(course: str) -> Path:
    return BASE / course


def course_videos(con, course: str) -> list[str]:
    return [r[0] for r in con.execute("SELECT id FROM videos WHERE course=? ORDER BY week, id", (course,))]


def course_sups(con, course: str) -> list[tuple]:
    return con.execute("SELECT s.id, s.video_id, s.title, s.label FROM supplements s JOIN videos v ON v.id = s.video_id WHERE v.course=? ORDER BY s.id", (course,)).fetchall()


def backup(rolling: bool = False) -> Path:
    """rolling: 팝업의 「처음 상태로」는 한 파일(…before-demo-reset-latest.db)을 덮어쓴다. 누를 때마다 DB 크기(약 105MB)의 새 파일이 생겨 부스에서 하루 종일 누르면 디스크가 찼다."""
    stamp, n = time.strftime("%m%d-%H%M%S"), 0
    dst = config.DB_PATH.with_name(f"{config.DB_PATH.stem}.before-demo-reset-{'latest' if rolling else stamp}.db")
    if rolling:
        tmp = dst.with_name(dst.name + ".tmp")          # 다 쓴 뒤에 바꿔 놓는다 (쓰다 멈춰도 앞의 백업이 남는다)
        tmp.unlink(missing_ok=True)
        src, out = sqlite3.connect(config.DB_PATH), sqlite3.connect(tmp)
        src.backup(out)
        out.close()
        src.close()
        os.replace(tmp, dst)
        return dst
    while dst.exists():                                    # 앞선 백업을 덮어쓰지 않는다 (적어 두기와 되돌리기를 잇달아 돌릴 때)
        n += 1
        dst = config.DB_PATH.with_name(f"{config.DB_PATH.stem}.before-demo-reset-{stamp}-{n}.db")
    src, out = sqlite3.connect(config.DB_PATH), sqlite3.connect(dst)
    src.backup(out)                                        # WAL에 든 것까지 한 파일로
    out.close()
    src.close()
    return dst


def counts(con, sid: int) -> str:
    v, s, q = (con.execute(f"SELECT COUNT(*) FROM {t} WHERE sid=?", (sid,)).fetchone()[0] for t in SUP_TABLES[:3])
    return f"본 학생 {v} · 북마크 {s} · 관련 질문 {q}"


def save(course: str, drop: list[int], apply: bool) -> None:
    with corpus.connect() as con:
        sups = course_sups(con, course)
        own = {r[0] for r in sups}
        bad = [d for d in drop if d not in own]
        if bad:
            raise SystemExit(f"이 강좌의 보충 자료가 아닙니다: {bad}")
        for sid, vid, title, label in sups:
            print(f"  {'내림' if sid in drop else '적음'} #{sid} 「{title}」 ({label}) · {counts(con, sid)}")
    if not apply:
        print("미리 보기입니다. 실제로 하려면 --apply")
        return
    if drop:
        print("백업:", backup())
        for sid in drop:
            supplement.remove(sid)
    d = base_dir(course)
    shutil.rmtree(d, ignore_errors=True)
    (d / "files").mkdir(parents=True)
    keep = [r for r in sups if r[0] not in drop]
    ids = ",".join(str(r[0]) for r in keep) or "NULL"
    out = sqlite3.connect(d / "baseline.db")
    out.execute("ATTACH DATABASE ? AS live", (str(config.DB_PATH),))
    out.execute(f"CREATE TABLE supplements AS SELECT * FROM live.supplements WHERE id IN ({ids})")
    for t in SUP_TABLES:
        out.execute(f"CREATE TABLE {t} AS SELECT * FROM live.{t} WHERE sid IN ({ids})")
    out.commit()
    out.close()
    for sid, vid, _, _ in keep:
        if supplement.pdf_path(vid, sid).exists():
            shutil.copy2(supplement.pdf_path(vid, sid), d / "files" / supplement.pdf_path(vid, sid).name)
        img = slides.IMAGE_DIR / supplement.slide_id(vid, sid)
        if img.exists():
            shutil.copytree(img, d / "files" / img.name)
    print(f"적어 두었습니다: 보충 자료 {len(keep)}개 → {d}")


def leftovers(con, course: str) -> dict:
    """되돌리기가 지울 것 (가상이 아닌 것만)."""
    vids = course_videos(con, course)
    qs = ",".join("?" * len(vids)) or "NULL"
    home = corpus.COURSE_PREFIX + course
    return {
        "lecture": con.execute(f"SELECT q.id, v.title, q.text, q.day FROM questions q JOIN videos v ON v.id = q.video_id WHERE q.synthetic=0 AND q.video_id IN ({qs}) ORDER BY q.id", vids).fetchall(),
        "home": con.execute("SELECT id, text, day FROM questions WHERE synthetic=0 AND video_id=? ORDER BY id", (home,)).fetchall(),
        "forwards": con.execute(f"SELECT id, text, day FROM forwards WHERE synthetic=0 AND video_id IN ({qs}) ORDER BY id", vids).fetchall(),
        "reviews": con.execute(f"SELECT id, question, day FROM reviews WHERE synthetic=0 AND video_id IN ({qs}) ORDER BY id", vids).fetchall(),
    }


def sup_changes(con, course: str) -> tuple[list, list, list]:
    """(적어 둔 뒤에 생겨 내릴 것, 적어 둔 것과 달라 되돌릴 것, 그대로인 것). 적어 둔 것이 없으면 SystemExit."""
    path = base_dir(course) / "baseline.db"
    if not path.exists():
        raise SystemExit(f"적어 둔 시작 상태가 없습니다. 먼저: python -X utf8 -m tools.demo_reset {course} --save")
    base = sqlite3.connect(path)
    want = {r[0]: r for r in base.execute("SELECT id, video_id, label, title, body, created, synthetic FROM supplements")}
    extra, changed, same = [], [], []
    now = {r[0]: r for r in con.execute("SELECT s.id, s.video_id, s.label, s.title, s.body, s.created, s.synthetic FROM supplements s JOIN videos v ON v.id = s.video_id WHERE v.course=?", (course,))}
    for sid, r in now.items():
        if sid not in want:
            extra.append((sid, r[3]))
    for sid, r in want.items():
        diff = []
        if sid not in now:
            diff.append("내려감")
        elif tuple(now[sid]) != tuple(r):
            diff.append("내용이 바뀜")
        for t in SUP_TABLES[:3]:
            a = base.execute(f"SELECT COUNT(*) FROM {t} WHERE sid=?", (sid,)).fetchone()[0]
            b = con.execute(f"SELECT COUNT(*) FROM {t} WHERE sid=?", (sid,)).fetchone()[0]
            if a != b:
                diff.append(f"{ {'supplement_views': '본 학생', 'supplement_saves': '북마크', 'supplement_questions': '관련 질문'}[t]} {b} → {a}")
        files = base_dir(course) / "files"                                     # 줄은 그대로인데 PDF·쪽 그림만 사라진 것 (12/09: 11주차(2) 보충 자료 카드가 비어 나왔다)
        if sid in now and ((files / supplement.pdf_path(r[1], sid).name).exists() and not supplement.pdf_path(r[1], sid).exists()
                           or (files / supplement.slide_id(r[1], sid)).exists() and not (slides.IMAGE_DIR / supplement.slide_id(r[1], sid)).exists()):
            diff.append("파일이 없음")
        (changed if diff else same).append((sid, r[3], diff))
    base.close()
    return extra, changed, same


def restore_sups(course: str, extra: list, changed: list) -> None:
    for sid, _ in extra:
        supplement.remove(sid)
    d = base_dir(course)
    ids = [sid for sid, _, _ in changed]
    if not ids:
        return
    with corpus.connect() as con:
        con.execute("ATTACH DATABASE ? AS base", (str(d / "baseline.db"),))
        for sid in ids:
            old = con.execute("SELECT video_id FROM supplements WHERE id=?", (sid,)).fetchone()
            con.execute("DELETE FROM supplements WHERE id=?", (sid,))
            for t in SUP_TABLES:
                con.execute(f"DELETE FROM {t} WHERE sid=?", (sid,))
            vid = con.execute("SELECT video_id FROM base.supplements WHERE id=?", (sid,)).fetchone()[0]
            con.execute("DELETE FROM supplements WHERE video_id=?", (vid,))            # 강의 하나에 보충 자료 하나
            con.execute("INSERT INTO supplements SELECT * FROM base.supplements WHERE id=?", (sid,))
            for t in SUP_TABLES:
                con.execute(f"INSERT INTO {t} SELECT * FROM base.{t} WHERE sid=?", (sid,))
            if old and old[0] != vid:
                supplement._drop_files(old[0], sid)
        con.commit()
        con.execute("DETACH DATABASE base")
    for sid in ids:
        with corpus.connect() as con:
            vid = con.execute("SELECT video_id FROM supplements WHERE id=?", (sid,)).fetchone()[0]
        pdf = d / "files" / supplement.pdf_path(vid, sid).name
        if pdf.exists():
            supplement.PDF_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pdf, supplement.pdf_path(vid, sid))
        img = d / "files" / supplement.slide_id(vid, sid)
        if img.exists():
            dst = slides.IMAGE_DIR / img.name
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(img, dst)


def base_sup(course: str, video_id: str) -> int | None:
    """적어 둔 시작 상태에서 이 강의의 보충 자료 번호 (적어 둔 것이 없으면 None)."""
    path = base_dir(course) / "baseline.db"
    if not path.exists():
        return None
    base = sqlite3.connect(path)
    try:
        row = base.execute("SELECT id FROM supplements WHERE video_id=?", (video_id,)).fetchone()
    finally:
        base.close()
    return row[0] if row else None


def staged(course: str) -> str | None:
    """되돌린 뒤 보충 자료를 내려 둘 강의 (--take-down으로 정해 둔 것, 없으면 None)."""
    path = base_dir(course) / "take_down.txt"
    return (path.read_text(encoding="utf-8").strip() or None) if path.exists() else None


def reset_all() -> dict:
    """서버가 부른다(POST /demo/reset): 시작 상태를 적어 둔 강좌를 모두 되돌린다. 적어 둔 것은 서비스 DB의 것이라 다른 DB(시험)에서는 아무것도 하지 않는다."""
    if config.DB_PATH.resolve() != (config.DATA_DIR / "snowmate.db").resolve() or not BASE.exists():
        return {"courses": 0}
    done = [d.name for d in sorted(BASE.iterdir()) if (d / "baseline.db").exists()]
    for course in done:
        with contextlib.redirect_stdout(io.StringIO()):          # 서버 창의 글자판이 한글을 못 찍어도 멈추지 않게
            reset(course, True, True, rolling=True)
    return {"courses": len(done)}


def take_down(course: str, video_id: str) -> int | None:
    """시연 녹화용 (tools/demo_record.py): 이 강의에 올린 보충 자료를 내려, 교수자 화면에 「만들기」 제안이 뜨는 상태로 만든다. 내린 번호 (올린 것이 없으면 None).
    적어 둔 시작 상태에 이 강의의 보충 자료가 있을 때만 내린다: 되돌리기(--apply)가 다시 살릴 수 있는 것만 지운다."""
    with corpus.connect() as con:
        row = con.execute("SELECT id FROM supplements WHERE video_id=? ORDER BY id", (video_id,)).fetchone()
    if row is None:
        return None
    if base_sup(course, video_id) is None:
        raise SystemExit(f"이 강의의 보충 자료가 적어 둔 시작 상태에 없어 내리지 않았습니다. 먼저: python -X utf8 -m tools.demo_reset {course} --save --apply")
    supplement.remove(row[0])
    return row[0]


def lend_reactions(course: str, video_id: str) -> dict:
    """시연 녹화용: 이 강의에 방금 올린 보충 자료에, 적어 둔 시작 상태의 그 강의 보충 자료에 있던 가상 반응(본 학생·북마크, 가상 질문과의 「관련 질문」)을 붙인다.
    방금 올린 자료는 반응이 0이라 「분석 보기」가 비어 보인다. 시작 상태가 보여 주던 가상 학급의 반응을 그대로 쓰고(synthetic=1, 시연 모드를 끄면 안 보인다),
    날짜는 오늘(올린 날)로 적는다. 붙어 있는 수 {views, saves, related} (붙일 것이 없으면 빈 dict). 되돌리기가 새 자료와 함께 지운다."""
    old = base_sup(course, video_id)
    with corpus.connect() as con:
        row = con.execute("SELECT id FROM supplements WHERE video_id=? ORDER BY id", (video_id,)).fetchone()
        if old is None or row is None:
            return {}
        sid, day = row[0], time.strftime("%Y-%m-%d")
        con.execute("ATTACH DATABASE ? AS base", (str(base_dir(course) / "baseline.db"),))
        for t in SUP_TABLES[:2]:
            con.execute(f"INSERT OR IGNORE INTO {t}(sid, viewer, day, synthetic) SELECT ?, viewer, ?, 1 FROM base.{t} WHERE sid=? AND synthetic=1", (sid, day, old))
        con.execute("INSERT OR REPLACE INTO supplement_questions(question_id, sid, score) SELECT b.question_id, ?, b.score FROM base.supplement_questions b "
                    "JOIN questions q ON q.id = b.question_id WHERE b.sid=? AND q.synthetic=1", (sid, old))
        con.commit()
        con.execute("DETACH DATABASE base")
        got = {k: con.execute(f"SELECT COUNT(*) FROM {t} WHERE sid=?", (sid,)).fetchone()[0] for k, t in zip(("views", "saves", "related"), SUP_TABLES[:3])}
    return got


def clean(con, left: dict) -> None:
    qids = [(r[0],) for r in left["lecture"] + left["home"]]
    con.executemany("DELETE FROM followups WHERE question_id=?", qids)
    con.executemany("DELETE FROM supplement_questions WHERE question_id=?", qids)
    con.executemany("DELETE FROM questions WHERE id=? AND synthetic=0", qids)
    con.executemany("DELETE FROM forwards WHERE id=? AND synthetic=0", [(r[0],) for r in left["forwards"]])
    con.executemany("DELETE FROM reviews WHERE id=? AND synthetic=0", [(r[0],) for r in left["reviews"]])


def reset(course: str, apply: bool, warm: bool, down: str | None = None, rolling: bool = False) -> None:
    if down and apply:
        base_dir(course).mkdir(parents=True, exist_ok=True)
        (base_dir(course) / "take_down.txt").write_text("" if down == "none" else down, encoding="utf-8")
    down = staged(course) if down in (None, "none") else down
    with corpus.connect() as con:
        left = leftovers(con, course)
        extra, changed, same = sup_changes(con, course)
    print(f"지울 것 (가상이 아닌 것): 강의에서 친 질문 {len(left['lecture'])} · 강좌 홈 {len(left['home'])} (그중 운영 문의 개수만 {sum(r[1] is None for r in left['home'])}) · "
          f"Q&A에 남긴 질문 {len(left['forwards'])} · 확인 필요 {len(left['reviews'])}")
    for qid, title, text, day in left["lecture"]:
        print(f"    {day} [{title[:14]}] {(text or '')[:50]}")
    print(f"보충 자료: 내릴 것 {len(extra)} · 되돌릴 것 {len(changed)} · 그대로 {len(same)}")
    for sid, title in extra:
        print(f"    내림 #{sid} 「{title}」")
    for sid, title, diff in changed:
        print(f"    되돌림 #{sid} 「{title}」: {', '.join(diff)}")
    if down == "all":
        print("되돌린 뒤 내릴 것: 이 강좌의 보충 자료 모두 (학생 화면에 「보충」 표시가 하나도 없이 시작한다)")
    elif down:
        print(f"되돌린 뒤 내릴 것: 강의 {down}의 보충 자료 #{base_sup(course, down)} (교수자 화면이 「만들기」로 시작한다)")
    if not apply:
        print("미리 보기입니다. 실제로 하려면 --apply")
        return
    print("백업:", backup(rolling))
    with corpus.connect() as con:
        clean(con, left)
    restore_sups(course, extra, changed)
    if down:                                               # 현장 시연: 보충 자료가 없다가 교수자가 만들면 생기는 것을 보인다
        with corpus.connect() as con:
            targets = sorted({r[1] for r in course_sups(con, course)}) if down == "all" else [down]          # all: 학생 화면에 「보충」 표시가 하나도 없이 시작 (12/28)
        for vid in targets:
            print("내림:", vid, take_down(course, vid))
    if warm:
        os.environ.pop("SNOWMATE_NO_WARM", None)
        from server import semester
        t = time.time()
        semester.warm_course(course, wait=True)            # 저장된 글이 있는 강의는 DB만 읽는다
        print(f"리포트·제안·학기 전체를 채웠습니다 ({time.time() - t:.0f}초)")
    print("되돌렸습니다. 서버가 켜져 있으면 다시 켜세요(팝업의 「처음 상태로」로 되돌렸으면 그럴 필요가 없다).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--drop", type=int, nargs="*", default=[])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-warm", action="store_true")
    ap.add_argument("--take-down", metavar="영상번호|all|none", help="되돌린 뒤 이 강의의(all이면 이 강좌 모든) 보충 자료를 내린다 (현장 시연의 시작 상태: 그 강의에 보충 자료가 없다)")
    a = ap.parse_args()
    if a.save:
        save(a.course, a.drop, a.apply)
    else:
        reset(a.course, a.apply, not a.no_warm, a.take_down)


if __name__ == "__main__":
    main()
