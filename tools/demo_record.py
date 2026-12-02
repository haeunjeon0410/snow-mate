"""시연 영상을 장면별로 찍는다 (편집용 원본). 대본은 extension/guide-script.js와 같은 순서: 재무회계 11주차(1) → 11주차(2).

확장을 넣은 크롬 창을 따로 띄워 실제 SNOWBOARD에서 대본대로 누르고 질문을 한 글자씩 친다. 장면마다 1920×1080 webm 하나.
- 로그인: 처음 한 번만 열린 창에서 직접 한다 (이 스크립트는 비밀번호를 치지 않는다). 로그인은 output/demo_record/profile에 남는다.
- 서버: 지금 켜져 있는 서버(127.0.0.1:8790)를 그대로 쓴다. 끄지 않는다. 질문은 실제 모델이 답한다(질문 다섯 개, 크레딧 조금).
- 커서: 녹화에는 마우스가 안 찍혀서 화살표를 그려 넣고, 누를 때 작은 원이 퍼진다.
- 「다시 업로드」 앞의 표 칸 고치기는 사람이 고른다: 창에서 직접 고치고 「다시 업로드」를 누르면 스크립트가 이어 간다 (녹화는 계속).
- 「PDF 저장」은 인쇄 창이 녹화를 막아서 가리키기만 한다.
- 찍은 뒤 실제 DB에는 질문·북마크·고쳐 올린 보충 자료가 남는다. 시작 상태로 되돌리기: python -X utf8 -m tools.demo_reset 88240 --apply

사용:
  python -X utf8 -m tools.demo_record --list
  python -X utf8 -m tools.demo_record --reset                      # 모든 장면, 확장의 「처음 상태로」를 먼저
  python -X utf8 -m tools.demo_record --scene lecture1             # 한 장면만 다시
  python -X utf8 -m tools.demo_record --scene upload --mp4 D:\\강의\\11주차1.mp4
  python -X utf8 -m tools.demo_record --drive-only                 # 녹화하지 않고 창만 움직인다 (Win+Alt+R 등으로 직접 찍을 때)
"""
import argparse
import json
import math
import re
import shutil
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
OUT = ROOT / "output" / "demo_record"
SERVER = "http://127.0.0.1:8790"
COURSE = "88240"
COURSE_URL = f"https://snowboard.sookmyung.ac.kr/course/view.php?id={COURSE}"
W, H = 1920, 1080

# guide-script.js와 같은 질문과 누를 곳 (실제 SNOWBOARD에서 대조한 선택자, facts F153)
Q_HOME = "기말고사 언제고 범위가 어디까지예요?"
Q_SEARCH = "고정 리스료"
Q_HERE, Q_TERM, Q_OUTSIDE = "여기 이해가 안 돼요", "내재이자율이 뭐예요?", "시장금리 변동이 큰 계약은 내재이자율을 어떻게 산정하나요?"
SEARCH_AT = 61 * 60                       # 검색 결과 중 61분 근처를 누른다
LINK = "li.modtype_xncommons:not([data-sm-saved]) a.aalink"

SCENES = {
    "upload": "교수 · F9 → 자료·활동 추가 → 콘텐츠메이커 → 11주차 → MP4 올리기 → 동의 → 완료 → 진행 화면",
    "home": "학생 · F9 → 강좌 홈 마스코트 → 기말고사 질문 → 공지 칩 → 닫기",
    "lecture1": "학생 · 11주차(1) → 챕터 단추 → 「고정 리스료」 검색 → 61분 → 질문 셋(근거 칩·예시로·북마크·Q&A 탭) → 단원 정리 → 북마크",
    "report": "교수 · F9 → 학생 질문 리포트 → 11주차(1) → 구간 그래프 → 주제 → PDF 저장 가리키기 → 보충 자료 고치기(손으로) → 다시 업로드",
    "review": "학생 · F9 → 11주차(2) 「보충」 → 재생 → 복습하기 → 보충 자료 북마크 → 내 학습 기록",
    "analysis": "교수 · F9 → 학생 질문 리포트 → 분석 보기 → 학기 전체 → 학기말 리포트 훑기",
}

# 녹화에 그려 넣는 커서 (맨 위 문서에만). 실제 마우스 이벤트는 iframe 안으로 가므로 위치는 파이썬이 직접 옮긴다.
CURSOR_JS = r"""
(() => {
  if (window.top !== window || window.__recCursor) return;
  window.__recCursor = true;
  const svg = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M3 2 L3 18 L7.5 14 L10.5 20.5 L13 19.4 L10.1 13 L16 13 Z" fill="#111" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/></svg>';
  let x = -60, y = -60;
  const mk = () => {
    let c = document.getElementById("__rec_cursor");
    if (!c && document.documentElement) {
      c = document.createElement("div"); c.id = "__rec_cursor"; c.innerHTML = svg;
      c.style.cssText = "position:fixed;left:-60px;top:-60px;width:22px;height:22px;margin:-2px 0 0 -3px;pointer-events:none;z-index:2147483647";
      document.documentElement.appendChild(c);
    }
    return c;
  };
  window.__recMove = (nx, ny) => { x = nx; y = ny; const c = mk(); if (c) { c.style.left = x + "px"; c.style.top = y + "px"; } };
  window.__recClick = () => {
    const r = document.createElement("div");
    r.style.cssText = `position:fixed;left:${x - 14}px;top:${y - 14}px;width:28px;height:28px;border-radius:50%;border:2px solid rgba(229,72,77,.75);pointer-events:none;z-index:2147483646;transform:scale(.4);opacity:1;transition:transform .45s ease-out,opacity .45s ease-out`;
    document.documentElement.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = "scale(1.2)"; r.style.opacity = "0"; });
    setTimeout(() => r.remove(), 600);
  };
  document.addEventListener("mousemove", (e) => window.__recMove(e.clientX, e.clientY), true);
})();
"""


class Stop(Exception):
    """장면을 더 진행할 수 없다 (찾는 것이 안 나왔다)."""


def clock_sec(text: str):
    """학습 도구 검색 결과의 시각 글자(「1:01:05」, 「59:30」)를 초로. 못 읽으면 None."""
    parts = (text or "").strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    n = 0
    for p in parts:
        n = n * 60 + int(p)
    return n


def closest_row(times: list, want: int):
    """검색 결과 시각들 중 want초에 가장 가까운 줄의 번호. 읽은 시각이 없으면 0 (첫 결과)."""
    known = [(abs(t - want), i) for i, t in enumerate(times) if t is not None]
    return min(known)[1] if known else 0


def scene_order(only: str | None) -> list:
    if only is None:
        return list(SCENES)
    names = [s.strip() for s in only.split(",") if s.strip()]
    bad = [s for s in names if s not in SCENES]
    if bad:
        raise SystemExit(f"없는 장면: {', '.join(bad)} (있는 것: {', '.join(SCENES)})")
    return names


def server_ok() -> tuple:
    """(서버가 켜져 있나, 시연 모드가 켜져 있나). 서버를 켜거나 끄지 않고 읽기만 한다."""
    try:
        with urllib.request.urlopen(f"{SERVER}/health", timeout=3) as r:
            up = r.status == 200
    except Exception:
        return False, False
    try:
        with urllib.request.urlopen(f"{SERVER}/demo", timeout=3) as r:
            return up, bool(json.loads(r.read().decode("utf-8")).get("on"))
    except Exception:
        return up, False


class Rec:
    def __init__(self, ctx, page, pace: float):
        self.ctx, self.page, self.pace = ctx, page, pace
        self.x, self.y = W * 0.6, H * 0.55
        self.extra = []                                                      # 장면 중에 열렸다 닫힌 탭 (Q&A 글쓰기): 녹화를 따로 남긴다

    # ---- 기다리기와 찾기 (확장 화면은 iframe·shadow root 안에 있어서 모든 프레임을 본다) ----
    def wait(self, sec: float):
        self.page.wait_for_timeout(int(sec * 1000 * self.pace))

    def frame(self, part: str, timeout: float = 30):
        end = time.time() + timeout
        while time.time() < end:
            for fr in self.page.frames:
                if part in fr.url:
                    return fr
            self.page.wait_for_timeout(250)
        raise Stop(f"프레임 {part}")

    def find(self, sel: str, text: str | None = None, timeout: float = 30, frame=None):
        end = time.time() + timeout
        while True:
            for fr in ([frame] if frame else self.page.frames):
                try:
                    loc = fr.locator(sel)
                    if text:
                        loc = loc.filter(has_text=text)
                    for i in range(loc.count() - 1, -1, -1):          # 보이는 것 중 마지막 (가장 최근 답의 단추)
                        if loc.nth(i).is_visible():
                            return loc.nth(i)
                except Exception:
                    pass                                                   # 그 사이에 사라진 프레임
            if time.time() >= end:
                raise Stop(f"{sel} {text or ''}".strip())
            self.page.wait_for_timeout(300)

    # ---- 커서 ----
    def _cursor(self, x, y):
        try:
            self.page.evaluate("([x, y]) => window.__recMove && window.__recMove(x, y)", [x, y])
        except Exception:
            pass

    def move(self, x: float, y: float):
        d = math.hypot(x - self.x, y - self.y)
        n = max(6, min(28, int(d / 45)))
        for k in range(1, n + 1):
            e = 0.5 - math.cos(math.pi * k / n) / 2                           # 천천히 출발해 천천히 멈춘다
            px, py = self.x + (x - self.x) * e, self.y + (y - self.y) * e
            self.page.mouse.move(px, py)
            self._cursor(px, py)
            self.page.wait_for_timeout(14)
        self.x, self.y = x, y

    def point(self, loc, dx: float = 0.5, dy: float = 0.5):
        loc.scroll_into_view_if_needed(timeout=5000)
        b = loc.bounding_box()
        if not b:
            raise Stop("위치를 못 읽음")
        self.move(b["x"] + b["width"] * dx, b["y"] + b["height"] * dy)
        return b

    def click(self, sel: str, text: str | None = None, timeout: float = 30, frame=None, after: float = 0.8):
        loc = self.find(sel, text, timeout, frame)
        self.point(loc)
        self.wait(0.25)
        self._click_mark()
        self.page.mouse.click(self.x, self.y)
        self.wait(after)
        return loc

    def _click_mark(self):
        try:
            self.page.evaluate("() => window.__recClick && window.__recClick()")
        except Exception:
            pass

    def hover(self, sel: str, text: str | None = None, hold: float = 1.5, timeout: float = 30, frame=None):
        loc = self.find(sel, text, timeout, frame)
        self.point(loc)
        self.wait(hold)
        return loc

    def choose(self, sel: str, label: str):
        """고르는 칸: 목록 창은 녹화에 안 찍혀서 칸을 가리키고 누르는 표시만 한 뒤 값을 바꾼다."""
        loc = self.find(sel)
        self.point(loc)
        self.wait(0.3)
        self._click_mark()
        value = loc.evaluate("(s, t) => { const o = [...s.options].find((x) => x.textContent.includes(t)); return o ? o.value : null; }", label)
        if value is None:
            raise Stop(f"고를 항목 {label}")
        loc.select_option(value=value)
        self.wait(1.2)

    def typed(self, text: str):
        self.page.keyboard.type(text, delay=int(85 * self.pace))

    def key(self, k: str, after: float = 1.0):
        self.page.keyboard.press(k)
        self.wait(after)

    def wheel(self, dy: int, steps: int = 6):
        for _ in range(steps):
            self.page.mouse.wheel(0, dy / steps)
            self.page.wait_for_timeout(int(120 * self.pace))

    # ---- 질문창 ----
    def ask(self, panel_part: str, text: str, timeout: float = 150):
        fr = self.frame(panel_part)
        n = fr.locator(".msg.bot").count()
        self.click("#input", frame=fr, after=0.3)
        self.typed(text)
        self.wait(0.5)
        self.key("Enter", after=0.3)
        self.answer(fr, n, timeout)
        return fr

    def answer(self, fr, n: int, timeout: float = 150):
        """새 답이 끝날 때까지: 입력 중 표시가 없고 마지막 답이 2초 동안 그대로."""
        end, prev, same = time.time() + timeout, None, 0
        while time.time() < end:
            try:
                cnt = fr.locator(".msg.bot").count()
                cur = fr.locator(".msg.bot").last.inner_html() if cnt else ""
                busy = fr.locator(".typing").count() > 0
            except Exception:
                cnt, cur, busy = 0, "", True
            same = same + 1 if (cnt > n and not busy and cur == prev) else 0
            if same >= 4:
                return
            prev = cur
            self.page.wait_for_timeout(500)
        raise Stop("답이 끝나지 않음")

    # ---- 강좌 화면과 역할 ----
    def role(self, r: str):
        sw = self.ctx.service_workers[0]
        sw.evaluate("(r) => chrome.storage.local.get('snowmateGuide').then((v) => chrome.storage.local.set({ snowmateRole: r, snowmateGuide: { step: 0, tpl: {}, ...(v.snowmateGuide || {}), on: false } }))", r)

    def course(self):
        self.page.goto(COURSE_URL)
        self.page.wait_for_selector("#page-content", timeout=60000)
        self.wait(1.5)
        self._cursor(self.x, self.y)

    def f9(self, want: str):
        """F9로 역할을 바꾸는 모습을 찍는다. 바뀐 화면이 그려질 때까지 기다린다."""
        self.key("F9", after=0.5)
        sel = ".snowmate-fab" if want == "instructor" else "#snowmate-home-btn"
        self.find(sel, timeout=20)
        self.wait(1.5)

    def open_lecture(self, label: str):
        """강좌 화면의 강의 줄을 누르고 영상 페이지(viewer.php)가 될 때까지. 새 창으로 열리면 그 창으로 옮긴다."""
        before = set(self.ctx.pages)
        self.click(LINK, label, after=1.0)
        end = time.time() + 40
        while time.time() < end:
            new = [p for p in self.ctx.pages if p not in before]
            if new:
                raise Stop("강의가 새 창으로 열림 (녹화는 한 창만 찍는다)")
            if "viewer.php" in self.page.url:
                break
            if "xncommons/view.php" in self.page.url:                   # 안내 페이지라면 「콘텐츠 보기」
                try:
                    self.click('a[href*="viewer.php"]', timeout=5, after=1.0)
                except Stop:
                    pass
            self.page.wait_for_timeout(500)
        self.frame("cmaker.sookmyung.ac.kr/em/", timeout=40)
        self._cursor(self.x, self.y)

    def player(self):
        return self.frame("cmaker.sookmyung.ac.kr/em/")

    def play(self):
        pf = self.player()
        btn = self.find(".vc-pctrl-play-pause-btn", frame=pf, timeout=40)
        if "vc-pctrl-on-playing" not in (btn.get_attribute("class") or ""):
            self.click(".vc-pctrl-play-pause-btn", frame=pf, after=1.0)

    def snowflake(self):
        """플레이어 오른쪽의 눈송이 손잡이: 마우스를 올리면 깨어나고 챕터 단추가 뜬다."""
        pf = self.player()
        self.hover(".snowmate-btn", frame=pf, hold=0.8, timeout=60)
        return pf


# ---- 장면 ----
def scene_upload(r: Rec, a):
    r.role("student"); r.course(); r.wait(1)
    r.f9("instructor")
    r.click('.snowmate-fab[title="자료·활동 추가"]')
    r.click("button.snowmate-pop-item", "강의자료")
    r.click("button.snowmate-pop-item", "콘텐츠메이커")
    r.click("button.snowmate-pop-item", "11주차")
    r.click("button.ap-pickbtn", "선택", after=1.2)
    r.click("button.kcard", "MP4 동영상", after=1.0)
    if a.mp4:
        with r.page.expect_file_chooser(timeout=10000) as fc:
            r.click("button.btn.primary.big", "저작도구 콘텐츠 업로드", after=0.3)
        fc.value.set_files(a.mp4)
    else:
        r.hover("button.btn.primary.big", "저작도구 콘텐츠 업로드", hold=0.5)
        print("  → 창에서 「저작도구 콘텐츠 업로드」를 누르고 MP4를 골라 주세요 (5분 기다림)")
    r.find("#consent", timeout=300 if not a.mp4 else 30)
    r.wait(1.5)
    r.click("#consent", after=0.8)
    r.click("button.btn.primary", "완료", after=1.0)
    r.wait(a.upload_wait)


def scene_home(r: Rec, a):
    r.role("instructor"); r.course(); r.wait(1)
    r.f9("student")
    r.click("#snowmate-home-btn", after=1.5)
    fr = r.ask("panel.html", Q_HOME)
    r.wait(1.5)
    try:
        r.hover(".chip-doc", hold=2.5, frame=fr, timeout=5)                 # 공지 칩
    except Stop:
        r.wait(2.5)
    r.click("#close", frame=fr, after=1.5)


def scene_lecture1(r: Rec, a):
    r.role("student"); r.course(); r.wait(1)
    r.hover(LINK, "11주차(1)", hold=2.0)                                    # 체크 표시를 가리킨다
    r.open_lecture("11주차(1)")
    r.wait(2)
    r.play()
    r.wait(4)
    pf = r.snowflake()
    r.click(".snowmate-chapter:not([hidden])", frame=pf, after=1.2)
    tf = r.frame("tools.html")
    r.click(".searchin", frame=tf, after=0.3)
    r.typed(Q_SEARCH)
    r.find("button.row-item", frame=tf, timeout=30)
    r.wait(1.5)
    rows = tf.locator("button.row-item")
    times = [clock_sec(rows.nth(i).locator(".ch-time").inner_text()) for i in range(rows.count())]
    row = rows.nth(closest_row(times, SEARCH_AT))
    r.point(row); r.wait(0.4); r._click_mark(); r.page.mouse.click(r.x, r.y)
    r.wait(3)
    r.snowflake()
    r.click(".snowmate-btn", frame=pf, after=1.5)
    fr = r.ask("panel.html", Q_HERE)
    r.wait(3)
    fr = r.ask("panel.html", Q_TERM)
    r.wait(2)
    r.click(".chip-slide, .chip-doc", frame=fr, after=3)
    n = fr.locator(".msg.bot").count()
    r.click("button.follow", "예시로", frame=fr, after=0.5)
    r.answer(fr, n)
    r.wait(2)
    r.click('button.tool[aria-label="북마크"]', frame=fr, after=1.5)
    fr = r.ask("panel.html", Q_OUTSIDE)
    r.wait(3)
    before = set(r.ctx.pages)
    r.click(".outside-ask button, .outside-ask a", frame=fr, after=1.0)
    end = time.time() + 15
    while time.time() < end and not [p for p in r.ctx.pages if p not in before]:
        r.page.wait_for_timeout(300)
    for p in [p for p in r.ctx.pages if p not in before]:                     # Q&A 글쓰기 탭: 보여 주기만 하고 등록하지 않는다
        p.wait_for_timeout(int(5000 * r.pace))
        r.extra.append(p)
        p.close()
    r.page.bring_to_front()
    r.wait(1)
    r.click("#close", frame=fr, after=1.0)
    r.player().evaluate("() => document.querySelectorAll('video').forEach((v) => { if (v.duration) { v.currentTime = Math.max(0, v.duration - 3); v.play().catch(() => {}); } })")
    tf = r.frame("tools.html", timeout=40)
    r.click("button.end-btn", "단원 정리", frame=tf, timeout=40, after=2)
    r.find('button.bm[aria-label="북마크"]', frame=tf, timeout=150)
    r.wait(4)
    r.click('button.bm[aria-label="북마크"]', frame=tf, after=2)


def scene_report(r: Rec, a):
    r.role("student"); r.course(); r.wait(1)
    r.f9("instructor")
    r.click("#snowmate-entry", after=3)
    r.choose("select.select", "11주차(1)")
    r.wait(2)
    try:                                                                     # 질문이 몰린 구간 그래프: 60~75분 쪽을 천천히 훑는다
        chart = r.find(".chart-body", timeout=10)
        r.point(chart, 0.72, 0.6); r.wait(1.0)
        r.point(chart, 0.88, 0.6); r.wait(1.5)
    except Stop:
        pass
    r.wheel(500)
    r.wait(2)
    r.click("button.trow", after=3)
    r.hover("button.btn", "PDF 저장", hold=2)
    r.click("button.btn", "고치기", after=3)
    r.find("button.btn.primary", "업로드", timeout=60)
    print("  → 창에서 표 칸 하나를 고치고 「다시 업로드」를 눌러 주세요 (10분 기다림, 녹화는 계속)")
    end = time.time() + 600
    while time.time() < end:
        st = r.page.evaluate("""() => { const all = []; const walk = (root) => { root.querySelectorAll('*').forEach((e) => { if (e.shadowRoot) walk(e.shadowRoot); all.push(e); }); }; walk(document);
                                   return all.some((e) => /^업로드했습니다/.test((e.textContent || '').trim()) && e.children.length === 0); }""")
        if st:
            break
        r.page.wait_for_timeout(500)
    else:
        raise Stop("「다시 업로드」를 기다리다 끝남")
    r.wait(3)


def scene_review(r: Rec, a):
    r.role("instructor"); r.course(); r.wait(1)
    r.f9("student")
    link = r.find(LINK, "11주차(2)")
    link.scroll_into_view_if_needed()
    try:
        r.hover(".snowmate-sup", hold=2, timeout=5)
    except Stop:
        r.hover(LINK, "11주차(2)", hold=2)
    r.open_lecture("11주차(2)")
    r.wait(2)
    r.play()
    tf = r.frame("tools.html", timeout=60)
    r.click("button.end-btn", "복습하기", frame=tf, timeout=60, after=3)
    r.click('button.sp-act[aria-label="북마크"]', timeout=60, after=2)
    r.wait(2)
    r.course()
    r.click("#snowmate-mylog-entry", after=3)
    r.wheel(600)
    r.wait(3)


def scene_analysis(r: Rec, a):
    r.role("student"); r.course(); r.wait(1)
    r.f9("instructor")
    r.click("#snowmate-entry", after=3)
    r.choose("select.select", "11주차(1)")
    r.wait(2)
    r.click("button.btn", "분석 보기", after=4)
    r.key("Escape", after=1.5)
    r.choose("select.select", "학기 전체")
    r.wait(4)
    r.wheel(700); r.wait(2)
    r.wheel(700); r.wait(3)


RUN = {"upload": scene_upload, "home": scene_home, "lecture1": scene_lecture1, "report": scene_report, "review": scene_review, "analysis": scene_analysis}


def wait_login(ctx, page):
    page.goto(COURSE_URL)
    if "course/view.php" in page.url and page.locator("#page-content").count():
        return
    print("열린 창에서 SNOWBOARD에 로그인해 주세요. 로그인하면 재무회계 강좌로 가서 이어 갑니다 (10분 기다림).")
    end = time.time() + 600
    while time.time() < end:
        for p in ctx.pages:
            try:
                if "course/view.php" in p.url and p.locator("#page-content").count():
                    return
            except Exception:
                pass
        page.wait_for_timeout(1000)
        if "login" not in page.url and "course/view.php" not in page.url:
            try:
                page.goto(COURSE_URL)
            except Exception:
                pass
    raise SystemExit("로그인을 기다리다 끝났어요.")


def reset_extension(ctx):
    """툴바 팝업의 「처음 상태로」와 같은 일 (두 번 눌러야 실행되는 단추를 그대로 누른다)."""
    ext_id = ctx.service_workers[0].url.split("/")[2]
    p = ctx.new_page()
    p.goto(f"chrome-extension://{ext_id}/popup.html")
    p.click("#resetLog"); p.wait_for_timeout(900); p.click("#resetLog")
    for _ in range(40):
        if re.search("돌렸습니다|비웠습니다", p.locator("#resetMsg").inner_text()):
            break
        p.wait_for_timeout(500)
    print("  확장: " + (p.locator("#resetMsg").inner_text() or "처음 상태로 (결과 글 없음)"))
    return p


def finish_page(p, path: Path | None):
    """페이지를 닫고 녹화를 path로 옮긴다 (path가 없으면 지운다)."""
    v = p.video
    try:
        p.close()
    except Exception:
        pass
    if not v:
        return
    try:
        if path:
            v.save_as(str(path))
        v.delete()
    except Exception as e:
        print(f"  녹화 저장 실패 {path}: {e}")


def main():
    ap = argparse.ArgumentParser(description="시연 영상을 장면별로 찍는다")
    ap.add_argument("--list", action="store_true", help="장면 목록만 보인다")
    ap.add_argument("--scene", help="찍을 장면 (쉼표로 여러 개). 없으면 전부 순서대로")
    ap.add_argument("--reset", action="store_true", help="찍기 전에 확장의 「처음 상태로」 (보충 자료 알림 같은 한 번만 뜨는 것을 다시 보이게)")
    ap.add_argument("--mp4", help="업로드 장면에서 고를 MP4 (없으면 창에서 직접 고른다)")
    ap.add_argument("--upload-wait", type=float, default=25, help="업로드 장면에서 진행 화면을 찍는 초")
    ap.add_argument("--pace", type=float, default=1.0, help="쉬는 시간 배수 (1.5면 더 천천히)")
    ap.add_argument("--drive-only", action="store_true", help="녹화하지 않고 창만 움직인다")
    a = ap.parse_args()
    if a.list:
        for k, v in SCENES.items():
            print(f"{k:9} {v}")
        return
    order = scene_order(a.scene)
    if a.mp4 and not Path(a.mp4).is_file():
        raise SystemExit(f"MP4가 없어요: {a.mp4}")
    up, demo = server_ok()
    if not up:
        raise SystemExit(f"서버가 꺼져 있어요 ({SERVER}). 서버를 켠 뒤 다시 실행해 주세요.")
    if not demo:
        print("주의: 시연 모드가 꺼져 있어요 (가상 질문이 리포트에 안 보입니다). 툴바 팝업에서 켤 수 있어요.")
    stamp = datetime.now().strftime("%m%d-%H%M%S")
    out = OUT / stamp
    raw = OUT / "raw"
    if not a.drive_only:
        out.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        opts = dict(headless=False, args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--no-first-run",
                                          "--autoplay-policy=no-user-gesture-required", f"--window-size={W},{H + 90}"])
        if a.drive_only:
            opts["no_viewport"] = True
        else:
            opts.update(viewport={"width": W, "height": H}, record_video_dir=str(raw), record_video_size={"width": W, "height": H})
        ctx = p.chromium.launch_persistent_context(str(OUT / "profile"), **opts)
        ctx.add_init_script(CURSOR_JS)
        if not ctx.service_workers:
            ctx.wait_for_event("serviceworker", timeout=15000)
        first = ctx.pages[0] if ctx.pages else ctx.new_page()
        wait_login(ctx, first)
        if a.reset:
            finish_page(reset_extension(ctx), None)
        finish_page(first, None)
        done, failed = [], []
        for i, name in enumerate(order, 1):
            print(f"[{i}/{len(order)}] {name}: {SCENES[name]}")
            page = ctx.new_page()
            r = Rec(ctx, page, a.pace)
            ok = True
            try:
                RUN[name](r, a)
                r.wait(1.5)
            except Exception as e:                                                 # 찾던 것이 안 나왔다: 그때까지 찍은 것은 남긴다
                ok = False
                failed.append(name)
                print(f"  멈춤: {str(e)[:200]}")
            tag = "" if ok else "-멈춤"
            pages = [pg for pg in ctx.pages if pg is not page]
            finish_page(page, None if a.drive_only else out / f"{i:02d}-{name}{tag}.webm")
            for k, pg in enumerate(r.extra, 1):                                    # 장면 중에 열린 탭 (Q&A 글쓰기)
                if pg.video and not a.drive_only:
                    try:
                        pg.video.save_as(str(out / f"{i:02d}-{name}-tab{k}.webm")); pg.video.delete()
                    except Exception as e:
                        print(f"  탭 녹화 저장 실패: {e}")
            for pg in pages:                                                        # 장면이 남긴 다른 창은 닫는다
                finish_page(pg, None)
            if ok:
                done.append(name)
        ctx.close()
    shutil.rmtree(raw, ignore_errors=True)
    print(f"\n찍음: {', '.join(done) or '없음'}" + (f" · 멈춤: {', '.join(failed)}" if failed else ""))
    if not a.drive_only:
        print(f"파일: {out}")
    print("실제 DB에 질문·북마크가 남았어요. 시작 상태로: python -X utf8 -m tools.demo_reset 88240 --apply")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
