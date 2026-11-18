"""받아쓴 교수님 설명으로 자막(.srt)과 스크립트(.txt)를 만든다 (T30g, spec 4).
저장된 대본 청크(약 60초, 앞 청크와 한 문장 겹침)에서 겹치는 문장을 빼고 문장 단위로 되돌린 뒤, 청크 안에서 글자 수에 비례해 문장 시각을 어림한다.
그래서 청크 시작 시각은 정확하고 문장 시각은 어림값이다(영상 시계와 대개 몇 초 안, 측정하지 않았다). 자막 파일은 교수자가 확인하고 고치도록 내려 준다."""
import difflib
import re
import textwrap

from . import corpus

_SPLIT = re.compile(r"(?<=[.!?。])\s+")
LINE_CHARS = 28                      # 자막 한 줄의 글자 수(한글 기준), 두 줄까지
MIN_CUE_SEC = 1.2


def _same_sentence(a: str, b: str) -> bool:
    a, b = re.sub(r"\s", "", a), re.sub(r"\s", "", b)
    return a == b or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8          # 용어 보정이 청크마다 따로 되어 겹친 문장이 조금 다를 수 있다


def segments(video_id: str, db_path=None) -> list[dict]:
    """문장 목록 [{start, end, text}] (겹침 제거, 시간순)."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT start, end, text FROM chunks WHERE video_id=? AND kind='speech' ORDER BY start", (video_id,)).fetchall()
    out, prev_last, last_end = [], None, 0.0
    for start, end, text in rows:
        sents = [s.strip() for s in _SPLIT.split(text or "") if s.strip()]
        if prev_last is not None and sents and _same_sentence(sents[0], prev_last):
            sents = sents[1:]                     # 앞 청크의 마지막 문장과 겹치는 첫 문장
        total = sum(len(s) for s in sents) or 1
        t = min(max(float(start), last_end), float(end))                 # 앞 청크가 끝난 시각보다 앞서지 않게 (청크는 한 문장 겹치므로 시작이 조금 앞설 수 있다)
        span, used = float(end) - t, 0
        for s in sents:
            a = t + span * used / total
            used += len(s)
            out.append({"start": a, "end": t + span * used / total, "text": s})
        if sents:
            last_end = out[-1]["end"]
        prev_last = ([x.strip() for x in _SPLIT.split(text or "") if x.strip()] or [prev_last])[-1]
    return out


def _stamp(sec: float, comma: bool = True) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{',' if comma else '.'}{ms:03d}"


CUE_CHARS = 2 * LINE_CHARS            # 자막 하나의 최대 글자 수 (두 줄)


def _pieces(text: str) -> list[str]:
    """긴 문장을 자막 하나(두 줄)에 들어갈 길이로 나눈다: 쉼표 뒤에서 끊는 쪽을 먼저 보고, 없으면 낱말 경계에서 끊는다."""
    if len(text) <= CUE_CHARS:
        return [text]
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > CUE_CHARS:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
        if cur.endswith(",") and len(cur) >= LINE_CHARS:           # 쉼표에서 쉬어 간다
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def _wrap(text: str) -> str:
    """한 자막을 두 줄까지로 나눈다."""
    lines = textwrap.wrap(text, width=LINE_CHARS, break_long_words=False, break_on_hyphens=False) or [text]
    if len(lines) > 2:
        lines = [lines[0], " ".join(lines[1:])]
    return "\n".join(lines)


def _cues(segs: list[dict]) -> list[dict]:
    cues = []
    for s in segs:
        parts = _pieces(s["text"])
        total = sum(len(p) for p in parts) or 1
        used = 0
        for p in parts:
            a = s["start"] + (s["end"] - s["start"]) * used / total
            used += len(p)
            cues.append({"start": a, "end": s["start"] + (s["end"] - s["start"]) * used / total, "text": p})
    return cues


def to_srt(segs: list[dict]) -> str:
    cues, out = _cues(segs), []
    for i, c in enumerate(cues):
        start, end = c["start"], c["end"]
        if end - start < MIN_CUE_SEC:
            end = start + MIN_CUE_SEC
        if i + 1 < len(cues) and cues[i + 1]["start"] > start:
            end = min(end, cues[i + 1]["start"])                  # 다음 자막과 겹치지 않게
        out.append(f"{i + 1}\n{_stamp(start)} --> {_stamp(max(end, start + 0.2))}\n{_wrap(c['text'])}\n")
    return "\n".join(out)


def to_txt(segs: list[dict], block_sec: float = 60.0) -> str:
    """읽기 좋은 스크립트: 약 1분마다 [분:초] 표시와 함께 문단을 나눈다."""
    paras, cur, cur_start = [], [], None
    for s in segs:
        if cur_start is None:
            cur_start = s["start"]
        elif s["start"] - cur_start >= block_sec and cur:
            paras.append((cur_start, " ".join(cur)))
            cur, cur_start = [], s["start"]
        cur.append(s["text"])
    if cur:
        paras.append((cur_start or 0.0, " ".join(cur)))
    return "\n\n".join(f"[{int(t // 60):02d}:{int(t % 60):02d}] {p}" for t, p in paras) + ("\n" if paras else "")


def files(video_id: str, db_path=None) -> dict:
    """{srt, txt, cues}. 받아쓴 내용이 없으면 cues가 0이고 두 글은 비어 있다."""
    segs = segments(video_id, db_path)
    return {"srt": to_srt(segs), "txt": to_txt(segs), "cues": len(segs)}
