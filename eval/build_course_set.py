"""강좌 평가 질문 세트 만들기 (T32): 평가 질문을 사람이 직접 적지 않고, 다른 계열 모델이 대본 한 조각에서 질문을 만들게 해서 정답 구간이 만들 때부터 정해지게 한다(내가 구간을 잘못 적은 일이 있었다, F61).
그다음 다른 계열 검토 모델 둘이 독립적으로 거른다 (Synapse의 Cross Review, ADR-0009).
  in         대본 조각 하나에서 만든 질문. 두 검토자가 그 조각이 질문에 답한다고 확인한 것만 남긴다. 정답 구간 = 그 조각의 시간.
  elsewhere  다른 영상의 조각에서 만든 질문. 위 확인에 더해, 지금 영상에서 가장 닮은 조각들로는 두 검토자가 모두 답이 안 된다고 한 것만 남긴다. 주차는 그 영상의 주차.
  extension  이미 다룬 주제를 알려 주고 그 밖의 알고리즘 주제로 만든 질문. 강좌 전체(대본과 강의자료)에서 닮은 조각들로 두 검토자가 모두 답이 안 된다고 한 것만 남긴다.
  unrelated  학사·행정 질문(직접 적음)
사용: python -X utf8 -m eval.build_course_set [출력 파일]   (기본 eval/course_set_v2.json. 개발용 키, 호출 수백 번이지만 값싼 모델이라 수십~백 크레딧)
"""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from server import corpus, gateway

from .cross_review import LABEL_SYSTEM, REVIEWERS, call

SRC = json.loads(Path(os.environ.get("COURSE_SRC") or Path(__file__).parent / "course_set.json").read_text(encoding="utf-8"))      # 다른 과목은 COURSE_SRC=경로(영상 id, 강좌, 주차, 과목 이름, 이미 다룬 주제)
VIDEOS = SRC["videos"]                      # {"A": id, "B": id}
WEEK = SRC.get("weeks", {"A": 3, "B": 4})
SUBJECT = SRC.get("subject", "알고리즘")
GENERATOR = "gemini-3.8-flash"
N_IN = {"A": 30, "B": 22}
N_ELSE = {"A": 9, "B": 9}            # 그 영상에서 만든 질문 수 (질문은 다른 영상에서 던진다)

GEN_SYSTEM = ("너는 대학 {subject} 수업을 듣는 학생이다. 아래 대본 조각을 듣다가 자연스럽게 떠올릴 질문 1개를 한국어 구어체로 써라. "
              "조건: 이 조각의 내용으로 답할 수 있어야 한다 / 대본 문장을 그대로 베끼지 않는다 / '이 부분', '교수님이 말한' 같은 표현 없이 질문만 읽어도 이해되어야 한다. 질문 한 줄만 출력한다.")
EXT_SYSTEM = ("너는 대학 {subject} 수업을 듣는 학생이다. 이 수업에서 이미 다룬 주제는 다음과 같다: {covered}. "
              "이 목록에 없지만 {subject} 과목과 관련된 심화·인접 주제로 학생이 물을 법한 질문 {n}개를 한국어 구어체로, 한 줄에 하나씩 써라. 마크다운 서식(*, #, 번호)은 쓰지 말고 물음표로 끝나는 완전한 문장으로, 서로 다른 주제여야 한다.")
UNRELATED = ["장학금 신청은 언제까지예요?", "이번 학기 수강신청 정정 기간이 언제예요?", "학식 오늘 메뉴가 뭐예요?", "휴학하려면 어디에 신청해야 해요?",
             "성적 이의신청은 어떻게 하나요?", "도서관 열람실 예약은 어디서 해요?", "졸업하려면 학점이 몇 점 필요해요?", "기숙사 신청 기간이 언제예요?",
             "교환학생 지원 자격이 어떻게 돼요?", "학생증 재발급은 어디서 하나요?"]


def speech_chunks(vid):
    chunks, _ = corpus.load_video(vid)
    return [c for c in chunks if c["kind"] == "speech"]


def spread(items, n):
    if len(items) <= n:
        return list(items)
    idx = np.linspace(0, len(items) - 1, n).round().astype(int)
    return [items[i] for i in sorted(set(idx))]


def gen_question(chunk):
    out = gateway.chat([{"role": "system", "content": GEN_SYSTEM.format(subject=SUBJECT)}, {"role": "user", "content": chunk["text"][:1500]}], max_tokens=2000, model=GENERATOR)   # 생각하는 모델은 보이지 않는 추론에도 토큰을 쓰므로 넉넉히 (처음에 200으로 해서 질문이 잘린 적이 있다)
    return out.strip().strip('"').split("\n")[0].strip()


def both_say(text, q, want):
    """검토자 둘 모두 want(yes/no)로 답하는가"""
    votes = [call(m, LABEL_SYSTEM, f"[질문]\n{q}\n\n[대본]\n{text}").get("answers") for m in REVIEWERS]
    return all(v == want for v in votes), votes


def top_texts(vecq, chunks, mat, k=4):
    sims = mat @ vecq
    return " ".join(chunks[i]["text"] for i in np.argsort(-sims)[:k])[:4000]


def build_in_elsewhere():
    """in / elsewhere: 대본 조각 하나에서 질문을 만들고 검토자 둘로 거른다."""
    items, dropped, allc = [], [], {}
    for key, vid in VIDEOS.items():
        allc[key] = corpus.load_video(vid)
    jobs = [(key, c) for key, vid in VIDEOS.items() for c in spread(speech_chunks(vid), N_IN[key] + N_ELSE[key])]
    with ThreadPoolExecutor(4) as ex:
        qs = list(ex.map(lambda j: gen_question(j[1]), jobs))
    per = {"A": [], "B": []}
    for (key, c), q in zip(jobs, qs):
        if q and 12 <= len(q) < 200 and q.endswith(("?", "요", "까", "나요", "가요")):          # 잘린 질문은 쓰지 않는다
            per[key].append((c, q))
    plan = []
    for key in ("A", "B"):                         # 영상마다 조각 일부는 elsewhere(다른 영상에서 던질 질문), 나머지는 in
        lst = per[key]
        n_else = min(N_ELSE[key], len(lst) // 3)
        step = max(1, len(lst) // max(1, n_else))
        else_idx = set(range(1, len(lst), step)[:n_else])
        for i, (c, q) in enumerate(lst):
            plan.append((key, c, q, "elsewhere" if i in else_idx else "in"))

    def check(p):
        key, c, q, kind = p
        ok, votes = both_say(c["text"], q, "yes")           # 만든 조각이 정말 질문에 답하는가
        if not ok:
            return p, False, f"조각이 답이 아님 {votes}"
        if kind == "elsewhere":
            other = "B" if key == "A" else "A"               # 질문은 다른 영상에서 던진다: 그 영상의 가까운 조각으로 답이 안 되어야 한다
            chunks, mat = allc[other]
            ok2, votes2 = both_say(top_texts(gateway.embed([q])[0], chunks, mat), q, "no")
            if not ok2:
                return p, False, f"던지는 영상에서도 답이 됨 {votes2}"
        return p, True, ""
    with ThreadPoolExecutor(4) as ex:
        for p, ok, why in ex.map(check, plan):
            key, c, q, kind = p
            if not ok:
                dropped.append({"q": q, "kind": kind, "why": why})
            elif kind == "in":
                items.append({"v": key, "t": int((c["start"] + c["end"]) / 2), "q": q, "expect": "in", "window": [int(c["start"]) - 30, int(c["end"])]})
            else:
                items.append({"v": "B" if key == "A" else "A", "t": 600, "q": q, "expect": "elsewhere", "week": WEEK[key]})
    return items, dropped


def build_extension():
    """extension: 이미 다룬 주제를 알려 주고 그 밖의 질문을 만들게 한 뒤, 강좌 전체에서 답이 안 되는 것만 남긴다 (올라온 자료 기준)."""
    covered = SRC.get("covered", "분할 정복, 재귀, 하노이 타워, 병합 정렬, 이진 탐색, N-Queens, 백트래킹, 피보나치 수열, 동적 계획법, 메모이제이션, 알고리즘 분석, 점화식, 시간 복잡도")
    raw = gateway.chat([{"role": "system", "content": EXT_SYSTEM.format(subject=SUBJECT, covered=covered, n=30)}, {"role": "user", "content": "질문을 써 줘."}], max_tokens=2500, model="grok-4-1-fast")
    qs = [re.sub(r"^[\d\.\-\)\*\s]+", "", l).strip() for l in raw.splitlines()]
    qs = [q for q in qs if q.endswith("?") and 12 <= len(q) <= 120 and "*" not in q][:30]
    cc, cm = corpus.load_course(SRC["course"], "__none__")          # 강좌 전체(영상 2개의 대본과 강의자료, 강좌의 다른 PDF)

    def check(q):
        ok, votes = both_say(top_texts(gateway.embed([q])[0], cc, cm, k=5), q, "no")
        return q, ok, votes
    items, dropped = [], []
    with ThreadPoolExecutor(4) as ex:
        for q, ok, votes in ex.map(check, qs):
            if ok:
                items.append({"v": "A" if len(items) % 2 == 0 else "B", "t": 600, "q": q, "expect": "extension"})
            else:
                dropped.append({"q": q, "kind": "extension", "why": f"강좌 안에서 답이 됨 {votes}"})
    return items, dropped


def main(out_path, ext_only=False):
    if ext_only:                                   # 이미 만든 파일에서 확장 질문만 다시 만든다
        old = json.loads(Path(out_path).read_text(encoding="utf-8"))
        items = [i for i in old["items"] if i["expect"] != "extension"]
        dropped = [d for d in old["dropped"] if d["kind"] != "extension"]
    else:
        items, dropped = build_in_elsewhere()
        items += [{"v": "A" if n % 2 == 0 else "B", "t": 600, "q": q, "expect": "unrelated"} for n, q in enumerate(UNRELATED)]
    ei, ed = build_extension()
    items += ei
    dropped += ed
    out = {"note": "eval/build_course_set.py가 만든 질문 세트(다른 계열 모델이 대본 조각에서 질문을 만들고, 값싼 검토 모델 둘이 독립적으로 거름). 정답 구간은 만든 조각의 시간이다. 표본이 작다.",
           "course": SRC["course"], "videos": VIDEOS, "items": items, "dropped": dropped}
    Path(out_path).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds = {}
    for i in items:
        kinds[i["expect"]] = kinds.get(i["expect"], 0) + 1
    print(f"질문 {len(items)}개 {kinds}, 걸러낸 것 {len(dropped)}개 → {out_path}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(args[0] if args else str(Path(__file__).parent / "course_set_v2.json"), ext_only="--ext-only" in sys.argv)
