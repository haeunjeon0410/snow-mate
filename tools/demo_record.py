"""시연 영상을 장면별로 찍는다 (편집용 원본). 대본 순서: 재무회계 11주차(1) → 11주차(2).

확장을 넣은 크롬 창을 따로 띄워 전체화면(주소 줄·탭 없이)으로 실제 SNOWBOARD에서 대본대로 누르고 질문을 한 글자씩 친다.
화면은 크롬 배율 80%(--zoom, 하은 님이 평소 쓰는 배율). 녹화는 모니터 화면 그대로(ffmpeg 화면 녹화, 진짜 마우스 커서 포함) 장면마다 mp4 하나.
- 커서: 진짜 마우스 커서를 사람처럼 천천히 옮긴다. 찍는 동안 마우스·키보드를 건드리지 않는다 (화면 녹화라 다른 창이 뜨면 같이 찍힌다).
- 로그인: 처음 한 번 열린 창에서 직접 한다 (이 스크립트는 비밀번호를 치지 않는다). 쿠키를 output/demo_record/profile에 적어 둔다(git 밖).
- 서버: 지금 켜져 있는 서버(127.0.0.1:8790)를 그대로 쓴다. 끄지 않는다. 질문은 실제 모델이 답한다(질문 셋과 보충 자료 초안 하나, 크레딧 조금).
- 보충 자료(report 장면)는 눈송이의 「만들기」 제안에서 새로 만든다. 그 제안은 올린 자료가 없는 강의에만 뜨므로, 장면 앞에서 11주차(1)에 올린 자료를 내린다
  (tools/demo_reset.take_down: 적어 둔 시작 상태에 있어 되돌릴 수 있는 것만. 서버와 같은 DB를 직접 고친다). 올린 뒤에는 시작 상태의 가상 반응(본 학생·북마크·관련 질문)을
  새 자료에 붙인다(demo_reset.lend_reactions): 방금 올린 자료는 반응이 0이라 「분석 보기」가 비어 보인다. 영상의 시작 자막이 가상 데이터임을 밝힌다.
- 초안을 고치고 「업로드」를 누르는 것은 사람이 한다: 창에서 직접 고치고 누르면 스크립트가 이어 간다 (녹화는 계속). --auto-upload면 고치지 않고 바로 올린다(흐름 확인용).
- 편집용: 장면마다 같은 이름의 .srt에 단계 이름과 시각을 적는다 (편집 프로그램에 자막으로 불러오면 자를 곳이 보인다). 장면 앞뒤에 2초씩 멈춘 화면.
- 찍은 뒤 실제 DB에는 질문·북마크·새로 올린 보충 자료(와 거기 붙인 가상 반응)가 남는다. 시작 상태로 되돌리기: python -X utf8 -m tools.demo_reset 88240 --apply

사용:
  python -X utf8 -m tools.demo_record --list
  python -X utf8 -m tools.demo_record --reset                      # 모든 장면, 확장의 「처음 상태로」를 먼저
  python -X utf8 -m tools.demo_record --scene lecture1             # 한 장면만 다시
  python -X utf8 -m tools.demo_record --scene upload --mp4 D:\\강의\\11주차1.mp4
  python -X utf8 -m tools.demo_record --no-record                  # 녹화하지 않고 창만 움직인다 (흐름 확인)
"""
import argparse
import json
import math
import random
import re
import subprocess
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
W, H = 1440, 810                          # 처음 창 크기. 띄운 뒤 전체화면으로 바꾼다(fit_window)

# 대본의 질문(eval/demo_script_check.py의 CASES와 같은 글, 답은 거기서 확인)과 누를 곳 (실제 SNOWBOARD에서 대조한 선택자, facts F153)
Q_HOME = "기말고사 언제고 범위가 어디까지예요?"
Q_SEARCH = "고정 리스료"
Q_HERE, Q_OUTSIDE = "여기 이해가 안 돼요", "세일 앤 리스백 거래는 어떻게 회계처리하나요?"
L1, L2 = "11주차(1)", "11주차(2)"            # 질문하는 강의와 그 다음 강의 (보충 자료는 L1에 올리고 L2를 열 때 보인다)
SEARCH_AT = 61 * 60                       # 검색 결과 중 61분 근처를 누른다
LINK = "li.modtype_xncommons:not([data-sm-saved]) a.aalink"

SCENES = {                                # 완성 영상 기준 길이 (합쳐서 5~7분). 답을 기다리는 시간은 편집에서 줄인다
    "upload": "교수 ~40초 · F9 → 자료·활동 추가 → 콘텐츠메이커 → 11주차 → MP4 올리기 → 동의 → 완료 → 자동 생성 진행 화면",
    "home": "학생 ~40초 · F9 → 강좌 홈 마스코트 → 기말고사 질문 → 공지 칩(원문 탭) → 닫기",
    "lecture1": "학생 ~2분 · 11주차(1) → 챕터로 나뉜 재생 막대 → 「고정 리스료」 검색 → 61분 → 「여기 이해가 안 돼요」 → 근거(시점 칩·쪽 화면·크게 보기) → 북마크 → 강의 밖 질문 → Q&A 탭 → 단원 정리 → 북마크",
    "report": "교수 ~2분 · F9 → 학생 질문 리포트 → 11주차(1) → 구간 그래프 → 「고정 리스료」 질문이 든 주제 → 눈송이의 「만들기」 → 초안 만들기 → 항목의 근거 → 고치기(손으로) → 업로드",
    "review": "학생 ~50초 · F9 → 11주차(2) 「보충」 → 재생 → 복습하기 → 보충 자료와 자주 나온 질문 → 북마크 → 내 학습 기록",
    "analysis": "교수 ~40초 · F9 → 학생 질문 리포트 → 분석 보기 → 학기 전체 → 학기말 리포트 훑기",
}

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


def srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt(marks: list, end: float) -> str:
    """[(초, 단계 이름)] → SRT. 단계 하나가 다음 단계 직전까지 (마지막은 영상 끝까지)."""
    out = []
    for i, (t, label) in enumerate(marks):
        until = marks[i + 1][0] if i + 1 < len(marks) else max(end, t + 2)
        out.append(f"{i + 1}\n{srt_time(t)} --> {srt_time(max(t + 0.5, until - 0.05))}\n{label}\n")
    return "\n".join(out)


def scene_order(only: str | None) -> list:
    if only is None:
        return list(SCENES)
    names = [s.strip() for s in only.split(",") if s.strip()]
    bad = [s for s in names if s not in SCENES]
    if bad:
        raise SystemExit(f"없는 장면: {', '.join(bad)} (있는 것: {', '.join(SCENES)})")
    return names


def set_zoom(profile: Path, zoom: float):
    """크롬 기본 확대 배율을 프로필에 적는다 (설정 → 모양 → 페이지 확대/축소와 같은 값, 확장 화면에도 같이 적용). 크롬이 꺼져 있을 때만."""
    pref = profile / "Default" / "Preferences"
    pref.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(pref.read_text(encoding="utf-8")) if pref.exists() else {}
    except Exception:
        data = {}
    data.setdefault("partition", {})["default_zoom_level"] = {"x": math.log(zoom) / math.log(1.2)}          # 크롬의 확대 단계는 1.2의 거듭제곱
    data["partition"].pop("per_host_zoom_levels", None)                                                     # 사이트별로 따로 바꾼 배율은 지운다
    data.setdefault("profile", {}).update(exit_type="Normal", exited_cleanly=True)                           # 지난번이 멈췄어도 「페이지를 복원하시겠습니까?」를 띄우지 않는다
    pref.write_text(json.dumps(data), encoding="utf-8")


def dpi_aware():
    """이 프로세스가 실제 픽셀로 커서를 옮기게 (윈도우 배율 125·150%에서도)."""
    try:
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))          # PER_MONITOR_AWARE_V2
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class Cursor:
    """진짜 마우스 커서 (윈도우). 화면 녹화에 그대로 찍힌다. 누르기는 크롬에 직접 보낸다(초점이 다른 창에 있어도 안전하게)."""
    def __init__(self):
        import ctypes
        self.u = ctypes.windll.user32
        pt = ctypes.wintypes.POINT() if hasattr(ctypes, "wintypes") else None
        try:
            import ctypes.wintypes as wt
            pt = wt.POINT()
            self.u.GetCursorPos(ctypes.byref(pt))
            self.x, self.y = float(pt.x), float(pt.y)
        except Exception:
            self.x, self.y = 960.0, 600.0

    def glide(self, x: float, y: float, pace: float = 1.0):
        d = math.hypot(x - self.x, y - self.y)
        if d < 1:
            return
        dur = min(0.9, 0.22 + d / 2600) * pace                                    # 먼 곳은 조금 더 오래, 그래도 1초 안
        n = max(8, int(dur / 0.008))
        sx, sy = self.x, self.y
        bend = random.uniform(-0.06, 0.06) * d                                     # 자로 그은 직선이 아니라 살짝 휘게
        for k in range(1, n + 1):
            t = k / n
            e = t * t * (3 - 2 * t)                                                # 천천히 출발해 천천히 멈춘다
            ox = -(y - sy) / d * bend * math.sin(math.pi * t)
            oy = (x - sx) / d * bend * math.sin(math.pi * t)
            self.u.SetCursorPos(int(round(sx + (x - sx) * e + ox)), int(round(sy + (y - sy) * e + oy)))
            time.sleep(dur / n)
        self.u.SetCursorPos(int(round(x)), int(round(y)))
        self.x, self.y = x, y


def chrome_front(page) -> bool:
    """녹화하는 크롬 창을 윈도우 맨 앞으로. 화면 녹화라 다른 창이 앞에 있으면 그 창이 찍힌다(12/02: Claude 앱이 찍혔다).
    창 제목을 잠깐 바꿔 그 창을 찾고, Alt를 한 번 눌렀다 떼서 윈도우의 「앞으로 가져오기 막기」를 푼다. 맨 앞이 되면 True."""
    import ctypes
    u = ctypes.windll.user32
    tag = f"snowmate-rec-{random.randint(10**8, 10**9)}"
    old = page.evaluate("document.title")
    page.evaluate("(t) => { document.title = t; }", tag)
    hwnd = 0
    for _ in range(20):
        hwnd = u.FindWindowW(None, f"{tag} - Chromium") or u.FindWindowW(None, tag)
        if not hwnd:
            buf, found = ctypes.create_unicode_buffer(512), []
            cb = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def each(h, _):
                u.GetWindowTextW(h, buf, 512)
                if buf.value.startswith(tag):
                    found.append(h)
                return True
            u.EnumWindows(cb(each), 0)
            hwnd = found[0] if found else 0
        if hwnd:
            break
        time.sleep(0.15)
    page.evaluate("(t) => { document.title = t; }", old)
    if not hwnd:
        return False
    u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)                    # Alt
    u.ShowWindow(hwnd, 9)                                                          # SW_RESTORE (전체화면은 그대로)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    page.__dict__["_rec_hwnd"] = hwnd
    return u.GetForegroundWindow() == hwnd


def still_front(page) -> bool:
    import ctypes
    h = page.__dict__.get("_rec_hwnd")
    return bool(h) and ctypes.windll.user32.GetForegroundWindow() == h


def fit_window(page, zoom: float):
    """주소 줄·탭 없는 전체화면."""
    cdp = page.context.new_cdp_session(page)
    win = cdp.send("Browser.getWindowForTarget")["windowId"]
    if cdp.send("Browser.getWindowBounds", {"windowId": win})["bounds"].get("windowState") != "fullscreen":
        cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "normal"}})
        page.wait_for_timeout(300)
        cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "fullscreen"}})
        page.wait_for_timeout(1200)
    m = page.evaluate("[innerWidth, innerHeight]")
    print(f"  화면: {m[0]}×{m[1]} (배율 {round(zoom * 100)}%)")


class ScreenRec:
    """모니터 화면 녹화 (진짜 커서 포함). GPU로 화면을 받아(ddagrab) 인텔 하드웨어 인코더(QSV)로 저장한다.
    GDI 캡처(gdigrab)는 화면 합성을 잠깐씩 멈춰 사이트까지 버벅여 보였고 커서도 크게 그렸다(12/02). QSV가 안 되면 CPU 인코더로."""
    MODES = (
        ["-init_hw_device", "d3d11va=dx", "-init_hw_device", "qsv=qs@dx", "-filter_hw_device", "dx", "-f", "lavfi", "-i", "ddagrab=framerate=30:draw_mouse=1",
         "-vf", "hwmap=derive_device=qsv,format=qsv", "-c:v", "h264_qsv", "-global_quality", "18"],
        ["-f", "lavfi", "-i", "ddagrab=framerate=30:draw_mouse=1,hwdownload,format=bgra", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"],
    )

    def __init__(self, path: Path):
        import imageio_ffmpeg
        self.path = path
        for args in self.MODES:
            self.p = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args, str(path)],
                                      stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            time.sleep(1.2)
            if self.p.poll() is None:
                break
        self.t0 = time.time()

    def stop(self):
        try:
            self.p.communicate(b"q", timeout=20)
        except Exception:
            self.p.kill()
        return self.path.exists() and self.path.stat().st_size > 0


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
    def __init__(self, ctx, page, pace: float, cursor):
        self.ctx, self.page, self.pace, self.cur = ctx, page, pace, cursor
        self.x, self.y = 0.0, 0.0                                            # 마지막으로 가리킨 곳 (페이지 좌표)
        self.t0, self.marks = time.time(), []                                # 녹화를 시작할 때 다시 잰다

    def step(self, label: str):
        """편집용 단계 표시 (.srt). 대본의 할 일과 같은 말로. 크롬이 맨 앞이 아니게 됐으면 멈춘다 (다른 창이 찍히지 않게)."""
        if self.page.__dict__.get("_rec_hwnd") and not still_front(self.page):
            raise Stop("다른 창이 앞으로 와서 멈췄어요 (화면 녹화에 다른 창이 찍히지 않게)")
        self.marks.append((time.time() - self.t0, label))
        print(f"   · {label}")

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

    def first(self, sel: str, timeout: float = 30):
        """보이는 것 중 첫째 (find는 마지막: 가장 최근 답의 단추). 본문 화면에서만."""
        end = time.time() + timeout
        while True:
            loc = self.page.locator(sel)
            for i in range(loc.count()):
                if loc.nth(i).is_visible():
                    return loc.nth(i)
            if time.time() >= end:
                raise Stop(sel)
            self.page.wait_for_timeout(300)

    # ---- 커서: 페이지 좌표(CSS) → 화면 픽셀. 전체화면이라 페이지가 화면 왼쪽 위에서 시작한다 ----
    def move(self, x: float, y: float):
        if self.cur:
            dpr = self.page.evaluate("devicePixelRatio")
            self.cur.glide(x * dpr, y * dpr, self.pace)
        self.page.mouse.move(x, y)                                             # 크롬에도 같은 자리를 알려 마우스를 올린 모양이 확실히 나오게
        self.x, self.y = x, y

    def settle(self, loc):
        """튀어나오는 중인 것(말풍선의 등장 동작)은 자리가 멈출 때까지 기다린다. 움직이는 중에 잰 자리로 가면 누르기가 빗나간다 (12/14: 「단원 정리」 단추)."""
        prev = None
        for _ in range(12):
            try:
                b = loc.bounding_box()
            except Exception:
                return
            if b and prev and all(abs(b[k] - prev[k]) < 0.5 for k in ("x", "y", "width", "height")):
                return
            prev = b
            self.page.wait_for_timeout(120)

    def point(self, loc, dx: float = 0.5, dy: float = 0.5):
        self.settle(loc)
        b = loc.bounding_box()
        vh = self.page.evaluate("innerHeight")
        if b and not (70 <= b["y"] and b["y"] + b["height"] <= vh - 70):          # 화면 밖이면 브라우저의 부드러운 스크롤로 가운데까지
            loc.evaluate("(e) => e.scrollIntoView({ behavior: 'smooth', block: 'center' })")
            self.page.wait_for_timeout(int(900 * self.pace))
        try:
            loc.scroll_into_view_if_needed(timeout=5000)
            b = loc.bounding_box()
        except Exception:                                                     # 가리키러 가는 사이 사라졌다 (마우스를 떼면 없어지는 말풍선 등)
            b = None
        if not b:
            raise Stop("위치를 못 읽음")
        self.move(b["x"] + b["width"] * dx, b["y"] + b["height"] * dy)
        return b

    def click(self, sel: str, text: str | None = None, timeout: float = 30, frame=None, after: float = 0.8):
        loc = self.find(sel, text, timeout, frame)
        self.point(loc)
        self.wait(0.25)
        self.page.mouse.click(self.x, self.y)
        self.wait(after)
        return loc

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
        end, value = time.time() + 20, None
        while value is None:                                                  # 목록은 화면이 뜬 뒤에 채워진다 (강의 목록을 서버에서 받는다)
            value = loc.evaluate("(s, t) => { const o = [...s.options].find((x) => x.textContent.includes(t)); return o ? o.value : null; }", label)
            if value is None:
                if time.time() >= end:
                    raise Stop(f"고를 항목 {label}")
                self.page.wait_for_timeout(300)
        loc.select_option(value=value)
        self.wait(1.2)

    def typed(self, text: str):
        """한 글자씩, 사람처럼 들쭉날쭉하게 (띄어쓰기 뒤에 조금 더 쉰다)."""
        for ch in text:
            self.page.keyboard.type(ch)
            self.page.wait_for_timeout(int(random.uniform(60, 135) * self.pace) + (110 if ch == " " else 0))

    def key(self, k: str, after: float = 1.0):
        self.page.keyboard.press(k)
        self.wait(after)

    def wheel(self, dy: int, sel: str | None = None, frame=None, hold: float = 1.0):
        """부드럽게 내린다. sel이 있으면 그 칸 안을 (질문창·시트처럼 따로 스크롤되는 곳)."""
        fr = frame or self.page.main_frame
        fr.evaluate("([s, dy]) => { const all = []; const walk = (r) => { r.querySelectorAll(s || ':not(*)').forEach((e) => all.push(e)); r.querySelectorAll('*').forEach((e) => e.shadowRoot && walk(e.shadowRoot)); };"
                    " if (s) walk(document); const e = all.filter((x) => x.getClientRects().length).pop(); (e || window).scrollBy({ top: dy, behavior: 'smooth' }); }", [sel, dy])
        self.page.wait_for_timeout(int((700 + hold * 1000) * self.pace))

    def peek_tab(self, sel: str, text: str | None = None, frame=None, hold: float = 3.5, open_wait: float = 15) -> bool:
        """누르면 새 탭이 열리는 것(공지 원문, Q&A 글쓰기): 보여 주고 닫은 뒤 원래 화면으로. 등록 같은 것은 누르지 않는다. 새 탭이 열렸으면 True."""
        before = set(self.ctx.pages)
        self.click(sel, text, frame=frame, after=0.8)
        end, new = time.time() + open_wait, []
        while time.time() < end and not new:
            new = [p for p in self.ctx.pages if p not in before]
            self.page.wait_for_timeout(300)
        for p in new:
            try:
                p.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            p.wait_for_timeout(int(hold * 1000 * self.pace))
            p.close()
        self.page.bring_to_front()
        if self.page.__dict__.get("_rec_hwnd"):
            chrome_front(self.page)
        self.wait(0.8)
        return bool(new)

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
        sw.evaluate("(r) => chrome.storage.local.set({ snowmateRole: r })", r)

    def course(self):
        self.page.goto(COURSE_URL, wait_until="domcontentloaded", timeout=60000)          # 학교 페이지는 바깥 스크립트 때문에 load가 늦다
        self.page.wait_for_timeout(1500)
        if not logged_in(self.page) and COOKIES.exists():                    # 로그인이 풀렸으면 적어 둔 쿠키로 한 번 더
            self.ctx.add_cookies(json.loads(COOKIES.read_text(encoding="utf-8")))
            self.page.goto(COURSE_URL, wait_until="domcontentloaded", timeout=60000)
            self.page.wait_for_timeout(1500)
        if not logged_in(self.page):
            raise Stop("로그인이 풀렸어요 (다시 실행하면 로그인 창을 기다립니다)")
        self.page.wait_for_selector("#page-content", timeout=60000)
        self.wait(1.5)

    def f9(self, want: str):
        """F9로 역할을 바꾸는 모습을 찍는다. 바뀐 화면이 그려질 때까지 기다린다."""
        self.key("F9", after=0.5)
        if want == "instructor":
            self.find(".snowmate-fab", timeout=20)
        else:
            self.page.wait_for_selector("#snowmate-home-btn", state="attached", timeout=20000)          # 마스코트는 스크롤해서 TOP 단추가 나올 때 같이 나온다
        self.wait(1.5)

    def open_lecture(self, label: str):
        """강좌 화면의 강의 줄을 누르고 영상 페이지(viewer.php)가 될 때까지.
        SNOWBOARD는 영상을 작은 새 창(900×600 팝업)으로 띄운다. 녹화는 한 창만 찍으므로 같은 주소를 이 창에서 연다 (영상 페이지는 같은 것)."""
        before = set(self.ctx.pages)
        self.page.evaluate("() => { window.open = (u) => { location.href = u; return null; }; }")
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

    def player(self):
        return self.frame("cmaker.sookmyung.ac.kr/em/")

    def play(self):
        pf = self.player()
        btn = self.find(".vc-front-screen-play-btn, .vc-pctrl-play-pause-btn", frame=pf, timeout=40)
        cls = btn.get_attribute("class") or ""
        if "vc-front-screen-play-btn" in cls:                                 # 처음 열면 가운데 큰 재생 단추만 있다: 눌러야 아래 조절 막대가 나온다
            self.click(".vc-front-screen-play-btn", frame=pf, after=1.5)
            btn = self.find(".vc-pctrl-play-pause-btn", frame=pf, timeout=40)
            cls = btn.get_attribute("class") or ""
        if "vc-pctrl-on-playing" not in cls:
            self.click(".vc-pctrl-play-pause-btn", frame=pf, after=1.0)

    def wake(self):
        """플레이어의 조절 막대(재생 막대·챕터 단추)는 마우스가 몇 초 멈춰 있으면 숨는다: 영상 아래쪽으로 커서를 옮겨 다시 띄운다."""
        w, h = self.page.evaluate("[innerWidth, innerHeight]")
        self.move(w * 0.42, h - 130)
        self.page.mouse.move(w * 0.42 + 6, h - 126)
        self.wait(0.4)

    def snowflake(self):
        """플레이어 오른쪽의 눈송이 손잡이: 마우스를 올리면 깨어나고 챕터 단추가 뜬다."""
        pf = self.player()
        self.hover(".snowmate-btn", frame=pf, hold=0.8, timeout=60)
        return pf


def lecture_id(label: str) -> str:
    """강좌의 강의 번호 (DB를 읽기만)."""
    from server import corpus
    with corpus.connect() as con:
        rows = con.execute("SELECT id FROM videos WHERE course=? AND title LIKE ? AND id NOT LIKE 'pdf-%'", (COURSE, label + "%")).fetchall()
    if len(rows) != 1:
        raise Stop(f"{label} 강의를 DB에서 찾지 못함 ({len(rows)}개)")
    return rows[0][0]


def served_supplements() -> set:
    """켜져 있는 서버가 이 강좌에 올라 있다고 답하는 보충 자료 번호 (누구나 읽는 주소). 못 읽으면 빈 집합."""
    try:
        with urllib.request.urlopen(f"{SERVER}/supplements/course?course={COURSE}", timeout=5) as res:
            return {it["id"] for it in json.loads(res.read().decode("utf-8")).get("items", [])}
    except Exception:
        return set()


def topic_with(rows, key: str) -> int:
    """「많이 나온 주제」 줄 가운데 그 주제의 질문에 key가 든 첫 줄의 번호 (없으면 0). 줄을 눌러야 질문이 보이므로 한 번에 차례로 눌러 읽고 첫 줄로 되돌린다
    (한 번의 스크립트 실행이라 그 사이 화면은 그려지지 않는다)."""
    return rows.evaluate_all("""(rows, key) => {
        if (!rows.length) return 0;
        const det = rows[0].parentElement.parentElement.querySelector('.tdetail');
        let hit = -1;
        rows.forEach((r, i) => { r.click(); if (hit < 0 && det && det.textContent.includes(key)) hit = i; });
        rows[0].click();
        return Math.max(0, hit);
    }""", key)


# ---- 장면 ----
def bubble_click(r: Rec, text: str, tf, timeout: float, after: float):
    """마스코트 말풍선의 단추. 말풍선은 0.4초 뒤 오른쪽 아래에서 튀어나오며 커진다(tools.css bubble-in): 다 나온 뒤에 누르고,
    누른 뒤에도 그대로면(움직이는 중에 잰 자리라 빗나감, 12/14) 한 번 더 누른다."""
    r.find("button.end-btn", text, frame=tf, timeout=timeout)
    r.wait(1.2)
    r.click("button.end-btn", text, frame=tf, timeout=5, after=after)
    try:
        r.find("button.end-btn", text, frame=tf, timeout=1.0)
        r.click("button.end-btn", text, frame=tf, timeout=3, after=after)
    except Stop:
        pass


def os_key(vk: int):
    """진짜 키보드 누르기 (페이지가 멈춰 있어 Playwright로는 누를 수 없을 때: 인쇄 미리 보기 닫기)."""
    import ctypes
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 0, 0); time.sleep(0.05); u.keybd_event(vk, 0, 2, 0)


def scene_upload(r: Rec, a):
    r.role("student"); r.course(); r.wait(2)
    r.step("F9 → 교수자 화면")
    r.f9("instructor")
    r.step("+ 자료·활동 추가")
    r.click('.snowmate-fab[title="자료·활동 추가"]')
    r.click("button.snowmate-pop-item", "강의자료")
    r.click("button.snowmate-pop-item", "콘텐츠메이커")
    r.click("button.snowmate-pop-item", "11주차")
    r.step("강의자료 → 콘텐츠메이커 → 11주차 → 「선택」 → MP4 동영상")
    r.click("button.ap-pickbtn", "선택", after=1.2)
    r.click("button.kcard", "MP4 동영상", after=1.0)
    r.step("「저작도구 콘텐츠 업로드」 → MP4 고르기")
    if a.mp4:
        with r.page.expect_file_chooser(timeout=10000) as fc:
            r.click("button.btn.primary.big", "저작도구 콘텐츠 업로드", after=0.3)
        fc.value.set_files(a.mp4)
    else:
        r.hover("button.btn.primary.big", "저작도구 콘텐츠 업로드", hold=0.5)
        print("  → 창에서 「저작도구 콘텐츠 업로드」를 누르고 MP4를 골라 주세요 (5분 기다림)")
    r.find("#consent", timeout=300 if not a.mp4 else 30)
    r.wait(1.5)
    r.step("동의 체크")
    r.click("#consent", after=0.8)
    r.step("「완료」 → 진행 화면")
    r.click("button.btn.primary", "완료", after=1.0)
    r.wait(a.upload_wait)


def scene_home(r: Rec, a):
    r.role("instructor"); r.course(); r.wait(2)
    r.step("F9 → 학생 화면")
    r.f9("student")
    r.step("강의실 홈 마스코트")
    r.wheel(450, hold=0.8)                                                   # 조금 내리면 TOP 단추와 마스코트가 나온다
    r.click("#snowmate-home-btn", after=1.5)
    r.step("기말고사 질문")
    fr = r.ask("panel.html", Q_HOME)
    r.wait(1.5)
    r.step("공지 칩 → 공지 원문")
    try:
        r.hover(".chip-doc", hold=1.2, frame=fr, timeout=5)
        r.peek_tab(".chip-doc", frame=fr, hold=3.5)                          # 공지 원문을 새 탭으로 보여 주고 닫는다
    except Stop:
        r.wait(2.5)
    r.step("질문창 닫기")
    try:
        r.click("#close", frame=fr, timeout=5, after=1.5)
    except Stop:
        r.click("#snowmate-home-btn", after=1.5)


def scene_lecture1(r: Rec, a):
    r.role("student"); r.course(); r.wait(2)
    r.step("체크 표시 가리키고 11주차(1) 열기")
    r.hover(LINK, "11주차(1)", hold=2.0)                                    # 체크 표시를 가리킨다
    r.open_lecture("11주차(1)")
    r.wait(2)
    r.step("재생")
    r.play()
    pf = r.player()
    try:                                                                     # 재생을 시작하면 뜨는 복습 제안은 닫는다 (12/15: 챕터·검색을 보이는 화면에 말풍선이 겹쳐 흐름이 어긋났다. 복습은 뒤의 장면에서 보인다)
        tf0 = r.frame("tools.html", timeout=5)
        r.find("button.end-x", frame=tf0, timeout=4)
        r.wait(1.2)                                                          # 말풍선이 다 나온 뒤에 (bubble_click과 같은 이유)
        r.click("button.end-x", frame=tf0, timeout=3, after=0.8)
    except Exception:
        pass
    track = None
    try:                                                                     # 학교 플레이어는 창 비율이 16:9에 가까우면 마우스가 3초 멈췄을 때 조절 막대를 숨긴다(마우스가 막대 위에 있으면 그대로 둔다).
        track = r.find(".vc-pctrl-time-tracker", frame=pf, timeout=3)        # 전체화면 녹화가 그 비율이라 12/14에 막대가 숨어 이 장면이 멈췄다: 재생 직후 커서를 막대 위에 내려 둔다
        b = track.bounding_box()
        r.move(b["x"] + b["width"] * 0.06, b["y"] + b["height"] * 0.5)
    except Exception:
        track = None
    r.wait(4)
    r.step("챕터로 나뉜 재생 막대")
    try:                                                                     # 재생 막대 위를 천천히 훑는다: 챕터 경계와 챕터 이름이 뜬다
        if track is None or not track.is_visible():
            r.wake()
            track = r.find(".vc-pctrl-time-tracker", frame=pf, timeout=10)
        for dx in (0.25, 0.5, 0.78):
            r.point(track, dx, 0.5); r.wait(1.0)
    except Stop:
        pass
    if getattr(a, "until", None) == "chapters":                              # 여기까지만 다시 찍을 때 (질문을 하지 않아 기록이 늘지 않는다)
        r.wait(1.5)
        return
    r.step("챕터 이름 단추")
    pf = r.snowflake()
    try:
        r.click(".snowmate-chapter:not([hidden])", frame=pf, timeout=3, after=1.2)
    except Stop:                                                             # 조절 막대가 숨어 있으면 단추도 안 보인다
        r.wake()
        r.click(".snowmate-chapter:not([hidden])", frame=pf, timeout=20, after=1.2)
    tf = r.frame("tools.html")
    r.step("검색 「고정 리스료」")
    r.click(".searchin", frame=tf, after=0.3)
    r.typed(Q_SEARCH)
    r.find("button.row-item", frame=tf, timeout=30)
    r.wait(1.5)
    rows = tf.locator("button.row-item")
    times = [clock_sec(rows.nth(i).locator(".ch-time").inner_text()) for i in range(rows.count())]
    row = rows.nth(closest_row(times, SEARCH_AT))
    r.step("61분 결과")
    r.point(row); r.wait(0.4); r.page.mouse.click(r.x, r.y)
    r.wait(3)
    r.step("빼꼼눈송이")
    r.snowflake()
    r.click(".snowmate-btn", frame=pf, after=1.5)
    r.step("「여기 이해가 안 돼요」")
    fr = r.ask("panel.html", Q_HERE)
    r.wait(3)
    r.step("근거 펼치기")
    try:
        r.click("summary.sources-sum .sources-label", frame=fr, timeout=5, after=1.0)
        r.wheel(260, sel="#body, .body", frame=fr, hold=1.5)
    except Stop:
        pass
    r.step("근거 시점 칩 → 그 장면")
    try:
        r.click("button.chip:not(.chip-slide):not(.chip-doc)", frame=fr, timeout=5, after=2.5)
    except Stop:
        pass
    r.step("근거 쪽 화면 → 크게 보기")
    try:
        r.click(".chip-slide, .chip-doc", frame=fr, timeout=8, after=1.5)
        r.find("img.zoomable", frame=fr, timeout=15)
        r.wait(1.5)
        r.click("img.zoomable", frame=fr, after=2.0)
        r.click("button.sv-nav", timeout=8, after=2.0)                           # 다음 쪽 (마지막 단추가 다음)
        r.click('button.sv-close[aria-label="닫기"]', timeout=5, after=1.2)
    except Stop:
        r.wait(2)
    r.step("답 북마크")
    r.click('button.tool[aria-label="북마크"]', frame=fr, after=1.5)
    r.step("강의 밖 질문")
    fr = r.ask("panel.html", Q_OUTSIDE)
    r.wait(3)
    r.step("「Q&A 게시판에 남겨 보세요」 → 채워진 글 (등록은 안 함)")
    r.peek_tab(".outside-ask button, .outside-ask a", frame=fr, hold=4.5)
    r.step("질문창 닫기 → 영상 끝으로")
    r.click("#close", frame=fr, after=1.0)
    r.player().evaluate("() => document.querySelectorAll('video').forEach((v) => { if (v.duration) { v.currentTime = Math.max(0, v.duration - 3); v.play().catch(() => {}); } })")
    tf = r.frame("tools.html", timeout=40)
    r.step("「단원 정리」")
    bubble_click(r, "단원 정리", tf, timeout=40, after=2)
    r.find('button.bm[aria-label="북마크"]', frame=tf, timeout=150)
    r.wait(2)
    r.wheel(500, sel=".sum-body, .scroll, main", frame=tf, hold=1.5)            # 단원 정리 내용을 조금 훑는다
    r.wheel(-500, sel=".sum-body, .scroll, main", frame=tf, hold=0.5)
    r.step("단원 정리 북마크")
    r.click('button.bm[aria-label="북마크"]', frame=tf, after=2)


def scene_report(r: Rec, a):
    from tools import demo_reset
    vid = lecture_id(L1)
    down = demo_reset.take_down(COURSE, vid)                                 # 올린 자료가 없어야 눈송이의 「만들기」 제안이 뜬다 (화면에 보이지 않는 준비)
    if down is not None:
        print(f"  준비: {L1}에 올라 있던 보충 자료 #{down}을 내렸어요 (되돌리기: tools.demo_reset {COURSE} --apply)")
        if down in served_supplements():
            raise Stop("서버가 다른 DB를 보고 있어요: 내린 보충 자료가 서버에는 그대로 있습니다")
    r.role("student"); r.course(); r.wait(2)
    r.step("F9 → 교수자 화면")
    r.f9("instructor")
    r.step("왼쪽 메뉴 「학생 질문 리포트」")
    r.hover("#snowmate-entry", hold=1.5)
    r.click("#snowmate-entry", after=3)
    r.step("강의 선택: 11주차(1)")
    r.choose("select.select", L1)
    r.wait(2)
    make_supplement(r, a, vid)


def over_item(r: Rec, hit):
    """초안 항목에 마우스를 올린다. 근거 말풍선은 항목 바로 아래에 뜬다: 항목이 시트 맨 아래에 걸려 있으면 말풍선이 잘리고,
    그때 스크롤하면 마우스가 항목을 벗어나 말풍선이 사라진다(12/14). 그래서 항목을 먼저 가운데로 옮긴다."""
    hit.evaluate("(e) => e.scrollIntoView({ behavior: 'smooth', block: 'center' })")
    r.wait(1.0)
    r.point(hit, 0.3, 0.5); r.wait(2.0)


def evidence_peek(r: Rec):
    """근거 말풍선의 강의 시점 알약을 눌러 그 장면을 새 탭으로 보여 주고 닫는다. 말풍선은 마우스가 항목 위에 있는 동안 가로로 마우스를 따라온다
    (dashboard.js place): 알약으로 비스듬히 가면 알약이 달아나 누르기가 빗나간다(12/14: 새 탭이 안 열림). 먼저 곧장 아래로 말풍선 안에 들어간 뒤(그 뒤로는 따라오지 않는다) 알약으로 간다."""
    tip = r.find(".sp-src-tip", timeout=5)
    b = tip.bounding_box()
    if not b:
        raise Stop("근거 말풍선")
    r.move(r.x, b["y"] + b["height"] / 2)
    r.wait(0.5)
    if not r.peek_tab(".sp-src-tip button.sp-chip:not(.slide)", hold=5.0, open_wait=6):        # 그 영상을 새 탭으로 열어 그 장면부터
        raise Stop("근거 알약을 눌렀지만 새 탭이 열리지 않음")


def make_supplement(r: Rec, a, vid: str):
    """리포트 화면에서: 구간 그래프 → 주제 → 눈송이의 「만들기」 → 초안 → 근거 → 「업로드」 → 가상 반응 붙이기."""
    from tools import demo_reset
    r.step("구간 그래프: 막대 둘")
    try:                                                                     # 질문이 몰린 구간 그래프: 한 곳만 보지 않고 세 곳에 올려 본다 (12/15: 보여 줄 것만 누르는 것처럼 보였다)
        chart = r.find(".chart-body", timeout=10)
        bars = chart.locator(".heat .bar")                                   # 말풍선은 막대 위에서만 뜬다: 그래프의 빈 데가 아니라 막대를 골라 올린다 (12/15: 낮은 막대 위 허공을 짚어 뜨지 않았다)
        kind = bars.evaluate_all("els => els.map(e => [e.classList.contains('hot'), e.classList.contains('on'), e.getBoundingClientRect().height])")
        hot = [i for i, k in enumerate(kind) if k[0]]
        low = [i for i, k in enumerate(kind) if k[1] and k[2] >= 10 and (not hot or i < hot[0] - 2)]
        picks = sorted(set(hot[:1] + hot[-1:])) or ([max(low, key=lambda i: kind[i][2])] if low else [])          # 질문이 몰린 구간 둘 (12/15: 둘이면 충분하다. 남는 시간에 PDF 저장과 전체 보기를 보인다)
        for n, i in enumerate(picks):
            r.point(bars.nth(i)); r.wait(1.4 if n == len(picks) - 1 else 1.1)
        if not picks:
            r.point(chart, 0.88, 0.6); r.wait(1.4)
    except Stop:
        pass
    r.step("「PDF 저장」 → 인쇄 미리 보기")
    try:                                                                     # 리포트를 PDF로: 인쇄 미리 보기가 뜨는 동안 페이지는 멈춰 있다. 그동안 페이지에 말을 걸지 않고, 닫는 Esc는 진짜 키보드로 누른다
        pdf = r.find("button", "PDF 저장", timeout=8)
        r.point(pdf); r.wait(0.3); r.page.mouse.click(r.x, r.y)
        time.sleep(5.0 * r.pace)
        os_key(0x1B)
        time.sleep(1.5)
    except Stop:
        pass
    r.wheel(500, hold=1.2)
    r.step("많이 나온 주제: 다른 주제 하나 → 「고정 리스료」를 묻는 질문 → 「전체 보기」")
    r.first("button.trow")
    rows = r.page.locator(".tlist button.trow")
    want = topic_with(rows, Q_SEARCH)                                        # 학생이 검색한 그 말이 질문에 든 주제
    row = rows.nth(want)
    topic = row.locator(".tname").inner_text().strip()
    for i in [i for i in range(min(rows.count(), 4)) if i != want][:1]:      # 다른 주제 하나를 먼저 눌러 본다: 오른쪽 질문 목록이 주제마다 바뀐다
        r.point(rows.nth(i)); r.wait(0.3); r.page.mouse.click(r.x, r.y); r.wait(1.3)
    r.point(row); r.wait(0.3); r.page.mouse.click(r.x, r.y)
    r.wait(1.6)
    try:                                                                     # 주제 전부가 든 서랍
        r.click("button.more", "전체 보기", timeout=5, after=2.6)
        r.click("button.sheet-x", timeout=5, after=0.8)
    except Stop:
        pass
    r.step("눈송이의 제안 「만들기」")
    r.hover(".sg-say", hold=2.0, timeout=20)
    r.click("button.sg-go", after=1.5)
    r.step("다룰 주제 → 「초안 만들기」")
    chip = r.page.locator("button.sp-tchip").filter(has_text=topic)
    if chip.count() and "on" not in (chip.first.get_attribute("class") or "").split():          # 방금 본 주제가 빠져 있으면 고른다
        r.point(chip.first); r.wait(0.3); r.page.mouse.click(r.x, r.y); r.wait(0.8)
    r.wait(0.8)                                                              # 주제 칩은 건드리지 않는다 (12/15: 넣었다 빼는 것은 시간만 썼다)
    r.click("button.btn.primary", "초안 만들기", after=1.0)
    r.find("button.sp-hit", timeout=180)                                     # 초안과 첫 미리 보기 (약 15~20초, 편집에서 줄이면 자막으로 밝힌다)
    r.wait(2.5)
    r.step("초안 항목의 근거")
    try:
        hit = r.find('button.sp-hit[data-src*=":"]', timeout=5)                 # 강의 시점이 근거인 항목 중 마지막: 소제목이 아니라 항목이다 (소제목은 제 항목들보다 앞에 온다)
    except Stop:
        hit = r.find("button.sp-hit[data-src]", timeout=5)
    over_item(r, hit)
    if a.evidence_click:
        r.step("근거 칩 → 그 장면")
        try:
            try:
                evidence_peek(r)
            except Stop:                                                         # 말풍선으로 가는 사이 사라졌거나 누르기가 빗나갔으면 한 번 더
                r.move(r.x, r.y - 90); over_item(r, hit)
                evidence_peek(r)
        except Stop:
            try:
                r.click(".sp-src-tip button.sp-chip", timeout=5, after=3.0)          # 강의안 쪽이면 크게 보기
                r.click('button.sv-close[aria-label="닫기"]', timeout=5, after=1.2)
            except Stop:
                r.wait(1.5)
    else:                                                                    # 근거 말풍선이 뜨는 것만 보인다: 한 항목 더 (12/15: 칩으로 다가가다 마는 것처럼 보였다)
        hits = r.page.locator('button.sp-hit[data-src*=":"]')
        if hits.count() > 1:
            over_item(r, hits.nth(hits.count() - 1))
        r.wait(0.8)
    try:                                                                     # 새 탭 대신 근거 창이 떴으면(대시보드 단독 화면) 닫는다
        r.click(".sheet-back:has(.sp-ev) button.sheet-x", timeout=1.5, after=0.8)
    except Stop:
        pass
    if a.auto_upload:
        r.step("「업로드」")
        r.click("button.btn.primary", "업로드", after=1.0)
    else:
        r.step("초안 고치고 「업로드」 (손으로)")
        print("  → 창에서 초안을 고치고 「업로드」를 눌러 주세요 (10분 기다림, 녹화는 계속)")
    try:
        r.find(".sg-say", "올렸습니다", timeout=30 if a.auto_upload else 600)          # 시트가 닫히고 눈송이가 「…보충 자료를 학생들에게 올렸습니다」
    except Stop:
        raise Stop("확인이 필요한 항목이 있어 올라가지 않았어요" if a.auto_upload else "「업로드」를 기다리다 끝남")
    r.wait(3)
    got = demo_reset.lend_reactions(COURSE, vid)                             # 가상 학급의 반응을 새 자료에 (화면에 보이지 않는 준비, 분석 장면에서 쓴다)
    if got:
        print(f"  준비: 새 보충 자료에 가상 반응을 붙였어요 (본 학생 {got['views']} · 북마크 {got['saves']} · 관련 질문 {got['related']})")


def scene_review(r: Rec, a):
    r.role("instructor"); r.course(); r.wait(2)
    r.step("F9 → 학생 화면")
    r.f9("student")
    r.step("11주차(2) 옆 「보충」")
    link = r.find(LINK, L2)
    link.scroll_into_view_if_needed()
    try:
        r.hover(".snowmate-sup", hold=2, timeout=5)
    except Stop:
        r.hover(LINK, "11주차(2)", hold=2)
    r.step("11주차(2) 열기")
    r.open_lecture("11주차(2)")
    r.wait(2)
    r.step("재생 → 지난 강의 보충 자료")
    r.play()
    tf = r.frame("tools.html", timeout=60)
    r.step("「복습하기」")
    bubble_click(r, "복습하기", tf, timeout=60, after=3)
    r.wait(1.5)
    pn = r.frame("panel.html", timeout=30)                                    # 복습 시트는 질문창 안에 뜬다
    card = "#sheetBody .sp-card:not([hidden])"                               # 말풍선을 눌러 왔으면 지난 강의(방금 올린) 자료가 첫 장이다
    r.step("방금 올린 보충 자료 → 북마크")
    r.hover(card, hold=2.0, frame=pn, timeout=60)
    mark = r.find(card + ' button.sp-act[aria-label="북마크"]', frame=pn, timeout=10)
    if "on" not in (mark.get_attribute("class") or "").split():
        r.click(card + ' button.sp-act[aria-label="북마크"]', frame=pn, after=2)
    r.step("지난 강의에서 많이 나온 질문 → 눌러서 묻기")
    r.wheel(520, sel=".sheet-body", frame=pn, hold=1.5)
    r.click("#sheetBody .fq-q", frame=pn, after=8.0)                          # 시트가 닫히고 그 질문이 질문창으로 간다 (답은 실제 모델)
    r.course()
    r.step("「내 학습 기록」")
    r.click("#snowmate-mylog-entry", after=2.5)
    r.wheel(600, hold=2)
    r.wheel(600, hold=2)


def scene_analysis(r: Rec, a):
    r.role("student"); r.course(); r.wait(2)
    r.step("F9 → 교수자 화면")
    r.f9("instructor")
    r.step("「학생 질문 리포트」")
    r.click("#snowmate-entry", after=3)
    r.choose("select.select", "11주차(1)")
    r.wait(2)
    r.step("11주차(1) 보충 자료 「분석 보기」")
    r.click("button.btn", "분석 보기", after=4)
    r.key("Escape", after=1.5)
    r.step("강의 선택: 학기 전체")
    r.choose("select.select", "학기 전체")
    r.wait(4)
    r.step("학기말 리포트 훑기")
    r.wheel(700, hold=2)
    r.wheel(700, hold=2.5)


RUN = {"upload": scene_upload, "home": scene_home, "lecture1": scene_lecture1, "report": scene_report, "review": scene_review, "analysis": scene_analysis}


COOKIES = OUT / "profile" / "snowboard-cookies.json"                       # 로그인 쿠키(창을 닫으면 사라지는 쿠키라 따로 적어 둔다, output/는 git 밖)


def logged_in(p) -> bool:
    try:
        return "course/view.php" in p.url and "login" not in p.url and p.locator(".page-header-headings, #region-main .topics, li.section").count() > 0
    except Exception:
        return False


def wait_login(ctx, page):
    if COOKIES.exists():
        try:
            ctx.add_cookies(json.loads(COOKIES.read_text(encoding="utf-8")))
        except Exception:
            pass
    page.goto(COURSE_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2000)
    if logged_in(page):
        return
    print("열린 창에서 SNOWBOARD에 로그인해 주세요. 로그인하면 재무회계 강좌로 가서 이어 갑니다 (10분 기다림).")
    end = time.time() + 600
    while time.time() < end:
        for p in ctx.pages:
            if logged_in(p):
                p.wait_for_timeout(2000)
                COOKIES.write_text(json.dumps([c for c in ctx.cookies() if "sookmyung.ac.kr" in c.get("domain", "")]), encoding="utf-8")
                return
        page.wait_for_timeout(1000)
        if re.match(r"https://snowboard\.sookmyung\.ac\.kr/(my/?)?(\?.*)?$", page.url):          # 로그인을 마치고 첫 화면으로 왔을 때만 강좌로 (로그인 도중에는 건드리지 않는다)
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


def finish_page(p):
    try:
        p.close()
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description="시연 영상을 장면별로 찍는다")
    ap.add_argument("--list", action="store_true", help="장면 목록만 보인다")
    ap.add_argument("--scene", help="찍을 장면 (쉼표로 여러 개). 없으면 전부 순서대로")
    ap.add_argument("--until", choices=["chapters"], help="lecture1 장면을 여기까지만 찍는다 (chapters: 재생 막대의 챕터까지)")
    ap.add_argument("--reset", action="store_true", help="찍기 전에 확장의 「처음 상태로」 (보충 자료 알림 같은 한 번만 뜨는 것을 다시 보이게)")
    ap.add_argument("--mp4", help="업로드 장면에서 고를 MP4 (없으면 창에서 직접 고른다)")
    ap.add_argument("--upload-wait", type=float, default=25, help="업로드 장면에서 진행 화면을 찍는 초")
    ap.add_argument("--zoom", type=float, default=0.8, help="페이지 확대 배율 (0.8 = 80%%, 0.9 = 90%%)")
    ap.add_argument("--pace", type=float, default=1.0, help="쉬는 시간 배수 (1.5면 더 천천히)")
    ap.add_argument("--no-record", action="store_true", help="녹화하지 않고 창만 움직인다")
    ap.add_argument("--evidence-click", action="store_true", help="보충 자료 초안에서 근거 칩을 눌러 그 장면을 새 탭으로 연다 (없으면 근거 말풍선만 보인다)")
    ap.add_argument("--auto-upload", action="store_true", help="보충 자료 초안을 고치지 않고 바로 올린다 (흐름 확인용, 사람이 누르기를 기다리지 않는다)")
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
    if not a.no_record:
        out.mkdir(parents=True, exist_ok=True)
    dpi_aware()
    cursor = Cursor()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        opts = dict(headless=False, no_viewport=True, ignore_default_args=["--enable-automation"],          # 화면 크기를 흉내 내지 않는다(흉내 내면 크롬 배율 80%가 먹지 않았다). 「자동화 소프트웨어」 띠도 없앤다
                    args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--no-first-run", "--disable-session-crashed-bubble",
                          "--autoplay-policy=no-user-gesture-required", f"--window-size={W},{H + 90}", "--window-position=0,0"])
        set_zoom(OUT / "profile", a.zoom)
        ctx = p.chromium.launch_persistent_context(str(OUT / "profile"), **opts)
        if not ctx.service_workers:
            ctx.wait_for_event("serviceworker", timeout=15000)
        first = ctx.pages[0] if ctx.pages else ctx.new_page()
        wait_login(ctx, first)
        fit_window(first, a.zoom)
        if a.reset:
            finish_page(reset_extension(ctx))
        first.goto("about:blank")                                               # 첫 창은 끝까지 둔다: 닫으면 창이 통째로 닫히며 로그인이 풀렸다
        done, failed = [], []
        for i, name in enumerate(order, 1):
            print(f"[{i}/{len(order)}] {name}: {SCENES[name]}")
            page = ctx.new_page()
            fit_window(page, a.zoom)                                               # 새 페이지가 새 창으로 열려도 전체화면으로
            page.bring_to_front()
            if not a.no_record and not chrome_front(page):                        # 크롬이 맨 앞이 아니면 찍지 않는다 (다른 창이 찍히지 않게)
                print("  크롬 창을 맨 앞으로 가져오지 못해 멈췄어요. 크롬 창을 한 번 눌러 주고 다시 실행해 주세요.")
                failed.append(name)
                finish_page(page)
                continue
            cursor.glide(*(v * page.evaluate("devicePixelRatio") for v in (page.evaluate("innerWidth") * 0.62, page.evaluate("innerHeight") * 0.5)))
            r = Rec(ctx, page, a.pace, cursor)
            rec = None if a.no_record else ScreenRec(out / f"{i:02d}-{name}.mp4")
            r.t0 = rec.t0 if rec else time.time()
            ok = True
            try:
                RUN[name](r, a)
                r.step("끝")
                r.wait(2)
            except Exception as e:                                                 # 찾던 것이 안 나왔다: 그때까지 찍은 것은 남긴다
                ok = False
                failed.append(name)
                print(f"  멈춤: {str(e)[:200]}")
            saved = rec.stop() if rec else False
            if rec and saved and failed and failed[-1] == name and not still_front(page):          # 다른 창이 찍혔을 수 있는 녹화는 남기지 않는다
                rec.path.unlink(missing_ok=True); saved = False; r.marks = []
                print("  다른 창이 찍혔을 수 있어 이 녹화는 지웠어요")
            tag = "" if ok else "-멈춤"
            if rec:
                final = out / f"{i:02d}-{name}{tag}.mp4"
                if saved and tag:
                    rec.path.rename(final)
                if not saved:
                    print("  녹화 파일이 비었어요")
                if r.marks:
                    final.with_suffix(".srt").write_text(srt(r.marks, time.time() - r.t0), encoding="utf-8")
            for pg in [pg for pg in ctx.pages if pg is not first]:                  # 장면이 남긴 창은 닫는다
                finish_page(pg)
            if ok:
                done.append(name)
        finish_page(first)
        ctx.close()
    print(f"\n찍음: {', '.join(done) or '없음'}" + (f" · 멈춤: {', '.join(failed)}" if failed else ""))
    if not a.no_record:
        print(f"파일: {out}")
    print("실제 DB에 질문·북마크와 새로 올린 보충 자료가 남았어요. 시작 상태로: python -X utf8 -m tools.demo_reset 88240 --apply")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
