"""확장 프로그램을 실제 브라우저(Playwright Chromium)에 올려 끝까지 시험한다 (개발용, 영상 위 화면을 사람이 열어 보지 않아도 되게).

무엇을 하나: 가짜 SNOWBOARD(영상 플레이어, Q&A 글쓰기)를 로컬 HTTPS로 띄우고, cmaker.sookmyung.ac.kr / snowboard.sookmyung.ac.kr 주소를 그리로 돌려
실제 확장을 불러온다. 서버는 임시 DB로 따로 띄운다(실제 Gateway를 쓰므로 크레딧이 조금 든다). 확인하는 것:
  1. 여러 화면 크기에서 손잡이·질문창·인사 칩이 재생 막대를 가리지 않고 화면 안에 있는지 (스크린샷도 남긴다)
  2. 질문창에서 질문 → 답과 근거 칩 → 슬라이드 크게 보기(쪽 넘기기) → 근거가 없을 때 Q&A 글 채우기
  3. 지난 강의 돌아보기: 영상 맨 앞의 제안(단원 정리 제안과 같은 모양) → 질문창 시트 → 주제를 누르면 질문
  4. 보충 자료: 교수자 화면에서 초안(실제 모델) → 올리기 → 다음 강의에서 보충 자료 제안과 시트
사용: python -m tools.ext_e2e [--out 폴더] [--sizes 1280x720,1920x1080]
주의: 8790 포트를 쓰므로 평소 서버가 켜져 있으면 먼저 끈다. 플레이어의 구조(클래스 이름, 영상 배치)는 실제 cmaker 플레이어에서 잰 값을 따라 만든 모형이다."""
import argparse
import asyncio
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
VIDEO = "e2etestvideo01"
HOSTS = ("cmaker.sookmyung.ac.kr", "snowboard.sookmyung.ac.kr", "oz.sookmyung.ac.kr")          # 셋째는 강의계획서 뷰어(학교의 보고서 서버)
PORT_SITE, PORT_SERVER = 8443, 8790
TITLE = "재귀 제2장"
PREV = "e2eprevvideo1"                                   # 같은 강좌의 바로 앞 강의 (지난 강의 돌아보기)
RECAP_LABELS = ["종료 조건", "호출 스택"]
RECAP_Q = "종료 조건이 없으면 어떻게 되나요?"

PLAYER = """<!doctype html><meta charset=utf-8><title>player</title>
<body style="margin:0;background:#202326;overflow:hidden;font-family:sans-serif">
<div id="viewer-root" style="position:fixed;inset:0">
 <video class="vjs-tech" id="v1" src="/media_files/main.mp4" muted loop playsinline style="position:absolute;left:0;top:5px;width:67%;height:calc(100% - 41px);background:#fff;object-fit:contain"></video>
 <video class="vjs-tech" id="v2" src="/media_files/sub.mp4" muted loop playsinline style="position:absolute;right:0;width:33%;aspect-ratio:16/9;top:50%;transform:translateY(-50%);object-fit:cover"></video>
 <div class="vc-pctrl-container" style="position:fixed;left:0;right:0;bottom:0;height:35px;background:#000;color:#fff;z-index:5">
  <div class="vc-pctrl-wrapper" style="position:absolute;left:0;right:0;top:-4px;height:8px"><div class="vc-pctrl-time-tracker" style="position:relative;width:100%;height:4px;margin-top:2px;background:#555"></div></div>
  <button class="vc-pctrl-play-pause-btn vc-pctrl-on-playing" id="pp" style="height:35px;width:40px">||</button><span class="vc-pctrl-curr-time" id="t">00:00</span>
 </div>
</div>
<script>
const v1=document.getElementById('v1'), v2=document.getElementById('v2'), pp=document.getElementById('pp'), t=document.getElementById('t');
const fmt=s=>String(Math.floor(s/60)).padStart(2,'0')+':'+String(Math.floor(s%60)).padStart(2,'0');
pp.addEventListener('click',()=>{ if(v1.paused){v1.play();v2.play();pp.classList.add('vc-pctrl-on-playing');} else {v1.pause();v2.pause();pp.classList.remove('vc-pctrl-on-playing');} });
v1.play().catch(()=>{}); v2.play().catch(()=>{});
setInterval(()=>{ t.textContent=fmt(v1.currentTime); },250);
</script></body>"""

# 화면 녹화 강의(알고리즘 등)의 플레이어: 영상이 screen.mp4 하나이고 교수님 화면이 따로 없다. 실제 cmaker 플레이어에서 확인한 구조 (11/17).
PLAYER_SINGLE = """<!doctype html><meta charset=utf-8><title>player-single</title>
<body style="margin:0;background:#202326;overflow:hidden;font-family:sans-serif">
<div id="viewer-root" style="position:fixed;inset:0">
 <video class="vjs-tech" id="v0" src="/viewer/uniplayer/preloader.mp4" muted playsinline style="display:none"></video>
 <video class="vjs-tech" id="v1" src="/media_files/screen.mp4" muted loop playsinline style="position:absolute;left:8%;top:5px;width:84%;height:calc(100% - 41px);background:#fff;object-fit:contain"></video>
 <div class="vc-pctrl-container" style="position:fixed;left:0;right:0;bottom:0;height:35px;background:#000;color:#fff;z-index:5">
  <button class="vc-pctrl-play-pause-btn vc-pctrl-on-playing" id="pp" style="height:35px;width:40px">||</button><span class="vc-pctrl-curr-time" id="t">00:00</span>
 </div>
</div>
<script>
const v1=document.getElementById('v1'), t=document.getElementById('t');
v1.play().catch(()=>{});
setInterval(()=>{ t.textContent=String(Math.floor(v1.currentTime/60)).padStart(2,'0')+':'+String(Math.floor(v1.currentTime%60)).padStart(2,'0'); },250);
</script></body>"""

COURSE = """<!doctype html><meta charset=utf-8><title>알고리즘 (002)</title><body>
<div class="page-header-headings"><h1>알고리즘 (002)</h1></div>
<nav class="block-coursemos-menu"><ul class="topmenu"><li><a href="/local/ubion/course/syllabus.php?id=1" target="_blank">강의계획서</a></li><li><a href="#">성적/출석관리</a></li><li><a href="#">수강생 알림</a></li></ul></nav>
<div id="page-content"><div id="region-main"><ul class="section img-text">
<li id="module-501" class="activity ubboard"><div class="activityinstance"><a href="/mod/ubboard/view.php?id=501"><span class="instancename">공지사항 <span class="accesshide">게시판</span></span></a></div></li>
<li id="module-502" class="activity ubboard"><div class="activityinstance"><a href="/mod/ubboard/view.php?id=502"><span class="instancename">Q&amp;A <span class="accesshide">게시판</span></span></a></div></li>
</ul><ul class="topics">
<li id="section-1" class="section main"><div class="content"><h3 class="sectionname">1주차</h3><ul class="section img-text">
<li id="module-122" class="activity modtype_xncommons"><div class="activityinstance"><a class="aalink" href="/mod/xncommons/view.php?id=122"><span class="instancename">재귀 제1장 <span class="accesshide">콘텐츠메이커</span></span></a></div></li>
<li id="module-123" class="activity modtype_xncommons"><div class="activityinstance"><a class="aalink" href="/mod/xncommons/view.php?id=123"><span class="instancename">재귀 제2장 <span class="accesshide">콘텐츠메이커</span></span></a></div></li>
<li id="module-200" class="activity ubfile modtype_ubfile"><div class="activityinstance"><a class="aalink" href="/mod/ubfile/view.php?id=200"><img class="iconlarge activityicon" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt=""><span class="instancename">재귀 강의안 <span class="accesshide">파일</span></span></a></div></li>
</ul></div></li>
<li id="section-2" class="section main"><div class="content"><h3 class="sectionname">2주차</h3><ul class="section img-text"></ul></div></li>
</ul><div style="height:1600px"></div></div></div>
<div id="coursemos-common-buttons" style="position:fixed;right:10px;bottom:20px;z-index:1001"><div class="pagetop-btn" style="display:none;width:51px;height:51px;border-radius:50%;background:#8a8a8a;color:#fff;font:700 10px sans-serif;text-align:center;line-height:51px;cursor:pointer">TOP</div></div>
<script>addEventListener("scroll", () => { document.querySelector(".pagetop-btn").style.display = scrollY > 100 ? "block" : "none"; });</script></body>"""
# 과목 공지 게시판과 글 (가상 내용). 목록은 실제 게시판과 같은 칸 이름(t-subject, t-date)을 쓴다 (실제 강좌 페이지에서 잰 구조, 11/25)
NOTICES = {"9001": ("중간고사 및 기말고사 일정 공지", "2026-09-03", ["중간고사와 기말고사는 아래 일정으로 치릅니다.", "- 중간고사: 10월 22일 15:00-16:30", "- 기말고사: 12월 10일 15:00-16:30"]),
           "9002": ("중간고사 공지", "2026-10-14", ["중간고사를 아래와 같이 시행합니다.", "- 일시: 10월 22일(목) 15:00-16:30", "- 장소: 가상관 101호", "- 시험 범위: 2장 재귀까지", "문의는 메일(prof.e2e@example.ac.kr)로 보내 주세요."])}
BOARD = """<!doctype html><meta charset=utf-8><title>게시판</title><body><table><tr><th class="t-subject">제목</th></tr>%s</table></body>"""
ARTICLE = """<!doctype html><meta charset=utf-8><title>글</title><body><div class="article-subject">%s</div><div class="article-info"><strong>작성일</strong> %s</div><div class="article-content">%s</div></body>"""
# 강의계획서 뷰어 모형: 실제 뷰어처럼 글자가 없는 캔버스 그림이고, 도구 줄의 단추 이름(title)과 확대 목록이 같다 (실제 뷰어에서 확인, 11/25). 내용은 가상이다
OZ = """<!doctype html><meta charset=utf-8><title>syllabus</title><body style="margin:0;background:#ccc">
<div id="OZViewer"><input type="image" alt="" title="첫 페이지로 이동" id="first"><input type="image" alt="" title="한 페이지 다음으로 이동" id="next"><input title="현재 페이지" id="cur" value="1" size="2">
<select title="확대/축소 비율" id="zoom"><option>100%</option><option>150%</option><option>200%</option></select></div><canvas id="c" width="10" height="10"></canvas>
<script>
const PAGES = [["강의계획서 (Syllabus)", "교과목명: 알고리즘", "평가 방법", "중간고사: 30%", "기말고사: 40%", "과제: 20%", "출석: 10%", "교재: 가상 알고리즘 입문"],
               ["주차별 강의 계획", "1주차: 알고리즘 분석", "2주차: 재귀", "3주차: 정렬", "8주차: 중간고사", "15주차: 기말고사"]];
let page = 0, zoom = 1;
const c = document.getElementById("c"), cur = document.getElementById("cur");
function draw() { c.width = 793 * zoom; c.height = 1123 * zoom; const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.fillStyle = "#111";
  PAGES[page].forEach((t, i) => { g.font = (i ? 24 : 36) * zoom + "px Malgun Gothic, sans-serif"; g.fillText(t, 70 * zoom, (130 + i * 76) * zoom); }); cur.value = page + 1; }
document.getElementById("next").addEventListener("click", () => { if (page < PAGES.length - 1) { page++; setTimeout(draw, 250); } });
document.getElementById("zoom").addEventListener("change", (e) => { zoom = parseInt(e.target.value, 10) / 100; setTimeout(draw, 250); });
setTimeout(draw, 400);
</script></body>"""
VIEWER = """<!doctype html><meta charset=utf-8><title>viewer</title><body><iframe src="https://cmaker.sookmyung.ac.kr/em/e2etestvideo01" width=300 height=200></iframe></body>"""

WRITE = """<!doctype html><meta charset=utf-8><title>Q&A 글쓰기</title><body>
<form id="f"><input name="subject" id="id_subject"><div id="id_contenteditable" contenteditable="true" style="min-height:120px;border:1px solid #ccc"></div>
<textarea name="content[text]" id="id_content"></textarea><button type="submit">저장</button></form></body>"""


def make_cert(d: Path):
    crt, key = d / "c.crt", d / "c.key"
    conf = d / "o.cnf"
    conf.write_text("[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n[dn]\nCN=localhost\n[v3]\nsubjectAltName=DNS:cmaker.sookmyung.ac.kr,DNS:snowboard.sookmyung.ac.kr,DNS:oz.sookmyung.ac.kr\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(crt), "-days", "2", "-config", str(conf)], check=True, capture_output=True)
    return crt, key


def start_site(media: Path, crt: Path, key: Path):
    async def player(r):
        return web.Response(text=PLAYER_SINGLE if r.query.get("single") else PLAYER, content_type="text/html")          # ?single=1: 화면 녹화 강의 플레이어

    async def write(_r):
        return web.Response(text=WRITE, content_type="text/html")

    async def course(_r):
        return web.Response(text=COURSE, content_type="text/html")

    async def viewer(r):
        return web.Response(text=VIEWER.replace(VIDEO, PREV) if r.query.get("id") == "122" else VIEWER, content_type="text/html")          # 122: 앞 강의(재귀 제1장)

    async def mp4(_r):
        return web.FileResponse(media)

    async def root(_r):
        return web.Response(text="<title>ok</title>", content_type="text/html")

    async def board(r):                                     # 공지 게시판(id=501)만 글이 있다. 둘째 쪽부터는 비어 있다
        rows = "" if r.query.get("id") != "501" or r.query.get("page") else "".join(
            f'<tr><td class="t-number">{i}</td><td class="t-subject"><a href="/mod/ubboard/article.php?id=501&bwid={k}">{t}</a></td><td class="t-writer">교수</td><td class="t-date">{d}</td></tr>'
            for i, (k, (t, d, _)) in enumerate(sorted(NOTICES.items(), reverse=True), 1))
        return web.Response(text=BOARD % rows, content_type="text/html")

    async def article(r):
        n = NOTICES.get(r.query.get("bwid", ""))
        if not n:
            return web.Response(status=404, text="none")
        return web.Response(text=ARTICLE % (n[0], n[1], "".join(f"<p>{line}</p>" for line in n[2])), content_type="text/html")

    async def syllabus(_r):                                 # 실제처럼 다른 서버의 뷰어로 넘긴다
        raise web.HTTPFound(f"https://{HOSTS[2]}/oz/smoz_vh.jsp?ozrkey=1")

    async def oz(_r):
        return web.Response(text=OZ, content_type="text/html")

    app = web.Application()
    app.router.add_get("/em/{id}", player)
    app.router.add_get("/media_files/screen.mp4", mp4)
    app.router.add_get("/mod/ubboard/write.php", write)
    app.router.add_get("/course/view.php", course)
    app.router.add_get("/mod/xncommons/viewer.php", viewer)
    app.router.add_get("/media_files/main.mp4", mp4)
    app.router.add_get("/media_files/sub.mp4", mp4)
    app.router.add_get("/", root)
    app.router.add_get("/mod/ubboard/view.php", board)
    app.router.add_get("/mod/ubboard/article.php", article)
    app.router.add_get("/local/ubion/course/syllabus.php", syllabus)
    app.router.add_get("/oz/smoz_vh.jsp", oz)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(crt), str(key))
    loop = asyncio.new_event_loop()

    def run():
        asyncio.set_event_loop(loop)
        runner = web.AppRunner(app)
        loop.run_until_complete(runner.setup())
        loop.run_until_complete(web.TCPSite(runner, "127.0.0.1", PORT_SITE, ssl_context=ctx).start())
        loop.run_forever()
    threading.Thread(target=run, daemon=True).start()


def http(method, path, body=None, raw=None, headers=None):
    data = raw if raw is not None else (json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
    h = {"Content-Type": "application/json", **(headers or {})} if raw is None else (headers or {})
    req = urllib.request.Request(f"http://127.0.0.1:{PORT_SERVER}{path}", data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def _dev_key() -> str:
    sys.path.insert(0, str(ROOT))
    from server import config
    return config.DEV_API_KEY


def start_server(db: Path):
    try:
        http("GET", "/health")
        sys.exit("8790 포트에 이미 서버가 있어요. 먼저 끄고 다시 실행해 주세요.")
    except OSError:
        pass
    env = {**os.environ, "DB_PATH": str(db), "OPEN_INSTRUCTOR": "1", "PYTHONUTF8": "1"}
    env["ELSEWHERE_MIN_SIMILARITY"] = "0.5"          # 시험용 자료는 문장 세 개짜리라 점수가 실제 강의보다 낮게 나온다: 다른 주차 안내 기준을 낮춰 흐름만 확인한다 (실제 기준은 모델별 config)
    dev = _dev_key()
    if dev:                                                 # 시험용 서버의 AI 호출은 개발용 키로 (서비스 사용량과 섞이지 않게)
        env["GATEWAY_API_KEY"] = dev
    env["SNOWMATE_DEV"] = os.environ.get("E2E_DEV", "1")          # .env 값과 상관없이 정한다 (tools/perf_check.py가 끄고 잰다)
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "server.main:app", "--host", "127.0.0.1", "--port", str(PORT_SERVER)], cwd=ROOT, env=env,
                         stdout=open(os.environ.get("E2E_SERVER_LOG", os.devnull), "w"), stderr=subprocess.STDOUT)
    for _ in range(40):
        try:
            http("GET", "/health"); return p
        except OSError:
            time.sleep(0.5)
    p.kill(); sys.exit("서버가 켜지지 않았어요")


def seed(tmp: Path):
    segs = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": t} for i, t in enumerate([
        "오늘은 재귀 함수에 대해 설명하겠습니다. 재귀란 함수가 자기 자신을 다시 호출하는 것입니다.",
        "팩토리얼 함수는 n 곱하기 n 빼기 1의 팩토리얼로 정의됩니다. 종료 조건이 없으면 호출이 끝없이 이어집니다.",
        "이때 종료 조건, 즉 베이스 케이스가 반드시 필요합니다. 베이스 케이스에서 재귀 호출이 멈춥니다.",
        "다음으로 하노이 탑을 보겠습니다. 원판이 하나 늘 때마다 걸리는 시간이 두 배가 되는 지수 시간입니다.",
        "재귀 호출은 호출 스택에 쌓이고, 종료 조건에 닿으면 하나씩 돌아오며 값을 계산합니다.",
        "정리하면 재귀는 문제를 같은 모양의 작은 문제로 나누어 푸는 방법입니다.",
        "여기서 중요한 건 종료 조건이에요. 이건 시험에 꼭 나오니까 반드시 기억하세요."])]
    http("POST", "/ingest", {"video_id": VIDEO, "title": TITLE, "segments": segs})
    meta = {"course": "1", "course_title": "알고리즘"}
    http("POST", "/materials/meta", {"video_id": VIDEO, "week": 2, "title": TITLE, **meta})
    other = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": t} for i, t in enumerate([
        "병합 정렬은 배열을 반으로 나누어 각각 정렬한 뒤 두 정렬된 배열을 하나로 합치는 분할 정복 알고리즘입니다.",
        "병합 정렬의 시간 복잡도는 n log n 입니다. 배열을 절반씩 나누므로 나누는 깊이가 log n 입니다.",
        "합치는 단계에서는 두 배열의 맨 앞 원소를 비교해 작은 것을 먼저 결과에 넣습니다."])]
    http("POST", "/ingest", {"video_id": "pdf-1-2", "title": "병합 정렬", "segments": other})
    http("POST", "/materials/meta", {"video_id": "pdf-1-2", "week": 5, "title": "병합 정렬", **meta})
    early = [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": t} for i, t in enumerate([        # 앞 주차(1주차) 자료: 같은 강좌에 다른 주차 자료가 여럿 있는 상황
        "함수가 자기 자신을 다시 호출하는 것이 재귀 호출입니다. 재귀 함수는 문제를 같은 모양의 작은 문제로 나누어 푸는 방법입니다.",
        "호출 스택에는 호출된 함수들이 쌓이고, 종료 조건에 닿으면 하나씩 돌아오며 값을 계산합니다.",
        "재귀 함수에는 종료 조건, 즉 베이스 케이스가 반드시 필요합니다. 종료 조건이 없으면 호출이 끝없이 이어집니다."])]
    http("POST", "/ingest", {"video_id": "pdf-1-0", "title": "함수와 호출 스택", "segments": early})
    http("POST", "/materials/meta", {"video_id": "pdf-1-0", "week": 1, "title": "함수와 호출 스택", **meta})
    import pymupdf
    pdf = tmp / "s.pdf"
    d = pymupdf.open()
    pages = ["재귀 함수 정의: 함수가 자기 자신을 호출한다. 팩토리얼 n! = n * (n-1)!",
             "종료 조건(베이스 케이스): 재귀 호출을 멈추는 조건. 없으면 무한 호출이 된다.",
             "하노이 탑: 원판 n개를 옮기는 시간 T(n) = 2T(n-1) + 1, 지수 시간 O(2^n)"]
    for t in pages:
        p = d.new_page(width=720, height=405)
        p.insert_text((40, 120), t.split(":")[0], fontsize=34)
        p.insert_text((40, 200), t, fontsize=16)
    d.save(str(pdf))
    http("POST", f"/ingest/pdf?video_id={VIDEO}&title={urllib.request.quote(TITLE)}", raw=pdf.read_bytes(), headers={"Content-Type": "application/pdf"})
    # 지난 강의 돌아보기: 같은 강좌의 바로 앞 강의(1주차)와, 교수자 화면이 저장해 둔 그 강의의 질문 묶음 (모델 없이 DB에 직접)
    http("POST", "/ingest", {"video_id": PREV, "title": "재귀 제1장", "segments": early})
    http("POST", "/materials/meta", {"video_id": PREV, "week": 1, "title": "재귀 제1장", **meta})
    sys.path.insert(0, str(ROOT))
    from server import corpus, insights
    db = tmp / "e2e.db"
    full = insights.light(PREV, db)                                    # 모델 없이 만든 숫자·그래프에 주제 묶음만 더해 교수자 화면이 쓰는 키로 저장한다 (교수자 화면·돌아보기 모두 이것을 읽는다)
    c = lambda label, size, q, ex: {"label": label, "size": size, "representative": q, "examples": ex, "share": round(size / 14, 3), "unanswered": 0,      # noqa: E731
                                     "t_median": 15.0, "t_min": 0.0, "t_max": 30.0, "small": size < 3, "bins": {}}
    full.update({"pending": False, "outside": [], "clusters": [
        c(RECAP_LABELS[0], 9, RECAP_Q, ["베이스 케이스가 왜 필요한가요?"]),
        c(RECAP_LABELS[1], 4, "호출 스택은 어떻게 쌓이나요?", ["재귀 호출은 어디에 쌓이나요?"]),
        c("한 명만 물은 것", 1, "보이면 안 되는 질문", [])]})
    corpus.cache_put(insights.cache_key(PREV, db), json.dumps(full, ensure_ascii=False), db)


def rect(page, sel):
    return page.evaluate("""(s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect();
        return r.width ? {l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height} : null; }""", sel)


class Checks:
    def __init__(self): self.fail = 0; self.n = 0
    def ok(self, cond, msg):
        self.n += 1
        if not cond:
            self.fail += 1
        print(("OK   " if cond else "FAIL ") + msg)


def dismiss_start(page, wait_ms=20000):
    """영상 맨 앞의 「지난 강의에서 많이 나온 질문」 제안(이 시험 영상에는 늘 있다)이 뜨면 닫는다. 떠 있는 동안은 손잡이가 숨는다(끝의 단원 정리 제안과 같다).
    서버 답에 따라 첫 15초 안 아무 때나 뜰 수 있어서, 뜰 때까지 기다렸다가 닫고 잰다."""
    try:
        page.wait_for_selector(".snowmate-tools.open.corner", timeout=wait_ms)
        tools_frame(page).click(".end-x")
        page.wait_for_function("!document.querySelector('.snowmate-tools.open')", timeout=5000)
    except Exception:
        pass
    forget_review(page)


def forget_review(page):
    """복습 제안을 열거나 닫으면 그 강의에서는 다시 띄우지 않는다(11/26). 다음 시험이 처음 여는 것처럼 보게 기억을 지운다."""
    try:
        page.context.service_workers[0].evaluate("chrome.storage.local.remove('snowmateReviewed')")
    except Exception:
        pass


def layout_check(page, out: Path, size, ck: Checks, open_panel=True):
    w, h = size
    page.set_viewport_size({"width": w, "height": h})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    dismiss_start(page)
    page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=20000)
    page.wait_for_timeout(1500)
    bar = rect(page, ".vc-pctrl-container"); prof = rect(page, "#v2"); btn = rect(page, ".snowmate-btn")
    tag = f"{w}x{h}"
    ck.ok(btn is not None, f"{tag} 손잡이가 보인다")
    if btn:
        ck.ok(btn["b"] <= bar["t"] + 0.5, f"{tag} 손잡이가 재생 막대를 가리지 않는다 (손잡이 아래 {btn['b']:.0f} ≤ 막대 위 {bar['t']:.0f})")
        ck.ok(btn["t"] >= 0 and btn["r"] <= w + 0.5, f"{tag} 손잡이가 화면 안에 있다")
        room = (bar["t"] - 13) - (prof["b"] + 10) >= 96 or (prof["t"] - 10 - 96) >= 40
        if room:
            ck.ok(btn["b"] <= prof["t"] or btn["t"] >= prof["b"], f"{tag} 자리가 있어 교수님 영상을 가리지 않는다")
    page.screenshot(path=str(out / f"layout_{tag}_button.png"))
    if open_panel and btn:
        page.mouse.move(btn["l"] + btn["w"] / 2, btn["t"] + btn["h"] / 2)
        page.mouse.click(btn["l"] + btn["w"] / 2, btn["t"] + btn["h"] / 2)
        page.wait_for_selector(".snowmate-frame.open", timeout=10000)
        page.wait_for_timeout(1200)
        fr = rect(page, ".snowmate-frame.open")
        ck.ok(fr is not None and fr["b"] <= bar["t"] + 0.5, f"{tag} 질문창이 재생 막대를 가리지 않는다 (질문창 아래 {fr['b']:.0f} ≤ 막대 위 {bar['t']:.0f})")
        ck.ok(fr["l"] >= -0.5 and fr["t"] >= -0.5 and fr["r"] <= w + 0.5, f"{tag} 질문창이 화면 안에 있다 ({fr['w']:.0f}x{fr['h']:.0f})")
        page.screenshot(path=str(out / f"layout_{tag}_panel.png"))


def single_player_check(page, out: Path, ck: Checks):
    """화면 녹화 강의(영상 하나, 파일 이름이 main/sub가 아님)에서도 손잡이가 뜨는가: 알고리즘 강의에서 실제로 안 떴던 문제."""
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}?single=1")
    dismiss_start(page)
    try:
        page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=20000)
    except Exception:
        ck.ok(False, "화면 녹화 강의(screen.mp4)에서 손잡이가 안 뜬다")
        return
    btn, bar = rect(page, ".snowmate-btn"), rect(page, ".vc-pctrl-container")
    ck.ok(btn is not None and btn["b"] <= bar["t"] + 0.5 and btn["r"] <= 1366.5, "화면 녹화 강의(screen.mp4)에서도 손잡이가 뜨고 재생 막대를 가리지 않는다")
    page.screenshot(path=str(out / "single_player_button.png"))


def recap_check(page, out: Path, ck: Checks):
    """지난 강의 돌아보기: 영상 맨 앞에서 끝의 단원 정리 제안과 같은 모양(오른쪽 아래 마스코트 + 말풍선 + 단추)으로 제안 → 단추를 누르면 질문창 시트(여러 학생이 물은 주제만) → 주제를 누르면 그 질문을 묻는다."""
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    try:
        page.wait_for_selector(".snowmate-tools.open.corner", timeout=20000)
        f = tools_frame(page)
        f.wait_for_selector("#card.end .end-btn", timeout=10000)
    except Exception:
        ck.ok(False, "영상 맨 앞에 지난 강의 돌아보기 제안이 뜬다")
        return
    say, sub, btn_t = f.inner_text(".end-say"), f.inner_text(".end-sub"), f.inner_text(".end-btn")
    ck.ok(btn_t == "복습하기" and sub == "지난 강의 복습할까요?", f"끝의 단원 정리 제안과 같은 모양으로 지난 강의 복습을 제안한다 ({say} / {sub} / [{btn_t}])")
    card, bar = rect(page, ".snowmate-tools.open"), rect(page, ".vc-pctrl-container")
    ck.ok(card and card["b"] <= bar["t"] + 0.5 and card["r"] <= 1366.5, "제안이 재생 막대를 가리지 않고 화면 안에 있다")
    page.wait_for_timeout(1200)
    page.screenshot(path=str(out / "recap_offer.png"))
    f.click(".end-btn")
    page.wait_for_selector(".snowmate-frame.open", timeout=10000)
    ck.ok(page.query_selector(".snowmate-tools.open") is None, "단추를 누르면 제안이 닫히고 질문창이 열린다")
    pf = panel_frame(page)
    pf.wait_for_function("() => !document.getElementById('sheet').hidden && document.querySelectorAll('#sheetBody .fq').length > 0", timeout=15000)
    title = pf.inner_text("#sheetTitle"); rows = pf.locator("#sheetBody .fq").all_inner_texts()
    subs = pf.locator("#sheetBody .rc-sub").all_inner_texts()
    ck.ok(title == "복습" and any(t.endswith("많이 나온 질문") and not t.startswith("지난 강의") for t in subs) and len(rows) == 2 and RECAP_Q in rows[0] and not any("한 명만" in r for r in rows),
          f"「복습」 시트에 (어느 강의) 많이 나온 질문, 여러 학생이 물은 주제만 보인다 ({title}, {subs}, {len(rows)}개)")
    page.wait_for_timeout(400)
    page.screenshot(path=str(out / "recap_sheet.png"))
    pf.click("#sheetBody .fq-q")
    pf.wait_for_function("q => document.getElementById('sheet').hidden && [...document.querySelectorAll('.msg.me')].some(m => m.textContent.includes(q))", arg=RECAP_Q, timeout=10000)
    ck.ok(True, "주제를 누르면 시트가 닫히고 그 질문을 묻는다")
    pf.click("#sup"); page.wait_for_timeout(300)                                     # 머리글 복습 아이콘으로 다시 연다 (11/27: 돌아갈 길이 없었다)
    ck.ok(pf.evaluate("!document.getElementById('sheet').hidden") and pf.inner_text("#sheetTitle") == "복습", "질문한 뒤에도 머리글 복습 아이콘으로 복습 시트를 다시 연다")
    pf.click("#sheetBack"); page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")                                    # 한 번 연 복습은 그 강의에서 다시 띄우지 않는다
    try:
        page.wait_for_selector(".snowmate-tools.open.corner", timeout=16000)
        again = True
    except Exception:
        again = False
    ck.ok(again, "복습 제안은 그 강의를 다시 열면 또 뜬다 (11/27: 시연용이라 매번)")
    forget_review(page)
    # 영상 앞부분을 지나면 제안이 닫히고, 앞부분이 아니면 뜨지 않는다
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    page.wait_for_selector(".snowmate-tools.open.corner", timeout=20000)
    page.evaluate("() => document.querySelectorAll('video').forEach(v => { v.currentTime = 45; })")
    page.wait_for_timeout(3000)
    ck.ok(page.query_selector(".snowmate-tools.open") is None, "영상 앞부분을 지나면 제안이 저절로 닫힌다")


def supplement_flow_check(ctx, out: Path, ck: Checks):
    """보충 자료(ADR-0043·0044): 교수자 화면에서 교수 마스코트의 「… 보충 자료를 만들어 볼까요?」 → [만들기] → 초안(실제 모델 한 번, 근거 달림) → 올리기 → 다음 강의를 여는 학생에게 「지난 강의 보충 자료가 올라왔어요」 → 시트."""
    dp = ctx.new_page()
    dp.set_viewport_size({"width": 1280, "height": 900})
    dp.route("**/insights?*", lambda r: r.abort())                                   # 리포트를 못 불러오면 마스코트와 「다시 시도」가 나오고, 누르면 다시 불러온다
    dp.goto(f"http://127.0.0.1:{PORT_SERVER}/dashboard?video_id={PREV}")
    try:
        dp.wait_for_selector(".blank .btn", timeout=20000); fail_ok = dp.locator(".blank .blank-face").count() >= 1 and "다시 시도" in dp.inner_text(".blank .btn")
    except Exception:
        fail_ok = False
    dp.unroute("**/insights?*")
    if fail_ok:
        dp.locator(".blank .btn", has_text="다시 시도").first.click()
    ck.ok(fail_ok, "리포트를 못 불러오면 빨간 줄 대신 마스코트와 「다시 시도」가 나온다")
    try:
        dp.wait_for_selector(".sg .sg-go", timeout=30000)
        say = dp.inner_text(".sg .sg-say")
        ck.ok(say.startswith("학생들이 「") and say.endswith("관련 보충 자료를 만들어 볼까요?") and dp.locator(".sg .sg-mascot").count() == 1 and dp.locator(".sp-open").count() == 0,
              f"교수 마스코트가 많이 나온 주제의 보충 자료를 제안한다 (카드 머리에 보충 자료 단추 없음) ({say})")
        dp.screenshot(path=str(out / "supplement_suggest.png"))
    except Exception:
        ck.ok(False, "교수자 화면에 교수 마스코트의 보충 자료 제안이 뜬다")
        dp.close(); return
    dp.click(".sg .sg-go")
    try:                                                                            # 1단계: 주제를 고르고 「초안 만들기」를 눌러야 초안을 쓴다 (피드백 7차: 주제를 바꿀 때마다 크레딧이 들지 않게)
        dp.wait_for_selector(".sheet .sp-pick .sp-tchip.on", timeout=10000)
        ck.ok(dp.locator(".sheet .sp-stage").count() == 0 and dp.locator(".sheet .sp-foot .btn.primary", has_text="초안 만들기").count() == 1,
              f"[만들기]를 누르면 먼저 다룰 주제를 고른다 (제안한 주제 {dp.locator('.sheet .sp-pick .sp-tchip.on').count()}개가 골라져 있고, 아직 초안은 없다)")
        dp.click(".sheet .sp-foot .btn.primary")
    except Exception:
        ck.ok(False, "[만들기]를 누르면 주제를 고르는 단계가 나온다")
        dp.close(); return
    try:
        dp.wait_for_selector(".sheet .sp-hit[data-kind=point]", timeout=120000)          # 미리 보기 위에 누를 자리가 생기면 초안이 그려진 것
    except Exception:
        ck.ok(False, f"「보충 자료」를 누르면 초안이 나온다 ({dp.inner_text('.sheet') if dp.query_selector('.sheet') else '시트 없음'})")
        dp.close(); return
    pts = [h.get_attribute("data-src") or "" for h in dp.locator(".sheet .sp-hit[data-kind=point]").all()]
    ck.ok(len(pts) >= 1 and any(pts), f"초안은 항목마다 근거(쪽·시점)가 달린다 ({len(pts)}개: {pts[:3]})")
    first_src = dp.locator(".sheet .sp-hit[data-kind=point][data-src]").first
    if first_src.count():
        first_src.hover(); dp.wait_for_timeout(300)
        ck.ok(dp.locator(".sheet .sp-src-tip").count() == 1 and "근거" in dp.locator(".sheet .sp-src-tip").inner_text(), "항목에 마우스를 올리면 근거 말풍선이 뜬다 (11/28)")
        tb = dp.locator(".sheet .sp-src-tip").bounding_box()
        dp.mouse.move(tb["x"] + 40, tb["y"] + tb["height"] / 2, steps=10); dp.wait_for_timeout(200)          # 항목 밖을 지나 말풍선으로
        kept = dp.locator(".sheet .sp-src-tip .sp-chip").count() > 0
        if kept:
            dp.locator(".sheet .sp-src-tip .sp-chip").first.click()
            try:
                dp.wait_for_selector(".sp-ev img, .sp-ev-text", timeout=15000); opened = True
            except Exception:
                opened = False
            ck.ok(opened, "말풍선으로 마우스를 옮겨도 남아 있고, 알약을 누르면 그 근거가 열린다 (강좌 페이지 밖에서는 근거 창, 11/28)")
            dp.locator(".sheet-x").last.click(); dp.wait_for_timeout(300)
        else:
            ck.ok(False, "말풍선으로 마우스를 옮기는 사이 말풍선이 사라졌다")
        dp.mouse.move(2, 2)
    dp.locator(".sheet .sp-hit[data-kind=title]").first.click()                     # 미리 보기의 글을 누르면 그 자리에서 고친다
    dp.wait_for_timeout(300)
    ck.ok(dp.locator(".sheet .sp-inl .sp-inl-text").count() == 1, "미리 보기의 제목을 누르면 그 자리에서 바로 고친다 (11/28: 칸을 따로 띄우지 않는다)")
    dp.keyboard.press("Control+Enter"); dp.wait_for_timeout(300)
    try:
        dp.wait_for_function("() => (document.querySelector('.sp-stage img') || {}).src && document.querySelector('.sp-stage img').src.startsWith('data:image')", timeout=30000)
        ck.ok(True, "초안 옆에 강의자료 스타일의 PDF 미리 보기가 나온다")
    except Exception:
        ck.ok(False, "초안 옆에 PDF 미리 보기가 나온다")
    dp.wait_for_timeout(500)
    dp.screenshot(path=str(out / "supplement_draft.png"))
    dp.wait_for_selector(".sheet .sp-hit[data-kind=point]", timeout=30000)
    blocking = dp.locator(".sheet .sp-hit.flag-unsupported").count()                 # 「근거에서 확인되지 않음」만 올리기를 막는다 (「일부만」은 경고만, ADR-0045)
    if blocking:
        dp.evaluate("document.querySelector('.sp-status').textContent = ''")
        dp.click(".sheet .btn.primary"); dp.wait_for_timeout(300)
        held = "확인이 필요한" in dp.inner_text(".sp-status")
        for _ in range(12):
            hit = dp.locator(".sheet .sp-hit.flag-unsupported").first
            if not hit.count():
                break
            hit.click(); dp.wait_for_timeout(200); dp.keyboard.press("Control+Enter"); dp.wait_for_timeout(200)          # 그 자리에서 고치기를 적용하면 확인한 것
        ck.ok(held and dp.locator(".sheet .sp-hit.flag-unsupported").count() == 0, f"근거에서 확인되지 않은 항목({blocking}개)이 있으면 올리기가 막히고, 확인하면 경고가 사라진다")
    dp.click(".sheet-head .h2"); dp.keyboard.press("Escape"); dp.wait_for_timeout(300)          # 올리지 않은 초안: 닫기 전에 한 번 묻는다
    asked = dp.locator(".sheet .sheet-ask").count() == 1 and dp.locator(".sheet-back").count() == 1
    dp.locator(".sheet .sheet-ask .btn", has_text="계속 고치기").click(); dp.wait_for_timeout(200)
    ck.ok(asked and dp.locator(".sheet .sheet-ask").count() == 0 and dp.locator(".sheet .sp-stage").count() == 1, "올리지 않은 초안이 있으면 닫기 전에 한 번 묻고, 「계속 고치기」면 그대로 남는다")
    dp.evaluate("document.querySelector('.sp-status').textContent = ''")              # 앞선 「업로드했습니다」를 이번 올리기 결과로 착각하지 않게
    dp.click(".sheet .btn.primary")
    dp.wait_for_timeout(500)
    if dp.locator(".sp-status button").count():                                     # 미리 보기에 자리가 없는 항목이 판정에 걸렸다: 상태 줄의 [확인]으로 확인하고 다시 올린다
        ck.ok("확인이 필요한" in dp.inner_text(".sp-status"), f"미리 보기에 자리가 없는 확인 필요 항목은 상태 줄에 이름과 [확인]이 뜬다 ({dp.inner_text('.sp-status')!r})")
        dp.click(".sp-status button"); dp.wait_for_timeout(300)
        dp.click(".sheet .btn.primary")
    try:
        dp.wait_for_function("() => [...document.querySelectorAll('.flash')].some((f) => f.textContent.includes('올렸습니다'))", timeout=30000)          # 올리면 시트를 닫고 알림 (11/27)
    except Exception:
        dp.screenshot(path=str(out / "supplement_upload_stuck.png"))
        ck.ok(False, f"「업로드」가 올라가지 않았다 (상태: {dp.inner_text('.sp-status')!r}, 확인 필요 {dp.locator('.sheet .sp-hit.flag-unsupported').count()}, 열린 칸 {dp.locator('.sheet .sp-pop, .sheet .sp-inl').count()})")
        dp.close(); return
    first = say.split("」")[0]
    dp.wait_for_function("!document.querySelector('.sheet-back')", timeout=5000)
    later_say = dp.inner_text(".sg .sg-say") if dp.locator(".sg").count() else ""
    dp.click(".sg .sg-edit"); dp.wait_for_selector(".sheet .sp-img", timeout=60000)          # 「고치기」로 다시 연다
    foot_ok = dp.locator('.sheet .sp-foot .btn.named[aria-label="삭제"]').is_visible() and dp.locator(".sheet .sp-foot .btn", has_text="PDF 받기").count() == 0 and dp.inner_text(".sheet .btn.primary").strip() == "다시 업로드"
    ck.ok(foot_ok and first not in later_say and later_say.endswith("보충 자료를 학생들에게 올렸습니다.") and dp.locator(".sg .sg-open", has_text="분석 보기").count() == 1,
          f"「업로드」를 누르면 시트가 닫히고 알림이 뜬다. 「고치기」로 다시 열면 아래 줄에 이름이 붙은 「삭제」 단추가 있고 PDF 받기는 없다, 마스코트 자리는 「분석 보기」 ({later_say})")
    dp.keyboard.press("Escape"); dp.wait_for_function("!document.querySelector('.sheet-back')", timeout=5000)          # 시트를 닫고 마스코트 말풍선의 「분석 보기」를 누른다
    dp.click(".sg .sg-open"); dp.wait_for_selector(".sheet .mx-strip", timeout=10000)
    ck.ok(dp.locator(".sheet .mx-strip .stat").count() == 3 and dp.locator(".sheet .mx-foot .btn", has_text="자료 열기").count() == 1, "「분석 보기」는 오른쪽 서랍에 본 학생·북마크·관련 질문과 「자료 열기」를 연다")
    dp.keyboard.press("Escape"); dp.wait_for_timeout(200)
    dp.close()
    items = http("GET", f"/supplements?video_id={PREV}")["items"]
    pdf = urllib.request.urlopen(f"http://127.0.0.1:{PORT_SERVER}/supplement/{items[0]['id']}.pdf", timeout=20).read() if items else b""
    ck.ok(pdf[:4] == b"%PDF" and items[0]["pages"] >= 1, f"올린 보충 자료는 PDF로 받을 수 있다 ({len(pdf) // 1024}KB, {items[0]['pages'] if items else 0}쪽)")
    # 학생의 「내 학습 기록」 → 보충 자료 (ADR-0047): 이 강좌에 올라온 것(주차), 북마크하면 위에 모이고 서버는 수만 센다, PDF 받기. 주차 칸에는 넣지 않는다
    cp = ctx.new_page()
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1")
    R = "document.getElementById('snowmate-mylog').shadowRoot"
    try:
        cp.wait_for_selector("#snowmate-mylog-entry", timeout=20000)
        cp.wait_for_timeout(1500)
        ck.ok(cp.locator("li[data-sm-sup]").count() == 0, "보충 자료는 강좌 페이지 주차 칸에 넣지 않는다 (교수님 파일과 헷갈리지 않게)")
        cp.evaluate("document.getElementById('snowmate-mylog-entry').click()")
        cp.wait_for_function(f"document.getElementById('snowmate-mylog') && [...{R}.querySelectorAll('.seg button')].some((b) => b.textContent.startsWith('보충 자료'))", timeout=15000)
        cp.evaluate(f"[...{R}.querySelectorAll('.seg button')].find((b) => b.textContent.startsWith('보충 자료')).click()")
        cp.wait_for_function(f"({R}.querySelector('.ml-empty') || {{}}).textContent && {R}.querySelector('.ml-empty').textContent.includes('보충 자료')", timeout=15000)
        ck.ok("북마크한 보충 자료가 없어요" in cp.evaluate(f"{R}.querySelector('.ml-empty').textContent"), "내 학습 기록의 보충 자료 탭은 북마크한 것만 모은다 (피드백 7차: 아직 없으면 빈 안내)")
        ctx.service_workers[0].evaluate(f"markSupplement({items[0]['id']}, true)")          # 크게 보기·복습 시트의 북마크와 같은 길 (저장 + 서버에 수만)
        cp.wait_for_function(f"{R}.querySelector('.spl-card .spl-thumb img')", timeout=15000)
        row = cp.evaluate(f"[{R}.querySelector('.spl-card .spl-title').textContent, {R}.querySelector('.spl-card .spl-week').textContent]")
        ck.ok(bool(items) and row[0] == items[0]["title"] and row[1].endswith("주차"), f"북마크한 보충 자료가 첫 쪽 그림 카드로, 주차와 함께 보인다 ({row})")
        ck.ok(cp.evaluate(f"{R}.querySelectorAll('.spl-act[aria-label=\"북마크\"]').length") == 0 and cp.evaluate(f"{R}.querySelectorAll('.spl-act[aria-label=\"내 기록에서 빼기\"]').length") == 1,
              "카드에는 북마크 아이콘 대신 PDF 받기·빼기만 있다 (피드백 7차)")
        saves = 0
        for _ in range(20):
            got = http("GET", f"/supplements?video_id={PREV}")["items"]
            saves = got[0].get("saves", 0) if got else 0
            if saves:
                break
            time.sleep(0.25)
        ck.ok(saves == 1, f"북마크하면 교수자 쪽에는 수만 간다 ({saves}명)")
        cp.wait_for_timeout(400)
        cp.screenshot(path=str(out / "supplement_mylog.png"))
        opened = []
        ctx.on("page", lambda pg: opened.append(pg))                     # 헤드리스는 PDF 탭을 곧 내려받기로 바꿔 닫으므로, 새 탭이 생겼는지와 그 주소로 본다
        cp.evaluate(f"{R}.querySelector('.spl-card .spl-act[aria-label=\"PDF 받기\"]').click()")
        cp.wait_for_timeout(2500)
        urls = [pg.url for pg in opened]
        ck.ok(any("/supplement/" in u and u.endswith(".pdf") for u in urls) or (bool(opened) and all(u in ("", "about:blank") for u in urls)), f"내 학습 기록에서 보충 자료 PDF를 받는다 ({urls[:1]})")
        for pg in ctx.pages:
            if "/supplement/" in pg.url:
                pg.close()
    except Exception as e:
        ck.ok(False, f"내 학습 기록에 보충 자료가 보인다 ({str(e)[:80]})")
    cp.close()
    ctx.service_workers[0].evaluate(f"chrome.storage.local.set({{ snowmateReviewed: {{ '{VIDEO}': Date.now() }} }})")          # 이 강의의 복습을 이미 연 학생이어도
    page = ctx.new_page()
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")                                    # 그 뒤에 올라온 보충 자료를 아직 안 열었으면 한 번 더 제안한다
    try:
        page.wait_for_selector(".snowmate-tools.open.corner", timeout=20000)
        f = tools_frame(page)
        f.wait_for_selector("#card.end .end-btn", timeout=10000)
    except Exception:
        ck.ok(False, "올린 뒤 다음 강의에서 보충 자료 제안이 뜬다")
        return
    say, sub, btn_t = f.inner_text(".end-say"), f.inner_text(".end-sub"), f.inner_text(".end-btn")
    ck.ok(say == "지난 강의 보충 자료가 올라왔어요!" and sub == "복습해 볼까요?" and btn_t == "복습하기", f"새 보충 자료가 올라오면 그 소식으로 한 번 더 제안한다 ({say} / {sub} / [{btn_t}])")
    f.click(".end-btn")
    pf = panel_frame(page)
    pf.wait_for_function("() => !document.getElementById('sheet').hidden && document.querySelector('#sheetBody .sp-card .sp-thumb img')", timeout=15000)
    title, cards, qs = pf.inner_text("#sheetTitle"), pf.locator("#sheetBody .sp-card").count(), pf.locator("#sheetBody .fq").count()
    subs = pf.locator("#sheetBody .rc-sub").all_inner_texts()
    ck.ok(title == "복습" and len(subs) == 2 and subs[0].endswith(" 보충 자료") and subs[1].endswith(" 많이 나온 질문") and not subs[0].startswith("지난 강의") and cards == 1 and qs == 2, f"「복습」 시트에 (어느 강의) 보충 자료 첫 쪽과 많이 나온 질문이 보인다 ({title}, {subs}, 자료 {cards}, 질문 {qs})")
    marked = pf.locator('#sheetBody .sp-card .sp-act[aria-label="북마크"][aria-pressed="true"]').count()
    ck.ok(marked == 1 and pf.locator('#sheetBody .sp-card .sp-act[aria-label="PDF 받기"]').count() == 1, f"시트의 보충 자료에 북마크(내 학습 기록에서 한 것이 켜져 있음)와 PDF 받기가 있다 (켜짐 {marked})")
    # 보충 자료의 항목이 그 주제의 질문 아래에 이어진다 (11/30): 초안이 항목마다 적은 「답한 질문」을 올릴 때 저장하고, 복습이 질문 아래에 그 항목을 보인다
    linked = [i for i in http("GET", f"/lecture/{VIDEO}/recap").get("items", []) if (i.get("sup") or {}).get("points")]
    rows = pf.evaluate("""[...document.querySelectorAll('#sheetBody .fq')].map((b) => { const s = b.querySelector('.fq-sup');
        return s ? { q: b.querySelector('.rc-q').textContent, tag: s.querySelector('.fq-sup-tag').textContent, texts: [...s.querySelectorAll('.fq-sup-t')].map((t) => t.textContent) } : null; }).filter(Boolean)""")
    ck.ok(len(linked) >= 1 and [r["q"] for r in rows] == [i["q"] for i in linked] and all(r["tag"] == "보충 자료" and r["texts"] == i["sup"]["points"] and 1 <= len(r["texts"]) <= 2 for r, i in zip(rows, linked)),
          f"복습 시트의 질문 아래에 그 질문에 답하는 보충 자료 항목이 이어진다 (이어진 질문 {len(linked)}개, 화면 {len(rows)}개, {(rows[0]['texts'][0][:30] if rows else '')!r})")
    page.wait_for_timeout(600)
    page.screenshot(path=str(out / "supplement_sheet.png"))
    pf.click("#sheetBody .sp-card .sp-thumb")
    try:
        page.wait_for_selector(".snowmate-viewer .sv-img[src]", timeout=10000)
        playing = page.evaluate("() => [...document.querySelectorAll('video')].some(v => !v.paused)")
        ck.ok(not playing, "크게 보기를 여는 동안 영상이 멈춰 있다")
        ck.ok(page.inner_text(".snowmate-viewer .sv-title").startswith("보충 자료 1"), f"누르면 크게 보기로 넘겨 본다 ({page.inner_text('.snowmate-viewer .sv-title')})")
        ck.ok(page.locator('.snowmate-viewer .sv-acts [aria-label="북마크"].on').count() == 1 and page.locator('.snowmate-viewer .sv-acts [aria-label="PDF 받기"]').count() == 1, "크게 보기에도 북마크(켜짐)와 PDF 받기가 있다")
        page.wait_for_timeout(500)
        page.screenshot(path=str(out / "supplement_viewer.png"))
    except Exception:
        ck.ok(False, "보충 자료를 누르면 크게 보기가 열린다")
    page.close()
    sw = ctx.service_workers[0]                                                    # 복습을 열 때 그때 보인 보충 자료도 기억한다: 자료를 안 열고 닫았어도 다시 띄우지 않는다
    rv = sw.evaluate("chrome.storage.local.get(['snowmateSupSeen']).then((v) => [[], v.snowmateSupSeen || []])")
    sw.evaluate("chrome.storage.local.set({ snowmateSupSeen: [] })")
    page = ctx.new_page()
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    try:
        page.wait_for_selector(".snowmate-tools.open.corner", timeout=12000)
        again = True
    except Exception:
        again = False
    ck.ok(again, f"복습 제안은 같은 강의를 다시 열면 또 뜬다 (다시 뜸 {again})")
    page.close()
    sw.evaluate(f"chrome.storage.local.set({{ snowmateSupSeen: {rv[1]!r} }})".replace("'", '"'))
    views = 0                                                                     # 학생이 연 수는 교수자 화면에 이름 없이 수로만 (같은 설치는 한 번)
    for _ in range(20):
        items = http("GET", f"/supplements?video_id={PREV}")["items"]
        views = items[0].get("views", 0) if items else 0
        if views:
            break
        time.sleep(0.25)
    ck.ok(views >= 1, f"학생이 보충 자료를 열면 이름 없이 수로만 센다 ({views}명, 그 강의 리포트의 「분석 보기」에 보인다)")
    dp = ctx.new_page()                                                            # 보충 자료를 만든 강의의 리포트: 머리에 넷째 칸은 없고(피드백 4차), 마스코트의 「분석 보기」에 본 학생 · 북마크 · 관련 질문
    dp.goto(f"http://127.0.0.1:{PORT_SERVER}/dashboard?video_id={PREV}")
    try:
        dp.wait_for_selector(".sg .sg-open", timeout=30000)
        dp.click(".sg .sg-open"); dp.wait_for_selector(".sheet .mx-strip", timeout=10000)
        four = [t.split("\n")[-1] for t in dp.locator(".sheet .mx-strip .stat").all_inner_texts()]
    except Exception:
        four = []
    ck.ok(dp.locator(".sup-stat").count() == 0 and len(four) == 3 and four[0].startswith(str(views)) and four[1].startswith("1"), f"리포트 머리에 보충 자료 칸은 없고, 「분석 보기」에 본 학생과 북마크가 보인다 ({four})")
    dp.screenshot(path=str(out / "supplement_four.png"))
    dp.goto(f"http://127.0.0.1:{PORT_SERVER}/dashboard?video_id={VIDEO}")
    dp.wait_for_selector(".strip", timeout=30000); dp.wait_for_timeout(2000)
    ck.ok(dp.locator(".sup-stat").count() == 0, "다음 강의의 리포트에는 「지난 강의 보충 자료」 칸이 없다")
    dp.close()
    # 질문창 머리의 복습 아이콘 (11/27): 이 강의 보충 자료, 지난 강의 보충 자료, 많이 나온 질문을 한 시트에
    for vid, want in ((PREV, True), (VIDEO, False)):
        page = ctx.new_page(); page.set_viewport_size({"width": 1366, "height": 768})
        page.goto(f"https://{HOSTS[0]}/em/{vid}")
        dismiss_start(page, 12000)
        page.wait_for_function("[...document.querySelectorAll('video')].some(v => v.currentTime > 1)", timeout=20000)
        page.wait_for_timeout(2500)                                                # 돌아보기 응답(이 강의 보충 자료 포함)이 온 뒤에
        b = page.evaluate("() => { const r = document.querySelector('.snowmate-btn').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
        page.mouse.move(*b); page.wait_for_timeout(300); page.click(".snowmate-btn")
        pf = panel_frame(page)
        pf.wait_for_selector("#close", timeout=10000); page.wait_for_timeout(800)
        shown = pf.locator("#sup:not([hidden])").count() == 1
        if want:
            ck.ok(shown, "보충 자료를 만든 강의의 질문창 머리에 복습 아이콘이 있다")
            if shown:
                pf.click("#sup")
                try:
                    pf.wait_for_selector("#sheet:not([hidden]) #sheetBody .sp-card", timeout=5000)          # 먼저 질문창 위에 카드 (11/27), 그림을 누르면 크게 보기
                    ck.ok(pf.inner_text("#sheetTitle") == "복습" and "이 강의 보충 자료" in pf.locator("#sheetBody .rc-sub").all_inner_texts() and pf.locator("#sheetBody .sp-act").count() >= 1, "아이콘을 누르면 질문창 위에 보충 자료 카드(북마크·PDF)가 뜬다")
                    pf.click("#sheetBody .sp-thumb")
                    page.wait_for_selector(".snowmate-viewer .sv-img[src]", timeout=10000)
                    ck.ok(page.inner_text(".snowmate-viewer .sv-title").startswith("보충 자료"), "아이콘을 누르면 그 보충 자료를 크게 본다")
                    ck.ok(page.locator(".snowmate-viewer .sv-ask").count() == 0, "크게 보기에는 질문 마스코트가 없다 (11/27: 질문창이 너무 많았다)")
                    page.screenshot(path=str(out / "supplement_viewer.png"))
                except Exception as e:
                    ck.ok(False, f"아이콘을 누르면 보충 자료 카드, 그림을 누르면 크게 본다 ({str(e)[:80]})")
            page.screenshot(path=str(out / "supplement_faq_icon.png"))
        else:
            subs = []
            if shown:
                pf.click("#sup"); pf.wait_for_selector("#sheet:not([hidden])", timeout=5000)
                subs = pf.locator("#sheetBody .rc-sub").all_inner_texts()
            ck.ok(shown and "이 강의 보충 자료" not in subs and any(t.endswith("보충 자료") for t in subs), f"다음 강의의 복습 아이콘에는 지난 강의 보충 자료가 지난 강의 이름으로 들어 있다 ({subs})")
        page.close()
    # 강좌 홈 목록: 보충 자료를 만든 강의 줄에 작은 교수 마스코트와 「보충 자료」, 아직 안 열었으면 파란 점, 누르면 이 자리에서 크게 보기 (11/26)
    ctx.service_workers[0].evaluate("chrome.storage.local.remove('snowmateSupSeen')")
    cp = ctx.new_page(); cp.set_viewport_size({"width": 1280, "height": 900})
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1")
    try:
        cp.wait_for_selector("#module-122 .snowmate-sup", timeout=20000)
        dot = cp.locator("#module-122 .snowmate-sup .sm-dot").count()
        other = cp.locator("#module-123 .snowmate-sup").count()
        ck.ok(dot == 1 and other == 0 and cp.inner_text("#module-122 .snowmate-sup").strip() == "보충", f"강좌 홈 목록의 그 강의 줄에만 마스코트 「보충」 알약이 붙고, 안 연 학생에게는 파란 점 (점 {dot}, 다른 강의 {other})")
        cp.wait_for_timeout(400)
        cp.locator("#module-122").screenshot(path=str(out / "supplement_home_mark.png"))
        cp.click("#module-122 .snowmate-sup")
        cp.wait_for_selector(".snowmate-viewer .sv-img[src]", timeout=10000)
        ck.ok("/course/view.php" in cp.url, "표시를 누르면 영상으로 가지 않고 강좌 홈에서 크게 보기로 연다")
        ck.ok(cp.locator(".snowmate-viewer .sv-ask").count() == 0, "강좌 홈의 크게 보기에도 질문 마스코트가 없다")
        cp.screenshot(path=str(out / "supplement_home_viewer.png"))
        cp.keyboard.press("Escape")
        cp.wait_for_function("!document.querySelector('#module-122 .snowmate-sup .sm-dot')", timeout=5000)
        ck.ok(True, "한 번 열면 파란 점이 사라진다")
    except Exception as e:
        ck.ok(False, f"강좌 홈 목록의 보충 자료 표시 ({str(e)[:80]})")
    cp.close()


def panel_frame(page):
    for _ in range(40):
        for f in page.frames:
            if f.url.startswith("chrome-extension://") and f.url.endswith("panel.html") or "panel.html" in f.url:
                return f
        page.wait_for_timeout(250)
    raise RuntimeError("질문창 프레임을 못 찾았어요")


def tools_frame(page):
    for _ in range(60):
        for fr in page.frames:
            if "tools.html" in fr.url:
                return fr
        page.wait_for_timeout(250)
    raise RuntimeError("학습 도구 프레임을 못 찾았어요")


def dock_click(page, k):
    """손잡이 위의 작은 단추(search·mark·end)를 누른다: 손잡이처럼 마우스를 움직일 때만 나타나므로 먼저 손잡이 쪽으로 움직인다."""
    b = rect(page, ".snowmate-btn")
    if b:
        page.mouse.move(b["l"] + b["w"] / 2, b["t"] + b["h"] / 2)
    page.wait_for_selector(".snowmate-chapter:not([hidden])", timeout=20000)                 # 챕터 이름 앞의 돋보기 단추 하나가 검색·챕터 패널의 입구다
    page.click(".snowmate-chapter")



def ask(page, text):
    f = panel_frame(page)
    f.wait_for_selector("#input", timeout=10000)
    f.fill("#input", text)
    f.press("#input", "Enter")
    return f


def reply_to(page, q, timeout=120000):
    """질문하고, 새 답이 완성될 때까지(입력 중 표시가 사라질 때까지) 기다린 뒤 (프레임, 그 답의 글)을 돌려준다."""
    f = panel_frame(page)
    n = f.locator(".msg.bot").count()
    f = ask(page, q)
    f.wait_for_function("n => document.querySelectorAll('.msg.bot').length > n && !document.querySelector('.typing')", arg=n, timeout=timeout)
    prev, same = None, 0                                  # 답이 흘러 들어오는 동안(미리 보기)이 아니라 끝난 모습을 읽는다: 글이 2초 동안 안 바뀔 때까지
    for _ in range(60):
        cur = f.locator(".msg.bot").last.inner_html()
        same = same + 1 if (cur == prev and "typing" not in cur) else 0          # 입력 중 표시는 아직 답이 아니다 (다시 시도하느라 글이 지워졌다 다시 쓰이는 사이)
        if same >= 4:
            break
        prev = cur
        page.wait_for_timeout(500)
    return f, f.locator(".msg.bot").last.inner_text()


def flow_check(page, ctx, out: Path, ck: Checks):
    logs = []
    page.on("console", lambda m: logs.append(m.text))
    page.on("pageerror", lambda e: logs.append("pageerror: " + str(e)))
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    dismiss_start(page)
    for _ in range(3):                                                            # 시작 제안이 늦게 뜨면 손잡이가 다시 숨는다: 떠 있으면 닫고 다시 기다린다
        try:
            page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=15000)
            break
        except Exception:
            dismiss_start(page, wait_ms=3000)
    # 확인 퀴즈와 먼저 알면 좋은 개념은 11/25에 뺐다: 영상을 시작해도 말풍선이 뜨지 않는다
    page.wait_for_timeout(4000)
    ck.ok(page.locator(".snowmate-hint").count() == 0, "영상 시작 때 먼저 알면 좋은 개념 말풍선이 뜨지 않는다 (11/25에 뺌)")
    btn = rect(page, ".snowmate-btn")
    page.mouse.move(btn["l"] + 10, btn["t"] + 10); page.mouse.click(btn["l"] + btn["w"] / 2, btn["t"] + btn["h"] / 2)
    page.wait_for_selector(".snowmate-frame.open")
    f = ask(page, "재귀 함수가 뭐예요?")
    f.wait_for_selector(".msg.bot .sources", timeout=120000)
    ans = f.inner_text(".msg.bot .text")
    ck.ok(len(ans) > 10 and "재귀" in ans, f"질문 → 답이 온다: {ans[:50]!r}")
    chips = f.locator(".msg.bot .chip").all_inner_texts()
    ck.ok(len(chips) >= 1, f"근거 칩이 붙는다: {chips}")
    page.screenshot(path=str(out / "flow_answer.png"))
    slide_chip = f.locator(".msg.bot .chip-slide")
    # 어떤 쪽을 인용할지는 모델이 정하므로, 쪽 근거가 붙을 때까지 슬라이드에 있는 내용으로 몇 번 더 묻는다 (최대 3번)
    for q in ("하노이 탑 점화식 T(n)은 뭐예요?", "베이스 케이스 정의가 슬라이드에 뭐라고 적혀 있어요?", "팩토리얼 식이 어떻게 돼요?"):
        if slide_chip.count():
            break
        f, _ = reply_to(page, q)                      # 답이 끝날 때까지 기다린다 (첫 답의 근거로 이미 채워진 선택자를 기다리면 답하는 중에 다음 질문을 보내 버려 그 질문이 묻히고 뒤 단계가 멈췄다)
        slide_chip = f.locator(".msg.bot .chip-slide")
    if slide_chip.count():
        slide_chip.first.click()
        f.wait_for_selector(".slide img.zoomable", timeout=15000)
        ck.ok(True, "쪽 칩을 누르면 대화에 쪽 화면이 올라온다")
        f.click(".slide img.zoomable")
        try:
            page.wait_for_selector(".snowmate-viewer .sv-img[src]", timeout=15000)
        except Exception:
            print("DEBUG viewer:", page.evaluate("(document.querySelector('.snowmate-viewer')||{}).outerHTML || 'none'")[:400], logs[-8:])
            raise
        try:                                                                         # 쪽수는 그림보다 늦게 올 수 있다 (「3쪽」 → 「3 / 3쪽」)
            page.wait_for_function("(document.querySelector('.snowmate-viewer .sv-title') || {}).textContent.includes('/')", timeout=8000)
        except Exception:
            pass
        t1 = page.inner_text(".snowmate-viewer .sv-title")
        ck.ok("/" in t1, f"크게 보기가 열린다: {t1}")
        page.screenshot(path=str(out / "flow_viewer.png"))
        page.keyboard.press("ArrowRight" if t1.startswith("강의자료 1 ") else "ArrowLeft")                  # 1쪽에서는 이전 쪽이 없다: 답이 인용한 쪽에 따라 가능한 방향으로 누른다
        try:
            page.wait_for_function("t => (document.querySelector('.snowmate-viewer .sv-title') || {}).textContent !== t", arg=t1, timeout=6000)
        except Exception:
            pass                                                                    # 안 바뀌면 아래 확인이 실패로 알린다
        t2 = page.inner_text(".snowmate-viewer .sv-title")
        ck.ok(t2 != t1, f"방향키로 쪽이 넘어간다: {t1} → {t2}")
        page.keyboard.press("Escape"); page.wait_for_timeout(300)
        ck.ok(page.query_selector(".snowmate-viewer") is None, "Esc로 크게 보기가 닫힌다")
        # 자료 보며 묻기 (C, 11/26): 크게 보기의 마스코트 → 크게 보기가 비키고 지금 질문창이 옆에, 물은 질문은 그 쪽으로 기록된다
        f.click(".slide img.zoomable")
        page.wait_for_selector(".snowmate-viewer .sv-img[src]", timeout=15000)
        try:
            page.wait_for_function("(document.querySelector('.snowmate-viewer .sv-title') || {}).textContent.includes('/')", timeout=10000)          # 전체 쪽 수가 온 뒤에 읽는다
        except Exception:
            pass
        ck.ok(page.locator(".snowmate-viewer .sv-ask").count() == 0, "크게 보기에는 질문 마스코트가 없다 (11/27)")
        page.click('.snowmate-viewer .sv-bar [aria-label="닫기"]')
        page.wait_for_function("!document.querySelector('.snowmate-viewer')", timeout=5000)
        page.wait_for_timeout(300)
        fb = rect(page, ".snowmate-frame.open")
        ck.ok(fb is not None and fb["t"] > 40, f"크게 보기를 닫으면 질문창은 그대로 있다 (위 {fb and round(fb['t'])})")
    else:
        ck.ok(False, "답에 강의자료 쪽 근거가 없어 크게 보기를 못 시험했다")
    # 근거가 없는 질문의 갈래 (spec 11.3): 다른 주차에서 다룸 / 강좌와 무관 → 안내만, Q&A 단추 없음
    f, last = reply_to(page, "병합 정렬은 어떻게 동작하나요?")
    wk_chip = any("5주차" in c for c in f.locator(".msg.bot").last.locator(".chip").all_inner_texts())
    ck.ok(wk_chip and f.locator(".msg.bot").last.locator(".where-note").count() == 0 and "Q&A" not in last, f"다른 주차 내용: 근거 칩이 「5주차」를 보이고 같은 안내 줄을 따로 쓰지 않는다 (피드백 3차, 1-3): {last[:60]!r}")
    ck.ok(("병합" in last or "정렬" in last) and len(last) > 60, f"다른 주차 내용도 답이 온다(안내만이 아니다): {len(last)}자")
    n = f.locator(".msg.bot").count()
    f.locator("button:has-text('더 자세히')").last.click()
    # 글자가 오는 중에는 근거 안내(5주차 …)가 아직 없다: 답이 끝나 꼬리 질문 단추나 오류·Q&A 단추가 붙을 때까지 기다린다 (더 자세히 답은 길어서 몇 초 고정 대기로는 모자랐다)
    f.wait_for_function("""n => { const all = document.querySelectorAll('.msg.bot'); const m = all[all.length - 1];
        return all.length > n && m && !m.querySelector('.typing') && (m.querySelector('.followups') || m.querySelector('.action')); }""", arg=n, timeout=90000)
    more = f.locator(".msg.bot").last.inner_text()
    # 시험 자료가 문장 세 개뿐이라 모델이 「더 보탤 말이 없다」고 하는 일이 잦다: 그때도 근거 없음·Q&A 단추로 바뀌지 않고 안내만 나오면 통과 (실제 강의 자료에서는 5주차 안내와 함께 더 깊은 답이 온다, eval/answer_depth.py)
    ck.ok(len(more) > 20 and "Q&A" not in more, f"더 자세히 → 근거 없음·Q&A로 바뀌지 않고 답이나 안내가 온다: {more[:60]!r}")
    # 대화 줄기 (A-2, 11/26): 「더 자세히」는 새 질문이 아니라 그 질문에 「설명 더 원함」 신호로, 말투로 이어 묻는 글은 그 질문에 붙는다
    from server import corpus
    dbp = Path(os.environ["E2E_DB"])

    def q_rows():
        with corpus.connect(dbp) as con:
            return con.execute("SELECT id, text, signals FROM questions WHERE text LIKE '%병합 정렬%' ORDER BY id").fetchall()
    sig = None
    for _ in range(20):
        got = q_rows()
        sig = json.loads(got[-1][2]) if got and got[-1][2] else None
        if sig:
            break
        time.sleep(0.5)
    ck.ok(sig == {"detail": 1} and len(got) == 1, f"「더 자세히」는 새 질문으로 세지 않고 그 질문에 신호로 붙는다 ({len(got)}건, {sig})")
    before = len(q_rows())
    reply_to(page, "그럼 병합 정렬은 나눈 다음 합치는 거죠?")
    fol = []
    for _ in range(20):
        with corpus.connect(dbp) as con:
            fol = [r[0] for r in con.execute("SELECT text FROM followups")]
        if fol:
            break
        time.sleep(0.5)
    ck.ok(len(q_rows()) == before and any("나눈 다음 합치는" in t for t in fol), f"말투로 이어 묻는 글은 새 질문으로 세지 않고 그 질문에 붙는다 (이어 질문 {fol})")
    f, last = reply_to(page, "장학금 신청은 언제까지예요?")
    ck.ok("관련 없는" in last and f.locator(".msg.bot").last.locator("text=Q&A에 질문 남기기").count() == 0, f"강좌와 무관: {last[:60]!r}")          # 이 답에만: 앞선 강의 밖 설명에는 Q&A 단추가 있다
    page.screenshot(path=str(out / "flow_routes.png"))
    # 강좌 주제의 확장 질문 → Q&A 글
    f, last = reply_to(page, "퀵 정렬에서 피벗은 어떻게 고르는 게 좋나요?")
    last_msg = f.locator(".msg.bot").last; qna_btn = last_msg.get_by_text("Q&A에 질문 남기기").or_(last_msg.get_by_text("Q&A 게시판에 남겨 보세요"))          # 강의 밖 보충 설명으로 답했으면 끝의 한 줄, 안내만 했으면 단추 (ADR-0039)
    ck.ok(qna_btn.count() == 1 and ("강의 범위 밖" in last or "찾지 못했" in last), f"확장 질문은 강의 밖 설명이나 안내와 함께 Q&A로 가는 길이 있다: {last[:60]!r}")
    if qna_btn.count() != 1:
        print("DEBUG html:", f.locator(".msg.bot").last.inner_html()[:600])
    sw = ctx.service_workers[0]
    # 가장 최근에 알게 된 게시판(id=999)은 다른 과목이다. 이 영상의 강좌(1)의 게시판(id=1)으로 열려야 한다.
    sw.evaluate("chrome.storage.local.set({snowmateQnaUrl: 'https://snowboard.sookmyung.ac.kr/mod/ubboard/write.php?id=999', snowmateQnaUrls: {'1': 'https://snowboard.sookmyung.ac.kr/mod/ubboard/write.php?id=1'}, snowmateVideoCourse: {'%s': '1'}})" % VIDEO)
    with ctx.expect_page() as pg:
        qna_btn.first.click()
    q = pg.value
    q.wait_for_function("document.querySelector('input[name=subject]').value.length > 0", timeout=30000)
    ck.ok(q.url.endswith("write.php?id=1"), f"Q&A는 이 영상의 강좌 게시판으로 열린다 (다른 과목 게시판이 아니라): {q.url[-24:]}")
    subject = q.input_value("input[name=subject]")
    body = q.inner_text("#id_contenteditable")
    q.screenshot(path=str(out / "flow_qna.png"))
    ck.ok(subject.endswith("관련 질문") and not any(c.isdigit() and ":" in subject for c in subject), f"Q&A 제목: {subject!r}")
    ck.ok("안녕하세요, 교수님." in body and "감사합니다." in body and "피벗" in body, f"Q&A 본문: {body.replace(chr(10), ' / ')[:90]!r}")
    q.close()


def learn_check(page, ctx, out: Path, ck: Checks):
    saved_bm = False
    """탐색·요약·기록과 답 도구(R12~R17): 사용자가 실제로 가는 순서대로 화면을 눌러 본다."""
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    dismiss_start(page)
    page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=30000)
    btn = rect(page, ".snowmate-btn")
    page.mouse.move(btn["l"] + 10, btn["t"] + 10); page.mouse.click(btn["l"] + btn["w"] / 2, btn["t"] + btn["h"] / 2)          # 손잡이를 눌러 질문창을 연다
    page.wait_for_selector(".snowmate-frame.open")
    f = panel_frame(page)
    f.wait_for_selector("#input", timeout=15000)
    ck.ok(f.locator("#tabs").count() == 0 and f.locator("#input").count() == 1, "질문창은 질문만 있다 (탭 없음)")
    # --- 질문 → 답 아래 도구 (👍 👎 저장) ---
    f, last = reply_to(page, "재귀 함수가 뭐예요?")
    tools = f.locator(".tools .tool")
    ck.ok(tools.count() == 2 and f.locator(".tool[title='도움이 됐어요'], .tool[title='도움이 안 됐어요']").count() == 0, f"답 아래 도구 줄은 저장과 다시 생성뿐이다 (좋아요·싫어요 없음, {tools.count()}개)")
    f.locator(".tools .tool[title='북마크']").last.click()
    f.wait_for_selector(".tool.on[title='북마크']", timeout=5000)
    ck.ok(True, "답 저장 → 아이콘이 채워진다")
    f, last2 = reply_to(page, "하노이 탑은 시간이 얼마나 걸려요?")
    # --- 재생바 표시: 질문 점만 있다(장면 북마크 단추는 없다) ---
    f.click("#close"); page.wait_for_timeout(600)
    page.wait_for_timeout(800)
    ck.ok(page.locator(".vc-pctrl-time-tracker .snowmate-tick").count() == 0 and page.locator(".snowmate-dock").count() == 0 and page.locator(".snowmate-chapter svg").count() == 2, "재생바에는 질문·북마크 점이 없고(챕터 구분선만) 컨트롤 줄에 따로 단추는 없으며 챕터 이름 앞에 돋보기, 뒤에 화살표가 있다")
    page.screenshot(path=str(out / "learn_dock.png"))
    # --- 말한 내용 검색 + 챕터 (손잡이 위 검색 단추) ---
    dock_click(page, "search")
    page.wait_for_selector(".snowmate-tools.open", timeout=5000)
    dock_click(page, "search")
    page.wait_for_timeout(500)
    ck.ok(page.locator(".snowmate-tools.open").count() == 0, "검색 단추를 한 번 더 누르면 패널이 닫힌다")
    dock_click(page, "search")
    tf = tools_frame(page)
    tf.wait_for_selector(".chapter", timeout=120000)
    ck.ok(tf.locator(".chapter").count() >= 1, f"검색 화면: 챕터 목록 ({tf.locator('.chapter').count()}개)")
    tf.fill(".searchin", "종료 조건")
    tf.wait_for_selector(".row-item", timeout=20000)
    ck.ok(1 <= tf.locator(".row-item").count() <= 5, f"검색하면 그 주제를 다루는 곳이 최대 5개 간단히 나온다 ({tf.locator('.row-item').count()}개)")
    page.screenshot(path=str(out / "learn_explore.png"))
    tf.locator(".row-item").first.click()
    page.wait_for_timeout(1200)
    ck.ok(not page.evaluate("document.querySelector('.snowmate-tools').classList.contains('open')"), "검색 결과를 누르면 그 장면으로 가고 화면이 닫힌다")
    # --- 질문창 머리글: 복습 아이콘만 (FAQ·전구는 뺐다). 복습 시트는 Esc를 부모 화면에서 눌러도 시트부터 닫힌다 ---
    page.wait_for_timeout(1500)
    bb = rect(page, ".snowmate-btn")
    page.mouse.move(bb["l"] + 10, bb["t"] + 10); page.mouse.click(bb["l"] + bb["w"] / 2, bb["t"] + bb["h"] / 2)
    page.wait_for_selector(".snowmate-frame.open", timeout=10000)
    pf = panel_frame(page)
    pf.wait_for_selector("#close", timeout=10000)
    ck.ok(pf.locator("#faq").count() == 0 and pf.locator("#prereq").count() == 0 and page.locator(".snowmate-hint").count() == 0, "질문창 머리글에 FAQ·전구 단추가 없고 시작 말풍선도 없다 (FAQ는 11/27에 뺌)")
    pf.wait_for_selector("#sup:not([hidden])", timeout=10000)
    for _ in range(5):                                                               # 복습 자료가 막 들어오는 중이면 한 번 더
        pf.click("#sup"); page.wait_for_timeout(600)
        if pf.locator("#sheet:not([hidden])").count():
            break
    pf.wait_for_selector("#sheet:not([hidden])", timeout=10000)
    page.mouse.click(200, 200); page.wait_for_timeout(200)                          # 초점을 플레이어(부모)로 옮긴 뒤 Esc
    page.keyboard.press("Escape"); page.wait_for_timeout(400)
    ck.ok(pf.locator("#sheet[hidden]").count() == 1 and page.locator(".snowmate-frame.open").count() == 1, "플레이어에서 Esc를 한 번 누르면 복습 시트만 닫히고 대화로 돌아간다")
    pf.locator("body").press("Escape"); page.wait_for_timeout(600)
    ck.ok(page.locator(".snowmate-frame.open").count() == 0, "Esc를 한 번 더 누르면 질문창이 닫힌다")
    # --- 영상이 끝나면 마스코트가 「단원 정리」를 제안한다 (확인 문제는 11/25에 뺌) ---
    page.evaluate("document.getElementById('v1').dispatchEvent(new Event('ended'))")
    page.wait_for_selector(".snowmate-tools.open", timeout=10000)
    tf = tools_frame(page)
    tf.wait_for_selector(".end-btn", timeout=10000)
    ck.ok(tf.locator(".end-btn").count() == 1 and tf.locator(".end-mascot").count() == 1 and "확인 문제" not in tf.inner_text("body"), "영상이 끝나면 마스코트가 「단원 정리」 하나만 제안한다")
    er = rect(page, ".snowmate-tools.open")
    ck.ok(er["w"] <= 400 and er["h"] <= 200 and er["l"] + er["w"] >= 1300, f"끝 제안은 오른쪽 아래 구석의 작은 말풍선이다 ({er['w']:.0f}x{er['h']:.0f})")
    tf.click("text=단원 정리")
    tf.wait_for_selector(".cc-row, .wait .btn", timeout=90000)
    if tf.locator(".cc-row").count():
        ck.ok(tf.locator(".emph, .chip").count() == 0 and "시험 힌트" not in tf.inner_text("body") and tf.locator(".sum-seg, .bullets").count() == 0,
              "단원 정리는 챕터 카드 한 화면이다 (칩·시험 힌트·「핵심/필기 전체」 나눔 없음, 11/28)")
        ck.ok(tf.locator(".cc").count() >= 1 and tf.locator(".cc-row").count() >= tf.locator(".cc").count() and tf.locator(".gist").count() <= 1,
              f"단원 정리: 챕터 카드 {tf.locator('.cc').count()}개, 개념 {tf.locator('.cc-row').count()}개, 한 줄 요약 {tf.locator('.gist').count()}개")
        ck.ok("**" not in tf.locator(".paper-body").inner_text(), "핵심 용어 표시(**)가 글자로 남지 않는다")
        # 단원 정리 창은 옮기고 크기를 바꿀 수 있다 (창이 높아 아래로는 조금만: 화면 안에 머문다)
        r0 = rect(page, ".snowmate-tools.open")
        page.mouse.move(r0["l"] + r0["w"] / 2, r0["t"] + 24); page.mouse.down(); page.mouse.move(r0["l"] + r0["w"] / 2 - 120, r0["t"] + 24 + 20, steps=6); page.mouse.up(); page.wait_for_timeout(400)
        r1 = rect(page, ".snowmate-tools.open")
        ck.ok(abs((r1["l"] - r0["l"]) + 120) <= 8 and abs((r1["t"] - r0["t"]) - 20) <= 8 and r1["l"] < r0["l"] and r1["t"] > r0["t"], f"머리글을 끌면 창이 옮겨진다 ({r1['l'] - r0['l']:+.0f}, {r1['t'] - r0['t']:+.0f})")
        gr = rect(page, ".snowmate-tgrip[data-edge=se]")
        page.mouse.move(gr["l"] + gr["w"] / 2, gr["t"] + gr["h"] / 2); page.mouse.down(); page.mouse.move(gr["l"] + gr["w"] / 2 + 60, gr["t"] + gr["h"] / 2 + 40, steps=6); page.mouse.up(); page.wait_for_timeout(400)
        r2 = rect(page, ".snowmate-tools.open")
        ck.ok(r2["w"] - r1["w"] >= 50 and r2["h"] - r1["h"] >= 30, f"가장자리를 끌면 크기가 바뀐다 ({r1['w']:.0f}x{r1['h']:.0f} → {r2['w']:.0f}x{r2['h']:.0f})")
        hx = rect(page, ".snowmate-tools.open")
        page.mouse.click(hx["l"] + hx["w"] / 2, hx["t"] + 24); page.wait_for_timeout(120); page.mouse.click(hx["l"] + hx["w"] / 2, hx["t"] + 24); page.wait_for_timeout(500)
        r3 = rect(page, ".snowmate-tools.open")
        ck.ok(abs(r3["l"] - r0["l"]) <= 8 and abs(r3["t"] - r0["t"]) <= 8 and abs(r3["w"] - r0["w"]) <= 8, f"머리글을 두 번 누르면 기본 자리와 크기로 돌아온다 ({r3['l'] - r0['l']:+.0f}, {r3['t'] - r0['t']:+.0f}, 폭 {r3['w'] - r0['w']:+.0f})")
        page.evaluate("localStorage.removeItem('snowmate-tools-rect')")
        ck.ok(tf.locator(".cc .bm").count() == 0, "단원 정리 항목마다 북마크 아이콘은 없다 (요약 전체를 한 번에 북마크한다)")
        tf.locator(".head .bm[aria-label=\"북마크\"]").click(); page.wait_for_timeout(600)
        ck.ok(tf.locator(".head .bm.on").count() == 1, "단원 정리 머리글의 북마크 아이콘을 누르면 채워진다")
        saved_bm = True
        page.screenshot(path=str(out / "learn_summary.png"))
        opened = []                                                            # PDF 받기: 부모가 서버에 물어 본 뒤 새 탭으로 연다 (내려받기로 주므로 탭은 곧 닫힌다). 실패하면 그 자리 알림
        on_page = lambda pg: opened.append(pg)
        ctx.on("page", on_page)
        tf.locator('.head [aria-label="PDF 받기"]').click()
        for _ in range(60):
            page.wait_for_timeout(500)
            if opened or tf.locator(".head-note").count():
                break
        page.wait_for_timeout(800)
        note = tf.locator(".head-note").all_inner_texts()
        ctx.remove_listener("page", on_page)
        for pg in opened:
            try: pg.close()
            except Exception: pass
        ck.ok(len(opened) == 1 and not note, f"단원 정리 머리글의 PDF 받기를 누르면 PDF가 새 탭으로 열린다 (탭 {len(opened)}개, 알림 {note})")
        ck.ok(tf.locator("text=확인 문제 풀기").count() == 0, "단원 정리 아래에 확인 문제 단추가 없다")
    else:
        ck.ok(True, "요약을 못 만든 경우에도 오류 화면과 다시 시도가 나온다")
    tf.locator("body").press("Escape")
    page.wait_for_timeout(500)
    b = rect(page, ".snowmate-btn")                                                          # 질문창을 다시 연다
    page.mouse.move(b["l"] + 10, b["t"] + 10); page.mouse.click(b["l"] + b["w"] / 2, b["t"] + b["h"] / 2)
    page.wait_for_selector(".snowmate-frame.open")
    f = panel_frame(page)
    # --- 교수님 답변 한 번으로 모두에게 (R19): 교수님이 SNOWBOARD Q&A 게시판에 단 답(확장이 게시판에서 읽어 서버로 보낸다)이 같은 질문에는 AI 대신 나온다 ---
    pq = "중간고사 범위가 어디까지예요?"
    http("POST", "/qa/ingest", {"video_id": VIDEO, "course": "1", "reporter": "e2e-reporter-1", "items": [{"question": pq, "answer": "중간고사 범위는 3장까지입니다.", "url": "https://snowboard.sookmyung.ac.kr/mod/ubboard/view.php?id=1&bwid=77"}]})
    f, last = reply_to(page, pq)
    ck.ok(f.locator(".msg.bot .prof-badge").count() >= 1 and "3장까지" in last and f.locator(".msg.bot").last.locator(".followups").count() == 0, f"교수님이 적은 답이 「교수님 답변」으로 바로 나온다 (AI 설명 방식 바꾸기는 없다): {last[:40]!r}")
    link = f.locator(".msg.bot").last.locator(".prof-src a.chip")
    ck.ok(link.count() == 1 and (link.get_attribute("href") or "").endswith("bwid=77") and link.inner_text().strip() == "Q&A" and f.locator(".msg.bot .prof-badge a").count() == 0 and f.locator(".msg.bot .prof-badge span").count() == 0,
          "교수님 답변에는 날짜가 없고, 게시판 글로 가는 「Q&A」는 표시와 떨어진 근거 칩이다")
    page.screenshot(path=str(out / "learn_professor.png"))
    # --- 되감기 집계 (R17): 앞으로 가서 한참 본 뒤 크게 되감는다 ---
    page.evaluate("(() => { const v = document.getElementById('v1'); v.loop = false; v.currentTime = 100; })()")
    page.wait_for_function("document.getElementById('v1').currentTime >= 100", timeout=15000)
    page.wait_for_timeout(1200)                                                              # 재생이 이어지며 timeupdate가 와서 「지금 위치」가 100초 부근이 된다
    page.evaluate("document.getElementById('v1').currentTime = 20")
    page.wait_for_function("document.getElementById('v1').currentTime < 60", timeout=15000)
    page.wait_for_timeout(800)
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(1500)
    wm = http("GET", f"/watchmap?video_id={VIDEO}")
    # --- 강좌 화면의 「내 학습 기록」 (R13 모아보기): 저장한 답과 북마크를 영상별로 모으고, 누르면 그 영상의 그 장면으로 ---
    cp = ctx.new_page()
    cp.on("pageerror", lambda e: print("DEBUG mylog page error:", e))
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1")
    cp.wait_for_selector("#snowmate-mylog-entry", timeout=20000)
    ck.ok(cp.evaluate("document.getElementById('snowmate-mylog-entry').textContent.includes('내 학습 기록')"), "학생 화면의 왼쪽 메뉴에 「내 학습 기록」이 생긴다")
    cp.wait_for_function("(() => { try { return Object.keys(JSON.parse(localStorage.getItem('snowmate-cmid-video') || '{}')).length > 0; } catch (e) { return false; } })()", timeout=20000)
    cp.evaluate("document.getElementById('snowmate-mylog-entry').click()")
    cp.wait_for_function("document.getElementById('snowmate-mylog') && document.getElementById('snowmate-mylog').shadowRoot.querySelectorAll('.ml-row').length > 0", timeout=15000)
    n_rows = cp.evaluate("document.getElementById('snowmate-mylog').shadowRoot.querySelectorAll('.ml-row').length")
    first = cp.evaluate("document.getElementById('snowmate-mylog').shadowRoot.querySelector('.ml-q').textContent")
    n_chips = cp.evaluate("[...document.getElementById('snowmate-mylog').shadowRoot.querySelectorAll('.seg button b')].map((b) => +b.textContent)")
    ck.ok(n_rows >= 1 and len(n_chips) == 3 and n_chips[0] == n_rows and (n_chips[1] >= 1 or not saved_bm), f"내 학습 기록에 질문 {n_rows}개, 요약 {n_chips[1]}개, 보충 자료 {n_chips[2]}개가 나뉘어 모인다 (퀴즈 탭 없음) (첫 질문 {first[:14]!r})")
    cp.screenshot(path=str(out / "learn_mylog.png"))
    R = "document.getElementById('snowmate-mylog').shadowRoot"
    ck.ok(cp.evaluate(f"{R}.querySelectorAll('.seg button').length") == 3 and cp.evaluate(f"{R}.querySelectorAll('.ml-title').length") >= 1 and cp.evaluate(f"!!{R}.querySelector('select.select')") and cp.evaluate(f"!!{R}.querySelector('.top .btn')") is False, "내 학습 기록 머리글에는 전체 복사 대신 질문/북마크 전환이 있다")
    cp.evaluate(f"{R}.querySelectorAll('.seg button')[1].click()"); cp.wait_for_timeout(400)
    ck.ok(cp.evaluate(f"{R}.querySelectorAll('.seg button')[1].classList.contains('on') && !{R}.querySelector('.ml-row.q')"), "탭을 누르면 바로 그 탭으로 바뀐다 (서버를 다시 묻지 않는다)")
    nb = cp.evaluate(f"{R}.querySelectorAll('.ml-row').length")
    ck.ok(nb >= 1 or not saved_bm, f"요약 탭에는 단원 정리에서 북마크한 항목이 모인다 ({nb}개)")
    if nb:
        cp.evaluate(f"{R}.querySelector('.ml-row').click()"); cp.wait_for_timeout(300)
        det = cp.evaluate(f"(() => {{ const d = {R}.querySelector('.ml-row.open .ml-detail'); return d ? d.textContent.length : -1; }})()")
        if det <= 0:                                                                # 실패를 고칠 수 있게: 그때의 행과 콘솔 오류
            print("DEBUG mylog rows:", cp.evaluate(f"[...{R}.querySelectorAll('.ml-row')].map((r) => r.className + ' | ' + r.textContent.slice(0, 60))"))
            print("DEBUG seg on:", cp.evaluate(f"[...{R}.querySelectorAll('.seg button')].map((b) => b.className + ':' + b.textContent)"))
            cp.screenshot(path=str(out / "learn_mylog_s_debug.png"))
        ck.ok(det > 0, f"북마크 항목을 누르면 그 자리에서 저장한 내용이 펼쳐진다 (글자 {det}개)")
        cards = cp.evaluate(f"{R}.querySelectorAll('.ml-row.open .ml-detail .ml-cc').length")
        ck.ok(cards >= 1, f"펼친 단원 정리는 단원 정리 창과 같은 챕터 카드다 ({cards}개, 11/28)")
        cp.screenshot(path=str(out / "learn_mylog_summary.png"))
        cp.evaluate(f"{R}.querySelector('.ml-row').click()")
        cp.evaluate(f"[...{R}.querySelectorAll('.ml-del')].pop().click()"); cp.wait_for_timeout(300)          # 한 번 누르면 「삭제」로 바뀌고 한 번 더 눌러야 지운다 (11/28)
        ck.ok(cp.evaluate(f"{R}.querySelectorAll('.ml-row').length") == nb and cp.evaluate(f"!![...{R}.querySelectorAll('.ml-del')].pop().classList.contains('armed')"), "지우기는 한 번 누르면 확인으로 바뀌고 바로 지우지 않는다")
        cp.evaluate(f"[...{R}.querySelectorAll('.ml-del')].pop().click()"); cp.wait_for_timeout(600)
        nb2 = cp.evaluate(f"{R}.querySelectorAll('.ml-row').length")
        ck.ok(nb2 == nb - 1, f"내 학습 기록에서 항목을 지울 수 있다 (북마크 {nb} → {nb2}개)")
    cp.evaluate(f"{R}.querySelectorAll('.seg button')[0].click()"); cp.wait_for_timeout(400)
    # 이동은 막아 둔다: 영상 페이지가 열리면 그 안의 확장이 맡겨진 장면을 바로 가져가 버려서(정상 동작) 맡겨진 값을 읽을 틈이 시험마다 달랐다
    ctx.route("**/mod/xncommons/viewer.php**", lambda route: route.abort())
    with ctx.expect_event("request", lambda r: "viewer.php" in r.url) as asked:
        cp.evaluate("document.getElementById('snowmate-mylog').shadowRoot.querySelector('.ml-row').click()")
    pend = ctx.service_workers[0].evaluate("chrome.storage.local.get('snowmatePendingSeek')")
    ck.ok(pend.get("snowmatePendingSeek", {}).get("videoId") == VIDEO and "viewer.php?id=123" in asked.value.url, f"항목을 누르면 영상 보기 페이지로 가고 이동할 장면이 맡겨진다: {pend}")
    ck.ok(cp.url.endswith("#snowmate-log") and cp.evaluate("!!document.getElementById('snowmate-mylog')") and len(ctx.pages) >= 3, f"영상은 새 탭으로 열리고(그래야 SNOWBOARD의 X 단추가 창을 닫는다) 학습 기록은 원래 탭에 그대로 남는다 ({len(ctx.pages)}개 탭)")
    ctx.unroute("**/mod/xncommons/viewer.php**")
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1#snowmate-log"); cp.wait_for_selector("#snowmate-mylog", timeout=15000)
    ck.ok(True, "표시가 있는 주소로 다시 오면 학습 기록이 바로 열린다")
    cp.close()
    # --- 학습 기록의 예시: 처음 열 때 가상 질문(과 서버에 요약·문제가 있으면 그 북마크)이 미리 채워지고, 내가 저장한 기록은 그대로 남는다 ---
    cnt = ctx.service_workers[0].evaluate("chrome.storage.local.get('snowmateMarks').then((v) => { const it = Object.values(v.snowmateMarks || {}).flatMap((r) => r.items); return [it.filter((x) => String(x.id).startsWith('demo-')).length, it.filter((x) => !String(x.id).startsWith('demo-')).length]; })")
    ck.ok(cnt[0] >= 6, f"학습 기록을 처음 열면 예시 기록이 미리 채워진다 (예시 {cnt[0]}개, 내 기록 {cnt[1]}개는 그대로)")
    # 툴바 팝업의 「처음 상태로」: 두 번 눌러야 하고, 내가 저장한 기록과 「한 번만」 기억(연 보충 자료, 복습 제안)은 지워지고 예시가 다시 채워진다
    ctx.service_workers[0].evaluate("chrome.storage.local.set({ snowmateSupSeen: [999], snowmateReviewed: { e2e: 1 } })")
    ext_id = ctx.service_workers[0].url.split("/")[2]
    pp = ctx.new_page(); pp.goto(f"chrome-extension://{ext_id}/popup.html")
    ctx.service_workers[0].evaluate("chrome.storage.local.get('snowmateMarks').then((v) => { const all = v.snowmateMarks || {}; all['zz-mine'] = { items: [{ id: 'mine-1', kind: 'q', t: 5, at: 1, text: '내 질문', answer: 'x' }] }; chrome.storage.local.set({ snowmateMarks: all }); })")
    pp.click("#resetLog")
    ck.ok("한 번 더" in pp.inner_text("#resetLog"), "초기화 단추는 처음 누르면 한 번 더 누르라고 묻고 아직 지우지 않는다")
    still = ctx.service_workers[0].evaluate("chrome.storage.local.get('snowmateMarks').then((v) => Object.values(v.snowmateMarks || {}).flatMap((r) => r.items).filter((x) => x.id === 'mine-1').length)")
    pp.wait_for_timeout(800)                                                               # 빠르게 두 번 누른 것은 한 번으로 본다 (0.7초)
    pp.click("#resetLog")
    for _ in range(240):                                                                   # 확장 화면은 문자열 실행(wait_for_function)이 막혀 있어 글자를 직접 읽어 기다린다
        if any(k in pp.inner_text("#resetMsg") for k in ("돌렸습니다", "비웠습니다")): break
        pp.wait_for_timeout(250)
    after = ctx.service_workers[0].evaluate("chrome.storage.local.get('snowmateMarks').then((v) => { const it = Object.values(v.snowmateMarks || {}).flatMap((r) => r.items); return [it.filter((x) => x.id === 'mine-1').length, it.filter((x) => String(x.id).startsWith('demo-')).length]; })")
    ck.ok(still == 1 and after[0] == 0 and after[1] >= 6, f"두 번째 누름에서 내 기록은 지워지고 예시가 다시 채워진다 (처음 누른 뒤 내 기록 {still}개, 초기화 뒤 내 기록 {after[0]}개·예시 {after[1]}개)")
    once = ctx.service_workers[0].evaluate("chrome.storage.local.get(['snowmateSupSeen', 'snowmateReviewed', 'snowmateResetAt']).then((v) => [!!v.snowmateSupSeen, !!v.snowmateReviewed, !!v.snowmateResetAt])")
    ck.ok(once == [False, False, True], f"「처음 상태로」는 연 보충 자료·복습 제안 기억도 지운다 (남은 것 {once[:2]})")
    # 툴바 팝업의 「시연 모드」(켜짐이 기본): 끄면 서버가 실제 기록만 보이고, 학습 기록의 예시(demo-)도 빠진다. 다시 켜면 돌아온다
    sw = ctx.service_workers[0]
    sw.evaluate(f"chrome.storage.local.get('snowmateMarks').then((v) => {{ const all = v.snowmateMarks || {{}}; all['{VIDEO}'] = {{ items: [{{ id: 'demo-e2e', kind: 'q', t: 5, at: 2, text: '예시 질문 E2E', answer: 'x' }}, {{ id: 'mine-2', kind: 'q', t: 9, at: 1, text: '내 질문 E2E', answer: 'x' }}] }}; return chrome.storage.local.set({{ snowmateMarks: all }}); }})")
    pp.reload(); pp.wait_for_selector("#demo:not([disabled])", timeout=10000)
    on0 = pp.is_checked("#demo")

    def flip(want):
        pp.click("label.demo")
        for _ in range(40):
            if pp.is_checked("#demo") == want and pp.is_enabled("#demo"): break
            pp.wait_for_timeout(250)

    def log_texts():
        lp = ctx.new_page(); lp.goto(f"https://{HOSTS[1]}/course/view.php?id=1#snowmate-log")
        lp.wait_for_function("document.getElementById('snowmate-mylog') && document.getElementById('snowmate-mylog').shadowRoot.querySelector('.seg button')", timeout=15000)
        lp.wait_for_timeout(1200)
        t = lp.evaluate("[...document.getElementById('snowmate-mylog').shadowRoot.querySelectorAll('.ml-q')].map((e) => e.textContent)")
        lp.close()
        return t
    flip(False)
    off_api, off_log = http("GET", "/demo"), log_texts()
    flip(True)
    on_api, on_log = http("GET", "/demo"), log_texts()
    ck.ok(on0 and off_api == {"on": False} and not any("예시 질문 E2E" in t for t in off_log) and any("내 질문 E2E" in t for t in off_log)
          and on_api == {"on": True} and any("예시 질문 E2E" in t for t in on_log), f"툴바의 시연 모드: 끄면 예시 기록이 빠지고 내 기록은 남는다, 다시 켜면 돌아온다 (끔 {len(off_log)}개 / 켬 {len(on_log)}개)")
    pp.close()
    ck.ok(wm["rewind"] >= 1, f"되감기가 30초 구간별로 익명 집계된다: {wm['rewind']}회")


def course_home_check(ctx, out: Path, ck: Checks):
    """강좌 홈 질문창 (spec 14, ADR-0046): TOP 버튼 위의 마스코트 버튼 → 영상 위와 같은 질문창. 강좌 전체 자료와, 확장이 이 페이지에서 읽어 보낸 공지사항·강의계획서로 답한다(실제 모델)."""
    sw = ctx.service_workers[0]
    sw.evaluate("() => chrome.storage.local.set({ snowmateRole: 'student' })")
    cp = ctx.new_page()
    cp.set_viewport_size({"width": 1440, "height": 900})
    logs = []
    cp.on("pageerror", lambda e: logs.append("pageerror: " + str(e)))
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1")
    cp.evaluate("localStorage.removeItem('snowmate-home-hint')")                         # 앞 단계(내 학습 기록)가 같은 강좌 페이지를 내려 「하루 한 번」 제안을 이미 썼을 수 있다
    cp.reload()
    cp.wait_for_selector("#snowmate-home-btn", state="attached", timeout=20000)
    cp.wait_for_timeout(700)
    ck.ok(not cp.is_visible("#snowmate-home-btn") and not cp.is_visible("#coursemos-common-buttons .pagetop-btn"), "맨 위에서는 TOP 버튼이 없고 마스코트도 없다 (한 몸)")
    cp.mouse.wheel(0, 700); cp.wait_for_timeout(1300)
    b1, top = rect(cp, "#snowmate-home-btn"), rect(cp, "#coursemos-common-buttons .pagetop-btn")
    ck.ok(bool(top) and bool(b1) and abs((b1["l"] + b1["r"]) / 2 - (top["l"] + top["r"]) / 2) <= 1.5 and 6 <= b1["b"] - top["t"] <= 14 and b1["t"] < top["t"],
          f"화면을 내려 TOP 버튼이 나타나면 마스코트가 그 위에 올라앉는다 (가운데 맞춤, 발이 {b1['b'] - top['t'] if b1 and top else -1:.0f}px 걸침)")
    hint = rect(cp, ".snowmate-home-hint")
    tip_x = cp.evaluate("(() => { const h = document.querySelector('.snowmate-home-hint'), r = h.getBoundingClientRect(), s = getComputedStyle(h, '::after'); return r.right - parseFloat(s.right) - parseFloat(s.width) / 2; })()")
    vw = cp.evaluate("document.documentElement.clientWidth")
    ck.ok(bool(hint) and cp.inner_text(".snowmate-home-hint") == "뭐든지 물어보세요" and 4 <= b1["t"] - hint["b"] <= 16 and abs(tip_x - (b1["l"] + b1["r"]) / 2) <= 2 and hint["r"] <= vw,
          f"마스코트가 처음 나타날 때 머리 위에 제안 말풍선이 뜨고 꼬리가 마스코트 가운데를 가리킨다 (머리와 {b1['t'] - hint['b'] if hint else -1:.0f}px)")
    cp.screenshot(path=str(out / "home_button_raised.png"), clip={"x": 1440 - 420, "y": 900 - 260, "width": 420, "height": 260})
    cp.mouse.wheel(0, -700); cp.wait_for_timeout(1300)
    ck.ok(not cp.is_visible("#snowmate-home-btn") and cp.locator(".snowmate-home-hint").count() == 0, "맨 위로 돌아가 TOP 버튼이 사라지면 마스코트도 제안도 같이 사라진다")
    cp.mouse.wheel(0, 700); cp.wait_for_timeout(1300)
    ck.ok(cp.is_visible("#snowmate-home-btn") and cp.locator(".snowmate-home-hint").count() == 0, "제안은 하루에 한 번만 뜬다 (다시 나타난 마스코트 옆에는 없다)")
    # 확장이 이 페이지에서 공지 게시판과 강의계획서를 읽어 서버에 보낸다 (강의계획서는 보이지 않는 프레임의 캔버스 그림 → 이미지 모델)
    st = {}
    for _ in range(150):
        st = http("GET", "/course/status?course=1")
        if st.get("notices") == len(NOTICES) and st.get("syllabus"):
            break
        time.sleep(1)
    ck.ok(st.get("notices") == len(NOTICES), f"과목 공지 게시판의 글 {len(NOTICES)}개를 읽어 서버에 보냈다 ({st})")
    ck.ok(bool(st.get("syllabus")), "강의계획서(캔버스 그림)를 쪽마다 찍어 보냈고 서버가 글로 읽었다")
    sys.path.insert(0, str(ROOT))
    from server import corpus
    docs = corpus.load_course_docs("1", Path(os.environ["E2E_DB"]))
    text = "\n".join(c["text"] for c in docs[0]) if docs else ""
    syl = "\n".join(c["text"] for c in docs[0] if c["kind"] == "syllabus") if docs else ""
    ck.ok(bool(text) and "example.ac.kr" not in text, "공지 글의 이메일 주소는 가려서 저장한다")
    ck.ok("40%" in syl and "30%" in syl and "8주차" in syl, f"강의계획서 두 쪽에서 읽은 글에 평가 비율과 주차 계획이 그대로 있다 ({syl[:70]!r})")
    cp.click("#snowmate-home-btn")
    cp.wait_for_selector(".snowmate-home-card.open", timeout=10000)
    f = panel_frame(cp)
    f.wait_for_selector(".starters .starter", timeout=10000)
    cp.wait_for_timeout(400)
    fr, b2 = rect(cp, ".snowmate-home-card"), rect(cp, "#snowmate-home-btn")
    tail = cp.evaluate("(() => { const c = document.querySelector('.snowmate-home-card'), r = c.getBoundingClientRect(), s = getComputedStyle(c, '::after'); return r.bottom - parseFloat(s.bottom) - parseFloat(s.height) / 2; })()")
    tail_end = cp.evaluate("(() => { const c = document.querySelector('.snowmate-home-card'), r = c.getBoundingClientRect(), s = getComputedStyle(c, '::after'); return r.right - parseFloat(s.right) + 3; })()")      # 마름모의 오른쪽 끝(돌린 만큼 3px 더)
    ck.ok(12 <= b2["l"] - fr["r"] <= 28 and tail_end < b2["l"] - 4 and b2["t"] <= tail <= b2["b"] and fr["b"] <= 900 - 18,
          f"질문창은 마스코트 왼쪽에 말풍선으로 뜨고 마스코트와 겹치지 않는다 (간격 {b2['l'] - fr['r']:.0f}px, 꼬리 끝과 {b2['l'] - tail_end:.0f}px), 꼬리는 마스코트 높이")
    top2 = rect(cp, "#coursemos-common-buttons .pagetop-btn")
    ck.ok(bool(top2) and fr["b"] <= top2["t"] + 4, f"말풍선은 TOP 버튼 줄이 아니라 마스코트 높이에 뜬다 (아래 끝이 TOP 버튼 위, {top2['t'] - fr['b'] if top2 else -1:.0f}px)")
    ck.ok(abs(fr["w"] - 320) <= 1 and fr["h"] <= 200, f"빈 질문창은 내용만큼만 크다 ({fr['w']:.0f}x{fr['h']:.0f})")
    ck.ok(f.evaluate("(() => { const b = document.getElementById('body'); return b.scrollHeight <= b.clientHeight; })()"), "빈 창에는 스크롤바가 없다 (내용 높이를 정확히 잰다)")
    ck.ok(f.is_visible(".head-mascot") and not f.is_visible(".empty-mascot") and f.inner_text(".title") == "SNOW:MATE", "강의 안의 질문창과 같은 화면이다 (머리글의 마스코트와 이름), 첫 화면의 큰 마스코트만 없다")
    ck.ok(cp.evaluate("JSON.parse(localStorage.getItem('snowmate-home-hint') || '{}')['1']") == "opened", "질문창을 한 번 열었으면 제안은 다시 띄우지 않는다")
    cp.mouse.wheel(0, -700); cp.wait_for_timeout(1300)
    ck.ok(cp.is_visible("#snowmate-home-btn") and not cp.is_visible("#coursemos-common-buttons .pagetop-btn"), "질문창이 열려 있는 동안은 TOP 버튼이 사라져도 마스코트가 남는다")
    cp.mouse.wheel(0, 700); cp.wait_for_timeout(1300)
    ck.ok(f.inner_text(".empty-title") == "이 강좌에 대해 물어보세요" and f.locator(".starter").count() == 3 and not f.is_visible("#sup"), "첫 화면: 한 줄과 단추 세 개, 복습 아이콘은 없다")
    cp.screenshot(path=str(out / "home_panel_empty.png"))
    _, a1 = reply_to(cp, "중간고사는 언제 어디서 보나요?")
    last = f.locator(".msg.bot").last
    chips = last.locator(".chip").all_inner_texts()
    href = last.locator("a.chip-doc").first.get_attribute("href") if last.locator("a.chip-doc").count() else None
    ck.ok(("22일" in a1 or "10/22" in a1) and "101호" in a1, f"시험 일정·장소를 공지에 적힌 그대로 답한다 ({a1[:50]!r})")
    ck.ok(last.locator(".follow").count() == 0 and last.locator("details.sources").count() == 0 and last.locator(".foot.fact .chip").count() >= 1 and last.locator(".foot.fact .tool").count() == 2,
          "공지로 답한 일정은 한 줄로 끝난다: 근거 칩과 북마크·다시 생성만 (꼬리 질문·펼침 화살표 없음)")
    bub = f.evaluate("(() => { const m = [...document.querySelectorAll('.msg.bot')].pop().getBoundingClientRect(); return m.height; })()")
    ck.ok(bub <= 200 and f.locator(".msg.bot").last.locator("xpath=..").locator(".avatar").is_visible(), f"그 말풍선의 높이가 작고({bub:.0f}px) 답 옆에 마스코트 얼굴이 있다")
    ck.ok(any(c.startswith("공지 ") for c in chips) and bool(href) and "/mod/ubboard/article.php?id=501&bwid=" in href, f"근거 칩에 공지 작성일이 보이고 누르면 그 글로 간다 ({chips}, {href})")
    cp.screenshot(path=str(out / "home_answer_notice.png"))
    _, a2 = reply_to(cp, "성적 평가 비율이 어떻게 되나요?")
    chips2 = f.locator(".msg.bot").last.locator(".chip").all_inner_texts()
    ck.ok("40%" in a2 and "강의계획서" in chips2, f"평가 기준은 강의계획서를 근거로 답한다 ({a2[:50]!r}, {chips2})")
    cp.screenshot(path=str(out / "home_answer_syllabus.png"))
    _, a3 = reply_to(cp, "병합 정렬의 시간 복잡도는 얼마인가요?")
    chips3 = f.locator(".msg.bot").last.locator(".chip").all_inner_texts()
    ck.ok("log" in a3.lower() and any(c.startswith("5주차") for c in chips3), f"내용 질문은 강좌 전체 자료에서 찾아 주차를 밝힌다 ({chips3}, {a3[:60]!r})")
    # 강좌 홈의 답도 북마크한다 (11/30): 자리는 「course-<강좌 번호>」, 영상 위 질문창과 같은 저장소. 프레임 안 클릭은 다른 탭을 열기 전에 본다(아래 주석)
    home_marks = "async () => (((await chrome.storage.local.get('snowmateMarks')).snowmateMarks || {})['course-1'] || { items: [] }).items"
    bm = f.locator(".msg.bot").last.locator('.tool[aria-label="북마크"]')
    ck.ok(f.locator(".msg.bot").last.locator(".tool").count() == 2 and bm.count() == 1, "강좌 홈의 답에도 북마크와 다시 생성이 있다")
    bm.click(); cp.wait_for_timeout(500)
    saved_home = sw.evaluate(home_marks)
    ck.ok("on" in (bm.get_attribute("class") or "") and len(saved_home) == 1 and saved_home[0]["kind"] == "q" and "병합 정렬" in saved_home[0]["text"] and bool(saved_home[0]["answer"]),
          f"강좌 홈의 답을 북마크하면 아이콘이 채워지고 이 강좌의 홈 자리에 질문과 답이 남는다 ({len(saved_home)}개)")
    bm.click(); cp.wait_for_timeout(500)
    ck.ok("on" not in (bm.get_attribute("class") or "") and len(sw.evaluate(home_marks)) == 0, "한 번 더 누르면 북마크가 풀린다")
    bm.click(); cp.wait_for_timeout(500)
    cp.screenshot(path=str(out / "home_answer_bookmarked.png"))
    ck.ok(f.locator(".msg.bot").last.locator(".follow").count() == 3, "강의 내용을 설명한 답에는 꼬리 질문 셋이 붙는다")
    cp.wait_for_timeout(500)
    grown = rect(cp, ".snowmate-home-card")
    ck.ok(fr["h"] < grown["h"] <= 480 and grown["t"] >= 60 and abs(grown["b"] - fr["b"]) <= 1, f"대화가 길어지면 말풍선이 위로 자라고 상한에서 멈춘다 ({grown['h']:.0f}px)")
    cp.screenshot(path=str(out / "home_answer_content.png"))
    _, a5 = reply_to(cp, "재귀 함수에 종료 조건이 왜 필요해요?")                     # 강의(재귀 제2장) 내용 질문: 그 강의의 질문으로 센다 (ADR-0046)
    _, a4 = reply_to(cp, "기말 프로젝트 팀은 몇 명으로 구성하나요?")
    ck.ok("공지사항과 강의계획서에서 찾지 못했어요" in a4 and f.locator(".msg.bot").last.locator("button.action").count() == 1,
          f"공지·강의계획서에 없는 운영 질문은 지어내지 않고 Q&A로 가는 길만 둔다 ({a4[:40]!r})")
    cp.screenshot(path=str(out / "home_refusal.png"))
    # 크기 조절 (11/28 하은 님): 왼쪽 위 모서리를 끌면 왼쪽·위로 커지고(꼬리 쪽은 그대로), 두 번 누르면 처음 크기로
    c0, g = rect(cp, ".snowmate-home-card"), rect(cp, ".snowmate-home-grip.nw")
    cp.mouse.move(g["l"] + g["w"] / 2, g["t"] + g["h"] / 2); cp.mouse.down(); cp.mouse.move(g["l"] + g["w"] / 2 - 80, g["t"] + g["h"] / 2 - 60, steps=6); cp.mouse.up(); cp.wait_for_timeout(300)
    c1 = rect(cp, ".snowmate-home-card")
    cp.screenshot(path=str(out / "home_resized.png"))
    ck.ok(c1["w"] - c0["w"] >= 60 and c1["h"] - c0["h"] >= 40 and abs((c1["l"] + c1["w"]) - (c0["l"] + c0["w"])) <= 2,
          f"강좌 홈 말풍선은 왼쪽 위 모서리를 끌면 커지고 오른쪽 아래(꼬리)는 그대로다 ({c0['w']:.0f}x{c0['h']:.0f} → {c1['w']:.0f}x{c1['h']:.0f})")
    g = rect(cp, ".snowmate-home-grip.nw")
    cp.mouse.click(g["l"] + g["w"] / 2, g["t"] + g["h"] / 2); cp.wait_for_timeout(120); cp.mouse.click(g["l"] + g["w"] / 2, g["t"] + g["h"] / 2); cp.wait_for_timeout(300)
    c2 = rect(cp, ".snowmate-home-card")
    ck.ok(abs(c2["w"] - c0["w"]) <= 4, f"모서리를 두 번 누르면 처음 크기로 돌아간다 ({c2['w']:.0f})")
    # 닫기와 다시 열기는 Q&A 새 탭을 열기 전에 본다: 이 시험 브라우저(headless)는 다른 탭을 열었다 닫으면 확장 프레임 안으로 마우스 클릭을 넘기지 않는다(프레임 안에 click 이벤트가 0번, 11/25 확인)
    f.click("#close"); cp.wait_for_timeout(600)
    ck.ok(not cp.is_visible(".snowmate-home-card") and cp.evaluate("!document.getElementById('snowmate-home-btn').classList.contains('on')"), "닫기 단추로 질문창이 닫힌다")
    cp.click("#snowmate-home-btn"); cp.wait_for_timeout(600)
    ck.ok(cp.evaluate("document.querySelector('.snowmate-home-card').classList.contains('open')") and f.locator(".msg.me").count() == 5, "마스코트를 다시 누르면 대화가 그대로 있는 질문창이 열린다")
    with ctx.expect_page(timeout=15000) as np_:
        f.locator(".msg.bot").last.locator("button.action").click()
    wp = np_.value
    wp.wait_for_function("document.querySelector('input[name=subject]') && document.querySelector('input[name=subject]').value.length > 0", timeout=30000)
    subject, body = wp.evaluate("document.querySelector('input[name=subject]').value"), wp.evaluate("document.getElementById('id_contenteditable').innerText")
    ck.ok("/mod/ubboard/write.php?id=502" in wp.url and "프로젝트" in body and "영상" not in body and "주차" not in body, f"Q&A 글쓰기가 이 강좌의 게시판으로 열리고 영상·시점을 지어내지 않는다 ({subject!r})")
    wp.close()
    sw.evaluate("() => chrome.storage.local.set({ snowmateRole: 'instructor' })"); cp.wait_for_timeout(2500)
    ck.ok(cp.evaluate("!document.getElementById('snowmate-home-btn')"), "교수자 화면에는 마스코트 버튼이 없다")
    sw.evaluate("() => chrome.storage.local.set({ snowmateRole: 'student' })"); cp.wait_for_timeout(2500)
    ck.ok(cp.is_visible("#snowmate-home-btn"), "학생 화면으로 돌아오면 다시 보인다")
    # 새 공지는 다음 방문 때 바로 반영된다: 게시판에 글을 하나 더하고 강좌 페이지를 다시 열면(5분 확인 간격은 시험이라 건너뜀) 그 글만 열어 보낸다
    NOTICES["9003"] = ("기말고사 장소 안내", "2026-11-20", ["기말고사 장소는 가상관 202호입니다."])
    cp.evaluate("localStorage.removeItem('snowmate-notice-look')")
    cp.reload(); cp.wait_for_selector("#snowmate-home-btn", state="attached", timeout=20000)
    st2 = {}
    for _ in range(30):
        st2 = http("GET", "/course/status?course=1")
        if st2.get("notices") == 3:
            break
        time.sleep(1)
    ck.ok(st2.get("notices") == 3 and "9003" in st2.get("notice_keys", []), f"새 공지는 다음 방문 때 바로 서버에 들어간다 ({st2.get('notice_keys')})")
    del NOTICES["9003"]
    # 리포트 기준 (ADR-0046): 강좌 홈의 수업 내용 질문은 근거가 나온 강의의 질문으로 세고(시간 그래프 제외), 운영 질문(시험·평가·과제)은 글 없이 개수만
    lts = {v: http("GET", f"/insights?video_id={v}&light=true") for v in (VIDEO, PREV)}           # 재귀 질문은 근거가 나온 강의(재귀 제1장 또는 제2장)에 붙는다
    home_vid, lt = max(lts.items(), key=lambda kv: kv[1].get("home", 0))
    adm = corpus.count_admin_questions("1", Path(os.environ["E2E_DB"]))
    ck.ok(lt.get("home", 0) >= 1 and sum(b["count"] for b in lt["heatmap"]) == lt["total"] - lt["home"] - lt.get("page", 0), f"강좌 홈의 내용 질문은 근거가 나온 강의({home_vid})의 질문 수에 들고 시간 그래프에는 없다 (질문 {lt['total']}, 강좌 홈 {lt.get('home')})")
    ck.ok(adm >= 2, f"시험·평가 같은 운영 질문은 글 없이 개수만 남는다 ({adm}건)")
    dp = ctx.new_page()
    dp.goto(f"http://127.0.0.1:{PORT_SERVER}/dashboard?video_id={home_vid}")
    try:
        dp.wait_for_selector(".stat.main .tile-num", timeout=20000)
        dp.wait_for_timeout(1500)
        num = dp.inner_text(".stat.main .tile-num")
    except Exception:
        num = ""
    ck.ok(num.startswith(str(lt["total"])) and "강좌 홈" not in dp.inner_text("body"), f"교수자 화면은 질문 수에 강좌 홈 질문을 함께 세고 따로 구분해 보이지 않는다 ({num!r})")
    dp.screenshot(path=str(out / "home_in_dashboard.png"), clip={"x": 0, "y": 0, "width": 1280, "height": 360})
    dp.close()
    # 북마크한 강좌 홈의 답은 「내 학습 기록」 질문 탭 맨 위의 「강좌 홈」 묶음에 모인다: 열 영상이 없어 이름은 링크가 아니고, 줄을 누르면 그 자리에서 답이 펼쳐진다
    lp = ctx.new_page(); lp.set_viewport_size({"width": 1440, "height": 900})
    lp.on("pageerror", lambda e: logs.append("mylog pageerror: " + str(e)))
    R = "document.getElementById('snowmate-mylog').shadowRoot"
    try:
        lp.goto(f"https://{HOSTS[1]}/course/view.php?id=1#snowmate-log"); lp.wait_for_selector("#snowmate-mylog", timeout=15000)
        lp.wait_for_function(f"{R}.querySelector('.card .ml-title.plain')", timeout=15000)
        first = lp.evaluate(f"(() => {{ const c = {R}.querySelector('.card'), t = c.querySelector('.ml-title'), r = c.querySelector('.ml-row'); return {{ title: t.textContent, plain: t.classList.contains('plain') && t.tagName !== 'BUTTON' && !t.querySelector('svg'), q: r.querySelector('.ml-q').textContent, time: !!r.querySelector('.ml-time-text'), rows: c.querySelectorAll('.ml-row').length }}; }})()")
        ck.ok(first["title"] == "강좌 홈" and first["plain"] and "병합 정렬" in first["q"] and not first["time"] and first["rows"] == 1,
              f"내 학습 기록 맨 위에 「강좌 홈」 묶음이 있고(링크·시각 없음) 북마크한 질문이 들어 있다 ({first})")
        lp.screenshot(path=str(out / "home_mylog.png"))
        n_pages = len(ctx.pages)
        lp.evaluate(f"{R}.querySelector('.card .ml-row').click()"); lp.wait_for_timeout(500)
        ck.ok(lp.evaluate(f"{R}.querySelector('.card .ml-row').classList.contains('open') && {R}.querySelector('.card .ml-row .ml-a').classList.contains('full')") and len(ctx.pages) == n_pages,
              "강좌 홈의 줄을 누르면 새 탭이 열리지 않고 그 자리에서 답이 펼쳐진다")
        lp.screenshot(path=str(out / "home_mylog_open.png"))
        lp.evaluate(f"{R}.querySelector('.card .ml-del').click()"); lp.wait_for_timeout(200)
        lp.evaluate(f"{R}.querySelector('.card .ml-del').click()"); lp.wait_for_timeout(700)
        ck.ok(lp.evaluate(f"!{R}.querySelector('.ml-title.plain')") and len(sw.evaluate(home_marks)) == 0, "내 학습 기록에서 지우면 「강좌 홈」 묶음도 사라진다")
    except Exception as e:
        ck.ok(False, f"내 학습 기록에 강좌 홈의 북마크가 보인다 ({str(e)[:120]})")
    lp.close()
    ck.ok(not logs, f"강좌 홈에서 스크립트 오류가 없다 ({logs[:2]})")
    cp.close()


def unknown_course_check(ctx, ck: Checks):
    """강의를 하나도 준비하지 않은 과목(id=2): 처음에는 서버가 모르지만, 확장이 공지를 읽어 보내면 같은 페이지에 강좌 홈 마스코트가 붙는다 (11/28).
    앞의 course_home_check가 학생 역할로 둔다."""
    ck.ok(http("GET", "/course/status?course=2").get("known") is False, "강의를 준비하지 않은 과목은 처음에 서버가 모른다")
    cp = ctx.new_page()
    cp.set_viewport_size({"width": 1440, "height": 900})
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=2")
    try:
        cp.wait_for_selector("#snowmate-home-btn", state="attached", timeout=60000)
        mounted = True
    except Exception:
        mounted = False
    st = http("GET", "/course/status?course=2")
    ck.ok(mounted and st.get("known") is True and st.get("notices") == len(NOTICES),
          f"그 과목의 공지를 읽어 보낸 뒤 새로 고침 없이 강좌 홈 마스코트가 붙는다 ({st})")
    cp.close()


def instructor_saved_check(ctx, ck: Checks):
    """교수자 화면에서 주차에 추가한 항목은 이 브라우저에 남아 학생 화면에도 보이고, 역할을 오가도 하나뿐이며, 톱니 「삭제」로 저장에서도 지워진다 (11/24 결정).
    추가하는 흐름 자체(콘텐츠 선택 → 저장)는 실제 강의 페이지 구조에 기대므로 여기서는 저장된 상태를 넣고 그리기·전환·삭제만 본다."""
    sw = ctx.service_workers[0]
    saved = {"1": {"items": [{"id": "i-e2e", "sec": "section-2", "src": "module-123", "title": "E2E 추가 강의", "video": VIDEO}],
                   "uploads": [{"id": "u-e2e", "name": "새 강의.mp4", "size": 1000, "title": "새 강의", "kind": "MP4 동영상", "stamp": "2026-11-24 10:00:00", "src": "module-123"}]}}
    sw.evaluate("(v) => chrome.storage.local.set({ snowmateInsSaved: v, snowmateRole: 'student' })", saved)
    cp = ctx.new_page()
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1")
    cp.wait_for_selector("#section-2 [data-sm-saved='i-e2e']", timeout=15000)
    info = cp.evaluate("""(() => { const li = document.querySelector("[data-sm-saved='i-e2e']"), a = li.querySelector('a');
        return { text: li.textContent, link: a.getAttribute('href'), gear: !!li.querySelector('.snowmate-gear'), video: li.dataset.smVideo }; })()""")
    ck.ok("E2E 추가 강의" in info["text"] and info["link"].endswith("/mod/xncommons/view.php?id=123") and not info["gear"],
          f"학생 화면에도 교수자가 추가한 항목이 그 주차에 보이고, 누르면 연결한 영상으로 간다 ({info['link']})")
    count = "document.querySelectorAll('[data-sm-saved]').length"
    errs = []
    cp.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    sw.evaluate("chrome.storage.local.set({ snowmateRole: 'instructor' })")
    try:
        cp.wait_for_selector("body.snowmate-ins [data-sm-saved='i-e2e'] .snowmate-gear", state="attached", timeout=10000)          # 톱니는 편집 모드에서만 보인다
    except Exception:
        print("DEBUG instructor:", cp.evaluate("({ body: document.body.className, saved: document.querySelectorAll('[data-sm-saved]').length, gears: document.querySelectorAll('.snowmate-gear').length })"), errs[-5:])
        raise
    n_ins = cp.evaluate(count)
    sw.evaluate("chrome.storage.local.set({ snowmateRole: 'student' })")
    cp.wait_for_function("!document.body.classList.contains('snowmate-ins')", timeout=10000); cp.wait_for_timeout(500)
    n_stu = cp.evaluate(count)
    ck.ok(n_ins == 1 and n_stu == 1 and cp.locator("[data-sm-saved] .snowmate-gear").count() == 0, f"교수자↔학생을 오가도 추가한 항목은 하나로 남는다 (교수자 {n_ins}개, 학생 {n_stu}개)")
    sw.evaluate("chrome.storage.local.set({ snowmateRole: 'instructor' })")
    cp.wait_for_selector("[data-sm-saved='i-e2e'] .snowmate-gear", state="attached", timeout=10000)
    cp.evaluate("document.querySelector(\"[data-sm-saved='i-e2e'] .snowmate-gear\").click()")
    cp.click(".snowmate-menu button:has-text('삭제')")
    cp.wait_for_timeout(500)
    left = sw.evaluate("chrome.storage.local.get('snowmateInsSaved').then((v) => [v.snowmateInsSaved['1'].items.length, v.snowmateInsSaved['1'].uploads.length])")
    ck.ok(cp.evaluate(count) == 0 and left == [0, 1], f"톱니 「삭제」는 추가한 항목을 저장에서도 지운다 (남은 항목 {left[0]}개, 업로드 기록 {left[1]}개는 그대로)")
    sw.evaluate("chrome.storage.local.set({ snowmateRole: 'student' })")
    cp.reload(); cp.wait_for_timeout(1500)
    ck.ok(cp.evaluate(count) == 0, "지운 항목은 새로고침해도 돌아오지 않는다")
    sw.evaluate("chrome.storage.local.remove('snowmateInsSaved')")
    cp.close()


def guide_check(ctx, ck: Checks):
    """시연자 도우미 (guide.js, plan.md 11/28): 켰을 때만 점·템플릿·Ctrl 할 일이 나오고, 누르거나 보내면 다음 단계로 넘어간다. 대본은 시험용으로 바꿔 끼운다."""
    sw = ctx.service_workers[0]
    get = lambda: sw.evaluate("() => chrome.storage.local.get('snowmateGuide').then((v) => v.snowmateGuide || {})")          # noqa: E731
    script = {"templates": {"course-1": ["시험 일정 알려 주세요"], VIDEO: ["재귀 함수가 뭐예요?", "종료 조건은요?"], f"search:{VIDEO}": ["종료 조건"]},
              "steps": [{"who": "학생", "say": "홈 마스코트", "at": {"sel": "#snowmate-home-btn"}},
                        {"who": "학생", "say": "보내기", "on": "send"},
                        {"who": "학생", "say": "챕터 단추", "at": {"sel": ".snowmate-chapter"}},
                        {"who": "학생", "say": "검색 결과", "at": {"sel": "button.row-item"}},
                        {"who": "학생", "say": "빼꼼눈송이", "at": {"sel": ".snowmate-btn"}},
                        {"who": "교수", "say": "F9", "on": "F9"}]}
    sw.evaluate("(s) => chrome.storage.local.set({ snowmateRole: 'student', snowmateGuideScript: s, snowmateGuide: { on: false, step: 0, tpl: {} } })", script)
    cp = ctx.new_page()
    cp.set_viewport_size({"width": 1440, "height": 900})
    cp.goto(f"https://{HOSTS[1]}/course/view.php?id=1")
    cp.wait_for_selector("#snowmate-home-btn", state="attached", timeout=20000)
    cp.mouse.wheel(0, 700); cp.wait_for_timeout(1500)
    dot = "document.querySelector('[data-snowmate-guide=dot]')"
    ck.ok(cp.evaluate(f"!{dot} || {dot}.style.display === 'none'"), "도우미가 꺼져 있으면 점이 없다")
    sw.evaluate("() => chrome.storage.local.get('snowmateGuide').then((v) => chrome.storage.local.set({ snowmateGuide: { ...v.snowmateGuide, on: true } }))")
    cp.wait_for_timeout(1000)
    d, b = cp.evaluate(f"(() => {{ const d = {dot}; if (!d || d.style.display === 'none') return null; const r = d.getBoundingClientRect(); return {{l: r.left, t: r.top, w: r.width}}; }})()"), rect(cp, "#snowmate-home-btn")
    ck.ok(bool(d) and bool(b) and d["w"] <= 6 and b["l"] <= d["l"] <= b["r"] and abs(d["t"] - b["t"]) <= 4, f"켜면 다음에 누를 곳(홈 마스코트) 모서리에 작은 점이 찍힌다 ({d})")
    cp.keyboard.down("Control"); cp.wait_for_timeout(500)
    txt = cp.evaluate("(() => { const c = document.querySelector('[data-snowmate-guide=card]'); return c && c.style.display !== 'none' ? c.textContent : ''; })()")
    ck.ok(txt.startswith("1/6 학생 · 홈 마스코트"), f"Ctrl을 누르고 있으면 할 일 한 줄이 보인다: {txt!r}")
    cp.keyboard.press("ArrowRight"); cp.wait_for_timeout(400)
    ck.ok(get().get("step") == 1, "Ctrl을 누른 채 →로 다음 단계")
    cp.keyboard.press("ArrowLeft"); cp.wait_for_timeout(400)
    cp.keyboard.up("Control"); cp.wait_for_timeout(300)
    hidden = cp.evaluate("(() => { const c = document.querySelector('[data-snowmate-guide=card]'); return !c || c.style.display === 'none'; })()")
    ck.ok(get().get("step") == 0 and hidden, "←로 되돌리고, Ctrl을 떼면 할 일이 사라진다")
    cp.click("#snowmate-home-btn")
    cp.wait_for_timeout(600)
    ck.ok(get().get("step") == 1, "점이 찍힌 곳을 누르면 다음 단계로 넘어간다")
    f = panel_frame(cp)
    f.wait_for_selector("#input", timeout=10000)
    f.wait_for_timeout(1500)                                                     # 질문창이 열리며 부모가 보내는 자리(course-1)를 받을 때까지
    cp.keyboard.press("F2")                                                      # 입력칸을 직접 누르지 않고 열자마자 F2 (실제 시연처럼)
    val = lambda fr, want: any(fr.evaluate("document.getElementById('input').value") == want or fr.page.wait_for_timeout(200) for _ in range(30))          # noqa: E731  확장 페이지는 CSP가 wait_for_function을 막는다
    ck.ok(val(f, "시험 일정 알려 주세요"), "빈 질문창에서 F2 → 그 자리(강좌 홈)의 템플릿이 한 글자씩 들어온다")
    f.press("#input", "Enter"); cp.wait_for_timeout(600)
    ck.ok(get().get("step") == 2 and get().get("tpl", {}).get("course-1") == 1, f"질문을 보내면 「보내기」 단계가 넘어가고 다음 템플릿을 가리킨다 ({get()})")
    cp.close()
    page = ctx.new_page()
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"https://{HOSTS[0]}/em/{VIDEO}")
    dismiss_start(page)
    page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=30000)
    # 플레이어 안의 할 일 한 줄과 학습 도구(챕터·검색) 창 안의 점·템플릿 (11/30: 도우미를 처음 넣을 때 보지 못한 자리)
    hb = rect(page, ".snowmate-btn"); page.mouse.move(hb["l"] + hb["w"] / 2, hb["t"] + hb["h"] / 2)
    page.wait_for_selector(".snowmate-chapter:not([hidden])", timeout=120000)
    page.wait_for_timeout(900)
    dot_at = lambda fr, sel: fr.evaluate(f"(() => {{ const d = {dot}, e = [...document.querySelectorAll({sel!r})].filter((x) => x.getClientRects().length).pop(); if (!d || d.style.display === 'none' || !e) return null; const a = d.getBoundingClientRect(), r = e.getBoundingClientRect(); return {{ dx: a.left - r.right, dy: a.top - r.top }}; }})()")          # noqa: E731
    near = lambda q: bool(q) and -6 <= q["dx"] <= 2 and abs(q["dy"]) <= 3          # noqa: E731  점은 그 단추의 오른쪽 위 모서리에
    q = dot_at(page, ".snowmate-chapter")
    ck.ok(near(q), f"다른 페이지(영상 플레이어)에서도 단계가 이어져 챕터 단추 모서리에 점이 찍힌다 ({q})")
    page.keyboard.down("Control"); page.wait_for_timeout(500)
    txt = page.evaluate("(() => { const c = document.querySelector('[data-snowmate-guide=card]'); return c && c.style.display !== 'none' ? c.textContent : ''; })()")
    page.keyboard.up("Control"); page.wait_for_timeout(200)
    ck.ok(txt.startswith("3/6 학생 · 챕터 단추"), f"플레이어 안에서도 Ctrl을 누르고 있으면 할 일 한 줄이 보인다: {txt!r}")
    page.click(".snowmate-chapter")
    page.wait_for_selector(".snowmate-tools.open", timeout=5000); page.wait_for_timeout(600)
    ck.ok(get().get("step") == 3, "챕터 단추를 누르면 다음 단계")
    tf = tools_frame(page)
    tf.wait_for_selector(".searchin", timeout=20000); tf.wait_for_timeout(1000)          # 창이 열리며 부모가 보내는 영상 번호를 받을 때까지
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("F2")
    typed = any(tf.evaluate("document.querySelector('.searchin').value") == "종료 조건" or page.wait_for_timeout(200) for _ in range(30))
    ck.ok(typed, "키보드가 플레이어에 있어도 F2 → 열린 검색칸에 검색 템플릿이 들어온다")
    try:
        tf.wait_for_selector("button.row-item", timeout=30000); tf.wait_for_timeout(900)
        q = dot_at(tf, "button.row-item")
    except Exception:
        q = None
    ck.ok(near(q), f"학습 도구 창 안에서도 다음에 누를 검색 결과에 점이 찍힌다 ({q})")
    if q:
        tf.locator("button.row-item").last.click(); page.wait_for_timeout(900)
    ck.ok(get().get("step") == 4, "검색 결과를 누르면 다음 단계")
    page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=30000)
    page.wait_for_timeout(800)
    q = dot_at(page, ".snowmate-btn")
    ck.ok(near(q), f"검색 뒤에는 빼꼼눈송이에 점이 찍힌다 ({q})")
    btn = rect(page, ".snowmate-btn")
    page.mouse.move(btn["l"] + 10, btn["t"] + 10); page.mouse.click(btn["l"] + btn["w"] / 2, btn["t"] + btn["h"] / 2)
    page.wait_for_selector(".snowmate-frame.open")
    page.wait_for_timeout(600)
    ck.ok(get().get("step") == 5, "빼꼼눈송이를 누르면 다음 단계")
    f = panel_frame(page)
    f.wait_for_selector("#input", timeout=10000); f.wait_for_timeout(800)
    page.evaluate("document.activeElement && document.activeElement.blur()")   # 키보드를 플레이어 쪽에 남긴다 (실제 플레이어는 멈출 때 포커스를 가져간다)
    page.keyboard.press("F2")
    ck.ok(val(f, "재귀 함수가 뭐예요?"), "키보드가 플레이어에 있어도 F2 → 열린 질문창에 그 영상의 템플릿")
    f.press("#input", "F2"); f.wait_for_timeout(300)
    ck.ok(f.evaluate("document.getElementById('input').value") == "재귀 함수가 뭐예요?", "이미 글이 있으면 F2가 덮지 않는다")
    f.press("#input", "Shift+F2"); f.wait_for_timeout(1500)
    ck.ok(f.evaluate("document.getElementById('input').value") == "재귀 함수가 뭐예요?", "Shift+F2는 지우고 이전(여기서는 첫) 템플릿을 다시 친다")
    f.fill("#input", "")
    sw.evaluate("() => chrome.storage.local.get('snowmateGuide').then((v) => chrome.storage.local.set({ snowmateGuide: { ...v.snowmateGuide, on: false } }))")
    page.wait_for_timeout(800)
    f.focus("#input"); f.press("#input", "F2"); f.wait_for_timeout(600)
    off_dot = page.evaluate(f"(() => {{ const d = {dot}; return !d || d.style.display === 'none'; }})()")
    ck.ok(f.evaluate("document.getElementById('input').value") == "" and off_dot, "끄면 F2는 템플릿을 넣지 않고 점도 사라진다")
    sw.evaluate("() => chrome.storage.local.remove(['snowmateGuide', 'snowmateGuideScript'])")
    page.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / "e2e"))
    ap.add_argument("--sizes", default="1280x720,1366x768,1920x1080,2560x1440,1024x600")
    ap.add_argument("--no-flow", action="store_true")
    ap.add_argument("--only", choices=["home", "supplement", "flow", "guide"], help="guide: 시연자 도우미만, home: 강좌 홈 질문창만, supplement: 지난 강의 돌아보기와 보충 자료 흐름만, flow: 질문창 흐름·학습 도구·강좌 홈·교수자 저장만 확인한다 (다른 흐름을 다시 돌리지 않는다)")
    ap.add_argument("--dark", action="store_true", help="어두운 화면(prefers-color-scheme: dark)으로 찍는다")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="snowmate_e2e_"))
    media = ROOT / "output" / "e2e_media.mp4"
    if not media.exists():
        sys.exit("영상 파일이 없어요: output/e2e_media.mp4 (작은 mp4 하나를 두고 다시 실행)")
    crt, key = make_cert(tmp)
    start_site(media, crt, key)
    os.environ["E2E_DB"] = str(tmp / "e2e.db")
    server = start_server(tmp / "e2e.db")
    ck = Checks()
    try:
        seed(tmp)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            rules = ",".join(f"MAP {h} 127.0.0.1:{PORT_SITE}" for h in HOSTS)
            ctx = p.chromium.launch_persistent_context(str(tmp / "profile"), headless=False, ignore_https_errors=True, color_scheme="dark" if a.dark else "light", args=[
                "--headless=new", f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", f"--host-resolver-rules={rules}",
                "--autoplay-policy=no-user-gesture-required", "--ignore-certificate-errors", "--no-first-run"])
            if not ctx.service_workers:
                ctx.wait_for_event("serviceworker", timeout=15000)
            if a.only == "guide":
                guide_check(ctx, ck)
            if a.only == "home":
                course_home_check(ctx, out, ck)
                unknown_course_check(ctx, ck)
            if a.only == "supplement":
                recap_check(ctx.new_page(), out, ck)
                supplement_flow_check(ctx, out, ck)
            if a.only == "flow":                                      # 질문창 흐름·학습 도구·강좌 홈·교수자 저장만 (앞 화면 검사를 다시 돌리지 않는다)
                flow_check(ctx.new_page(), ctx, out, ck)
                learn_check(ctx.new_page(), ctx, out, ck)
                course_home_check(ctx, out, ck)
                unknown_course_check(ctx, ck)
                instructor_saved_check(ctx, ck)
            page = ctx.new_page()
            for s in ([] if a.only else a.sizes.split(",")):
                w, h = (int(x) for x in s.split("x"))
                layout_check(page, out, (w, h), ck)
            if not a.only:
                single_player_check(page, out, ck)
                recap_check(ctx.new_page(), out, ck)
                supplement_flow_check(ctx, out, ck)
            if not a.no_flow and not a.only:
                flow_check(page, ctx, out, ck)
                learn_check(ctx.new_page(), ctx, out, ck)
            if not a.only:
                course_home_check(ctx, out, ck)
                unknown_course_check(ctx, ck)
                instructor_saved_check(ctx, ck)
                guide_check(ctx, ck)
            ctx.close()
    finally:
        server.terminate()
        shutil.rmtree(ROOT / "data" / "slides" / VIDEO, ignore_errors=True)
        for f in [*(ROOT / "data" / "slides").glob(f"sup-{PREV}-*"), *(ROOT / "data" / "supplements").glob(f"{PREV}-*.pdf")]:      # 올려 본 보충 자료 파일 (시험 DB의 것)
            shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{ck.n - ck.fail}/{ck.n} 통과, 스크린샷: {out}")
    sys.exit(1 if ck.fail else 0)


if __name__ == "__main__":
    main()
