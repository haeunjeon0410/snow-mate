"""확장 프로그램이 영상 페이지에 더하는 시간을 잰다 (사용자 지적: 기존 강의에 얹은 기능이라 느려지면 안 쓴다, 11/18).
ext_e2e와 같은 가짜 SNOWBOARD 영상 페이지에서 같은 조건으로 「확장 없음」과 「확장 있음」을 번갈아 N번씩 열어, 중앙값으로 비교한다:
  페이지 로드(DOMContentLoaded, load), 메인 스레드가 일한 시간(TaskDuration, ScriptDuration), 긴 작업(50ms 이상), 가만히 있을 때 10초 동안의 일,
  (확장 있음만) 손잡이가 뜨는 때, 질문창이 열려 입력할 수 있기까지, 질문을 보내고 첫 글자·끝까지, 그 사이 일어난 요청의 수.
사용: python -X utf8 -m tools.ext_overhead [반복 횟수=5]   (8790 포트의 서버가 꺼져 있어야 한다. 질문 3개가 모델을 부른다)"""
import json
import shutil
import statistics as st
import sys
import tempfile
import time
from pathlib import Path

from tools import ext_e2e as E

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None


def metrics(cdp):
    return {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}


def one_run(p, tmp, with_ext: bool, ask_q: bool):
    rules = ",".join(f"MAP {h} 127.0.0.1:{E.PORT_SITE}" for h in E.HOSTS)
    args = ["--headless=new", f"--host-resolver-rules={rules}", "--autoplay-policy=no-user-gesture-required", "--ignore-certificate-errors", "--no-first-run"]
    if with_ext:
        args += [f"--disable-extensions-except={E.EXT}", f"--load-extension={E.EXT}"]
    prof = tmp / f"profile_{time.time_ns()}"
    ctx = p.chromium.launch_persistent_context(str(prof), headless=False, ignore_https_errors=True, args=args)
    try:
        if with_ext and not ctx.service_workers:
            ctx.wait_for_event("serviceworker", timeout=15000)
        page = ctx.new_page()
        page.set_viewport_size({"width": 1280, "height": 720})
        page.add_init_script("window.__long=[]; try{new PerformanceObserver(l=>l.getEntries().forEach(e=>window.__long.push(Math.round(e.duration)))).observe({type:'longtask',buffered:true})}catch(e){}")
        reqs = {"site": 0, "server": 0}
        page.on("request", lambda r: reqs.__setitem__("site", reqs["site"] + 1) if any(h in r.url for h in E.HOSTS) else None)
        cdp = ctx.new_cdp_session(page)
        cdp.send("Performance.enable")
        t0 = time.time()
        page.goto(f"https://{E.HOSTS[0]}/em/{E.VIDEO}", wait_until="load")
        nav = page.evaluate("(() => { const n = performance.getEntriesByType('navigation')[0]; return {dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd}; })()")
        out = {"dcl": nav["dcl"], "load": nav["load"]}
        if with_ext:
            page.wait_for_function("document.querySelector('.snowmate-btn') && !document.querySelector('.snowmate-btn').classList.contains('hidden')", timeout=20000)
            out["handle_ms"] = round((time.time() - t0) * 1000)
        page.wait_for_timeout(2500)
        m1 = metrics(cdp)
        out["task_s"], out["script_s"] = m1["TaskDuration"], m1["ScriptDuration"]
        out["heap_mb"] = m1["JSHeapUsedSize"] / 1e6
        out["frames"] = len(page.frames)
        out["long"] = page.evaluate("window.__long")
        page.wait_for_timeout(10000)                                       # 가만히 있을 때
        m2 = metrics(cdp)
        out["idle_task_ms"] = (m2["TaskDuration"] - m1["TaskDuration"]) * 1000
        out["idle_script_ms"] = (m2["ScriptDuration"] - m1["ScriptDuration"]) * 1000
        out["reqs_site"] = reqs["site"]
        if with_ext and ask_q:
            btn = E.rect(page, ".snowmate-btn")
            t1 = time.time()
            page.mouse.click(btn["l"] + btn["w"] / 2, btn["t"] + btn["h"] / 2)
            f = E.panel_frame(page)
            f.wait_for_selector("#input", timeout=10000)
            out["panel_open_ms"] = round((time.time() - t1) * 1000)
            f.fill("#input", "재귀 함수에서 종료 조건이 왜 필요해요?")
            page.wait_for_timeout(1200)                                    # 입력을 멈추면 서버가 임베딩을 미리 만든다
            n = f.locator(".msg.bot").count()
            t2 = time.time()
            f.press("#input", "Enter")
            f.wait_for_function("n => { const m = document.querySelectorAll('.msg.bot'); return m.length > n && m[m.length - 1].innerText.trim().length > 0; }", arg=n, timeout=60000)
            out["first_char_ms"] = round((time.time() - t2) * 1000)
            f.wait_for_function("() => !document.querySelector('.typing')", timeout=60000)
            out["answer_done_ms"] = round((time.time() - t2) * 1000)
        return out
    finally:
        ctx.close()
        shutil.rmtree(prof, ignore_errors=True)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="snowmate_ovh_"))
    media = E.ROOT / "output" / "e2e_media.mp4"
    if not media.exists():
        sys.exit("영상 파일이 없어요: output/e2e_media.mp4")
    crt, key = E.make_cert(tmp)
    E.start_site(media, crt, key)
    server = E.start_server(tmp / "ovh.db")
    res = {"without": [], "with": []}
    try:
        E.seed(tmp)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            one_run(p, tmp, False, False)          # 처음 한 번은 버린다 (브라우저와 인증서 준비)
            for i in range(N):
                res["without"].append(one_run(p, tmp, False, False))
                res["with"].append(one_run(p, tmp, True, i < 3))
    finally:
        server.terminate()
        shutil.rmtree(E.ROOT / "data" / "slides" / E.VIDEO, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)
    keys = ["dcl", "load", "task_s", "script_s", "heap_mb", "idle_task_ms", "idle_script_ms", "frames", "reqs_site", "handle_ms", "panel_open_ms", "first_char_ms", "answer_done_ms"]
    print(f"\n각 {N}번 중앙값 (확장 없음 → 있음)")
    for k in keys:
        a, b = med([r.get(k) for r in res["without"]]), med([r.get(k) for r in res["with"]])
        print(f"  {k:16s} {a if a is not None else '-':>10} → {b if b is not None else '-':>10}")
    longs = lambda rs: sorted(x for r in rs for x in r["long"])
    print("  긴 작업(50ms 이상) ms: 없음", longs(res["without"]), "| 있음", longs(res["with"]))
    Path(E.ROOT / "eval" / "out").mkdir(exist_ok=True)
    (E.ROOT / "eval" / "out" / "ext_overhead.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
