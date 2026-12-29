"""확장 프로그램이 페이지에 얹는 무게 (F183). 같은 모형 페이지(재무회계 강좌 화면, 강의 플레이어)를 확장 없이/있이 Chromium으로 열어
렌더러의 스크립트·작업 시간(CDP Performance.getMetrics, 열고 6초 뒤)과 학교 서버(*.sookmyung.ac.kr)로 가는 요청 수를 잰다. 5회 중앙값, 첫 방문은 버린다.
준비: DB 사본으로 서버를 8793에 띄운다 (SNOWMATE_NO_WARM=1, 크레딧을 쓰지 않는다). 확장은 임시 폴더에 복사해 그 주소만 허용한다(저장소의 확장은 건드리지 않는다).
사용: python -m eval.ext_weight eval/out/ext_weight.json
한계: 실제 스노우보드가 아니라 모형 페이지다. 확장의 질문창·도구 프레임은 다른 프로세스라 여기에 잡히지 않는다. PC 한 대."""
import json, shutil, sqlite3, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from playwright.sync_api import sync_playwright
from tools import ext_e2e as E
WORK = Path(tempfile.mkdtemp(prefix="ext-weight-"))
EXT = WORK / "ext"; shutil.copytree(Path("extension"), EXT)
_m = json.loads((EXT / "manifest.json").read_text(encoding="utf-8")); _m["host_permissions"].append("http://127.0.0.1:8793/*"); (EXT / "manifest.json").write_text(json.dumps(_m, ensure_ascii=False), encoding="utf-8")
MP4 = WORK / "stub.mp4"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=10", "-t", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(MP4)], check=True)
SERVER = "http://127.0.0.1:8793"; COURSE_ID = "88240"; V = "6af3309a33897"; RUNS = 5; SETTLE = 6.0
con = sqlite3.connect("file:data/snowmate.db?mode=ro", uri=True)
vids = [r for r in con.execute("select id, week, title from videos where course=? and id not like 'pdf-%' order by week, title", (COURSE_ID,))]
cm = {str(3000 + i): v[0] for i, v in enumerate(vids)}
weeks = {}
for i, (vid, week, title) in enumerate(vids):
    weeks.setdefault(week, []).append(f'<li id="module-{3000+i}" class="activity modtype_xncommons"><div class="activityinstance"><a class="aalink" href="/mod/xncommons/view.php?id={3000+i}"><span class="instancename">{title} <span class="accesshide">콘텐츠메이커</span></span></a></div></li>')
secs = "".join(f'<li id="section-{w}" class="section main"><div class="content"><h3 class="sectionname">{w}주차</h3><ul class="section img-text">{"".join(x)}</ul></div></li>' for w, x in sorted(weeks.items()))
COURSE = f'<!doctype html><meta charset=utf-8><title>재무회계</title><body><div class="page-header-headings"><h1>재무회계</h1></div><div id="page-content"><div id="region-main"><ul class="topics">{secs}</ul><div style="height:1600px"></div></div></div><div id="coursemos-common-buttons" style="position:fixed;right:10px;bottom:20px;z-index:1001"><div class="pagetop-btn" style="display:none;width:51px;height:51px">TOP</div></div></body>'
URLS = {"강좌 화면": f"https://snowboard.sookmyung.ac.kr/course/view.php?id={COURSE_ID}", "강의 플레이어": f"https://cmaker.sookmyung.ac.kr/em/{V}"}

def run(with_ext):
    out = {k: [] for k in URLS}; reqs = {k: [] for k in URLS}
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        args = ["--headless=new", "--no-first-run", "--autoplay-policy=no-user-gesture-required"]
        if with_ext:
            args += [f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"]
        ctx = p.chromium.launch_persistent_context(tmp, headless=False, args=args, viewport={"width": 1440, "height": 900})
        seen = []
        def handle(route):
            u = route.request.url
            if "sookmyung.ac.kr" not in u:
                return route.continue_()
            seen.append(u)
            if "/course/view.php" in u: return route.fulfill(status=200, content_type="text/html", body=COURSE)
            if "/em/" in u: return route.fulfill(status=200, content_type="text/html", body=E.PLAYER)
            if u.endswith(".mp4"): return route.fulfill(status=200, content_type="video/mp4", path=str(MP4))
            if "viewer.php" in u or "/mod/xncommons/view.php" in u:
                k = u.split("id=")[-1].split("&")[0]
                return route.fulfill(status=200, content_type="text/html", body=f'<iframe src="https://cmaker.sookmyung.ac.kr/em/{cm.get(k, "x")}"></iframe>')
            return route.fulfill(status=404, body="")
        import re; ctx.route(re.compile(r"^https://[^/]*sookmyung\.ac\.kr/"), handle)
        if with_ext:
            sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=15000)
            sw.evaluate("(s) => chrome.storage.local.set({ snowmateServer: s, snowmateRole: 'student' })", SERVER)
            time.sleep(1)
        for name, url in URLS.items():
            for i in range(RUNS + 1):
                pg = ctx.new_page(); cdp = ctx.new_cdp_session(pg); cdp.send("Performance.enable"); seen.clear()
                pg.goto(url, wait_until="load"); pg.wait_for_timeout(SETTLE * 1000)
                if not i:                                    # 첫 방문: 확장이 학교 서버에서 읽는 것이 끝날 때까지 (3초 동안 새 요청이 없을 때까지, 길어야 90초)
                    t0 = time.time(); n = -1
                    while len(seen) != n and time.time() - t0 < 90:
                        n = len(seen); pg.wait_for_timeout(3000)
                m = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
                nav = pg.evaluate("() => { const n = performance.getEntriesByType('navigation')[0]; return n.loadEventEnd; }")
                extra = [u for u in seen if u != url and not u.endswith(".mp4")]
                reqs[name].append(len(extra))
                if i:                                        # 첫 번은 버린다 (브라우저 예열, 확장의 기억이 빈 상태)
                    out[name].append({"script": m["ScriptDuration"] * 1000, "task": m["TaskDuration"] * 1000, "layout": (m["LayoutDuration"] + m["RecalcStyleDuration"]) * 1000, "heap": m["JSHeapUsedSize"] / 1e6, "nodes": m["Nodes"], "load": nav, "marks": pg.evaluate("() => document.querySelectorAll('.snowmate-ready').length"), "ours": pg.evaluate("() => document.querySelectorAll('[id^=snowmate],[class*=snowmate]').length")})
                pg.close()
        ctx.close()
    med = {k: {f: round(statistics.median(r[f] for r in v), 1) for f in v[0]} for k, v in out.items()}
    return med, reqs
res = {}
for label, w in (("확장 없음", False), ("확장 있음", True)):
    res[label] = run(w); print(label, json.dumps(res[label], ensure_ascii=False), flush=True)
Path(sys.argv[1]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
