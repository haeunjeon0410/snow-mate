"""강의 맥락 저장소. 근거는 두 종류다: 교수님 설명(speech, 시간 구간)과 강의자료(slide, 쪽수).
SQLite에 글과 임베딩을 함께 저장한다."""
import sqlite3
from contextlib import contextmanager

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
"""


@contextmanager
def connect(path=None):
    con = sqlite3.connect(str(path or config.DB_PATH))
    con.executescript(SCHEMA)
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


def load_video(video_id: str, path=None):
    """(청크 목록, 벡터 행렬). 영상이 없으면 None. 청크는 speech를 시간순으로, 그 뒤에 slide를 쪽수순으로."""
    with connect(path) as con:
        rows = con.execute(
            "SELECT kind, start, end, page, text, embedding FROM chunks WHERE video_id=? "
            "ORDER BY kind DESC, COALESCE(start, 0), COALESCE(page, 0)", (video_id,)).fetchall()
    if not rows:
        return None
    chunks = [{"kind": r[0], "start": r[1], "end": r[2], "page": r[3], "text": r[4]} for r in rows]
    mat = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in rows])
    return chunks, mat
