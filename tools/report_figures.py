"""2차 평가 보고서·영상에 넣을 그림을 측정 결과(eval/out)에서 그린다 (ADR-0064). 숫자를 손으로 옮기지 않는다: 다시 재면 다시 그린다.
모양은 사업계획서(Canva, 디자이너 작업)를 따른다: 옅은 파란 바탕, 흰 둥근 카드, 파란 강조어, 작은 장 번호, 아래 남색 띠의 한 줄 메시지, 눈송이 마스코트.
그림(각 1600×900, 영상 화면 비율. 보고서에는 줄여 넣는다). 서비스의 중심은 순환이므로 loop가 맨 앞이다:
  loop      학생 질문 → 교수자 리포트 → 보충 자료 → 학생 반응 → 다음 강의 복습, 한 바퀴의 실제 데이터 (report_loop)
  compare   같은 질문, 세 방식: 교수님 설명과 일치한 답의 수 (report_compare). 순환의 입구: 질문이 범용 AI로 새지 않게
  example   세 방식의 실제 답 한 쌍과 그 장면의 교수님 원문 (고른 규칙을 그림에 적는다)
  apimap    순환 전체의 SNOWCHAT API 호출 (report_api_map)
  digest    질문이 교수자가 읽을 한 장이 되기까지 (report_digest)
  checks    무엇을 어떤 조건으로 재서 무엇이 나왔고 한계는 무엇인가 (있는 결과만)
결과 파일이 없으면 그 그림은 건너뛴다. 그림마다 결과 파일·날짜·표본·한계를 아래에 적는다.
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
METHOD = {"general": "범용 AI<br><small>질문만</small>", "attach": "범용 AI + 강의자료 첨부<br><small>학생이 자료를 올림</small>",
          "snowmate": "SNOW:MATE<br><small>멈춘 장면에서 질문</small>"}
METHOD_PLAIN = {"general": "범용 AI (질문만)", "attach": "범용 AI + 강의자료 첨부", "snowmate": "SNOW:MATE"}
GRADE_COLOR = {"일치": "var(--blue)", "부분": "var(--blue-soft)", "어긋남": "var(--red)", "무관": "var(--grey)"}
STAGES = ("강의 올리기", "학생 질문", "교수자 화면")
API_ORDER = ("받아쓰기", "임베딩", "채팅", "개인정보 가리기")
API_ROLE = {"받아쓰기": "교수님 말을 시간과 함께 글로", "임베딩": "근거 찾기 · 질문 묶기", "채팅": "답 · 갈래 판정 · 리포트 · 검증",
            "개인정보 가리기": "식별자 모양이 있을 때만"}


def latest(prefix: str, given: str | None):
    if given:
        return Path(given)
    files = sorted(EVAL_OUT.glob(f"{prefix}_*.json"))
    return files[-1] if files else None


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else None


def esc(s) -> str:
    return html.escape(str(s))


def head(label: str, title: str, lead: str = "") -> str:
    """장 번호(작은 파란 글), 제목(<em>은 파란 강조), 한 줄 설명. title·lead는 이 파일이 쓴 글만 넣는다(측정 글은 esc)."""
    return f'<div class="label">{label}</div><h1>{title}</h1>' + (f'<p class="lead">{lead}</p>' if lead else "")


def banner(text: str) -> str:
    return f'<div class="banner">{text}</div>'


def source_line(path, data, extra: str = "") -> str:
    return f'<div class="src">측정: {esc(path.name)} · {esc(data.get("when", ""))}{(" · " + extra) if extra else ""}</div>'


def mascot(name: str, cls: str) -> str:
    f = IMG / f"{name}.png"
    return f'<img class="{cls}" src="{f.as_uri()}" alt="">' if f.exists() else ""


# ---------- 그림 ----------

def fig_loop(path, d):
    q, s, rc = d["questions"], d.get("supplement") or {}, d.get("recap") or {}
    topics = "".join(f'<li>{esc(t["label"])}<b>{t["n"]}</b></li>' for t in d["topics"][:3])
    recap_items = "".join(f'<li>{esc(i["label"])}<b>{i["n"]}</b>{"<span class=chip>보충 " + str(i["linked"]) + "</span>" if i["linked"] else ""}</li>' for i in rc.get("items", [])[:3])
    ex = s.get("example") or {}
    steps = [
        ("STEP 1 · 학생", "막힌 장면에서 질문", f'<div class="big">{q["n"]}<small>건</small></div><div class="note">{esc(d["title"])}</div>'),
        ("STEP 2 · AI → 교수자", "질문이 주제로 묶여 리포트로", f'<ul class="tl">{topics}</ul><div class="note">주제 {d["topics_total"]}개 중 많이 물은 순</div>'),
        ("STEP 3 · 교수자 + AI", "교수자가 고른 주제로 보충 자료", f'<div class="big">{s.get("grounded", 0)}<small>/{s.get("points", 0)} 항목</small></div><div class="note">교수님 강의 근거(시점·쪽)가 달린 항목<br>항목이 답한 학생 질문 {s.get("answered_questions", 0)}개</div>' if s else '<div class="note">올린 보충 자료 없음</div>'),
        ("STEP 4 · 학생", "보충 자료를 열고 저장", f'<div class="big">{s.get("views", 0)}<small>명 열람</small></div><div class="note">북마크 {s.get("saves", 0)} · 이 자료를 인용한 답 {s.get("related", 0)}</div>' if s else '<div class="note">–</div>'),
        ("STEP 5 · 다음 강의", "「지난 강의 복습할까요?」", f'<ul class="tl">{recap_items}</ul><div class="note">{esc(d.get("next_title") or "")}를 열면 · 많이 나온 질문 아래 보충 항목</div>'),
    ]
    cards = "".join(f'<div class="step{" me" if i == 2 else ""}"><div class="sl">{a}</div><div class="st">{b}</div>{c}</div>' + ('<div class="arr">→</div>' if i < 4 else "")
                    for i, (a, b, c) in enumerate(steps))
    synth = f"질문 {q['n']}건 중 {q['synthetic']}건은 시연용 가상 데이터" if q["synthetic"] else "실제 기록"
    quote = (f'<div class="exq"><span class="pill">보충 항목 예</span>{esc(ex.get("text", ""))}'
             f'<span class="src-pill">{esc(" · ".join(ex.get("sources") or []))}</span>'
             f'<span class="qq">답한 질문 「{esc(ex.get("q") or "")}」</span></div>') if ex else ""
    return ("loop", f"""
{head("핵심 · 학습 피드백 순환", "질문이 답으로 끝나지 않고, <em>다음 강의</em>로 돌아옵니다", "강의 하나에서 실제로 저장된 데이터로 한 바퀴를 따라가 봤어요")}
<div class="main"><div class="loop">{cards}</div>{quote}</div>
{banner("단순한 답변 AI가 아니라, 학생의 질문이 <em>교수자의 강의 개선</em>으로 이어지는 순환")}
{source_line(path, d, synth + " · 고리가 도는 것을 보이며, 교실에서의 학습 효과를 잰 것은 아니다")}""")


def fig_compare(path, d):
    blocks = []
    for kind, title, sub in (("plain", "강의 내용 질문", "세트의 질문을 그대로"), ("vague", "막연한 질문", "「방금 설명이 이해가 안 돼요」 꼴, 같은 시점")):
        s = d["summary"].get(kind)
        if not s:
            continue
        rows = []
        for m in ("general", "attach", "snowmate"):
            v = s[m]
            n = v["n"] or 1
            segs = "".join(f'<span class="seg" style="width:{100 * v["grades"].get(g, 0) / n:.1f}%;background:{GRADE_COLOR[g]}"></span>'
                           for g in ("일치", "부분", "어긋남", "무관"))
            rows.append(f'<div class="row{" me" if m == "snowmate" else ""}"><div class="lab">{METHOD[m]}</div>'
                        f'<div class="bar">{segs}</div><div class="num"><b>{v["match"]}</b>/{v["n"]}</div></div>')
        blocks.append(f'<div class="card pad"><h3>{title}<small>{sub}</small></h3>{"".join(rows)}</div>')
    legend = "".join(f'<span><i style="background:{c}"></i>{g}</span>' for g, c in GRADE_COLOR.items())
    return ("compare", f"""
{head("순환의 입구 · 기존 방식과 비교", "질문이 밖으로 새지 않게, <em>그 장면</em>을 아는 답", "같은 질문을 세 방식에 물었을 때 그 장면의 교수님 설명과 <b>일치</b>한 답의 수")}
<div class="main"><div class="two">{"".join(blocks)}</div><div class="legend">{legend}</div></div>
{banner("학생이 범용 AI로 가면 질문은 교수자에게 닿지 않아요. <em>SnowBoard 안에서 물을 이유</em>가 있어야 순환이 돕니다")}
{source_line(path, d, f"재무회계 강의 영상 2개의 질문 {d['n_items']}개(AI가 대본에서 만든 세트) · 답 모델은 세 방식 모두 {esc(d['answer_model'])} · 채점 {esc(' + '.join(d['judges']))}(방식을 모르고, 둘이 다르면 낮은 쪽) · 1회")}""")


def fig_example(path, d):
    """SNOW:MATE는 일치이고 첨부 방식은 일치가 아닌 첫 사례(세트 순서, 막연한 질문 먼저). 그런 사례가 없으면 첫 사례."""
    order = ("일치", "부분", "어긋남", "무관")

    def grade(c, m):
        return max((v["grade"] for v in c["grades"][m].values()), key=order.index)

    cases = [c for c in d["cases"] if c["kind"] == "vague"] or d["cases"]
    found = next((c for c in cases if grade(c, "snowmate") == "일치" and grade(c, "attach") != "일치"), None)
    pick = found or cases[0]
    cards = []
    for m in ("general", "attach", "snowmate"):
        a = pick["answers"][m]
        a = a if len(a) < 330 else a[:330] + "…"
        g = grade(pick, m)
        cards.append(f'<div class="card ans{" me" if m == "snowmate" else ""}"><div class="ah">{METHOD_PLAIN[m]}<span class="tag" style="background:{GRADE_COLOR[g]}">{g}</span></div>'
                     f'<div class="ab">{esc(a)}</div></div>')
    mm, ss = divmod(int(pick["t"]), 60)
    ref = pick.get("ref") or ""
    ref = ref if len(ref) < 200 else ref[:200] + "…"
    w0, w1 = pick.get("window") or (pick["t"], pick["t"])
    quote = (f'<div class="quote"><span class="pill">그 장면의 교수님 설명 · {int(w0) // 60}:{int(w0) % 60:02d}~{int(w1) // 60}:{int(w1) % 60:02d}</span>{esc(ref)}</div>') if ref else ""
    rule = "고른 규칙: 세트 순서에서 SNOW:MATE는 「일치」, 첨부 방식은 「일치」가 아닌 첫 질문" if found else "고른 규칙: 첫 질문"
    return ("example", f"""
{head(f"실제 답 · 영상 {mm}:{ss:02d}에서 멈추고", f"“{esc(pick['q'])}”")}
<div class="main">{quote}<div class="three">{"".join(cards)}</div></div>
{source_line(path, d, rule)}""")


def fig_apimap(path, d):
    summ = d["summary"]
    stages = [s for s in STAGES if s in summ]
    apis = [a for a in API_ORDER if any(a in summ[s] for s in stages)] + sorted({a for s in stages for a in summ[s]} - set(API_ORDER))
    hd = "".join(f'<div class="cell stage">{s}</div>' for s in stages)
    body = []
    for api in apis:
        cells = []
        for s in stages:
            models = summ[s].get(api) or {}
            if not models:
                cells.append('<div class="cell empty">–</div>')
                continue
            lines = "".join(f'<div class="m"><b>{esc(m)}</b><span>{v["calls"]}회 · {v["credits"]:.1f}크레딧</span></div>' for m, v in models.items())
            cells.append(f'<div class="cell">{lines}</div>')
        body.append(f'<div class="cell api"><b>{api}</b><small>{API_ROLE.get(api, "")}</small></div>{"".join(cells)}')
    t = d["totals"]
    return ("apimap", f"""
{head("AI · SNOWCHAT 활용", "챗봇 한 곳이 아니라, <em>순환 전체</em>가 SNOWCHAT API로", f"강의 하나가 준비되고 쓰이는 동안 · <b>API {len(t['apis'])}종, 모델 {len(t['models'])}개, 서버 모듈 {len(t['modules'])}곳, 호출 {t['calls']}회</b>")}
<div class="main"><div class="grid" style="grid-template-columns: 280px repeat({len(stages)}, 1fr)"><div class="cell corner"></div>{hd}{"".join(body)}</div></div>
{banner("SNOWCHAT은 부품을, 우리는 <em>그 부품을 잇는 방식</em>을 만들었습니다: 시간이 붙은 받아쓰기 · 멈춘 장면부터 찾기 · 다른 회사 모델로 교차 검증")}
{source_line(path, d, f"강의 올리기 {d['video_minutes']}분 · 학생 질문 {d['questions']}개 · 교수자 화면 강의 1개 · 합계 {t['credits']}크레딧")}""")


def fig_digest(path, d):
    a = d["a"]
    parts = [f'<div class="step"><div class="big">{a["runs"][0]["questions"]}<small>건</small></div><div class="note">가상 학생 질문</div></div>',
             '<div class="arr">→</div>',
             f'<div class="step"><div class="big">{a["runs"][0]["groups"]}<small>개</small></div><div class="note">교수자가 보는 주제</div></div>',
             '<div class="gap"></div>',
             f'<div class="step me"><div class="big">{a["missed_total"]}<small>/{a["topic_checks"]}</small></div><div class="note">빠뜨린 주제<br>질문 3건 이상인 주제, {len(a["runs"])}회</div></div>']
    b = d.get("b")
    if b:
        parts += ['<div class="brk"></div>',
                  f'<div class="step"><div class="big">{b["question_chars"]:,}<small>자</small></div><div class="note">강의 하나의 질문 {b["questions"]}건</div></div>',
                  '<div class="arr">→</div>',
                  f'<div class="step me"><div class="big">{b["report_chars"] + b["topic_chars"]:,}<small>자</small></div><div class="note">주제 {b["topic_lines"]}줄 + 이번 주 리포트</div></div>']
    return ("digest", f"""
{head("교수자 리포트", "질문 더미가 아니라, 교수자가 읽을 <em>한 장</em>으로", "학생 질문을 묶고 이름 붙여 리포트로 · 몰린 주제를 빠뜨리지 않았나")}
<div class="main"><div class="flow">{"".join(parts)}</div></div>
{mascot("mascot-prof-happy", "mascot")}
{banner("교수자에게 필요한 건 짐작이 아니라, <em>학생들이 실제로 물은 질문</em>입니다")}
{source_line(path, d, esc(d['rule']) + " · 가상 질문(사람이 지은 말투)이라 실제 질문보다 정돈돼 있다")}""")


def fig_checks(items):
    rows = "".join(f'<tr><td><b>{esc(n)}</b></td><td>{esc(how)}</td><td class="res">{res}</td><td>{esc(lim)}</td></tr>' for n, how, res, lim in items)
    return ("checks", f"""
{head("검증 결과와 한계", "무엇을 <em>어떻게</em> 확인했나")}
<div class="main"><div class="card pad"><table class="checks"><tr><th>확인한 것</th><th>방법 · 표본</th><th>결과</th><th>한계</th></tr>{rows}</table></div></div>""")


def check_rows(loop, cmp_, dig, api):
    out = []
    if loop and loop.get("supplement"):
        s = loop["supplement"]
        out.append(("순환이 한 바퀴 도나", f"강의 하나({loop['title']})의 저장된 데이터를 단계별로 따라감",
                    f"근거 달린 보충 항목 <b>{s['grounded']}/{s['points']}</b> · 다음 강의 복습 질문 <b>{len(loop['recap']['items'])}</b>개",
                    "시연 강좌라 질문·반응 대부분이 가상 데이터"))
    if cmp_:
        s = cmp_["summary"]
        for kind, name in (("plain", "강의 내용 질문에 교수님 설명대로 답하나"), ("vague", "막연한 질문에도 그 장면을 설명하나")):
            if kind in s:
                v = {m: s[kind][m] for m in ("general", "attach", "snowmate")}
                out.append((name, f"질문 {v['snowmate']['n']}개를 세 방식에 묻고 다른 계열 모델 둘이 방식을 모른 채 채점",
                            " · ".join(f"{METHOD_PLAIN[m]} <b>{v[m]['match']}/{v[m]['n']}</b>" for m in v),
                            "AI가 만든 질문 세트, 한 과목, 채점도 모델, 1회"))
    if dig:
        a = dig["a"]
        out.append(("리포트가 몰린 주제를 빠뜨리지 않나", f"정답 주제를 아는 가상 질문 {a['runs'][0]['questions']}개 × {len(a['runs'])}회",
                    f"빠뜨린 주제 <b>{a['missed_total']}/{a['topic_checks']}</b>", "가상 질문은 실제 질문보다 정돈돼 있다"))
    if api:
        t = api["totals"]
        out.append(("SNOWCHAT API를 어디에 쓰나", f"강의 올리기·학생 질문 {api['questions']}개·교수자 화면을 DB 사본에서 실행",
                    f"API <b>{len(t['apis'])}</b>종 · 모델 <b>{len(t['models'])}</b>개 · 호출 <b>{t['calls']}</b>회", "올리기는 강의 앞부분만"))
    return out


# ---------- 페이지 ----------

CSS = """
@font-face{font-family:P;src:url('{fonts}/Pretendard-Regular.woff2');font-weight:400}
@font-face{font-family:P;src:url('{fonts}/Pretendard-SemiBold.woff2');font-weight:600}
@font-face{font-family:P;src:url('{fonts}/Pretendard-Bold.woff2');font-weight:700}
:root{--ink:#1e2433;--sub:#4a5262;--mute:#7a8494;--line:#e3e9f3;--soft:#f1f5fc;--blue:#2f6bea;--blue-soft:#a9c4f5;--navy:#2b3242;--red:#d0564a;--grey:#cfd6e2}
body{margin:0;background:#d9dee7;font-family:P,sans-serif;color:var(--ink)}
.fig{width:1600px;height:900px;box-sizing:border-box;padding:64px 80px 52px;margin:24px auto;position:relative;display:flex;flex-direction:column;overflow:hidden;
  background:radial-gradient(1200px 600px at 85% -10%,#dfe9fb 0%,transparent 60%),linear-gradient(180deg,#f7f9fe 0%,#eef3fc 100%)}
.label{font-size:20px;font-weight:600;color:var(--blue);margin-bottom:10px}
h1{font-size:50px;margin:0 0 12px;letter-spacing:-1.2px;line-height:1.2;font-weight:700}h1 em{font-style:normal;color:var(--blue)}
.lead{font-size:24px;color:var(--sub);margin:0}
.main{flex:1;display:flex;flex-direction:column;justify-content:center;padding:28px 0 84px}
.banner{position:absolute;left:80px;right:80px;bottom:58px;background:var(--navy);color:#fff;border-radius:16px;padding:20px 28px;font-size:24px;font-weight:600;text-align:center}
.banner em{font-style:normal;color:#8fb4ff}
.src{position:absolute;left:80px;right:80px;bottom:18px;font-size:15px;color:var(--mute)}
.card{background:#fff;border-radius:22px;box-shadow:0 6px 24px rgba(40,70,140,.08)}.card.pad{padding:32px 36px}
.pill{display:inline-block;background:var(--blue);color:#fff;font-size:15px;font-weight:600;padding:5px 14px;border-radius:20px;margin-right:12px;vertical-align:2px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:32px}
.card h3{font-size:26px;margin:0 0 26px}.card h3 small{font-size:17px;color:var(--mute);font-weight:400;margin-left:12px}
.row{display:grid;grid-template-columns:210px 1fr 96px;align-items:center;gap:16px;margin:0 0 24px}.row:last-child{margin:0}
.row .lab{font-size:19px;font-weight:600;line-height:1.25}.row .lab small{font-weight:400;color:var(--mute);font-size:14px}
.bar{height:48px;background:var(--soft);border-radius:10px;overflow:hidden;display:flex}.seg{display:block;height:100%}
.num{font-size:21px;color:var(--sub);text-align:right}.num b{font-size:34px;color:var(--ink)}
.row.me .lab,.row.me .num b{color:var(--blue)}
.legend{display:flex;gap:26px;font-size:17px;color:var(--sub);margin-top:22px}.legend i{display:inline-block;width:16px;height:16px;border-radius:4px;margin-right:8px;vertical-align:-2px}
.quote{background:#fff;border-radius:18px;box-shadow:0 6px 24px rgba(40,70,140,.08);padding:20px 26px;margin:0 0 22px;font-size:19px;line-height:1.6;color:var(--sub)}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:24px;align-items:start}
.ans{overflow:hidden;border:2px solid transparent}.ans.me{border-color:var(--blue)}
.ah{font-size:21px;font-weight:700;padding:16px 22px;background:var(--soft);display:flex;justify-content:space-between;align-items:center}.ans.me .ah{background:#e6eefd;color:var(--blue)}
.tag{color:#fff;font-size:15px;padding:4px 12px;border-radius:20px}
.ab{padding:18px 22px;font-size:18px;line-height:1.6;color:var(--sub);white-space:pre-wrap}
.grid{display:grid;gap:10px}
.cell{background:#fff;border-radius:14px;padding:14px 18px;font-size:17px;box-shadow:0 3px 12px rgba(40,70,140,.06)}
.cell.stage{background:var(--blue);color:#fff;font-weight:700;font-size:21px;text-align:center}
.cell.corner{background:none;box-shadow:none}.cell.empty{color:var(--grey);text-align:center;font-size:22px}
.cell.api b{display:block;font-size:22px}.cell.api small{color:var(--mute);font-size:15px}
.cell .m{display:flex;justify-content:space-between;gap:12px;margin:2px 0}.cell .m b{color:var(--blue)}.cell .m span{color:var(--sub);white-space:nowrap}
.loop{display:flex;align-items:stretch;gap:10px}
.loop .step,.flow .step{background:#fff;border-radius:22px;box-shadow:0 6px 24px rgba(40,70,140,.08);padding:22px 22px;flex:1;min-width:0}
.step.me{background:var(--blue);color:#fff}.step.me .sl,.step.me .note,.step.me .st{color:#e3ecff}.step.me .big,.step.me .big small{color:#fff}
.sl{font-size:15px;font-weight:700;color:var(--blue);margin-bottom:6px}.st{font-size:20px;font-weight:700;margin-bottom:14px;line-height:1.3}
.big{font-size:52px;font-weight:700;line-height:1.05;color:var(--ink)}.big small{font-size:20px;color:var(--mute);margin-left:4px}
.note{font-size:15px;color:var(--mute);margin-top:8px;line-height:1.45}
.tl{list-style:none;margin:0;padding:0}.tl li{font-size:16px;padding:6px 0;border-bottom:1px solid var(--line);display:flex;gap:8px;align-items:center}
.tl li b{margin-left:auto;color:var(--blue)}.chip{font-size:12px;background:#e6eefd;color:var(--blue);border-radius:10px;padding:2px 8px}
.arr{align-self:center;font-size:30px;color:var(--blue-soft)}
.exq{margin-top:24px;background:#fff;border-radius:18px;box-shadow:0 6px 24px rgba(40,70,140,.08);padding:18px 24px;font-size:18px;line-height:1.6;color:var(--sub)}
.src-pill{font-size:14px;background:var(--soft);color:var(--blue);border-radius:12px;padding:2px 10px;margin-left:10px}.qq{display:block;font-size:15px;color:var(--mute);margin-top:4px}
.flow{display:flex;align-items:center;gap:18px;flex-wrap:wrap;max-width:1150px}.flow .step{flex:0 0 250px}
.gap{width:30px}.brk{flex-basis:100%;height:6px}
.mascot{position:absolute;right:90px;bottom:150px;width:230px}
table.checks{border-collapse:collapse;width:100%;font-size:18px}
.checks th{text-align:left;font-size:16px;color:var(--mute);font-weight:600;border-bottom:2px solid var(--ink);padding:8px 12px}
.checks td{border-bottom:1px solid var(--line);padding:14px 12px;vertical-align:top;color:var(--sub);line-height:1.45}.checks tr:last-child td{border-bottom:0}
.checks td b{color:var(--ink)}.checks td.res b{color:var(--blue);font-size:21px}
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
