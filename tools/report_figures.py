"""2차 평가 보고서·영상에 넣을 그림을 측정 결과(eval/out)에서 그린다 (ADR-0064). 숫자를 손으로 옮기지 않는다: 다시 재면 다시 그린다.
모양은 사업계획서(Canva, 디자이너 작업)를 따른다: 거의 흰 바탕, 작은 파란 장 이름, 굵은 제목의 파란 강조어, 흰 둥근 카드와 하나만 파란 카드,
번호 원이 붙은 STEP 카드, 아래 남색 띠의 한 줄 메시지, 눈송이 마스코트(학생 = 안경, 교수자 = 학사모). 발표 화면처럼 그림 하나에 메시지 하나.
그림(각 1600×900, 영상 화면 비율. 보고서에는 줄여 넣는다). 서비스의 중심은 순환이므로 loop가 맨 앞이다:
  loop      학생 질문 → AI 답 → 주제 묶음 → 보충 자료 → 학생 반응 → 다음 강의 복습, 한 바퀴의 실제 데이터 (report_loop)
  compare   「방금 거 모르겠어요」 같은 막연한 질문에 그 장면의 교수님 설명대로 답한 비율, 세 방식 (report_compare)
  example   같은 질문에 대한 세 방식의 실제 답과 그 장면의 교수님 원문 (고른 규칙을 그림에 적는다)
  apimap    강의 올리기 → 학생 질문 → 교수자 화면에서 SNOWCHAT API가 하는 일 (report_api_map)
  digest    질문 더미가 교수자가 읽을 주제 목록이 되기까지, 빠뜨린 주제 (report_digest)
  checks    확인한 것과 결과, 한계 (있는 결과만)
결과 파일이 없으면 그 그림은 건너뛴다. 결과 파일·날짜·표본·한계는 그림 오른쪽 아래 작은 글로 적는다(자세한 방법은 보고서 부록).
사용: python -X utf8 tools/report_figures.py [--out output/figures] [--loop 파일] [--compare 파일] [--digest 파일] [--apimap 파일]
  → <out>/figures.html (브라우저로 열어 확인), 파이썬 playwright가 있으면 그림마다 PNG(2배 해상도)도."""
import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_OUT = ROOT / "eval" / "out"
FONTS = ROOT / "extension" / "fonts"
IMG = ROOT / "extension" / "img"
METHODS = ("general", "attach", "snowmate")
NAME = {"general": "범용 AI", "attach": "범용 AI + 자료 첨부", "snowmate": "SNOW:MATE"}
SUB = {"general": "질문만 붙여넣기", "attach": "강의자료를 직접 올리고 질문", "snowmate": "멈춘 장면에서 바로 질문"}
STAMP = {"일치": ("✓ 일치", "ok"), "부분": ("△ 부분", "part"), "어긋남": ("✕ 어긋남", "bad"), "무관": ("✕ 무관", "bad")}
ORDER = ("일치", "부분", "어긋남", "무관")
STAGES = ("강의 올리기", "학생 질문", "교수자 화면")
STAGE_ROLE = {"강의 올리기": "교수님 말을 시간과 함께 글로 저장", "학생 질문": "멈춘 장면부터 근거를 찾아 답하고 검증",
              "교수자 화면": "질문을 주제로 묶어 리포트 · 보충 자료"}
API_ORDER = ("받아쓰기", "임베딩", "채팅", "개인정보 가리기")
API_ROLE = {("강의 올리기", "받아쓰기"): "교수님 말을 시간 붙은 글로", ("강의 올리기", "임베딩"): "장면을 찾을 수 있게 색인",
            ("강의 올리기", "채팅"): "전공 용어 받아쓰기 보정", ("학생 질문", "임베딩"): "질문과 가까운 장면 찾기",
            ("학생 질문", "채팅"): "갈래 판정 · 답 · 다른 회사 모델로 검증", ("학생 질문", "개인정보 가리기"): "이름·학번 모양 가리기",
            ("교수자 화면", "임베딩"): "비슷한 질문 묶기", ("교수자 화면", "채팅"): "주제 이름 · 리포트 · 보충 자료 초안과 검증"}
VAGUE_EXAMPLES = ("방금 설명하신 부분이 이해가 안 돼요. 다시 설명해 주세요.", "지금 나오는 내용 잘 모르겠어요. 쉽게 풀어 주세요.", "여기 무슨 말인지 모르겠어요.")   # eval/report_compare.py VAGUE
API_CLS = {"받아쓰기": "a1", "임베딩": "a2", "채팅": "a3", "개인정보 가리기": "a4"}


def latest(prefix: str, given: str | None):
    if given:
        return Path(given)
    files = sorted(EVAL_OUT.glob(f"{prefix}_*.json"))
    return files[-1] if files else None


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else None


def esc(s) -> str:
    return html.escape(str(s))


def cut(s: str, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n].rstrip() + "…"


def mmss(t) -> str:
    t = int(t or 0)
    return f"{t // 60}:{t % 60:02d}"


def head(label: str, title: str, lead: str = "") -> str:
    """장 이름(작은 파란 글), 제목(<em>은 파란 강조), 한 줄 설명. title·lead에는 이 파일이 쓴 글만 넣는다(측정 글은 esc)."""
    return f'<div class="label">{label}</div><h1>{title}</h1>' + (f'<p class="lead">{lead}</p>' if lead else "")


def banner(text: str, mascots: str = "") -> str:
    return f'<div class="banner">{mascots}<span>{text}</span></div>'


def source_line(path, data, extra: str = "") -> str:
    return f'<div class="src">측정 {esc(path.name)} · {esc(data.get("when", ""))}{(" · " + extra) if extra else ""}</div>'


def img(name: str, cls: str, style: str = "") -> str:
    f = IMG / f"{name}.png"
    return f'<img class="{cls}" src="{f.as_uri()}" style="{style}" alt="">' if f.exists() else ""


# ---------- 그림 ----------

LOOP_POS = [(250, 0), (870, 0), (1100, 190), (870, 380), (250, 380), (20, 190)]      # 카드 왼쪽 위(고리 영역 1440×530 안)
LOOP_ARROWS = ["M585 72 L855 72", "M1200 72 Q1275 72 1275 175", "M1275 345 Q1275 452 1205 452",
               "M855 452 L585 452", "M240 452 Q180 452 180 345", "M180 180 Q180 72 240 72"]


def fig_loop(path, d):
    q, s, rc = d["questions"], d.get("supplement") or {}, d.get("recap") or {}
    top = (d.get("topics") or [{}])[0]
    items = rc.get("items") or []
    linked = sum(1 for i in items if i.get("linked"))
    steps = [
        ("학생", "막힌 장면에서 바로 질문", f'<b class="n">{q["n"]}</b><span class="u">건</span>'),
        ("AI", "그 장면의 교수님 말로 즉시 답", '<span class="chips"><i>영상 시점</i><i>교수님 말</i><i>강의자료</i></span>'),
        ("AI", "질문을 주제로 묶어 리포트", f'<b class="n">{d["topics_total"]}</b><span class="u">개 주제</span>'
                                          + (f'<span class="hint">1위 {esc(cut(top.get("label"), 10))} {top.get("n")}건</span>' if top else "")),
        ("교수자 + AI", "고른 주제로 보충 자료", (f'<b class="n">{s.get("grounded", 0)}/{s.get("points", 0)}</b><span class="u">항목</span>'
                                             f'<span class="hint">모두 강의 시점·쪽 근거</span>' if s and s.get("grounded") == s.get("points")
                                             else f'<b class="n">{s.get("grounded", 0)}/{s.get("points", 0)}</b><span class="u">근거 달린 항목</span>') if s else '<span class="hint">올린 자료 없음</span>'),
        ("학생", "보충 자료를 열고 저장", f'<b class="n">{s.get("views", 0)}</b><span class="u">명 열람</span><span class="hint">북마크 {s.get("saves", 0)}</span>' if s else '<span class="hint">–</span>'),
        ("다음 강의", "「지난 강의 복습할까요?」", f'<b class="n">{len(items)}</b><span class="u">개 질문 주제</span>'
                                             + (f'<span class="hint">{linked}개에 보충 자료 연결</span>' if linked else "")),
    ]
    cards = "".join(
        f'<div class="lc{" me" if i == 3 else ""}" style="left:{x}px;top:{y}px"><div class="sl"><span class="no">{i + 1}</span>STEP {i + 1} · {who}</div>'
        f'<div class="st">{title}</div><div class="mv">{metric}</div></div>'
        for i, ((x, y), (who, title, metric)) in enumerate(zip(LOOP_POS, steps)))
    arrows = "".join(f'<path d="{p}"/>' for p in LOOP_ARROWS)
    synth = f"질문 {q['n']}건 중 {q['synthetic']}건은 시연용 가상 데이터" if q["synthetic"] else "실제 기록"
    return ("loop", f"""
{head("핵심 · 학습 피드백 순환", "질문이 답으로 끝나지 않고, <em>다음 강의</em>로 돌아옵니다", f"{esc(d['title'])} 한 강의의 저장된 데이터로 한 바퀴를 따라갔어요")}
<div class="ring"><svg class="arrows" viewBox="0 0 1440 530"><defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="#9db8ec"/></marker></defs>{arrows}</svg>
{cards}<div class="hub">{img("mascot", "hubm")}<div class="hubt">학습 피드백 순환</div></div></div>
{banner("단순히 답하는 AI가 아니라, 학생의 질문이 <em>교수자의 강의 개선</em>으로 이어지는 선순환")}
{source_line(path, d, synth + " · 고리가 도는 것을 보이며 학습 효과를 잰 것은 아님")}""")


def fig_compare(path, d):
    summ = d["summary"]
    kind = "vague" if "vague" in summ else "plain"
    s = summ[kind]
    cols = []
    for m in METHODS:
        v = s[m]
        pct = round(100 * v["match"] / (v["n"] or 1))
        cols.append(f'<div class="col{" me" if m == "snowmate" else ""}"><div class="stack">'
                    + (img("mascot-wink", "onbar") if m == "snowmate" else "")
                    + f'<div class="pct">{pct}<small>%</small></div><div class="fill" style="height:{max(pct, 2) * 3.1:.0f}px"></div></div>'
                    f'<div class="cn">{NAME[m]}</div><div class="cs">{SUB[m]}</div></div>')
    other = "plain" if kind == "vague" else None
    small = ""
    if other and other in summ:
        o = summ[other]
        small = ('<div class="also">강의 내용을 그대로 물을 때도 '
                 + " · ".join(f'{NAME[m]} <b{" class=me" if m == "snowmate" else ""}>{round(100 * o[m]["match"] / (o[m]["n"] or 1))}%</b>' for m in METHODS) + "</div>")
    qs = list(dict.fromkeys([c["q"] for c in d.get("cases", []) if c["kind"] == "vague"] + list(VAGUE_EXAMPLES)))[:3]
    t0 = next((c["t"] for c in d.get("cases", []) if c["kind"] == "vague"), 0)
    bubbles = "".join(f'<div class="bub">{esc(x)}</div>' for x in qs)
    if kind == "vague":
        title = "“방금 거 모르겠어요”에도, <em>그 장면</em>을 설명합니다"
        lead = "같은 질문을 세 방식에 물었을 때, 그 장면의 교수님 설명과 일치한 답의 비율"
        left = (f'<div class="card chat"><div class="ct">학생은 이렇게 물어요</div><div class="paused">⏸ 영상 {mmss(t0)}에서 멈춤</div>{bubbles}'
                f'<div class="why">{img("mascot-sad", "why-m")}<span>범용 AI는 <b>「방금」</b>이 언제인지 몰라요.<br>SNOW:MATE는 멈춘 시점의 교수님 말부터 찾아요.</span></div></div>')
    else:
        title = "같은 질문에도, <em>교수님 설명대로</em> 답합니다"
        lead = "같은 질문을 세 방식에 물었을 때, 그 장면의 교수님 설명과 일치한 답의 비율"
        left = ""
    return ("compare", f"""
{head("순환의 입구 · 기존 방식과 비교", title, lead)}
<div class="cmp">{left}<div class="card bars"><div class="cols">{"".join(cols)}</div>{small}</div></div>
{banner("질문이 범용 AI로 새면 교수자에게 닿지 않아요. <em>SnowBoard 안에서 물을 이유</em>가 있어야 순환이 돕니다")}
{source_line(path, d, f"재무회계 영상 2개, 질문 {d['n_items']}개(AI가 대본에서 만든 세트) · 답 모델 세 방식 모두 {esc(d['answer_model'])} · 다른 계열 채점 모델 2개가 방식을 모른 채 판정, 낮은 쪽 · 1회")}""")


def fig_example(path, d):
    """SNOW:MATE는 일치이고 첨부 방식은 일치가 아닌 첫 사례(세트 순서, 막연한 질문 먼저). 그런 사례가 없으면 첫 사례."""
    def grade(c, m):
        return max((v["grade"] for v in c["grades"][m].values()), key=ORDER.index)

    cases = [c for c in d["cases"] if c["kind"] == "vague"] or d["cases"]
    found = next((c for c in cases if grade(c, "snowmate") == "일치" and grade(c, "attach") != "일치"), None)
    pick = found or cases[0]
    rows = []
    for m in METHODS:
        label, cls = STAMP[grade(pick, m)]
        rows.append(f'<div class="ans{" me" if m == "snowmate" else ""}"><div class="who">{img("mascot-done", "av") if m == "snowmate" else '<span class="av gen">AI</span>'}'
                    f'<b>{NAME[m]}</b></div><div class="txt">{esc(cut(pick["answers"][m], 140))}</div><span class="stamp {cls}">{label}</span></div>')
    w0, w1 = pick.get("window") or (pick["t"], pick["t"])
    ref = pick.get("ref") or ""
    prof = (f'<div class="card prof">{img("mascot-prof", "profm")}<div class="pt">그 장면의 교수님 설명</div><div class="pw">{mmss(w0)} ~ {mmss(w1)}</div>'
            f'<div class="pq">“{esc(cut(ref, 170))}”</div></div>') if ref else ""
    rule = "고른 규칙: 세트 순서에서 SNOW:MATE는 「일치」, 첨부 방식은 「일치」가 아닌 첫 질문" if found else "고른 규칙: 세트의 첫 질문"
    return ("example", f"""
{head("실제 답 · 같은 질문, 세 방식", "교수님이 <em>그 장면에서 한 설명</em>으로 답했나요?")}
<div class="ex">{prof}<div class="exr"><div class="qrow"><span class="paused">⏸ {mmss(pick["t"])}에서 멈춤</span><div class="bub big">{esc(pick["q"])}</div></div>{"".join(rows)}</div></div>
{source_line(path, d, rule + " · 답은 앞부분만")}""")


def fig_apimap(path, d):
    summ, t = d["summary"], d["totals"]
    stages = [s for s in STAGES if s in summ]
    kpi = [(len(t["apis"]), "종", "SNOWCHAT API"), (len(t["models"]), "개", "모델"), (len(t["modules"]), "곳", "부르는 서버 모듈"), (t["calls"], "회", "강의 하나 동안 호출")]
    tiles = "".join(f'<div class="kpi{" me" if i == 0 else ""}"><b>{n}</b><span>{u}</span><div>{lab}</div></div>' for i, (n, u, lab) in enumerate(kpi))
    cards = []
    for i, s in enumerate(stages):
        apis = [a for a in API_ORDER if a in summ[s]] + sorted(set(summ[s]) - set(API_ORDER))
        lines = []
        for a in apis:
            ms = summ[s][a]
            calls = sum(v["calls"] for v in ms.values())
            lines.append(f'<div class="al"><span class="ac {API_CLS.get(a, "a3")}">{esc(a)}</span><span class="am"><b class="ar">{API_ROLE.get((s, a), "")}</b>{esc(" · ".join(ms))}</span><b>{calls}회</b></div>')
        cr = sum(v["credits"] for ms in summ[s].values() for v in ms.values())
        cards.append(f'<div class="stg"><div class="sl"><span class="no">{i + 1}</span>{esc(s)}</div><div class="sr">{STAGE_ROLE.get(s, "")}</div>{"".join(lines)}'
                     f'<div class="cr">{cr:.1f} 크레딧</div></div>')
    flow = '<div class="sarr">›</div>'.join(cards)
    return ("apimap", f"""
{head("AI · SNOWCHAT 활용", "챗봇 한 곳이 아니라, <em>서비스 전체</em>가 SNOWCHAT으로 움직입니다")}
{img("mascot-on-snowflake", "corner-m")}
<div class="kpis">{tiles}</div>
<div class="stages">{flow}</div>
{banner("SNOWCHAT은 부품을, 우리는 <em>그 부품을 잇는 방식</em>을 · 시간이 붙은 받아쓰기 · 멈춘 장면부터 찾기 · 다른 회사 모델로 교차 검증")}
{source_line(path, d, f"강의 올리기 {d['video_minutes']}분 · 학생 질문 {d['questions']}개 · 교수자 화면 강의 1개 · 합계 {t['credits']}크레딧")}""")


def fig_digest(path, d):
    a = d["a"]
    r0 = a["runs"][0]
    widths = [62, 88, 48, 75, 95, 55, 70, 84, 44, 66, 90, 58, 78, 50, 86, 64, 72, 46]
    pile = "".join(f'<i style="width:{w}%"></i>' for w in widths)
    groups = sorted(r0.get("labels") or [], key=lambda x: -x[1])[:6]
    tops = "".join(f'<div class="tp{" me" if i == 0 else ""}"><span>{esc(cut(lab, 14))}</span><b>{n}건</b></div>' for i, (lab, n) in enumerate(groups))
    b = d.get("b")
    read = (f'<div class="read">읽을 분량 <s>{b["question_chars"]:,}자</s> → <b>{b["report_chars"] + b["topic_chars"]:,}자</b></div>') if b else ""
    ok = a["missed_total"] == 0
    return ("digest", f"""
{head("교수자 리포트", "질문 더미가 아니라, 교수자가 읽을 <em>한 장</em>으로", "학생 질문을 AI가 묶고 이름 붙여, 많이 물은 주제부터 보여 줘요")}
<div class="dg"><div class="card pile"><div class="dh"><b>{r0["questions"]}</b>건의 학생 질문</div><div class="lines">{pile}</div></div>
<div class="dar"><span>AI가 묶고<br>이름 붙임</span>›</div>
<div class="card topics"><div class="dh"><b>{r0["groups"]}</b>개 주제</div>{tops}{read}</div>
<div class="badge{" ok" if ok else ""}">{img("mascot-prof-happy" if ok else "mascot-prof-sad", "bm")}<div class="bt">놓친 주제</div><div class="bn">{a["missed_total"]}<small>/{a["topic_checks"]}</small></div><div class="bs">질문 3건 이상인 주제 · {len(a["runs"])}회 반복</div></div></div>
{banner("교수자에게 필요한 건 짐작이 아니라, <em>학생들이 실제로 물은 질문</em>입니다")}
{source_line(path, d, "정답 주제를 아는 가상 질문(사람이 지은 말투라 실제보다 정돈됨) · " + esc(d["rule"]))}""")


def fig_checks(items):
    cards = "".join(f'<div class="ck"><div class="kq">{esc(n)}</div><div class="kr">{res}</div><div class="kh">{esc(how)}</div><div class="kl">한계 · {esc(lim)}</div></div>'
                    for n, how, res, lim in items)
    return ("checks", f"""
{head("검증", "무엇을 <em>어떻게</em> 확인했나")}
<div class="cks">{cards}</div>
{banner("숫자는 모두 측정 스크립트가 낸 결과 · 표본과 한계를 함께 적습니다", img("mascot-done", "bm1") + img("mascot-prof-happy", "bm2"))}""")


def check_rows(loop, cmp_, dig, api):
    out = []
    if loop and loop.get("supplement"):
        s = loop["supplement"]
        out.append(("순환이 한 바퀴 도나", f"한 강의의 저장된 데이터를 단계별로 따라감",
                    f"근거 달린 보충 항목 <b>{s['grounded']}/{s['points']}</b><br>다음 강의 복습 주제 <b>{len(loop['recap']['items'])}</b>개",
                    "시연 강좌라 질문·반응 대부분이 가상"))
    if cmp_:
        s = cmp_["summary"]
        for kind, name in (("vague", "막연한 질문에도 그 장면을 설명하나"), ("plain", "강의 내용 질문에 교수님 설명대로 답하나")):
            if kind in s:
                v = {m: s[kind][m] for m in METHODS}
                out.append((name, f"질문 {v['snowmate']['n']}개 × 세 방식, 다른 계열 모델 둘이 방식을 모른 채 채점",
                            " · ".join(f"{NAME[m].replace('범용 AI + 자료 첨부', '첨부')} <b>{v[m]['match']}/{v[m]['n']}</b>" for m in METHODS),
                            "AI가 만든 질문, 한 과목, 채점도 모델, 1회"))
    if dig:
        a = dig["a"]
        out.append(("리포트가 몰린 주제를 빠뜨리지 않나", f"정답 주제를 아는 가상 질문 {a['runs'][0]['questions']}개 × {len(a['runs'])}회",
                    f"빠뜨린 주제 <b>{a['missed_total']}/{a['topic_checks']}</b>", "가상 질문은 실제보다 정돈됨"))
    if api:
        t = api["totals"]
        out.append(("SNOWCHAT API를 어디에 쓰나", f"올리기·학생 질문 {api['questions']}개·교수자 화면을 DB 사본에서 실행",
                    f"API <b>{len(t['apis'])}</b>종 · 모델 <b>{len(t['models'])}</b>개 · 호출 <b>{t['calls']}</b>회", "올리기는 강의 앞부분만"))
    return out[:4]


# ---------- 페이지 ----------

CSS = """
@font-face{font-family:P;src:url('{fonts}/Pretendard-Regular.woff2');font-weight:400}
@font-face{font-family:P;src:url('{fonts}/Pretendard-SemiBold.woff2');font-weight:600}
@font-face{font-family:P;src:url('{fonts}/Pretendard-Bold.woff2');font-weight:700}
:root{--ink:#1a1e29;--sub:#4b5363;--mute:#8a93a3;--line:#e4eaf4;--soft:#eef3fc;--blue:#2563e0;--blue2:#5b8def;--pale:#dce7fb;--navy:#2a2f3b;--red:#e0574b;--amber:#f0a33a;--green:#1f9d6a}
*{box-sizing:border-box}
body{margin:0;background:#cfd5df;font-family:P,sans-serif;color:var(--ink)}
.fig{width:1600px;height:900px;padding:58px 80px 0;margin:24px auto;position:relative;overflow:hidden;
  background:radial-gradient(900px 520px at 100% 0%,#e6eefc 0%,transparent 70%),radial-gradient(700px 400px at 0% 100%,#eef3fd 0%,transparent 70%),#f8fafe}
.label{font-size:19px;font-weight:700;color:var(--blue);margin-bottom:12px}
h1{font-size:46px;margin:0 0 12px;letter-spacing:-1.4px;line-height:1.22;font-weight:700}h1 em{font-style:normal;color:var(--blue)}
.lead{font-size:21px;color:var(--mute);margin:0;letter-spacing:-.3px}
.banner{position:absolute;left:80px;right:80px;bottom:44px;height:64px;background:var(--navy);color:#fff;border-radius:18px;display:flex;align-items:center;justify-content:center;font-size:22px;font-weight:600;letter-spacing:-.4px}
.banner em{font-style:normal;color:#8fb4ff}
.src{position:absolute;right:80px;bottom:14px;font-size:12px;color:#a3abb9;text-align:right;max-width:1440px}
.card{background:#fff;border-radius:24px;box-shadow:0 8px 30px rgba(37,80,160,.08);border:1px solid #edf1f8}
.no{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:50%;background:var(--blue);color:#fff;font-size:14px;font-weight:700;margin-right:9px}
.sl{font-size:16px;font-weight:700;color:var(--blue);display:flex;align-items:center}
.paused{display:inline-block;background:var(--navy);color:#fff;font-size:15px;font-weight:600;padding:6px 14px;border-radius:20px}
.bub{background:var(--blue);color:#fff;font-size:19px;padding:13px 20px;border-radius:20px 20px 6px 20px;margin:12px 0 0 auto;width:fit-content;max-width:100%;line-height:1.45}

/* loop */
.ring{position:absolute;left:80px;top:226px;width:1440px;height:530px}
.arrows{position:absolute;inset:0;width:100%;height:100%;fill:none;stroke:#9db8ec;stroke-width:2.5;stroke-dasharray:7 7}
.arrows path{marker-end:url(#ah)}
.lc{position:absolute;width:320px;height:148px;background:#fff;border-radius:20px;box-shadow:0 8px 28px rgba(37,80,160,.09);border:1px solid #e9eef7;padding:18px 22px}
.lc .st{font-size:21px;font-weight:700;margin:8px 0 10px;letter-spacing:-.5px}
.mv{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap}
.mv .n{font-size:38px;font-weight:700;line-height:1;color:var(--blue);letter-spacing:-1px}.mv .u{font-size:16px;color:var(--sub);font-weight:600}
.mv .hint{font-size:14px;color:var(--mute);margin-left:6px}
.chips i{font-style:normal;font-size:14px;background:var(--soft);color:var(--blue);padding:5px 11px;border-radius:14px;margin-right:6px;font-weight:600}
.lc.me{background:var(--blue);border-color:var(--blue);box-shadow:0 12px 34px rgba(37,99,224,.32)}
.lc.me .sl,.lc.me .st,.lc.me .n,.lc.me .u{color:#fff}.lc.me .hint{color:#cfe0ff}.lc.me .no{background:#fff;color:var(--blue)}
.hub{position:absolute;left:600px;top:120px;width:240px;text-align:center}
.hubm{width:200px}.hubt{font-size:20px;font-weight:700;color:var(--blue);margin-top:4px}

/* compare */
.cmp{position:absolute;left:80px;right:80px;top:236px;bottom:132px;display:flex;gap:28px}
.chat{width:470px;padding:28px 30px;display:flex;flex-direction:column}.chat .bub{margin-top:16px}
.ct{font-size:22px;font-weight:700;margin-bottom:16px}
.chat .paused{align-self:flex-start;margin-bottom:6px}
.why{margin-top:auto;margin-bottom:0;display:flex;gap:14px;align-items:center;background:var(--soft);border-radius:16px;padding:14px 16px;font-size:16px;color:var(--sub);line-height:1.5}
.why b{color:var(--ink)}.why-m{width:68px;flex:none}
.bars{flex:1;padding:22px 40px 22px;display:flex;flex-direction:column}
.cols{flex:1;display:flex;justify-content:space-around;align-items:flex-end}
.col{width:230px;text-align:center;display:flex;flex-direction:column;align-items:center}
.stack{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:400px}
.pct{font-size:46px;font-weight:700;color:#9aa6ba;letter-spacing:-1px;margin-bottom:8px}.pct small{font-size:24px}
.fill{width:120px;background:#d4def0;border-radius:16px 16px 6px 6px}
.col.me .fill{background:linear-gradient(180deg,#4b86f0,#2158d4);box-shadow:0 10px 26px rgba(37,99,224,.3)}
.col.me .pct{color:var(--blue);font-size:64px}
.onbar{width:96px;margin-bottom:-6px}
.cn{font-size:21px;font-weight:700;margin-top:14px}.col.me .cn{color:var(--blue)}
.cs{font-size:15px;color:var(--mute);margin-top:4px}
.also{border-top:1px solid var(--line);padding-top:14px;margin-top:14px;font-size:16px;color:var(--mute);text-align:center}
.also b{color:var(--sub)}.also b.me{color:var(--blue)}

/* example */
.ex{position:absolute;left:80px;right:80px;top:196px;bottom:52px;display:flex;gap:28px}
.prof{width:400px;padding:30px 30px;position:relative;align-self:flex-start;margin-top:92px}
.profm{position:absolute;width:120px;right:18px;top:-74px}
.pt{font-size:22px;font-weight:700}.pw{display:inline-block;margin:10px 0 16px;background:var(--soft);color:var(--blue);font-weight:700;padding:5px 12px;border-radius:12px;font-size:15px}
.pq{font-size:19px;line-height:1.7;color:var(--sub)}
.exr{flex:1;display:flex;flex-direction:column;gap:14px}
.qrow{display:flex;align-items:center;justify-content:flex-end;gap:14px}.qrow .bub{margin:0;font-size:21px}
.ans{position:relative;background:#fff;border-radius:20px;border:1px solid #e9eef7;box-shadow:0 6px 22px rgba(37,80,160,.07);padding:18px 140px 18px 22px;display:flex;gap:18px;align-items:center;flex:1}
.ans.me{border:2px solid var(--blue);box-shadow:0 10px 30px rgba(37,99,224,.18)}
.who{width:150px;flex:none;display:flex;flex-direction:column;align-items:center;gap:6px;font-size:16px;text-align:center}.ans.me .who b{color:var(--blue)}
.av{width:54px;height:54px}.av.gen{display:flex;align-items:center;justify-content:center;border-radius:50%;background:#e3e8f0;color:#7a8494;font-weight:700;font-size:17px}
.txt{font-size:19px;line-height:1.6;color:var(--sub)}
.stamp{position:absolute;right:22px;top:50%;transform:translateY(-50%) rotate(-6deg);font-size:19px;font-weight:700;padding:7px 14px;border-radius:12px;border:2.5px solid}
.stamp.ok{color:var(--blue);border-color:var(--blue);background:#eef4ff}.stamp.part{color:var(--amber);border-color:var(--amber)}.stamp.bad{color:var(--red);border-color:var(--red)}

/* apimap */
.corner-m{position:absolute;right:90px;top:34px;width:150px}
.kpis{position:absolute;left:80px;right:80px;top:200px;display:grid;grid-template-columns:repeat(4,1fr);gap:20px}
.kpi{background:#fff;border-radius:20px;border:1px solid #e9eef7;box-shadow:0 6px 22px rgba(37,80,160,.07);padding:16px 26px}
.kpi b{font-size:44px;font-weight:700;color:var(--ink);letter-spacing:-1px}.kpi span{font-size:20px;font-weight:600;color:var(--sub);margin-left:4px}.kpi div{font-size:16px;color:var(--mute)}
.kpi.me{background:var(--blue);border-color:var(--blue)}.kpi.me b,.kpi.me span{color:#fff}.kpi.me div{color:#d6e3ff}
.stages{position:absolute;left:80px;right:80px;top:350px;bottom:128px;display:flex;align-items:stretch;gap:8px}
.stg{flex:1;background:#fff;border-radius:22px;border:1px solid #e9eef7;box-shadow:0 8px 28px rgba(37,80,160,.08);padding:20px 24px;display:flex;flex-direction:column}
.stg .sl{font-size:21px;color:var(--ink)}.sr{font-size:15px;color:var(--mute);margin:6px 0 12px}
.al{display:flex;align-items:center;gap:12px;padding:16px 0;border-top:1px solid var(--line)}
.ac{font-size:14px;font-weight:700;padding:5px 11px;border-radius:12px;white-space:nowrap}
.a1{background:#2563e0;color:#fff}.a2{background:#dce7fb;color:#2158d4}.a3{background:#2a2f3b;color:#fff}.a4{background:#fdeceb;color:var(--red)}
.am{font-size:13px;color:var(--mute);flex:1;line-height:1.45}.am .ar{display:block;font-size:17px;color:var(--ink);font-weight:600}.al b{font-size:16px;color:var(--ink);white-space:nowrap}
.cr{margin-top:auto;font-size:14px;color:var(--mute);text-align:right}
.sarr{align-self:center;font-size:44px;color:#9db8ec;font-weight:300}

/* digest */
.dg{position:absolute;left:80px;right:80px;top:236px;bottom:132px;display:flex;gap:18px;align-items:stretch}
.dh{font-size:20px;font-weight:600;color:var(--sub);margin-bottom:14px}.dh b{font-size:40px;color:var(--ink);margin-right:4px;letter-spacing:-1px}
.pile{width:360px;padding:24px 28px;overflow:hidden}
.lines i{display:block;height:13px;border-radius:7px;background:#e3e8f0;margin:0 0 10px}
.dar{align-self:center;display:flex;flex-direction:column;align-items:center;font-size:56px;color:#9db8ec;font-weight:300;line-height:1}
.dar span{font-size:14px;color:var(--mute);text-align:center;line-height:1.4;margin-bottom:6px;font-weight:600}
.topics{flex:1;padding:24px 28px}.topics .dh b{color:var(--blue)}
.tp{display:flex;justify-content:space-between;align-items:center;background:var(--soft);border-radius:14px;padding:10px 16px;margin-bottom:9px;font-size:17px;font-weight:600}
.tp b{color:var(--blue)}.tp.me{background:var(--blue);color:#fff}.tp.me b{color:#fff}
.read{font-size:15px;color:var(--mute);margin-top:8px}.read b{color:var(--blue)}
.badge{width:300px;align-self:center;background:#fff;border-radius:24px;border:2px solid var(--blue);text-align:center;padding:90px 20px 24px;position:relative;margin-top:48px;box-shadow:0 12px 34px rgba(37,99,224,.18)}
.badge .bm{position:absolute;width:150px;left:50%;top:-70px;transform:translateX(-50%)}
.bt{font-size:21px;font-weight:700}.bn{font-size:84px;font-weight:700;color:var(--blue);line-height:1.1;letter-spacing:-2px}.bn small{font-size:30px;color:var(--mute)}
.bs{font-size:14px;color:var(--mute)}

/* checks */
.cks{position:absolute;left:80px;right:80px;top:196px;bottom:150px;display:grid;grid-template-columns:1fr 1fr;gap:20px}
.ck{background:#fff;border-radius:22px;border:1px solid #e9eef7;box-shadow:0 8px 28px rgba(37,80,160,.08);padding:22px 28px;display:flex;flex-direction:column}
.kq{font-size:20px;font-weight:700}.kr{font-size:22px;color:var(--sub);margin:10px 0;line-height:1.5}.kr b{font-size:34px;color:var(--blue);letter-spacing:-.5px}
.kh{font-size:15px;color:var(--mute)}.kl{font-size:14px;color:#b0b7c4;margin-top:auto;padding-top:6px}
.bm1,.bm2{position:absolute;width:84px;top:-60px}.bm1{right:120px}.bm2{right:40px}
"""


def page(figs) -> str:
    body = "".join(f'<section class="fig" id="{fid}">{inner}</section>' for fid, inner in figs)
    css = CSS.replace("{fonts}", FONTS.as_uri())
    return f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>보고서 그림</title><style>{css}</style></head><body>{body}</body></html>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / "figures"))
    ap.add_argument("--loop")
    ap.add_argument("--compare")
    ap.add_argument("--digest")
    ap.add_argument("--apimap")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pl, pc, pd, pa = (latest("report_loop", a.loop), latest("report_compare", a.compare),
                      latest("report_digest", a.digest), latest("report_api_map", a.apimap))
    loop, cmp_, dig, api = load(pl), load(pc), load(pd), load(pa)
    figs = []
    if loop:
        figs.append(fig_loop(pl, loop))
    if cmp_:
        figs += [fig_compare(pc, cmp_), fig_example(pc, cmp_)]
    if api:
        figs.append(fig_apimap(pa, api))
    if dig:
        figs.append(fig_digest(pd, dig))
    rows = check_rows(loop, cmp_, dig, api)
    if rows:
        figs.append(fig_checks(rows))
    if not figs:
        raise SystemExit(f"그릴 결과가 없어요: {EVAL_OUT}에 report_* 결과를 먼저 만드세요")
    html_path = out / "figures.html"
    html_path.write_text(page(figs), encoding="utf-8")
    print(f"그림 {len(figs)}개 → {html_path}")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("파이썬 playwright가 없어 PNG는 만들지 않았어요 (HTML을 브라우저로 열어 확인)")
        return
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1700, "height": 1000}, device_scale_factor=2)
        pg.goto(html_path.as_uri())
        pg.wait_for_timeout(300)
        for fid, _ in figs:
            pg.locator(f"#{fid}").screenshot(path=str(out / f"{fid}.png"))
            print(f"  {fid}.png")
        b.close()


if __name__ == "__main__":
    main()
