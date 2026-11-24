"""받아쓰기(STT)가 소리가 비슷한 다른 말로 틀리게 적은 전문 용어를, 같은 영상의 강의자료에 나오는 용어로 고친다 (T30d, F30, F72).
예: 재무회계 강의에서 「리스료」가 「리스율」「리스트」「리스류」로 적힌 곳. 용어는 영상마다 그 영상의 강의자료에서 뽑으므로 다른 과목의 같은 소리(알고리즘의 「리스트」)는 건드리지 않는다.
원칙: 모델에게는 바꿀 곳 목록만 받고, 그중 받아쓰기 오류 교정으로 볼 수 있는 것(글자가 한두 개 다른 것)만 원문에 반영한다. 뜻이 비슷한 말로 고쳐 쓰거나 말을 보탠 것은 버린다."""
import difflib
import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from . import config, corpus, gateway

_log = logging.getLogger("snowmate.terms")
VERSION = "1"
MAX_SLIDE_CHARS = 14000
MAX_TERMS = 80
MIN_SOUND = 0.75                      # 글자가 두 개 다른 변경은 소리(자모)가 이만큼 닮아야 인정한다
WORKERS = 6
_JOSA = "을를은는이가과와의도에로들만"
_PUNCT = re.compile(r"[\s.,!?;:'\"()\[\]]")

GLOSSARY_SYSTEM = "\n".join([
    "강의자료 글에서 이 강의의 전문 용어(개념·계정·기법의 이름)를 뽑는다.",
    f"- 가장 중요한 순서로 최대 {MAX_TERMS}개, 한 줄에 하나만 쓴다. 설명이나 번호는 쓰지 않는다.",
    "- 글의 띄어쓰기가 깨져 있으면 올바르게 띄어 쓴다.",
    "- 일반적인 낱말(계약, 경우, 내용)은 뽑지 않는다.",
])
FIX_SYSTEM = "\n".join([
    "다음은 대학 강의를 음성 인식으로 받아쓴 글이다. 소리가 비슷한 다른 말로 잘못 받아써진 전문 용어를, 아래 [용어 목록]의 말로 고칠 곳만 찾아 알려 준다.",
    "- 목록에 있는 용어와 소리가 비슷한데 뜻이 맞지 않게 적힌 낱말만 찾는다 (예: 용어가 「리스료」인데 「리스율」「리스트」「리스류」로 적힌 경우).",
    "- 문장의 흐름으로 보아 원래 그 용어를 말한 것이 분명할 때만 고르고, 조금이라도 확신이 없으면 고르지 않는다.",
    "- 뜻이 비슷한 다른 말로 바꾸거나 낱말을 보태거나 지우지 않는다. 용어가 아닌 낱말, 말투, 숫자, 영어 낱말은 고르지 않는다.",
    '- 답은 JSON 배열 하나만 쓴다: [{"old": "받아쓴 글에 있는 그대로의 낱말", "new": "고친 낱말"}]. 고칠 곳이 없으면 [] 이다.',
])


def _slide_text(video_id: str, db_path=None) -> str:
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT text FROM chunks WHERE video_id=? AND kind='slide' ORDER BY page", (video_id,)).fetchall()
    return " ".join(r[0] for r in rows)[:MAX_SLIDE_CHARS]


def glossary(video_id: str, db_path=None, *, chat=None) -> list[str]:
    """이 영상의 강의자료에서 뽑은 용어 목록 (강의자료 글이 같으면 캐시). 강의자료가 없으면 빈 목록."""
    text = _slide_text(video_id, db_path)
    if len(text) < 200:
        return []
    key = f"terms:{VERSION}:{hashlib.sha1(text.encode('utf-8')).hexdigest()}"
    hit = corpus.cache_get(key, db_path)
    if hit is not None:
        return [t for t in hit.split("\n") if t]
    out = (chat or gateway.chat)([{"role": "system", "content": GLOSSARY_SYSTEM}, {"role": "user", "content": text}],
                                 **({} if chat else {"max_tokens": 1200, "model": config.TERMS_MODEL}))
    terms = []
    for line in str(out).splitlines():
        t = re.sub(r"^[\s\-\*\d\.\)]+", "", line).strip()
        if 2 <= len(t) <= 30 and t not in terms:
            terms.append(t)
    terms = terms[:MAX_TERMS]
    corpus.cache_put(key, "\n".join(terms), db_path)
    return terms


def _jamo(s: str) -> str:
    """한글을 자모로 풀어 소리의 모양으로 비교한다 (받아쓰기 오류는 소리가 비슷한 다른 말이다)."""
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            out += [chr(0x1100 + c // 588), chr(0x1161 + (c % 588) // 28)]
            if c % 28:
                out.append(chr(0x11A7 + c % 28))
        else:
            out.append(ch)
    return "".join(out)


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _touches_particle(x: str, y: str) -> bool:
    """바뀐 글자 중 조사·복수 접미사(들)·한글이 아닌 글자(영문, 숫자)가 있는가: 그런 변경은 용어 교정이 아니다."""
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if (i2 >= len(x) - 1 and any(c in _JOSA for c in x[i1:i2])) or any(not ("가" <= c <= "힣") for c in x[i1:i2] + y[j1:j2]):
            return True          # 조사는 낱말 끝에서만 센다 (「부의금융」의 「의」는 조사가 아니다)
    return False


def is_term_fix(old: str, new: str) -> bool:
    """받아쓰기 오류를 고친 것으로 인정할 변경인가: 띄어쓰기·문장부호만 다른 것은 아니고, 글자가 한 개 다르거나
    (두 개면 길이가 같고 소리까지 닮아야) 한다. 뜻이 비슷한 다른 말로 고쳐 쓴 것(「특정되는」→「식별되는」), 말을 보태거나 지우는 것
    (「이용자」→「리스이용자」), 조사를 바꾸거나 지우는 것(「문제들」→「문제」)은 인정하지 않는다."""
    x, y = _PUNCT.sub("", old), _PUNCT.sub("", new)
    if len(x) > 2 and len(y) > 2 and x[-1] != y[-1] and x[-1] in _JOSA and y[-1] in _JOSA:
        x, y = x[:-1], y[:-1]                    # 용어가 바뀌면 조사도 따라 바뀐다 (율을→료를): 조사를 뺀 낱말로 비교한다
    if not x or not y or x == y or _touches_particle(x, y):
        return False
    if any(y[i] == y[i + 1] and y[i:i + 2] not in x for i in range(len(y) - 1)):
        return False                             # 글자가 겹쳐 생긴 변경 (「리스료료」)
    d = _edit_distance(x, y)
    if d == 1:
        return True
    return d == 2 and len(x) == len(y) and difflib.SequenceMatcher(None, _jamo(x), _jamo(y), autojunk=False).ratio() >= MIN_SOUND


def changes(old: str, new: str) -> list[tuple[str, str]]:
    """어절 단위로 바뀐 곳 [(전, 후)]."""
    a, b = old.split(), new.split()
    return [(" ".join(a[i1:i2]), " ".join(b[j1:j2]))
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal"]


def grounded(old: str, new: str, terms: list[str]) -> bool:
    """고친 말이 강의자료의 용어(또는 그 낱말)를 새로 담고 있는가: 용어를 만드는 교정만 받는다 (「리스료라는」→「리스라는」처럼 용어를 지우는 것은 받지 않는다)."""
    o, n = _PUNCT.sub("", old), _PUNCT.sub("", new)
    full = {_PUNCT.sub("", t) for t in terms}
    if any(len(t) >= 4 and t in o for t in full):
        return False                                           # 원문이 이미 용어 목록의 용어다 (「연장선택권」을 「종료선택권」으로 바꾸는 식으로 용어를 다른 용어로 바꾸지 않는다)
    parts = full | {w for t in terms for w in t.split() if len(w) >= 2}
    return any(len(p) >= 2 and p in n and p not in o for p in parts)


def _parse_edits(out: str) -> list[tuple[str, str]]:
    m = re.search(r"\[.*\]", str(out), re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except ValueError:
        return []
    edits = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and isinstance(it.get("old"), str) and isinstance(it.get("new"), str):
            edits.append((it["old"].strip(), it["new"].strip()))
    return edits


def _replace_all(text: str, old: str, new: str) -> str:
    """text 안의 old를 모두 new로 바꾼다. 이미 그 자리에 new가 있으면 건드리지 않는다 (「리스」→「리스료」가 「리스료」를 「리스료료」로 만들지 않게)."""
    return re.sub(re.escape(old), lambda m: m.group(0) if text.startswith(new, m.start()) else new, text)


def fix_text(text: str, terms: list[str], *, chat=None) -> str:
    """한 덩어리의 받아쓰기 글을 고친다. 모델이 알려 준 (이전 → 이후) 중 받아쓰기 오류 교정으로 인정되는 것만, 원문에 그 낱말이 실제로 있을 때 바꾼다."""
    if not terms or len(text) < 10:
        return text
    user = "[용어 목록]\n" + "\n".join(terms) + "\n\n[받아쓰기]\n" + text
    try:
        out = (chat or gateway.chat)([{"role": "system", "content": FIX_SYSTEM}, {"role": "user", "content": user}],
                                     **({} if chat else {"max_tokens": 600, "model": config.TERMS_MODEL}))
    except Exception:
        _log.exception("용어 보정 호출이 실패했어요 (원문을 둡니다)")
        return text
    original = text
    for old, new in _parse_edits(out):
        if old and old in text and is_term_fix(old, new) and grounded(old, new, terms):
            text = _replace_all(text, old, new)
    if any(a == b and a + b not in original for a, b in zip(text, text[1:])):
        return original                          # 여러 교정이 겹쳐 글자가 겹친 것(「리스료료」)은 믿지 않고 원문을 둔다
    return text


BATCH = 5                             # 한 번의 모델 호출에 담는 청크 수: 청크마다 부르면 영상 하나에 80번이라 시간(17.5초)과 크레딧(약 81)이 컸다 (F81)
BATCH_SYSTEM = FIX_SYSTEM.replace("고칠 곳만 찾아 알려 준다.", "고칠 곳만 찾아 알려 준다. 받아쓴 글은 [1], [2]처럼 번호가 붙은 여러 덩어리다.").replace(
    '[{"old": "받아쓴 글에 있는 그대로의 낱말", "new": "고친 낱말"}]', '[{"i": 덩어리 번호, "old": "그 덩어리에 있는 그대로의 낱말", "new": "고친 낱말"}]')


def fix_batch(texts: list[str], terms: list[str], *, chat=None) -> list[str]:
    """여러 덩어리를 한 번에 모델에게 보여 주고, 바꿀 곳 목록을 받아 덩어리마다 검사해 반영한다. 호출이 실패하면 모두 원문."""
    todo = [i for i, t in enumerate(texts) if len(t) >= 10]
    if not terms or not todo:
        return list(texts)
    body = "\n\n".join(f"[{n + 1}]\n{texts[i]}" for n, i in enumerate(todo))
    user = "[용어 목록]\n" + "\n".join(terms) + "\n\n[받아쓰기]\n" + body
    try:
        out = (chat or gateway.chat)([{"role": "system", "content": BATCH_SYSTEM}, {"role": "user", "content": user}],
                                     **({} if chat else {"max_tokens": 900, "model": config.TERMS_MODEL}))
    except Exception:
        _log.exception("용어 보정 호출이 실패했어요 (원문을 둡니다)")
        return list(texts)
    result = list(texts)
    by_chunk: dict[int, list[tuple[str, str]]] = {}
    m = re.search(r"\[.*\]", str(out), re.S)
    try:
        items = json.loads(m.group(0)) if m else []
    except ValueError:
        items = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and isinstance(it.get("i"), int) and isinstance(it.get("old"), str) and isinstance(it.get("new"), str) and 1 <= it["i"] <= len(todo):
            by_chunk.setdefault(todo[it["i"] - 1], []).append((it["old"].strip(), it["new"].strip()))
    for idx, edits in by_chunk.items():
        original = text = texts[idx]
        for old, new in edits:
            if old and old in text and is_term_fix(old, new) and grounded(old, new, terms):
                text = _replace_all(text, old, new)
        if any(a == b and a + b not in original for a, b in zip(text, text[1:])):
            continue                                              # 글자가 겹친 결과는 믿지 않고 원문을 둔다
        result[idx] = text
    return result


def fix_many(texts: list[str], terms: list[str], *, chat=None, workers: int = WORKERS, progress=None) -> list[str]:
    """청크 목록을 BATCH개씩 묶어 병렬로 보정한다. progress(끝난 묶음 수, 전체 묶음 수)."""
    if not terms:
        return list(texts)
    groups = [texts[i:i + BATCH] for i in range(0, len(texts), BATCH)]
    done = [0]

    def one(g):
        out = fix_batch(g, terms, chat=chat)
        done[0] += 1
        if progress:
            progress(done[0], len(groups))
        return out
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        parts = list(pool.map(one, groups))
    return [t for part in parts for t in part]


def correct_later(video_id: str, db_path=None) -> None:
    """강의자료가 받아쓰기보다 늦게 올라온 영상의 대본을 백그라운드에서 고친다 (올리는 요청을 느리게 하지 않는다). 실패해도 대본은 그대로다."""
    import os
    import threading
    if db_path is not None or os.environ.get("SNOWMATE_NO_WARM"):
        return

    def run():
        try:
            r = correct_video(video_id)
            _log.info("용어 보정 %s: 용어 %d개, 청크 %d개 중 %d개 고침", video_id, len(r["terms"]), r["chunks"], r["changed"])
        except Exception:
            _log.exception("용어 보정에 실패했어요 (대본은 그대로예요)")
    threading.Thread(target=run, daemon=True).start()


def correct_video(video_id: str, db_path=None, *, apply: bool = True, chat=None, embedder=None) -> dict:
    """저장된 영상의 대본 청크를 고친다. apply=False면 바뀔 곳만 알려 준다. 반환: {terms, chunks, changed, changes:[(청크 번호, 전, 후)]}."""
    terms = glossary(video_id, db_path, chat=chat)
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, text FROM chunks WHERE video_id=? AND kind='speech' ORDER BY start", (video_id,)).fetchall()
    fixed = fix_many([r[1] for r in rows], terms, chat=chat)
    diffs, upd = [], []
    for (cid, old), new in zip(rows, fixed):
        if new != old:
            upd.append((cid, new))
            diffs += [(cid, a, b) for a, b in changes(old, new)]
    if apply and upd:
        import numpy as np
        vecs = (embedder or gateway.embed)([t for _, t in upd])
        with corpus.connect(db_path) as con:
            con.executemany("UPDATE chunks SET text=?, embedding=? WHERE id=?",
                            [(t, np.asarray(v, dtype=np.float32).tobytes(), cid) for (cid, t), v in zip(upd, vecs)])
    return {"terms": terms, "chunks": len(rows), "changed": len(upd), "changes": diffs}
