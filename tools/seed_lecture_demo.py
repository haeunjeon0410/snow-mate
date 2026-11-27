"""시연용: 대본이 있는 강의 하나의 가상 질문을 **대본에서** 만든다 (ADR-0055). 실제 학생의 질문이 아니다(공고 8항): synthetic=1, 화면에 「가상 데이터」 표시.
대본을 몇 분 단위 구간으로 나눠 순서대로 읽히고, 구간마다 그 대목을 듣던 학생이 그 자리에서 물을 질문을 쓰게 한다. 질문의 시점은 그 질문을 낳은 구간 안의 시점이다.
- 예전 가상 질문(server/demo_seed.py)은 강의자료 쪽에서 만들고 시점을 「쪽 번호 비례 × 영상 길이」로 지어냈다. 대본 없이 길이를 50분으로 잡은 74분 강의는 뒤 20분이 비었고,
  같은 문장에 「혹시/아/근데」만 붙여 몇 초 간격으로 되풀이했다(하은 님 11/28: 강의 시작에 13건, 끝날 때 20분 넘게 0건은 말이 안 된다).
- 질문을 먼저 만들고 대본에서 시점을 찾는 방식은 정답 구간 56%였다(F103). 그래서 순서를 뒤집었다: 구간이 먼저고 질문이 그 구간에서 나온다.
두 번 부른다:
  ① 구간마다 무엇을 하는 대목인지(이야기·개념 설명·예제 풀이)와 막히기 쉬운 정도(0~3)를 가르게 한다.
  ② 코드가 그 답으로 구간마다 질문 수를 정하고(이야기 구간은 0, 가장 어려운 예제 구간에 몰린다) 질문마다 꼴과 말투를 정해 준 뒤, 그 자리에 들어갈 질문을 쓰게 한다.
     한 번에 「알아서 고르게」 시키면 모든 구간에 2~3개씩 고르게, 거의 다 「~맞나요?」로 썼다(11/28 첫 시도 59개).
이 강의의 예전 가상 질문만 바꾼다(실제 질문은 건드리지 않는다). 주제 묶음과 순환 시연 데이터(보충 자료, 이어 질문, 신호)는 따로 다시 만든다: tools/warm_topics.py, tools/seed_loop_demo.py.
사용: python -X utf8 -m tools.seed_lecture_demo <영상ID> [--n 55] [--released 2026-11-17] [--seed 7] [--dry]
      --dry: DB에 쓰지 않고 구간별 질문 수와 질문 글만 보여 준다. 모델 두 번(긴 입력): 약 5크레딧."""
import os

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import argparse  # noqa: E402
import datetime as dt  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402

from server import config, corpus, gateway  # noqa: E402

WINDOW_SEC = 180                  # 대본을 읽히는 구간의 길이 (교수자 화면 그래프의 막대와 비슷한 크기)
WINDOW_CHARS = 1300               # 구간마다 모델에 주는 글자 수
ASK_DELAY = (8, 45)               # 학생은 그 말을 듣고 조금 뒤에 묻는다 (초)
DAY_WEIGHTS = (10, 9, 6, 4, 3, 2, 2, 1, 1, 1, 2, 3)      # 강의가 올라온 날부터 며칠 뒤에 물었나: 올라온 직후에 몰리고, 잦아들다가 시험 전에 조금 는다
MAX_PER_WINDOW = 8
# 구간의 종류와 막히기 쉬운 정도 → 질문이 나올 몫. 이야기(인사·공지·복습)는 거의 없고, 가장 어려운 예제 풀이에 몰린다
WEIGHT = {"talk": (0.0, 0.0, 0.3, 0.5), "concept": (0.3, 0.8, 2.0, 4.5), "example": (0.6, 1.2, 3.0, 6.0)}
BEYOND_SHARE = 0.08               # 강의에서 다루지 않는 심화 질문의 몫 (예전 가상 질문의 약 10%와 비슷하게)
# (꼴, 몫, 모델에 주는 말). step은 예제 풀이 구간에서만 쓴다
SHAPES = [("what", 22, "개념이나 용어가 무엇인지 묻는다"), ("why", 18, "왜 그렇게 하는지 묻는다"), ("diff", 10, "헷갈리는 두 가지의 차이를 묻는다"),
          ("confirm", 16, "자기가 이해한 것이 맞는지 확인한다"), ("step", 18, "계산이나 풀이의 한 단계를 다시 묻는다"), ("how", 10, "어떻게 판단하거나 처리하는지 묻는다"),
          ("vague", 6, "무엇이 어려운지 말하지 않고 막연하게 묻는다(「여기 이해가 안 돼요」처럼 그 구간의 용어를 쓰지 않는다)")]
BEYOND = ("beyond", "이 구간의 주제와 이어지지만 교수님이 말하지 않은 심화·확장 내용을 묻는다(실무, 다른 기준, 예외 상황)")
ADMIN = re.compile(r"시험|기말|중간고사|과제|출석|성적|퀴즈|학점")          # 수업 운영 질문은 강의의 질문으로 기록되지 않는다(ADR-0054): 가상 질문에도 넣지 않는다
TONES = [("반말", 30), ("존댓말", 70)]
LENGTHS = [("아주 짧게(15자 안쪽)", 35), ("짧게(30자 안쪽)", 45), ("한 문장(45자 안쪽)", 20)]
MAP_SYSTEM = (
    "아래 [강의 대본]은 몇 분 단위 구간(W번호, 시작~끝 시각)으로 나뉘어 있다. 구간마다 무엇을 하는 대목인지 가른다. "
    'JSON 한 개만 낸다: {"windows": [{"w": 구간 번호, "kind": "talk" 또는 "concept" 또는 "example", "hard": 0~3, "topic": "그 구간의 내용(한국어, 12자 안쪽)"}]}. 모든 구간을 한 번씩 넣는다. '
    "kind: talk은 인사·공지·시험 범위나 일정 안내·지난 시간 복습·잡담이 대부분이라 새 내용이 없는 대목, concept은 새 개념이나 기준을 설명하는 대목, example은 숫자를 넣은 계산·예제 풀이·사례에 적용하는 대목. "
    "hard: 이 강의를 처음 듣는 학생이 막히기 쉬운 정도. 0은 거의 막히지 않음, 1은 가끔, 2는 자주, 3은 이 강의에서 가장 어려운 대목. "
    "이 강의 안에서 서로 견준 값이다: 3은 가장 어려운 서너 구간에만 주고, 구간의 3분의 1 이상은 0이나 1로 둔다(모든 구간을 2로 두지 않는다).")
ASK_SYSTEM = (
    "너는 대학 강의 영상을 보는 학생들이 질문창에 실제로 칠 법한 질문을 만든다(시연용 가상 데이터). "
    "[강의 대본]의 구간마다 [자리]가 정해져 있다. 자리 하나가 학생 한 명의 질문 하나다. 자리마다 정해진 꼴·말투·길이를 지켜, 그 구간에서 교수님이 실제로 말한 내용에 대한 질문을 쓴다.\n"
    "규칙:\n"
    "1. 그 구간에 없는 내용은 묻지 않는다(꼴이 「심화」인 자리만 예외다).\n"
    "2. 「같은 점」 표시가 붙은 자리들은 여러 학생이 같은 데서 막힌 것이다: 그 구간에서 가장 헷갈리는 한 가지를 서로 다른 말로 묻는다. 같은 문장이나 같은 끝맺음을 되풀이하지 않는다.\n"
    "3. 실제 학생처럼 쓴다. 반말은 「~가 뭐야」「왜 ~해?」「~임?」, 존댓말은 「~가 뭐예요?」「왜 ~하는 거죠」「~ 맞나요?」. 교재 문장처럼 길고 매끈하게 쓰지 않고, 「구체적으로 어떤 의미인가요」 같은 판에 박힌 끝맺음을 쓰지 않는다. "
    "물음표를 빼먹기도 하고 「근데」「아」로 시작하기도 한다. 이름·학번 같은 개인정보와 시험 일정·과제·출석 같은 수업 운영 질문은 쓰지 않는다.\n"
    'JSON 한 개만 낸다: {"questions": [{"id": "자리 번호", "q": "질문", "pos": 0부터 1 사이(구간 안에서 그 내용이 나온 자리)}]}. 모든 자리를 한 번씩 채운다. JSON 밖의 글은 쓰지 않는다.')


def fmt(sec: float) -> str:
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def windows(chunks: list[dict], span: float = WINDOW_SEC) -> list[dict]:
    """교수님 설명(대본) 조각을 시간 순으로 span초쯤씩 묶는다 [{start, end, text}]."""
    sp = sorted((c for c in chunks if c["kind"] == "speech"), key=lambda c: c["start"])
    out: list[dict] = []
    for c in sp:
        if out and c["end"] - out[-1]["start"] <= span * 1.25:
            out[-1]["end"] = c["end"]
            out[-1]["text"] += " " + c["text"]
        else:
            out.append({"start": float(c["start"]), "end": float(c["end"]), "text": c["text"]})
    return out


def _json(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def parse_map(reply: str, n_windows: int) -> list[dict]:
    """구간마다 {kind, hard, topic}. 모델이 빠뜨린 구간은 개념 설명·가끔 막힘으로 둔다."""
    got = {}
    for it in _json(reply).get("windows") or []:
        if isinstance(it, dict) and str(it.get("w", "")).lstrip("W").isdigit():
            hard = int(it["hard"]) if str(it.get("hard", "")).isdigit() else 1
            got[int(str(it["w"]).lstrip("W"))] = {"kind": it.get("kind") if it.get("kind") in WEIGHT else "concept", "hard": min(3, max(0, hard)), "topic": str(it.get("topic") or "")[:24]}
    return [got.get(i, {"kind": "concept", "hard": 1, "topic": ""}) for i in range(1, n_windows + 1)]


def quotas(marks: list[dict], n: int, rng: random.Random) -> list[int]:
    """구간마다 질문 수: 몫에 비례해 n개를 나눈다(가장 큰 나머지부터 올림, 구간마다 MAX_PER_WINDOW까지). 몫이 0인 구간은 0이다."""
    w = [WEIGHT[m["kind"]][m["hard"]] * rng.uniform(0.8, 1.25) for m in marks]
    total = sum(w)
    if total <= 0:
        return [0] * len(marks)
    exact = [min(MAX_PER_WINDOW, x / total * n) for x in w]
    out = [int(x) for x in exact]
    for i in sorted(range(len(marks)), key=lambda i: -(exact[i] - out[i])):
        if sum(out) >= n:
            break
        if w[i] > 0 and out[i] < MAX_PER_WINDOW:
            out[i] += 1
    return out


def slots(marks: list[dict], counts: list[int], rng: random.Random) -> list[dict]:
    """질문 자리 [{id, w, shape, note, tone, length, same}]. 꼴·말투·길이는 몫대로 뽑고, 질문이 다섯 개 넘는 구간의 앞 셋은 「같은 점」이다."""
    pick = lambda pairs: rng.choices([p[0] for p in pairs], weights=[p[1] for p in pairs])[0]          # noqa: E731
    out = []
    for i, (m, k) in enumerate(zip(marks, counts), 1):
        shapes = [s for s in SHAPES if s[0] != "step" or m["kind"] == "example"]
        for j in range(k):
            name = rng.choices([s[0] for s in shapes], weights=[s[1] for s in shapes])[0]
            out.append({"id": f"s{len(out) + 1}", "w": i, "shape": name, "note": next(s[2] for s in SHAPES if s[0] == name), "tone": pick(TONES), "length": pick(LENGTHS),
                        "same": k >= 5 and j < 3})
    for s in out:
        if s["same"] and s["shape"] == "vague":                 # 같은 점을 묻는 자리는 무엇을 묻는지 드러나야 한다
            s["shape"], s["note"] = "why", next(x[2] for x in SHAPES if x[0] == "why")
    free = [s for s in out if not s["same"] and marks[s["w"] - 1]["kind"] != "talk"]
    for s in rng.sample(free, min(len(free), round(len(out) * BEYOND_SHARE))):
        s["shape"], s["note"] = BEYOND
    return out


def _numbers(text: str) -> set[str]:
    return {re.sub(r"\D", "", m) for m in re.findall(r"\d[\d,.]*", text)} - {""}


def parse_questions(reply: str, plan: list[dict], wins: list[dict] | None = None) -> list[dict]:
    """자리마다 받은 질문 [{w, q, pos, beyond, shape}]. 글이 없거나 너무 길거나 앞서 나온 글과 같으면(띄어쓰기·문장부호만 다름) 그 자리는 비운다.
    수업 운영을 묻는 글과, 그 구간의 대본에 없는 숫자를 쓴 글(강의 밖 심화는 빼고)도 버린다: 질문은 그 구간에서 교수님이 한 말에서 나와야 한다."""
    by_id = {s["id"]: s for s in plan}
    out, seen = [], set()
    for it in _json(reply).get("questions") or []:
        s = by_id.get(str(it.get("id", "")).strip()) if isinstance(it, dict) else None
        q = re.sub(r"\s+", " ", str((it or {}).get("q") or "")).strip() if s else ""
        key = re.sub(r"[\s?!.,~]", "", q)
        if not s or not (3 <= len(q) <= 80) or key in seen or ADMIN.search(q) or re.search(r"[一-鿿぀-ヿ]", q):          # 한자·가나가 섞인 글도 버린다 (모델이 가끔 다른 언어로 쓴다)
            continue
        if wins and s["shape"] != "beyond" and not _numbers(q) <= _numbers(wins[s["w"] - 1]["text"]):
            continue
        seen.add(key)
        by_id.pop(s["id"])
        try:
            pos = min(1.0, max(0.0, float(it.get("pos", 0.5))))
        except (TypeError, ValueError):
            pos = 0.5
        out.append({"w": s["w"], "q": q, "pos": pos, "beyond": s["shape"] == "beyond", "shape": s["shape"]})
    return out


def build(items: list[dict], wins: list[dict], released: dt.date, seed: int, today: dt.date | None = None) -> list[dict]:
    """질문마다 시점(그 구간 안, 듣고 조금 뒤)과 물은 날을 놓는다. 같은 seed면 같은 결과. 날은 오늘을 넘지 않는다."""
    rng = random.Random(seed)
    today = today or dt.date.today()
    end = wins[-1]["end"]
    rows = []
    for it in items:
        w = wins[it["w"] - 1]
        t = w["start"] + it["pos"] * (w["end"] - w["start"]) + rng.randint(*ASK_DELAY)
        day = released + dt.timedelta(days=rng.choices(range(len(DAY_WEIGHTS)), weights=DAY_WEIGHTS)[0])
        rows.append({"text": it["q"], "t": float(min(max(t, w["start"]), end)), "outcome": "insufficient" if it["beyond"] else "answered",
                     "day": min(day, today).isoformat(), "w": it["w"], "shape": it.get("shape", "")})
    return rows


def generate(video_id: str, n: int, seed: int, chat=None, db_path=None) -> tuple[list[dict], list[dict], list[dict]]:
    """(질문 [{w, q, pos, beyond, shape}], 구간, 구간의 종류). 대본이 없으면 ValueError. chat(messages, max_tokens): 시험이 넣는 가짜 모델."""
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise ValueError(f"서버에 이 영상의 강의 내용이 없어요: {video_id}")
    wins = windows(loaded[0])
    if not wins:
        raise ValueError("대본(교수님 설명)이 없는 강의예요. 대본이 없으면 server/demo_seed.py의 강의자료 방식만 쓸 수 있어요")
    ask = chat or (lambda m, max_tokens: gateway.chat(m, max_tokens=max_tokens, model=config.INSIGHT_MODEL))
    script = lambda idx: "\n\n".join(f"[W{i} {fmt(wins[i - 1]['start'])}~{fmt(wins[i - 1]['end'])}]\n{wins[i - 1]['text'][:WINDOW_CHARS]}" for i in idx)          # noqa: E731
    marks = parse_map(ask([{"role": "system", "content": MAP_SYSTEM}, {"role": "user", "content": f"[강의 대본]\n{script(range(1, len(wins) + 1))}"}], 2500), len(wins))
    rng = random.Random(seed)
    plan = slots(marks, quotas(marks, n, rng), rng)
    if not plan:
        raise ValueError("질문을 놓을 구간이 없어요 (모든 구간이 이야기로 갈렸어요)")
    used = sorted({s["w"] for s in plan})
    lines = []
    for i in used:
        lines.append(f"W{i}:")
        lines += [f"  {s['id']} [{s['tone']}, {s['length']}, {'심화: ' if s['shape'] == 'beyond' else ''}{s['note']}{', 같은 점' if s['same'] else ''}]" for s in plan if s["w"] == i]
    user = f"[강의 대본]\n{script(used)}\n\n[자리]\n" + "\n".join(lines)
    items = parse_questions(ask([{"role": "system", "content": ASK_SYSTEM}, {"role": "user", "content": user}], 7000), plan, wins)
    if not items:
        raise ValueError("모델이 질문을 만들지 못했어요")
    return items, wins, marks


def show(rows: list[dict], wins: list[dict], marks: list[dict]) -> None:
    for i, (w, m) in enumerate(zip(wins, marks), 1):
        mine = sorted((r for r in rows if r["w"] == i), key=lambda r: r["t"])
        print(f"W{i:<2d} {fmt(w['start']):>6s}~{fmt(w['end']):<6s} {m['kind']:7s} 막힘 {m['hard']} {'#' * len(mine):<8s} {m['topic']}")
        for r in mine:
            print(f"        {fmt(r['t']):>6s} {r['shape']:8s} {r['text']}")
    out = sum(r["outcome"] == "insufficient" for r in rows)
    end = wins[-1]["end"]
    print(f"질문 {len(rows)}개 (강의 밖 {out}개) · 처음 5분 {sum(r['t'] < 300 for r in rows)}개 · 마지막 15분 {sum(r['t'] >= end - 900 for r in rows)}개"
          f" · 질문이 없는 구간 {sum(1 for i in range(1, len(wins) + 1) if not any(r['w'] == i for r in rows))}/{len(wins)} · 가장 많은 구간 {max(sum(r['w'] == i for r in rows) for i in range(1, len(wins) + 1))}개"
          f" · 평균 길이 {sum(len(r['text']) for r in rows) / len(rows):.0f}자")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("--n", type=int, default=55)
    ap.add_argument("--released", help="강의가 올라온 날 (YYYY-MM-DD). 없으면 9일 전")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    released = dt.date.fromisoformat(a.released) if a.released else dt.date.today() - dt.timedelta(days=9)
    try:
        items, wins, marks = generate(a.video_id, a.n, a.seed)
    except ValueError as e:
        raise SystemExit(str(e))
    rows = build(items, wins, released, a.seed)
    show(rows, wins, marks)
    if a.dry:
        print("(--dry: DB에 쓰지 않았습니다)")
        return
    n = corpus.seed_questions(a.video_id, rows)
    print(f"{a.video_id}: 가상 질문 {n}개를 넣었습니다 (synthetic=1, 이 강의의 예전 가상 질문은 지웠습니다)")


if __name__ == "__main__":
    main()
