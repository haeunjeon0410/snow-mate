"""교수님이 학생에게 강조한 문장을 대본에서 찾는다 (R15 영상 후 요약의 중심).
받아쓴 글에는 목소리의 크기나 억양이 없어서 말버릇(「시험에 나와요」「꼭」「중요한 건」…)으로만 찾을 수 있다. 그래서 두 단계로 한다:
① 이 모듈이 말버릇이 든 문장을 후보로 모은다 (AI 없이). 「중요하지 않잖아요」 같은 부정, 「결과가 나올 거예요」 같은 일반 서술의 「나올」은 뺀다.
② 모델은 후보 가운데 교수님이 학생에게 실제로 강조한 것만 고르고 한 줄로 풀어 쓴다 (`learn.summary`). 인용은 항상 대본의 원문이다."""
import re

from . import subtitles

STRONG = re.compile("|".join([
    r"꼭\b", r"꼭\s", r"반드시", r"핵심", r"기억(해|하|하세요|하셔)", r"외워", r"놓치지", r"주의(해|하|를|할)",
    r"헷갈", r"많이\s*틀", r"실수(하|해|를|가)", r"절대", r"중요(한|하다|합니다|해요|하니까|하거든|한 건|한 거|한 것|한 포인트|합니다)",
]))
EXAM = re.compile(r"시험(에|엔|에도)?\s*(꼭\s*|또\s*)?(나|출제|잘\s*나|낼|내)")            # 시험과 이어진 말은 가장 센 강조다
MID = re.compile("|".join([r"정리하면", r"정리해\s*(보|드|줄)", r"포인트", r"강조", r"다시\s*한\s*번", r"이것만", r"가장\s*중요", r"제일\s*중요", r"잘\s*(기억|들어|들으)"]))
WEAK = re.compile(r"잘\s*보(면|세요|시면)")
NEG = re.compile(r"중요(하지|치)\s*않|상관(이)?\s*없|필요(가)?\s*없|몰라도|(안|못)\s*외워도|외울\s*필요|중요하지")
MIN_SCORE = 2                   # 말버릇 하나(강한 것 3, 중간 2)면 후보가 된다. 걸러내는 것은 모델의 몫이다
REFERS_BACK = re.compile(r"^(저|이|그)\s*(부분|거|건|것|내용)")        # 「저 부분에는 꼭 별표 해 주세요」: 무엇을 가리키는지는 앞 문장에 있다
MIN_CHARS = 14                    # 이보다 짧은 문장(「잘 보면.」)은 앞 문장과 이어서 본다
MAX_CANDIDATES = 40
QUOTE_CHARS = 170


def score(sentence: str) -> tuple[int, list[str]]:
    """문장의 강조 점수와 걸린 말버릇. 부정문이면 0."""
    if NEG.search(sentence):
        return 0, []
    cues = [m.group(0).strip() for m in STRONG.finditer(sentence)]
    exam = [m.group(0).strip() for m in EXAM.finditer(sentence)]
    s = 6 * min(len(exam), 1) + 3 * min(len(cues), 2)
    cues = exam + cues
    mid = [m.group(0).strip() for m in MID.finditer(sentence)]
    s += 2 * min(len(mid), 2)
    weak = [m.group(0) for m in WEAK.finditer(sentence)]
    s += len(weak)
    return s, cues + mid + weak


def candidates(video_id: str, db_path=None) -> list[dict]:
    """[{i, t, text, score, cues}] 시간순, 번호 i는 0부터. 점수 높은 순으로 MAX_CANDIDATES개까지만 남긴다."""
    segs = subtitles.segments(video_id, db_path)
    found = []
    for k, s in enumerate(segs):
        sc, cues = score(s["text"])
        if sc < MIN_SCORE:
            continue
        text = s["text"]
        if k and (len(text) < MIN_CHARS or REFERS_BACK.match(text.strip())):
            text = f"{segs[k - 1]['text']} {text}"                   # 짧은 문장이나 앞 문장을 가리키는 말은 앞 문장과 함께 보여 준다
        found.append({"t": float(s["start"]), "text": re.sub(r"\s+", " ", text).strip()[:QUOTE_CHARS], "score": sc, "cues": cues})
    found.sort(key=lambda c: (-c["score"], c["t"]))
    found = sorted(found[:MAX_CANDIDATES], key=lambda c: c["t"])
    out, last = [], None
    for c in found:
        if last is not None and c["text"] == last["text"]:
            continue
        out.append({"i": len(out), **c})
        last = c
    return out
