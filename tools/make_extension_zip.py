"""팀원에게 줄 설치 묶음(ZIP)을 만든다. 팀원은 처음 한 번 풀어 extension 폴더를 「압축해제된 확장 프로그램 로드」로 열고, 그 뒤로는 「업데이트.bat」만 두 번 누른다.
묶음 (SNOWMATE/):
  extension/            확장 파일 + 교수자 접근 코드(preset.json). manifest.json의 version_name은 "zip"(첫 업데이트에서 main의 커밋으로 바뀐다)
  server/               서버 코드(레포에 올라간 것만) + requirements.txt: 팀원이 자기 PC에서 서버를 켠다
  서버켜기.bat           tools/teammate/서버켜기.bat: 처음 한 번 파이썬 환경·패키지를 만들고 API 키를 물어 .env에 적은 뒤 서버를 켠다(.updater/server.ps1)
  업데이트.bat           tools/teammate/업데이트.bat: GitHub main에서 extension/과 server/를 받아 덮어쓴다(.updater/update.ps1, Windows 기본 PowerShell만 쓴다)
  .updater/update.ps1   tools/teammate/update.ps1
  .updater/server.ps1   tools/teammate/server.ps1
  .updater/config.json  {repo, branch, token}. token은 .env의 TEAMMATE_GITHUB_TOKEN(이 저장소만 읽는 키). 레포에는 없고 이 묶음에만 들어간다
  data/                 --course-data <강좌 번호>를 줄 때만: 그 강좌의 영상·강의자료 조각(교수님 설명 포함), 공지·계획서, 쪽 그림, 자료 원본, 단원 정리 캐시.
                        질문 기록·교수자 집계·보충 자료·게시판 Q&A는 넣지 않는다. 팀원 서버가 빈 DB로 시작하면 영상 페이지를 연 강의의 자료만 갖고, 받아쓴 대본은 없다(facts F173, F174)
  --demo <강좌 번호>     시연용 묶음: 그 강좌 하나를 「시나리오 시작 상태」로 넣는다(가상 질문·전달·확인 필요·시청 기록, 저장된 묶음·리포트·제안·학기 전체, 적어 둔 시작 상태
                        data/demo_baseline/<강좌>/, tools/demo_reset.py). 팀원 PC에서 가상 데이터 스위치가 켜진 채로 시작하고 팝업의 「처음 상태로」가 동작한다.
                        실제로 친 질문과 리허설 흔적은 사본에서 되돌린 뒤 넣는다(이 PC의 DB는 건드리지 않는다). → output/snowmate-demo-kit.zip
서버 키(.env)는 들어가지 않는다: 키는 팀원이 처음 서버를 켤 때 입력한다. 묶음은 팀원에게만 따로 전달한다.
사용: python -X utf8 -m tools.make_extension_zip [--course-data 88240]   → output/snowmate-extension.zip
      python -X utf8 -m tools.make_extension_zip --demo 88240              → output/snowmate-demo-kit.zip"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extension"
TEAM = ROOT / "tools" / "teammate"
OUT = ROOT / "output" / "snowmate-extension.zip"
TOP = "SNOWMATE"


def repo_name() -> str:
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
    return m.group(1) if m else ""


def tracked(folder: str = "extension") -> list[Path]:
    """레포에 올라간 파일만 묶는다: 작업 폴더에 둔 시안 그림 같은 것이 팀원에게 가지 않게 (팀원의 「업데이트.bat」이 받는 것도 main의 extension/·server/다).
    git을 쓸 수 없으면 폴더의 파일 전부."""
    out = subprocess.run(["git", "ls-files", "-z", folder], cwd=ROOT, capture_output=True).stdout.decode("utf-8", "replace").split(chr(0))
    files = sorted(ROOT / f for f in out if f and (ROOT / f).is_file())
    return files or sorted(p for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts)


KEEP_TABLES = {"videos", "chunks", "meta", "course_docs", "ai_cache", "sqlite_sequence"}       # 나머지 표(질문·전달·판정·집계·보충 자료·게시판 Q&A)는 비운다


def course_data(courses: list[str], db: Path, tmp: Path) -> tuple[Path, list[str]]:
    """강좌의 데이터만 남긴 DB 사본과 그 영상 id 목록. 사본은 sqlite backup으로 떠서(서버가 켜져 있어도 일관된 상태) 지운 뒤 VACUUM한다."""
    out = tmp / "snowmate.db"
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(out)
    src.backup(dst)
    src.close()
    marks = ",".join("?" * len(courses))
    ids = [r[0] for r in dst.execute(f"SELECT id FROM videos WHERE course IN ({marks})", courses)]
    dst.execute("CREATE TEMP TABLE keep(id TEXT PRIMARY KEY)")
    dst.executemany("INSERT INTO keep VALUES (?)", [(i,) for i in ids])
    for (t,) in dst.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        if t not in KEEP_TABLES:
            dst.execute(f'DELETE FROM "{t}"')
    dst.execute("DELETE FROM videos WHERE id NOT IN (SELECT id FROM keep)")
    dst.execute("DELETE FROM chunks WHERE video_id NOT IN (SELECT id FROM keep)")
    dst.execute(f"DELETE FROM course_docs WHERE course NOT IN ({marks})", courses)
    dst.execute("DELETE FROM meta WHERE key != 'embed_model'")                           # 나머지 meta는 비운 표(자주 묻는 질문)에 딸린 값이다
    learn = [r[0] for r in dst.execute("SELECT key FROM ai_cache WHERE key LIKE 'learn:%'")]
    keep_cache = {k for k in learn if any(f":{i}:" in k for i in ids)}                    # 단원 정리·챕터·요약: 팀원 키로 다시 만들지 않게. 대본이 바뀐 강의의 것은 키(청크 버전)가 달라 쓰이지 않는다
    drop = [(k,) for (k,) in dst.execute("SELECT key FROM ai_cache").fetchall() if k not in keep_cache]
    dst.executemany("DELETE FROM ai_cache WHERE key = ?", drop)
    dst.commit()
    dst.execute("VACUUM")
    dst.close()
    return out, ids


DEMO_TABLES = {"questions": "video_id", "forwards": "video_id", "reviews": "video_id", "feedback": "video_id", "faq": "video_id", "watch_bins": "video_id",
               "prof_answers": "video_id", "qa_items": "video_id"}          # 시연 묶음이 그 강좌 것만 남기는 표 (강좌 홈 질문은 video_id가 course-<강좌>)


def demo_prune(con, course: str, keep_keys: set[str] | None = None) -> list[str]:
    """DB 사본에 그 강좌의 시연 데이터만 남긴다. 가상이 아닌 질문·전달·확인 필요는 지운다(되돌리기가 이미 지웠어야 하지만 한 번 더).
    keep_keys가 있으면 저장분(ai_cache)을 그 키와 이 강좌 영상의 학습 저장분(learn:)만 남긴다. 영상 id 목록을 준다."""
    ids = [r[0] for r in con.execute("SELECT id FROM videos WHERE course=?", (course,))]
    con.execute("CREATE TEMP TABLE IF NOT EXISTS keep(id TEXT PRIMARY KEY)")
    con.execute("DELETE FROM keep")
    con.executemany("INSERT INTO keep VALUES (?)", [(i,) for i in ids + [f"course-{course}"]])
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for t, col in DEMO_TABLES.items():
        if t in tables:
            con.execute(f'DELETE FROM "{t}" WHERE {col} IS NULL OR {col} NOT IN (SELECT id FROM keep)')
    for t in ("questions", "forwards", "reviews"):
        con.execute(f'DELETE FROM "{t}" WHERE synthetic=0')
    con.execute("DELETE FROM followups WHERE question_id NOT IN (SELECT id FROM questions)")
    for t in tables - set(DEMO_TABLES) - {"videos", "chunks", "meta", "course_docs", "ai_cache", "sqlite_sequence", "followups", "qvecs"}:
        con.execute(f'DELETE FROM "{t}"')                                     # 보충 자료(시작 상태는 모두 내린 상태다. 적어 둔 것은 demo_baseline에 있다), 대기 중인 수집 등
    con.execute("DELETE FROM videos WHERE id NOT IN (SELECT id FROM keep)")
    con.execute("DELETE FROM chunks WHERE video_id NOT IN (SELECT id FROM keep)")
    con.execute("DELETE FROM course_docs WHERE course != ?", (course,))
    con.execute("DELETE FROM meta WHERE key != 'embed_model' AND NOT (key LIKE 'faq_basis:%' AND substr(key, 11) IN (SELECT id FROM keep))")
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('show_demo', '1')")          # 가상 데이터 스위치를 켠 채로 시작 (서버켜기.bat의 DEMO_SEED=0은 가상 질문을 새로 만들지 않게 할 뿐이다)
    if keep_keys is not None:
        drop = [(k,) for (k,) in con.execute("SELECT key FROM ai_cache").fetchall()
                if k not in keep_keys and not (k.startswith("learn:") and any(f":{i}:" in k for i in ids))]
        con.executemany("DELETE FROM ai_cache WHERE key = ?", drop)
    return ids


def demo_data(course: str, db: Path, tmp: Path) -> tuple[Path, list[str], dict]:
    """시연 묶음의 data/: 서버 사본(stage)을 만들어 그 안에서 되돌리기(tools.demo_reset)를 돌리고, 강좌만 남기고, 모델을 막은 채 화면을 불러 읽힌 저장분만 남긴다.
    (stage/data, 영상 id, 점검 결과 {lectures, miss})를 준다. miss가 비어 있지 않으면 팀원 PC에서 그 화면이 모델을 부른다."""
    stage = tmp / "stage"
    for f in tracked("server") + [ROOT / "tools" / "demo_reset.py", ROOT / "tools" / "demo_kit_check.py"]:
        dst = stage / f.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
    (stage / "data").mkdir()
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(stage / "data" / "snowmate.db")
    src.backup(dst)
    src.close()
    dst.close()
    base = db.parent / "demo_baseline" / course
    if base.exists():
        shutil.copytree(base, stage / "data" / "demo_baseline" / course)
    env = {**os.environ, "PYTHONUTF8": "1", "SNOWMATE_NO_WARM": "1", "DB_PATH": ""}
    env.pop("DB_PATH")

    def run(*args):
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", *args], cwd=stage, env=env, capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise SystemExit(f"{args}: {r.stderr[-800:]}")
        return r.stdout
    if base.exists():
        run("tools.demo_reset", course, "--apply", "--no-warm")
    for f in (stage / "data").glob("snowmate.before-*"):
        f.unlink()
    with sqlite3.connect(stage / "data" / "snowmate.db") as con:
        demo_prune(con, course)
    seen = json.loads(run("tools.demo_kit_check", course).strip().splitlines()[-1])
    con = sqlite3.connect(stage / "data" / "snowmate.db")
    ids = demo_prune(con, course, set(seen["keys"]))
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.execute("VACUUM")
    con.close()
    check = json.loads(run("tools.demo_kit_check", course).strip().splitlines()[-1])
    for f in list((stage / "data").glob("snowmate.db-*")) + list((stage / "data").glob("snowmate.before-*")):
        f.unlink()
    return stage / "data", ids, {"lectures": check["lectures"], "miss": check["miss"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--course-data", action="append", default=[], metavar="강좌번호", help="이 강좌의 데이터를 data/로 넣는다 (여러 번 줄 수 있다)")
    ap.add_argument("--demo", metavar="강좌번호", help="시연용 묶음: 이 강좌를 시나리오 시작 상태로 넣는다 (output/snowmate-demo-kit.zip)")
    args = ap.parse_args()
    global OUT
    if args.demo:
        OUT = OUT.with_name("snowmate-demo-kit.zip")
    OUT.parent.mkdir(exist_ok=True)
    sys.path.insert(0, str(ROOT))
    from server import config                                               # .env를 읽는다
    code = config.INSTRUCTOR_KEY or config.REMOTE_KEY                      # 터널로 교수자 화면을 열 때의 코드: 받는 사람이 입력하지 않게 한다
    token, repo = os.environ.get("TEAMMATE_GITHUB_TOKEN", "").strip(), repo_name()
    files = tracked()
    manifest = (SRC / "manifest.json").read_text(encoding="utf-8")
    manifest = re.sub(r'("version"\s*:\s*"[^"]*",)', r'\1' + '\n  "version_name": "zip",', manifest, count=1)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        preset = {"key": code, **({"gh": {"repo": repo, "token": token}} if token and repo else {})}          # gh: 확장이 tunnel 브랜치에서 터널 주소를 읽을 곳(demo_launcher가 올린다)
        z.writestr(f"{TOP}/extension/preset.json", json.dumps(preset))
        for p in files:
            arc = f"{TOP}/extension/{p.relative_to(SRC).as_posix()}"
            if p.name == "manifest.json" and p.parent == SRC:
                z.writestr(arc, manifest)
            else:
                z.write(p, arc)
        server = tracked("server")
        for p in server:
            z.write(p, f"{TOP}/{p.relative_to(ROOT).as_posix()}")
        z.write(ROOT / "requirements.txt", f"{TOP}/requirements.txt")
        z.write(TEAM / "서버켜기.bat", f"{TOP}/서버켜기.bat")
        z.write(TEAM / "server.ps1", f"{TOP}/.updater/server.ps1")
        if token and repo:
            z.write(TEAM / "업데이트.bat", f"{TOP}/업데이트.bat")
            z.write(TEAM / "update.ps1", f"{TOP}/.updater/update.ps1")
            z.writestr(f"{TOP}/.updater/config.json", json.dumps({"repo": repo, "branch": "main", "token": token}))
        data_note = ""
        if args.demo:
            tmp = Path(tempfile.mkdtemp())
            try:
                data, ids, check = demo_data(args.demo, config.DB_PATH, tmp)
                for f in sorted(p for p in data.rglob("*") if p.is_file()):
                    z.write(f, f"{TOP}/data/{f.relative_to(data).as_posix()}", compress_type=zipfile.ZIP_DEFLATED if f.suffix == ".db" else zipfile.ZIP_STORED)
                z.write(ROOT / "tools" / "demo_reset.py", f"{TOP}/tools/demo_reset.py")          # 팝업의 「처음 상태로」(POST /demo/reset)가 부른다
                pics = 0
                for vid in ids:
                    for f in sorted((config.DATA_DIR / "slides" / vid).glob("*")) + sorted((config.DATA_DIR / "sources").glob(f"{vid}.*")):
                        if f.is_file():
                            z.write(f, f"{TOP}/{f.relative_to(config.DATA_DIR.parent).as_posix()}", compress_type=zipfile.ZIP_STORED)
                            pics += 1
                with sqlite3.connect(data / "snowmate.db") as con:
                    q = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
                data_note = (f", 시연 데이터 강좌 {args.demo}(영상·자료 {len(ids)}개, 가상 질문 {q}개, 질문 있는 강의 {check['lectures']}개, 파일 {pics}개, "
                             f"모델이 필요한 화면 {len(check['miss'])}개{': ' + ', '.join(check['miss'][:5]) if check['miss'] else ''})")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        elif args.course_data:
            tmp = Path(tempfile.mkdtemp())
            try:
                db, ids = course_data(args.course_data, config.DB_PATH, tmp)
                z.write(db, f"{TOP}/data/snowmate.db")
                pics = 0
                for vid in ids:
                    for f in sorted((config.DATA_DIR / "slides" / vid).glob("*")) + sorted((config.DATA_DIR / "sources").glob(f"{vid}.*")):
                        if f.is_file():
                            z.write(f, f"{TOP}/{f.relative_to(config.DATA_DIR.parent).as_posix()}", compress_type=zipfile.ZIP_STORED)      # 그림·PDF는 이미 압축돼 있다
                            pics += 1
                with sqlite3.connect(db) as con:
                    n = dict(con.execute("SELECT kind, COUNT(*) FROM chunks GROUP BY kind").fetchall())
                data_note = f", 강좌 {','.join(args.course_data)} 데이터(영상·자료 {len(ids)}개, 교수님 설명 조각 {n.get('speech', 0)}·자료 조각 {n.get('slide', 0)}, 파일 {pics}개)"
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    print(f"확장 파일 {len(files)}개(교수자 코드 포함), 서버 파일 {len(server)}개{data_note}, {OUT.stat().st_size / 1e6:.1f}MB → {OUT}")
    print("API 키는 묶음에 없어요. 팀원이 「서버켜기.bat」을 처음 누를 때 입력하니, 키는 따로 전달해 주세요.")
    if not (token and repo):
        print("주의: .env에 TEAMMATE_GITHUB_TOKEN이 없어 「업데이트.bat」을 넣지 않았어요. 이 묶음은 업데이트가 안 되는 예전 방식이에요.")


if __name__ == "__main__":
    main()
