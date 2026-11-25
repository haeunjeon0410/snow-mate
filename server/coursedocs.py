"""강좌의 공지사항과 강의계획서 (R20, ADR-0046): 강좌 홈 질문이 시험 일정·범위·평가 기준을 답할 때 쓰는 근거.
학생의 브라우저가 학생의 로그인으로 읽어 보낸다(extension/coursedocs.js). 서버는 SNOWBOARD에 로그인하지 않아 진짜 글인지 직접 확인할 수 없으므로:
① 공지는 이 PC에서 온 것(시연·개발)이나 교수자 접근 코드가 붙은 것만 바로 켜고, 그 밖(터널)은 서로 다른 두 곳이 같은 내용을 알려야 켠다(한 사람이 거짓 시험 날짜를 심지 못하게).
② 강의계획서는 그림(쪽 화면)으로 와서 내용이 같은지 견줄 수 없으므로 믿을 수 있는 곳에서 온 것만 받는다(main.py가 가른다).
③ 전화·이메일·학번 모양은 가린다. 공지는 교수자가 수강생 전체에게 쓴 글이라 Q&A 답처럼 개인 사안으로 거르지는 않는다.
영상의 청크와 따로 둔다(corpus.course_docs): 영상 질문의 근거 찾기와 측정값은 그대로다."""
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import corpus, privacy, vision

MAX_CHARS = 6000              # 공지 글 하나에서 읽는 글자 수
PART_CHARS = 600              # 조각 하나의 크기: 강의자료 한 쪽이나 교수님 설명 한 구간과 비슷하게
MIN_CHARS = 8
CONFIRMATIONS = 2
MAX_PAGES = 8
SYLLABUS_KEY = "syllabus"
SYLLABUS_PROMPT = ("이 그림은 대학 강의계획서의 한 쪽이다. 보이는 내용을 빠짐없이 한국어 글로 옮겨 적는다.\n"
                   "- 표는 한 줄에 「항목: 값」으로, 주차별 계획은 한 줄에 「N주차: 내용」으로 쓴다.\n"
                   "- 평가 비율(%), 날짜, 요일, 시간, 강의실, 교재 이름은 보이는 그대로 적는다. 잘 보이지 않는 값은 적지 않는다.\n"
                   "- 사람 이름(교수, 조교)과 전화번호, 이메일 주소는 적지 않는다.\n"
                   "- 해설, 요약, 추측, 마크다운 서식은 쓰지 않는다.")
# 강의계획서에서 사람을 가리키는 칸(「교수명(Name): …」, 「담당 조교: …」)은 줄째 뺀다. 실제 강의계획서를 읽은 글에 교수님 실명이 그대로 남았다(11/25 확인):
# 교직원 개인정보를 데이터와 프롬프트에 넣지 않는다(CLAUDE.md). 이미지 모델에 적지 말라고 해도 남을 수 있어 코드로 한 번 더 거른다.
PERSON_LINE = re.compile(r"^\s*[-·•]?\s*(?:교수명|교수\s*이름|성명|이름|담당\s*교수\s*(?:명|이름)?|(?:담당\s*)?조교\s*(?:명|이름)?|TA)\s*(?:\([^)]*\))?\s*[:：]")
_lock = threading.Lock()      # 같은 공지가 동시에 두 번 오면 둘 다 「처음」으로 보고 두 번 넣는다


def clean(text: str, drop_people: bool = False) -> str:
    """줄바꿈은 남기고 공백을 정리한 뒤 전화·이메일·학번 모양을 가린다. drop_people: 사람 이름 칸의 줄을 뺀다(강의계획서)."""
    lines = [" ".join(l.split()) for l in str(text).replace("\r", "\n").split("\n")]
    return privacy.mask_local("\n".join(l for l in lines if l and not (drop_people and PERSON_LINE.match(l)))).strip()


def split(text: str, size: int = PART_CHARS) -> list[str]:
    """줄 단위로 size 글자쯤의 조각으로 나눈다 (한 줄이 size보다 길면 문장 끝에서 자른다)."""
    lines = []
    for line in text.split("\n"):
        while len(line) > size:
            cut = max((m.end() for m in re.finditer(r"[.!?。]\s|,\s", line[:size])), default=size)
            lines.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            lines.append(line)
    parts, cur = [], ""
    for line in lines:
        if cur and len(cur) + len(line) + 1 > size:
            parts.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts


def _notice_texts(title: str, day: str | None, body: str) -> list[str]:
    head = f"공지사항 「{title}」" + (f" ({day} 작성)" if day else "")          # 조각마다 제목과 작성일을 붙인다: 어느 공지의 언제 글인지가 근거의 일부다 (답이 날짜를 밝힐 수 있게)
    return [f"{head}\n{p}" for p in split(body)]


def ingest_notices(course: str, reporter: str, items: list[dict], *, trusted: bool, embedder, present: list[str] | None = None, path=None) -> dict:
    """공지 글 [{key, title, day, url, text}]를 받는다. 반환: {accepted, live, skipped}. 켜질 때만 임베딩을 만든다.
    present: 지금 게시판에 보이는 글 번호 전부(믿을 수 있는 곳에서 왔을 때만 쓴다). 여기에 없는 저장분은 지워진 공지라 지운다."""
    with _lock:
        return _ingest_notices(course, reporter, items, trusted=trusted, embedder=embedder, present=present, path=path)


def _ingest_notices(course, reporter, items, *, trusted, embedder, present, path) -> dict:
    accepted = live = skipped = 0
    have = corpus.course_doc_hashes(course, "notice", path)
    for it in items:
        title, body = " ".join(str(it["title"]).split())[:200], clean(it["text"])[:MAX_CHARS]
        if len(body) < MIN_CHARS or not title:
            skipped += 1
            continue
        key = str(it["key"])
        digest = hashlib.sha1(f"{course}|{key}|{title}|{it.get('day')}|{body}".encode("utf-8")).hexdigest()
        if have.get(key) == digest:                                    # 이미 같은 내용으로 켜져 있다
            skipped += 1
            continue
        go_live = trusted
        if not trusted:
            with corpus.connect(path) as con:
                row = con.execute("SELECT reporters FROM course_doc_pending WHERE hash=?", (digest,)).fetchone()
                reporters = set(json.loads(row[0])) if row else set()
                reporters.add(reporter)
                go_live = len(reporters) >= CONFIRMATIONS
                if go_live:
                    con.execute("DELETE FROM course_doc_pending WHERE hash=?", (digest,))
                else:
                    con.execute("INSERT INTO course_doc_pending(hash, course, reporters, day) VALUES (?,?,?,?) ON CONFLICT(hash) DO UPDATE SET reporters=excluded.reporters",
                                (digest, course, json.dumps(sorted(reporters)), time.strftime("%Y-%m-%d")))
        if go_live:
            texts = _notice_texts(title, it.get("day"), body)
            corpus.save_course_doc(course, "notice", key, title, it.get("day"), it.get("url"), digest, texts, embedder(texts), path)
            live += 1
        accepted += 1
    if trusted and present is not None:
        gone = [k for k in corpus.course_doc_hashes(course, "notice", path) if k not in set(map(str, present))]
        if gone:
            corpus.delete_course_docs(course, "notice", gone, path)
    return {"accepted": accepted, "live": live, "skipped": skipped}


def _read_page(png: bytes) -> str:
    return vision.describe_page(png, prompt=SYLLABUS_PROMPT, max_tokens=1800)


def ingest_syllabus(course: str, pages: list[bytes], *, embedder, reader=None, path=None) -> dict:
    """강의계획서의 쪽 그림들을 이미지 모델로 읽어 글로 저장한다. 같은 그림이면 다시 읽지 않는다. 반환: {pages, chunks, skipped}."""
    pages = [p for p in pages if p][:MAX_PAGES]
    if not pages:
        raise ValueError("쪽이 없어요")
    digest = hashlib.sha1(b"".join(hashlib.sha1(p).digest() for p in pages)).hexdigest()
    with _lock:
        if corpus.course_doc_hashes(course, "syllabus", path).get(SYLLABUS_KEY) == digest:
            return {"pages": len(pages), "chunks": 0, "skipped": True}
    with ThreadPoolExecutor(max_workers=4) as pool:                    # 쪽마다 이미지 모델을 한 번씩 (같이 불러 기다림을 줄인다)
        read = list(pool.map(reader or _read_page, pages))
    # 쪽을 이어 붙인 뒤 나눈다: 평가표가 쪽을 넘어가면 「평가방법: 중간고사」와 그 비율(40)이 다른 조각에 떨어져, 중간고사 비율을 묻는 질문에 「비율이 나오지 않는다」고 답했다(F111)
    body = clean("\n".join(re.sub(r"[*#`]+", "", str(raw or "")) for raw in read), drop_people=True)
    texts = [f"강의계획서\n{p}" for p in split(body) if len(p) >= MIN_CHARS]
    if not texts:
        raise ValueError("강의계획서에서 읽은 글이 없어요")
    vecs = embedder(texts)
    with _lock:
        corpus.save_course_doc(course, "syllabus", SYLLABUS_KEY, "강의계획서", time.strftime("%Y-%m-%d"), None, digest, texts, vecs, path)
    return {"pages": len(pages), "chunks": len(texts), "skipped": False}


def status(course: str, path=None) -> dict:
    """확장이 무엇을 보낼지 정할 때 본다: 서버가 아는 강좌인가, 켜져 있는 공지의 글 번호(새 글만 골라 읽으려고), 강의계획서를 읽었나."""
    keys = sorted(corpus.course_doc_hashes(course, "notice", path))
    return {"known": corpus.course_known(course, path), "notices": len(keys), "notice_keys": keys,
            "syllabus": bool(corpus.course_doc_hashes(course, "syllabus", path))}


def rechunk_syllabus(course: str, *, embedder, path=None) -> int:
    """예전 방식(쪽마다 나눈 「강의계획서 (N쪽)」 조각)으로 저장된 강의계획서를 쪽을 이어 붙여 다시 나눈다. 저장된 글만 쓰므로 이미지 모델은 부르지 않는다. 다시 나눈 조각 수(할 일이 없으면 0)."""
    loaded = corpus.load_course_docs(course, path)
    if loaded is None:
        return 0
    old = [c["text"] for c in loaded[0] if c["kind"] == "syllabus"]
    if not old or not any(re.match(r"강의계획서 \(\d+쪽\)\n", t) for t in old):
        return 0
    body = "\n".join(re.sub(r"^강의계획서 \(\d+쪽\)\n", "", t) for t in old)
    texts = [f"강의계획서\n{p}" for p in split(body) if len(p) >= MIN_CHARS]
    digest = corpus.course_doc_hashes(course, "syllabus", path).get(SYLLABUS_KEY, "")
    with _lock:
        corpus.save_course_doc(course, "syllabus", SYLLABUS_KEY, "강의계획서", time.strftime("%Y-%m-%d"), None, digest, texts, embedder(texts), path)
    return len(texts)
