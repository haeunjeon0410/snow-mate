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
VERSION = "2"
MAX_SLIDE_CHARS = 40000              # 자료 전체에서 고르게 뽑는다: 앞 14,000자만 보면 여러 차시가 나눠 쓰는 긴 자료(알고리즘 5-Graph 130쪽)의 뒷부분 용어가 빠졌다 (ADR-0065)
MAX_TERMS = 120
MIN_SOUND = 0.75                      # 글자가 두 개 다른 변경은 소리(자모)가 이만큼 닮아야 인정한다
WORKERS = 6
_JOSA = "을를은는이가과와의도에로들만"
_PUNCT = re.compile(r"[\s.,!?;:'\"()\[\]]")

GLOSSARY_SYSTEM = "\n".join([
    "강의자료 글에서 이 강의의 전문 용어(개념·계정·기법의 이름)를 뽑는다.",
    f"- 가장 중요한 순서로 최대 {MAX_TERMS}개, 한 줄에 하나만 쓴다. 설명이나 번호는 쓰지 않는다.",
    "- 글의 띄어쓰기가 깨져 있으면 올바르게 띄어 쓴다.",
    "- 일반적인 낱말(계약, 경우, 내용)은 뽑지 않는다.",
    "- 용어는 강의자료에 쓰인 그대로 쓴다. 영어 용어를 한국어로 옮기지 않는다.",
    "- 영어 용어를 강의에서 한국어 소리로 읽어 말할 법하면, 그 한글 표기도 다음 줄에 따로 쓴다 (예: greedy 다음 줄에 그리디).",
])
FIX_SYSTEM = "\n".join([
    "다음은 대학 강의를 음성 인식으로 받아쓴 글이다. 소리가 비슷한 다른 말로 잘못 받아써진 전문 용어를, 아래 [용어 목록]의 말로 고칠 곳만 찾아 알려 준다.",
    "- 목록에 있는 용어와 소리가 비슷한데 뜻이 맞지 않게 적힌 낱말만 찾는다 (예: 용어가 「리스료」인데 「리스율」「리스트」「리스류」로 적힌 경우).",
    "- 문장의 흐름으로 보아 원래 그 용어를 말한 것이 분명할 때만 고르고, 조금이라도 확신이 없으면 고르지 않는다.",
    "- 뜻이 비슷한 다른 말로 바꾸거나 낱말을 보태거나 지우지 않는다. 용어가 아닌 낱말, 말투, 숫자는 고르지 않는다.",
    "- 영어 낱말은 목록의 영어 약어와 대문자 한 글자만 다르게 적힌 경우만 고른다 (예: 용어가 「NP」인데 「MP」로 적힌 경우).",
    '- 답은 JSON 배열 하나만 쓴다: [{"old": "받아쓴 글에 있는 그대로의 낱말", "new": "고친 낱말"}]. 고칠 곳이 없으면 [] 이다.',
])


def _slide_text(video_id: str, db_path=None) -> str:
    """강의자료 글. 길면 쪽마다 같은 몫씩 잘라 자료 전체가 들어가게 한다 (앞부분만 들어가지 않게)."""
    with corpus.connect(db_path) as con:
        rows = [r[0] for r in con.execute("SELECT text FROM chunks WHERE video_id=? AND kind='slide' ORDER BY page", (video_id,)).fetchall()]
    if sum(len(t) + 1 for t in rows) > MAX_SLIDE_CHARS and rows:
        share = MAX_SLIDE_CHARS // len(rows)
        rows = [t[:share] for t in rows]
    return " ".join(rows)[:MAX_SLIDE_CHARS]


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
    if terms:                                             # 빈 목록은 저장하지 않는다: 모델이 한 번 빈 답을 주면 그 자료의 용어 보정이 계속 건너뛰어졌다 (12/09 점검)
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


def _acronym_fix(x: str, y: str) -> bool:
    """영문 약어의 대문자 한 글자만 다른가 (「MP」→「NP」, 「DEG」→「DAG」, 「MP하드니스」→「NP하드니스」). 받아쓰기가 영어 약어를 소리가 비슷한 다른 글자로 적은 것이다."""
    if len(x) != len(y):
        return False
    diff = [i for i, (a, b) in enumerate(zip(x, y)) if a != b]
    return len(diff) == 1 and x[diff[0]].isascii() and x[diff[0]].isupper() and y[diff[0]].isascii() and y[diff[0]].isupper()


def is_term_fix(old: str, new: str) -> bool:
    """받아쓰기 오류를 고친 것으로 인정할 변경인가: 띄어쓰기·문장부호만 다른 것은 아니고, 글자가 한 개 다르거나
    (두 개면 길이가 같고 소리까지 닮아야) 한다. 뜻이 비슷한 다른 말로 고쳐 쓴 것(「특정되는」→「식별되는」), 말을 보태거나 지우는 것
    (「이용자」→「리스이용자」), 조사를 바꾸거나 지우는 것(「문제들」→「문제」)은 인정하지 않는다."""
    x, y = _PUNCT.sub("", old), _PUNCT.sub("", new)
    if len(x) > 2 and len(y) > 2 and x[-1] != y[-1] and x[-1] in _JOSA and y[-1] in _JOSA:
        x, y = x[:-1], y[:-1]                    # 용어가 바뀌면 조사도 따라 바뀐다 (율을→료를): 조사를 뺀 낱말로 비교한다
    if x and y and _acronym_fix(x, y):
        return True                              # 영문 약어: 강의자료 용어인지는 grounded가 따로 본다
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
    parts = full | {w for t in terms for w in re.split(r"[\s\-/()]+", t) if len(w) >= 2}      # 「NP-hard」의 「NP」도 용어의 낱말이다
    if any(len(p) >= 2 and p.isascii() and p.isupper() and p in o and p not in n for p in parts):
        return False                                           # 원문의 약어가 이미 강의자료 용어다 (「BFS」를 「DFS」로 바꾸지 않는다: 둘 다 그래프 단원의 용어다, 12/10 점검)
    return any(len(p) >= 2 and p in n and p not in o for p in parts)


def _replace_all(text: str, old: str, new: str) -> str:
    """text 안의 old를 모두 new로 바꾼다. 이미 그 자리에 new가 있으면 건드리지 않는다 (「리스」→「리스료」가 「리스료」를 「리스료료」로 만들지 않게)."""
    return re.sub(re.escape(old), lambda m: m.group(0) if text.startswith(new, m.start()) else new, text)


def acronym_pair(old: str, new: str) -> tuple[str, str] | None:
    """영문 약어 교정이면 바뀐 약어 둘 (「MP이다,」→「NP이다,」이면 ("MP", "NP")). 아니면 None."""
    x, y = _PUNCT.sub("", old), _PUNCT.sub("", new)
    if not _acronym_fix(x, y):
        return None
    i = next(k for k, (a, b) in enumerate(zip(x, y)) if a != b)
    lo, hi = i, i + 1
    while lo > 0 and x[lo - 1].isascii() and x[lo - 1].isalnum():
        lo -= 1
    while hi < len(x) and x[hi].isascii() and x[hi].isalnum():
        hi += 1
    return x[lo:hi], y[lo:hi]


def spread_acronyms(texts: list[str], pairs: list[tuple[str, str]]) -> list[str]:
    """한 덩어리에서 인정된 약어 교정(MP→NP)을 같은 강의의 모든 덩어리에 적용한다. 모델은 확신이 없으면 고르지 않아서 같은 오류가 덩어리마다 고쳐지기도, 남기도 했다(12/10: MP 40개 중 6개만).
    약어는 한 강의 안에서 뜻이 바뀌지 않으니 같은 강의 안에서는 모두 바꾼다. 같은 약어를 서로 다른 말로 고친 교정은 쓰지 않는다. 영문자가 앞뒤에 붙은 곳(「MPI」)은 건드리지 않는다."""
    to: dict[str, set[str]] = {}
    for a, b in pairs:
        to.setdefault(a, set()).add(b)
    rules = [(re.compile(rf"(?<![A-Za-z]){re.escape(a)}(?![A-Za-z])"), next(iter(bs))) for a, bs in to.items() if len(bs) == 1 and len(a) >= 2]
    out = []
    for t in texts:
        for rx, b in rules:
            t = rx.sub(b, t)
        out.append(t)
    return out


def _apply(text: str, edits: list[tuple[str, str]], terms: list[str], found: list | None = None) -> str:
    """모델이 알려 준 (이전 → 이후) 중 받아쓰기 오류 교정으로 인정되는 것만, 원문에 그 낱말이 실제로 있을 때 바꾼다. 여러 교정이 겹쳐 글자가 겹치면(「리스료료」) 원문을 둔다.
    found: 인정된 영문 약어 교정을 모은다 (spread_acronyms로 강의 전체에 적용)."""
    original = text
    applied = []
    for old, new in edits:
        if old and old in text and is_term_fix(old, new) and grounded(old, new, terms):
            text = _replace_all(text, old, new)
            applied.append((old, new))
    if any(a == b and a + b not in original for a, b in zip(text, text[1:])):
        return original
    if found is not None:
        found += [p for p in (acronym_pair(o, n) for o, n in applied) if p]
    return text


BATCH = 5                             # 한 번의 모델 호출에 담는 청크 수: 청크마다 부르면 영상 하나에 80번이라 시간(17.5초)과 크레딧(약 81)이 컸다 (F81)
BATCH_SYSTEM = FIX_SYSTEM.replace("고칠 곳만 찾아 알려 준다.", "고칠 곳만 찾아 알려 준다. 받아쓴 글은 [1], [2]처럼 번호가 붙은 여러 덩어리다.").replace(
    '[{"old": "받아쓴 글에 있는 그대로의 낱말", "new": "고친 낱말"}]', '[{"i": 덩어리 번호, "old": "그 덩어리에 있는 그대로의 낱말", "new": "고친 낱말"}]')


def fix_batch(texts: list[str], terms: list[str], *, chat=None, found: list | None = None) -> list[str]:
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
        result[idx] = _apply(texts[idx], edits, terms, found)
    return result


def fix_many(texts: list[str], terms: list[str], *, chat=None, workers: int = WORKERS, progress=None) -> list[str]:
    """청크 목록을 BATCH개씩 묶어 병렬로 보정한다. 인정된 영문 약어 교정은 끝에 모든 청크에 적용한다. progress(끝난 묶음 수, 전체 묶음 수)."""
    if not terms:
        return list(texts)
    groups = [texts[i:i + BATCH] for i in range(0, len(texts), BATCH)]
    done = [0]
    found: list[tuple[str, str]] = []

    def one(g):
        out = fix_batch(g, terms, chat=chat, found=found)
        done[0] += 1
        if progress:
            progress(done[0], len(groups))
        return out
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        parts = list(pool.map(one, groups))
    return spread_acronyms([t for part in parts for t in part], found)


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
        vecs = gateway.embed_many([t for _, t in upd], embedder=embedder)
        with corpus.connect(db_path) as con:          # 고친 청크는 새 번호로 다시 넣는다: 청크 버전(개수, 마지막 번호)이 바뀌어야 벡터 캐시와 요약·퀴즈·챕터 저장분이 고친 대본으로 새로 만들어진다
            for (cid, t), v in zip(upd, vecs):
                con.execute("INSERT INTO chunks(video_id, kind, start, end, page, text, embedding) SELECT video_id, kind, start, end, page, ?, ? FROM chunks WHERE id=?",
                            (t, np.asarray(v, dtype=np.float32).tobytes(), cid))
                con.execute("DELETE FROM chunks WHERE id=?", (cid,))
    return {"terms": terms, "chunks": len(rows), "changed": len(upd), "changes": diffs}
