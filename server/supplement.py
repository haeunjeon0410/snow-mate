"""보충 자료 (순환 둘째 단계, ADR-0043): 교수자가 「많이 나온 주제」 하나를 골라 누르면 그 주제의 보충 자료 초안을 만들고, 고쳐서 올리면 다음 강의를 여는 학생에게 보인다.
- 초안은 누를 때만 만든다(모델 한 번). 미리 만들어 두지 않는다: 아무도 안 보는 초안에 크레딧을 쓰지 않으려고(ADR-0030).
- 재료는 그 주제의 학생 질문으로 찾은 이 강의의 근거(교수님 설명, 강의자료 쪽)뿐이다. AI가 지식을 보태지 않는다: 새 내용을 만드는 것이 아니라 교수님이 이미 한 설명을 질문에 맞춰 다시 정리한다(ADR-0053).
  항목마다 근거 번호를 달고, 근거를 달지 못한 항목은 버린다. 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다(verify.trim, spec 5.6①). 강의로 답할 수 없는 질문은 쓰지 않고 교수자에게 「강의에서 다루지 않은 질문」으로 알린다.
- 올린 것만 학생에게 간다(교수자가 고른 것만). 교수님들이 보충 자료를 주차 칸에 PDF로 올리는 방식(11/25 조사)을 따라 PDF로 만든다. 기존 자료를 고치지 않는 부록이다. 올린 것은 「N주차 보충 자료」로 답의 근거가 된다(ADR-0047, evidence_texts).
- PDF 모양: 보관한 강의자료 원본(PDF, PowerPoint는 PDF로 바꾼 것)이 있으면 그 자료의 글꼴·크기·색·자리·글머리·표를 그대로 따른다(supplement_style.py, ADR-0044). 원본이 없으면 쪽 화면에서 틀을 어림한 판(supplement_pdf.py)."""
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
import threading
import time

from . import config, convert, corpus, gateway, ingest, insights, slides, supplement_pdf, supplement_style, tidy, verify
from .retrieve import retrieve

PDF_DIR = config.DATA_DIR / "supplements"             # 올린 보충 자료 PDF: data/supplements/<번호>.pdf. 쪽 이미지는 강의자료 보기와 같은 곳(data/slides/sup-<번호>/)

_log = logging.getLogger("uvicorn.error")
MAX_POINTS = 5
PREVIEW_WIDTH = 1600               # 교수자 화면 미리 보기 그림의 폭(px). 시트에서 약 904px로 보이는데 800px 그림은 화면 배율 150%에서 1.7배로 늘어나 글자가 번졌다 (응답은 2쪽 321KB → 664KB, F125)
SPEECH_EVIDENCE = 6               # 교수님이 말로 한 설명: 질문들로 찾은 대본 구간 (보충 자료의 주 재료)
SLIDE_EVIDENCE = 3                 # 강의안 쪽 (ADR-0053: 강의 밖 설명을 없애면서 2 → 3. 용어·표기와, 대본에 숫자가 흐린 예제의 재료)
MAX_Q = 6                          # 항목 하나에 남기는 「이 항목이 답한 질문」 수
RELATED_IN_DRAFT = 3               # 초안에 함께 주는 지난 보충 자료의 관련 질문 수 (최근 것부터)
SYSTEM = ("너는 대학 강의의 교수자를 돕는다. 학생들이 지난 강의의 [주제]에서 아래 [학생 질문]을 많이 했다. "
          "교수님이 이 강의에서 이미 한 설명과 강의자료를 이 질문들에 답이 되도록 다시 정리한 보충 자료를 만든다. "
          "새 내용을 만들지 않는다: 쓸 수 있는 재료는 [근거]뿐이다. [근거]에 없는 설명·예·숫자·용어를 네 지식으로 보태지 않는다. "
          "학생은 강의안을 이미 봤다: 강의안 문장을 그대로 옮기지 말고, 질문이 왜 생겼는지(강의안에서 생략되거나 압축된 것, 수업에서 스쳐 지나간 것)를 교수님이 말로 한 설명으로 풀어 준다. "
          "재료의 순서: ① 교수님이 말로 한 설명([근거]에서 시점이 붙은 것) ② 강의안([근거]에서 쪽이 붙은 것). 예가 필요하면 교수님이 강의에서 든 예만 쓴다. "
          "모든 항목에는 그 내용이 나온 근거 번호를 src에 단다. 근거 번호를 달 수 없는 내용은 쓰지 않는다. 근거 번호는 src에만 적고 text 안에는 쓰지 않는다. "
          '항목마다 그 항목이 답하는 질문의 번호를 "q"에 적는다. [근거]로 답할 수 없는 질문은 답을 지어내지 말고 그 질문의 번호를 "uncovered"에 적는다(교수님께 따로 알린다). 항목으로 답한 질문은 uncovered에 넣지 않는다. '
          "이 보충 자료는 교수님 강의자료의 한 쪽처럼 보여야 한다: [강의자료 문장 예시]와 같은 언어, 같은 문장 끝맺음(개조식이면 개조식, 문장이면 문장), 같은 용어와 표기로 쓴다. "
          'JSON 한 개만 낸다: {"title": "제목", "heading": "소제목", "points": [{"text": "한두 줄", "src": [근거 번호], "q": [질문 번호], "keys": ["핵심 용어"]}], "uncovered": [질문 번호], "table": 표 또는 null, "chart": 그래프 또는 null}. '
          "title은 강의자료 쪽 제목처럼 짧게, heading은 이 자료 전체를 묶는 한 줄(강의자료의 큰 글머리처럼). "
          "points는 3~5개: 많이 나온 질문부터 하나씩 답하는 순서. [근거]가 받쳐 주는 만큼만 쓴다(적어도 된다). "
          "keys는 그 항목에서 강조할 용어 1~2개를 text에 쓴 글자 그대로. "
          "[근거]의 내용을 표로 다시 엮는 것은 새 내용이 아니다(같은 내용을 다른 꼴로 보여 주는 것이다): "
          '[근거]에 둘 이상을 견주는 내용(구분·차이·조건별 처리)이나 차례가 있는 내용(단계·절차)이 있으면 표를 하나 넣는다: "table": {"header": ["열 이름"], "rows": [["칸"]]} (2~4열, 2~6행, 칸은 짧게, 칸의 내용은 [근거]에 있는 것만). 표의 내용이 points와 겹쳐도 된다: 학생이 한눈에 견주어 보게 하는 것이 표의 몫이다. '
          '[근거]에 서로 견줄 숫자가 3개 이상 있으면 그래프를 하나 더한다: "chart": {"type": "bar" 또는 "line", "title": "제목", "labels": ["항목"], "series": [{"name": "계열 이름", "values": [수]}], "unit": "단위"}. '
          "계산 예제의 풀이 표처럼 시점이나 경우마다 금액이 나오면(예: 시점별 장부금액, 경우별 지급액) 그 금액으로 그래프를 그린다. 표와 그래프는 함께 넣을 수 있다(표는 개념의 구분·차이, 그래프는 금액이 어떻게 바뀌는지). "
          "그래프의 수는 [근거]에 그대로 있는 것만 쓴다. 표나 그래프가 내용에 맞지 않으면 넣지 않는다. "
          "[지난 보충 자료를 보고도 나온 질문]이 있으면 학생들이 지난 보충 자료를 근거로 답을 받고도 다시 물은 것이다: 이번 주제와 겹치면 그 질문에 먼저 답하고, 지난 보충 자료의 설명을 되풀이하지 말고 [근거]의 다른 설명으로 풀어 준다. "
          "{latin}JSON 밖의 글은 쓰지 않는다.")
LANG_EN = "이 강의자료는 영어로 쓰여 있다. title, heading, points를 모두 영어로 쓴다"
STYLE_LINES = 6
SOLUTION_PAGES = 2                                                         # 예제 문제 쪽에 붙여 줄 풀이 쪽 수 (근거 강의안 수 위에 더한다)


def deck_language(text: str) -> str:
    """강의자료 글의 언어: 알파벳이 한글보다 세 배 넘게 많으면 영어 자료."""
    hangul = len(re.findall(r"[가-힣]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "en" if latin > 3 * max(hangul, 1) else "ko"


def style_lines(slide_texts: list[str], n: int = STYLE_LINES) -> list[str]:
    """원본 파일이 없을 때: 저장된 쪽 글에서 문장 끝맺음을 보여 줄 줄 몇 개 (여러 쪽에 고루). 수식·번호만 있는 줄은 뺀다."""
    out, seen = [], set()
    pages = [t for t in slide_texts if t.strip()]
    step = max(1, len(pages) // (n * 2))
    for t in pages[::step]:
        for line in t.splitlines():
            line = re.sub(r"^[\s\-•·▪■◦*]+", "", line).strip()
            if 12 <= len(line) <= 90 and len(re.findall(r"[A-Za-z가-힣]", line)) > len(line) * 0.5 and line not in seen:
                seen.add(line)
                out.append(line)
                break
        if len(out) >= n:
            break
    return out


# 강의자료의 문장 끝맺음 (피드백 3차): 강의는 「~함」으로 끝나는데 보충 자료가 「~입니다」로 끝나면 다른 사람이 올린 것처럼 보인다.
# 예시 줄만 주면 모델이 합쇼체로 돌아가는 일이 있어서, 줄 끝을 세어 가장 많은 꼴을 이름으로 못 박는다.
ENDINGS = {
    "hapsyo": re.compile(r"(니다|니까)$"),
    "da": re.compile(r"다$"),
}
STYLE_NAME = {
    "hapsyo": ("「~입니다」「~합니다」 같은 합쇼체 문장", "「~함」「~다」"),
    "da": ("「~이다」「~한다」 같은 평서형(~다) 문장", "「~입니다」「~함」"),
    "gaejo": ("개조식: 명사로 끝내거나 「~함」「~됨」「~음」으로 끝낸다", "「~입니다」「~합니다」「~다」"),
}


def _fragments(text: str) -> list[str]:
    """강의자료 글을 글머리·화살표·문장 끝에서 잘라 끝맺음을 볼 조각으로 (6~120자, 한글로 끝나는 것만). 표지·번호 줄은 짧아서 빠진다."""
    parts = re.split(r"[•▪■◦\uf0a7\uf0d8→]|\s[-–]\s?|(?<=[.!?])\s+|\s\d+\)\s?", text)
    out = []
    for x in parts:
        x = re.sub(r"\s*\d+(\s+\d+)*\s*$", "", x.strip()).rstrip(".!?) ")          # 쪽 번호 꼬리(「… 8 2」)는 뗀다
        if 6 <= len(x) <= 120 and re.search(r"[가-힣]$", x):
            out.append(x)
    return out


def ending_style(lines: list[str], texts: list[str] | None = None) -> str:
    """강의자료의 끝맺음 (hapsyo, da, gaejo). 「[예]」 문단은 문장으로 쓰는 일이 많아 빼고 센다. 조각이 다섯 개 미만이면 빈 글."""
    frags = [f for ln in lines for f in _fragments(ln)] + [f for t in (texts or []) for f in _fragments(re.split(r"\[예\]", t)[0])]
    if len(frags) < 5:
        return ""
    count = {k: sum(1 for f in frags if rx.search(f)) for k, rx in ENDINGS.items()}
    count["gaejo"] = len(frags) - sum(count.values())
    return max(count, key=lambda k: count[k])


def ending_rule(lines: list[str], texts: list[str] | None = None) -> str:
    style = ending_style(lines, texts)
    if not style:
        return ""
    name, other = STYLE_NAME[style]
    return f"[문장 끝맺음] 이 강의자료의 끝맺음은 {name}. title·heading·points와 표의 칸을 모두 같은 꼴로 끝낸다. {other}로 끝내지 않는다.\n\n"


_CITE = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")                       # 「[1]」「[2, 3]」
_CITE_LIST = re.compile(r"\s*\(\s*\d+(?:\s*,\s*\d+)+\s*\)")              # 「(1, 7, 8)」: 번호 둘 이상
_CITE_TAIL = re.compile(r"\s*\(\s*\d+\s*\)\s*$")                        # 글 끝의 「(3)」


def strip_cites(text: str, n: int) -> str:
    """모델이 글 안에 붙인 근거 번호를 지운다. 대괄호는 모두, 소괄호는 안의 수가 모두 근거 번호(1~n)일 때만: 여럿을 나열한 것과 글 끝의 것.
    gpt-6-luna가 항목 끝에 「(1, 7, 8)」을 붙여 학생이 받는 PDF와 답의 근거 조각에 그대로 들어갔다(11/28). 본문의 「(1)」 같은 번호 매김은 건드리지 않는다."""
    ok = lambda m: all(1 <= int(x) <= n for x in re.findall(r"\d+", m.group(0)))          # noqa: E731
    text = _CITE.sub("", text)
    text = _CITE_LIST.sub(lambda m: "" if ok(m) else m.group(0), text)
    while True:
        m = _CITE_TAIL.search(text)
        if not m or not ok(m):
            return text.strip()
        text = text[:m.start()]


def _where(h: dict) -> str:
    if h["kind"] == "slide":
        return f"{h['page']}쪽"
    s = int(h["start"])
    return f"{s // 60}:{s % 60:02d}"


MAX_TOPICS = 6                     # 보충 자료 하나가 다루는 주제 수의 상한 (강의 하나에 보충 자료 하나). 교수자가 고른 만큼 (피드백 7차: 두 개로 막지 않는다)


NEED_HINT = {"easier": ("더 쉽게", "쉬운 말로 풀어 쓴다"), "detail": ("더 자세히", "단계를 빠뜨리지 않고 차례대로 풀어 쓴다"), "example": ("예시로", "[근거]에 교수님이 든 예가 있으면 그 예를 넣는다")}


def need_hint(clusters: list[dict]) -> str:
    """학생들이 답을 받고 누른 단추(A-2): 무엇이 부족했는지 초안에 알린다. 누른 질문이 없으면 빈 글."""
    asks = {k: sum(int((c.get("asks") or {}).get(k, 0)) for c in clusters) for k in NEED_HINT}
    shown = [(k, n) for k, n in sorted(asks.items(), key=lambda kv: -kv[1]) if n]
    if not shown:
        return ""
    head = ", ".join(f"「{NEED_HINT[k][0]}」 {n}건" for k, n in shown)
    return f"[학생 반응] 답을 받은 뒤 {head}을 눌렀다. 가장 많은 쪽에 맞춰 {NEED_HINT[shown[0][0]][1]}.\n\n"


TOPIC_MATCH = 0.6                                                         # (질문을 모를 때만) 이름이 이만큼 닮으면 같은 주제로 본다 (띄어쓰기·끝말이 바뀐 정도)
NAME_MARGIN = 0.1                                                         # (질문을 모를 때만) 둘째로 닮은 이름보다 이만큼은 더 닮아야 한다
TOPIC_SHARE = 0.3                                                         # 고를 때 그 주제에 있던 질문 가운데 이만큼이 지금 묶음에 있으면 같은 주제


def _squash(t) -> str:
    return "".join(str(t or "").split())


def topic_hint(c: dict) -> dict:
    """주제 하나를 이름 없이 가리키는 것: 그 묶음의 질문 번호와 대표·예시 질문. 묶음을 다시 계산하면 이름은 바뀌어도 질문은 그대로 남는다."""
    return {"ids": [int(i) for i in (c.get("ids") or []) if str(i).isdigit()][:200],
            "qs": [q for q in dict.fromkeys([c.get("representative") or ""] + list(c.get("examples") or [])) if q][:6]}


def _match_one(name: str, hint: dict | None, clusters: list[dict]) -> dict | None:
    """이름이 같은 묶음 → (질문 번호를 알면) 그 질문이 가장 많이 든 묶음 → (질문 글을 알면) 같은 질문이 든 묶음 → (아무것도 모르면) 가장 닮은 이름.
    질문을 알면 이름으로는 맞추지 않는다: 「시간 복잡도」가 없어졌을 때 이름이 닮은 「공간 복잡도」로 만들던 것 (11/27 점검)."""
    exact = next((c for c in clusters if c.get("label") == name), None)
    if exact is not None or not clusters:
        return exact
    hint = hint or {}
    ids = {int(i) for i in hint.get("ids") or [] if str(i).isdigit()}
    if ids and any(c.get("ids") for c in clusters):
        share, best = max(((len(ids & set(c.get("ids") or [])) / len(ids), c) for c in clusters), key=lambda x: x[0])
        return best if share >= TOPIC_SHARE else None
    qs = {_squash(q) for q in hint.get("qs") or [] if str(q).strip()}
    if qs:
        n, best = max(((len(qs & {_squash(x) for x in [c.get("representative")] + list(c.get("examples") or [])}), c) for c in clusters), key=lambda x: x[0])
        return best if n else None
    import difflib
    scored = sorted(((difflib.SequenceMatcher(None, _squash(name), _squash(c.get("label", ""))).ratio(), i) for i, c in enumerate(clusters)), reverse=True)
    top, second = scored[0][0], (scored[1][0] if len(scored) > 1 else 0.0)
    return clusters[scored[0][1]] if top >= TOPIC_MATCH and top - second >= NAME_MARGIN else None


def match_topics(labels: list[str], clusters: list[dict], hints: list | None = None, missing: list | None = None) -> list[dict]:
    """고른 주제 이름을 지금 묶음에 맞춘다. 질문이 늘면 묶음을 다시 계산해 이름이 바뀐다(「리스 개념 및 비교」 → 「리스 개념 및 사례」):
    화면이 들고 있던 이름이나 올린 보충 자료의 주제로 다시 만들면 못 찾아 실패하던 것. hints[i]는 labels[i]를 고를 때의 질문(topic_hint).
    맞는 묶음이 없는 이름은 빼고 missing에 적는다. 같은 묶음은 한 번만."""
    out = []
    for i, name in enumerate(labels):
        hint = hints[i] if hints and i < len(hints) and isinstance(hints[i], dict) else None
        found = _match_one(name, hint, clusters)
        if found is None:
            if missing is not None:
                missing.append(name)
        elif found not in out:
            out.append(found)
    return out


def labels_now(video_id: str, label: str, topics: list | None, db_path=None) -> list[str] | None:
    """올린 보충 자료의 주제를 지금 묶음의 이름으로 (교수자가 「고치기」로 다시 열 때 고른 주제가 이어지게). 묶음을 아직 모르면 None (모델을 부르지 않는다)."""
    data = insights.cached(video_id, db_path, stale_ok=True)
    if not data or not data.get("clusters"):
        return None
    return [c["label"] for c in match_topics(label.split(" · "), data["clusters"], topics)]


JSON_AGAIN = '앞의 답은 JSON이 깨져 읽지 못했다. 같은 내용을 JSON 한 개로만 다시 낸다. 문자열 안의 큰따옴표는 \\"로, 역슬래시는 \\\\로 쓴다.'


def _json_object(raw: str) -> dict | None:
    """모델이 낸 글에서 JSON 객체 하나 (못 읽으면 None). JSON 표기가 아닌 역슬래시(수식의 「\\log」 「\\(」)는 그 글자 그대로 읽는다."""
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return None
    for text in (m.group(0), re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", m.group(0))):
        try:
            got = json.loads(text)
        except json.JSONDecodeError:
            continue
        return got if isinstance(got, dict) else None
    return None


SUGGEST_MIN = 3                     # 교수자 화면의 제안이 주제를 내미는 최소 질문 수 (dashboard.js의 SUGGEST_MIN과 같은 값)
READY_MAX = 80
READY_WAIT = 90.0                   # 만드는 중에 눌렀을 때 기다리는 한도(초). 넘으면 그 자리에서 만든다
_ready: list[dict] = []             # 미리 만든 초안 {video, labels, hints, draft, done, clean}. 메모리에만 두고 한 번 쓰면 지운다 (ADR-0068)
_ready_guard = threading.Lock()


def _pairs(labels, hints) -> tuple[list[str], list]:
    if isinstance(labels, str):
        labels, hints = [labels], [hints] if isinstance(hints, dict) else None
    pairs = list(dict(zip(labels, hints or [None] * len(labels))).items())[:MAX_TOPICS]          # 같은 이름은 한 번
    return [p[0] for p in pairs], [p[1] for p in pairs]


def default_picks(clusters: list[dict]) -> list[str]:
    """교수자 화면의 제안이 처음 골라 두는 주제 (dashboard.js topPicks와 같은 규칙): 설명을 더 원한 질문이 둘 이상인 주제를 많은 순으로, 없으면 질문이 SUGGEST_MIN개 이상인 주제, 둘까지."""
    by_need = sorted((c for c in clusters if (c.get("need") or 0) >= 2), key=lambda c: -c["need"])
    use = by_need or [c for c in clusters if (c.get("size") or 0) >= SUGGEST_MIN]
    return [c["label"] for c in use[:2]]


def _topic_hint(c: dict) -> dict:
    """주제를 고를 때의 질문 (dashboard.js hintFor와 같은 모양): 질문이 늘어 묶음 이름이 바뀌어도 같은 주제를 찾는다."""
    return {"ids": list(c.get("ids") or [])[:200], "qs": list(dict.fromkeys(q for q in [c.get("representative"), *(c.get("examples") or [])] if q))[:6]}


def _topics_now(labels: list[str], hints: list | None, clusters: list[dict]) -> frozenset:
    return frozenset(c["label"] for c in match_topics(labels, clusters, hints, []))


def _real_questions(video_id: str) -> int:
    with corpus.connect() as con:
        return con.execute("SELECT COUNT(*) FROM questions WHERE video_id=? AND synthetic=0", (video_id,)).fetchone()[0]


def forget_drafts() -> None:
    """「처음 상태로」: 방문자 질문이 섞인 강의에서 만든 초안은 버린다. 시작 상태에서 만든 것은 되돌린 뒤에도 그대로 맞는다."""
    with _ready_guard:
        _ready[:] = [e for e in _ready if e["clean"]]


def warm_draft(video_id: str) -> None:
    """시연 모드에서만: 제안이 처음 골라 두는 주제의 초안을 미리 만들어 둔다 (ADR-0068). 「초안 만들기」 뒤 6~16초(F179)를 기다리던 것.
    만드는 일은 누를 때와 같은 _draft이고 시점만 앞선다. 처음 골라 둔 주제(둘까지)와 그중 하나만 남긴 경우를 만든다.
    학생이 그 강의를 열 때와 질문 뒤에 부른다(12/29: 질문 뒤에만 시작하면 답이 끝나고 11초 뒤에야 준비됐다). 이미 만들었거나 만드는 중인 주제는 다시 만들지 않는다.
    저장된 묶음만 본다(여기서 묶음을 계산하지 않는다). 이미 올린 보충 자료가 있는 강의와 제안이 뜨지 않는 강의는 건너뛴다. 실패는 조용히 넘어간다(누르면 평소처럼 만든다)."""
    try:
        if not corpus.show_demo() or items(video_id, counts=False):
            return
        clusters = (insights.cached(video_id, None, stale_ok=True) or {}).get("clusters") or []
        picks = default_picks(clusters)
        if not picks:
            return
        by = {c["label"]: c for c in clusters}
        clean = not _real_questions(video_id)
    except Exception:
        return
    todo = []
    with _ready_guard:
        have = {_topics_now(e["labels"], e["hints"], clusters) for e in _ready if e["video"] == video_id}
        for labels in [picks] + ([[p] for p in picks] if len(picks) > 1 else []):
            if frozenset(labels) in have:
                continue
            e = {"video": video_id, "labels": labels, "hints": [_topic_hint(by[x]) for x in labels], "draft": None, "done": threading.Event(), "clean": clean}
            _ready.append(e); todo.append(e)
        del _ready[:-READY_MAX]
    if not todo:
        return
    warm(video_id)                                                         # 원본 스타일도 읽어 둔다 (이어지는 미리 보기가 바로)

    def one(e):
        try:
            e["draft"] = _draft(video_id, e["labels"], hints=e["hints"])
        except Exception as err:
            _log.info("보충 자료 초안 미리 만들기 실패 %s %s: %s", video_id, e["labels"], err)
            with _ready_guard:
                if e in _ready:
                    _ready.remove(e)
        finally:
            e["done"].set()

    threads = [threading.Thread(target=one, args=(e,), daemon=True) for e in todo]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def _take_ready(video_id: str, labels: list[str], hints: list | None) -> dict | None:
    """고른 주제와 같은 주제로 미리 만든 초안 (고른 순서는 따지지 않는다). 만드는 중이면 끝나기를 기다린다. 한 번 쓰면 지운다."""
    try:
        clusters = (insights.cached(video_id, None, stale_ok=True) or {}).get("clusters") or []
        want = _topics_now(labels, hints, clusters)
        if not want:
            return None
        with _ready_guard:
            hit = next((e for e in _ready if e["video"] == video_id and _topics_now(e["labels"], e["hints"], clusters) == want), None)
            if hit is not None:
                _ready.remove(hit)
    except Exception:
        return None
    if hit is None or not hit["done"].wait(READY_WAIT):
        return None
    return hit["draft"]


def draft(video_id: str, labels, *, hints: list | None = None, embedder=None, llm=None, checker=None, db_path=None) -> dict:
    """「초안 만들기」: 시연 모드에서 미리 만들어 둔 초안이 있으면 그것을 한 번만 쓰고(warm_draft), 없으면 지금 만든다(_draft). 「다시 만들기」는 늘 새로 쓴다."""
    if not (embedder or llm or checker or db_path):
        made = _take_ready(video_id, *_pairs(labels, hints))
        if made is not None:
            return made
    return _draft(video_id, labels, hints=hints, embedder=embedder, llm=llm, checker=checker, db_path=db_path)


def _draft(video_id: str, labels, *, hints: list | None = None, embedder=None, llm=None, checker=None, db_path=None) -> dict:
    """이 강의의 보충 자료 초안: 고른 주제(labels, 고를 때의 질문 hints)의 학생 질문에 함께 답한다 {labels, label, title, points, topics, missing, …}.
    맞는 주제가 하나도 없으면 LookupError."""
    labels, hints = _pairs(labels, hints)
    data = insights.cached(video_id, db_path, stale_ok=True) or insights.insights(video_id, db_path=db_path)
    missing: list[str] = []
    clusters = match_topics(labels, data.get("clusters") or [], hints, missing)
    if not clusters:
        raise LookupError(", ".join(labels))
    labels = [c["label"] for c in clusters]                               # 지금 묶음의 이름으로 (질문이 늘어 이름이 바뀐 주제도 이어서 쓴다)
    label = " · ".join(labels)
    when = {}                                                              # 질문 → 그 주제에서 질문이 몰린 시점 (근거를 그 근처에서 먼저 찾는다). 주제마다 대표 질문을 먼저
    for q, c in [(c["representative"], c) for c in clusters] + [(e, c) for c in clusters for e in (c.get("examples") or [])]:
        when.setdefault(q, float(c.get("t_median") or 0))
    questions = list(when)[:max(6, len(clusters) + 2)]
    qvecs = _POOL.submit(embedder or gateway.embed, questions)            # 질문 임베딩(약 1.9초, 11/28 측정)을 강의 불러오기·언어 판별과 동시에
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise LookupError(video_id)
    chunks, mat = loaded
    slide_texts = [c["text"] for c in chunks if c.get("kind") == "slide"]
    deck = "\n".join(slide_texts)
    lang = deck_language(deck) if deck else "ko"
    lines_f = _POOL.submit(_example_lines, video_id, slide_texts)          # 원본 글머리 줄: 원본을 처음 읽으면 약 0.9초라 임베딩과 동시에 (11/28 측정)
    q_topic = {q: k for k, c in enumerate(clusters) for q in [c["representative"], *(c.get("examples") or [])]}          # 질문 → 그 질문의 주제 번호 (항목이 어느 주제인지 모델이 안 적었을 때)
    many = max(0, len(clusters) - 2)                                       # 주제가 많으면 근거·항목·답 길이를 그만큼 늘린다 (6개 주제에 5개 항목이면 빠지는 주제가 생기고 JSON이 잘렸다)
    hits, unfound = gather(chunks, mat, qvecs.result(), [when[q] for q in questions], n_speech=SPEECH_EVIDENCE + 2 * many, n_slide=SLIDE_EVIDENCE + many)
    if not hits:
        raise ValueError("이 주제의 질문에 답할 강의 내용을 찾지 못했어요")
    ev = "\n".join(f"[{i}] ({'교수님 설명 ' if h['kind'] == 'speech' else '강의안 '}{_where(h)}) {h['text'][:700]}" for i, h in enumerate(hits, 1))
    asked = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
    lines = lines_f.result()
    examples = "\n".join(f"- {x}" for x in lines)
    user = f"[주제] {label}\n[학생 질문]\n{asked}\n\n" + need_hint(clusters)
    if len(clusters) > 2:                                                  # 주제가 많으면 주제마다 하나 이상 (기본 3~5개로는 빠지는 주제가 생긴다)
        user += f"[항목 수] 주제가 {len(clusters)}개라 points는 주제마다 하나 이상, 많아야 {MAX_POINTS + len(clusters) - 2}개.\n\n"
    if len(clusters) > 1:                                                  # 주제마다 소제목 아래에 묶는다 (11/28 하은 님: 다룰 주제를 여럿 골라도 소제목이 하나라 무엇이 어느 주제인지 몰랐다)
        user += ("[주제 목록]\n" + "\n".join(f"{k}. {c['label']}" for k, c in enumerate(clusters, 1)) + "\n"
                 '[주제별 묶기] points마다 그 항목이 답하는 주제의 번호를 "t"에 적고, 같은 주제의 항목끼리 주제 목록 순서로 이어 쓴다. '
                 '"heads"에 주제 번호마다 그 묶음의 소제목을 강의자료 글머리처럼 짧게 적는다: {"1": "소제목", "2": "소제목"}. '
                 "이때 heading은 쓰지 않는다(소제목이 주제마다 있다).\n\n")
    prev = previous_for(video_id, db_path)                                # 지난 보충 자료를 근거로 답한 질문(관련 질문)은 이번 초안의 재료다 (ADR-0047)
    again = [q["text"] for q in prev.get("questions") or []][:RELATED_IN_DRAFT]
    if again:
        user += f"[지난 보충 자료를 보고도 나온 질문] (지난 보충 자료 「{prev['title']}」)\n" + "\n".join(f"- {q}" for q in again) + "\n\n"
    user += f"[강의자료 문장 예시]\n{examples or '(없음)'}\n\n" + (ending_rule(lines, slide_texts) if lang == "ko" else "") + f"[근거]\n{ev}"
    system = SYSTEM.replace("{latin}", "근거에 없는 숫자·영문 낱말을 쓰지 않는다. " if lang == "ko" else "") + (" " + LANG_EN + "." if lang == "en" else "")
    call = llm or (lambda m: gateway.chat(m, max_tokens=1500 + 350 * many, model=config.INSIGHT_MODEL))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    gen = _json_object(call(messages))
    if gen is None:                                                        # 모델이 낸 JSON이 깨졌다 (12/01: 영어 자료 13개 주제 중 2개가 이것으로 초안 전체가 실패했고 교수자에게 영문 오류가 그대로 나갔다, F156). 한 번 더 받는다
        gen = _json_object(call(messages + [{"role": "user", "content": JSON_AGAIN}]))
    if gen is None:
        raise ValueError("초안을 만들지 못했어요")
    pool = hits + ([{"text": deck}] if lang == "en" else [])        # 영어 자료는 이름·식별자 모양 낱말만, 이 강의자료 전체에 대고 본다(verify.py)
    points, dropped, ungrounded, answered = [], [], 0, set()
    nums = lambda v, top: {int(n) for n in (v if isinstance(v, list) else [v]) if str(n).isdigit() and 1 <= int(n) <= top}          # noqa: E731
    for p in _as_list(gen.get("points"))[:MAX_POINTS + many]:
        p = p if isinstance(p, dict) else {"text": str(p)}               # 모델이 항목을 글로만 준 경우
        text = strip_cites(str(p.get("text", "")), len(hits))[:400]          # 모델이 글 안에 붙인 근거 번호는 지운다 (근거는 따로 단다). 길이는 미리 보기·올리기가 받는 데까지 (넘으면 422로 빈 시트가 됐다)
        raw_src = p.get("src", [])
        src = [int(n) for n in (raw_src if isinstance(raw_src, list) else [raw_src]) if str(n).isdigit() and 1 <= int(n) <= len(hits)]
        if not src:                                               # 근거 번호를 달지 못한 항목은 강의에 없는 설명이다: 싣지 않는다 (예전에는 「추가 설명」으로 실었다, ADR-0053)
            ungrounded += 1
            continue
        text, bad = verify.trim(text, pool, label, english=lang == "en")                # 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다
        dropped += bad
        if text:
            raw_keys = p.get("keys") or []
            keys = [str(k).strip()[:40] for k in (raw_keys if isinstance(raw_keys, list) else [raw_keys]) if str(k).strip() and str(k).strip() in text][:2]          # 글 하나로 오면 글자마다 강조되던 것
            qs = nums(p.get("q") or [], len(questions))
            t = nums(p.get("t") or [], len(clusters))
            by_q = [q_topic[questions[n - 1]] for n in sorted(qs) if questions[n - 1] in q_topic]
            points.append({"text": text, "sources": sorted({_where(hits[n - 1]) for n in src}), "keys": keys,
                           "q": [questions[n - 1] for n in sorted(qs)][:MAX_Q],          # 이 항목이 답한 질문: 올릴 때 함께 저장해 복습 시트가 질문 아래에 이 항목을 잇는다 (11/30 하은 님: 보충 자료는 많이 나온 질문에 맞춘 재구성)
                           "topic": (min(t) - 1) if t else (max(set(by_q), key=by_q.count) if by_q else None)})          # 모델이 적은 주제, 없으면 그 항목이 답한 질문들의 주제
            answered |= qs
    if not points:
        raise ValueError("이 주제의 질문에 답할 강의 내용을 찾지 못했어요" if ungrounded or not gen.get("points") else "초안을 만들지 못했어요")          # 모델이 항목을 하나도 내지 않은 것도 「강의에 없다」는 뜻이다 (이유 없는 실패로 보이지 않게)
    told = nums(gen.get("uncovered") or [], len(questions))
    uncovered = [q for i, q in enumerate(questions) if (i + 1 in told or i in unfound) and i + 1 not in answered]          # 닮은 근거가 없던 질문(코드)과 근거로 답할 수 없다고 한 질문(모델). 실린 항목이 답한 질문은 뺀다 (답해 놓고 다루지 않았다고도 적는 일이 있었다)
    heading = str(gen.get("heading") or "").strip()[:80]
    probe = heading.lower() if lang == "en" else heading                 # 영어 소제목은 낱말마다 대문자로 쓰는 일이 많아 숫자·식별자만 본다
    if not heading or verify.trim(probe, pool, label, english=lang == "en")[1]:
        heading = "" if lang == "en" else label[:80]                     # 영어 자료에 한국어 주제 이름을 넣지 않는다
    table, bad_t = clean_table(gen.get("table"), pool, label, lang == "en")
    chart, bad_c = clean_chart(gen.get("chart"), pool, label, lang == "en")
    judged = _POOL.submit(check, points, table, ev, llm=checker)          # 뜻까지 근거와 맞는지 다른 계열 모델이 본다: 걸린 항목은 교수자 시트에 경고로. 그래프 찾기와 동시에 (판정은 항목과 표만 본다, 둘이 이어지면 약 1.8초 더 걸렸다)
    if chart is None and len(set(AMOUNT.findall(ev))) >= 3:              # 초안이 그래프를 건너뛰었는데 근거에 금액이 여럿이면 그래프만 따로 한 번 찾는다 (11/28: 한 번에 다 쓰게 하면 luna가 그래프를 늘 건너뛰었다)
        chart, more = clean_chart(suggest_chart(ev, lang, llm), pool, label, lang == "en")
        chart = chart if chart and len(chart["labels"]) >= 3 else None    # 따로 찾은 그래프는 시점·경우가 셋 이상일 때만 (억지로 끼워 넣지 않는다, 11/28)
        bad_c += more
    verdict = judged.result()
    for i, (p_, f) in enumerate(zip(points, verdict["points"])):
        p_["flag"] = f
        p_["_why"] = verdict["why"].get(f"P{i + 1}")
    if table:
        table["flags"] = verdict["rows"]
    if len(clusters) > 1:
        points, heading = group_by_topic(points, gen.get("heads"), clusters, pool, label, lang), ""
    why = {f"P{i + 1}": p_.pop("_why") for i, p_ in enumerate(points) if p_.get("_why")}          # 묶으며 순서가 바뀌었다: 판정 이유를 새 순서로
    for p_ in points:
        p_.pop("_why", None)
    return {"labels": labels, "label": label, "lang": lang, "title": str(gen.get("title") or label).strip()[:80], "heading": heading, "points": points,
            "table": table, "chart": chart, "dropped": dropped + bad_t + bad_c, "checked": verdict["checked"], "why": why,
            "topics": [topic_hint(c) for c in clusters], "missing": missing,          # topics: 올릴 때 함께 저장해 다시 열 때 주제를 이어 찾는다
            "uncovered": uncovered, "ungrounded": ungrounded, "asked": len(questions)}          # uncovered: 강의에서 다루지 않은 질문 (쓰지 않고 교수자에게 알린다). ungrounded: 근거를 달지 못해 버린 항목 수


MAX_COLS, MAX_ROWS, MAX_LABELS, MAX_SERIES = 4, 6, 8, 3
CHECK_SYSTEM = ("너는 대학 강의 보충 자료의 검증자다. 보충 자료는 교수님이 강의에서 한 설명만 담아야 한다. "
                "[항목]마다 그 내용이 [근거] 안에 실제로 있는지 본다: 바꿔 말한 것은 괜찮지만 근거에 없는 주장(강의 밖 지식을 보탠 것), 근거와 반대인 주장(조건·대상·방향이 뒤바뀐 것), 근거보다 넓게 일반화한 주장은 문제다. "
                "근거에 없으면 unsupported, 일부만 있으면 partly. "
                'JSON 한 개로만 답한다: {"items": [{"id": "항목 번호", "verdict": "supported"|"partly"|"unsupported", "why": "문제일 때만 한 줄"}]}.')


def check_model() -> str | None:
    """판정 모델: 초안을 쓴 모델(INSIGHT_MODEL)과 다른 계열 (같은 계열은 같은 실수를 놓친다, ADR-0016)."""
    fam = lambda m: re.split(r"[-_/]", m.lower())[0]                    # noqa: E731
    return next((m for m in config.REVIEW_MODELS if fam(m) != fam(config.INSIGHT_MODEL)), None)


def check(points: list[dict], table: dict | None, evidence: str, *, llm=None) -> dict:
    """초안 항목과 표 행을 근거에 대고 한 번에 판정한다(모델 한 번). {"points": [판정], "rows": [판정], "checked": bool}.
    판정: None(근거에 있음) | "partly" | "unsupported". 모델이 답하지 않으면 checked=False이고 경고를 달지 않는다."""
    items = [(f"P{i + 1}", "[강의] " + p["text"]) for i, p in enumerate(points)]
    items += [(f"T{i + 1}", "[강의] " + " | ".join(f"{h}: {c}" for h, c in zip(table["header"], r))) for i, r in enumerate((table or {}).get("rows") or [])]
    none = {"points": [None] * len(points), "rows": [None] * len(((table or {}).get("rows") or [])), "why": {}, "checked": False}
    model = check_model()
    if not items or (llm is None and model is None):
        return none
    user = f"[근거]\n{evidence}\n\n[항목]\n" + "\n".join(f"{k}) {t}" for k, t in items)
    try:
        raw = (llm or (lambda m: gateway.chat(m, max_tokens=700, model=model)))([{"role": "system", "content": CHECK_SYSTEM}, {"role": "user", "content": user}])
        m = re.search(r"\{.*\}", raw or "", re.S)
        got = {str(x.get("id", "")).strip(): x for x in (json.loads(m.group(0)).get("items") or [])} if m else {}
    except Exception:
        _log.exception("보충 자료 판정을 하지 못했어요")
        return none
    if not got:
        return none
    flag = lambda k: (got.get(k) or {}).get("verdict") if (got.get(k) or {}).get("verdict") in ("partly", "unsupported") else None          # noqa: E731
    return {"points": [flag(f"P{i + 1}") for i in range(len(points))], "rows": [flag(f"T{i + 1}") for i in range(len(none["rows"]))],
            "why": {k: str(v.get("why") or "")[:120] for k, v in got.items() if flag(k)}, "checked": True}


def _as_list(v) -> list:
    """모델이 목록 자리에 다른 것(객체·글)을 주면 빈 목록으로 본다: 잘라 쓰다 KeyError로 「주제를 찾지 못했어요」(404)나 500이 나갔다 (12/09 점검)."""
    return v if isinstance(v, list) else []


def clean_table(t, pool: list[dict], label: str, english: bool) -> tuple[dict | None, list[str]]:
    """모델이 낸 표를 다듬는다: 열 2~4개, 행 2~6개. 근거 밖 숫자·낱말이 든 행은 빼고, 머리줄에 있으면 표를 버린다."""
    if not isinstance(t, dict):
        return None, []
    header = [str(x).strip()[:40] for x in _as_list(t.get("header"))][:MAX_COLS]
    if len(header) < 2:
        return None, []
    if verify.unsupported(" ".join(header), pool, label, english):
        return None, verify.unsupported(" ".join(header), pool, label, english)
    rows, bad = [], []
    for r in _as_list(t.get("rows"))[:MAX_ROWS]:
        if not isinstance(r, list):
            continue
        cells = ([str(x).strip()[:60] for x in r] + [""] * len(header))[:len(header)]
        miss = verify.unsupported(" ".join(cells), pool, label, english)
        if miss:
            bad += miss
        elif any(cells):
            rows.append(cells)
    return ({"header": header, "rows": rows} if len(rows) >= 2 else None), bad


def _num_text(v: float) -> list[str]:
    """수를 근거 글에서 찾을 때의 모양들 (500000, 500,000, 0.5)."""
    if float(v).is_integer():
        n = int(v)
        return [str(n), f"{n:,}"]
    return [repr(float(v)).rstrip("0").rstrip(".")]


AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+")                                   # 근거 속 금액 (「256,198」)
CHART_SYSTEM = ("너는 강의자료로 그래프를 만드는 도우미다. [근거]에서 시점이나 경우마다 바뀌는 금액(예: 시점별 리스부채 장부금액, 해마다 이자비용과 상환액)을 찾아 "
                "막대나 선 그래프 하나를 만든다. 수는 [근거]에 쓰인 그대로만 쓰고 계산해서 새 수를 만들지 않는다. 항목 이름과 제목은 [근거]의 말로 짧게. "
                "시점이나 경우가 셋 이상인 금액의 흐름이 없거나 그래프가 내용에 억지스러우면 null. JSON 한 개만: "
                '{"chart": {"type": "bar" 또는 "line", "title": "제목", "labels": ["항목"], "series": [{"name": "계열 이름", "values": [수]}], "unit": "단위"}} 또는 {"chart": null}')


def suggest_chart(ev: str, lang: str, llm=None):
    """근거만 보고 그래프 하나를 찾는다 (없으면 None). 수가 근거에 그대로 있는지는 clean_chart가 본다."""
    try:
        raw = (llm or (lambda m: gateway.chat(m, max_tokens=500, model=config.INSIGHT_MODEL)))(
            [{"role": "system", "content": CHART_SYSTEM + (" " + LANG_EN + "." if lang == "en" else "")}, {"role": "user", "content": f"[근거]\n{ev}"}])
        m = re.search(r"\{.*\}", raw or "", re.S)
        return (json.loads(m.group(0)) if m else {}).get("chart")
    except Exception:
        return None


def clean_chart(c, pool: list[dict], label: str, english: bool) -> tuple[dict | None, list[str]]:
    """그래프는 모든 수가 근거 글에 그대로 있을 때만 남긴다 (수를 지어내면 그래프 전체를 버린다)."""
    if not isinstance(c, dict):
        return None, []
    labels = [str(x).strip()[:24] for x in _as_list(c.get("labels"))][:MAX_LABELS]
    series = []
    for sr in _as_list(c.get("series"))[:MAX_SERIES]:
        if not isinstance(sr, dict):
            return None, []
        try:
            vals = [float(v) for v in _as_list(sr.get("values"))]
        except (TypeError, ValueError):
            return None, []
        if len(vals) == len(labels):
            series.append({"name": str((sr or {}).get("name") or "").strip()[:24], "values": vals})
    if len(labels) < 2 or not series or sum(len(sr["values"]) for sr in series) < 3:          # 견줄 수가 셋은 돼야 그래프다 (지시와 같게, 11/28: 막대 둘짜리가 나왔다)
        return None, []
    nums = verify.Pool(" ".join(h.get("text", "") for h in pool)).nums          # 근거 글의 숫자 묶음: 이어 붙인 글의 부분(「1564900」 안의 「564」)으로 통과시키지 않는다
    missing = [_num_text(v)[0] for sr in series for v in sr["values"] if not any(t.replace(",", "") in nums for t in _num_text(v))]
    words = verify.unsupported(" ".join(labels + [sr["name"] for sr in series] + [str(c.get("title") or "")]), pool, label, english)
    if missing or words:
        return None, missing + words
    kind = c.get("type") if c.get("type") in ("bar", "line") else "bar"
    return {"type": kind, "title": str(c.get("title") or "").strip()[:60], "labels": labels, "series": series, "unit": str(c.get("unit") or "").strip()[:12]}, []


def gather(chunks, mat, qvecs, times, n_speech: int = SPEECH_EVIDENCE, n_slide: int = SLIDE_EVIDENCE) -> tuple[list[dict], set[int]]:
    """질문마다 찾은 근거를 돌아가며 고른다: 질문마다 가장 닮은 것부터 하나씩(교수님 설명 n_speech개, 강의안 n_slide개까지), 같은 구간은 한 번만.
    점수 순으로만 고르면 근거가 한 질문에 몰려 다른 질문은 강의에 있는데도 근거 없이 남았다(그 자리를 강의 밖 설명이 채웠다, ADR-0053).
    답변과 같은 기준(MIN_SIMILARITY)보다 덜 닮은 것은 근거로 주지 않는다. 반환: (근거, 닮은 근거가 하나도 없던 질문의 순번).
    times[i]: i번째 질문의 주제에서 질문이 몰린 시점(그 근처의 설명을 먼저 찾는다). 대본 구간은 시간 순, 강의안은 쪽 순으로 놓는다(설명의 흐름대로)."""
    per = [sorted((h for h in retrieve(chunks, mat, qv, t)["hits"] if h["score"] >= config.MIN_SIMILARITY), key=lambda h: -h["score"]) for qv, t in zip(qvecs, times)]
    unfound = {i for i, hs in enumerate(per) if not hs}

    def pick(kind: str, n: int) -> list[dict]:
        lists = [[h for h in hs if h["kind"] == kind] for hs in per]
        out, seen = [], set()
        for rank in range(max((len(x) for x in lists), default=0)):
            for hs in lists:
                if rank < len(hs) and hs[rank]["index"] not in seen and len(out) < n:
                    seen.add(hs[rank]["index"])
                    out.append(hs[rank])
        return out
    slides_ = pick("slide", n_slide) + []
    have = {h["index"] for h in slides_}
    by_page = {int(c["page"]): i for i, c in enumerate(chunks) if c.get("kind") == "slide" and c.get("page")}
    for h in list(slides_):                                               # 계산 예제의 문제 쪽을 골랐으면 같은 예제의 다음 쪽(풀이·조정표)도 함께 (11/28: 문제 쪽만 가서 표·그래프로 엮을 숫자가 없었다)
        m = re.search(r"\[예제\s*[\d\-]+\]", h.get("text") or "")
        j = by_page.get(int(h.get("page") or 0) + 1)
        if m and j is not None and j not in have and m.group(0) in chunks[j]["text"] and len(slides_) < n_slide + SOLUTION_PAGES:
            have.add(j)
            slides_.append({"index": j, **chunks[j], "score": h["score"], "where": "slide"})
    return sorted(pick("speech", n_speech), key=lambda h: float(h["start"])) + sorted(slides_, key=lambda h: int(h["page"] or 0)), unfound


_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="supplement")


def _example_lines(video_id: str, slide_texts: list[str]) -> list[str]:
    """초안에 보여 줄 이 자료의 문장 예: 원본이 있으면 그 글머리 줄, 없거나 실패하면 강의자료 글에서."""
    try:
        src = source_pdf(video_id)
        return supplement_style.body_lines(src) if src else style_lines(slide_texts)
    except Exception:
        return style_lines(slide_texts)


def warm(video_id: str) -> None:
    """이 강의의 원본 스타일(글머리·글꼴·바탕 쪽)을 미리 읽어 둔다: 첫 미리 보기의 약 0.8초(11/28 측정)를 교수자가 기다리지 않게. 실패는 조용히 넘긴다(미리 보기가 다시 한다)."""
    def go():
        try:
            src = source_pdf(video_id)
            if src is not None:
                supplement_style._load(src, corpus.get_meta(video_id)["course"])
        except Exception:
            _log.debug("원본 스타일 미리 읽기 실패: %s", video_id, exc_info=True)
    _POOL.submit(go)


_same_deck: dict[str, str | None] = {}       # 영상 → 같은 강의안 원본을 가진 강좌 자료 (한 번 찾으면 기억한다)


def _deck_of(video_id: str) -> str | None:
    """원본 파일이 없는 영상의 강의안과 쪽 글이 같은 강좌 자료(원본이 있는 것)의 번호. 영상의 강의안 쪽 절반 넘게가 같은 쪽 번호에 같은 글이면 같은 강의안이다.
    영상 강의는 강좌의 PDF 강의안을 쪽 글로만 받아 원본이 없는 일이 많았다(재무회계 영상 21개 중 14개, 11/28): 그런 영상의 보충 자료가 원본 스타일이 아니라 기본 틀로 그려졌다."""
    if video_id in _same_deck:
        return _same_deck[video_id]
    found = None
    course = corpus.get_meta(video_id)["course"]
    with corpus.connect() as con:
        mine = dict(con.execute("SELECT page, text FROM chunks WHERE video_id=? AND kind='slide'", (video_id,)).fetchall())
        others = [r[0] for r in con.execute("SELECT id FROM videos WHERE course=? AND id != ?", (course, video_id)).fetchall()] if course and mine else []
        best = 0
        for other in others:
            if ingest.source_path(other) is None:
                continue
            same = sum(1 for pg, t in con.execute("SELECT page, text FROM chunks WHERE video_id=? AND kind='slide'", (other,)) if mine.get(pg) == t)
            if same > best:
                best, found = same, other
        if best * 2 <= len(mine):
            found = None
    if found:                                                              # 못 찾은 것은 기억하지 않는다: 나중에 강의안이 올라오면 찾는다
        _same_deck[video_id] = found
    return found


def source_pdf(video_id: str):
    """스타일을 읽을 원본 PDF (PowerPoint 원본은 한 번 PDF로 바꿔 옆에 둔다). 영상에 원본이 없으면 같은 강의안 원본을 가진 강좌 자료의 것(_deck_of). 없으면 None."""
    src = ingest.source_path(video_id)
    if src is None and corpus.course_of(video_id) is None:
        deck = _deck_of(video_id)
        src = ingest.source_path(deck) if deck else None
    if src is None:
        return None
    if src.suffix == ".pdf":
        return src
    out = src.with_suffix(src.suffix + ".pdf")
    if not out.is_file() or out.stat().st_mtime < src.stat().st_mtime:
        pdf = convert.to_pdf(src.read_bytes(), src.suffix[1:])
        if pdf is None:
            return None
        out.write_bytes(pdf)
    return out


def _first_page(points: list[dict]) -> int | None:
    for p in points:
        for s in p.get("sources") or []:
            m = re.fullmatch(r"(\d+)쪽", s)
            if m:
                return int(m.group(1))
    return None


def render(video_id: str, title: str, points: list[dict], *, heading: str = "", figure_page: int | None = None, table: dict | None = None, chart: dict | None = None,
           layout: dict | None = None, textboxes: list[dict] | None = None) -> bytes:
    """보충 자료 PDF. 원본이 있으면 그 스타일, 없거나 실패하면 쪽 화면 틀. 절 번호는 표·그림 쪽, 없으면 첫 근거 쪽에서 읽는다."""
    try:
        src = source_pdf(video_id)
        if src is not None:
            return supplement_style.render(src, title, heading, points, figure_page=figure_page, section_page=figure_page or _first_page(points), table=table, chart=chart,
                                           layout=layout, textboxes=textboxes, course=corpus.get_meta(video_id)["course"])
    except Exception:
        _log.exception("원본 스타일로 만들지 못해 기본 틀로 만들어요: %s", video_id)
    return supplement_pdf.render(video_id, title, points)


def slide_id(video_id: str, sid: int) -> str:
    """쪽 이미지 폴더 이름. 영상 번호를 넣는다: 시험 DB와 실제 DB의 보충 자료 번호가 같아도 파일이 겹치지 않게."""
    return f"sup-{video_id}-{sid}"


def pdf_path(video_id: str, sid: int):
    return PDF_DIR / f"{video_id}-{sid}.pdf"


def preview(video_id: str, title: str, points: list[dict], *, heading: str = "", figure_page: int | None = None, table: dict | None = None, chart: dict | None = None,
            layout: dict | None = None, textboxes: list[dict] | None = None) -> dict:
    """교수자 화면의 미리 보기 {images: 쪽마다 PNG(앞 네 쪽), boxes: 항목마다 자리(쪽 대비 0~1, 원본 스타일일 때만)}.
    교수자는 미리 보기 위의 글을 눌러 바로 고친다(같은 글을 목록으로 한 번 더 보이지 않는다)."""
    movable = False                                                       # 편집 모드(옮기기·글상자)는 원본 스타일로 그릴 때만 된다
    try:
        src = source_pdf(video_id)
        if src is not None:
            pdf, where = supplement_style.render(src, title, heading, points, figure_page=figure_page, section_page=figure_page or _first_page(points),
                                                 table=table, chart=chart, boxes=True, layout=layout, textboxes=textboxes, course=corpus.get_meta(video_id)["course"])
            movable = True
        else:
            pdf, where = supplement_pdf.render(video_id, title, points, boxes=True)
    except Exception:
        _log.exception("원본 스타일 미리 보기를 만들지 못해 기본 틀로 만들어요: %s", video_id)
        pdf, where = supplement_pdf.render(video_id, title, points, boxes=True)
    return {"images": supplement_pdf.preview_pngs(pdf, width=PREVIEW_WIDTH, limit=4), "boxes": where, "movable": movable}


def _points(points: list[dict]) -> list[dict]:
    """저장하는 항목의 꼴. q(이 항목이 답한 질문)는 소제목 줄이 아닌 항목에만, 있을 때만 남긴다(교수자가 직접 더한 항목에는 없다)."""
    def qs(p):
        return [str(q).strip()[:200] for q in (p.get("q") or []) if str(q).strip()][:MAX_Q] if not p.get("head") else []
    return [{"text": p["text"], "sources": list(p.get("sources") or []), "keys": [k for k in (p.get("keys") or []) if k], **({"head": True} if p.get("head") else {}),
             **({"q": qs(p)} if qs(p) else {})} for p in points]


def answers(s: dict, clusters: list[dict]) -> dict[int, list[dict]]:
    """올린 보충 자료의 항목을 지금 묶음(주제)에 잇는다 {묶음 번호: [항목]}. 복습 시트가 많이 나온 질문 아래에 그 질문에 답하는 항목을 보인다.
    항목이 답한 질문(q)이 대표·예시 질문에 든 묶음이 먼저다. q가 없거나(이 칸이 생기기 전에 올린 자료) 그 질문이 지금 묶음에 없으면,
    소제목 묶음의 순서로 저장된 주제(topics, 질문 번호)를 지금 묶음에서 찾아 잇는다. 어느 쪽으로도 못 찾은 항목은 잇지 않는다(틀리게 잇느니 비워 둔다)."""
    points = s.get("points") or []
    asked = [{_squash(x) for x in [c.get("representative")] + list(c.get("examples") or []) if x} for c in clusters]
    topics = [t for t in (s.get("topics") or []) if isinstance(t, dict)]
    heads = sum(1 for p in points if p.get("head"))
    by_group = {}
    if topics and heads in (0, len(topics)) and (heads or len(topics) == 1):          # 소제목 줄이 주제마다 하나씩 있을 때만 순서로 짝짓는다 (항목이 없어 빠진 주제가 있으면 순서를 믿을 수 없다)
        for g, hint in enumerate(topics):
            c = _match_one("", hint, clusters)
            if c is not None:
                by_group[g] = clusters.index(c)
    out: dict[int, list[dict]] = {}
    g = -1 if heads else 0
    for p in points:
        if p.get("head"):
            g += 1
            continue
        mine = {_squash(q) for q in p.get("q") or []}
        best = max(range(len(clusters)), key=lambda k: len(mine & asked[k])) if mine and clusters else None
        k = best if best is not None and mine & asked[best] else by_group.get(g)
        if k is not None:
            out.setdefault(k, []).append(p)
    return out


def _src_key(s: str):
    m = re.fullmatch(r"(\d+):(\d{2})", s)
    if m:
        return (0, int(m.group(1)) * 60 + int(m.group(2)))
    m = re.fullmatch(r"(\d+)쪽", s)
    return (1, int(m.group(1))) if m else (2, 0)


def group_by_topic(points: list[dict], heads, clusters: list[dict], pool, label: str, lang: str) -> list[dict]:
    """주제가 둘 이상인 초안: 항목을 주제 순서로 묶고, 묶음마다 소제목 줄({head: True})을 앞에 둔다.
    소제목 줄의 sources는 그 묶음 항목들의 근거(강의 시점·강의안 쪽)를 모은 것이다: 교수님이 어느 설명에서 나온 내용인지 보고, 학생도 강의에서 찾아갈 수 있게 PDF에 작게 적는다."""
    heads = heads if isinstance(heads, dict) else {}
    out = []
    last = len(clusters) - 1
    for k, c in enumerate(clusters):
        group = [p for p in points if (p.get("topic") if p.get("topic") is not None else last) == k]
        if not group:
            continue
        head = str(heads.get(str(k + 1)) or heads.get(k + 1) or "").strip()[:80]
        probe = head.lower() if lang == "en" else head
        if not head or verify.trim(probe, pool, label, english=lang == "en")[1]:
            head = c["label"][:80] if lang != "en" else (head or c["label"][:80])
        srcs = sorted({s for p in group for s in p.get("sources") or []}, key=_src_key)
        out.append({"text": head, "sources": srcs, "keys": [], "head": True, "flag": None})
        out.extend(group)
    for p in out:
        p.pop("topic", None)
    return out


def evidence_texts(title: str, heading: str, points: list[dict], table: dict | None = None, textboxes: list[dict] | None = None) -> list[str]:
    """답의 근거로 둘 조각: 항목마다 하나(제목·소제목을 앞에 붙여 무엇에 대한 말인지 남긴다), 표는 한 조각, 글상자는 하나씩."""
    head = " · ".join(x for x in (title.strip(), (heading or "").strip()) if x)
    out = [f"{head}: {p['text'].strip()}" for p in points if (p.get("text") or "").strip()]
    if table and table.get("header") and table.get("rows"):
        out.append(f"{head}: " + " / ".join([" | ".join(map(str, table["header"]))] + [" | ".join(map(str, r)) for r in table["rows"]]))
    out += [f"{head}: {t['text'].strip()}" for t in (textboxes or []) if (t.get("text") or "").strip()]
    return out


_index_lock = threading.Lock()
_index_turn: dict[int, int] = {}          # 자료 번호 → 가장 최근에 올린 차례 (같은 번호로 연달아 올리면 늦게 끝난 예전 임베딩이 새 글을 덮지 않게)


def _index(sid: int, video_id: str, texts: list[str], embedder, db_path, turn: int | None = None) -> None:
    """올린 보충 자료를 근거로 둔다. 임베딩이 안 되면 자료는 올라가고 근거로만 안 쓰인다(기록만 남긴다). 그 사이 바꿔 쓰거나 내린 자료면 두지 않는다."""
    if not texts:
        return
    try:
        vecs = (embedder or gateway.embed)(texts)
        with _index_lock:
            if published(sid, db_path) is None or (turn is not None and _index_turn.get(sid) != turn):
                return
            corpus.save_supplement_chunks(sid, video_id, texts, vecs, db_path)
    except Exception:
        _log.exception("보충 자료를 근거로 두지 못했어요: %s", sid)


def _forget(con, sids, reactions: bool = True) -> None:
    """보충 자료 번호에 딸린 것(본 학생, 북마크, 근거 조각, 관련 질문)을 지운다. reactions=False면 근거 조각만 (학생 반응은 남긴다)."""
    for t in ("supplement_views", "supplement_saves", "supplement_chunks", "supplement_questions") if reactions else ("supplement_chunks",):
        con.executemany(f"DELETE FROM {t} WHERE sid=?", [(o,) for o in sids])


def same_topics(old_label: str, old_topics: list, label: str, topics: list) -> bool:
    """다시 올린 자료가 먼저 올린 자료와 같은 주제를 다루는가. 주제 이름이 같거나(순서 무관), 묶음을 다시 계산해 이름이 바뀌었어도
    주제를 고를 때의 질문(topic_hint의 ids·qs)이 주제마다 겹치면 같다. 주제를 더하거나 빼거나 바꿨으면 다르다."""
    a, b = [x for x in old_label.split(" · ") if x], [x for x in label.split(" · ") if x]
    if sorted(a) == sorted(b):
        return True
    if len(a) != len(b) or len(old_topics or []) != len(a) or len(topics or []) != len(b):
        return False
    left = [(n, h) for n, h in zip(a, old_topics) if isinstance(h, dict)]
    for name, h in zip(b, topics):
        if not isinstance(h, dict):
            return False
        ids, qs = set(h.get("ids") or []), set(h.get("qs") or [])
        hit = next((x for x in left if x[0] == name or ids & set(x[1].get("ids") or []) or qs & set(x[1].get("qs") or [])), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def save(video_id: str, label, title: str, points: list[dict], db_path=None, *, heading: str = "", figure_page: int | None = None,
         table: dict | None = None, chart: dict | None = None, layout: dict | None = None, textboxes: list[dict] | None = None, embedder=None,
         topics: list[dict] | None = None) -> int:
    """교수자가 고친 보충 자료를 올린다(강의 하나에 하나: 있던 것은 바꿔 쓴다). label은 다룬 주제(여럿이면 「 · 」로 잇는다). PDF와 쪽 이미지도 만든다. 번호.
    같은 주제로 글만 고쳐 다시 올리면 학생 반응(본 학생·북마크·관련 질문)과 올린 날을 그대로 두고, 주제가 바뀌면 처음부터 센다 (ADR-0063)."""
    label = label if isinstance(label, str) else " · ".join(label)
    points = _points(points)
    pdf = render(video_id, title, points, heading=heading, figure_page=figure_page, table=table, chart=chart, layout=layout, textboxes=textboxes)      # 그리기가 실패하면 옛 자료를 지우기 전에 멈춘다 (옛 자료와 연 수·북마크가 먼저 사라지던 것)
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, label, body, created FROM supplements WHERE video_id=? ORDER BY id", (video_id,)).fetchall()          # 강의 하나에 보충 자료 하나: 있던 것을 바꿔 쓴다
        old = [r[0] for r in rows]
        was = json.loads(rows[0][2]) if rows else None
        same = bool(rows) and same_topics(rows[0][1], was.get("topics") or [] if isinstance(was, dict) else [], label, topics or [])
        body = json.dumps({"heading": heading, "figure_page": figure_page, "points": points, "table": table, "chart": chart, "layout": layout or {}, "textboxes": textboxes or [],
                           "topics": topics or []}, ensure_ascii=False)          # topics: 다룬 주제의 질문 (labels_now가 다시 열 때 지금 이름을 찾는다)
        con.execute("DELETE FROM supplements WHERE video_id=?", (video_id,))
        _forget(con, old[:1], reactions=not same)                          # 같은 주제로 글만 고쳤으면 반응은 남기고 근거 조각만 새로, 주제가 바뀌었으면 연 수·관련 질문도 처음부터
        _forget(con, old[1:])
        keep = old[0] if old else None                                     # 번호는 그대로 둔다: 학생 브라우저의 북마크(번호 목록)가 다시 올린 자료를 계속 가리키게 (새 번호면 「내 학습 기록」에서 사라졌다)
        cur = con.execute("INSERT INTO supplements(id, video_id, label, title, body, created) VALUES (?,?,?,?,?,?)",
                          (keep, video_id, label, title, body, rows[0][3] if same else time.strftime("%Y-%m-%d")))      # 올린 날도 그대로: 올리기 전·뒤를 가르는 날이다
        sid = cur.lastrowid
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path(video_id, sid).write_bytes(pdf)
    slides.save_page_images(str(pdf_path(video_id, sid)), slide_id(video_id, sid))
    for o in old:
        if o != sid:
            _drop_files(video_id, o)
    texts = evidence_texts(title, heading, points, table, textboxes)
    with _index_lock:
        if len(_index_turn) > 500:
            _index_turn.clear()
        turn = _index_turn[sid] = _index_turn.get(sid, 0) + 1
    if embedder is None:                                                  # 게이트웨이가 느린 날 임베딩이 1분을 넘기도 한다(F94): 교수자의 올리기를 기다리게 하지 않고 뒤에서 근거로 둔다
        threading.Thread(target=_index, args=(sid, video_id, texts, None, db_path, turn), daemon=True).start()
    else:
        _index(sid, video_id, texts, embedder, db_path, turn)
    return sid


def _drop_files(video_id: str, sid: int) -> None:
    import shutil
    pdf_path(video_id, sid).unlink(missing_ok=True)
    shutil.rmtree(slides.IMAGE_DIR / slide_id(video_id, sid), ignore_errors=True)


def items(video_id: str, db_path=None, counts: bool = True) -> list[dict]:
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT id, label, title, body, created FROM supplements WHERE video_id=?" + corpus._real(con) + " ORDER BY id", (video_id,)).fetchall()
    out = []
    for r in rows:
        b = json.loads(r[3])
        b = b if isinstance(b, dict) else {"points": b}                  # 예전 판은 항목 목록만 저장했다
        out.append({"id": r[0], "label": r[1], "title": r[2], "heading": b.get("heading") or "", "figure_page": b.get("figure_page"),
                    "points": b.get("points") or [], "table": b.get("table"), "chart": b.get("chart"), "layout": b.get("layout") or {}, "textboxes": b.get("textboxes") or [], "topics": b.get("topics") or [], "created": r[4], "slide_id": slide_id(video_id, r[0]), "pages": slides.page_count(slide_id(video_id, r[0])),
                    **({"views": views(r[0], db_path), "saves": saves(r[0], db_path), "related": related_count(r[0], db_path)} if counts else {})})
    return out


def view(sid: int, install: str, db_path=None) -> int | None:
    """학생이 보충 자료를 열었다(크게 보기나 PDF). 같은 설치는 한 번만 센다. 설치 값은 해시만 저장한다(사람을 가리키지 않는 무작위 값). 연 학생 수, 없는 자료면 None."""
    import hashlib
    if published(sid, db_path) is None:
        return None
    viewer = hashlib.sha256(f"supplement-view:{install}".encode()).hexdigest()[:16]
    with corpus.connect(db_path) as con:
        con.execute("INSERT OR IGNORE INTO supplement_views(sid, viewer, day) VALUES (?,?,?)", (sid, viewer, time.strftime("%Y-%m-%d")))
    return views(sid, db_path)


def mark(sid: int, install: str, on: bool, db_path=None) -> int | None:
    """학생이 보충 자료를 북마크했다(on) 또는 뺐다. 본 학생 수와 같은 방식: 설치 값은 해시만, 한 설치에 하나. 북마크한 학생 수, 없는 자료면 None."""
    import hashlib
    if published(sid, db_path) is None:
        return None
    viewer = hashlib.sha256(f"supplement-save:{install}".encode()).hexdigest()[:16]
    with corpus.connect(db_path) as con:
        if on:
            con.execute("INSERT OR IGNORE INTO supplement_saves(sid, viewer, day) VALUES (?,?,?)", (sid, viewer, time.strftime("%Y-%m-%d")))
        else:
            con.execute("DELETE FROM supplement_saves WHERE sid=? AND viewer=?", (sid, viewer))
    return saves(sid, db_path)


def saves(sid: int, db_path=None) -> int:
    with corpus.connect(db_path) as con:
        return con.execute("SELECT COUNT(*) FROM supplement_saves WHERE sid=?" + corpus._real(con), (sid,)).fetchone()[0]


def related(sid: int, db_path=None, limit: int = 20) -> list[dict]:
    """이 보충 자료를 근거로 인용한 답의 질문 [{text, video_id, t, day}] (가린 글만, 최근 것부터). 교수자만 본다."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT q.text, q.video_id, q.t, q.day FROM supplement_questions r JOIN questions q ON q.id = r.question_id "
                           "WHERE r.sid=? AND q.text IS NOT NULL" + corpus._real(con, "q.synthetic") + " ORDER BY q.id DESC LIMIT ?", (sid, limit)).fetchall()
    return [{"text": r[0], "video_id": r[1], "t": r[2], "day": r[3]} for r in rows]


def related_count(sid: int, db_path=None) -> int:
    with corpus.connect(db_path) as con:
        return con.execute("SELECT COUNT(*) FROM supplement_questions r JOIN questions q ON q.id = r.question_id WHERE r.sid=? AND q.text IS NOT NULL" + corpus._real(con, "q.synthetic"), (sid,)).fetchone()[0]          # 목록(related)과 같은 질문만 센다


def views(sid: int, db_path=None) -> int:
    with corpus.connect(db_path) as con:
        return con.execute("SELECT COUNT(*) FROM supplement_views WHERE sid=?" + corpus._real(con), (sid,)).fetchone()[0]


def remove(sid: int, db_path=None) -> bool:
    s = published(sid, db_path)
    if s is None:
        return False
    with corpus.connect(db_path) as con:
        con.execute("DELETE FROM supplements WHERE id=?", (sid,))
        _forget(con, [sid])
    _drop_files(s["video_id"], sid)
    return True


def for_course(course: str, db_path=None) -> list[dict]:
    """강좌에 올린 보충 자료 [{id, video_id, week, title}] (학생의 「내 학습 기록」이 주차별로 보인다). 제목과 주차만 준다."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT s.id, s.video_id, v.week, s.title FROM supplements s JOIN videos v ON v.id = s.video_id "
                           "WHERE v.course=? AND v.week IS NOT NULL" + corpus._real(con, "s.synthetic") + " ORDER BY v.week, s.id", (course,)).fetchall()
    return [{"id": r[0], "video_id": r[1], "week": r[2], "title": r[3]} for r in rows]


def course_summary(course: str, db_path=None) -> list[dict]:
    """학기말 리포트용: 강좌에 올린 보충 자료 [{week, label, title, views, saves, related}] (교수자만 본다). 숫자는 코드가 센다."""
    with corpus.connect(db_path) as con:
        rows = con.execute("SELECT s.id, v.week, s.label, s.title FROM supplements s JOIN videos v ON v.id = s.video_id "
                           "WHERE v.course=?" + corpus._real(con, "s.synthetic") + " ORDER BY COALESCE(v.week, 999), s.id", (course,)).fetchall()
    return [{"week": r[1], "label": r[2], "title": r[3], "views": views(r[0], db_path), "saves": saves(r[0], db_path), "related": related_count(r[0], db_path)} for r in rows]


def result_for(video_id: str, db_path=None) -> dict:
    """이 강의에 올린 보충 자료의 성과 {id, title, views, saves, related, questions} (없으면 빈 dict). 교수자의 그 강의 리포트에 보인다 (보충 자료는 만든 강의에 속한다, 11/26).
    학생은 그 강의, 다음 강의의 복습, 강좌 홈, 내 학습 기록 어디서 열든 같은 자료를 연다. questions는 그 자료를 근거로 인용한 답의 질문(최근 것부터)."""
    got = items(video_id, db_path)
    if not got:
        return {}
    g = got[0]
    qs = related(g["id"], db_path)
    if db_path is None and qs:                                             # 교수자 화면의 다른 질문 목록처럼 정돈한 문장으로 보인다 (저장된 질문은 그대로, server/tidy.py). 시험은 모델을 부르지 않는다
        try:
            m = tidy.tidy_many([q["text"] for q in qs])
            qs = [{**q, "text": m.get(q["text"], q["text"])} for q in qs]
        except Exception:
            pass
    return {"id": g["id"], "title": g["title"], "views": g["views"], "saves": g["saves"], "related": g["related"], "questions": qs}



def previous_for(video_id: str, db_path=None) -> dict:
    """바로 앞 강의에 올린 보충 자료의 성과 (이 강의의 보충 자료 초안이 「지난 보충 자료를 보고도 나온 질문」을 재료로 쓴다). 없으면 빈 dict."""
    prev = corpus.previous_video(video_id, db_path)
    return result_for(prev["video_id"], db_path) if prev else {}


def published(sid: int, db_path=None) -> dict | None:
    with corpus.connect(db_path) as con:
        r = con.execute("SELECT id, video_id, title FROM supplements WHERE id=?", (sid,)).fetchone()
    return {"id": r[0], "video_id": r[1], "title": r[2]} if r else None
