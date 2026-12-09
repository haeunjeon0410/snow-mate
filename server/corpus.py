"""강의 맥락 저장소. 근거는 두 종류다: 교수님 설명(speech, 시간 구간)과 강의자료(slide, 쪽수).
SQLite에 글과 임베딩을 함께 저장한다."""
import hashlib
import json
import re
import sqlite3
import threading
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (id TEXT PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL REFERENCES videos(id),
    kind TEXT NOT NULL CHECK (kind IN ('speech', 'slide')),
    start REAL, end REAL,          -- speech: 시간(초)
    page INTEGER,                  -- slide: 쪽수
    text TEXT NOT NULL, embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_video ON chunks(video_id, kind);
CREATE TABLE IF NOT EXISTS questions (        -- 식별정보 칸이 없다: 이름, 학번, 계정, IP, 시각은 저장하지 않는다
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    t REAL NOT NULL,                          -- 질문한 영상 시점(초)
    text TEXT,                                -- 마스킹을 거친 질문. 마스킹을 못 했으면 비어 있다
    outcome TEXT NOT NULL CHECK (outcome IN ('answered', 'insufficient')),
    top_score REAL,
    day TEXT NOT NULL,                        -- 날짜만
    forwarded INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS questions_video ON questions(video_id, t);
CREATE TABLE IF NOT EXISTS forwards (             -- 학생이 확인하고 [전달]을 누른 질문만. 식별정보 칸이 없다
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    t REAL NOT NULL,
    text TEXT NOT NULL,                       -- 마스킹을 거친 질문
    day TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS forwards_video ON forwards(video_id, t);
CREATE TABLE IF NOT EXISTS ai_cache (key TEXT PRIMARY KEY, value TEXT NOT NULL);      -- 교수자 화면의 AI 계산 결과(집계 묶음, 리포트, 제안, 보충자료). 키에 데이터 버전이 들어 있어 질문이 바뀌면 저절로 새로 만든다
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);           -- 예: embed_model(청크를 어느 모델로 임베딩했는지)
CREATE TABLE IF NOT EXISTS qvecs (h TEXT PRIMARY KEY, v BLOB NOT NULL);                -- 질문 글의 임베딩. 같은 질문은 다시 임베딩하지 않는다
CREATE TABLE IF NOT EXISTS supplements (                -- 교수자가 올린 보충 자료 (주제마다 하나). 다음 강의를 여는 학생에게 보인다 (supplement.py, ADR-0043)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    label TEXT NOT NULL,                      -- 교수자 화면의 주제 이름
    title TEXT NOT NULL,
    body TEXT NOT NULL,                       -- [{text, sources}] JSON
    created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS supplements_video ON supplements(video_id);
CREATE TABLE IF NOT EXISTS supplement_views (           -- 보충 자료를 연 학생 수 (이름 없이 확장 설치 단위, 해시만 저장)
    sid INTEGER NOT NULL,
    viewer TEXT NOT NULL,                     -- 확장 설치마다의 무작위 값을 해시한 것 (사람을 가리키지 않는다)
    day TEXT NOT NULL,
    PRIMARY KEY (sid, viewer)
);
CREATE TABLE IF NOT EXISTS supplement_chunks (          -- 올린 보충 자료의 항목: 답의 근거 「N주차 보충 자료」(ADR-0047). 강의 자료(chunks)와 섞지 않는다
    sid INTEGER NOT NULL,
    part INTEGER NOT NULL,
    video_id TEXT NOT NULL,                   -- 보충 자료를 만든 강의 (주차·강좌는 videos에서)
    text TEXT NOT NULL, embedding BLOB NOT NULL,
    PRIMARY KEY (sid, part)
);
CREATE TABLE IF NOT EXISTS supplement_saves (           -- 보충 자료를 북마크한 학생 수 (본 학생 수와 같은 방식: 설치 단위 해시만)
    sid INTEGER NOT NULL,
    viewer TEXT NOT NULL,
    day TEXT NOT NULL,
    PRIMARY KEY (sid, viewer)
);
CREATE TABLE IF NOT EXISTS supplement_questions (       -- 보충 자료가 근거로 잡힌 질문 (관련 질문). 질문 글은 questions에만 있다
    question_id INTEGER PRIMARY KEY,
    sid INTEGER NOT NULL,
    score REAL NOT NULL
);
"""


_ready: set[str] = set()                   # 스키마와 이주를 끝낸 DB 파일. 질문마다 다시 하지 않는다 (속도)


def _init(con, key: str) -> None:
    con.execute("PRAGMA journal_mode=WAL")            # 받아쓰기 스레드가 쓰는 동안에도 질문이 읽고 쓸 수 있게 (잠김 오류 방지)
    con.executescript(SCHEMA)
    if "slide_hash" not in [r[1] for r in con.execute("PRAGMA table_info(videos)")]:           # 이전 DB 이주: 올린 PDF의 해시 (같은 파일 중복 처리 방지)
        con.execute("ALTER TABLE videos ADD COLUMN slide_hash TEXT")
    if "speech_hash" not in [r[1] for r in con.execute("PRAGMA table_info(videos)")]:        # 이전 DB 이주: 받아쓴 영상 파일의 해시 (같은 파일을 다시 받아쓰는 크레딧 낭비 방지)
        con.execute("ALTER TABLE videos ADD COLUMN speech_hash TEXT")
    for col, typ in (("course", "TEXT"), ("course_title", "TEXT"), ("week", "INTEGER")):     # 이전 DB 이주: 영상이 속한 강좌와 주차 (질문이 다른 주차 내용인지 가리는 데 쓴다)
        if col not in [r[1] for r in con.execute("PRAGMA table_info(videos)")]:
            con.execute(f"ALTER TABLE videos ADD COLUMN {col} {typ}")
    if "synthetic" not in [r[1] for r in con.execute("PRAGMA table_info(questions)")]:       # 이전 DB 이주: 가상 질문 표시 칸
        con.execute("ALTER TABLE questions ADD COLUMN synthetic INTEGER NOT NULL DEFAULT 0")
    for t in ("forwards", "supplement_views", "supplement_saves", "supplements"):              # 이전 DB 이주: 시연 도구가 넣은 가상 전달·열람·북마크·보충 자료 표시 (시연 모드를 끄면 빠진다)
        if "synthetic" not in [r[1] for r in con.execute(f"PRAGMA table_info({t})")]:
            con.execute(f"ALTER TABLE {t} ADD COLUMN synthetic INTEGER NOT NULL DEFAULT 0")
    for col, typ in (("page", "INTEGER"), ("sup", "INTEGER"), ("thread", "TEXT"), ("signals", "TEXT")):          # 이전 DB 이주: 크게 보기의 쪽·보충 자료(C), 대화 줄기 표와 「설명 더 원함」 신호(A-2, 11/26)
        if col not in [r[1] for r in con.execute("PRAGMA table_info(questions)")]:
            con.execute(f"ALTER TABLE questions ADD COLUMN {col} {typ}")
    con.execute("""CREATE TABLE IF NOT EXISTS followups (
        question_id INTEGER NOT NULL, text TEXT, day TEXT NOT NULL)""")          # 직접 친 이어 질문(A-2): 새 질문으로 세지 않고 처음 질문에 붙인다. 가린 글만
    con.execute("CREATE INDEX IF NOT EXISTS followups_q ON followups(question_id)")
    if "thread" not in [r[1] for r in con.execute("PRAGMA table_info(followups)")]:          # 이어 질문 자신의 줄기 표: 그 답의 꼬리 질문 단추도 처음 질문에 붙는다
        con.execute("ALTER TABLE followups ADD COLUMN thread TEXT")
    if "origin" not in [r[1] for r in con.execute("PRAGMA table_info(questions)")]:          # 이전 DB 이주: 질문한 곳(video: 영상, home: 강좌 홈). 강좌 홈 질문은 영상 시점이 없어 시간 그래프에서 뺀다 (ADR-0046)
        con.execute("ALTER TABLE questions ADD COLUMN origin TEXT NOT NULL DEFAULT 'video'")
    con.execute("""CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT NOT NULL, t REAL, question TEXT, answer TEXT, sources TEXT,
        verdicts TEXT, status TEXT NOT NULL, reason TEXT, day TEXT)""")          # 답 판정과 교수자 확인 (T62)
    con.execute("CREATE INDEX IF NOT EXISTS reviews_video ON reviews(video_id, status)")
    if "synthetic" not in [r[1] for r in con.execute("PRAGMA table_info(reviews)")]:          # 이전 DB 이주: 시연 도구가 넣은 가상 「확인 필요」 (시연 모드를 끄면 빠진다)
        con.execute("ALTER TABLE reviews ADD COLUMN synthetic INTEGER NOT NULL DEFAULT 0")
    if con.execute("SELECT 1 FROM reviews WHERE reason='student' LIMIT 1").fetchone():              # 학생의 👍👎 기능을 없앴다(11/22): 그때 올라온 「확인 필요」 항목을 지운다 (feedback 표는 남아 있어도 쓰지 않는다). 지울 것이 있을 때만 쓰기를 건다
        con.execute("DELETE FROM reviews WHERE reason='student'")
    con.execute("""CREATE TABLE IF NOT EXISTS prof_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT NOT NULL, course TEXT, forward_id INTEGER, question TEXT NOT NULL, answer TEXT NOT NULL, qvec BLOB NOT NULL, day TEXT NOT NULL)""")          # 교수자가 적은 답: 같은 강좌의 같은 뜻 질문에 「교수님 답변」으로 나간다 (R19)
    con.execute("CREATE INDEX IF NOT EXISTS prof_answers_course ON prof_answers(course)")
    if "source" not in [r[1] for r in con.execute("PRAGMA table_info(prof_answers)")]:                     # 이전 DB 이주: 답이 어디서 왔나 (dashboard: 교수자 화면에서 적음, board: Q&A 게시판에서 가져옴)
        con.execute("ALTER TABLE prof_answers ADD COLUMN source TEXT NOT NULL DEFAULT 'dashboard'")
    if "avec" not in [r[1] for r in con.execute("PRAGMA table_info(prof_answers)")]:                       # 이전 DB 이주: 「질문 + 답」 전체의 임베딩(게시판에서 가져온 답을 AI의 근거로 찾을 때 쓴다)
        con.execute("ALTER TABLE prof_answers ADD COLUMN avec BLOB")
    if "url" not in [r[1] for r in con.execute("PRAGMA table_info(prof_answers)")]:                        # 이전 DB 이주: 게시판 답 글의 주소(질문창의 「교수님 답변」이 그 글로 바로 가게)
        con.execute("ALTER TABLE prof_answers ADD COLUMN url TEXT")
    con.execute("""CREATE TABLE IF NOT EXISTS qa_items (
        hash TEXT PRIMARY KEY, course TEXT NOT NULL, video_id TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
        reporters TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending', 'live', 'removed')), answer_id INTEGER, day TEXT NOT NULL)""")          # Q&A 게시판에서 학생들의 브라우저가 읽어 온 교수님 답: 두 명 이상이 같은 내용을 알려야 켜진다(내 PC에서 온 것은 바로). 식별 정보는 저장하지 않는다
    con.execute("""CREATE TABLE IF NOT EXISTS watch_bins (
        video_id TEXT NOT NULL, bin INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('rewind', 'pause')), n INTEGER NOT NULL,
        PRIMARY KEY (video_id, bin, kind))""")          # 되감기·일시정지 횟수: 영상, 30초 구간, 종류별 합계뿐 (누가 봤는지는 저장하지 않는다)
    if "qvec" not in [r[1] for r in con.execute("PRAGMA table_info(reviews)")]:               # 이전 DB 이주: 「틀렸어요」가 눌린 질문의 임베딩 (같은 뜻의 다른 표현도 막는 데 쓴다)
        con.execute("ALTER TABLE reviews ADD COLUMN qvec BLOB")
    con.execute("""CREATE TABLE IF NOT EXISTS faq (
        id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT NOT NULL, q TEXT NOT NULL, a TEXT NOT NULL,
        prof INTEGER NOT NULL DEFAULT 0, ord INTEGER NOT NULL DEFAULT 0, day TEXT NOT NULL)""")          # 예전 FAQ 표 (11/27에 기능을 뺐다: 있던 데이터는 두고 더 쓰지 않는다)
    con.execute("CREATE INDEX IF NOT EXISTS faq_video ON faq(video_id, ord)")
    con.execute("""CREATE TABLE IF NOT EXISTS course_docs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, course TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('notice', 'syllabus')), key TEXT NOT NULL, part INTEGER NOT NULL DEFAULT 0,
        title TEXT NOT NULL, day TEXT, url TEXT, hash TEXT NOT NULL, text TEXT NOT NULL, embedding BLOB NOT NULL)""")          # 강좌의 공지사항과 강의계획서 (server/coursedocs.py): 강좌 홈 질문의 근거. 영상의 청크와 따로 둔다(영상 질문의 「다른 주차」 찾기에 섞이지 않게)
    con.execute("CREATE INDEX IF NOT EXISTS course_docs_course ON course_docs(course, kind, key)")
    con.execute("CREATE TABLE IF NOT EXISTS course_doc_pending (hash TEXT PRIMARY KEY, course TEXT NOT NULL, reporters TEXT NOT NULL, day TEXT NOT NULL)")          # 터널로 온 공지: 서로 다른 두 곳이 같은 내용을 알릴 때까지 기다린다 (글은 저장하지 않는다)
    con.commit()
    _ready.add(key)


@contextmanager
def connect(path=None):
    key = str(path or config.DB_PATH)
    con = sqlite3.connect(key, timeout=15)           # 다른 연결이 쓰는 중이면 15초까지 기다린다
    if key not in _ready or not Path(key).exists():
        _init(con, key)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def chunk_segments(segments: list[dict], target_sec: float = 60.0, max_chars: int = 500) -> list[dict]:
    """시간 구간이 있는 문장 목록을 약 target_sec 길이의 청크로 묶는다. 앞 청크와 문장 하나가 겹치게 해 경계의 문맥을 살린다."""
    segs = [s for s in segments if (s.get("text") or "").strip()]
    chunks, cur = [], []
    for s in segs:
        cur.append(s)
        dur = cur[-1]["end"] - cur[0]["start"]
        chars = sum(len(x["text"]) for x in cur)
        if dur >= target_sec or chars >= max_chars:
            chunks.append(_make(cur))
            cur = cur[-1:]                       # 한 문장 겹치기
    if len(cur) > 1 or (cur and not chunks):
        chunks.append(_make(cur))
    return chunks


def _make(segs: list[dict]) -> dict:
    return {"kind": "speech", "start": float(segs[0]["start"]), "end": float(segs[-1]["end"]),
            "text": " ".join(x["text"].strip() for x in segs)}


def save_chunks(video_id: str, title: str, kind: str, chunks: list[dict], vecs: np.ndarray, path=None) -> None:
    """한 종류(kind)의 청크만 갈아 끼운다. 다른 종류는 그대로 둔다."""
    if len(chunks) != len(vecs):
        raise ValueError("청크 수와 벡터 수가 다릅니다")
    with connect(path) as con:
        con.execute("INSERT INTO videos(id, title) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET title=excluded.title",
                    (video_id, title))
        con.execute("DELETE FROM chunks WHERE video_id=? AND kind=?", (video_id, kind))
        con.executemany(
            "INSERT INTO chunks(video_id, kind, start, end, page, text, embedding) VALUES (?,?,?,?,?,?,?)",
            [(video_id, kind, c.get("start"), c.get("end"), c.get("page"), c["text"],
              v.astype(np.float32).tobytes()) for c, v in zip(chunks, vecs)])
        con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('embed_model', ?)", (config.EMBED_MODEL,))      # 이 DB의 첫 청크가 쓴 모델 (이미 있으면 그대로)


class _VectorCache:
    """(청크 목록, 벡터 행렬)을 버전과 함께 메모리에 둔다. 크기(바이트)가 한도를 넘으면 가장 오래 안 쓴 것부터 버린다 (영상이 수백 개가 되어도 메모리가 한없이 늘지 않게)."""

    def __init__(self):
        self._d: OrderedDict = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key, version):
        with self._lock:
            hit = self._d.get(key)
            if hit and hit[0] == version:
                self._d.move_to_end(key)
                return hit[1], hit[2], hit[3]
            return None

    def put(self, key, version, chunks, mat, extra=None):
        with self._lock:
            old = self._d.pop(key, None)
            if old:
                self._bytes -= old[2].nbytes
            self._d[key] = (version, chunks, mat, extra)
            self._bytes += mat.nbytes
            limit = config.VECTOR_CACHE_MB * 1024 * 1024
            while self._bytes > limit and len(self._d) > 1:
                _, (_, _, m, _) = self._d.popitem(last=False)
                self._bytes -= m.nbytes

    def clear(self):
        with self._lock:
            self._d.clear()
            self._bytes = 0

    def __len__(self):
        return len(self._d)


_vec_cache = _VectorCache()        # 영상별("v") 청크·벡터와 강좌 전체("c", 다른 주차 안내용)를 한 곳에 두고 메모리 한도를 함께 센다. 질문마다 벡터를 다시 읽지 않는다


def load_video(video_id: str, path=None):
    """(청크 목록, 벡터 행렬). 영상이 없으면 None. 청크는 speech를 시간순으로, 그 뒤에 slide를 쪽수순으로.
    청크 수와 마지막 번호가 같으면 이전에 읽은 것을 그대로 쓴다 (강의 내용이 바뀌면 달라지므로 새로 읽는다)."""
    key = ("v", str(path or config.DB_PATH), video_id)
    with connect(path) as con:
        version = con.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM chunks WHERE video_id=?", (video_id,)).fetchone()
        hit = _vec_cache.get(key, version)
        if hit:
            return hit[0], hit[1]
        rows = con.execute(
            "SELECT kind, start, end, page, text, embedding FROM chunks WHERE video_id=? "
            "ORDER BY kind DESC, COALESCE(start, 0), COALESCE(page, 0)", (video_id,)).fetchall()
    if not rows:
        return None
    chunks = [{"kind": r[0], "start": r[1], "end": r[2], "page": r[3], "text": r[4]} for r in rows]
    mat = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in rows])
    _vec_cache.put(key, version, chunks, mat)
    return chunks, mat


def log_question(video_id: str, t: float, text: str | None, outcome: str, top_score: float, day: str, path=None, origin: str = "video",
                 thread: str | None = None, signals: dict | None = None) -> int:
    """origin: video(영상 위 질문창), home(강좌 홈). 영상 시점 그래프에는 video만 들어간다.
    예전 기록에는 page(크게 보기에서 물음, 11/27에 그 기능을 뺐다)도 있다: 시점이 없어 그래프에 넣지 않는다. 표의 page·sup 칸은 그 기록 때문에 남아 있다."""
    with connect(path) as con:
        return con.execute("INSERT INTO questions(video_id, t, text, outcome, top_score, day, origin, thread, signals) VALUES (?,?,?,?,?,?,?,?,?)",
                           (video_id, t, text, outcome, top_score, day, origin, thread, json.dumps(signals) if signals else None)).lastrowid


def _thread_row(con, video_id: str, thread: str):
    """줄기 표의 처음 질문. 이어 질문으로 붙은 글의 표면 그 처음 질문."""
    row = con.execute("SELECT id, signals FROM questions WHERE video_id=? AND thread=? ORDER BY id DESC LIMIT 1", (video_id, thread)).fetchone()
    if row:
        return row
    return con.execute("SELECT q.id, q.signals FROM followups f JOIN questions q ON q.id = f.question_id WHERE q.video_id=? AND f.thread=? ORDER BY f.rowid DESC LIMIT 1",
                       (video_id, thread)).fetchone()


def add_signal(video_id: str, thread: str, kind: str, path=None) -> bool:
    """대화 줄기의 처음 질문에 「설명 더 원함」 단추(더 쉽게·더 자세히·예시로…)를 한 번 더 눌렀다고 센다. 그 질문이 없으면 False (A-2)."""
    with connect(path) as con:
        row = _thread_row(con, video_id, thread)
        if not row:
            return False
        sig = json.loads(row[1] or "{}")
        sig[kind] = min(int(sig.get(kind, 0)) + 1, 99)
        con.execute("UPDATE questions SET signals=? WHERE id=?", (json.dumps(sig), row[0]))
    return True


def add_followup(video_id: str, thread: str, text: str | None, day: str, path=None, own: str | None = None, confused: bool = False) -> int | None:
    """직접 친 이어 질문을 처음 질문에 붙인다(새 질문으로 세지 않는다). own: 이어 질문 자신의 줄기 표(질문창이 이미 그 표를 받았을 때).
    이어 질문의 신호도 그 줄기에 얹는다: 「이해가 안 돼요」(confused).
    처음 질문의 번호를 돌려준다. 그 질문이 없으면 None (A-2)."""
    with connect(path) as con:
        row = _thread_row(con, video_id, thread)
        if not row:
            return None
        sig = json.loads(row[1] or "{}")
        sig["followup"] = min(int(sig.get("followup", 0)) + 1, 99)
        if confused:
            sig["confused"] = max(int(sig.get("confused", 0)), 1)
        con.execute("UPDATE questions SET signals=? WHERE id=?", (json.dumps(sig), row[0]))
        con.execute("INSERT INTO followups(question_id, text, day, thread) VALUES (?,?,?,?)", (row[0], text, day, own))
    return row[0]


def signals_of(ids: list[int], path=None) -> tuple[dict, dict]:
    """질문 번호들의 ({번호: 신호}, {번호: [이어 질문 글]})."""
    if not ids:
        return {}, {}
    sig, fol = {}, {}
    with connect(path) as con:
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            marks = ",".join("?" * len(part))
            for qid, s in con.execute(f"SELECT id, signals FROM questions WHERE id IN ({marks}) AND signals IS NOT NULL", part):
                sig[qid] = json.loads(s)
            for qid, text in con.execute(f"SELECT question_id, text FROM followups WHERE question_id IN ({marks}) AND text IS NOT NULL ORDER BY rowid", part):
                fol.setdefault(qid, []).append(text)
    return sig, fol


def lecture_for(video_id: str, path=None) -> str | None:
    """근거가 나온 자료의 강의(영상) 번호. 강좌 PDF(pdf-…)면 같은 강좌·같은 주차의 강의(이름순 첫째), 없으면 None. 강좌 홈 질문을 어느 강의에 붙일지 정할 때 쓴다."""
    if not video_id.startswith("pdf-"):
        return video_id if video_known(video_id, path) else None
    with connect(path) as con:
        me = con.execute("SELECT course, week FROM videos WHERE id=?", (video_id,)).fetchone()
        if not me or not me[0] or me[1] is None:
            return None
        row = con.execute("SELECT id FROM videos WHERE course=? AND week=? AND id NOT LIKE 'pdf-%' ORDER BY title, id LIMIT 1", (me[0], me[1])).fetchone()
    return row[0] if row else None


FORCE_DEMO: bool | None = None             # 시연 데이터 도구처럼 스위치와 상관없이 모든 질문을 봐야 하는 곳이 정한다


def _demo_on(con) -> bool:
    if FORCE_DEMO is not None:
        return FORCE_DEMO
    row = con.execute("SELECT value FROM meta WHERE key='show_demo'").fetchone()
    return config.SHOW_DEMO_DEFAULT if row is None else row[0] == "1"


def _real(con, col: str = "synthetic") -> str:
    """가상 데이터 스위치가 꺼져 있으면 가상(synthetic=1) 행을 빼는 조건."""
    return "" if _demo_on(con) else f" AND {col}=0"


def show_demo(path=None) -> bool:
    """시연 모드: 가상 데이터(시연용 가상 질문·열람·북마크·전달)를 화면에 넣는가. 툴바 팝업의 스위치가 정하고, 정하지 않았으면 서버 모드를 따른다(config.SHOW_DEMO_DEFAULT)."""
    with connect(path) as con:
        return _demo_on(con)


def set_show_demo(on: bool, path=None) -> None:
    with connect(path) as con:
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('show_demo', ?)", ("1" if on else "0",))


def count_admin_questions(course: str, path=None) -> int:
    """운영 질문(시험·평가·과제 일정) 수: 강좌 자리에 글 없이 개수만 남긴 것. 강좌 홈에서 물은 것과 영상에서 물은 것 모두(ADR-0054)."""
    with connect(path) as con:
        return con.execute("SELECT COUNT(*) FROM questions WHERE video_id=? AND text IS NULL" + _real(con), (COURSE_PREFIX + course,)).fetchone()[0]


WATCH_BIN_SEC = 30
WATCH_MAX_PER_BIN = 5000          # 한 구간·종류의 합계 상한: 누가 보내도 숫자가 한없이 커지지 않게


def video_known(video_id: str, path=None) -> bool:
    with connect(path) as con:
        return con.execute("SELECT 1 FROM videos WHERE id=?", (video_id,)).fetchone() is not None


def add_watch(video_id: str, items: list[dict], path=None) -> int:
    """[{t, kind, n}]을 30초 구간 합계에 더한다. 더한 건수."""
    with connect(path) as con:
        for it in items:
            con.execute("INSERT INTO watch_bins(video_id, bin, kind, n) VALUES (?,?,?,?) "
                        "ON CONFLICT(video_id, bin, kind) DO UPDATE SET n = MIN(?, n + excluded.n)",
                        (video_id, int(it["t"] // WATCH_BIN_SEC), it["kind"], int(it["n"]), WATCH_MAX_PER_BIN))
    return len(items)


def watch_map(video_id: str, path=None) -> dict:
    with connect(path) as con:
        rows = con.execute("SELECT bin, kind, n FROM watch_bins WHERE video_id=? ORDER BY bin", (video_id,)).fetchall()
    by: dict[int, dict] = {}
    for b, kind, n in rows:
        by.setdefault(b, {"start": b * WATCH_BIN_SEC, "rewind": 0, "pause": 0})[kind] = n
    return {"video_id": video_id, "bin_sec": WATCH_BIN_SEC, "items": list(by.values()),
            "rewind": sum(i["rewind"] for i in by.values()), "pause": sum(i["pause"] for i in by.values())}


def add_forward(video_id: str, t: float, text: str, day: str, path=None) -> None:
    with connect(path) as con:
        con.execute("INSERT INTO forwards(video_id, t, text, day) VALUES (?,?,?,?)", (video_id, t, text, day))


def list_forwards(video_id: str, path=None) -> list[dict]:
    with connect(path) as con:
        rows = con.execute("SELECT t, text, day, id FROM forwards WHERE video_id=?" + _real(con) + " ORDER BY id DESC", (video_id,)).fetchall()
    return [{"t": r[0], "text": r[1], "day": r[2], "id": r[3]} for r in rows]


def seed_questions(video_id: str, rows: list[dict], path=None) -> int:
    """가상 질문(synthetic=1)을 넣는다. 먼저 이 영상의 가상 질문을 지운다. 실제 질문은 건드리지 않는다."""
    with connect(path) as con:
        con.execute("DELETE FROM questions WHERE video_id=? AND synthetic=1", (video_id,))
        con.executemany("INSERT INTO questions(video_id, t, text, outcome, top_score, day, synthetic) VALUES (?,?,?,?,?,?,1)",
                        [(video_id, r["t"], r["text"], r["outcome"], 0.5, r["day"]) for r in rows])
    return len(rows)


def load_questions(video_id: str, path=None) -> list[dict]:
    with connect(path) as con:
        rows = con.execute("SELECT t, text, outcome, day, synthetic, origin, id FROM questions WHERE video_id=? AND text IS NOT NULL" + _real(con) + " ORDER BY t",
                           (video_id,)).fetchall()
    return [{"t": r[0], "text": r[1], "outcome": r[2], "day": r[3], "synthetic": bool(r[4]), "origin": r[5], "id": r[6]} for r in rows]


def list_videos(course: str | None = None, path=None) -> list[dict]:
    """대시보드의 영상 선택용(course를 주면 그 강좌의 영상만): 강의 내용이 들어 있는 영상과 질문 수(내용 없이 강좌 정보만 적힌 영상은 뺀다). 강좌의 다른 PDF 자료(id가 pdf-로 시작)는 영상이 아니므로 뺀다."""
    where, args = "", []
    if course:                                       # 교수자 화면은 지금 보는 강좌의 영상만 본다 (과목마다 교수자가 다르다)
        where, args = " AND v.course = ?", [course]
    with connect(path) as con:
        rows = con.execute(
            "SELECT v.id, v.title, (SELECT COUNT(*) FROM questions q WHERE q.video_id = v.id AND q.text IS NOT NULL" + _real(con, "q.synthetic") + "), v.course, v.course_title, v.week FROM videos v "
            "WHERE v.id NOT LIKE 'pdf-%' AND EXISTS (SELECT 1 FROM chunks c WHERE c.video_id = v.id)" + where + " ORDER BY 3 DESC, v.title", args).fetchall()
    return [{"video_id": r[0], "title": r[1], "questions": r[2], "course": r[3], "course_title": r[4], "week": r[5]} for r in rows]


def get_slide_hash(video_id: str, path=None):
    with connect(path) as con:
        row = con.execute("SELECT slide_hash FROM videos WHERE id=?", (video_id,)).fetchone()
    return row[0] if row else None


def set_slide_hash(video_id: str, digest: str, path=None) -> None:
    with connect(path) as con:
        con.execute("UPDATE videos SET slide_hash=? WHERE id=?", (digest, video_id))


def get_speech_hash(video_id: str, path=None):
    with connect(path) as con:
        row = con.execute("SELECT speech_hash FROM videos WHERE id=?", (video_id,)).fetchone()
    return row[0] if row else None


def set_speech_hash(video_id: str, digest: str, path=None) -> None:
    with connect(path) as con:
        con.execute("UPDATE videos SET speech_hash=? WHERE id=?", (digest, video_id))


def material_status(video_id: str, path=None) -> dict:
    with connect(path) as con:
        row = con.execute("SELECT title FROM videos WHERE id=?", (video_id,)).fetchone()
        counts = dict(con.execute("SELECT kind, COUNT(*) FROM chunks WHERE video_id=? GROUP BY kind", (video_id,)).fetchall())
    return {"video_id": video_id, "known": row is not None, "title": row[0] if row else None,
            "slides": counts.get("slide", 0), "speech": counts.get("speech", 0), "ready": bool(counts)}


def _topic(title: str) -> str:
    """영상·자료 이름에서 날짜와 회차를 뗀 주제 이름: 「260929-3-dynamic_programming(2)」「260924-3-dynamic_programming(1)」「3-dynamic_programming」은 모두 「3-dynamic_programming」."""
    t = re.sub(r"\(\d+\)\s*$", "", str(title or "").strip().lower())
    return re.sub(r"^\d{6}-", "", t).strip()


def sibling_slides(video_id: str, path=None) -> list[dict]:
    """이 영상에 교재가 없을 때 쓸 같은 강좌의 같은 주제 교재(이름에서 날짜·회차를 뗀 것이 같은 다른 영상이나 PDF) 중 쪽이 가장 많은 것의 슬라이드 청크. 없으면 빈 목록.
    이어서 배우는 강의(「…(1)」「…(2)」)는 같은 교재를 쓰기 때문이다."""
    with connect(path) as con:
        me = con.execute("SELECT title, course FROM videos WHERE id=?", (video_id,)).fetchone()
        if not me or not me[1] or not _topic(me[0]):
            return []
        topic = _topic(me[0])
        best, best_n = None, 0
        for vid, title in con.execute("SELECT id, title FROM videos WHERE course=? AND id<>?", (me[1], video_id)).fetchall():
            if _topic(title) != topic:
                continue
            n = con.execute("SELECT COUNT(*) FROM chunks WHERE video_id=? AND kind='slide'", (vid,)).fetchone()[0]
            if n > best_n:
                best, best_n = vid, n
        if not best:
            return []
        rows = con.execute("SELECT page, text FROM chunks WHERE video_id=? AND kind='slide' ORDER BY COALESCE(page, 0)", (best,)).fetchall()
    return [{"kind": "slide", "start": None, "end": None, "page": r[0], "text": r[1]} for r in rows]


def previous_video(video_id: str, path=None) -> dict | None:
    """같은 강좌에서 바로 앞 강의 {video_id, week, title}. 순서는 주차, 그다음 영상 이름(「1주차(1)」, 「(2)」처럼 붙는다), 그다음 영상 번호.
    강좌·주차를 모르거나 첫 강의면 None. 강의자료만 있는 것(pdf-…)은 강의가 아니라서 뺀다.
    내용도 질문도 없는 줄(이름만 적힌 영상: /materials/meta는 누구나 부를 수 있다)은 건너뛴다: 그런 줄 하나가 끼면 진짜 앞 강의의 복습이 사라졌다."""
    with connect(path) as con:
        me = con.execute("SELECT course, week, title FROM videos WHERE id=?", (video_id,)).fetchone()
        if not me or not me[0] or me[1] is None:
            return None
        rows = con.execute("SELECT id, week, title FROM videos v WHERE course=? AND week IS NOT NULL AND id NOT LIKE 'pdf-%' AND (id=?"
                           " OR EXISTS (SELECT 1 FROM chunks c WHERE c.video_id = v.id) OR EXISTS (SELECT 1 FROM questions q WHERE q.video_id = v.id))"
                           " ORDER BY week, title, id", (me[0], video_id)).fetchall()
    ids = [r[0] for r in rows]
    if video_id not in ids or ids.index(video_id) == 0:
        return None
    prev = rows[ids.index(video_id) - 1]
    return {"video_id": prev[0], "week": prev[1], "title": prev[2]}


COURSE_PREFIX = "course-"          # 강좌 홈 질문의 자리: 영상 id 대신 「course-<강좌 번호>」를 쓴다 (영상이 아니므로 videos 표에는 없다)


def course_of(video_id: str) -> str | None:
    """강좌 홈 자리(course-<강좌 번호>)면 그 강좌 번호, 영상이면 None."""
    return video_id[len(COURSE_PREFIX):] or None if video_id.startswith(COURSE_PREFIX) else None


def course_known(course: str, path=None) -> bool:
    """강좌 홈 질문에 답할 자료가 있는 강좌인가: 준비한 강의가 있거나, 공지사항·강의계획서를 받아 두었다 (강의를 하나도 준비하지 않은 과목도 수업 운영 질문에는 답한다)."""
    with connect(path) as con:
        return con.execute("SELECT 1 FROM videos WHERE course=? UNION ALL SELECT 1 FROM course_docs WHERE course=? LIMIT 1", (course, course)).fetchone() is not None


def get_meta(video_id: str, path=None) -> dict:
    course = course_of(video_id)
    with connect(path) as con:
        if course:                                                                # 강좌 홈: 그 강좌의 영상에 적힌 강좌 이름을 쓴다 (주차는 없다)
            row = con.execute("SELECT course, course_title, NULL FROM videos WHERE course=? ORDER BY course_title IS NULL LIMIT 1", (course,)).fetchone()
        else:
            row = con.execute("SELECT v.course, COALESCE(v.course_title, (SELECT o.course_title FROM videos o WHERE o.course = v.course AND o.course_title IS NOT NULL LIMIT 1)), v.week "
                              "FROM videos v WHERE v.id=?", (video_id,)).fetchone()          # 강좌 이름이 이 영상에만 비어 있으면 같은 강좌의 다른 영상에 적힌 이름을 쓴다
    return {"course": row[0], "course_title": row[1], "week": row[2]} if row else {"course": None, "course_title": None, "week": None}


def set_meta(video_id: str, *, course: str | None, course_title: str | None = None, week: int | None = None, title: str | None = None,
             overwrite: bool = False, path=None) -> bool:
    """영상이 속한 강좌·주차를 적는다. 이미 적힌 값은 학생이 바꿀 수 없다(overwrite는 교수자만). 영상이 아직 없으면 title로 만든다."""
    with connect(path) as con:
        con.execute("INSERT OR IGNORE INTO videos(id, title) VALUES (?, ?)", (video_id, title or video_id))          # 같은 새 영상이 동시에 와도 하나만 (두 번째 INSERT가 500이던 것)
        row = con.execute("SELECT course FROM videos WHERE id=?", (video_id,)).fetchone()
        if row[0] and not overwrite:                                                 # 이미 강좌가 적혔으면 비어 있는 칸(주차·강좌 이름)만 채운다 (처음 알린 쪽이 주차를 몰랐어도 영원히 비지 않게)
            cur = con.execute("UPDATE videos SET course_title=COALESCE(course_title, ?), week=COALESCE(week, ?) WHERE id=? AND course=? AND (course_title IS NULL OR week IS NULL)",
                              ((course_title or None), week, video_id, course))
            return cur.rowcount > 0
        con.execute("UPDATE videos SET course=?, course_title=?, week=? WHERE id=?", (course, (course_title or None), week, video_id))
    return True


def load_course_all(course: str, path=None):
    """강좌 전체의 (청크 목록(video_id, title, week 포함), 벡터 행렬, 청크별 영상 id 배열). 없으면 None. 질문마다 읽지 않게 메모리에 둔다(청크나 주차가 바뀌면 다시 읽는다)."""
    key = ("c", str(path or config.DB_PATH), course)
    with connect(path) as con:
        version = con.execute("SELECT COUNT(*), COALESCE(MAX(c.id), 0), COALESCE(SUM(COALESCE(v.week, 0)), 0) FROM chunks c JOIN videos v ON v.id = c.video_id WHERE v.course=?", (course,)).fetchone()
        if not version[0]:
            return None
        hit = _vec_cache.get(key, version)
        if hit:
            return hit[0], hit[1], hit[2]
        rows = con.execute(
            "SELECT c.kind, c.start, c.end, c.page, c.text, c.embedding, v.id, v.title, v.week FROM chunks c JOIN videos v ON v.id = c.video_id WHERE v.course=?", (course,)).fetchall()
    chunks = [{"kind": r[0], "start": r[1], "end": r[2], "page": r[3], "text": r[4], "video_id": r[6], "title": r[7], "week": r[8]} for r in rows]
    mat = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in rows])
    owners = np.array([r[6] for r in rows])
    _vec_cache.put(key, version, chunks, mat, owners)
    return chunks, mat, owners


def load_course(course: str, exclude_video: str, path=None):
    """같은 강좌의 다른 영상·자료의 청크: (청크 목록, 벡터 행렬). 없으면 None. (평가 스크립트용: 질문 처리는 load_course_all을 쓴다)"""
    loaded = load_course_all(course, path)
    if loaded is None:
        return None
    chunks, mat, owners = loaded
    keep = np.flatnonzero(owners != exclude_video)
    return ([chunks[i] for i in keep], mat[keep]) if len(keep) else None


def save_course_doc(course: str, kind: str, key: str, title: str, day: str | None, url: str | None, digest: str, texts: list[str], vecs, path=None) -> None:
    """공지 글 하나(또는 강의계획서)를 갈아 끼운다. 긴 글은 여러 조각(part)이다."""
    if len(texts) != len(vecs):
        raise ValueError("조각 수와 벡터 수가 다릅니다")
    with connect(path) as con:
        con.execute("DELETE FROM course_docs WHERE course=? AND kind=? AND key=?", (course, kind, key))
        con.executemany("INSERT INTO course_docs(course, kind, key, part, title, day, url, hash, text, embedding) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        [(course, kind, key, i, title, day, url, digest, t, np.asarray(v, dtype=np.float32).tobytes()) for i, (t, v) in enumerate(zip(texts, vecs))])


def course_doc_hashes(course: str, kind: str, path=None) -> dict:
    """{글 번호: 내용 해시}. 바뀌지 않은 글을 다시 임베딩하지 않으려고 본다."""
    with connect(path) as con:
        return dict(con.execute("SELECT key, hash FROM course_docs WHERE course=? AND kind=? GROUP BY key", (course, kind)).fetchall())


def delete_course_docs(course: str, kind: str, keys: list[str], path=None) -> None:
    with connect(path) as con:
        con.executemany("DELETE FROM course_docs WHERE course=? AND kind=? AND key=?", [(course, kind, k) for k in keys])


def load_course_docs(course: str, path=None):
    """강좌의 공지사항·강의계획서 조각: (조각 목록(kind, key, title, day, url, text), 벡터 행렬). 없으면 None. 강좌 전체 벡터처럼 메모리에 둔다."""
    key = ("d", str(path or config.DB_PATH), course)
    with connect(path) as con:
        version = con.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM course_docs WHERE course=?", (course,)).fetchone()
        if not version[0]:
            return None
        hit = _vec_cache.get(key, version)
        if hit:
            return hit[0], hit[1]
        rows = con.execute("SELECT kind, key, title, day, url, text, embedding FROM course_docs WHERE course=? ORDER BY id", (course,)).fetchall()
    chunks = [{"kind": r[0], "key": r[1], "title": r[2], "day": r[3], "url": r[4], "text": r[5], "start": None, "end": None, "page": None} for r in rows]
    mat = np.vstack([np.frombuffer(r[6], dtype=np.float32) for r in rows])
    _vec_cache.put(key, version, chunks, mat)
    return chunks, mat


def save_supplement_chunks(sid: int, video_id: str, texts: list[str], vecs, path=None) -> None:
    """올린 보충 자료의 항목을 근거로 둔다 (있던 것은 갈아 끼운다)."""
    if len(texts) != len(vecs):
        raise ValueError("조각 수와 벡터 수가 다릅니다")
    with connect(path) as con:
        con.execute("DELETE FROM supplement_chunks WHERE sid=?", (sid,))
        con.executemany("INSERT INTO supplement_chunks(sid, part, video_id, text, embedding) VALUES (?,?,?,?,?)",
                        [(sid, i, video_id, t, np.asarray(v, dtype=np.float32).tobytes()) for i, (t, v) in enumerate(zip(texts, vecs))])


def load_supplements(course: str, path=None):
    """강좌에 올린 보충 자료의 항목: (조각 목록(kind "supplement", sid, video_id, week, title, text), 벡터 행렬). 없으면 None. 강좌 전체 벡터처럼 메모리에 둔다."""
    key = ("s", str(path or config.DB_PATH), course)
    with connect(path) as con:
        real = _real(con, "s.synthetic")                                   # 시연 모드를 끄면 가상 보충 자료는 근거로도 쓰지 않는다
        # 버전은 내용으로 만든다: 고쳐서 다시 올린 자료는 번호(sid)와 항목 수가 그대로라, 개수·번호 합만 보면 예전 글이 메모리에 남아 답의 근거로 계속 쓰였다 (12/09 점검)
        sig = con.execute("SELECT c.sid, c.part, c.text, s.title, v.week FROM supplement_chunks c JOIN videos v ON v.id = c.video_id "
                          "JOIN supplements s ON s.id = c.sid WHERE v.course=?" + real + " ORDER BY c.sid, c.part", (course,)).fetchall()
        if not sig:
            return None
        version = (len(sig), hashlib.md5(repr(sig).encode("utf-8")).hexdigest())
        hit = _vec_cache.get(key, version)
        if hit:
            return hit[0], hit[1]
        rows = con.execute("SELECT c.sid, c.video_id, v.week, s.title, c.text, c.embedding FROM supplement_chunks c JOIN videos v ON v.id = c.video_id "
                           "JOIN supplements s ON s.id = c.sid WHERE v.course=?" + real + " ORDER BY c.sid, c.part", (course,)).fetchall()
    if not rows:
        return None
    chunks = [{"kind": "supplement", "sid": r[0], "video_id": r[1], "week": r[2], "title": r[3], "text": r[4], "start": None, "end": None, "page": 1} for r in rows]
    mat = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in rows])
    _vec_cache.put(key, version, chunks, mat)
    return chunks, mat


def tag_supplement_question(question_id: int, sid: int, score: float, path=None) -> None:
    """답이 보충 자료를 근거로 인용한 질문을 그 보충 자료에 묶는다 (관련 질문, ADR-0047)."""
    with connect(path) as con:
        con.execute("INSERT OR REPLACE INTO supplement_questions(question_id, sid, score) VALUES (?,?,?)", (question_id, sid, float(score)))


def course_titles(course: str, path=None) -> list[dict]:
    with connect(path) as con:
        rows = con.execute("SELECT title, week FROM videos WHERE course=? ORDER BY COALESCE(week, 99), title", (course,)).fetchall()
    return [{"title": r[0], "week": r[1]} for r in rows]


def cache_get(key: str, path=None):
    with connect(path) as con:
        row = con.execute("SELECT value FROM ai_cache WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def cache_get_many(keys: list[str], path=None) -> dict:
    """{키: 값} (없는 키는 빠진다). 여러 개를 연결 하나로 읽는다."""
    out = {}
    keys = list(dict.fromkeys(keys))
    with connect(path) as con:
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            out.update(con.execute(f"SELECT key, value FROM ai_cache WHERE key IN ({','.join('?' * len(part))})", part).fetchall())
    return out


def cache_latest(prefix: str, contains: str, path=None) -> str | None:
    """prefix로 시작하고 contains가 든 저장 값 중 가장 나중에 넣은 것 (판이 바뀐 옛 집계라도 쓸 수 있을 때)."""
    like = prefix.replace("%", "").replace("_", r"\_") + "%" + contains.replace("%", "").replace("_", r"\_") + "%"
    with connect(path) as con:
        row = con.execute(r"SELECT value FROM ai_cache WHERE key LIKE ? ESCAPE '\' ORDER BY rowid DESC LIMIT 1", (like,)).fetchone()
    return row[0] if row else None


def cache_put(key: str, value: str, path=None) -> None:
    with connect(path) as con:
        con.execute("INSERT INTO ai_cache(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def qvec_get(hashes: list[str], path=None) -> dict:
    out = {}
    with connect(path) as con:
        for i in range(0, len(hashes), 500):
            part = hashes[i:i + 500]
            for h, v in con.execute(f"SELECT h, v FROM qvecs WHERE h IN ({','.join('?' * len(part))})", part):
                out[h] = np.frombuffer(v, dtype=np.float32)
    return out


def qvec_put(items: dict, path=None) -> None:
    with connect(path) as con:
        con.executemany("INSERT OR REPLACE INTO qvecs(h, v) VALUES (?, ?)", [(h, np.asarray(v, dtype=np.float32).tobytes()) for h, v in items.items()])


def question_version(video_id: str, path=None) -> str:
    """이 영상의 질문·전달 글이 바뀌었는지 가리는 값 (개수와 마지막 번호). 가상 데이터를 끈 화면은 실제 것만 세고 「r」을 붙인다:
    두 화면의 집계가 따로 저장되고, 스위치를 바꿔도 다시 계산하지 않는다."""
    with connect(path) as con:
        real = _real(con)
        q = con.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM questions WHERE video_id=?" + real, (video_id,)).fetchone()
        f = con.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM forwards WHERE video_id=?" + real, (video_id,)).fetchone()
    return ("r" if real else "") + f"q{q[0]}.{q[1]}f{f[0]}.{f[1]}"


def course_version(course: str, path=None) -> str:
    """한 강좌의 학기 집계가 바뀌었는지 가리는 값: 질문(대화 줄기 신호 포함)·전달·이어 질문·저장한 주제 묶음·보충 자료(열람·북마크·관련 질문)와 시연 스위치.
    학기 전체 리포트가 강의마다 다시 세느라 매번 0.5초 넘게 걸리던 것(11/27 측정): 이 값이 같으면 지난 집계를 그대로 쓴다."""
    with connect(path) as con:
        videos = con.execute("SELECT id, week, title FROM videos WHERE course=? ORDER BY id", (course,)).fetchall()
        if not videos:
            return "none"
        vids = [r[0] for r in videos]
        qs = ",".join("?" * len(vids))
        # 개수·마지막 번호로는 안 보이는 바뀜은 내용을 해시한다: 영상 목록·주차·제목, 대화 줄기 신호({"detail": 1} → 2는 길이가 같다), 보충 자료의 주제·제목 (11/27 점검)
        h = hashlib.md5(repr([tuple(r) for r in videos]).encode("utf-8"))
        for sql in (f"SELECT id, signals FROM questions WHERE video_id IN ({qs}) AND signals IS NOT NULL ORDER BY id",
                    f"SELECT id, label, title FROM supplements WHERE video_id IN ({qs}) ORDER BY id"):
            for r in con.execute(sql, vids):
                h.update(repr(tuple(r)).encode("utf-8"))
        parts = [str(_demo_on(con)), h.hexdigest()[:12]]
        home = COURSE_PREFIX + course                                # 강좌 홈에서 물은 운영 질문(개수만 남긴 것)도 학기 집계에 든다
        for sql, args in ((f"SELECT COUNT(*), COALESCE(MAX(id), 0) FROM questions WHERE video_id IN ({qs}) OR video_id=?", vids + [home]),
                          (f"SELECT COUNT(*), COALESCE(MAX(id), 0) FROM forwards WHERE video_id IN ({qs})", vids),
                          (f"SELECT COUNT(*), COALESCE(MAX(f.rowid), 0) FROM followups f JOIN questions q ON q.id = f.question_id WHERE q.video_id IN ({qs})", vids),
                          (f"SELECT COUNT(*), COALESCE(MAX(id), 0) FROM supplements WHERE video_id IN ({qs})", vids),
                          (f"SELECT COUNT(*), COALESCE(MAX(id), 0) FROM chunks WHERE video_id IN ({qs})", vids)):          # 강의자료·대본이 새로 준비되면 「준비된 영상 수」와 구간 단위가 바뀐다 (12/09 점검: 빠져 있어 예전 집계가 남았다)
            parts.append(".".join(str(x) for x in con.execute(sql, args).fetchone()))
        for t in ("supplement_views", "supplement_saves", "supplement_questions"):
            parts.append(str(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]))
        parts.append(str(con.execute("SELECT COUNT(*) FROM ai_cache WHERE key LIKE 'insights:%'").fetchone()[0]))
    return "|".join(parts)


def chunk_version(video_id: str, path=None, kind: str | None = None) -> str:
    """청크가 바뀌었는지 가리는 값 (개수와 마지막 번호). kind를 주면 그 종류(speech|slide)만 본다."""
    with connect(path) as con:
        if kind:
            r = con.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM chunks WHERE video_id=? AND kind=?", (video_id, kind)).fetchone()
            return f"{kind[:2]}{r[0]}.{r[1]}"
        r = con.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM chunks WHERE video_id=?", (video_id,)).fetchone()
    return f"c{r[0]}.{r[1]}"


LEGACY_EMBED_MODEL = "text-embedding-3-small"      # 모델 기록이 없는 예전 DB는 이 모델로 임베딩된 것이다


def ensure_embeddings(embed, model: str, path=None, batch: int = 64) -> int:
    """청크 벡터가 현재 임베딩 모델(model)로 만들어진 것인지 확인하고, 다르면 글은 그대로 두고 벡터만 다시 만든다 (받아쓰기·그림 읽기 크레딧은 안 든다).
    바꾸기 전에 DB를 한 부 복사해 둔다. 반환: 다시 임베딩한 청크 수 (이미 같으면 0)."""
    import shutil
    with connect(path) as con:
        row = con.execute("SELECT value FROM meta WHERE key='embed_model'").fetchone()
        n = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    current = row[0] if row else (LEGACY_EMBED_MODEL if n else model)
    if current == model or not n:
        if not row:
            with connect(path) as con:
                con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embed_model', ?)", (model,))
        return 0
    db = Path(path or config.DB_PATH)
    if db.exists():
        shutil.copyfile(db, db.with_name(db.name + f".bak-{current}"))
    with connect(path) as con:
        rows = con.execute("SELECT id, text FROM chunks").fetchall()
    new = {}
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        for (cid, _), v in zip(part, embed([r[1] for r in part])):
            new[cid] = np.asarray(v, dtype=np.float32).tobytes()
    with connect(path) as con:
        docs = con.execute("SELECT id, text FROM course_docs").fetchall()          # 공지사항·강의계획서 조각도 같은 모델로 맞춘다
    new_docs = {}
    for i in range(0, len(docs), batch):
        part = docs[i:i + batch]
        for (did, _), v in zip(part, embed([r[1] for r in part])):
            new_docs[did] = np.asarray(v, dtype=np.float32).tobytes()
    with connect(path) as con:
        sups = con.execute("SELECT sid, part, text FROM supplement_chunks").fetchall()          # 올린 보충 자료의 항목도
    new_sups = {}
    for i in range(0, len(sups), batch):
        part = sups[i:i + batch]
        for (sid, n, _), v in zip(part, embed([r[2] for r in part])):
            new_sups[(sid, n)] = np.asarray(v, dtype=np.float32).tobytes()
    with connect(path) as con:
        con.executemany("UPDATE chunks SET embedding=? WHERE id=?", [(b, cid) for cid, b in new.items()])
        con.executemany("UPDATE course_docs SET embedding=? WHERE id=?", [(b, did) for did, b in new_docs.items()])
        con.executemany("UPDATE supplement_chunks SET embedding=? WHERE sid=? AND part=?", [(b, k[0], k[1]) for k, b in new_sups.items()])
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embed_model', ?)", (model,))
    _vec_cache.clear()
    return len(new)
