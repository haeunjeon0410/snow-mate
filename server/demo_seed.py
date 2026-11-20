"""시연용 가상 질문 자동 만들기 (내 PC 시연 모드이거나 DEMO_SEED=1일 때만): 강의자료가 올라오면, 질문이 하나도 없는 영상에 자료의 쪽 글에서 AI로 가상 학생 질문을 만들어 synthetic=1로 저장한다.
새 과목의 교수자 화면이 비어 보이지 않게 하려는 것이다. 실제 학생의 질문이 아니고 화면에 「가상 데이터」 배지가 뜬다. 질문이 이미 있는 영상(실제든 가상이든)은 건드리지 않는다.
시점(t)은 자료에 영상 시간이 없어서 쪽 번호를 영상 길이(대본이 있으면 대본의 끝, 없으면 50분)에 비례해 놓은 지어낸 값이다. 모델 호출은 영상마다 한 번이다."""
import json
import logging
import os
import random
import re
import threading
import time

from . import config, corpus, gateway

_log = logging.getLogger("snowmate.demo_seed")
DEFAULT_MINUTES = 50
PREFIX = ["", "", "근데 ", "혹시 ", "아 "]
SYSTEM = ("너는 대학 강의를 듣는 학생들이 영상을 보다가 실제로 할 법한 질문을 만든다. 아래 [강의 자료]의 쪽(P번호)을 읽고 JSON 한 개만 낸다: "
          '{"in":[{"page":쪽번호,"q":"질문"}, ...], "beyond":["질문", ...]}. '
          "in: 그 쪽 내용을 이해하려는 질문을 정확히 N개 만든다(쪽이 적어도 N개를 채운다, 서로 다른 쪽에 골고루, 구어체, 한 문장, 자료의 용어를 그대로 쓰기도 하고 학생식으로 풀어 쓰기도 함). "
          "beyond: 자료에는 없지만 이 과목 주제인 심화·확장 질문 4개. 이름, 학번, 연락처 같은 개인정보는 넣지 않는다. JSON 밖의 글은 쓰지 않는다.")
_lock = threading.Lock()
_busy: set[str] = set()


def enabled() -> bool:
    """DEMO_SEED=1이면 켜고 0이면 끈다. 정하지 않으면 「내 PC 시연」 모드(OPEN_INSTRUCTOR=1)일 때만 켜진다: 교수자 접근 코드를 두는 실제 운영에서는 가상 질문이 들어가지 않는다."""
    v = os.environ.get("DEMO_SEED")
    return v == "1" if v in ("0", "1") else os.environ.get("OPEN_INSTRUCTOR") == "1"


def parse(reply: str, pages: set[int]) -> tuple[list[dict], list[str]]:
    m = re.search(r"\{.*\}", reply or "", re.S)
    data = json.loads(m.group(0)) if m else {}
    ins = [{"page": int(i["page"]), "q": str(i["q"]).strip()} for i in data.get("in", []) if isinstance(i, dict) and str(i.get("page", "")).isdigit()
           and int(i["page"]) in pages and str(i.get("q", "")).strip()]
    beyond = [str(q).strip() for q in data.get("beyond", []) if isinstance(q, str) and q.strip()]
    return ins, beyond


def build(ins: list[dict], beyond: list[str], pages: list[int], duration: float, seed: int, today=None) -> list[dict]:
    rng = random.Random(seed)
    lo, hi = min(pages), max(pages)
    span = max(1, hi - lo)
    today = today or time.time()
    day = lambda: time.strftime("%Y-%m-%d", time.localtime(today - 86400 * rng.randrange(7)))
    at = lambda page: float(max(0, min(duration, duration * (page - lo) / span + rng.randint(-40, 40))))
    hot = set(rng.sample(range(len(ins)), k=min(3, len(ins))))          # 여러 학생이 같은 것을 묻는 구간 3곳
    rows = []
    for n, it in enumerate(ins):
        for c in range(rng.randint(4, 7) if n in hot else 1):
            rows.append({"text": (it["q"] if c == 0 else rng.choice(PREFIX) + it["q"]), "t": at(it["page"]), "outcome": "answered", "day": day()})
    for q in beyond:
        rows.append({"text": q, "t": float(rng.randint(int(duration * 0.1), int(duration * 0.9))), "outcome": "insufficient", "day": day()})
    rng.shuffle(rows)
    return rows


def materials(video_id: str, max_pages: int = 40, db_path=None):
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise ValueError(f"서버에 이 영상의 강의 내용이 없어요: {video_id}")
    chunks, _ = loaded
    slides = sorted((c for c in chunks if c["kind"] == "slide"), key=lambda c: c["page"])
    speech_end = max((c["end"] for c in chunks if c["kind"] == "speech"), default=None)
    if not slides:
        raise ValueError("강의자료(슬라이드)가 없어서 질문을 만들 재료가 없어요")
    step = max(1, len(slides) // max_pages)
    return slides[::step][:max_pages], speech_end


def generate(video_id: str, n: int = 24, minutes: float = DEFAULT_MINUTES, seed: int = 7, chat=None, db_path=None) -> int:
    """이 영상의 가상 질문을 만들어 저장하고 개수를 돌려준다. 재료(슬라이드)가 없거나 모델이 질문을 못 만들면 ValueError."""
    slides, speech_end = materials(video_id, db_path=db_path)
    text = "\n".join(f"P{c['page']}: {c['text'][:450]}" for c in slides)
    ask = chat or (lambda m: gateway.chat(m, max_tokens=2500, model=config.INSIGHT_MODEL))
    reply = ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"[강의 자료]\n{text}\n\nN={n}"}])
    pages = [c["page"] for c in slides]
    ins, beyond = parse(reply, set(pages))
    if not ins:
        raise ValueError("모델이 질문을 만들지 못했어요")
    return corpus.seed_questions(video_id, build(ins, beyond, pages, speech_end or minutes * 60, seed), db_path)


def has_questions(video_id: str, db_path=None) -> bool:
    with corpus.connect(db_path) as con:
        return con.execute("SELECT 1 FROM questions WHERE video_id=? LIMIT 1", (video_id,)).fetchone() is not None


def maybe(video_id: str, chat=None, db_path=None) -> bool:
    """DEMO_SEED가 켜져 있고 이 영상에 질문이 하나도 없으면 가상 질문을 만든다 (오류는 기록만 하고 넘긴다). 만들었으면 True."""
    if not enabled() or video_id.startswith("pdf-"):         # pdf-…는 영상이 아니라 강좌의 다른 자료다(영상 목록에 안 나온다): 가상 질문을 만들면 모델 호출만 헛된다 (21개 자료에 810개가 만들어져 있었다)
        return False
    with _lock:
        if video_id in _busy:
            return False
        _busy.add(video_id)
    try:
        if has_questions(video_id, db_path):
            return False
        n = generate(video_id, chat=chat, db_path=db_path)
        _log.info("가상 질문 %d개를 넣었어요: %s", n, video_id)
        return True
    except Exception:
        _log.exception("가상 질문을 만들지 못했어요: %s", video_id)
        return False
    finally:
        with _lock:
            _busy.discard(video_id)


def later(video_id: str) -> None:
    """백그라운드로 한다 (자료를 올린 학생을 기다리게 하지 않는다)."""
    if enabled():
        threading.Thread(target=maybe, args=(video_id,), daemon=True).start()


def sweep(db_path=None) -> None:
    """서버를 켤 때: 자료는 있는데 질문이 없는 영상 전부에 한다 (하나씩 차례로, 백그라운드)."""
    if not enabled():
        return

    def run():
        with corpus.connect(db_path) as con:
            con.execute("DELETE FROM questions WHERE synthetic=1 AND video_id LIKE 'pdf-%'")          # 예전에 헛되이 만든 가상 질문을 치운다 (가상이라 지워도 실제 기록은 그대로)
            ids = [r[0] for r in con.execute("SELECT DISTINCT video_id FROM chunks WHERE kind='slide' AND video_id NOT LIKE 'pdf-%'").fetchall()]
        for vid in ids:
            maybe(vid, db_path=db_path)
    threading.Thread(target=run, daemon=True).start()
