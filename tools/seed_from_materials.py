"""개발·시연용: 서버에 올라간 강의 자료(슬라이드 쪽 글, 있으면 대본도)에서 AI로 가상 학생 질문을 만들어 교수자 화면이 비어 보이지 않게 한다.
실제 학생의 질문이 아니다: synthetic=1로 저장되고 화면에 「가상 데이터」 배지가 뜬다. 이 영상의 이전 가상 질문만 바꾸고 실제 질문은 건드리지 않는다.
시점(t): 자료에는 영상 시간이 없어서, 쪽 번호를 영상 길이(대본이 있으면 대본의 끝, 없으면 --minutes)에 비례해 놓는다. 가상이므로 히트맵의 위치는 지어낸 것이다.
몇 곳은 여러 학생이 같은 것을 묻는 것처럼 말투만 바꿔 몇 번 더 넣어 몰린 구간을 만든다. 모델 호출은 한 번이다(개발용 키).
사용: python -X utf8 -m tools.seed_from_materials <영상ID> [--n 24] [--minutes 50] [--seed 7]"""
import os

os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import argparse  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402

from server import config, corpus, gateway  # noqa: E402

PREFIX = ["", "", "근데 ", "혹시 ", "아 "]
SYSTEM = ("너는 대학 강의를 듣는 학생들이 영상을 보다가 실제로 할 법한 질문을 만든다. 아래 [강의 자료]의 쪽(P번호)을 읽고 JSON 한 개만 낸다: "
          '{"in":[{"page":쪽번호,"q":"질문"}, ...], "beyond":["질문", ...]}. '
          "in: 그 쪽 내용을 이해하려는 질문을 정확히 N개 만든다(쪽이 적어도 N개를 채운다, 서로 다른 쪽에 골고루, 구어체, 한 문장, 자료의 용어를 그대로 쓰기도 하고 학생식으로 풀어 쓰기도 함). "
          "beyond: 자료에는 없지만 이 과목 주제인 심화·확장 질문 4개. 이름, 학번, 연락처 같은 개인정보는 넣지 않는다. JSON 밖의 글은 쓰지 않는다.")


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
    hot = set(rng.sample(range(len(ins)), k=min(3, len(ins))))
    rows = []
    for n, it in enumerate(ins):
        for c in range(rng.randint(4, 7) if n in hot else 1):
            rows.append({"text": (it["q"] if c == 0 else rng.choice(PREFIX) + it["q"]), "t": at(it["page"]), "outcome": "answered", "day": day()})
    for q in beyond:
        rows.append({"text": q, "t": float(rng.randint(int(duration * 0.1), int(duration * 0.9))), "outcome": "insufficient", "day": day()})
    rng.shuffle(rows)
    return rows


def materials(video_id: str, per_page: int = 450, max_pages: int = 40):
    loaded = corpus.load_video(video_id)
    if loaded is None:
        raise SystemExit(f"서버에 이 영상의 강의 내용이 없어요: {video_id}")
    chunks, _ = loaded
    slides = sorted((c for c in chunks if c["kind"] == "slide"), key=lambda c: c["page"])
    speech_end = max((c["end"] for c in chunks if c["kind"] == "speech"), default=None)
    if not slides:
        raise SystemExit("강의자료(슬라이드)가 없어서 질문을 만들 재료가 없어요")
    step = max(1, len(slides) // max_pages)
    return slides[::step][:max_pages], speech_end


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--minutes", type=float, default=50)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    slides, speech_end = materials(a.video_id)
    text = "\n".join(f"P{c['page']}: {c['text'][:450]}" for c in slides)
    reply = gateway.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"[강의 자료]\n{text}\n\nN={a.n}"}], max_tokens=2500, model=config.INSIGHT_MODEL)
    pages = [c["page"] for c in slides]
    ins, beyond = parse(reply, set(pages))
    if not ins:
        raise SystemExit("모델이 질문을 만들지 못했어요. 다시 실행해 주세요")
    rows = build(ins, beyond, pages, speech_end or a.minutes * 60, a.seed)
    n = corpus.seed_questions(a.video_id, rows)
    print(f"{a.video_id}: 자료 {len(slides)}쪽에서 가상 질문 {n}개({len(ins)}종, 못 찾은 질문 {len(beyond)}개)를 넣었습니다 (synthetic=1)")


if __name__ == "__main__":
    main()
