"""자주 나오는 질문(FAQ): 영상마다 학생이 물을 법한 질문과 답을 AI가 강의 근거로 만들고, 교수자가 고치거나 더하거나 지운다.
학생 질문창의 FAQ 단추가 이 목록을 보인다. 교수자가 저장한 목록은 모두 prof=1(확인을 거친 것)이고 다시 만들어도 남는다. 학생 화면에서는 구분해 보이지 않는다.
재료: 교수님 설명(대본)이 있으면 대본과 교재, 없으면 교재만. 교재만으로 만든 뒤 대본이 생기면 다음에 열 때 AI 항목만 대본까지 넣어 다시 만든다.
모델 호출은 영상마다 한 번(다시 만들 때만 또). 답의 숫자·영문 낱말이 근거에 없으면 그 문장을 뺀다(verify)."""
import json
import re
import threading
import time

from . import corpus, gateway, verify
from . import learn

N_ITEMS = 6
MAX_ITEMS = 20
MAX_Q, MAX_A = 200, 1500
SYSTEM = "\n".join([
    "너는 대학 강의의 조교다. 아래 [강의 근거]만 보고, 이 영상을 본 학생들이 자주 물을 법한 질문과 그 답을 만든다.",
    "- 질문: 학생이 실제로 헷갈릴 만한 개념·차이·이유·절차를 묻는 짧은 한 문장('~인가요?', '~무엇인가요?'). 서로 겹치지 않게.",
    "- 답: 근거 안의 내용만으로 2~4문장, 해요체(~예요, ~해요). 근거에 없는 숫자·예·용어를 새로 만들지 않는다. 마크다운을 쓰지 않는다.",
    "- 정확히 N개. JSON 배열 하나만 출력한다: [{\"q\": \"질문\", \"a\": \"답\"}, ...]",
])
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()
_failed: dict[tuple, float] = {}          # 만들기에 실패한 시각: 여는 학생마다 다시 부르지 않고 RETRY_SEC 뒤에 다시 시도한다
RETRY_SEC = 300.0


def _norm(q: str) -> str:
    return re.sub(r"[\s?？.!]", "", q or "")


def load(video_id: str, db_path=None) -> list[dict]:
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, q, a, prof FROM faq WHERE video_id=? ORDER BY ord, id", (video_id,)).fetchall()
    return [{"id": r[0], "q": r[1], "a": r[2], "prof": bool(r[3])} for r in rows]


def _basis_key(video_id: str) -> str:
    return f"faq_basis:{video_id}"


def _week_slides(course, week, db_path=None, limit: int = 8000) -> str:
    """같은 강좌의 같은 주차(없으면 가장 가까운 앞 주차) 강의자료 PDF 글. 영상에 아직 아무 자료가 없을 때 FAQ의 재료로 쓴다(강좌 PDF는 학생 방문 때 강좌 전체가 모인다)."""
    if not course:
        return ""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT v.week, c.page, c.text FROM chunks c JOIN videos v ON v.id = c.video_id "
                           "WHERE v.course = ? AND c.kind = 'slide' AND v.week IS NOT NULL ORDER BY v.week, c.video_id, c.page", (str(course),)).fetchall()
    if not rows:
        return ""
    weeks = sorted({r[0] for r in rows})
    earlier = [w for w in weeks if week is None or w <= week]
    pick = week if week in weeks else (max(earlier) if earlier else weeks[0])
    out, total = [], 0
    for w, page, text in rows:
        if w != pick or not text:
            continue
        line = f"[p{page}] {text[:600]}"
        total += len(line) + 1
        if total > limit:
            break
        out.append(line)
    return "\n".join(out)


def _material(video_id: str, db_path=None, course=None, week=None) -> tuple[str, str]:
    """(근거 글, 재료 종류 speech|slides|week|""). 대본이 있으면 대본(시각 포함)과 교재를 같이 준다. 영상에 아무 자료가 없으면 같은 강좌·주차의 강의자료(week)."""
    slides = learn._slides(video_id, db_path, limit=8000)
    try:
        chunks, _ = learn._speech(video_id, db_path)
        return learn._transcript(chunks)[:22000] + ("\n\n[교재]\n" + slides if slides else ""), "speech"
    except learn.NoSpeech:
        if slides:
            return slides, "slides"
    meta = corpus.get_meta(video_id, db_path)
    text = _week_slides(meta["course"] or course, meta["week"] if meta["week"] is not None else week, db_path)
    return (text, "week") if text else ("", "")


def _parse(raw: str) -> list[dict]:
    m = re.search(r"\[.*\]", raw or "", re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        try:
            data = json.loads(re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", m.group(0)))          # 수식의 역슬래시가 JSON을 깨는 일이 있다 (server/tidy.py와 같은 처리)
        except json.JSONDecodeError:
            return []
    if not isinstance(data, list):
        return []
    return [{"q": str(d.get("q", "")).strip(), "a": str(d.get("a", "")).strip()} for d in data if isinstance(d, dict)]


def generate(video_id: str, *, llm=None, db_path=None, course=None, week=None) -> list[dict]:
    """AI 항목만 새로 만든다(교수자가 고친 항목은 그대로, 그와 같은 질문은 빼고). 재료가 없으면 아무것도 하지 않는다."""
    text, basis = _material(video_id, db_path, course, week)
    if not text:
        return load(video_id, db_path)
    ask = llm or (lambda m: gateway.chat(m, max_tokens=2500))
    raw = ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"[강의 근거]\n{text}\n\nN={N_ITEMS}"}])
    hits = [{"text": text}]
    keep = [r for r in load(video_id, db_path) if r["prof"]]
    seen = {_norm(r["q"]) for r in keep}
    new = []
    for it in _parse(str(raw)):
        if not it["q"] or not it["a"] or len(it["q"]) > MAX_Q or _norm(it["q"]) in seen:
            continue
        a, _ = verify.trim(it["a"][:MAX_A], hits, it["q"])                  # 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다
        if a.strip():
            seen.add(_norm(it["q"]))
            new.append({"q": it["q"], "a": a.strip()})
    if not new:                                                             # 모델 답이 깨졌다: 지금 목록과 재료 기록을 그대로 두어 조금 뒤에 다시 만든다 (빈 목록으로 굳지 않게)
        _failed[(str(db_path), video_id)] = time.monotonic()
        return load(video_id, db_path)
    _failed.pop((str(db_path), video_id), None)
    day = time.strftime("%Y-%m-%d")
    with corpus.connect(db_path) as con:
        con.execute("DELETE FROM faq WHERE video_id=? AND prof=0", (video_id,))
        base = len(keep)
        con.executemany("INSERT INTO faq(video_id, q, a, prof, ord, day) VALUES (?,?,?,0,?,?)",
                        [(video_id, it["q"], it["a"], base + i, day) for i, it in enumerate(new[:N_ITEMS])])
        con.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (_basis_key(video_id), basis))
    return load(video_id, db_path)


def items(video_id: str, *, llm=None, db_path=None, course=None, week=None) -> list[dict]:
    """학생·교수자가 보는 목록. 아직 없거나, 교재만으로 만든 뒤 대본이 생겼으면 그때 (다시) 만든다. 같은 영상을 동시에 만들지 않는다."""
    with _guard:
        lock = _locks.setdefault(video_id, threading.Lock())
    with lock:
        rows = load(video_id, db_path)
        with corpus.connect(db_path) as con:
            r = con.execute("SELECT value FROM meta WHERE key=?", (_basis_key(video_id),)).fetchone()
        basis = r[0] if r else None
        rank = {"week": 1, "slides": 2, "speech": 3}
        now = _material(video_id, db_path, course, week)[1] if basis in (None, "week", "slides") else basis
        stale = basis in rank and rank.get(now, 0) > rank[basis]              # 더 나은 재료가 생겼다(주차 자료 → 이 영상의 교재 → 대본): AI 항목만 다시 만든다
        if ((basis is None and now) or stale) and time.monotonic() - _failed.get((str(db_path), video_id), -RETRY_SEC) >= RETRY_SEC:
            return generate(video_id, llm=llm, db_path=db_path, course=course, week=week)
        return rows


def save(video_id: str, new_items: list[dict], db_path=None) -> list[dict]:
    """교수자가 고친 목록 전체를 그대로 저장한다(순서 포함). prof는 교수자가 고치거나 새로 쓴 항목이다."""
    clean = [{"q": " ".join(str(i.get("q", "")).split())[:MAX_Q], "a": str(i.get("a", "")).strip()[:MAX_A], "prof": True} for i in new_items[:MAX_ITEMS]]          # 교수님이 저장한 목록은 고쳤든 안 고쳤든 모두 확인을 거친 것이다 (다시 만들어도 남는다)
    clean = [i for i in clean if i["q"] and i["a"]]
    day = time.strftime("%Y-%m-%d")
    with corpus.connect(db_path) as con:
        con.execute("DELETE FROM faq WHERE video_id=?", (video_id,))
        con.executemany("INSERT INTO faq(video_id, q, a, prof, ord, day) VALUES (?,?,?,?,?,?)",
                        [(video_id, i["q"], i["a"], int(i["prof"]), n, day) for n, i in enumerate(clean)])
        con.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING", (_basis_key(video_id), "manual"))
    return load(video_id, db_path)
