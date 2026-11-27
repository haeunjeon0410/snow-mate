"""확장이 페이지를 얼마나 무겁게 하는지 잰다: 같은 가짜 SNOWBOARD·플레이어 페이지를 확장을 켜고/끄고 열어
처음 뜰 때(로드 후 8초)와 가만히 둘 때(그 뒤 10초)의 스크립트·레이아웃·스타일 계산 시간(CDP Performance.getMetrics)과 서버 요청 수를 비교한다.
사용: python -X utf8 -m tools.perf_check [--rounds 3] [--dev]   (8443·8790 포트를 쓴다. 모델을 부르지 않는다)
가짜 페이지는 실제 페이지보다 가볍다: 절대값보다 「켬 - 끔」 차이와 고치기 전·후 비교로 읽는다."""
import argparse
import os
import statistics as st
import tempfile
import time
from pathlib import Path

from tools.ext_e2e import EXT, HOSTS, PORT_SITE, PREV, VIDEO, make_cert, seed, start_server, start_site

ROOT = Path(__file__).resolve().parent.parent
KEYS = ("ScriptDuration", "TaskDuration", "LayoutDuration", "RecalcStyleDuration")
PAGES = {"player": f"https://{HOSTS[0]}/em/{VIDEO}", "player_next": f"https://{HOSTS[0]}/em/{PREV}", "course": f"https://{HOSTS[1]}/course/view.php?id=1"}


def metrics(cdp) -> dict:
    return {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}


def run(p, tmp: Path, ext: bool, page_key: str, log: Path) -> dict:
    rules = ",".join(f"MAP {h} 127.0.0.1:{PORT_SITE}" for h in HOSTS)
    args = ["--headless=new", f"--host-resolver-rules={rules}", "--autoplay-policy=no-user-gesture-required", "--ignore-certificate-errors", "--no-first-run"]
    if ext:
        args += [f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"]
    ctx = p.chromium.launch_persistent_context(tempfile.mkdtemp(dir=tmp), headless=False, ignore_https_errors=True, viewport={"width": 1366, "height": 768}, args=args)
    if ext and not ctx.service_workers:
        ctx.wait_for_event("serviceworker", timeout=15000)
    if ext:
        ctx.service_workers[0].evaluate("() => chrome.storage.local.set({ snowmateRole: 'student' })")
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Performance.enable")
    before = log.stat().st_size if log.exists() else 0
    page.goto(PAGES[page_key], wait_until="load", timeout=60000)
    page.wait_for_timeout(8000)
    a = metrics(cdp)
    reqs_load = log.read_text(encoding="utf-8", errors="ignore")[before:].count('" 200') if log.exists() else 0
    mid = log.stat().st_size if log.exists() else 0
    page.wait_for_timeout(10000)
    b = metrics(cdp)
    reqs_idle = log.read_text(encoding="utf-8", errors="ignore")[mid:].count('" 200') if log.exists() else 0
    ctx.close()
    out = {f"load_{k}": a[k] * 1000 for k in KEYS}
    out.update({f"idle_{k}": (b[k] - a[k]) * 1000 for k in KEYS})
    out.update(reqs_load=reqs_load, reqs_idle=reqs_idle, heap_mb=b["JSHeapUsedSize"] / 1e6, nodes=b["Nodes"], listeners=b["JSEventListeners"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--pages", default="player,player_next,course")
    ap.add_argument("--dev", action="store_true", help="서버를 개발 모드로 (11/27 전 시연 서버와 같다: 2초마다 확장 버전 확인)")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="snowmate_perf_"))
    media = ROOT / "output" / "e2e_media.mp4"
    crt, key = make_cert(tmp)
    start_site(media, crt, key)
    log = tmp / "server.log"
    os.environ["E2E_SERVER_LOG"] = str(log)
    os.environ["E2E_DB"] = str(tmp / "e2e.db")
    os.environ["E2E_DEV"] = "1" if a.dev else "0"
    server = start_server(tmp / "e2e.db")
    try:
        seed(tmp)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            for pk in a.pages.split(","):
                rows = {True: [], False: []}
                for _ in range(a.rounds):
                    for ext in (False, True):
                        rows[ext].append(run(p, tmp, ext, pk, log))
                print(f"\n[{pk}] 중앙값 {a.rounds}회 (ms, 요청 수)")
                for k in rows[True][0]:
                    on, off = st.median(r[k] for r in rows[True]), st.median(r[k] for r in rows[False])
                    print(f"  {k:26s} 끔 {off:8.1f}  켬 {on:8.1f}  차이 {on - off:+8.1f}")
    finally:
        server.terminate()
        time.sleep(0.5)


if __name__ == "__main__":
    main()
