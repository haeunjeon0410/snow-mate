"""2차 평가 보고서·영상에 넣을 그림을 측정 결과(eval/out)에서 그린다 (ADR-0064). 숫자를 손으로 옮기지 않는다: 다시 재면 다시 그린다.
그림(각 1600×900, 영상 화면 비율. 보고서에는 줄여 넣는다):
  compare   같은 질문, 세 방식: 교수님 설명과 일치한 답의 수 (report_compare, 강의 안 질문과 막연한 질문)
  example   세 방식의 실제 답 한 쌍 (report_compare에서 고르는 규칙은 그림에 적는다)
  apimap    강의 하나의 흐름 위의 SNOWCHAT API 호출 (report_api_map)
  digest    질문이 교수자 리포트가 되기까지 (report_digest)
  checks    측정 한눈에: 무엇을 어떤 조건으로 재서 무엇이 나왔고 한계는 무엇인가 (있는 결과만)
결과 파일이 없으면 그 그림은 건너뛴다. 각 그림은 결과 파일 이름·날짜·표본을 그림 아래에 적는다.
사용: python -X utf8 tools/report_figures.py [--out output/figures] [--compare 파일] [--digest 파일] [--apimap 파일]
  → <out>/figures.html (브라우저로 열어 확인), 파이썬 playwright가 있으면 그림마다 PNG(2배 해상도)도."""
import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_OUT = ROOT / "eval" / "out"
FONTS = ROOT / "extension" / "fonts"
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


def source_line(path, data, extra: str = "") -> str:
    return f'<div class="src">측정: {esc(path.name)} · {esc(data.get("when", ""))}{(" · " + extra) if extra else ""}</div>'


# ---------- 그림 ----------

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
        blocks.append(f'<div class="panel"><h3>{title}<small>{sub}</small></h3>{"".join(rows)}</div>')
    legend = "".join(f'<span><i style="background:{c}"></i>{g}</span>' for g, c in GRADE_COLOR.items())
    return ("compare", f"""
<h1>같은 질문, 세 방식</h1>
<p class="lead">그 장면에서 교수님이 실제로 한 설명과 <b>일치</b>한 답의 수</p>
<div class="main"><div class="two">{"".join(blocks)}</div></div>
<div class="legend">{legend}</div>
{source_line(path, d, f"재무회계 강의 영상 2개의 질문 {d['n_items']}개 · 답 모델은 세 방식 모두 {esc(d['answer_model'])} · 채점 {esc(' + '.join(d['judges']))}(방식을 모르고, 둘이 다르면 낮은 쪽)")}""")


def fig_example(path, d):
    """SNOW:MATE는 일치이고 첨부 방식은 일치가 아닌 첫 사례(세트 순서). 그런 사례가 없으면 첫 사례."""
    def grade(c, m):
        order = ("일치", "부분", "어긋남", "무관")
        return max((v["grade"] for v in c["grades"][m].values()), key=order.index)

    cases = [c for c in d["cases"] if c["kind"] == "vague"] or d["cases"]
    pick = next((c for c in cases if grade(c, "snowmate") == "일치" and grade(c, "attach") != "일치"), cases[0])
    cards = []
    for m in ("general", "attach", "snowmate"):
        a = pick["answers"][m]
        a = a if len(a) < 360 else a[:360] + "…"
        g = grade(pick, m)
        cards.append(f'<div class="card{" me" if m == "snowmate" else ""}"><div class="head">{METHOD_PLAIN[m]}<span class="tag" style="background:{GRADE_COLOR[g]}">{g}</span></div>'
                     f'<div class="body">{esc(a)}</div></div>')
    mm, ss = divmod(int(pick["t"]), 60)
    ref = pick.get("ref") or ""
    ref = ref if len(ref) < 220 else ref[:220] + "…"
    w0, w1 = pick.get("window") or (pick["t"], pick["t"])
    quote = f'<div class="quote"><b>그 장면의 교수님 설명 (받아쓴 강의 음성, {int(w0) // 60}:{int(w0) % 60:02d}~{int(w1) // 60}:{int(w1) % 60:02d})</b>{esc(ref)}</div>' if ref else ""
    rule = "고른 규칙: 세트 순서에서 SNOW:MATE는 「일치」이고 첨부 방식은 「일치」가 아닌 첫 질문" if grade(pick, "snowmate") == "일치" and grade(pick, "attach") != "일치" else "고른 규칙: 첫 질문"
    return ("example", f"""
<h1>“{esc(pick['q'])}”</h1>
<p class="lead">학생이 영상 {mm}:{ss:02d}에서 멈추고 물었을 때</p>
{quote}<div class="three">{"".join(cards)}</div>
{source_line(path, d, rule)}""")


def fig_apimap(path, d):
    summ = d["summary"]
    stages = [s for s in STAGES if s in summ]
    apis = [a for a in API_ORDER if any(a in summ[s] for s in stages)] + sorted({a for s in stages for a in summ[s]} - set(API_ORDER))
    head = "".join(f'<div class="cell stage">{s}</div>' for s in stages)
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
    cols = len(stages) + 1
    return ("apimap", f"""
<h1>챗봇 한 곳이 아니라, 서비스 전체가 SNOWCHAT API로</h1>
<p class="lead">강의 하나가 준비되고 쓰이는 동안 불린 SNOWCHAT API · <b>{len(t['apis'])}종 API, 모델 {len(t['models'])}개, 서버 모듈 {len(t['modules'])}곳, 호출 {t['calls']}회</b></p>
<div class="main"><div class="grid" style="grid-template-columns: 300px repeat({cols - 1}, 1fr)"><div class="cell corner"></div>{head}{"".join(body)}</div></div>
{source_line(path, d, f"강의 올리기 {d['video_minutes']}분 · 학생 질문 {d['questions']}개 · 교수자 화면 강의 1개 · 합계 {t['credits']}크레딧")}""")


def fig_digest(path, d):
    a = d["a"]
    parts = [f'<div class="step"><div class="big">{a["runs"][0]["questions"]}</div><div>가상 학생 질문</div></div>',
             '<div class="arrow">→</div>',
             f'<div class="step"><div class="big">{a["runs"][0]["groups"]}</div><div>교수자가 보는 주제</div></div>',
             '<div class="gap"></div>',
             f'<div class="step me"><div class="big">{a["missed_total"]}<small>/{a["topic_checks"]}</small></div><div>빠뜨린 주제<br><small>질문 3건 이상인 주제, {len(a["runs"])}회</small></div></div>']
    b = d.get("b")
    if b:
        parts += ['<div class="sep"></div>',
                  f'<div class="step"><div class="big">{b["question_chars"]:,}<small>자</small></div><div>강의 하나의 질문 {b["questions"]}건</div></div>',
                  '<div class="arrow">→</div>',
                  f'<div class="step me"><div class="big">{b["report_chars"] + b["topic_chars"]:,}<small>자</small></div><div>주제 {b["topic_lines"]}줄 + 이번 주 리포트</div></div>']
    return ("digest", f"""
<h1>질문 더미가 아니라, 교수자가 읽을 한 장으로</h1>
<p class="lead">학생 질문을 묶고 이름 붙여 리포트로 · 몰린 주제를 빠뜨리지 않았나</p>
<div class="main"><div class="flow">{"".join(parts)}</div></div>
{source_line(path, d, esc(d['rule']) + " · 가상 질문(사람이 지은 말투)이라 실제 질문보다 정돈돼 있다")}""")


def fig_checks(items):
    rows = "".join(f'<tr><td><b>{esc(n)}</b></td><td>{esc(how)}</td><td class="res">{res}</td><td>{esc(lim)}</td></tr>' for n, how, res, lim in items)
    return ("checks", f"""
<h1>무엇을 어떻게 확인했나</h1>
<div class="main"><table class="checks"><tr><th>확인한 것</th><th>방법 · 표본</th><th>결과</th><th>한계</th></tr>{rows}</table></div>""")


def check_rows(cmp_, dig, api):
    out = []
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
:root{--ink:#1c2230;--sub:#4a5262;--mute:#6b7685;--line:#e2e6ec;--bg:#f4f6f9;--blue:#0b63d9;--blue-soft:#9cc0f0;--red:#c8473a;--grey:#c7cfda}
body{margin:0;background:#dfe3e9;font-family:P,sans-serif;color:var(--ink)}
.fig{width:1600px;height:900px;box-sizing:border-box;padding:72px 88px 56px;background:#fff;margin:24px auto;position:relative;display:flex;flex-direction:column}
h1{font-size:52px;margin:0 0 12px;letter-spacing:-1px;line-height:1.2}
.lead{font-size:26px;color:var(--sub);margin:0 0 40px}
.src{position:absolute;left:88px;right:88px;bottom:28px;font-size:16px;color:var(--mute)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:56px}
.panel h3{font-size:28px;margin:0 0 24px}.panel h3 small{font-size:18px;color:var(--mute);font-weight:400;margin-left:12px}
.row{display:grid;grid-template-columns:230px 1fr 100px;align-items:center;gap:16px;margin:0 0 30px}
.row .lab{font-size:20px;font-weight:600;line-height:1.25}.row .lab small{font-weight:400;color:var(--mute);font-size:15px}
.bar{height:56px;background:var(--bg);border-radius:6px;overflow:hidden;display:flex}.seg{display:block;height:100%}
.num{font-size:22px;color:var(--sub);text-align:right}.num b{font-size:36px;color:var(--ink)}
.row.me .lab,.row.me .num b{color:var(--blue)}
.main{flex:1;display:flex;flex-direction:column;justify-content:center;padding-bottom:40px}
.quote{background:var(--bg);border-left:6px solid var(--ink);border-radius:8px;padding:18px 24px;margin:0 0 28px;font-size:20px;line-height:1.6;color:var(--sub)}.quote b{display:block;color:var(--ink);font-size:17px;margin-bottom:4px}
.gap{width:40px}
.legend{margin-bottom:40px;display:flex;gap:28px;font-size:18px;color:var(--sub)}.legend i{display:inline-block;width:18px;height:18px;border-radius:4px;margin-right:8px;vertical-align:-3px}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:28px;align-items:start;margin-bottom:48px}
.card{border:2px solid var(--line);border-radius:12px;display:flex;flex-direction:column;overflow:hidden}.card.me{border-color:var(--blue)}
.card .head{font-size:22px;font-weight:700;padding:18px 22px;background:var(--bg);display:flex;justify-content:space-between;align-items:center}
.card.me .head{background:#e8f0fc;color:var(--blue)}
.tag{color:#fff;font-size:16px;padding:4px 12px;border-radius:20px}
.card .body{padding:20px 22px;font-size:19px;line-height:1.6;color:var(--sub);white-space:pre-wrap}
.grid{display:grid;gap:10px;margin-bottom:48px}
.cell{background:var(--bg);border-radius:8px;padding:16px 18px;font-size:18px}
.cell.stage{background:var(--ink);color:#fff;font-weight:700;font-size:22px;text-align:center}
.cell.corner{background:none}.cell.empty{color:var(--grey);text-align:center;font-size:24px}
.cell.api b{display:block;font-size:24px}.cell.api small{color:var(--mute);font-size:16px}
.cell .m{display:flex;justify-content:space-between;gap:12px;margin:2px 0}.cell .m b{color:var(--blue)}.cell .m span{color:var(--sub);white-space:nowrap}
.flow{display:flex;align-items:center;gap:28px;flex-wrap:wrap;margin-top:24px}
.step{background:var(--bg);border-radius:14px;padding:28px 32px;font-size:22px;color:var(--sub);min-width:220px}
.step .big{font-size:64px;font-weight:700;color:var(--ink);line-height:1.1}.step .big small{font-size:28px;color:var(--mute)}
.step.me{background:#e8f0fc}.step.me .big{color:var(--blue)}
.arrow{font-size:48px;color:var(--grey)}.sep{flex-basis:100%;height:12px}
table.checks{border-collapse:collapse;width:100%;font-size:19px}
.checks th{text-align:left;font-size:18px;color:var(--mute);font-weight:600;border-bottom:2px solid var(--ink);padding:10px 14px}
.checks td{border-bottom:1px solid var(--line);padding:16px 14px;vertical-align:top;color:var(--sub);line-height:1.45}
.checks td b{color:var(--ink)}.checks td.res b{color:var(--blue);font-size:22px}
"""


def page(figs) -> str:
    body = "".join(f'<section class="fig" id="{fid}">{inner}</section>' for fid, inner in figs)
    css = CSS.replace("{fonts}", FONTS.as_uri())
    return f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>보고서 그림</title><style>{css}</style></head><body>{body}</body></html>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / "figures"))
    ap.add_argument("--compare")
    ap.add_argument("--digest")
    ap.add_argument("--apimap")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pc, pd, pa = latest("report_compare", a.compare), latest("report_digest", a.digest), latest("report_api_map", a.apimap)
    cmp_, dig, api = load(pc), load(pd), load(pa)
    figs = []
    if cmp_:
        figs += [fig_compare(pc, cmp_), fig_example(pc, cmp_)]
    if api:
        figs.append(fig_apimap(pa, api))
    if dig:
        figs.append(fig_digest(pd, dig))
    rows = check_rows(cmp_, dig, api)
    if rows:
        figs.append(fig_checks(rows))
    if not figs:
        raise SystemExit(f"그릴 결과가 없어요: {EVAL_OUT}에 report_compare/report_digest/report_api_map 결과를 먼저 만드세요")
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
