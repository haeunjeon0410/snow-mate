"""학생 화면의 「보충」 표시와 시작 말풍선 (12/28 하은 님, 부스 시연):
교수자 화면에서 보충 자료를 올리고 같은 페이지에서 학생으로 돌아오면 새로 고치지 않아도 표시가 생기고, 그 강의를 열면 말풍선이 그 소식을 말한다."""
from pathlib import Path

import pytest

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
EXT = Path(__file__).resolve().parent.parent / "extension"

COURSE = """<body><ul>
<li id="module-1" class="modtype_xncommons"><a class="aalink" href="/mod/xncommons/view.php?id=101"><span class="instancename">11주차(1)</span></a></li>
<li id="module-2" class="modtype_xncommons"><a class="aalink" href="/mod/xncommons/view.php?id=102"><span class="instancename">11주차(2)</span></a></li>
</ul></body>"""
STUBS = """
window.__role = "student"; window.__sups = []; window.__asked = 0;
window.SMI = () => document.createElement("i");
window.SnowmateVideoId = { resolve: async (cmid) => "v" + cmid };
window.SnowmateRole = { get: async () => ({ role: window.__role }), onChange: (fn) => { window.__switch = (r) => { window.__role = r; fn({ role: r }); }; } };
window.chrome = { runtime: { id: "x", getURL: (p) => p, sendMessage: (m, cb) => {
    if (m.path.startsWith("/supplements/course")) { window.__asked++; cb({ ok: true, data: { items: window.__sups } }); }
    else cb({ ok: true, data: { state: "ready" } });
  } }, storage: { local: { get: async () => ({}) }, onChanged: { addListener: () => {} } } };
"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_supplement_mark_appears_after_switching_back_to_student_without_a_reload(browser):
    pg = browser.new_page()
    pg.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=COURSE))
    pg.goto("https://snowboard.test/course/view.php?id=88240")
    pg.evaluate(STUBS)
    pg.add_script_tag(content=(EXT / "ready-mark.js").read_text(encoding="utf-8"))
    pg.wait_for_selector(".snowmate-ready")
    assert pg.locator(".snowmate-sup").count() == 0                          # 시작 상태: 「보충」 표시가 하나도 없다
    pg.evaluate("window.__switch('instructor')")
    assert pg.locator(".snowmate-ready").count() == 0
    pg.evaluate("window.__sups = [{ id: 31, video_id: 'v101', week: 11, title: '고정 리스료' }]")          # 교수자 화면에서 올렸다
    pg.evaluate("window.__switch('student')")                                # F9: 새로 고치지 않는다
    pg.wait_for_selector("#module-1 .snowmate-sup")
    assert pg.locator(".snowmate-sup").count() == 1 and pg.locator("#module-2 .snowmate-sup").count() == 0
    assert pg.evaluate("window.__asked") == 2                                # 학생으로 돌아올 때 한 번 더 묻는다
    pg.close()

