"""교수자 화면의 「Q&A에 남긴 질문 → 답변하기」 폼을 실제 브라우저로 누른다 (ext_e2e는 이 폼을 API로만 건너뛰었다).
임시 DB의 시험용 서버(8790)를 따로 띄워 가상 데이터로 확인한다: 답변하기 → 적기 → 저장 → 「답변함」 → 새로고침해도 남음 → 지우기 → 다시 「답변하기」.
실행: python -X utf8 -m tools.answer_form_check  (8790에 다른 서버가 있으면 먼저 끈다)"""
import shutil
import sys
import tempfile
from pathlib import Path

from tools import ext_e2e as e

OUT = Path(__file__).resolve().parent.parent / "output" / "e2e"


def main():
    tmp = Path(tempfile.mkdtemp(prefix="snowmate_form_"))
    OUT.mkdir(parents=True, exist_ok=True)
    server = e.start_server(tmp / "t.db")
    fails = []

    def ok(cond, msg):
        print(("OK   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)
    try:
        e.seed(tmp)
        e.http("POST", "/forward", {"video_id": e.VIDEO, "t": 30, "text": "중간고사 범위가 어디까지예요?"})
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1280, "height": 900})
            pg.goto(f"http://127.0.0.1:{e.PORT_SERVER}/dashboard?course=1")
            pg.wait_for_selector(".fw-item", timeout=30000)
            btn = pg.locator(".fw-item .btn").first
            ok(btn.inner_text().strip() == "답변하기", "처음에는 「답변하기」가 보인다")
            btn.click()
            pg.fill(".fw-input", "")
            pg.click(".fw-bar .primary")
            ok("적어" in pg.locator(".fw-msg").inner_text(), "빈 답은 저장되지 않고 안내가 나온다")
            pg.fill(".fw-input", "중간고사 범위는 3장까지입니다.")
            ok(pg.locator(".fw-msg").inner_text() == "", "적기 시작하면 「답을 적어 주세요」 안내가 사라진다")
            pg.screenshot(path=str(OUT / "answer_form_open.png"))
            pg.click(".fw-bar .primary")
            pg.wait_for_function("document.querySelector('.fw-item .btn').textContent.trim() === '답변함'", timeout=10000)
            ok("3장까지" in pg.locator(".fw-item .fw-text").inner_text(), "저장하면 「답변함」과 적은 답이 보인다")
            pg.screenshot(path=str(OUT / "answer_form_done.png"))
            pg.reload()
            pg.wait_for_selector(".fw-item", timeout=30000)
            ok(pg.locator(".fw-item .btn").first.inner_text().strip() == "답변함" and "3장까지" in pg.locator(".fw-item .fw-text").inner_text(), "새로고침해도 답이 남아 있다")
            api = e.http("GET", f"/answers?video_id={e.VIDEO}")["items"]
            ok(len(api) == 1 and api[0]["source"] == "dashboard", "서버에 교수자가 적은 답으로 저장된다")
            pg.click(".fw-item .fw-text ~ .btn")
            pg.wait_for_function("document.querySelector('.fw-item .btn').textContent.trim() === '답변하기'", timeout=10000)
            ok(e.http("GET", f"/answers?video_id={e.VIDEO}")["items"] == [], "지우면 서버에서도 없어지고 다시 「답변하기」가 된다")
            b.close()
    finally:
        server.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'모두 통과' if not fails else str(len(fails)) + '개 실패'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
